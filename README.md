# 💸 eBay Dropshipping Cash Flow Planner

**Work out how much cash you really need before eBay payouts land, how fast you can safely scale, and whether a profitable shop is about to run dry.**

Free, offline, no account, no dependencies — a Python command-line tool that simulates your shop's cash **day by day**, not just your profit per order.

![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-blue.svg)
![Tests: 98 passing](https://img.shields.io/badge/tests-98%20passing-brightgreen.svg)
![Python: 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

## The problem it fills

Every eBay profit calculator tells you the same thing: sale price − supplier cost − fees = profit. What none of them tell you is **when the money moves**.

As a dropshipper you pay your supplier **today**, but eBay may hold your payout for **~21 days as a new seller**. So a shop making $7.82 profit on every order can still go broke in week one — not because the margin is wrong, but because the cash is trapped in unpaid orders. Sellers search for this constantly ("how much money do I need to start dropshipping on eBay", "eBay payout hold cash flow"), and the existing options are per-order profit calculators, paid SaaS dashboards, or fragile spreadsheets that ignore payout timing, refunds and growth.

This planner models the timing: supplier payments out, payouts in, refunds, fees, fixed costs, credit interest — then answers the questions that actually decide whether you survive:

- How much **starting capital** do I need to never go negative?
- What is the **max orders/day** my cash can safely sustain?
- How fast can I **grow** before cash breaks?
- What changes when my payout hold drops from 21 days to 2?

## Who it benefits

- **New eBay dropshippers** facing the new-seller payout hold with limited starting cash
- **eBay sellers scaling up** who need to know if growth will starve their cash
- **Virtual assistants / store managers** planning a client's order pace and budget
- Anyone deciding between paying a supplier faster, raising prices, or slowing ads to protect cash

## Demo: profitable, but broke

```bash
python -m cashflow_planner demo
```

The built-in demo is a realistic new seller: **$500 starting cash, 5 orders/day growing 10%/week, $29.99 sale price, $17.00 supplier cost, 13.25% + $0.30 eBay fees, 3% refunds, 21-day payout hold.**

Real output (90 days):

| | New seller (21-day hold) | Same shop, established (2-day payout) |
| --- | ---: | ---: |
| Profit per order | $7.82 | $7.82 |
| First payout | day 22 | day 3 |
| Cash goes negative | **day 6** | never |
| Lowest balance | **−$1,585.17 (day 21)** | $328.83 (day 2) |
| Required starting capital | **$2,085.17** | $171.17 |
| Safe orders/day on $500 | **1.18** | 14.61 |
| Accrual profit (90 days) | $6,771.16 | $6,771.16 |

Same product, same margin, same profit — the payout delay alone multiplies the cash you need by **12×**. That is the gap this tool exists to show you *before* you spend the money.

Generated sample outputs from this demo live in [`examples/`](examples/): a Markdown report, a self-contained HTML report with a balance chart, the daily ledger CSV, scenario comparison, both plan files, and a sample orders CSV. Regenerate them any time with `python scripts/generate_examples.py`.

## Features

- **Day-by-day simulation (30/60/90/180 days, or any 1–365)** — orders with daily/weekly growth, supplier payments, net payouts, expected refunds, fixed daily/monthly costs, and credit interest (APR on negative balances up to your limit). All money is integer cents internally, so totals never drift.
- **Full plan inputs** — starting cash, orders/day, growth %, sale price, buyer shipping charged, supplier cost (item + shipping), eBay fee % + fixed fee, promoted-listings %, refund rate % and refund loss %, payout delay (presets: `new-seller` 21d, `established` 2d, `established-slow` 3d, `weekly` 7d, `same-day` 0d, or custom), supplier payment delay, fixed costs, credit limit + APR, and a safety-reserve target.
- **The answers, up front** — lowest balance and its day, first negative day, first payout day, required starting capital (exact, to the cent), extra cash needed, peak cash tied up in unpaid orders, total profit vs actual cash change, ROI on peak cash, and plain-English alerts (goes negative, exceeds credit, reserve breached, refund reserve to hold, profitable-but-broke).
- **Safe scaling** — `safe-orders` finds the max sustainable orders/day for your cash and the safe growth rate; `required-capital` prices any target pace (e.g. 10 orders/day in the demo needs $4,170.30).
- **Scenarios** — conservative / base / aggressive plus 2-day vs 7-day vs 21-day payout holds, side by side.
- **Sensitivity grid** — required capital (or lowest balance) across payout delay × supplier cost, so you can see which lever matters most.
- **Import your real orders** — tolerant CSV import (header aliases for eBay/spreadsheet exports, `$1,234.56`-style money, de-duplication, cancelled/refunded handling, per-row error reporting). It derives your real average order economics and orders/day pace, lists pending payouts with expected dates, and `forecast` projects forward from actuals with those pending payouts included as inflows.
- **Saved plans** — named plans in an atomic JSON store with a `.bak` backup and history log: `save`, `list`, `show`, `delete`, `compare`.
- **Exports** — terminal report, Markdown, JSON, daily-ledger CSV, and a self-contained HTML report (inline CSS + SVG balance chart, no JavaScript, no external files — safe to email).
- **Friendly validation** — negative prices/delays, refund rates over 100%, unknown plan fields and unreadable files all fail with plain-English errors, never silent corruption.

## How to use

No install step — you need Python 3.10+ only:

```bash
git clone https://github.com/hasnaat-anjum/ebay-dropshipping-cashflow-planner.git
cd ebay-dropshipping-cashflow-planner
python -m cashflow_planner demo
```

Plan your own shop with flags (anything you omit starts from the demo plan):

```bash
python -m cashflow_planner simulate \
  --starting-cash 800 --orders 4 --growth 5 --growth-period weekly \
  --sale-price 34.99 --shipping-charged 0 --supplier-cost 19.50 \
  --fee-pct 13.25 --fee-fixed 0.30 --promoted-pct 2 \
  --refund-rate 3 --payout-preset new-seller \
  --fixed-monthly 29.99 --reserve 200 --days 90
```

Or keep a plan file (see [`examples/demo-plan.json`](examples/demo-plan.json) — money in dollars):

```bash
python -m cashflow_planner simulate --plan examples/demo-plan.json --days 180
python -m cashflow_planner scenarios   --plan examples/demo-plan.json
python -m cashflow_planner sensitivity --plan examples/demo-plan.json
python -m cashflow_planner safe-orders --plan examples/demo-plan.json
python -m cashflow_planner required-capital --orders 10
```

Use your real orders:

```bash
python -m cashflow_planner import-orders examples/sample-orders.csv --as-of 2026-12-15
python -m cashflow_planner forecast examples/sample-orders.csv \
  --as-of 2026-12-15 --starting-cash 800 --days 60
```

Save, compare and export:

```bash
python -m cashflow_planner save my-shop --plan examples/demo-plan.json
python -m cashflow_planner save established --plan examples/established-plan.json
python -m cashflow_planner compare my-shop established
python -m cashflow_planner export --plan examples/demo-plan.json \
  --format html --out report.html
python planner.py demo        # planner.py is a shortcut entry point
```

Run `python -m cashflow_planner <command> --help` for every flag.

## How the model works

Each day, expected orders are placed. For every order cohort: the supplier is paid after `supplier_delay_days`, eBay pays out (net of percentage fee, fixed fee and promoted rate) after `payout_delay_days`, and expected refunds (refund rate × refund loss × revenue) leave after `refund_delay_days` (default 14). Fixed monthly costs leave every 30 days. A negative balance inside your credit limit accrues daily interest at APR/365. **Profit is accrual profit on orders placed; the balance is cash** — keeping those apart is what exposes the profitable-but-broke trap. Required capital and safe orders/growth are found by exact binary search over the simulation, not by approximation formulas.

Assumptions to know: order counts are expected values (fractions allowed), fees are modelled on price + shipping charged, refunds are expected values rather than individual events, and payout presets are planning estimates — check your own account's actual payout schedule.

## Technologies

- **Python 3.10+ standard library only** — zero dependencies, nothing to install
- Pure simulation core (`cashflow_planner/engine.py`) separated from CLI, reports, CSV import and storage, so every number is unit-testable
- Money as integer cents with `Decimal` percentage rounding; atomic JSON plan store with backup fallback
- 98 `unittest` tests: `python -m unittest discover -s tests`

## Project structure

```
ebay-dropshipping-cashflow-planner/
├── planner.py                  # shortcut entry point
├── cashflow_planner/
│   ├── money.py                # integer-cents parsing/formatting
│   ├── models.py               # Plan, validation, payout presets, demo
│   ├── engine.py               # simulation, scaling, scenarios, sensitivity
│   ├── importers.py            # orders CSV import + forecast-from-actuals
│   ├── store.py                # atomic named-plan store with .bak
│   ├── reports.py              # text / Markdown / JSON / CSV / HTML+SVG
│   └── cli.py                  # all subcommands
├── tests/                      # 98 unittest tests
├── examples/                   # demo plans, sample orders, generated reports
└── scripts/generate_examples.py
```

## Disclaimer

This is a planning and education tool, **not financial advice**. Payout holds, fees and refund behaviour vary by account, category and country — verify your own numbers in eBay Seller Hub, keep a cash reserve, and do not spend money you cannot afford to have tied up.

## License

MIT — see [LICENSE](LICENSE). Built by [Hasnaat Anjum](https://github.com/hasnaat-anjum).
