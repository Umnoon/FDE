"""Turns one incoming message into a reply and at most one action."""
import hashlib
import time
from datetime import datetime

from psycopg.types.json import Jsonb

from app.ai import llm, media
from app.conversation import actions, policies
from app.conversation.actions import Customer, Result
from app.conversation.replies import say

CHANGES = {"cancel", "change_address", "refund"}


class BadEvent(ValueError):
    pass


def parse(event) -> dict:
    try:
        clean = {
            "event_id": str(event["event_id"]), "tenant": str(event["tenant"]),
            "from": str(event["from"]), "seq": int(event["seq"]),
            "sent_at": datetime.fromisoformat(event["sent_at"]),
            # A voice message has no text until it is transcribed.
            "text": str((event.get("text") or "") if event.get("audio") else event["text"])}
    except (KeyError, TypeError, ValueError) as e:
        raise BadEvent("need event_id, tenant, from, seq, sent_at and text") from e
    if clean["tenant"] not in actions.DEFAULT_RULES:
        raise BadEvent("unknown tenant")
    if not 0 < len(clean["event_id"]) <= 100 or len(clean["text"]) > 2000:
        raise BadEvent("event_id or text has an unusable length")
    try:
        clean["audio"] = media.audio(event["audio"]) if event.get("audio") else None
        clean["photo"] = media.photo(event["photo"]) if event.get("photo") else None
    except ValueError as e:
        raise BadEvent(str(e)) from e
    return clean


def handle(conn, event) -> dict:
    """Safe to call again with the same event, and from many threads at once."""
    event = parse(event)
    customer = Customer.from_event(event["tenant"], event["from"])
    if customer is None:
        raise BadEvent("'from' is not a phone number")

    # One customer's messages are handled one at a time. The lock is released
    # by Postgres if this process dies.
    key = f"{customer.tenant}:{customer.phone}"
    conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (key,))
    try:
        seen = conn.execute(
            "SELECT response, phone FROM events WHERE tenant = %s AND event_id = %s",
            (customer.tenant, event["event_id"])).fetchone()
        if seen:
            if seen[1] != customer.phone:
                raise BadEvent("event_id was already used")
            return {**seen[0], "duplicate": True}
        return _new_message(conn, event, customer)
    finally:
        conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))


def _new_message(conn, event, customer) -> dict:
    started = time.monotonic()
    usage = {"cost": 0.0}
    actor = f"{customer.tenant}/{event['event_id']}"
    voice = event["audio"] is not None
    heard = llm.transcribe(*event["audio"], usage) if voice else None
    if voice:
        event["text"] = heard[0] if heard else ""
    intent, decided_by = llm.classify(event["text"], usage)
    if voice:
        intent.update(input="voice", transcribed_by=heard[1] if heard else None)
    policy = policies.current(conn, customer.tenant, event["sent_at"].date())
    newest = conn.execute(
        "SELECT max(seq) FROM events WHERE tenant = %s AND phone = %s",
        (customer.tenant, customer.phone)).fetchone()[0]

    stale = newest is not None and event["seq"] < newest
    if voice and not heard:
        actions.hand_over(conn, customer, "voice message could not be transcribed", actor)
        reply, action = say("voice_unclear", "bn"), {"type": "voice", "outcome": "handover"}
    elif stale and intent["intent"] in CHANGES:
        actions.hand_over(conn, customer, "message arrived after a newer one", actor)
        reply, action = say("stale", intent["language"]), {
            "type": intent["intent"], "outcome": "handover"}
    else:
        reply, action = _act(conn, customer, event["text"], intent, decided_by,
                             policy, actor, usage, voice)
    if event["photo"]:
        reply = _attach_photo(conn, customer, event["photo"], action, reply,
                              intent["language"], usage)

    response = {"event_id": event["event_id"], "reply": reply, "action": action,
                "policy_version": policy and policy["version"]}
    conn.execute(
        "INSERT INTO events (tenant, event_id, phone, seq, sent_at, body, "
        "decided_by, intent, policy_version, response, latency_ms, cost_usd) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (customer.tenant, event["event_id"], customer.phone, event["seq"],
         event["sent_at"], event["text"], decided_by, Jsonb(intent),
         response["policy_version"], Jsonb(response),
         int((time.monotonic() - started) * 1000), usage["cost"]))
    return response


def _attach_photo(conn, customer, photo, action, reply, language, usage) -> str:
    """Note what a photo shows on a refund that is waiting for a person.

    It never approves, rejects or changes an amount.
    """
    refund = action.get("refund")
    if not refund or refund["state"] != "pending_approval":
        return reply
    data, mime = photo
    digest = hashlib.sha256(data).hexdigest()
    count = conn.execute("SELECT count(*) FROM refund_photos WHERE refund_id = %s",
                         (refund["id"],)).fetchone()[0]
    if count >= 5:
        return reply
    item = conn.execute("SELECT item FROM orders WHERE tenant = %s AND order_id = %s",
                        (customer.tenant, action["order_id"])).fetchone()[0]
    damage, shows_item, model = llm.look_at_photo(data, mime, item, usage)
    conn.execute(
        "INSERT INTO refund_photos (refund_id, sha256, mime, image, damage, shows_item, model) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (refund["id"], digest, mime, data, damage, shows_item, model))
    action["photo"] = {"damage": damage, "shows_item": shows_item}
    return f"{reply} {say('photo_received', language)}"


def _act(conn, customer, text, intent, decided_by, policy, actor, usage, voice=False):
    kind, language = intent["intent"], intent["language"]
    rules = policy["rules"] if policy else {}

    def done(key, outcome, order_id=None, refund=None, **facts):
        action = {"type": kind, "outcome": outcome}
        if order_id:
            action["order_id"] = order_id
        if refund:
            action["refund"] = {"id": refund["id"], "state": refund["state"],
                                "amount_bdt": refund["amount_bdt"]}
        return say(key, language, order_id=order_id, **facts), action

    def hand_over(reason):
        actions.hand_over(conn, customer, reason, actor)
        return done("handover", "handover")

    # Never model-written: it once repeated the customer's "two year" back.
    if llm.WARRANTY.search(text) and kind in ("policy_question", "other", "lookup"):
        if policy and "warranty" in policy["body"].lower():
            return done("warranty", "answered")
        return hand_over("warranty question")
    if kind == "handover":
        return hand_over("customer needs a person")
    if kind == "other":
        return done("other", "none")
    if kind == "policy_question":
        if not policy:
            return hand_over("no policy in effect")
        answer = llm.answer_from_policy(text, policy["body"], language, usage)
        if answer:
            return answer, {"type": kind, "outcome": "answered"}
        lines = [l for l in policy["body"].splitlines() if l.startswith("- ")]
        return done("policy_quote", "answered", policy="\n".join(lines))

    # Keyword rules can misread "don't cancel", so they never change an order.
    if decided_by == "rules" and kind in ("cancel", "change_address"):
        return hand_over(f"model unavailable, customer asked to {kind}")
    # One misheard word could change the wrong order.
    if voice and kind in ("cancel", "change_address"):
        return hand_over(f"asked by voice to {kind}; needs a person to confirm")

    ids = intent["order_ids"]
    if len(ids) > 1:
        return hand_over("asked about several orders at once")
    if not ids:
        mine = [o.order_id for o in actions.my_orders(conn, customer, actor)]
        if not mine:
            return done("not_found", "not_found")
        if len(mine) > 1:
            return done("which_order", "asked", orders=", ".join(mine))
        ids = mine
    order_id = ids[0]

    if kind == "lookup":
        result = actions.lookup(conn, customer, order_id, actor)
    elif kind == "cancel":
        result = actions.cancel(conn, customer, order_id, actor, rules)
    elif kind == "refund":
        result = actions.request_refund(conn, customer, order_id, actor)
    elif intent["address"]:
        result = actions.change_address(conn, customer, order_id,
                                        intent["address"], actor, rules)
    else:
        result = actions.lookup(conn, customer, order_id, actor)
        if result.order:
            return done("need_address", "asked", order_id)
    return _describe(done, hand_over, kind, order_id, result)


def _describe(done, hand_over, kind, order_id, result: Result):
    if result.outcome == "not_found":
        return done("not_found", "not_found")
    order, refund = result.order, result.refund
    if result.outcome == "handover":
        return done("handover", "handover", order_id, refund)
    if kind == "lookup":
        if order.status is None:
            return hand_over("order status is unknown")
        return done("status", "done", order_id, item=order.item, status=order.status)
    if kind == "refund":
        if refund is None:
            return done("nothing_paid", "refused", order_id)
        key = {"pending_approval": "refund_pending",
               "succeeded": "refund_done"}.get(refund["state"], "refund_ready")
        return done(key, result.outcome, order_id, refund,
                    amount=refund["amount_bdt"])
    if result.outcome == "refused":
        return done("refused", "refused", order_id, status=order.status)
    if kind == "cancel":
        return done("cancelled", result.outcome, order_id, refund)
    return done("address_saved", result.outcome, order_id)
