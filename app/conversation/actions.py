"""What a customer may ask for.

`Customer` must be built from the message envelope (`tenant` and `from`), never
from message text or model output. Every query is limited to that brand and
phone, so an order belonging to anyone else does not exist as far as this module
can tell.

`actor` is the ID of the event being handled, for the audit trail.
"""
from dataclasses import dataclass

from psycopg.rows import dict_row

from app.refunds import ledger
from app.data.orders import Order, normalise_phone

# Only what a brand's policy actually says. Anything it does not cover goes to a
# person. These are the first version of each brand's rules; later versions are
# stored in the database (see policies.py).
# "cancel": payment method ("*" for any) -> statuses that may be cancelled.
DEFAULT_RULES = {
    "bytekart": {"cancel": {"*": ["placed", "packed"]},
                 "address": ["placed", "packed"]},
    "greenleaf": {"cancel": {"COD": ["placed", "packed", "shipped"]}},
    "aurora": {},
}


@dataclass(frozen=True)
class Customer:
    tenant: str
    phone: str

    @classmethod
    def from_event(cls, tenant: str, sender: str) -> "Customer | None":
        phone = normalise_phone(sender)
        return cls(tenant, phone) if phone else None


@dataclass(frozen=True)
class Result:
    outcome: str   # done | unchanged | refused | handover | not_found
    reason: str
    order: Order | None = None
    refund: dict | None = None


def seed_orders(conn, orders):
    with conn.transaction():
        for o in orders:
            conn.execute(
                "INSERT INTO orders (tenant, order_id, phone, item, qty, total_bdt, "
                "  order_date, status, payment, flags) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT DO NOTHING",
                (o.tenant, o.order_id, o.phone, o.item, o.qty, o.total_bdt,
                 o.order_date, o.status, o.payment, sorted(o.flags - {"cancelled_here"})))


def _select(conn, customer: Customer, order_id: str | None = None, lock=False):
    """The only place orders are read."""
    sql = "SELECT * FROM orders WHERE tenant = %s AND phone = %s"
    params = [customer.tenant, customer.phone]
    if order_id is not None:
        sql += " AND order_id = %s"
        params.append(order_id.strip().upper())
    sql += " ORDER BY order_id" + (" FOR UPDATE" if lock else "")
    rows = conn.cursor(row_factory=dict_row).execute(sql, params).fetchall()
    for row in rows:
        del row["address"]
        flags = set(row["flags"])
        if row.pop("cancelled_at"):
            flags.add("cancelled_here")
        row["flags"] = frozenset(flags)
    return [Order(**row) for row in rows]


def _record(conn, actor, customer, action, order_id, result: Result) -> Result:
    conn.execute(
        "INSERT INTO action_log (actor, tenant, phone, order_id, action, outcome, "
        "reason) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (actor, customer.tenant, customer.phone, order_id or "", action,
         result.outcome, result.reason))
    return result


def _open_ticket(conn, customer, order_id, reason):
    conn.execute(
        "INSERT INTO handovers (tenant, phone, order_id, reason) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (customer.tenant, customer.phone, order_id or "", reason))


def _on_own_order(conn, customer, actor, action, order_id, decide) -> Result:
    """Lock the customer's order, apply `decide`, and record what happened."""
    with conn.transaction():
        found = _select(conn, customer, order_id, lock=True)
        if not found:
            # Same answer for "no such order" and "someone else's order".
            result = Result("not_found", "no such order for this customer")
        else:
            result = decide(found[0])
            if result.outcome == "handover":
                _open_ticket(conn, customer, found[0].order_id, result.reason)
        return _record(conn, actor, customer, action,
                       found[0].order_id if found else None, result)


def my_orders(conn, customer: Customer, actor: str) -> list[Order]:
    with conn.transaction():
        orders = _select(conn, customer)
        _record(conn, actor, customer, "list", None,
                Result("done", f"{len(orders)} order(s)"))
    return orders


def lookup(conn, customer: Customer, order_id: str, actor: str) -> Result:
    return _on_own_order(conn, customer, actor, "lookup", order_id,
                         lambda order: Result("done", "found", order))


def cancel(conn, customer: Customer, order_id: str, actor: str,
           rules: dict | None = None) -> Result:
    if rules is None:
        rules = DEFAULT_RULES.get(customer.tenant, {})

    def decide(order):
        by_payment = rules.get("cancel", {})
        allowed = by_payment.get(order.payment) or by_payment.get("*")
        if order.status == "cancelled":
            return Result("unchanged", "already cancelled", order)
        if order.status is None:
            return Result("handover", "the order status is unknown", order)
        if order.status == "delivered":
            return Result("refused", "already delivered", order)
        if allowed is None:
            return Result("handover", "the brand policy does not cover this", order)
        if order.status not in allowed:
            return Result("refused", f"already {order.status}", order)

        conn.execute("UPDATE orders SET status = 'cancelled', "
                     "cancelled_at = now() WHERE tenant = %s AND order_id = %s",
                     (order.tenant, order.order_id))
        updated = _select(conn, customer, order.order_id)[0]
        # Same transaction, so a crash cannot cancel and forget the refund.
        refund = None
        if updated.payment != "COD":
            refund, _, reason = ledger.request_refund(conn, updated, actor)
            if refund is None:
                _open_ticket(conn, customer, updated.order_id, reason)
        return Result("done", "cancelled", updated, refund)

    return _on_own_order(conn, customer, actor, "cancel", order_id, decide)


def change_address(conn, customer: Customer, order_id: str, address: str,
                   actor: str, rules: dict | None = None) -> Result:
    address = " ".join(address.split())
    if rules is None:
        rules = DEFAULT_RULES.get(customer.tenant, {})

    def decide(order):
        allowed = rules.get("address")
        if order.status in ("cancelled", "delivered"):
            return Result("refused", f"already {order.status}", order)
        if order.status is None:
            return Result("handover", "the order status is unknown", order)
        if allowed is None:
            return Result("handover", "the brand policy does not cover this", order)
        if order.status not in allowed:
            return Result("refused", f"already {order.status}", order)
        if not 5 <= len(address) <= 300:
            return Result("refused", "that does not look like an address", order)
        changed = conn.execute(
            "UPDATE orders SET address = %s WHERE tenant = %s AND order_id = %s "
            "AND address IS DISTINCT FROM %s",
            (address, order.tenant, order.order_id, address)).rowcount
        return Result("done" if changed else "unchanged", "address saved", order)

    return _on_own_order(conn, customer, actor, "change_address", order_id, decide)


def request_refund(conn, customer: Customer, order_id: str, actor: str) -> Result:
    def decide(order):
        refund, created, reason = ledger.request_refund(conn, order, actor)
        if refund is None:
            outcome = "handover" if ledger.decide(order)[0] == "handover" else "refused"
            return Result(outcome, reason, order)
        if refund["state"] in ("rejected", "needs_human"):
            return Result("handover", f"refund is {refund['state']}", order, refund)
        return Result("done" if created else "unchanged", reason, order, refund)

    return _on_own_order(conn, customer, actor, "refund", order_id, decide)


def hand_over(conn, customer: Customer, reason: str, actor: str) -> Result:
    with conn.transaction():
        _open_ticket(conn, customer, None, reason)
        return _record(conn, actor, customer, "handover", None,
                       Result("handover", reason))
