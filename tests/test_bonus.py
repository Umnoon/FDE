"""Photo, voice and dashboard. The models are replaced, so no key is needed."""
import base64
import unittest
from unittest import mock

from app.ai import llm, media
from app.conversation import actions, agent, policies
from app.dashboard import metrics
from app.data.orders import load_orders
from app import config
from tests.test_ledger import LedgerDatabase

ORDERS = list(load_orders(config.DATA / "orders.csv")[0].values())
JPEG = base64.b64encode(b"\xff\xd8\xff" + b"0" * 50).decode()
OGG = base64.b64encode(b"OggS" + b"0" * 50).decode()


def classified(intent):
    return lambda text, usage: ({"intent": intent, "language": "en", "address": None,
                                 "order_ids": ["ORD-2003"] if intent == "cancel" else ["ORD-2001"]}, "model")


class Bonus(LedgerDatabase):
    def setUp(self):
        super().setUp()
        actions.seed_orders(self.conn, ORDERS)
        policies.seed(self.conn)

    def event(self, tenant="aurora", **extra):
        return {"event_id": "b1", "tenant": tenant, "from": "01711000001", "seq": 1,
                "sent_at": "2026-12-21T10:00:00+06:00", "text": "refund ORD-2001", **extra}

    def test_a_photo_informs_the_approver_and_approves_nothing(self):
        with mock.patch.object(llm, "classify", classified("refund")), \
             mock.patch.object(llm, "look_at_photo", lambda *a: ("yes", "yes", "model")):
            answer = agent.handle(self.conn, self.event(photo=JPEG))
        self.assertEqual(answer["action"]["refund"]["state"], "pending_approval")
        self.assertEqual(answer["action"]["photo"], {"damage": "yes", "shows_item": "yes"})
        self.assertEqual(self.count("refund_photos"), 1)
        self.assertEqual(self.count("outbox"), 0)

    def test_someone_elses_order_gets_no_photo(self):
        with mock.patch.object(llm, "classify", classified("refund")):
            agent.handle(self.conn, self.event(photo=JPEG) | {"from": "01799999999"})
        self.assertEqual(self.count("refund_photos"), 0)

    def test_cancel_by_voice_goes_to_a_person(self):
        with mock.patch.object(llm, "transcribe", lambda *a: ("cancel ORD-2003", "stt")), \
             mock.patch.object(llm, "classify", classified("cancel")):
            answer = agent.handle(self.conn, self.event("greenleaf", audio=OGG, text=""))
        self.assertEqual(answer["action"]["outcome"], "handover")
        status = self.conn.execute("SELECT status FROM orders WHERE tenant = 'greenleaf' "
                                   "AND order_id = 'ORD-2003'").fetchone()[0]
        self.assertEqual(status, "placed")

    def test_unheard_voice_goes_to_a_person(self):
        with mock.patch.object(llm, "transcribe", lambda *a: None):
            answer = agent.handle(self.conn, self.event(audio=OGG, text=""))
        self.assertEqual(answer["action"], {"type": "voice", "outcome": "handover"})

    def test_attachments_are_judged_by_content(self):
        for bad in ("not base64!", base64.b64encode(b"MZ program").decode()):
            with self.assertRaises(ValueError):
                media.photo(bad)
            with self.assertRaises(ValueError):
                media.audio(bad)

    def test_dashboard_figures_stay_with_their_brand(self):
        with mock.patch.object(llm, "classify", classified("refund")):
            agent.handle(self.conn, self.event())
        brands = metrics.collect(self.conn, {"bytekart": 2})["brands"]
        self.assertEqual(brands["aurora"]["pending_approvals"], 1)
        self.assertEqual(brands["greenleaf"]["pending_approvals"], 0)
        self.assertEqual(brands["greenleaf"]["messages"], 0)
        self.assertIn("2 requests failed", brands["bytekart"]["alerts"][0])


if __name__ == "__main__":
    unittest.main()
