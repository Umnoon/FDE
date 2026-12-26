"""Figures and alerts per brand for the dashboard. Read-only."""
from psycopg.rows import dict_row

from app.conversation import actions

P95_MS = 8000
COST_USD = 0.005
FALLBACK_SHARE = 0.2
APPROVAL_HOURS = 4

MESSAGES = """
SELECT count(*) AS messages,
       coalesce(sum(cost_usd), 0)::float AS cost_usd,
       coalesce(avg(cost_usd), 0)::float AS cost_per_message,
       coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms), 0)::int AS p50_ms,
       coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms), 0)::int AS p95_ms,
       count(*) FILTER (WHERE decided_by = 'rules') AS model_fallbacks
FROM events WHERE tenant = %s AND at > now() - interval '24 hours'"""

REFUNDS = """
SELECT count(*) FILTER (WHERE state = 'pending_approval') AS pending_approvals,
       coalesce(sum(amount_bdt) FILTER (WHERE state = 'pending_approval'), 0)::int AS pending_bdt,
       coalesce(extract(epoch FROM now() - min(created_at)
                FILTER (WHERE state = 'pending_approval')) / 3600, 0)::float AS oldest_pending_hours,
       count(*) FILTER (WHERE state = 'needs_human') AS needs_human,
       count(*) FILTER (WHERE state IN ('ready', 'sending')
                        AND updated_at < now() - interval '5 minutes') AS stuck
FROM refunds WHERE tenant = %s"""

PAYMENT_ERRORS = """
SELECT count(*) AS payment_errors FROM refund_events e JOIN refunds r ON r.id = e.refund_id
WHERE r.tenant = %s AND e.detail ? 'error' AND e.at > now() - interval '24 hours'"""

HANDOVERS = """
SELECT count(*) AS open_handovers FROM handovers WHERE tenant = %s AND resolved_at IS NULL"""


def alerts(b: dict) -> list[str]:
    found = []
    if b["failed_requests"]:
        found.append(f"{b['failed_requests']} requests failed since the server started")
    if b["needs_human"]:
        found.append(f"{b['needs_human']} refunds could not be completed and need a person")
    if b["stuck"]:
        found.append(f"{b['stuck']} approved refunds unpaid for over 5 minutes: check the worker")
    if b["oldest_pending_hours"] > APPROVAL_HOURS:
        found.append(f"an approval has waited over {APPROVAL_HOURS} hours")
    if b["messages"] >= 5 and b["model_fallbacks"] / b["messages"] > FALLBACK_SHARE:
        found.append("the model is failing: many messages use keyword rules")
    if b["messages"] >= 5 and b["p95_ms"] > P95_MS:
        found.append(f"slow replies: 95th percentile over {P95_MS / 1000:.0f} s")
    if b["cost_per_message"] > COST_USD:
        found.append(f"cost per message over USD {COST_USD}")
    return found


def collect(conn, failures: dict) -> dict:
    cur = conn.cursor(row_factory=dict_row)
    brands = {}
    for tenant in sorted(actions.DEFAULT_RULES):
        brand = {"failed_requests": failures.get(tenant, 0)}
        for sql in (MESSAGES, REFUNDS, PAYMENT_ERRORS, HANDOVERS):
            brand.update(cur.execute(sql, (tenant,)).fetchone())
        brand["alerts"] = alerts(brand)
        brands[tenant] = brand
    return {"window": "messages, cost, speed and payment errors: last 24 hours",
            "brands": brands}
