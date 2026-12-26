"""HTTP API.  Run: python -m app.server

POST /webhook                          one line of events.jsonl
GET  /healthz
Approver only (Authorization: Bearer <token>):
GET  /approvals                        refunds waiting for a decision
POST /refunds/<id>/approve | reject
GET  /audit?tenant=..&event_id=..  or  &order_id=..
GET  /refunds/<id>/photo               the customer's latest photo
GET  /metrics                          figures and alerts per brand
POST /policies                         {tenant, effective_from, body, rules}

GET  /dashboard                        a page that shows the above; asks for a token

A webhook line may also carry "photo" or "audio", as base64.
"""
import hmac
import json
import logging
import re
from collections import Counter
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import config
from app.ai import llm
from app.conversation import actions, agent, policies
from app.dashboard import metrics
from app.refunds import ledger
from app.data.orders import load_orders
from app.conversation.replies import say

log = logging.getLogger("server")
PAGE = config.ROOT / "app" / "dashboard" / "page.html"


def make_pool(url=None, **kwargs) -> ConnectionPool:
    pool = ConnectionPool(url or config.DATABASE_URL, min_size=2,
                          max_size=int(config.get("POOL_SIZE", "60")),
                          timeout=20, kwargs={"autocommit": True, **kwargs})
    with pool.connection() as conn:
        ledger.create_tables(conn)
        actions.seed_orders(conn, load_orders(config.DATA / "orders.csv")[0].values())
        policies.seed(conn)
    return pool


def approver_for(header: str) -> str | None:
    """APPROVER_TOKENS is "name:token,name:token", so the audit names a person."""
    token = header.removeprefix("Bearer ").strip()
    for pair in config.get("APPROVER_TOKENS").split(","):
        name, _, expected = pair.partition(":")
        if expected and hmac.compare_digest(token.encode(), expected.encode()):
            return name
    return None


def audit(conn, tenant, event_id=None, order_id=None) -> dict:
    cur = conn.cursor(row_factory=dict_row)
    refunds = []
    if event_id:
        events = cur.execute("SELECT * FROM events WHERE tenant = %s AND event_id = %s",
                             (tenant, event_id)).fetchall()
        steps = cur.execute("SELECT * FROM action_log WHERE actor = %s ORDER BY id",
                            (f"{tenant}/{event_id}",)).fetchall()
        order_ids = [s["order_id"] for s in steps if s["order_id"]]
    else:
        steps = cur.execute(
            "SELECT * FROM action_log WHERE tenant = %s AND order_id = %s ORDER BY id",
            (tenant, order_id)).fetchall()
        events = cur.execute(
            "SELECT * FROM events WHERE tenant = %s AND event_id = ANY(%s) ORDER BY at",
            (tenant, [s["actor"].split("/", 1)[-1] for s in steps])).fetchall()
        order_ids = [order_id]
    for row in cur.execute("SELECT * FROM refunds WHERE tenant = %s AND order_id = ANY(%s)",
                           (tenant, order_ids)).fetchall():
        row["history"] = cur.execute(
            "SELECT * FROM refund_events WHERE refund_id = %s ORDER BY id",
            (row["id"],)).fetchall()
        row["photos"] = cur.execute(
            "SELECT sha256, damage, shows_item, model, at FROM refund_photos "
            "WHERE refund_id = %s ORDER BY at", (row["id"],)).fetchall()
        refunds.append(row)
    return {"messages": events, "actions": steps, "refunds": refunds}


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def send(self, code: int, body):
        data = json.dumps(body, default=str, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, content_type: str, data: bytes):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; img-src blob:")
        self.end_headers()
        self.wfile.write(data)

    def body(self, limit=20_000) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= limit:
            raise ValueError("body missing or too large")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def route(self, method):
        url = urlparse(self.path)
        event = None
        try:
            if method == "GET" and url.path == "/healthz":
                with self.server.pool.connection() as conn:
                    conn.execute("SELECT 1")
                return self.send(200, {"ok": True, "model": bool(llm.providers())})
            if method == "GET" and url.path == "/dashboard":
                return self.send_file("text/html; charset=utf-8", PAGE.read_bytes())
            if method == "POST" and url.path == "/webhook":
                event = self.body(6_000_000)  # room for a photo
                with self.server.pool.connection() as conn:
                    return self.send(200, agent.handle(conn, event))
            self.admin(method, url)
        except (agent.BadEvent, ValueError, KeyError, TypeError) as e:
            self.send(400, {"error": str(e)})
        except Exception:
            log.exception("request failed")
            tenant = str(event.get("tenant")) if event else ""
            if tenant in actions.DEFAULT_RULES:
                self.server.failures[tenant] += 1
            text = event.get("text") if event else None
            language = llm.guess_language(str(text or ""))
            # 503 so the channel delivers the message again.
            self.send(503, {"error": "temporarily unavailable",
                            "reply": say("unavailable", language)})

    def admin(self, method, url):
        approver = approver_for(self.headers.get("Authorization", ""))
        if approver is None:
            return self.send(401, {"error": "approver token required"})
        decision = re.fullmatch(r"/refunds/(\d{1,18})/(approve|reject)", url.path)
        with self.server.pool.connection() as conn:
            if method == "GET" and url.path == "/approvals":
                rows = conn.cursor(row_factory=dict_row).execute(
                    "SELECT r.id, r.tenant, r.order_id, r.amount_bdt, r.created_at, "
                    "o.item, o.status, o.payment, o.phone, "
                    "p.damage AS photo_damage, p.shows_item AS photo_shows_item FROM refunds r "
                    "JOIN orders o USING (tenant, order_id) "
                    "LEFT JOIN LATERAL (SELECT damage, shows_item FROM refund_photos "
                    "WHERE refund_id = r.id ORDER BY at DESC LIMIT 1) p ON true "
                    "WHERE r.state = 'pending_approval' ORDER BY r.id").fetchall()
                return self.send(200, {"pending": rows})
            if method == "POST" and decision:
                refund_id, verb = int(decision[1]), decision[2]
                if ledger.review(conn, refund_id, approver, verb == "approve"):
                    return self.send(200, {"refund": ledger.get(conn, refund_id)})
                return self.send(409, {"error": "no pending refund with that ID; "
                                                "it may already be decided"})
            if method == "GET" and url.path == "/metrics":
                return self.send(200, metrics.collect(conn, dict(self.server.failures)))
            photo = re.fullmatch(r"/refunds/(\d{1,18})/photo", url.path)
            if method == "GET" and photo:
                row = conn.execute("SELECT mime, image FROM refund_photos WHERE refund_id = %s "
                                   "ORDER BY at DESC LIMIT 1", (int(photo[1]),)).fetchone()
                if row:
                    return self.send_file(row[0], bytes(row[1]))
            if method == "GET" and url.path == "/audit":
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if "tenant" not in q or not ({"event_id", "order_id"} & set(q)):
                    return self.send(400, {"error": "need tenant and event_id or order_id"})
                return self.send(200, audit(conn, q["tenant"], q.get("event_id"),
                                            q.get("order_id")))
            if method == "POST" and url.path == "/policies":
                p = self.body()
                if (p["tenant"] not in actions.DEFAULT_RULES or not str(p["body"]).strip()
                        or not policies.validate_rules(p["rules"])):
                    return self.send(400, {"error": "invalid tenant, body or rules"})
                version = policies.add(conn, p["tenant"],
                                       date.fromisoformat(p["effective_from"]),
                                       p["body"], p["rules"], approver)
                return self.send(201, {"version": version})
        self.send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        log.debug(fmt, *args)


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True

    def __init__(self, address, pool):
        super().__init__(address, Handler)
        self.pool = pool
        self.failures = Counter()  # per brand, since this server started


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    port = int(config.get("PORT", "8000"))
    server = Server(("0.0.0.0", port), make_pool())
    log.info("listening on %s", port)
    server.serve_forever()


if __name__ == "__main__":
    main()
