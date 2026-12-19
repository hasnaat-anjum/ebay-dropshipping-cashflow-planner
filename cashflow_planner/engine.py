"""Day-by-day cash-flow simulation and the scaling questions sellers ask.

Model, in plain English
-----------------------
Each simulation day, expected orders are placed.  For every order cohort:

* the **supplier is paid** ``supplier_delay_days`` after the sale
  (0 = same day, the usual dropshipping reality);
* **eBay pays out** ``payout_delay_days`` after the sale, net of the
  percentage fee, the fixed fee and any promoted-listings rate;
* **refunds** leave the account ``refund_delay_days`` after the sale, as
  an expected value (refund rate x refund loss x revenue).

Fixed daily costs leave every day; fixed monthly costs leave every
30 days.  If the balance goes negative and a credit line exists, daily
interest (APR / 365) is charged on the negative part, up to the limit.

Profit is *accrual* profit on orders placed inside the horizon, while the
balance is *cash*.  Keeping those two apart is what exposes the classic
dropshipping trap: a profitable shop that runs out of cash waiting for
payouts.  All money in results is integer cents.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .models import Plan
from .money import round_cents, scale_cents

VALID_HORIZONS = (30, 60, 90, 180)


@dataclass
class DailyRow:
    day: int
    orders: float
    supplier_out: int = 0
    fees: int = 0              # fees deducted from payouts landing today
    refunds_out: int = 0
    payouts_in: int = 0
    other_in: int = 0          # e.g. pending payouts from imported orders
    fixed_costs: int = 0
    interest: int = 0
    net_cash: int = 0
    balance: int = 0           # closing balance, cents
    cash_tied_up: int = 0      # supplier cash paid, payout not yet received
    pending_payouts: int = 0   # payout value still in eBay's hands


@dataclass
class Alert:
    level: str   # "critical" | "warning" | "info"
    message: str
    day: int | None = None


@dataclass
class Summary:
    days: int
    starting_cash: int
    ending_balance: int
    lowest_balance: int
    lowest_day: int
    first_negative_day: int | None
    first_payout_day: int | None
    required_starting_capital: int   # to never go below $0
    max_cash_needed: int             # peak extra cash beyond starting
    total_orders: float
    total_revenue: int
    total_supplier: int
    total_fees: int                  # accrual, on orders placed
    total_refunds: int               # accrual expected refunds
    total_fixed: int
    total_interest: int
    total_profit: int                # accrual profit in horizon
    cash_change: int                 # ending - starting (actual cash)
    peak_cash_tied_up: int
    peak_tied_day: int
    roi_on_peak_cash_pct: float | None
    profit_but_broke: bool
    alerts: list = field(default_factory=list)


@dataclass
class Simulation:
    plan: Plan
    rows: list
    summary: Summary


def _check_days(days: int) -> int:
    if not isinstance(days, int) or isinstance(days, bool):
        raise ValueError("days must be a whole number")
    if not 1 <= days <= 365:
        raise ValueError("days must be between 1 and 365")
    return days


def simulate(plan: Plan, days: int = 90, extra_inflows: dict | None = None,
             _required: bool = True) -> Simulation:
    """Run the simulation. ``extra_inflows`` maps 1-indexed day -> cents."""
    plan.validate()
    _check_days(days)
    extra_inflows = extra_inflows or {}
    for day, cents in extra_inflows.items():
        if cents < 0:
            raise ValueError("extra inflows cannot be negative")

    rows = [DailyRow(day=d, orders=plan.orders_on_day(d))
            for d in range(1, days + 1)]
    # Accrual totals for orders placed inside the horizon.
    total_orders = sum(r.orders for r in rows)
    total_revenue = scale_cents(plan.revenue_per_order, total_orders)
    total_supplier = scale_cents(plan.supplier_cost, total_orders)
    total_fees = scale_cents(plan.fee_per_order() + plan.promoted_per_order(),
                             total_orders)
    total_refunds = scale_cents(plan.expected_refund_per_order(), total_orders)

    # Schedule each cohort's cash events.
    for row in rows:
        n = row.orders
        sup_day = row.day + plan.supplier_delay_days
        if sup_day <= days:
            rows[sup_day - 1].supplier_out += scale_cents(plan.supplier_cost, n)
        pay_day = row.day + plan.payout_delay_days
        if pay_day <= days:
            rows[pay_day - 1].payouts_in += scale_cents(plan.payout_per_order(), n)
            rows[pay_day - 1].fees += scale_cents(
                plan.fee_per_order() + plan.promoted_per_order(), n)
        ref_day = row.day + plan.refund_delay_days
        if ref_day <= days:
            rows[ref_day - 1].refunds_out += scale_cents(
                plan.expected_refund_per_order(), n)
    for day, cents in extra_inflows.items():
        if 1 <= day <= days:
            rows[day - 1].other_in += cents

    # Prefix sums over cohorts so tied-up / pending lookups stay O(1):
    # a cohort is "tied up" once its supplier is paid and until its
    # payout lands; it is "pending" from sale day until payout day.
    def _prefix(per_order_cents):
        totals = [0]
        for r in rows:
            totals.append(totals[-1] + scale_cents(per_order_cents, r.orders))
        return totals

    def _window_sum(prefix, after_day, upto_day):
        # Sum of cohorts with after_day < cohort_day <= upto_day.
        hi = max(0, min(days, upto_day))
        lo = max(0, min(days, after_day))
        return prefix[hi] - prefix[lo] if hi > lo else 0

    supplier_prefix = _prefix(plan.supplier_cost)
    payout_prefix = _prefix(plan.payout_per_order())

    balance = plan.starting_cash
    total_fixed = total_interest = 0
    for row in rows:
        row.fixed_costs = plan.fixed_daily_cost
        if row.day % 30 == 0:
            row.fixed_costs += plan.fixed_monthly_cost
        total_fixed += row.fixed_costs
        pre = (balance - row.supplier_out - row.refunds_out
               + row.payouts_in + row.other_in - row.fixed_costs)
        if pre < 0 and plan.credit_limit > 0 and plan.credit_apr_pct > 0:
            borrowed = min(-pre, plan.credit_limit)
            row.interest = round_cents(
                Decimal(borrowed) * Decimal(str(plan.credit_apr_pct))
                / Decimal(100) / Decimal(365))
            total_interest += row.interest
        row.balance = pre - row.interest
        row.net_cash = row.balance - balance
        balance = row.balance
        row.cash_tied_up = _window_sum(
            supplier_prefix, row.day - plan.payout_delay_days,
            row.day - plan.supplier_delay_days)
        row.pending_payouts = _window_sum(
            payout_prefix, row.day - plan.payout_delay_days, row.day)

    lowest = min(rows, key=lambda r: r.balance)
    peak_tied = max(rows, key=lambda r: r.cash_tied_up)
    first_negative = next((r.day for r in rows if r.balance < 0), None)
    first_payout = next((r.day for r in rows if r.payouts_in > 0), None)
    required = (required_capital(plan, days, extra_inflows=extra_inflows)
                if _required else plan.starting_cash)
    total_profit = (total_revenue - total_supplier - total_fees
                    - total_refunds - total_fixed - total_interest)
    peak_cash = max(required, plan.starting_cash)
    roi = (round(total_profit / peak_cash * 100, 2) if peak_cash > 0 else None)

    summary = Summary(
        days=days, starting_cash=plan.starting_cash,
        ending_balance=rows[-1].balance, lowest_balance=lowest.balance,
        lowest_day=lowest.day, first_negative_day=first_negative,
        first_payout_day=first_payout, required_starting_capital=required,
        max_cash_needed=max(0, required - plan.starting_cash),
        total_orders=round(total_orders, 2), total_revenue=total_revenue,
        total_supplier=total_supplier, total_fees=total_fees,
        total_refunds=total_refunds, total_fixed=total_fixed,
        total_interest=total_interest, total_profit=total_profit,
        cash_change=rows[-1].balance - plan.starting_cash,
        peak_cash_tied_up=peak_tied.cash_tied_up, peak_tied_day=peak_tied.day,
        roi_on_peak_cash_pct=roi,
        profit_but_broke=bool(total_profit > 0 and first_negative is not None),
    )
    summary.alerts = _alerts(plan, rows, summary)
    return Simulation(plan=plan, rows=rows, summary=summary)


def _alerts(plan, rows, s: Summary) -> list:
    from .money import format_money as fm
    alerts = []
    if s.first_negative_day is not None:
        alerts.append(Alert("critical",
            f"Cash goes negative on day {s.first_negative_day} "
            f"(lowest {fm(s.lowest_balance)} on day {s.lowest_day}). "
            f"You need {fm(s.required_starting_capital)} starting capital "
            f"to stay above $0 for {s.days} days.",
            s.first_negative_day))
    if plan.credit_limit > 0:
        breach = next((r for r in rows if r.balance < -plan.credit_limit), None)
        if breach:
            alerts.append(Alert("critical",
                f"Balance exceeds your {fm(plan.credit_limit)} credit limit "
                f"on day {breach.day} ({fm(breach.balance)}).", breach.day))
        elif s.first_negative_day is not None:
            alerts.append(Alert("warning",
                f"You will lean on credit from day {s.first_negative_day}; "
                f"interest over {s.days} days is {fm(s.total_interest)}.",
                s.first_negative_day))
    if plan.safety_reserve > 0:
        dip = next((r for r in rows if r.balance < plan.safety_reserve), None)
        if dip:
            alerts.append(Alert("warning",
                f"Balance dips below your {fm(plan.safety_reserve)} safety "
                f"reserve on day {dip.day} ({fm(dip.balance)}).", dip.day))
    if s.profit_but_broke:
        alerts.append(Alert("warning",
            f"Profitable but broke: {fm(s.total_profit)} accrual profit over "
            f"{s.days} days, yet cash still goes negative — the payout delay, "
            f"not the margin, is the problem."))
    if plan.profit_per_order() <= 0:
        alerts.append(Alert("critical",
            f"Every order loses {fm(-plan.profit_per_order())} before fixed "
            f"costs. No amount of starting cash fixes a negative margin — "
            f"raise the price or cut supplier/fees first."))
    # Refund reserve: expected refunds still to land after the horizon end
    # plus a one-month buffer is a sensible cash cushion to hold back.
    daily_refund = scale_cents(plan.expected_refund_per_order(),
                               rows[-1].orders)
    if daily_refund > 0:
        alerts.append(Alert("info",
            f"Hold a refund reserve of about {fm(daily_refund * 30)} "
            f"(30 days of expected refunds at the day-{s.days} order rate)."))
    if s.first_payout_day is not None and plan.payout_delay_days >= 14:
        alerts.append(Alert("info",
            f"First payout lands on day {s.first_payout_day}; until then "
            f"every supplier payment comes out of your own pocket.",
            s.first_payout_day))
    if not alerts:
        alerts.append(Alert("info",
            "Cash stays positive for the whole horizon at this pace."))
    return alerts


def _min_balance(plan, days, extra_inflows=None) -> int:
    sim = simulate(plan, days, extra_inflows=extra_inflows, _required=False)
    return sim.summary.lowest_balance


def required_capital(plan: Plan, days: int = 90, keep_reserve: bool = False,
                     extra_inflows: dict | None = None) -> int:
    """Smallest starting cash (cents) that never drops below $0.

    With ``keep_reserve=True`` the floor is the plan's safety reserve.
    Exact binary search over cents; monotonic because more starting cash
    can only raise every day's balance (and removes interest).
    """
    floor = plan.safety_reserve if keep_reserve else 0

    def ok(cash: int) -> bool:
        trial = plan.with_changes(starting_cash=cash)
        return _min_balance(trial, days, extra_inflows) >= floor

    if ok(0):
        return 0
    lo, hi = 0, max(plan.starting_cash, 100_00)
    while not ok(hi):
        hi *= 2
        if hi > 10**12:  # pragma: no cover - defensive
            raise ValueError("required capital is unreasonably large")
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid
    return hi


def max_safe_orders(plan: Plan, days: int = 90, keep_reserve: bool = False,
                    cap: float = 10_000.0) -> float:
    """Highest starting orders/day the starting cash can sustain.

    Returns 0.0 if even zero orders breach the floor (fixed costs alone),
    and ``cap`` if the plan is safe even at the cap.
    """
    floor = plan.safety_reserve if keep_reserve else 0

    def ok(orders: float) -> bool:
        trial = plan.with_changes(orders_per_day=orders)
        return _min_balance(trial, days) >= floor

    if not ok(0.0):
        return 0.0
    if ok(cap):
        return cap
    lo, hi = 0.0, cap
    for _ in range(60):
        mid = (lo + hi) / 2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    return round(lo, 2)


def safe_growth_rate(plan: Plan, days: int = 90,
                     max_pct: float = 100.0) -> float | None:
    """Highest growth % (per the plan's growth period) cash can sustain.

    ``None`` when the plan is already unsafe at 0% growth.
    """
    def ok(pct: float) -> bool:
        trial = plan.with_changes(growth_pct=pct)
        return _min_balance(trial, days) >= 0

    if not ok(0.0):
        return None
    if ok(max_pct):
        return max_pct
    lo, hi = 0.0, max_pct
    for _ in range(50):
        mid = (lo + hi) / 2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    return round(lo, 2)


def scenario_plans(plan: Plan) -> dict:
    """Conservative / base / aggressive variants plus payout-hold variants."""
    return {
        "Conservative": plan.with_changes(
            name=f"{plan.name} (conservative)",
            orders_per_day=round(plan.orders_per_day * 0.8, 2),
            supplier_cost=scale_cents(plan.supplier_cost, 1.10),
            refund_rate_pct=min(100.0, plan.refund_rate_pct * 1.5),
            growth_pct=plan.growth_pct * 0.5),
        "Base": plan,
        "Aggressive": plan.with_changes(
            name=f"{plan.name} (aggressive)",
            orders_per_day=round(plan.orders_per_day * 1.5, 2),
            supplier_cost=scale_cents(plan.supplier_cost, 0.95),
            growth_pct=plan.growth_pct * 1.5),
        "Payout in 2 days": plan.with_changes(payout_delay_days=2),
        "Payout in 7 days": plan.with_changes(payout_delay_days=7),
        "Payout in 21 days": plan.with_changes(payout_delay_days=21),
    }


def compare_scenarios(plan: Plan, days: int = 90) -> list:
    """[(label, Simulation), ...] for every scenario variant."""
    return [(label, simulate(p, days))
            for label, p in scenario_plans(plan).items()]


def sensitivity(plan: Plan, days: int = 90,
                delays=(0, 2, 3, 7, 14, 21, 30),
                supplier_multipliers=(0.8, 0.9, 1.0, 1.1, 1.2),
                metric: str = "required") -> dict:
    """Grid of required capital (or lowest balance) by delay x supplier cost.

    Returns ``{"delays": [...], "multipliers": [...], "grid": [[cents]]}``
    where rows are payout delays and columns supplier-cost multipliers.
    """
    if metric not in ("required", "lowest"):
        raise ValueError("metric must be 'required' or 'lowest'")
    grid = []
    for delay in delays:
        row = []
        for mult in supplier_multipliers:
            trial = plan.with_changes(
                payout_delay_days=int(delay),
                supplier_cost=scale_cents(plan.supplier_cost, mult))
            if metric == "required":
                row.append(required_capital(trial, days))
            else:
                row.append(_min_balance(trial, days))
        grid.append(row)
    return {"delays": list(delays),
            "multipliers": list(supplier_multipliers),
            "metric": metric, "grid": grid}
