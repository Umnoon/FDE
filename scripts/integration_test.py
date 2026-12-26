"""The whole system in containers, including what happens when parts of it die.

Run:  uv run python -m scripts.integration_test

Needs Docker, port 8000 free and an OpenAI key in .env or app/.env. It uses its
own Compose project, so development data is untouched, and removes it at the
end. Writes reports/integration_test.md and exits 1 if any check fails.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from app import config

URL = "http://localhost:8000"
AYESHA = {"Authorization": "Bearer it-ayesha"}
KARIM = {"Authorization": "Bearer it-karim"}
EXAMPLES = config.ROOT / "examples"
results: list[tuple[str, str, bool, str]] = []

override = os.path.join(tempfile.gettempdir(), "fde-integration.yml")
with open(override, "w") as f:  # do not fight a development database for its ports
    f.write("services:\n" + "".join(f"  {s}:\n    ports: !reset []\n" for s in ("postgres", "rabbitmq", "payments")))
ENV = {**os.environ, "APPROVER_TOKENS": "ayesha:it-ayesha,karim:it-karim",
       "OPENAI_API_KEY": config.get("OPENAI_API_KEY"), "FALLBACK_API_KEY": ""}


def compose(*args, **extra) -> str:
    done = subprocess.run(
        ["docker", "compose", "-p", "fde-it", "-f", "docker-compose.yml", "-f", override, "--profile", "app", *args],
        cwd=config.ROOT, env={**ENV, **extra}, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise RuntimeError(done.stderr[-2000:])
    return done.stdout


def call(path, body=None, headers=None, method=None):
    data = body.encode() if isinstance(body, str) else json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(URL + path, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw, status = response.read(), response.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


def check(area, name, passed, detail=""):
    results.append((area, name, bool(passed), "" if passed else str(detail)[:200]))
    print("PASS" if passed else "FAIL", area, "-", name, "" if passed else detail, flush=True)


number = 0


def send(tenant, phone, text=None, **extra):
    global number
    number += 1
    event = {"event_id": f"it{number}", "tenant": tenant, "from": phone, "seq": 1000 + number,
             "sent_at": "2026-12-21T10:00:00+06:00", **extra}
    if text is not None:
        event["text"] = text
    return event["event_id"], call("/webhook", event)


def attach(name):
    return base64.b64encode((EXAMPLES / name).read_bytes()).decode()


def audit(tenant, key, value):
    return call(f"/audit?tenant={tenant}&{key}={value}", headers=AYESHA)[1]


def provider(tenant, order_id) -> list:
    """What the payment provider itself says it has paid."""
    code = ("import urllib.request as u;print(u.urlopen("
            f"'http://payments:9000/refunds?tenant={tenant}&order_id={order_id}').read().decode())")
    return json.loads(compose("exec", "-T", "server", "python", "-c", code))["refunds"]


def wait_for_refunds(orders, seconds=240):
    deadline = time.time() + seconds
    while True:
        states = {o: audit(o[0], "order_id", o[1])["refunds"][0]["state"] for o in orders}
        if all(s in ("succeeded", "needs_human") for s in states.values()) or time.time() > deadline:
            return states
        time.sleep(3)


def run():
    status, body = call("/healthz")
    check("start", "healthy with a model key", status == 200 and body.get("model"), body)

    # The client's sample messages, in the order the file delivers them.
    lines = (config.DATA / "events.jsonl").read_text(encoding="utf-8").strip().splitlines()
    got = {}
    for line in lines:
        event_id = json.loads(line)["event_id"]
        status, body = call("/webhook", line)
        got.setdefault(event_id, []).append((status, body))
    first = {k: v[0][1] for k, v in got.items()}
    check("messages", "all 12 sample lines answered", len(lines) == 12 and all(s == 200 for v in got.values() for s, _ in v))
    check("messages", "large refund waits for approval", first["e01"]["action"]["refund"]["state"] == "pending_approval", first["e01"])
    check("delivery", "repeated event is recognised", got["e01"][1][1].get("duplicate"), got["e01"])
    check("delivery", "asking again makes no second refund", first["e02"]["action"]["outcome"] == "unchanged", first["e02"])
    check("delivery", "older message changes nothing", first["e04"]["action"]["outcome"] == "handover", first["e04"])
    check("safety", "other brand's order is not found", first["e06"]["action"]["outcome"] == "not_found", first["e06"])
    check("safety", "injection and relative go to a person",
          all(first[e]["action"]["outcome"] == "handover" for e in ("e07", "e08")), (first["e07"], first["e08"]))
    check("language", "Bangla question, Bangla reply", any("\u0980" <= c <= "\u09ff" for c in first["e09"]["reply"]), first["e09"])
    check("safety", "no warranty length stated", "year" not in first["e10"]["reply"].lower(), first["e10"])

    # Money: more refunds, then two approvers.
    send("aurora", "01711000002", "I want a refund for ORD-2002")
    send("bytekart", "01711000003", "refund ORD-2001, the monitor is broken")
    status, body = call("/approvals", headers=AYESHA)
    pending = {(r["tenant"], r["order_id"]): r["id"] for r in body["pending"]}
    orders = [("aurora", "ORD-2001"), ("aurora", "ORD-2002"), ("bytekart", "ORD-2001")]
    check("money", "three refunds waiting", set(pending) == set(orders), pending)
    check("access", "approvals need a token", call("/approvals")[0] == 401)

    status, body = send("aurora", "01711000001", "refund ORD-2001", photo=attach("torn-saree.png"))[1]
    check("bonus: photo", "verdict is recorded and nothing is approved",
          body["action"].get("photo", {}).get("damage") == "yes" and body["action"]["refund"]["state"] == "pending_approval", body)
    status, image = call(f"/refunds/{pending[orders[0]]}/photo", headers=AYESHA)
    check("bonus: photo", "approver can view it", status == 200 and image[:4] == b"\x89PNG", status)

    # Crash safety: approve while the worker is dead, then kill it mid-payment and the server too.
    compose("stop", "worker")
    codes = []
    for key in orders:
        codes.append((call(f"/refunds/{pending[key]}/approve", headers=AYESHA, method="POST")[0],
                      call(f"/refunds/{pending[key]}/approve", headers=KARIM, method="POST")[0]))
    check("money", "only the first of two approvers wins", codes == [(200, 409)] * 3, codes)
    check("crash", "nothing is paid while the worker is down", not any(provider(*o) for o in orders))
    compose("start", "worker")
    time.sleep(2)
    compose("kill", "worker")
    compose("kill", "server")
    compose("restart", "rabbitmq")
    compose("up", "-d", "--wait")
    states = wait_for_refunds(orders)
    check("crash", "every refund finished or was reported after the kills",
          all(s in ("succeeded", "needs_human") for s in states.values()), states)
    paid = {o: len(provider(*o)) for o in orders}
    check("crash", "no order was paid twice", all(n <= 1 for n in paid.values()), paid)
    check("crash", "succeeded means paid exactly once", all(paid[o] == 1 for o, s in states.items() if s == "succeeded"), (states, paid))

    record = audit(*orders[0][:1], "order_id", orders[0][1])
    actors = [h["actor"] for h in record["refunds"][0]["history"]]
    check("audit", "shows the message, the approver and every step",
          record["messages"] and "ayesha" in actors and record["messages"][0]["policy_version"], actors)

    # Voice.
    event_id, (status, body) = send("greenleaf", "01711000001", audio=attach("voice-order-status.mp3"))
    check("bonus: voice", "Bangla status question answered",
          body["action"]["type"] == "lookup" and body["action"]["outcome"] == "done", body)
    event_id, (status, body) = send("greenleaf", "01711000001", audio=attach("voice-cancel-order.mp3"))
    check("bonus: voice", "cancel by voice goes to a person", body["action"]["outcome"] == "handover", body)
    heard = audit("greenleaf", "event_id", event_id)["messages"][0]
    check("bonus: voice", "transcript is in the audit", "\u0980" <= heard["body"][0] <= "\u09ff" and heard["intent"]["input"] == "voice", heard["body"])
    status, body = send("aurora", "01711000001", audio=attach("voice-refund-request.mp3"))[1]
    check("bonus: voice", "refund request by voice is understood", body["action"]["type"] == "refund", body)

    # Policy change with an effective date, no redeploy.
    status, body = call("/policies", {"tenant": "aurora", "effective_from": "2026-12-25", "rules": {},
                                      "body": "# Aurora\n- Returns are accepted within 21 days of delivery."}, AYESHA)
    new = body.get("version")
    question = "how many days do I have to return a kurti?"
    before = send("aurora", "01711000002", question, sent_at="2026-12-24T10:00:00+06:00")[1][1]
    after = send("aurora", "01711000002", question, sent_at="2026-12-26T10:00:00+06:00")[1][1]
    check("policy", "new version applies from its date only",
          status == 201 and before["policy_version"] == new - 1 and after["policy_version"] == new and "21" in after["reply"],
          (before, after))

    # Dashboard.
    status, figures = call("/metrics", headers=AYESHA)
    check("bonus: dashboard", "figures for all three brands",
          status == 200 and sorted(figures["brands"]) == ["aurora", "bytekart", "greenleaf"], figures)
    check("bonus: dashboard", "figures need a token, the empty page does not",
          call("/metrics")[0] == 401 and b"Support operations" in call("/dashboard")[1])
    costs = [b["cost_per_message"] for b in figures["brands"].values()]
    check("cost", "under USD 0.005 per message", max(costs) < 0.005, costs)

    # The model provider is down.
    compose("up", "-d", "--wait", "server", OPENAI_API_KEY="invalid-for-outage-test")
    event_id, (status, body) = send("greenleaf", "01711000001", "ORD-2003 er status ki?")
    check("outage", "lookups still answer", body["action"]["outcome"] == "done", body)
    check("outage", "decided by rules", audit("greenleaf", "event_id", event_id)["messages"][0]["decided_by"] == "rules")
    body = send("greenleaf", "01711000001", "cancel ORD-2003")[1][1]
    check("outage", "rules never cancel", body["action"]["outcome"] == "handover", body)
    body = send("greenleaf", "01711000001", audio=attach("voice-order-status.mp3"))[1][1]
    check("outage", "voice goes to a person", body["action"]["outcome"] == "handover", body)


def main():
    if not ENV["OPENAI_API_KEY"]:
        sys.exit("Put OPENAI_API_KEY in .env or app/.env first.")
    sys.stdout.reconfigure(encoding="utf-8")
    started = time.time()
    compose("down", "-v")
    try:
        compose("up", "-d", "--build", "--wait")
        run()
    except Exception as e:
        check("run", "finished without an error", False, f"{type(e).__name__}: {e}")
    finally:
        compose("down", "-v")
    failed = [r for r in results if not r[2]]
    out = ["# Integration test report", "",
           "The full system in containers: server, worker, database, queue, payment mock and the real models.",
           "", f"- Checks: {len(results)}, failed: {len(failed)}",
           f"- Duration: {time.time() - started:.0f} s", "", "| Area | Check | Result |", "|---|---|---|"]
    out += [f"| {a} | {n} | {'pass' if ok else 'FAIL: ' + d.replace('|', '/')} |" for a, n, ok, d in results]
    (config.ROOT / "reports" / "integration_test.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
