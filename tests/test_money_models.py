import unittest

from cashflow_planner.models import (PAYOUT_PRESETS, Plan, PlanError,
                                     demo_plan, established_plan)
from cashflow_planner.money import format_money, parse_money, percent_of, scale_cents


class TestMoney(unittest.TestCase):
    def test_parse_plain(self):
        self.assertEqual(parse_money("29.99"), 2999)

    def test_parse_dollar_and_commas(self):
        self.assertEqual(parse_money("$1,234.56"), 123456)

    def test_parse_int_dollars(self):
        self.assertEqual(parse_money(17), 1700)

    def test_parse_float_no_drift(self):
        self.assertEqual(parse_money(0.1) + parse_money(0.2), parse_money(0.3))

    def test_parse_accounting_negative(self):
        self.assertEqual(parse_money("(12.00)"), -1200)

    def test_parse_negative(self):
        self.assertEqual(parse_money("-$5.50"), -550)

    def test_parse_currency_code(self):
        self.assertEqual(parse_money("USD 9.99"), 999)

    def test_parse_rounds_half_up(self):
        self.assertEqual(parse_money("1.005"), 101)

    def test_parse_rejects_garbage(self):
        for bad in ("", "abc", None, "1.2.3", True):
            with self.assertRaises(ValueError):
                parse_money(bad)

    def test_format(self):
        self.assertEqual(format_money(123456), "$1,234.56")
        self.assertEqual(format_money(-4200), "-$42.00")
        self.assertEqual(format_money(5), "$0.05")
        self.assertEqual(format_money(0), "$0.00")

    def test_format_rejects_float(self):
        with self.assertRaises(TypeError):
            format_money(12.5)

    def test_percent_of(self):
        self.assertEqual(percent_of(2999, 13.25), 397)  # 397.3675 -> 397
        self.assertEqual(percent_of(10000, 0), 0)
        self.assertEqual(percent_of(10000, 100), 10000)

    def test_scale_cents_fractional_orders(self):
        self.assertEqual(scale_cents(1700, 2.5), 4250)
        self.assertEqual(scale_cents(2999, 0), 0)


class TestPlan(unittest.TestCase):
    def test_demo_economics(self):
        p = demo_plan()
        self.assertEqual(p.revenue_per_order, 2999)
        self.assertEqual(p.fee_per_order(), 427)       # 397 + 30 fixed
        self.assertEqual(p.payout_per_order(), 2572)
        self.assertEqual(p.expected_refund_per_order(), 90)  # 3% of 2999
        self.assertEqual(p.profit_per_order(), 782)

    def test_shipping_counts_in_revenue_and_fees(self):
        p = Plan(sale_price=2000, shipping_charged=500, fee_pct=10,
                 fee_fixed=0)
        self.assertEqual(p.revenue_per_order, 2500)
        self.assertEqual(p.fee_per_order(), 250)

    def test_promoted_reduces_payout_and_profit(self):
        base = Plan(promoted_pct=0)
        promo = Plan(promoted_pct=5)
        self.assertLess(promo.payout_per_order(), base.payout_per_order())
        self.assertLess(promo.profit_per_order(), base.profit_per_order())

    def test_presets(self):
        self.assertEqual(PAYOUT_PRESETS["new-seller"], 21)
        self.assertEqual(PAYOUT_PRESETS["established"], 2)
        self.assertEqual(established_plan().payout_delay_days, 2)

    def test_from_dict_money_in_dollars(self):
        p = Plan.from_dict({"sale_price": 29.99, "starting_cash": "$500"})
        self.assertEqual(p.sale_price, 2999)
        self.assertEqual(p.starting_cash, 50000)

    def test_from_dict_preset(self):
        p = Plan.from_dict({"payout_preset": "new-seller"})
        self.assertEqual(p.payout_delay_days, 21)

    def test_from_dict_unknown_field(self):
        with self.assertRaises(PlanError):
            Plan.from_dict({"shopify_store": "nope"})

    def test_from_dict_bad_preset(self):
        with self.assertRaises(PlanError):
            Plan.from_dict({"payout_preset": "whenever"})

    def test_round_trip(self):
        p = demo_plan()
        self.assertEqual(Plan.from_dict(p.to_dict()).to_dict(), p.to_dict())

    def test_weekly_growth_compounds(self):
        p = Plan(orders_per_day=10, growth_pct=10, growth_period="weekly")
        self.assertAlmostEqual(p.orders_on_day(8), 11.0, places=6)
        self.assertAlmostEqual(p.orders_on_day(15), 12.1, places=6)

    def test_daily_growth(self):
        p = Plan(orders_per_day=10, growth_pct=10, growth_period="daily")
        self.assertAlmostEqual(p.orders_on_day(3), 12.1, places=6)

    def test_validation_rejects(self):
        bad = [
            dict(sale_price=0), dict(sale_price=-100),
            dict(supplier_cost=-1), dict(starting_cash=-1),
            dict(orders_per_day=-1), dict(payout_delay_days=-1),
            dict(supplier_delay_days=-2), dict(refund_rate_pct=101),
            dict(refund_loss_pct=150), dict(fee_pct=-1),
            dict(promoted_pct=200), dict(growth_period="monthly"),
            dict(credit_limit=-5), dict(credit_apr_pct=500),
            dict(safety_reserve=-1), dict(fixed_monthly_cost=-1),
            dict(name="  "),
        ]
        for changes in bad:
            with self.assertRaises(PlanError, msg=str(changes)):
                Plan(**changes).validate()

    def test_with_changes_validates(self):
        with self.assertRaises(PlanError):
            demo_plan().with_changes(payout_delay_days=-3)

    def test_zero_orders_allowed(self):
        Plan(orders_per_day=0).validate()


if __name__ == "__main__":
    unittest.main()
