import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cashflow_planner import cli, engine, reports
from cashflow_planner.models import demo_plan


class TestReports(unittest.TestCase):
    def setUp(self):
        self.sim = engine.simulate(demo_plan(), 90)

    def test_text_report(self):
        text = reports.render_text(self.sim)
        self.assertIn("Required starting capital", text)
        self.assertIn("$2,085.17", text)
        self.assertIn("CRITICAL", text)

    def test_markdown_report(self):
        md = reports.render_markdown(self.sim)
        self.assertIn("# Cash-flow plan:", md)
        self.assertIn("| Day | Orders |", md)
        self.assertIn("not financial advice", md)

    def test_json_report(self):
        data = json.loads(reports.render_json(self.sim))
        self.assertEqual(data["summary"]["required_starting_capital"],
                         2085.17)
        self.assertEqual(data["summary"]["lowest_day"], 21)
        self.assertEqual(len(data["daily"]), 90)
        self.assertTrue(data["summary"]["profit_but_broke"])

    def test_csv_report(self):
        rows = list(csv.DictReader(io.StringIO(reports.render_csv(self.sim))))
        self.assertEqual(len(rows), 90)
        self.assertEqual(rows[20]["day"], "21")
        self.assertEqual(rows[20]["balance"], "-1585.17")

    def test_html_self_contained(self):
        page = reports.render_html(self.sim)
        self.assertIn("<svg", page)
        self.assertIn("lowest -$1,585.17", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)

    def test_html_escapes_plan_name(self):
        plan = demo_plan().with_changes(name="<script>alert(1)</script>")
        page = reports.render_html(engine.simulate(plan, 30))
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)


class TestCli(unittest.TestCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_demo(self):
        code, out, _ = self.run_cli(["demo"])
        self.assertEqual(code, 0)
        self.assertIn("profitable but broke", out.lower())
        self.assertIn("$2,085.17", out)
        self.assertIn("established seller", out)

    def test_simulate_flags(self):
        code, out, _ = self.run_cli([
            "simulate", "--starting-cash", "500", "--orders", "5",
            "--sale-price", "29.99", "--supplier-cost", "17",
            "--payout-preset", "new-seller", "--days", "90"])
        self.assertEqual(code, 0)
        self.assertIn("Lowest balance", out)

    def test_plan_alias_json_format(self):
        code, out, _ = self.run_cli(["plan", "--format", "json",
                                     "--days", "30"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["summary"]["days"], 30)

    def test_scenarios(self):
        code, out, _ = self.run_cli(["scenarios", "--days", "60"])
        self.assertEqual(code, 0)
        for label in ("Conservative", "Aggressive", "Payout in 21 days"):
            self.assertIn(label, out)

    def test_sensitivity(self):
        code, out, _ = self.run_cli(["sensitivity", "--days", "60"])
        self.assertEqual(code, 0)
        self.assertIn("supplier -20%", out)
        self.assertIn("21 days", out)

    def test_safe_orders_and_required_capital(self):
        code, out, _ = self.run_cli(["safe-orders"])
        self.assertEqual(code, 0)
        self.assertIn("1.18 orders/day", out)
        code, out, _ = self.run_cli(["required-capital", "--orders", "5"])
        self.assertEqual(code, 0)
        self.assertIn("$2,085.17", out)
        self.assertIn("short", out)

    def test_invalid_value_friendly_error(self):
        code, _, err = self.run_cli(["simulate", "--payout-delay", "-5"])
        self.assertEqual(code, 2)
        self.assertIn("Error:", err)

    def test_invalid_money_flag(self):
        with self.assertRaises(SystemExit):  # argparse rejects it
            with redirect_stderr(io.StringIO()):
                cli.main(["simulate", "--sale-price", "banana"])

    def test_import_and_forecast(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "orders.csv"
            csv_path.write_text(
                "Order ID,Date,Sale Price,Supplier Cost,Fees,Status\n"
                "A1,2026-12-01,29.99,17.00,4.27,shipped\n"
                "A2,2026-12-02,29.99,17.00,4.27,shipped\n"
                "A3,2026-12-03,29.99,17.00,4.27,shipped\n")
            code, out, _ = self.run_cli(
                ["import-orders", str(csv_path), "--as-of", "2026-12-10"])
            self.assertEqual(code, 0)
            self.assertIn("Imported 3 usable orders", out)
            self.assertIn("Pending payouts: 3", out)
            code, out, _ = self.run_cli(
                ["forecast", str(csv_path), "--as-of", "2026-12-10",
                 "--starting-cash", "800", "--days", "60"])
            self.assertEqual(code, 0)
            self.assertIn("Forecast from actuals", out)

    def test_save_list_show_compare_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "plans.json")
            code, out, _ = self.run_cli(
                ["save", "mine", "--store", store, "--orders", "5"])
            self.assertEqual(code, 0)
            self.assertIn("Saved plan 'mine'", out)
            code, out, _ = self.run_cli(["list", "--store", store])
            self.assertIn("mine", out)
            code, out, _ = self.run_cli(["show", "mine", "--store", store])
            self.assertEqual(json.loads(out)["sale_price"], 29.99)
            code, out, _ = self.run_cli(
                ["compare", "mine", "--store", store, "--days", "60"])
            self.assertEqual(code, 0)
            self.assertIn("Capital needed", out)
            code, out, _ = self.run_cli(
                ["simulate", "--saved", "mine", "--store", store,
                 "--days", "30"])
            self.assertEqual(code, 0)
            code, out, _ = self.run_cli(["delete", "mine", "--store", store])
            self.assertIn("Deleted", out)

    def test_export_html_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "report.html"
            code, out, _ = self.run_cli(
                ["export", "--format", "html", "--out", str(out_path)])
            self.assertEqual(code, 0)
            self.assertIn("<svg", out_path.read_text())

    def test_missing_plan_file_error(self):
        code, _, err = self.run_cli(["simulate", "--plan", "/nope.json"])
        self.assertEqual(code, 2)
        self.assertIn("Error:", err)


if __name__ == "__main__":
    unittest.main()
