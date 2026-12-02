"""Money is an integer number of paise everywhere outside the extraction schema."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def to_paise(value) -> int | None:
    """Rupees (Decimal, str, int or float) to integer paise. None stays None."""
    if value is None:
        return None
    d = value if isinstance(value, Decimal) else Decimal(str(value))
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def group_indian(n: int) -> str:
    """1234567 -> 12,34,567"""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if n < 0 else "") + s


def inr(paise: int | None) -> str:
    """Display form used in reason messages: whole rupees unless paise are present."""
    if paise is None:
        return "n/a"
    rupees, rem = divmod(abs(paise), 100)
    text = group_indian(rupees) + (f".{rem:02d}" if rem else "")
    return ("-" if paise < 0 else "") + "₹" + text
