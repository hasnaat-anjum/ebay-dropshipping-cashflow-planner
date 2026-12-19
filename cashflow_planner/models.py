"""The Plan model: every input that drives a cash-flow simulation.

Money fields are integer cents (see :mod:`.money`).  Percentages are plain
numbers meaning "percent" (``13.25`` means 13.25%).  A plan round-trips to
and from a friendly JSON form where money is written in dollars, e.g.
``"sale_price": 29.99`` — that is the format used in ``examples/`` and by
the ``--plan`` CLI flag.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .money import cents_to_dollars, parse_money

# Payout-delay presets.  eBay commonly holds funds for new sellers for
# around three weeks; established sellers on managed payments typically
# see payouts in a couple of business days.  These are planning presets,
# not guarantees — always check your own account's payout schedule.
PAYOUT_PRESETS = {
    "new-seller": 21,
    "established": 2,
    "established-slow": 3,
    "weekly": 7,
    "same-day": 0,
}

# JSON keys that hold money (dollars in JSON, cents on the dataclass).
_MONEY_FIELDS = {
    "starting_cash", "sale_price", "shipping_charged", "supplier_cost",
    "fee_fixed", "fixed_daily_cost", "fixed_monthly_cost", "credit_limit",
    "safety_reserve",
}
# JSON keys that map 1:1 onto dataclass fields.
_PLAIN_FIELDS = {
    "name", "orders_per_day", "growth_pct", "growth_period", "fee_pct",
    "promoted_pct", "refund_rate_pct", "refund_loss_pct", "payout_delay_days",
    "supplier_delay_days", "refund_delay_days", "credit_apr_pct",
}


class PlanError(ValueError):
    """Raised when a plan fails validation, with a plain-English message."""


@dataclass
class Plan:
    name: str = "My plan"
    starting_cash: int = 500_00          # cents
    orders_per_day: float = 5.0
    growth_pct: float = 0.0              # per growth_period
    growth_period: str = "weekly"        # "daily" | "weekly"
    sale_price: int = 29_99              # cents, item price
    shipping_charged: int = 0            # cents charged to the buyer
    supplier_cost: int = 17_00           # cents, item + supplier shipping
    fee_pct: float = 13.25               # eBay final-value style fee
    fee_fixed: int = 30                  # cents per order
    promoted_pct: float = 0.0            # promoted-listings / ad rate
    refund_rate_pct: float = 3.0         # % of orders refunded
    refund_loss_pct: float = 100.0       # % of revenue lost per refund
    payout_delay_days: int = 21          # sale day -> payout day
    supplier_delay_days: int = 0         # sale day -> supplier paid day
    refund_delay_days: int = 14          # sale day -> refund cash-out day
    fixed_daily_cost: int = 0            # cents/day (tools, VA, ...)
    fixed_monthly_cost: int = 0          # cents, charged every 30 days
    credit_limit: int = 0                # cents of overdraft/credit line
    credit_apr_pct: float = 0.0          # APR charged on negative balance
    safety_reserve: int = 0              # cents you never want to dip below

    # -- derived per-order economics (all integer cents) -----------------
    @property
    def revenue_per_order(self) -> int:
        return self.sale_price + self.shipping_charged

    def fee_per_order(self) -> int:
        from .money import percent_of
        return percent_of(self.revenue_per_order, self.fee_pct) + self.fee_fixed

    def promoted_per_order(self) -> int:
        from .money import percent_of
        return percent_of(self.revenue_per_order, self.promoted_pct)

    def expected_refund_per_order(self) -> int:
        """Expected refund cash-out averaged over every order placed."""
        from .money import percent_of
        per_refund = percent_of(self.revenue_per_order, self.refund_loss_pct)
        return percent_of(per_refund, self.refund_rate_pct)

    def payout_per_order(self) -> int:
        """What eBay pays out per order (fees/promoted already deducted)."""
        return (self.revenue_per_order - self.fee_per_order()
                - self.promoted_per_order())

    def profit_per_order(self) -> int:
        """Accrual profit per order, before fixed costs and interest."""
        return (self.revenue_per_order - self.supplier_cost
                - self.fee_per_order() - self.promoted_per_order()
                - self.expected_refund_per_order())

    def daily_growth_factor(self) -> float:
        if self.growth_period == "daily":
            return 1.0 + self.growth_pct / 100.0
        return (1.0 + self.growth_pct / 100.0) ** (1.0 / 7.0)

    def orders_on_day(self, day: int) -> float:
        """Expected orders on a 1-indexed simulation day."""
        return self.orders_per_day * self.daily_growth_factor() ** (day - 1)

    # -- validation -------------------------------------------------------
    def validate(self) -> "Plan":
        def fail(msg):
            raise PlanError(msg)

        if not str(self.name).strip():
            fail("plan name must not be empty")
        if self.starting_cash < 0:
            fail("starting cash cannot be negative")
        if self.orders_per_day < 0:
            fail("orders per day cannot be negative")
        if self.orders_per_day > 100_000:
            fail("orders per day is unrealistically large (max 100,000)")
        if self.growth_period not in ("daily", "weekly"):
            fail("growth period must be 'daily' or 'weekly'")
        if not -90 <= self.growth_pct <= 500:
            fail("growth % must be between -90 and 500")
        if self.sale_price <= 0:
            fail("sale price must be more than $0")
        if self.shipping_charged < 0:
            fail("shipping charged cannot be negative")
        if self.supplier_cost < 0:
            fail("supplier cost cannot be negative")
        for label, pct in (("eBay fee %", self.fee_pct),
                           ("promoted %", self.promoted_pct),
                           ("refund rate %", self.refund_rate_pct),
                           ("refund loss %", self.refund_loss_pct)):
            if not 0 <= pct <= 100:
                fail(f"{label} must be between 0 and 100")
        if self.fee_fixed < 0:
            fail("fixed fee cannot be negative")
        for label, days in (("payout delay", self.payout_delay_days),
                            ("supplier payment delay", self.supplier_delay_days),
                            ("refund delay", self.refund_delay_days)):
            if not isinstance(days, int) or isinstance(days, bool):
                fail(f"{label} must be a whole number of days")
            if days < 0:
                fail(f"{label} cannot be negative")
            if days > 365:
                fail(f"{label} cannot exceed 365 days")
        if self.fixed_daily_cost < 0 or self.fixed_monthly_cost < 0:
            fail("fixed costs cannot be negative")
        if self.credit_limit < 0:
            fail("credit limit cannot be negative")
        if not 0 <= self.credit_apr_pct <= 200:
            fail("credit APR % must be between 0 and 200")
        if self.safety_reserve < 0:
            fail("safety reserve cannot be negative")
        return self

    # -- serialisation ----------------------------------------------------
    def to_dict(self) -> dict:
        data = {}
        for key in sorted(_MONEY_FIELDS):
            data[key] = cents_to_dollars(getattr(self, key))
        for key in sorted(_PLAIN_FIELDS):
            data[key] = getattr(self, key)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Plan":
        if not isinstance(data, dict):
            raise PlanError("plan must be a JSON object")
        unknown = set(data) - _MONEY_FIELDS - _PLAIN_FIELDS - {"payout_preset"}
        if unknown:
            raise PlanError(
                "unknown plan field(s): " + ", ".join(sorted(unknown)))
        kwargs = {}
        for key, value in data.items():
            if key == "payout_preset":
                if value not in PAYOUT_PRESETS:
                    raise PlanError(
                        f"unknown payout preset {value!r}; choose from "
                        + ", ".join(sorted(PAYOUT_PRESETS)))
                kwargs["payout_delay_days"] = PAYOUT_PRESETS[value]
            elif key in _MONEY_FIELDS:
                try:
                    kwargs[key] = parse_money(value)
                except ValueError as exc:
                    raise PlanError(f"{key}: {exc}") from exc
            elif key in ("payout_delay_days", "supplier_delay_days",
                         "refund_delay_days"):
                if isinstance(value, float) and value.is_integer():
                    value = int(value)
                kwargs[key] = value
            else:
                kwargs[key] = value
        try:
            plan = cls(**kwargs)
        except TypeError as exc:
            raise PlanError(str(exc)) from exc
        return plan.validate()

    def with_changes(self, **changes) -> "Plan":
        """A validated copy with some fields replaced (cents for money)."""
        return replace(self, **changes).validate()


def demo_plan() -> Plan:
    """The headline demo: a brand-new seller on a 21-day payout hold.

    $500 starting cash, 5 orders/day growing 10%/week, $29.99 sale price,
    $17.00 supplier cost, 13.25% + $0.30 fees, 3% refunds.  Every order is
    profitable on paper — and the cash still crunches hard before the
    first payout lands.  That gap is the whole point of this tool.
    """
    return Plan(
        name="Demo — new seller, 21-day hold",
        starting_cash=500_00, orders_per_day=5, growth_pct=10,
        growth_period="weekly", sale_price=29_99, shipping_charged=0,
        supplier_cost=17_00, fee_pct=13.25, fee_fixed=30, promoted_pct=0,
        refund_rate_pct=3, refund_loss_pct=100, payout_delay_days=21,
        supplier_delay_days=0, fixed_daily_cost=0, fixed_monthly_cost=29_99,
        credit_limit=0, credit_apr_pct=0, safety_reserve=100_00,
    ).validate()


def established_plan() -> Plan:
    """Same shop once payouts land in 2 days — for side-by-side contrast."""
    return demo_plan().with_changes(
        name="Demo — established seller, 2-day payout", payout_delay_days=2)
