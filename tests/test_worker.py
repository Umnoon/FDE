"""Needs Postgres and RabbitMQ:  docker compose up -d --wait"""
import os
import socket
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path

import pika

from app import worker
from app.refunds import ledger
from app.refunds.payments import NotPaid, Provider, Unknown
from tests.test_ledger import LedgerDatabase, order

ROOT = Path(__file__).resolve().parent.parent
MOCK = ROOT / "FDE data pack" / "fde-data-pack" / "mock_payments.py"


class FakeProvider:
    """Behaves as told, so each failure can be tested on its own."""

    def __init__(self, *script):
        self.script, self.paid, self.sends = list(script), [], 0

    def find(self, tenant, order_id):
        return [r for r in self.paid if (r["tenant"], r["order_id"]) == (tenant, order_id)]

    def send(self, tenant, order_id, amount_bdt, key):
        self.sends += 1
        step = self.script.pop(0) if self.script else "ok"
        if step == "fail":
            raise NotPaid("HTTP 500")
        if step == "lost":
            raise Unknown("timeout")
        self.paid.append({"tenant": tenant, "order_id": order_id,
                          "amount_bdt": amount_bdt, "refund_id": f"p{self.sends}"})
        if step == "paid_but_late":
            raise Unknown("timeout")
        return f"p{self.sends}"


class ProcessTests(LedgerDatabase):
    def new_refund(self):
        return ledger.request_refund(self.conn, order(), "e1")[0]["id"]

    def run_once(self, refund_id, provider):
        return worker.process(self.conn, refund_id, "w1", provider)

    def test_timeout_after_paying_is_not_paid_again(self):
        refund_id, provider = self.new_refund(), FakeProvider("paid_but_late")
        self.assertEqual(self.run_once(refund_id, provider), "succeeded")
        self.assertEqual(self.run_once(refund_id, provider), "skipped")
        self.assertEqual(provider.sends, 1)

    def test_failure_is_retried(self):
        refund_id, provider = self.new_refund(), FakeProvider("fail", "lost")
        results = [self.run_once(refund_id, provider) for _ in range(3)]
        self.assertEqual(results, ["ready", "ready", "succeeded"])
        self.assertEqual(len(provider.paid), 1)

    def test_payment_made_by_a_dead_worker_is_found_not_repeated(self):
        refund_id, provider = self.new_refund(), FakeProvider()
        refund = ledger.claim(self.conn, refund_id, "dead")
        provider.send("aurora", "ORD-1", 1500, ledger.idempotency_key(refund))
        self.expire_lease(refund_id)
        self.assertEqual(self.run_once(refund_id, provider), "succeeded")
        self.assertEqual(provider.sends, 1)

    def test_a_different_amount_at_the_provider_goes_to_a_human(self):
        refund_id, provider = self.new_refund(), FakeProvider()
        provider.send("aurora", "ORD-1", 99, "other-system")
        self.assertEqual(self.run_once(refund_id, provider), "needs_human")
        self.assertEqual(provider.sends, 1)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class RealMockTests(LedgerDatabase):
    """Real worker processes, real RabbitMQ and the client's unchanged mock."""

    def setUp(self):
        super().setUp()
        port = free_port()
        self.queue = f"test-{uuid.uuid4().hex}"
        self.provider = Provider(f"http://127.0.0.1:{port}")
        self.processes = []
        self.env = dict(
            os.environ, PGOPTIONS=f"-c search_path={self.schema}",
            QUEUE_NAME=self.queue, PAYMENTS_URL=self.provider.base_url,
            PAYMENT_TIMEOUT="1", LEASE_SECONDS="5", BACKOFF_SECONDS="0.2")
        self.start([sys.executable, str(MOCK)], PORT=str(port))
        self.wait_for(lambda: self.reachable(port), 10)

    def tearDown(self):
        for p in self.processes:
            p.kill()
            p.wait()
        with pika.BlockingConnection(pika.URLParameters(worker.RABBITMQ_URL)) as mq:
            mq.channel().queue_delete(self.queue)
        super().tearDown()

    def start(self, command, **extra):
        process = subprocess.Popen(
            command, cwd=ROOT, env={**self.env, **extra},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.processes.append(process)
        return process

    def start_worker(self):
        return self.start([sys.executable, "-m", "app.worker"])

    def reachable(self, port):
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", port)) == 0

    def wait_for(self, condition, seconds):
        end = time.monotonic() + seconds
        while not condition():
            if time.monotonic() > end:
                self.fail("timed out")
            time.sleep(0.05)

    def states(self):
        return [r[0] for r in self.conn.execute("SELECT state FROM refunds").fetchall()]

    def request(self, count):
        for n in range(count):
            ledger.request_refund(self.conn, order(f"ORD-{n}"), f"e{n}")

    def assert_each_paid_at_most_once(self, count):
        for n in range(count):
            paid = len(self.provider.find("aurora", f"ORD-{n}"))
            state = self.conn.execute(
                "SELECT state FROM refunds WHERE order_id = %s", (f"ORD-{n}",)
            ).fetchone()[0]
            self.assertLessEqual(paid, 1, f"ORD-{n} paid {paid} times")
            if state == "succeeded":
                self.assertEqual(paid, 1, f"ORD-{n} marked paid but was not")

    def finished(self):
        return set(self.states()) <= {"succeeded", "needs_human"}

    def test_two_workers_pay_each_order_once(self):
        self.request(30)
        self.start_worker()
        self.start_worker()
        self.wait_for(self.finished, 120)
        self.assert_each_paid_at_most_once(30)

    def test_killed_worker_is_recovered(self):
        self.request(20)
        first = self.start_worker()
        self.wait_for(lambda: "succeeded" in self.states()
                      and "sending" in self.states(), 30)
        first.kill()  # no chance to clean up
        first.wait()
        self.assertFalse(self.finished())
        self.start_worker()
        self.wait_for(self.finished, 120)
        self.assert_each_paid_at_most_once(20)


if __name__ == "__main__":
    unittest.main()
