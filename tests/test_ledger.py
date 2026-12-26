"""Needs Postgres:  docker compose up -d --wait"""
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg

from app.refunds import ledger
from app.data.orders import Order

URL = os.environ.get("DATABASE_URL",
                     "postgresql://support:local-dev-only@127.0.0.1:5433/support")


def order(order_id="ORD-1", tenant="aurora", total=1500, status="cancelled",
          payment="bKash", cancelled_here=True):
    flags = {"cancelled_here"} if status == "cancelled" and cancelled_here else set()
    return Order(tenant, order_id, "+8801711000001", "Kurti", 1, total, None,
                 status, payment, frozenset(flags))


class LedgerDatabase(unittest.TestCase):
    """A fresh set of tables for each test. Has no tests of its own."""

    def setUp(self):
        # A private schema per test, so tests never touch development data.
        self.schema = f"test_{uuid.uuid4().hex}"
        with psycopg.connect(URL, autocommit=True) as admin:
            admin.execute(f"CREATE SCHEMA {self.schema}")
        self.conn = self.connect()
        ledger.create_tables(self.conn)

    def tearDown(self):
        self.conn.execute(f"DROP SCHEMA {self.schema} CASCADE")
        self.conn.close()

    def connect(self):
        return psycopg.connect(URL, autocommit=True,
                               options=f"-c search_path={self.schema}")

    def count(self, table):
        return self.conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def at_once(self, n, action):
        """Run action(conn, i) on n separate connections at the same moment."""
        gate = Barrier(n)

        def run(i):
            with self.connect() as conn:
                gate.wait()
                return action(conn, i)

        with ThreadPoolExecutor(n) as pool:
            return list(pool.map(run, range(n)))

    def expire_lease(self, refund_id):
        self.conn.execute("UPDATE refunds SET lease_expires_at = now() - interval "
                          "'1 second' WHERE id = %s", (refund_id,))

class LedgerTests(LedgerDatabase):
    def test_decision_rules(self):
        cases = [
            (order(total=2000), "auto"),
            (order(total=2001), "approval"),
            (order(cancelled_here=False), "approval"),
            (order(status="delivered"), "approval"),
            (order(status="delivered", payment="COD"), "approval"),
            (order(payment="COD"), "nothing"),
            (order(total=None), "handover"),
            (order(status=None), "handover"),
        ]
        for case, expected in cases:
            with self.subTest(case=case):
                self.assertEqual(ledger.decide(case)[0], expected)

    def test_concurrent_requests_create_one_refund(self):
        results = self.at_once(
            20, lambda conn, i: ledger.request_refund(conn, order(), f"event-{i}"))
        self.assertEqual(sum(created for _, created, _ in results), 1)
        self.assertEqual((self.count("refunds"), self.count("outbox")), (1, 1))

    def test_same_order_id_at_two_brands_gives_two_refunds(self):
        ledger.request_refund(self.conn, order(tenant="aurora"), "e1")
        ledger.request_refund(self.conn, order(tenant="bytekart"), "e2")
        self.assertEqual(self.count("refunds"), 2)

    def test_two_approvers_only_one_wins(self):
        row, _, _ = ledger.request_refund(self.conn, order(total=6800), "e1")
        self.assertEqual(self.count("outbox"), 0)  # nothing queued before approval
        won = self.at_once(
            2, lambda conn, i: ledger.review(conn, row["id"], f"boss-{i}", True))
        self.assertEqual(sorted(won), [False, True])
        self.assertEqual(self.count("outbox"), 1)

    def test_two_workers_only_one_claims(self):
        row, _, _ = ledger.request_refund(self.conn, order(), "e1")
        claims = self.at_once(
            5, lambda conn, i: ledger.claim(conn, row["id"], f"worker-{i}"))
        self.assertEqual(sum(c is not None for c in claims), 1)

    def test_dead_workers_refund_is_queued_again_and_taken_over(self):
        row, _, _ = ledger.request_refund(self.conn, order(), "e1")
        self.conn.execute("UPDATE outbox SET published_at = now() - interval '1 minute'")
        ledger.claim(self.conn, row["id"], "worker-1")
        self.assertEqual(ledger.requeue_stuck(self.conn), 0)  # still alive
        self.expire_lease(row["id"])
        self.assertEqual(ledger.requeue_stuck(self.conn), 1)
        self.assertEqual(ledger.requeue_stuck(self.conn), 0)  # not queued twice
        self.assertIsNotNone(ledger.claim(self.conn, row["id"], "worker-2"))
        # The old worker can no longer put it back in the queue...
        self.assertIsNone(ledger.release(self.conn, row["id"], "worker-1", "late", 0))

    def test_succeeded_refund_can_never_be_sent_again(self):
        row, _, _ = ledger.request_refund(self.conn, order(), "e1")
        ledger.claim(self.conn, row["id"], "worker-1")
        self.assertTrue(ledger.mark_succeeded(self.conn, row["id"], "worker-1", "p1"))
        self.assertFalse(ledger.mark_succeeded(self.conn, row["id"], "worker-2", "p2"))
        self.assertIsNone(ledger.claim(self.conn, row["id"], "worker-2"))
        again, created, _ = ledger.request_refund(self.conn, order(), "e2")
        self.assertEqual((again["state"], created), ("succeeded", False))

    def test_repeated_failure_goes_to_a_human(self):
        row, _, _ = ledger.request_refund(self.conn, order(), "e1")
        states = []
        for _ in range(ledger.MAX_ATTEMPTS):
            ledger.claim(self.conn, row["id"], "worker-1")
            states.append(ledger.release(self.conn, row["id"], "worker-1", "500", 0))
        self.assertEqual(states[-2:], ["ready", "needs_human"])
        self.assertIsNone(ledger.claim(self.conn, row["id"], "worker-1"))


if __name__ == "__main__":
    unittest.main()
