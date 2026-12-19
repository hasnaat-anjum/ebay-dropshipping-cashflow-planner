import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from cashflow_planner.importers import import_orders_csv
from cashflow_planner.models import demo_plan
from cashflow_planner.store import PlanStore, StoreError

SAMPLE = """Order ID,Sale Date,Sale Price,Shipping Charged,Supplier Cost,eBay Fees,Status
A1,2026-12-01,$29.99,0,$17.00,$4.27,shipped
A2,2026-12-01,"$1,029.99",4.99,600,140.00,shipped
A3,2026-12-02,29.99,0,17.00,4.27,refunded
A4,2026-12-03,29.99,0,17.00,4.27,cancelled
A1,2026-12-01,$29.99,0,$17.00,$4.27,shipped
A5,not-a-date,29.99,0,17.00,4.27,shipped
A6,2026-12-03,abc,0,17.00,4.27,shipped
"""


class TestImport(unittest.TestCase):
    def setUp(self):
        self.result = import_orders_csv(SAMPLE)

    def test_counts_dedupe_cancelled_errors(self):
        r = self.result
        self.assertEqual(r.duplicates, 1)
        self.assertEqual(r.cancelled, 1)
        self.assertEqual(len(r.errors), 2)
        self.assertEqual(r.count, 3)  # A1, A2, A3 (A4 cancelled excluded)

    def test_tolerant_money(self):
        a2 = [o for o in self.result.orders if o.order_id == "A2"][0]
        self.assertEqual(a2.sale_price, 102999)
        self.assertEqual(a2.shipping_charged, 499)

    def test_averages_and_pace(self):
        r = self.result
        self.assertEqual(r.span_days, 3)
        self.assertEqual(r.orders_per_day, 1.0)
        self.assertGreater(r.avg_sale_price, 2999)
        self.assertEqual(r.refund_rate_pct, 33.33)

    def test_implied_fee_pct(self):
        self.assertGreater(self.result.implied_fee_pct, 0)
        self.assertLess(self.result.implied_fee_pct, 20)

    def test_alias_headers(self):
        csv_text = ("order number,order date,total,cost,fees,order status\n"
                    "X1,2026-12-01,50.00,30.00,6.00,completed\n")
        r = import_orders_csv(csv_text)
        self.assertEqual(r.count, 1)
        self.assertEqual(r.avg_sale_price, 5000)
        self.assertEqual(r.avg_supplier_cost, 3000)

    def test_missing_required_column(self):
        with self.assertRaises(ValueError):
            import_orders_csv("foo,bar\n1,2\n")

    def test_no_header(self):
        with self.assertRaises(ValueError):
            import_orders_csv("")

    def test_pending_payouts(self):
        pending = self.result.pending_payouts(21, date(2026, 12, 10))
        ids = [oid for _, _, oid in pending]
        self.assertIn("A1", ids)
        self.assertNotIn("A3", ids)  # refunded
        self.assertNotIn("A4", ids)  # cancelled
        when = [d for d, _, oid in pending if oid == "A1"][0]
        self.assertEqual(when, date(2026, 12, 22))

    def test_pending_excludes_already_paid(self):
        pending = self.result.pending_payouts(2, date(2026, 12, 10))
        self.assertEqual(pending, [])

    def test_to_plan_from_actuals(self):
        plan = self.result.to_plan(payout_delay_days=21)
        self.assertEqual(plan.orders_per_day, 1.0)
        self.assertEqual(plan.payout_delay_days, 21)
        self.assertEqual(plan.fee_fixed, 0)  # fees folded into fee_pct
        self.assertGreater(plan.sale_price, 0)

    def test_to_plan_empty_raises(self):
        empty = import_orders_csv("date,price\n")
        self.assertEqual(empty.count, 0)
        with self.assertRaises(ValueError):
            empty.to_plan()

    def test_dedupe_without_order_id(self):
        csv_text = ("date,price,cost\n2026-12-01,10,5\n"
                    "2026-12-01,10,5\n2026-12-02,10,5\n")
        r = import_orders_csv(csv_text)
        self.assertEqual(r.duplicates, 1)
        self.assertEqual(r.count, 2)

    def test_date_formats(self):
        csv_text = ("date,price\n01/12/2026,10\n2026/12/02,10\n"
                    "Dec 3, 2026,10\n")
        # "Dec 3, 2026" contains a comma, so quote it properly:
        csv_text = ('date,price\n01/12/2026,10\n2026/12/02,10\n'
                    '"Dec 3, 2026",10\n')
        r = import_orders_csv(csv_text)
        self.assertEqual(r.count, 3)
        self.assertEqual(r.errors, [])


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "plans.json"
        self.store = PlanStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_get_list_delete(self):
        self.store.save("demo", demo_plan())
        self.assertEqual([e["name"] for e in self.store.list()], ["demo"])
        loaded = self.store.get("demo")
        self.assertEqual(loaded.sale_price, 2999)
        self.store.delete("demo")
        self.assertEqual(self.store.list(), [])

    def test_get_missing(self):
        with self.assertRaises(StoreError):
            self.store.get("nope")

    def test_delete_missing(self):
        with self.assertRaises(StoreError):
            self.store.delete("nope")

    def test_empty_name_rejected(self):
        with self.assertRaises(StoreError):
            self.store.save("  ", demo_plan())

    def test_backup_created_and_used(self):
        self.store.save("one", demo_plan())
        self.store.save("two", demo_plan())
        backup = self.path.with_suffix(".json.bak")
        self.assertTrue(backup.exists())
        self.path.write_text("{corrupt", encoding="utf-8")
        names = [e["name"] for e in self.store.list()]
        self.assertEqual(names, ["one"])  # fell back to backup

    def test_history_recorded(self):
        self.store.save("demo", demo_plan())
        self.store.delete("demo")
        actions = [h["action"] for h in self.store.history()]
        self.assertEqual(actions, ["save", "delete"])

    def test_store_file_is_valid_json(self):
        self.store.save("demo", demo_plan())
        data = json.loads(self.path.read_text())
        self.assertEqual(data["version"], 1)
        self.assertIn("demo", data["plans"])

    def test_overwrite_same_name(self):
        self.store.save("demo", demo_plan())
        self.store.save("demo", demo_plan().with_changes(orders_per_day=9))
        self.assertEqual(self.store.get("demo").orders_per_day, 9)
        self.assertEqual(len(self.store.list()), 1)


if __name__ == "__main__":
    unittest.main()
