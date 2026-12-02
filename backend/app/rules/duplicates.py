"""Stage 6: exact and suspected duplicates among a vendor's earlier live invoices."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from rapidfuzz.distance import Levenshtein


def n1(number: str | None) -> str | None:
    """Exact-match form: upper case, whitespace removed."""
    return re.sub(r"\s+", "", number).upper() or None if number else None


def n2(number: str | None) -> str | None:
    """Loose form: letters and digits only."""
    return re.sub(r"[^A-Z0-9]", "", n1(number) or "") or None


@dataclass(frozen=True)
class InvoiceKey:
    run_id: int
    run_code: str
    number: str | None
    n1: str | None
    n2: str | None
    date: date | None
    total: int | None
    status: str | None = None


@dataclass(frozen=True)
class DuplicateHit:
    rule: str            # D1..D4
    effect: str          # REJECT | HOLD
    code: str
    other: InvoiceKey


def _days_apart(a: date | None, b: date | None) -> int | None:
    return abs((a - b).days) if a and b else None


def find_duplicates(inv: InvoiceKey, earlier: list[InvoiceKey], *, eps: int, window_days: int,
                    max_distance: int) -> list[DuplicateHit]:
    hits: list[DuplicateHit] = []
    for e in earlier:
        if inv.n1 and inv.n1 == e.n1:                                                   # D1
            hits.append(DuplicateHit("D1", "REJECT", "EXACT_DUPLICATE", e))
            continue
        same_total = inv.total is not None and e.total is not None and abs(inv.total - e.total) <= eps
        if inv.n2 and inv.n2 == e.n2:                                                   # D2
            hits.append(DuplicateHit("D2", "HOLD", "DUPLICATE_NUMBER_VARIANT", e))
        if same_total and inv.date and inv.date == e.date:                              # D3
            hits.append(DuplicateHit("D3", "HOLD", "DUPLICATE_AMOUNT_DATE", e))
        apart = _days_apart(inv.date, e.date)
        if same_total and inv.n2 and e.n2 and inv.n2 != e.n2 and apart is not None and apart <= window_days:
            near = (Levenshtein.distance(inv.n2, e.n2) <= max_distance
                    or inv.n2.startswith(e.n2) or e.n2.startswith(inv.n2))
            if near:                                                                    # D4
                hits.append(DuplicateHit("D4", "HOLD", "DUPLICATE_SIMILAR_NUMBER", e))
    return hits
