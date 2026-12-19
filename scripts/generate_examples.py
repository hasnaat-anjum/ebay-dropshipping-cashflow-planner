#!/usr/bin/env python3
"""Regenerate everything in examples/ from real runs of the tool.

    python scripts/generate_examples.py
"""
import csv
import io
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cashflow_planner import engine, reports  # noqa: E402
from cashflow_planner.cli import _table  # noqa: E402
from cashflow_planner.models import demo_plan, established_plan  # noqa: E402
from cashflow_planner.money import format_money as fm  # noqa: E402

EXAMPLES = ROOT / "examples"


def sample_orders_csv() -> str:
    """Two weeks of fictional-but-realistic orders for the demo shop."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Order ID", "Sale Date", "Sale Price",
                     "Shipping Charged", "Supplier Cost", "eBay Fees",
                     "Status"])
    start = date(2026, 12, 1)
    n = 0
    for day in range(14):
        for _ in range(3 + (day % 3)):          # 3-5 orders/day
            n += 1
            price = [29.99, 29.99, 34.99, 24.99, 39.99][n % 5]
            supplier = round(price * 0.57, 2)
            fees = round(price * 0.1325 + 0.30, 2)
            status = "shipped"
            if n % 17 == 0:
                status = "refunded"
            if n == 40:
                status = "cancelled"
            writer.writerow([f"EB-{1000 + n}",
                             (start + timedelta(days=day)).isoformat(),
                             f"{price:.2f}", "0.00", f"{supplier:.2f}",
                             f"{fees:.2f}", status])
    return buf.getvalue()


def main() -> int:
    EXAMPLES.mkdir(exist_ok=True)
    demo, established = demo_plan(), established_plan()
    (EXAMPLES / "demo-plan.json").write_text(
        json.dumps(demo.to_dict(), indent=2) + "\n")
    (EXAMPLES / "established-plan.json").write_text(
        json.dumps(established.to_dict(), indent=2) + "\n")
    (EXAMPLES / "sample-orders.csv").write_text(sample_orders_csv())

    sim = engine.simulate(demo, 90)
    (EXAMPLES / "sample-report.md").write_text(reports.render_markdown(sim))
    (EXAMPLES / "sample-report.html").write_text(reports.render_html(sim))
    (EXAMPLES / "sample-ledger.csv").write_text(reports.render_csv(sim))

    rows = []
    for label, scenario in engine.compare_scenarios(demo, 90):
        s = scenario.summary
        rows.append([label, fm(s.lowest_balance), f"day {s.lowest_day}",
                     fm(s.required_starting_capital), fm(s.total_profit),
                     fm(s.ending_balance)])
    (EXAMPLES / "sample-scenarios.txt").write_text(
        "Scenarios for the demo plan over 90 days\n\n"
        + _table(["Scenario", "Lowest", "On", "Capital needed", "Profit",
                  "Ending"], rows))
    print(f"Wrote examples to {EXAMPLES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
