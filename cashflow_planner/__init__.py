"""eBay Dropshipping Cash Flow Planner.

Work out how much cash you really need before eBay payouts land, how fast
you can safely scale, and whether a profitable shop is about to run dry.
Standard library only; all money is integer cents internally.
"""
from .engine import (compare_scenarios, max_safe_orders, required_capital,
                     safe_growth_rate, sensitivity, simulate)
from .importers import import_orders_csv
from .models import PAYOUT_PRESETS, Plan, demo_plan, established_plan
from .money import format_money, parse_money
from .store import PlanStore

__version__ = "1.0.0"
__all__ = ["Plan", "PlanStore", "PAYOUT_PRESETS", "compare_scenarios",
           "demo_plan", "established_plan", "format_money",
           "import_orders_csv", "max_safe_orders", "parse_money",
           "required_capital", "safe_growth_rate", "sensitivity",
           "simulate"]
