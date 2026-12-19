"""Command-line interface.

Examples
--------
    python -m cashflow_planner demo
    python -m cashflow_planner simulate --starting-cash 500 --orders 5 \
        --sale-price 29.99 --supplier-cost 17 --payout-preset new-seller
    python -m cashflow_planner scenarios --plan examples/demo-plan.json
    python -m cashflow_planner import-orders examples/sample-orders.csv
    python planner.py forecast examples/sample-orders.csv --starting-cash 800
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import engine, reports
from .importers import import_orders_csv
from .models import PAYOUT_PRESETS, Plan, PlanError, demo_plan, established_plan
from .money import format_money as fm, parse_money
from .store import PlanStore, StoreError


def _money_arg(text):
    try:
        return parse_money(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc))


def add_plan_args(parser):
    parser.add_argument("--plan", help="plan JSON file")
    parser.add_argument("--saved", help="name of a saved plan to start from")
    parser.add_argument("--store", help="plan store file (default ~/.ebay-cashflow-planner/plans.json)")
    parser.add_argument("--name")
    parser.add_argument("--starting-cash", type=_money_arg)
    parser.add_argument("--orders", type=float, dest="orders_per_day")
    parser.add_argument("--growth", type=float, dest="growth_pct",
                        help="growth %% per period")
    parser.add_argument("--growth-period", choices=("daily", "weekly"))
    parser.add_argument("--sale-price", type=_money_arg)
    parser.add_argument("--shipping-charged", type=_money_arg)
    parser.add_argument("--supplier-cost", type=_money_arg)
    parser.add_argument("--fee-pct", type=float)
    parser.add_argument("--fee-fixed", type=_money_arg)
    parser.add_argument("--promoted-pct", type=float)
    parser.add_argument("--refund-rate", type=float, dest="refund_rate_pct")
    parser.add_argument("--refund-loss", type=float, dest="refund_loss_pct")
    parser.add_argument("--payout-delay", type=int, dest="payout_delay_days")
    parser.add_argument("--payout-preset", choices=sorted(PAYOUT_PRESETS))
    parser.add_argument("--supplier-delay", type=int,
                        dest="supplier_delay_days")
    parser.add_argument("--refund-delay", type=int, dest="refund_delay_days")
    parser.add_argument("--fixed-daily", type=_money_arg,
                        dest="fixed_daily_cost")
    parser.add_argument("--fixed-monthly", type=_money_arg,
                        dest="fixed_monthly_cost")
    parser.add_argument("--credit-limit", type=_money_arg)
    parser.add_argument("--credit-apr", type=float, dest="credit_apr_pct")
    parser.add_argument("--reserve", type=_money_arg, dest="safety_reserve")
    parser.add_argument("--days", type=int, default=90,
                        help="horizon in days (30/60/90/180 typical)")


_PLAN_FIELDS = ("name", "starting_cash", "orders_per_day", "growth_pct",
                "growth_period", "sale_price", "shipping_charged",
                "supplier_cost", "fee_pct", "fee_fixed", "promoted_pct",
                "refund_rate_pct", "refund_loss_pct", "payout_delay_days",
                "supplier_delay_days", "refund_delay_days", "fixed_daily_cost",
                "fixed_monthly_cost", "credit_limit", "credit_apr_pct",
                "safety_reserve")


def plan_from_args(args) -> Plan:
    if getattr(args, "plan", None):
        try:
            data = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        except OSError as exc:
            raise PlanError(f"cannot read plan file: {exc}")
        except json.JSONDecodeError as exc:
            raise PlanError(f"plan file is not valid JSON: {exc}")
        plan = Plan.from_dict(data)
    elif getattr(args, "saved", None):
        plan = PlanStore(getattr(args, "store", None)).get(args.saved)
    else:
        plan = demo_plan()
    changes = {f: getattr(args, f) for f in _PLAN_FIELDS
               if getattr(args, f, None) is not None}
    if getattr(args, "payout_preset", None):
        changes["payout_delay_days"] = PAYOUT_PRESETS[args.payout_preset]
    return plan.with_changes(**changes) if changes else plan


def _emit(text: str, out: str | None) -> None:
    if out:
        Path(out).write_text(text, encoding="utf-8")
        print(f"Wrote {out}")
    else:
        print(text, end="" if text.endswith("\n") else "\n")


def _table(headers, rows) -> str:
    widths = [max(len(str(r[i])) for r in [headers] + rows)
              for i in range(len(headers))]
    def line(r):
        return "  ".join(str(v).ljust(widths[i]) for i, v in enumerate(r))
    return "\n".join([line(headers),
                      "  ".join("-" * w for w in widths)]
                     + [line(r) for r in rows]) + "\n"


# -- commands ---------------------------------------------------------------
def cmd_simulate(args):
    sim = engine.simulate(plan_from_args(args), args.days)
    _emit(reports.RENDERERS[args.format](sim), args.out)
    return 0


def cmd_demo(args):
    plan = demo_plan()
    sim = engine.simulate(plan, args.days)
    print("DEMO: a profitable new-seller shop that still runs out of cash.\n")
    print(reports.render_text(sim))
    est = engine.simulate(established_plan(), args.days)
    s, e = sim.summary, est.summary
    print("Same shop, established seller (payout in 2 days instead of 21):")
    print(f"  lowest balance {fm(e.lowest_balance)} (day {e.lowest_day}) "
          f"vs {fm(s.lowest_balance)} (day {s.lowest_day})")
    print(f"  required starting capital {fm(e.required_starting_capital)} "
          f"vs {fm(s.required_starting_capital)}")
    print(f"  safe orders/day on {fm(plan.starting_cash)}: "
          f"{engine.max_safe_orders(established_plan(), args.days):g} "
          f"vs {engine.max_safe_orders(plan, args.days):g}")
    if args.out:
        Path(args.out).write_text(reports.render_html(sim), encoding="utf-8")
        print(f"\nWrote HTML demo report to {args.out}")
    return 0


def cmd_scenarios(args):
    plan = plan_from_args(args)
    rows = []
    for label, sim in engine.compare_scenarios(plan, args.days):
        s = sim.summary
        rows.append([label, fm(s.lowest_balance), f"day {s.lowest_day}",
                     fm(s.required_starting_capital), fm(s.total_profit),
                     fm(s.ending_balance),
                     f"day {s.first_negative_day}" if s.first_negative_day
                     else "never"])
    print(f"Scenarios for {plan.name} over {args.days} days\n")
    print(_table(["Scenario", "Lowest", "On", "Capital needed", "Profit",
                  "Ending", "Goes negative"], rows), end="")
    return 0


def cmd_sensitivity(args):
    plan = plan_from_args(args)
    result = engine.sensitivity(plan, args.days, metric=args.metric)
    title = ("Required starting capital" if args.metric == "required"
             else "Lowest balance")
    headers = ["Payout delay"] + [
        f"supplier {round((m - 1) * 100):+d}%" for m in result["multipliers"]]
    rows = [[f"{delay} days"] + [fm(v) for v in row]
            for delay, row in zip(result["delays"], result["grid"])]
    print(f"{title} by payout delay x supplier cost "
          f"({args.days} days, base supplier {fm(plan.supplier_cost)})\n")
    print(_table(headers, rows), end="")
    return 0


def cmd_safe_orders(args):
    plan = plan_from_args(args)
    safe = engine.max_safe_orders(plan, args.days,
                                  keep_reserve=args.keep_reserve)
    print(f"With {fm(plan.starting_cash)} starting cash and a "
          f"{plan.payout_delay_days}-day payout delay, you can safely "
          f"start at up to {safe:g} orders/day over {args.days} days"
          + (" while keeping your reserve." if args.keep_reserve else "."))
    growth = engine.safe_growth_rate(plan, args.days)
    if growth is None:
        print(f"Growth: even 0% growth is unsafe at "
              f"{plan.orders_per_day:g} orders/day — add capital or "
              f"slow down first.")
    else:
        print(f"Safe growth at {plan.orders_per_day:g} orders/day: up to "
              f"{growth:g}% per {'day' if plan.growth_period == 'daily' else 'week'}.")
    return 0


def cmd_required_capital(args):
    plan = plan_from_args(args)
    required = engine.required_capital(plan, args.days,
                                       keep_reserve=args.keep_reserve)
    print(f"Required starting capital for {plan.orders_per_day:g} "
          f"orders/day over {args.days} days: {fm(required)}"
          + (f" (keeps your {fm(plan.safety_reserve)} reserve intact)"
             if args.keep_reserve else ""))
    if plan.starting_cash < required:
        print(f"Your {fm(plan.starting_cash)} is "
              f"{fm(required - plan.starting_cash)} short.")
    else:
        print(f"Your {fm(plan.starting_cash)} covers it with "
              f"{fm(plan.starting_cash - required)} to spare.")
    return 0


def _import_summary(result, payout_delay, as_of):
    lines = [f"Imported {result.count} usable orders over "
             f"{result.span_days} days ({result.orders_per_day:g}/day)."]
    if result.duplicates:
        lines.append(f"Skipped {result.duplicates} duplicate row(s).")
    if result.cancelled:
        lines.append(f"Excluded {result.cancelled} cancelled order(s) "
                     f"from the averages.")
    for error in result.errors:
        lines.append(f"  ! {error}")
    lines += [
        f"Average sale price:     {fm(result.avg_sale_price)}",
        f"Average shipping:       {fm(result.avg_shipping_charged)}",
        f"Average supplier cost:  {fm(result.avg_supplier_cost)}",
        f"Average fees:           {fm(result.avg_fees)} "
        f"({result.implied_fee_pct:g}% of revenue)",
        f"Refund rate:            {result.refund_rate_pct:g}%",
    ]
    pending = result.pending_payouts(payout_delay, as_of)
    if pending:
        total = sum(c for _, c, _ in pending)
        lines.append(f"Pending payouts: {len(pending)} totalling {fm(total)}")
        for when, cents, oid in pending[:15]:
            lines.append(f"  {when.isoformat()}  {fm(cents):>10}  {oid}")
        if len(pending) > 15:
            lines.append(f"  ... and {len(pending) - 15} more")
    else:
        lines.append("Pending payouts: none expected after "
                     f"{as_of.isoformat()}.")
    return "\n".join(lines) + "\n", pending


def cmd_import(args):
    result = import_orders_csv(args.csv)
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    text, _ = _import_summary(result, args.payout_delay, as_of)
    print(text, end="")
    if args.save_plan:
        plan = result.to_plan(payout_delay_days=args.payout_delay)
        Path(args.save_plan).write_text(
            json.dumps(plan.to_dict(), indent=2) + "\n", encoding="utf-8")
        print(f"Wrote forecast plan to {args.save_plan}")
    return 0


def cmd_forecast(args):
    result = import_orders_csv(args.csv)
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    payout_delay = args.payout_delay_days if args.payout_delay_days is not None else 21
    text, pending = _import_summary(result, payout_delay, as_of)
    print(text)
    # Forecast defaults are neutral (no growth, no fixed costs) unless a
    # plan file / saved plan or explicit flags say otherwise — unlike
    # `simulate`, which starts from the demo plan.
    base = plan_from_args(args) if (args.plan or args.saved) else Plan()
    overrides = {}
    for field_name in ("starting_cash", "growth_pct", "growth_period",
                       "supplier_delay_days", "fixed_daily_cost",
                       "fixed_monthly_cost", "credit_limit",
                       "credit_apr_pct", "safety_reserve", "promoted_pct",
                       "orders_per_day", "refund_rate_pct", "refund_loss_pct"):
        value = getattr(args, field_name, None)
        if value is not None:
            overrides[field_name] = value
    plan = result.to_plan(base, payout_delay_days=payout_delay,
                          **overrides)
    extra = {}
    for when, cents, _oid in pending:
        day = max(1, (when - as_of).days)
        extra[day] = extra.get(day, 0) + cents
    sim = engine.simulate(plan, args.days, extra_inflows=extra)
    print(f"Forecast from actuals (pending payouts included as inflows):\n")
    _emit(reports.RENDERERS[args.format](sim), args.out)
    return 0


def cmd_save(args):
    plan = plan_from_args(args)
    PlanStore(args.store).save(args.save_name, plan)
    print(f"Saved plan {args.save_name!r}.")
    return 0


def cmd_list(args):
    entries = PlanStore(args.store).list()
    if not entries:
        print("No saved plans yet. Use: save <name> [--plan file | flags]")
    for entry in entries:
        print(f"{entry['name']}  (saved {entry['saved_at']})")
    return 0


def cmd_show(args):
    plan = PlanStore(args.store).get(args.save_name)
    print(json.dumps(plan.to_dict(), indent=2))
    return 0


def cmd_delete(args):
    PlanStore(args.store).delete(args.save_name)
    print(f"Deleted plan {args.save_name!r}.")
    return 0


def cmd_compare(args):
    store = PlanStore(args.store)
    rows = []
    for name in args.names:
        sim = engine.simulate(store.get(name), args.days)
        s = sim.summary
        rows.append([name, fm(s.starting_cash), fm(s.lowest_balance),
                     fm(s.required_starting_capital), fm(s.total_profit),
                     fm(s.ending_balance)])
    print(_table(["Plan", "Starting", "Lowest", "Capital needed",
                  "Profit", "Ending"], rows), end="")
    return 0


def cmd_export(args):
    sim = engine.simulate(plan_from_args(args), args.days)
    _emit(reports.RENDERERS[args.format](sim), args.out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cashflow_planner",
        description="Plan eBay dropshipping cash flow: payout holds, "
                    "supplier payments, refunds, safe scaling.")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, plan_args=True, **kw):
        p = sub.add_parser(name, **kw)
        if plan_args:
            add_plan_args(p)
        p.set_defaults(func=func)
        return p

    p = add("simulate", cmd_simulate, help="run one plan (alias: plan)")
    p.add_argument("--format", choices=sorted(reports.RENDERERS),
                   default="text")
    p.add_argument("--out")
    p = sub.add_parser("plan", help="alias for simulate")
    add_plan_args(p)
    p.add_argument("--format", choices=sorted(reports.RENDERERS),
                   default="text")
    p.add_argument("--out")
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("demo", help="run the built-in new-seller demo")
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--out", help="also write an HTML report here")
    p.set_defaults(func=cmd_demo)

    add("scenarios", cmd_scenarios,
        help="conservative/base/aggressive + payout holds")
    p = add("sensitivity", cmd_sensitivity,
            help="payout delay x supplier cost grid")
    p.add_argument("--metric", choices=("required", "lowest"),
                   default="required")
    p = add("safe-orders", cmd_safe_orders,
            help="max sustainable orders/day + safe growth")
    p.add_argument("--keep-reserve", action="store_true")
    p = add("required-capital", cmd_required_capital,
            help="starting capital needed for a target pace")
    p.add_argument("--keep-reserve", action="store_true")

    p = sub.add_parser("import-orders", help="analyse an orders CSV")
    p.add_argument("csv")
    p.add_argument("--payout-delay", type=int, default=21)
    p.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    p.add_argument("--save-plan", help="write derived forecast plan JSON")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("forecast", help="forecast from an orders CSV")
    p.add_argument("csv")
    add_plan_args(p)
    p.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    p.add_argument("--format", choices=sorted(reports.RENDERERS),
                   default="text")
    p.add_argument("--out")
    p.set_defaults(func=cmd_forecast)

    p = add("save", cmd_save, help="save a named plan")
    p.add_argument("save_name")
    p = sub.add_parser("list", help="list saved plans")
    p.add_argument("--store")
    p.set_defaults(func=cmd_list)
    for name, func in (("show", cmd_show), ("delete", cmd_delete)):
        p = sub.add_parser(name, help=f"{name} a saved plan")
        p.add_argument("save_name")
        p.add_argument("--store")
        p.set_defaults(func=func)
    p = sub.add_parser("compare", help="compare saved plans")
    p.add_argument("names", nargs="+")
    p.add_argument("--store")
    p.add_argument("--days", type=int, default=90)
    p.set_defaults(func=cmd_compare)

    p = add("export", cmd_export, help="export a report file")
    p.add_argument("--format", choices=sorted(reports.RENDERERS),
                   default="html")
    p.add_argument("--out", required=True)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (PlanError, StoreError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
