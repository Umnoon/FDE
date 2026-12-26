import tempfile
import unittest
from pathlib import Path

from app.data.orders import load_orders, normalise_phone

SOURCE = (Path(__file__).resolve().parent.parent
          / "FDE data pack" / "fde-data-pack" / "orders.csv")
HEADER = "order_id,tenant,phone,item,qty,total_bdt,order_date,status,payment\n"


class PhoneTests(unittest.TestCase):
    def test_all_formats_give_one_value(self):
        for raw in ("01711000001", "8801711000001", "+8801711000001", "01711-000001"):
            self.assertEqual(normalise_phone(raw), "+8801711000001")

    def test_garbage_is_refused(self):
        for raw in ("", "12345", "017110000011", "+4401711000001"):
            self.assertIsNone(normalise_phone(raw))


class RealExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orders, cls.issues, cls.rows = load_orders(SOURCE)

    def test_only_the_exact_duplicate_is_dropped(self):
        self.assertEqual((self.rows, len(self.orders)), (185, 184))

    def test_a_dropped_row_is_not_reported_twice(self):
        undecided = [i for i in self.issues if i.outcome == "undecided"]
        self.assertEqual(len(undecided), 28)

    def test_same_id_stays_separate_per_brand(self):
        self.assertEqual(self.orders["aurora", "ORD-2001"].total_bdt, 6800)
        self.assertEqual(self.orders["bytekart", "ORD-2001"].total_bdt, 24500)

    def test_doubtful_values_are_not_guessed(self):
        self.assertIsNone(self.orders["aurora", "ORD-1005"].total_bdt)
        self.assertIsNone(self.orders["bytekart", "ORD-1010"].order_date)
        self.assertIsNone(self.orders["aurora", "ORD-1010"].status)


class ConflictTests(unittest.TestCase):
    def test_conflicting_duplicates_load_neither(self):
        row = "ORD-1,aurora,01711000001,Kurti,1,{},2026-12-01,placed,COD\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "orders.csv"
            path.write_text(HEADER + row.format(100) + row.format(200), encoding="utf-8")
            orders, issues, _ = load_orders(path)
        self.assertEqual(orders, {})
        self.assertEqual([i.outcome for i in issues if i.kind == "conflicting duplicate"],
                         ["rejected", "rejected"])


if __name__ == "__main__":
    unittest.main()
