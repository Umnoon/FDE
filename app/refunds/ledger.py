"""The refund ledger: the only place that decides what may happen to money.

Nothing here reads message text or model output. Callers pass an Order that they
have already looked up and checked the customer owns.

Every function needs a connection opened with autocommit=True, so that each
`conn.transaction()` block commits on its own.
"""
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.data.orders import Order

APPROVAL_LIMIT_BDT = 2000
MAX_ATTEMPTS = 6
SCHEMA = Path(__file__).resolve().parent.parent / "schema.sql"


def create_tables(conn):
    with conn.transaction():  # the server and worker may start at the same moment
        conn.execute("SELECT pg_advisory_xact_lock(727001)")
        conn.execute(SCHEMA.read_text(encoding="utf-8"))


def idempotency_key(refund) -> str:
    """Same for every attempt, so the provider can recognise a retry."""
    return f"refund:{refund['tenant']}:{refund['order_id']}"


def decide(order: Order) -> tuple[str, str]:
    """Return (decision, reason). Decision: auto, approval, handover or nothing."""
    if order.total_bdt is None:
        return "handover", "the order total cannot be trusted"
    if order.status is None:
        return "handover", "the order status is unknown"
    if order.payment == "COD" and order.status != "delivered":
        return "nothing", "cash on delivery, so nothing has been paid"
    if order.status != "cancelled":
        return "approval", "eligibility needs a person to check"
    if "cancelled_here" not in order.flags:
        return "approval", "cancelled outside this system, may already be refunded"
    if order.total_bdt > APPROVAL_LIMIT_BDT:
        return "approval", f"above BDT {APPROVAL_LIMIT_BDT}"
    return "auto", "prepaid order we cancelled, within the limit"


def get(conn, refund_id):
    return conn.cursor(row_factory=dict_row).execute(
        "SELECT * FROM refunds WHERE id = %s", (refund_id,)).fetchone()


def _log(conn, refund_id, actor, from_state, to_state, **detail):
    conn.execute(
        "INSERT INTO refund_events (refund_id, actor, from_state, to_state, detail) "
        "VALUES (%s, %s, %s, %s, %s)",
        (refund_id, actor, from_state, to_state, Jsonb(detail)))


def _enqueue(conn, refund_id, delay_seconds=0):
    conn.execute(
        "INSERT INTO outbox (refund_id, available_at) "
        "VALUES (%s, now() + make_interval(secs => %s))", (refund_id, delay_seconds))


def request_refund(conn, order: Order, actor: str):
    """Return (refund row or None, created, reason). Safe to call repeatedly."""
    decision, reason = decide(order)
    cur = conn.cursor(row_factory=dict_row)
    with conn.transaction():
        existing = cur.execute(
            "SELECT * FROM refunds WHERE tenant = %s AND order_id = %s",
            (order.tenant, order.order_id)).fetchone()
        if existing:
            return existing, False, "a refund already exists for this order"
        if decision in ("handover", "nothing"):
            return None, False, reason

        state = "ready" if decision == "auto" else "pending_approval"
        row = cur.execute(
            "INSERT INTO refunds (tenant, order_id, amount_bdt, state) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (tenant, order_id) DO NOTHING "
            "RETURNING *",
            (order.tenant, order.order_id, order.total_bdt, state)).fetchone()
        if row is None:  # another request inserted it a moment ago
            row = cur.execute(
                "SELECT * FROM refunds WHERE tenant = %s AND order_id = %s",
                (order.tenant, order.order_id)).fetchone()
            return row, False, "a refund already exists for this order"

        _log(conn, row["id"], actor, None, state, reason=reason,
             order_status=order.status, payment=order.payment,
             amount_bdt=order.total_bdt)
        if state == "ready":
            _enqueue(conn, row["id"])
    return row, True, reason


def review(conn, refund_id, approver: str, approve: bool) -> bool:
    """Approve or reject. False if someone else has already decided."""
    new_state = "ready" if approve else "rejected"
    with conn.transaction():
        changed = conn.execute(
            "UPDATE refunds SET state = %s, updated_at = now() "
            "WHERE id = %s AND state = 'pending_approval' RETURNING id",
            (new_state, refund_id)).fetchone()
        if not changed:
            return False
        _log(conn, refund_id, approver, "pending_approval", new_state)
        if approve:
            _enqueue(conn, refund_id)
    return True


def claim(conn, refund_id, worker: str, lease_seconds: int = 60):
    """Take the right to send this refund, or return None.

    The row is saved as `sending` before any money can move. A worker that takes
    over an expired lease does not know whether the last one paid, so every
    worker must ask the provider before sending.
    """
    with conn.transaction():
        row = conn.cursor(row_factory=dict_row).execute(
            "UPDATE refunds SET state = 'sending', claimed_by = %s, "
            "  lease_expires_at = now() + make_interval(secs => %s), "
            "  attempts = attempts + 1, updated_at = now() "
            "WHERE id = %s AND (state = 'ready' "
            "  OR (state = 'sending' AND lease_expires_at < now())) RETURNING *",
            (worker, lease_seconds, refund_id)).fetchone()
        if row:
            _log(conn, refund_id, worker, None, "sending", attempt=row["attempts"])
    return row


def mark_succeeded(conn, refund_id, actor: str, provider_refund_id: str) -> bool:
    """Record that the money moved. Accepted even from a worker whose lease
    expired, because it is a fact about the provider, not a claim on the row."""
    with conn.transaction():
        changed = conn.execute(
            "UPDATE refunds SET state = 'succeeded', provider_refund_id = %s, "
            "  claimed_by = NULL, lease_expires_at = NULL, updated_at = now() "
            "WHERE id = %s AND state IN ('ready', 'sending', 'needs_human') "
            "RETURNING id", (provider_refund_id, refund_id)).fetchone()
        if changed:
            _log(conn, refund_id, actor, None, "succeeded",
                 provider_refund_id=provider_refund_id)
    return bool(changed)


def release(conn, refund_id, worker: str, error: str, delay_seconds: int) -> str | None:
    """Give up this attempt. Retries later, or hands over after MAX_ATTEMPTS."""
    with conn.transaction():
        changed = conn.execute(
            "UPDATE refunds SET claimed_by = NULL, lease_expires_at = NULL, "
            "  state = CASE WHEN attempts >= %s THEN 'needs_human' ELSE 'ready' END, "
            "  updated_at = now() "
            "WHERE id = %s AND state = 'sending' AND claimed_by = %s RETURNING state",
            (MAX_ATTEMPTS, refund_id, worker)).fetchone()
        if not changed:
            return None
        state = changed[0]
        _log(conn, refund_id, worker, "sending", state, error=error)
        if state == "ready":
            _enqueue(conn, refund_id, delay_seconds)
    return state


def hand_over(conn, refund_id, worker: str, reason: str) -> bool:
    """Stop retrying: something is wrong that only a person can sort out."""
    with conn.transaction():
        changed = conn.execute(
            "UPDATE refunds SET state = 'needs_human', claimed_by = NULL, "
            "  lease_expires_at = NULL, updated_at = now() "
            "WHERE id = %s AND state = 'sending' AND claimed_by = %s RETURNING id",
            (refund_id, worker)).fetchone()
        if changed:
            _log(conn, refund_id, worker, "sending", "needs_human", error=reason)
    return bool(changed)


def requeue_stuck(conn) -> int:
    """Queue again any refund that nothing is going to pick up.

    That is one whose worker died while sending it, or one still `ready` five
    minutes after its message was published, so the message must be lost.
    """
    with conn.transaction():
        return conn.execute(
            "INSERT INTO outbox (refund_id) SELECT r.id FROM refunds r "
            "WHERE ((r.state = 'sending' AND r.lease_expires_at < now()) "
            "    OR (r.state = 'ready' AND r.updated_at < now() - interval '5 minutes')) "
            "AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.refund_id = r.id "
            "  AND (o.published_at IS NULL "
            "    OR o.published_at > now() - interval '10 seconds'))").rowcount
