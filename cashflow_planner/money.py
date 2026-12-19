"""Money helpers.

Every monetary amount inside this project is stored as an *integer number
of cents*.  Floats are never used for stored money, so totals cannot drift
by a cent here and a cent there the way ``0.1 + 0.2`` style arithmetic does.
Percentages are applied with :class:`decimal.Decimal` and rounded half-up
to the nearest cent exactly once, at the moment a cash event is created.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

_CENT = Decimal("1")


def round_cents(value: Decimal) -> int:
    """Round a Decimal amount *already expressed in cents* to whole cents."""
    return int(value.quantize(_CENT, rounding=ROUND_HALF_UP))


def parse_money(value) -> int:
    """Parse a money value into integer cents.

    Accepts numbers (``29.99`` -> ``2999``) and tolerant strings such as
    ``"$1,234.56"``, ``" 17 "``, ``"£9.99"`` and accounting negatives
    ``"(12.00)"``.  Raises :class:`ValueError` for anything unparseable.
    """
    if isinstance(value, bool):  # bool is an int subclass; reject it loudly
        raise ValueError(f"not a money value: {value!r}")
    if isinstance(value, int):
        return value * 100
    if isinstance(value, float):
        return round_cents(Decimal(str(value)) * 100)
    if isinstance(value, Decimal):
        return round_cents(value * 100)
    if value is None:
        raise ValueError("money value is missing")
    text = str(value).strip()
    if not text:
        raise ValueError("money value is empty")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    # Strip currency symbols / codes and thousands separators.
    text = re.sub(r"(?i)\b(usd|gbp|eur|pkr|rs\.?)\b", "", text)
    text = text.replace("$", "").replace("£", "").replace("€", "")
    text = text.replace(",", "").replace(" ", "").strip()
    if text.startswith("+"):
        text = text[1:]
    if text.startswith("-"):
        negative = True
        text = text[1:]
    if not re.fullmatch(r"\d*(\.\d*)?", text) or text in ("", "."):
        raise ValueError(f"not a money value: {value!r}")
    try:
        cents = round_cents(Decimal(text) * 100)
    except InvalidOperation as exc:  # pragma: no cover - regex guards this
        raise ValueError(f"not a money value: {value!r}") from exc
    return -cents if negative else cents


def format_money(cents: int, symbol: str = "$") -> str:
    """Format integer cents as e.g. ``$1,234.56`` / ``-$42.00``."""
    if not isinstance(cents, int) or isinstance(cents, bool):
        raise TypeError("format_money expects integer cents")
    sign = "-" if cents < 0 else ""
    dollars, rem = divmod(abs(cents), 100)
    return f"{sign}{symbol}{dollars:,}.{rem:02d}"


def percent_of(cents: int, percent) -> int:
    """``percent`` percent of ``cents``, rounded half-up to whole cents."""
    return round_cents(Decimal(cents) * Decimal(str(percent)) / Decimal(100))


def scale_cents(cents: int, factor) -> int:
    """Multiply cents by a (possibly fractional) factor, e.g. order count."""
    return round_cents(Decimal(cents) * Decimal(str(factor)))


def cents_to_dollars(cents: int) -> float:
    """For JSON/report output only — never for internal arithmetic."""
    return round(cents / 100, 2)
