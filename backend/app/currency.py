"""Exact integer BDT / paisa currency utilities.

STAR Cineplex's live Kichole API returns prices in integer paisa
(100 paisa = 1 BDT, e.g. 40000 paisa == ৳400.00).
Using integer paisa avoids all IEEE-754 floating point rounding errors.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

_BDT_RE = re.compile(r"(?:৳|BDT|Tk\.?|Taka)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(?:BDT|Tk\.?|Taka)?", re.IGNORECASE)


def bdt_to_paisa(bdt: int | float | Decimal | str) -> int:
    """Convert a BDT amount (e.g. 1500 or '1,500.50') to integer paisa."""
    if isinstance(bdt, int):
        if bdt < 0:
            raise ValueError("BDT amount cannot be negative")
        return bdt * 100
    if isinstance(bdt, str):
        return parse_bdt_to_paisa(bdt)
    try:
        dec = Decimal(str(bdt))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid BDT amount: {bdt!r}") from exc
    if dec < 0:
        raise ValueError("BDT amount cannot be negative")
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_bdt_to_paisa(raw: str) -> int:
    """Parse human-formatted BDT strings such as '৳1,500', '1200 BDT', 'Tk 450.50' into paisa."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Empty BDT string")
    text = raw.strip()
    if "-" in text:
        raise ValueError(f"Negative BDT value not permitted: {raw!r}")
    m = _BDT_RE.fullmatch(text)
    if not m:
        raise ValueError(f"Unable to parse BDT price: {raw!r}")
    num_str = m.group(1).replace(",", "")
    try:
        dec = Decimal(num_str)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric price: {raw!r}") from exc
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def paisa_to_bdt(paisa: int) -> float:
    """Return BDT value as float for display serialization."""
    return round(paisa / 100.0, 2)


def format_bdt(paisa: int) -> str:
    """Format integer paisa as '৳1,200' (or '৳1,200.50' when fractional paisa exist)."""
    if paisa < 0:
        return f"-{format_bdt(-paisa)}"
    whole, rem = divmod(paisa, 100)
    if rem == 0:
        return f"৳{whole:,}"
    return f"৳{whole:,}.{rem:02d}"
