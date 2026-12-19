"""Report renderers: terminal text, Markdown, JSON, CSV and HTML.

The HTML report is a single self-contained file — inline CSS, an inline
SVG balance chart, no JavaScript and no external assets — so it can be
emailed or archived as-is.  All user text is HTML-escaped.
"""
from __future__ import annotations

import csv
import html
import io
import json

from .engine import Simulation
from .money import cents_to_dollars, format_money as fm


def _summary_lines(sim: Simulation) -> list:
    p, s = sim.plan, sim.summary
    lines = [
        ("Starting cash", fm(s.starting_cash)),
        ("Orders/day (start)", f"{p.orders_per_day:g}"
         + (f", growing {p.growth_pct:g}%/{p.growth_period}"
            if p.growth_pct else "")),
        ("Sale price + shipping", fm(p.revenue_per_order)),
        ("Supplier cost / order", fm(p.supplier_cost)),
        ("Fees / order", fm(p.fee_per_order() + p.promoted_per_order())),
        ("Profit / order", fm(p.profit_per_order())),
        ("Payout delay", f"{p.payout_delay_days} days"),
        ("Supplier paid after", f"{p.supplier_delay_days} days"),
        ("First payout", f"day {s.first_payout_day}"
         if s.first_payout_day else "none in horizon"),
        ("Lowest balance", f"{fm(s.lowest_balance)} (day {s.lowest_day})"),
        ("Required starting capital", fm(s.required_starting_capital)),
        ("Extra cash needed", fm(s.max_cash_needed)),
        ("Peak cash tied up", f"{fm(s.peak_cash_tied_up)} "
         f"(day {s.peak_tied_day})"),
        ("Total orders", f"{s.total_orders:g}"),
        ("Accrual profit", fm(s.total_profit)),
        ("Cash change", fm(s.cash_change)),
        ("Ending balance", fm(s.ending_balance)),
        ("ROI on peak cash", f"{s.roi_on_peak_cash_pct}%"
         if s.roi_on_peak_cash_pct is not None else "n/a"),
    ]
    return lines


def render_text(sim: Simulation) -> str:
    s = sim.summary
    out = [f"eBay Dropshipping Cash Flow Planner — {sim.plan.name}",
           f"{s.days}-day simulation", "=" * 64]
    width = max(len(k) for k, _ in _summary_lines(sim))
    out += [f"{k:<{width}}  {v}" for k, v in _summary_lines(sim)]
    out += ["", "Alerts:"]
    out += [f"  [{a.level.upper()}] {a.message}" for a in s.alerts]
    out += ["", "Weekly balance snapshot:"]
    for row in sim.rows:
        if row.day % 7 == 0 or row.day in (1, s.days, s.lowest_day):
            out.append(f"  day {row.day:>3}: balance {fm(row.balance):>12}  "
                       f"tied up {fm(row.cash_tied_up):>12}  "
                       f"orders {row.orders:.1f}")
    return "\n".join(out) + "\n"


def render_markdown(sim: Simulation) -> str:
    s = sim.summary
    out = [f"# Cash-flow plan: {sim.plan.name}", "",
           f"_{s.days}-day simulation by eBay Dropshipping Cash Flow Planner._",
           "", "## Summary", "", "| Item | Value |", "| --- | --- |"]
    out += [f"| {k} | {v} |" for k, v in _summary_lines(sim)]
    out += ["", "## Alerts", ""]
    out += [f"- **{a.level}**: {a.message}" for a in s.alerts]
    out += ["", "## Daily ledger", "",
            "| Day | Orders | Supplier out | Payouts in | Refunds | "
            "Fixed | Interest | Balance | Tied up |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in sim.rows:
        out.append(
            f"| {r.day} | {r.orders:.2f} | {fm(r.supplier_out)} | "
            f"{fm(r.payouts_in + r.other_in)} | {fm(r.refunds_out)} | "
            f"{fm(r.fixed_costs)} | {fm(r.interest)} | {fm(r.balance)} | "
            f"{fm(r.cash_tied_up)} |")
    out += ["", "_Planning estimate only — not financial advice._", ""]
    return "\n".join(out)


def simulation_to_dict(sim: Simulation) -> dict:
    s = sim.summary
    return {
        "plan": sim.plan.to_dict(),
        "summary": {
            "days": s.days,
            "starting_cash": cents_to_dollars(s.starting_cash),
            "ending_balance": cents_to_dollars(s.ending_balance),
            "lowest_balance": cents_to_dollars(s.lowest_balance),
            "lowest_day": s.lowest_day,
            "first_negative_day": s.first_negative_day,
            "first_payout_day": s.first_payout_day,
            "required_starting_capital":
                cents_to_dollars(s.required_starting_capital),
            "max_cash_needed": cents_to_dollars(s.max_cash_needed),
            "total_orders": s.total_orders,
            "total_revenue": cents_to_dollars(s.total_revenue),
            "total_supplier": cents_to_dollars(s.total_supplier),
            "total_fees": cents_to_dollars(s.total_fees),
            "total_refunds": cents_to_dollars(s.total_refunds),
            "total_fixed": cents_to_dollars(s.total_fixed),
            "total_interest": cents_to_dollars(s.total_interest),
            "total_profit": cents_to_dollars(s.total_profit),
            "cash_change": cents_to_dollars(s.cash_change),
            "peak_cash_tied_up": cents_to_dollars(s.peak_cash_tied_up),
            "peak_tied_day": s.peak_tied_day,
            "roi_on_peak_cash_pct": s.roi_on_peak_cash_pct,
            "profit_but_broke": s.profit_but_broke,
            "alerts": [{"level": a.level, "message": a.message,
                        "day": a.day} for a in s.alerts],
        },
        "daily": [{
            "day": r.day, "orders": round(r.orders, 4),
            "supplier_out": cents_to_dollars(r.supplier_out),
            "payouts_in": cents_to_dollars(r.payouts_in),
            "other_in": cents_to_dollars(r.other_in),
            "refunds_out": cents_to_dollars(r.refunds_out),
            "fees": cents_to_dollars(r.fees),
            "fixed_costs": cents_to_dollars(r.fixed_costs),
            "interest": cents_to_dollars(r.interest),
            "net_cash": cents_to_dollars(r.net_cash),
            "balance": cents_to_dollars(r.balance),
            "cash_tied_up": cents_to_dollars(r.cash_tied_up),
            "pending_payouts": cents_to_dollars(r.pending_payouts),
        } for r in sim.rows],
    }


def render_json(sim: Simulation) -> str:
    return json.dumps(simulation_to_dict(sim), indent=2) + "\n"


def render_csv(sim: Simulation) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["day", "orders", "supplier_out", "payouts_in",
                     "other_in", "refunds_out", "fees_in_payouts",
                     "fixed_costs", "interest", "net_cash", "balance",
                     "cash_tied_up", "pending_payouts"])
    for r in sim.rows:
        writer.writerow([
            r.day, f"{r.orders:.4f}",
            f"{cents_to_dollars(r.supplier_out):.2f}",
            f"{cents_to_dollars(r.payouts_in):.2f}",
            f"{cents_to_dollars(r.other_in):.2f}",
            f"{cents_to_dollars(r.refunds_out):.2f}",
            f"{cents_to_dollars(r.fees):.2f}",
            f"{cents_to_dollars(r.fixed_costs):.2f}",
            f"{cents_to_dollars(r.interest):.2f}",
            f"{cents_to_dollars(r.net_cash):.2f}",
            f"{cents_to_dollars(r.balance):.2f}",
            f"{cents_to_dollars(r.cash_tied_up):.2f}",
            f"{cents_to_dollars(r.pending_payouts):.2f}"])
    return buf.getvalue()


def _svg_chart(sim: Simulation, width=860, height=280) -> str:
    rows = sim.rows
    values = [r.balance for r in rows] + [0, sim.plan.safety_reserve]
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    pad = 36

    def x(day):
        return pad + (day - 1) / max(1, len(rows) - 1) * (width - 2 * pad)

    def y(cents):
        return height - pad - (cents - lo) / span * (height - 2 * pad)

    points = " ".join(f"{x(r.day):.1f},{y(r.balance):.1f}" for r in rows)
    zero_y = y(0)
    lowest = min(rows, key=lambda r: r.balance)
    return (
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Daily cash balance chart" '
        f'style="width:100%;height:auto;background:#0b1e3a;border-radius:10px">'
        f'<line x1="{pad}" y1="{zero_y:.1f}" x2="{width-pad}" '
        f'y2="{zero_y:.1f}" stroke="#e05252" stroke-dasharray="5 4"/>'
        f'<text x="{pad}" y="{zero_y-6:.1f}" fill="#ffb3b3" '
        f'font-size="12">$0 line</text>'
        f'<polyline fill="none" stroke="#ffc400" stroke-width="2.5" '
        f'points="{points}"/>'
        f'<circle cx="{x(lowest.day):.1f}" cy="{y(lowest.balance):.1f}" '
        f'r="5" fill="#e05252"/>'
        f'<text x="{x(lowest.day):.1f}" y="{y(lowest.balance)-12:.1f}" '
        f'fill="#ffffff" font-size="12" text-anchor="middle">'
        f'lowest {html.escape(fm(lowest.balance))} · day {lowest.day}</text>'
        f'<text x="{pad}" y="{height-10}" fill="#bcd2f5" font-size="12">'
        f'day 1</text>'
        f'<text x="{width-pad}" y="{height-10}" fill="#bcd2f5" '
        f'font-size="12" text-anchor="end">day {len(rows)}</text></svg>')


def render_html(sim: Simulation) -> str:
    s = sim.summary
    esc = html.escape
    summary_rows = "\n".join(
        f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>"
        for k, v in _summary_lines(sim))
    alert_items = "\n".join(
        f'<li class="{esc(a.level)}"><strong>{esc(a.level)}</strong>: '
        f"{esc(a.message)}</li>" for a in s.alerts)
    ledger = "\n".join(
        f"<tr><td>{r.day}</td><td>{r.orders:.2f}</td>"
        f"<td>{fm(r.supplier_out)}</td><td>{fm(r.payouts_in + r.other_in)}</td>"
        f"<td>{fm(r.refunds_out)}</td><td>{fm(r.fixed_costs)}</td>"
        f"<td>{fm(r.interest)}</td>"
        f'<td class="{"neg" if r.balance < 0 else ""}">{fm(r.balance)}</td>'
        f"<td>{fm(r.cash_tied_up)}</td></tr>" for r in sim.rows)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cash-flow plan: {esc(sim.plan.name)}</title>
<style>
body{{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:0;background:#f4f6fb;color:#16233c}}
main{{max-width:920px;margin:0 auto;padding:28px 18px 48px}}
h1{{color:#0b1e3a;margin-bottom:4px}} .sub{{color:#5a6b8c;margin-top:0}}
.card{{background:#fff;border-radius:12px;padding:18px 20px;margin:16px 0;
box-shadow:0 1px 4px rgba(11,30,58,.10);overflow-x:auto}}
table{{border-collapse:collapse;width:100%;font-size:14px}}
th,td{{text-align:left;padding:6px 10px;border-bottom:1px solid #e4e9f4}}
td{{text-align:right;font-variant-numeric:tabular-nums}}
.summary th{{font-weight:600}} .neg{{color:#c0392b;font-weight:700}}
li.critical{{color:#c0392b}} li.warning{{color:#9a6a00}}
footer{{color:#5a6b8c;font-size:13px}}
</style></head><body><main>
<h1>eBay Dropshipping Cash Flow Planner</h1>
<p class="sub">{esc(sim.plan.name)} · {s.days}-day simulation</p>
<div class="card">{_svg_chart(sim)}</div>
<div class="card"><h2>Summary</h2>
<table class="summary">{summary_rows}</table></div>
<div class="card"><h2>Alerts</h2><ul>{alert_items}</ul></div>
<div class="card"><h2>Daily ledger</h2><table>
<tr><th>Day</th><th>Orders</th><th>Supplier out</th><th>Payouts in</th>
<th>Refunds</th><th>Fixed</th><th>Interest</th><th>Balance</th>
<th>Tied up</th></tr>
{ledger}</table></div>
<footer>Planning estimate only — not financial advice. Generated locally;
no data left your computer.</footer>
</main></body></html>
"""


RENDERERS = {"text": render_text, "md": render_markdown,
             "markdown": render_markdown, "json": render_json,
             "csv": render_csv, "html": render_html}
