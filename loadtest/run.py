"""Load test over HTTP.  Run: python -m loadtest.run

50 messages at once (40 different, 10 repeats), then two approvers clicking the
same refunds at the same moment.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg

from app import config, server
from app.ai import llm
from app.data.orders import load_orders


def call(url, body=None, token=None, method=None):
    request = urllib.request.Request(
        url, data=None if body is None else json.dumps(body).encode(), method=method,
        headers={"Authorization": f"Bearer {token}"} if token else {})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.load(response), time.monotonic() - started
    except urllib.error.HTTPError as e:
        return e.code, json.load(e), time.monotonic() - started


def at_once(jobs):
    gate = threading.Barrier(len(jobs))

    def run(job):
        gate.wait()
        return job()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


def main():
    os.environ["APPROVER_TOKENS"] = "ayesha:load-a,karim:load-b"
    schema = f"load_{uuid.uuid4().hex}"
    with psycopg.connect(config.DATABASE_URL, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    pool = server.make_pool(options=f"-c search_path={schema}")
    service = server.Server(("127.0.0.1", 0), pool)
    threading.Thread(target=service.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{service.server_address[1]}"
    try:
        orders = [o for o in load_orders(config.DATA / "orders.csv")[0].values()
                  if o.total_bdt and o.status and o.payment != "COD"][:40]
        events = [{"event_id": f"load-{n}", "tenant": o.tenant, "from": o.phone,
                   "seq": n + 1, "sent_at": "2026-12-21T10:00:00+06:00",
                   "text": f"I want a refund for {o.order_id}"}
                  for n, o in enumerate(orders)]
        batch = events + events[:10]
        started = time.monotonic()
        results = at_once([lambda e=e: call(f"{base}/webhook", e) for e in batch])
        wall = time.monotonic() - started

        _, pending, _ = call(f"{base}/approvals", token="load-a")
        ids = [r["id"] for r in pending["pending"]][:20]
        clicks = at_once([lambda i=i, t=t: call(f"{base}/refunds/{i}/approve", token=t, method="POST")
                          for i in ids for t in ("load-a", "load-b")])

        with pool.connection() as conn:
            one = lambda sql: conn.execute(sql).fetchone()[0]
            refunds = one("SELECT count(*) FROM refunds")
            events_saved = one("SELECT count(*) FROM events")
            doubled = one("SELECT count(*) FROM (SELECT 1 FROM refunds GROUP BY tenant, order_id HAVING count(*) > 1) x")
            queued = one("SELECT count(*) - count(DISTINCT refund_id) FROM outbox")
    finally:
        service.shutdown()
        pool.close()
        with psycopg.connect(config.DATABASE_URL, autocommit=True) as admin:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")

    latencies = sorted(r[2] for r in results)
    checks = {
        "All 50 messages answered with HTTP 200": all(r[0] == 200 for r in results),
        "10 repeats recognised": sum(bool(r[1].get("duplicate")) for r in results) == 10,
        "40 events stored": events_saved == 40,
        "No order with two refunds": doubled == 0,
        "One approver wins each refund": sorted(c[0] for c in clicks) == [200] * len(ids) + [409] * len(ids),
        "No refund queued twice": queued == 0,
    }
    model = ", ".join(p[2] for p in llm.providers()) or "none (keyword rules)"
    out = ["# Load test report", "", f"- Model: {model}",
           f"- 50 concurrent messages finished in {wall:.2f} s",
           f"- Latency: median {latencies[25] * 1000:.0f} ms, 95th percentile {latencies[47] * 1000:.0f} ms, "
           f"slowest {latencies[-1] * 1000:.0f} ms",
           f"- Refunds created: {refunds}; approvals raced: {len(ids)} refunds, 2 approvers each",
           "", "| Check | Result |", "|---|---|"]
    out += [f"| {name} | {'pass' if ok else 'FAIL'} |" for name, ok in checks.items()]
    report = "\n".join(out) + "\n"
    (config.ROOT / "reports" / "load_test.md").write_text(report, encoding="utf-8")
    print(report)
    raise SystemExit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    main()
