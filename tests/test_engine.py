import unittest

from cashflow_planner import engine
from cashflow_planner.models import Plan, demo_plan, established_plan


def simple(**kw):
    """1 order/day, $100 sale, $60 supplier, no fees/refunds/growth."""
    base = dict(starting_cash=1000_00, orders_per_day=1, growth_pct=0,
                sale_price=100_00, supplier_cost=60_00, fee_pct=0,
                fee_fixed=0, promoted_pct=0, refund_rate_pct=0,
                payout_delay_days=0, supplier_delay_days=0,
                fixed_daily_cost=0, fixed_monthly_cost=0, safety_reserve=0)
    base.update(kw)
    return Plan(**base).validate()


class TestSimulation(unittest.TestCase):
    def test_same_day_payout_profit(self):
        sim = engine.simulate(simple(), 30)
        self.assertEqual(sim.summary.ending_balance, 1000_00 + 30 * 40_00)
        self.assertEqual(sim.summary.total_profit, 30 * 40_00)
        self.assertEqual(sim.summary.first_payout_day, 1)
        self.assertIsNone(sim.summary.first_negative_day)

    def test_payout_delay_shifts_cash_not_profit(self):
        fast = engine.simulate(simple(payout_delay_days=0), 30)
        slow = engine.simulate(simple(payout_delay_days=10), 30)
        self.assertEqual(fast.summary.total_profit, slow.summary.total_profit)
        self.assertEqual(slow.summary.first_payout_day, 11)
        self.assertLess(slow.summary.ending_balance,
                        fast.summary.ending_balance)

    def test_supplier_delay_helps_cash(self):
        now = engine.simulate(simple(payout_delay_days=21), 30)
        later = engine.simulate(
            simple(payout_delay_days=21, supplier_delay_days=14), 30)
        self.assertGreater(later.summary.lowest_balance,
                           now.summary.lowest_balance)

    def test_demo_profit_but_broke(self):
        sim = engine.simulate(demo_plan(), 90)
        s = sim.summary
        self.assertTrue(s.profit_but_broke)
        self.assertGreater(s.total_profit, 0)
        self.assertEqual(s.first_payout_day, 22)
        self.assertEqual(s.first_negative_day, 6)
        self.assertEqual(s.lowest_day, 21)
        self.assertEqual(s.lowest_balance, -158517)
        self.assertEqual(s.required_starting_capital, 208517)
        self.assertEqual(s.max_cash_needed, 158517)

    def test_established_needs_far_less_capital(self):
        new = engine.simulate(demo_plan(), 90).summary
        est = engine.simulate(established_plan(), 90).summary
        self.assertLess(est.required_starting_capital,
                        new.required_starting_capital // 5)
        self.assertIsNone(est.first_negative_day)

    def test_required_capital_is_exact(self):
        plan = demo_plan()
        required = engine.required_capital(plan, 90)
        ok = engine.simulate(plan.with_changes(starting_cash=required), 90)
        self.assertGreaterEqual(ok.summary.lowest_balance, 0)
        short = engine.simulate(
            plan.with_changes(starting_cash=required - 1), 90)
        self.assertLess(short.summary.lowest_balance, 0)

    def test_required_capital_keep_reserve(self):
        plan = demo_plan()
        plain = engine.required_capital(plan, 90)
        with_reserve = engine.required_capital(plan, 90, keep_reserve=True)
        self.assertEqual(with_reserve, plain + plan.safety_reserve)

    def test_required_capital_zero_when_safe(self):
        self.assertEqual(engine.required_capital(simple(), 30), 0)

    def test_fixed_monthly_charged_every_30_days(self):
        sim = engine.simulate(simple(orders_per_day=0,
                                     fixed_monthly_cost=30_00), 90)
        self.assertEqual(sim.summary.total_fixed, 90_00)
        self.assertEqual(sim.rows[29].fixed_costs, 30_00)
        self.assertEqual(sim.rows[0].fixed_costs, 0)

    def test_fixed_daily(self):
        sim = engine.simulate(simple(orders_per_day=0,
                                     fixed_daily_cost=1_00), 30)
        self.assertEqual(sim.summary.ending_balance, 1000_00 - 30_00)

    def test_refunds_leave_on_refund_delay(self):
        plan = simple(refund_rate_pct=100, refund_loss_pct=50,
                      refund_delay_days=5)
        sim = engine.simulate(plan, 10)
        self.assertEqual(sim.rows[5].refunds_out, 50_00)  # day 6
        self.assertEqual(sim.summary.total_refunds, 10 * 50_00)

    def test_credit_interest_on_negative_balance(self):
        plan = simple(starting_cash=0, payout_delay_days=30,
                      credit_limit=10000_00, credit_apr_pct=36.5)
        sim = engine.simulate(plan, 30)
        self.assertGreater(sim.summary.total_interest, 0)
        # Day 1: -$60 borrowed at 36.5%/365 = 0.1%/day -> 6 cents.
        self.assertEqual(sim.rows[0].interest, 6)

    def test_no_interest_without_credit(self):
        plan = simple(starting_cash=0, payout_delay_days=30)
        sim = engine.simulate(plan, 30)
        self.assertEqual(sim.summary.total_interest, 0)

    def test_credit_limit_breach_alert(self):
        plan = simple(starting_cash=0, payout_delay_days=30,
                      credit_limit=100_00, credit_apr_pct=10)
        sim = engine.simulate(plan, 30)
        self.assertTrue(any("credit limit" in a.message
                            for a in sim.summary.alerts))

    def test_reserve_breach_alert(self):
        sim = engine.simulate(demo_plan(), 90)
        self.assertTrue(any("safety reserve" in a.message
                            for a in sim.summary.alerts))

    def test_negative_margin_alert(self):
        plan = simple(supplier_cost=120_00)
        sim = engine.simulate(plan, 30)
        self.assertTrue(any("loses" in a.message
                            for a in sim.summary.alerts))

    def test_cash_tied_up_window(self):
        plan = simple(payout_delay_days=10)
        sim = engine.simulate(plan, 30)
        self.assertEqual(sim.rows[0].cash_tied_up, 60_00)
        self.assertEqual(sim.rows[9].cash_tied_up, 10 * 60_00)
        self.assertEqual(sim.rows[10].cash_tied_up, 10 * 60_00)
        self.assertEqual(sim.rows[0].pending_payouts, 100_00)

    def test_extra_inflows(self):
        sim = engine.simulate(simple(orders_per_day=0), 30,
                              extra_inflows={5: 250_00})
        self.assertEqual(sim.rows[4].other_in, 250_00)
        self.assertEqual(sim.summary.ending_balance, 1250_00)

    def test_extra_inflow_negative_rejected(self):
        with self.assertRaises(ValueError):
            engine.simulate(simple(), 30, extra_inflows={1: -5})

    def test_days_validation(self):
        for bad in (0, -1, 366, 1.5):
            with self.assertRaises(ValueError):
                engine.simulate(simple(), bad)

    def test_horizons(self):
        for days in (30, 60, 90, 180):
            sim = engine.simulate(demo_plan(), days)
            self.assertEqual(len(sim.rows), days)
            self.assertEqual(sim.summary.days, days)

    def test_roi(self):
        sim = engine.simulate(simple(), 30)
        self.assertIsNotNone(sim.summary.roi_on_peak_cash_pct)
        self.assertGreater(sim.summary.roi_on_peak_cash_pct, 0)

    def test_balance_ledger_consistency(self):
        sim = engine.simulate(demo_plan(), 60)
        previous = sim.plan.starting_cash
        for row in sim.rows:
            self.assertEqual(row.balance, previous + row.net_cash)
            previous = row.balance


class TestScaling(unittest.TestCase):
    def test_safe_orders_demo(self):
        safe = engine.max_safe_orders(demo_plan(), 90)
        self.assertAlmostEqual(safe, 1.18, places=2)
        est = engine.max_safe_orders(established_plan(), 90)
        self.assertGreater(est, safe * 5)

    def test_safe_orders_boundary(self):
        plan = demo_plan()
        safe = engine.max_safe_orders(plan, 90)
        at = engine.simulate(plan.with_changes(orders_per_day=safe), 90)
        self.assertGreaterEqual(at.summary.lowest_balance, 0)
        over = engine.simulate(
            plan.with_changes(orders_per_day=safe + 0.5), 90)
        self.assertLess(over.summary.lowest_balance, 0)

    def test_safe_orders_zero_when_fixed_costs_sink(self):
        plan = simple(starting_cash=10_00, fixed_daily_cost=5_00)
        self.assertEqual(engine.max_safe_orders(plan, 30), 0.0)

    def test_safe_growth_none_when_already_unsafe(self):
        self.assertIsNone(engine.safe_growth_rate(demo_plan(), 90))

    def test_safe_growth_positive_when_headroom(self):
        plan = established_plan()
        growth = engine.safe_growth_rate(plan, 90)
        self.assertIsNotNone(growth)
        self.assertGreater(growth, 0)

    def test_scenarios_labels_and_order(self):
        results = engine.compare_scenarios(demo_plan(), 90)
        labels = [label for label, _ in results]
        self.assertEqual(labels, ["Conservative", "Base", "Aggressive",
                                  "Payout in 2 days", "Payout in 7 days",
                                  "Payout in 21 days"])
        by_label = dict(results)
        self.assertLess(
            by_label["Payout in 2 days"].summary.required_starting_capital,
            by_label["Payout in 21 days"].summary.required_starting_capital)
        self.assertGreater(
            by_label["Aggressive"].summary.total_orders,
            by_label["Conservative"].summary.total_orders)

    def test_sensitivity_shape_and_monotonic_delay(self):
        result = engine.sensitivity(demo_plan(), 90)
        self.assertEqual(len(result["grid"]), len(result["delays"]))
        self.assertTrue(all(len(r) == 5 for r in result["grid"]))
        base_col = [row[2] for row in result["grid"]]
        self.assertEqual(base_col, sorted(base_col))  # longer hold, more cash

    def test_sensitivity_lowest_metric(self):
        result = engine.sensitivity(demo_plan(), 60, metric="lowest")
        self.assertLess(result["grid"][-1][2], result["grid"][0][2])

    def test_sensitivity_bad_metric(self):
        with self.assertRaises(ValueError):
            engine.sensitivity(demo_plan(), 60, metric="vibes")


if __name__ == "__main__":
    unittest.main()
