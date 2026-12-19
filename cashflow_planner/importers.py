"""Import real orders from a CSV export and forecast from actuals.

Header names are matched through aliases, so exports from eBay, a
spreadsheet you keep yourself, or most order-management tools work
without renaming columns.  Money cells are tolerant (``$1,234.56``,
``17``, ``(5.00)``).  Rows are de-duplicated by order id when present,
otherwise by their full contents.  Bad rows are reported, never silently
swallowed, and never abort the whole import.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .models import Plan
from .money import parse_money

ALIASES = {
    "order_id": {"order id", "order_id", "orderid", "order number",
                 "order no", "id", "transaction id"},
    "date": {"date", "sale date", "order date", "sold date", "created",
             "order created date", "purchase date"},
    "sale_price": {"sale price", "sale_price", "price", "item price",
                   "sold price", "total", "order total", "gross",
                   "gross amount", "revenue", "amount"},
    "shipping_charged": {"shipping charged", "shipping", "postage charged",
                         "buyer shipping", "shipping cost charged"},
    "supplier_cost": {"supplier cost", "supplier_cost", "cost", "cogs",
                      "item cost", "purchase cost", "supplier price"},
    "fees": {"fees", "fee", "ebay fees", "ebay fee", "final value fee",
             "fvf", "selling fees", "total fees"},
    "status": {"status", "order status", "state", "payment status",
               "payout status"},
}
_CANCELLED = {"cancelled", "canceled", "void", "voided"}
_REFUNDED = {"refunded", "refund", "returned", "return"}
_PENDING = {"pending", "shipped", "processing", "awaiting payout",
            "on hold", "hold", "in transit", "delivered", "completed",
            "paid", ""}


@dataclass
class Order:
    order_id: str
    day: date
    sale_price: int          # cents
    shipping_charged: int = 0
    supplier_cost: int = 0
    fees: int = 0
    status: str = ""

    @property
    def revenue(self) -> int:
        return self.sale_price + self.shipping_charged

    @property
    def payout(self) -> int:
        return self.revenue - self.fees


@dataclass
class ImportResult:
    orders: list = field(default_factory=list)
    errors: list = field(default_factory=list)      # "row N: ..."
    duplicates: int = 0
    cancelled: int = 0

    # -- derived economics -------------------------------------------------
    def _active(self):
        return [o for o in self.orders
                if o.status.lower() not in _CANCELLED]

    @property
    def count(self) -> int:
        return len(self._active())

    @property
    def span_days(self) -> int:
        # Span of the whole export (cancelled rows still mark the period
        # the export covers, so they count toward the pace denominator).
        if not self.orders:
            return 0
        return (max(o.day for o in self.orders)
                - min(o.day for o in self.orders)).days + 1

    @property
    def orders_per_day(self) -> float:
        return round(self.count / self.span_days, 2) if self.span_days else 0.0

    def _avg(self, attr) -> int:
        active = self._active()
        if not active:
            return 0
        return round(sum(getattr(o, attr) for o in active) / len(active))

    @property
    def avg_sale_price(self) -> int:
        return self._avg("sale_price")

    @property
    def avg_shipping_charged(self) -> int:
        return self._avg("shipping_charged")

    @property
    def avg_supplier_cost(self) -> int:
        return self._avg("supplier_cost")

    @property
    def avg_fees(self) -> int:
        return self._avg("fees")

    @property
    def implied_fee_pct(self) -> float:
        revenue = sum(o.revenue for o in self._active())
        fees = sum(o.fees for o in self._active())
        return round(fees / revenue * 100, 2) if revenue else 0.0

    @property
    def refund_rate_pct(self) -> float:
        active = self._active()
        if not active:
            return 0.0
        refunded = sum(1 for o in active
                       if o.status.lower() in _REFUNDED)
        return round(refunded / len(active) * 100, 2)

    def pending_payouts(self, payout_delay_days: int, as_of: date) -> list:
        """[(expected_date, cents, order_id)] for not-yet-paid-out orders.

        An order counts as pending when its status is not refunded/
        cancelled and its expected payout date is after ``as_of`` — or
        its status explicitly says it is still on hold/pending.
        """
        out = []
        for order in self._active():
            if order.status.lower() in _REFUNDED:
                continue
            expected = order.day + timedelta(days=payout_delay_days)
            if expected > as_of or order.status.lower() in {
                    "pending", "on hold", "hold", "awaiting payout"}:
                out.append((max(expected, as_of + timedelta(days=1)),
                            order.payout, order.order_id))
        return sorted(out)

    def to_plan(self, base: Plan | None = None, **overrides) -> Plan:
        """A forecast Plan built from the imported averages."""
        if self.count == 0:
            raise ValueError("no usable orders to build a forecast from")
        plan = base or Plan()
        changes = dict(
            name=overrides.pop("name", "Forecast from imported orders"),
            orders_per_day=self.orders_per_day,
            sale_price=max(1, self.avg_sale_price),
            shipping_charged=self.avg_shipping_charged,
            supplier_cost=self.avg_supplier_cost,
            fee_pct=self.implied_fee_pct if self.avg_fees else plan.fee_pct,
            fee_fixed=0 if self.avg_fees else plan.fee_fixed,
            refund_rate_pct=self.refund_rate_pct,
        )
        changes.update(overrides)
        return plan.with_changes(**changes)


def _normalise_header(header: str) -> str:
    return " ".join(str(header).strip().lower().replace("_", " ").split())


def _column_map(fieldnames) -> dict:
    mapping = {}
    for raw in fieldnames or []:
        norm = _normalise_header(raw)
        for canonical, aliases in ALIASES.items():
            if norm in aliases and canonical not in mapping:
                mapping[canonical] = raw
    return mapping


def _parse_date(text: str) -> date:
    text = str(text).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y",
                "%d-%m-%Y", "%b %d, %Y", "%d %b %Y"):
        try:
            from datetime import datetime
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # ISO datetime, e.g. 2026-12-01T10:30:00
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        raise ValueError(f"unrecognised date {text!r}")


def import_orders_csv(source) -> ImportResult:
    """Import from a path or a text string of CSV."""
    if isinstance(source, (str, Path)) and "\n" not in str(source) \
            and Path(source).is_file():
        text = Path(source).read_text(encoding="utf-8-sig")
    else:
        text = str(source)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV has no header row")
    columns = _column_map(reader.fieldnames)
    missing = [c for c in ("date", "sale_price") if c not in columns]
    if missing:
        raise ValueError(
            "CSV is missing required column(s): " + ", ".join(missing)
            + f" (found: {', '.join(reader.fieldnames)})")

    result = ImportResult()
    seen = set()
    for lineno, row in enumerate(reader, start=2):
        if not row or all(not str(v).strip() for v in row.values() if v):
            continue
        try:
            def cell(canonical, default=""):
                raw = columns.get(canonical)
                value = row.get(raw) if raw else None
                return default if value is None else str(value).strip()

            def money(canonical):
                value = cell(canonical)
                return parse_money(value) if value else 0

            order = Order(
                order_id=cell("order_id") or f"row-{lineno}",
                day=_parse_date(cell("date")),
                sale_price=money("sale_price"),
                shipping_charged=money("shipping_charged"),
                supplier_cost=money("supplier_cost"),
                fees=money("fees"),
                status=cell("status"),
            )
            if order.sale_price < 0 or order.supplier_cost < 0:
                raise ValueError("negative sale price / supplier cost")
        except ValueError as exc:
            result.errors.append(f"row {lineno}: {exc}")
            continue
        key = (order.order_id if columns.get("order_id")
               else (order.day, order.sale_price, order.supplier_cost,
                     order.fees, order.status))
        if key in seen:
            result.duplicates += 1
            continue
        seen.add(key)
        if order.status.lower() in _CANCELLED:
            result.cancelled += 1
        result.orders.append(order)
    result.orders.sort(key=lambda o: o.day)
    return result
