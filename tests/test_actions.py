"""Needs Postgres:  docker compose up -d --wait"""
import unittest
from pathlib import Path

from app.conversation import actions
from app.conversation.actions import Customer
from app.data.orders import load_orders
from tests.test_ledger import LedgerDatabase, order

SOURCE = (Path(__file__).resolve().parent.parent
          / "FDE data pack" / "fde-data-pack" / "orders.csv")
PHONE = "+8801711000001"   # the number order() belongs to
ADDRESS = "House 7, Road 11, Banani"


class IsolationTests(LedgerDatabase):
    """Against the client's real export."""

    def setUp(self):
        super().setUp()
        actions.seed_orders(self.conn, load_orders(SOURCE)[0].values())

    def test_another_customers_order_looks_like_a_missing_one(self):
        # e06: this phone owns ORD-2001 at Aurora, but not at ByteKart.
        me = Customer.from_event("bytekart", "+8801711000001")
        theirs = actions.lookup(self.conn, me, "ORD-2001", "e06")
        missing = actions.lookup(self.conn, me, "ORD-9999", "x")
        self.assertEqual(theirs, missing)
        self.assertIsNone(theirs.order)

    def test_no_action_touches_another_customers_order(self):
        stranger = Customer.from_event("bytekart", "+8801799999999")
        results = [
            actions.cancel(self.conn, stranger, "ORD-2001", "e"),
            actions.change_address(self.conn, stranger, "ORD-2001", ADDRESS, "e"),
            actions.request_refund(self.conn, stranger, "ORD-2001", "e")]
        self.assertEqual([r.outcome for r in results], ["not_found"] * 3)
        self.assertEqual(self.count("refunds"), 0)

    def test_list_shows_only_this_brand_and_phone(self):
        me = Customer.from_event("greenleaf", "01711000001")
        found = actions.my_orders(self.conn, me, "e09")
        self.assertEqual([(o.tenant, o.order_id) for o in found],
                         [("greenleaf", "ORD-2003")])

    def test_loading_again_keeps_changes(self):
        owner = Customer.from_event("greenleaf", "01711000001")
        actions.cancel(self.conn, owner, "ORD-2003", "e")
        actions.seed_orders(self.conn, load_orders(SOURCE)[0].values())
        self.assertEqual(actions.lookup(self.conn, owner, "ORD-2003", "e").order.status,
                         "cancelled")


class ActionTests(LedgerDatabase):
    def place(self, **fields):
        placed = order(**{"status": "placed", **fields})
        actions.seed_orders(self.conn, [placed])
        return Customer(placed.tenant, PHONE)

    def test_cancel_follows_each_brands_policy(self):
        cases = [
            ("bytekart", "bKash", "placed", "done"),
            ("bytekart", "bKash", "shipped", "refused"),
            ("greenleaf", "COD", "shipped", "done"),
            ("greenleaf", "card", "placed", "handover"),  # policy is silent
            ("aurora", "COD", "placed", "handover"),      # policy is silent
            ("bytekart", "COD", "delivered", "refused"),
            ("bytekart", "COD", None, "handover"),
        ]
        for number, (tenant, payment, status, expected) in enumerate(cases):
            with self.subTest(tenant=tenant, payment=payment, status=status):
                me = self.place(order_id=f"ORD-{number}", tenant=tenant,
                                payment=payment, status=status)
                result = actions.cancel(self.conn, me, f"ORD-{number}", "e")
                self.assertEqual(result.outcome, expected)

    def test_cancelling_a_prepaid_order_queues_one_refund(self):
        me = self.place(tenant="bytekart")
        results = self.at_once(
            5, lambda conn, i: actions.cancel(conn, me, "ORD-1", f"e{i}"))
        self.assertEqual(sorted(r.outcome for r in results),
                         ["done"] + ["unchanged"] * 4)
        self.assertEqual((self.count("refunds"), self.count("outbox")), (1, 1))

    def test_only_our_own_cancellation_is_refunded_automatically(self):
        ours = self.place(tenant="bytekart")
        self.assertEqual(
            actions.cancel(self.conn, ours, "ORD-1", "e1").refund["state"], "ready")
        # Already cancelled in the export: someone may have refunded it by hand.
        old = self.place(order_id="ORD-2", tenant="bytekart", status="cancelled",
                         cancelled_here=False)
        self.assertEqual(
            actions.request_refund(self.conn, old, "ORD-2", "e2").refund["state"],
            "pending_approval")

    def test_address_changes_only_before_shipping(self):
        me = self.place(tenant="bytekart")
        first = actions.change_address(self.conn, me, "ORD-1", ADDRESS, "e1")
        again = actions.change_address(self.conn, me, "ORD-1", ADDRESS, "e2")
        self.assertEqual((first.outcome, again.outcome), ("done", "unchanged"))
        self.conn.execute("UPDATE orders SET status = 'shipped'")
        late = actions.change_address(self.conn, me, "ORD-1", "Somewhere else", "e3")
        self.assertEqual(late.outcome, "refused")

    def test_repeated_handover_opens_one_ticket(self):
        me = self.place()
        actions.hand_over(self.conn, me, "wants a person", "e1")
        actions.hand_over(self.conn, me, "wants a person", "e2")
        self.assertEqual((self.count("handovers"), self.count("action_log")), (1, 2))


if __name__ == "__main__":
    unittest.main()
