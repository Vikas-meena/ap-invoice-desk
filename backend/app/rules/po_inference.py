"""Stage 7: when no PO number is printed, score the vendor's open POs and suggest one."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from rapidfuzz import fuzz

from .model import Invoice


@dataclass(frozen=True)
class PoScore:
    po_number: str
    po_id: int
    total: float
    amount_fit: float
    line_similarity: float
    date_fit: float

    def as_dict(self) -> dict:
        return {"po": self.po_number, "score": round(self.total, 2), "amount_fit": self.amount_fit,
                "line_similarity": round(self.line_similarity, 2), "date_fit": self.date_fit}


def amount_fit(total: int, remaining: int, *, eps: int, percent: int, amount_limit: int) -> float:
    over = total - remaining
    if -eps <= over <= 0 or (over > 0 and over * 100 <= percent * remaining and over < amount_limit):
        return 1.0                      # the invoice uses up the balance, within tolerance
    if over < 0:
        return 0.5                      # possible part-billing
    return 0.0                          # does not fit this PO


def line_similarity(inv: Invoice, po: dict) -> float:
    po_lines = [str(ln.get("description", "")).lower() for ln in po.get("line_items", [])] or [po["description"].lower()]
    inv_lines = [ln.description.lower() for ln in inv.lines]
    if not inv_lines:
        return 0.0
    best = [max(fuzz.token_set_ratio(a, b) for b in po_lines) / 100 for a in inv_lines]
    return sum(best) / len(best)


def date_fit(invoice_date: date | None, po_date: str, window_days: int) -> float:
    if invoice_date is None:
        return 0.0
    start = date.fromisoformat(po_date)
    return 1.0 if start <= invoice_date <= start + timedelta(days=window_days) else 0.0


def score_po(inv: Invoice, po: dict, *, weights: tuple[float, float, float], eps: int, percent: int,
             amount_limit: int, window_days: int) -> PoScore:
    a = amount_fit(inv.total or 0, po["remaining_paise"], eps=eps, percent=percent, amount_limit=amount_limit)
    l = line_similarity(inv, po)
    d = date_fit(inv.invoice_date, po["po_date"], window_days)
    return PoScore(po["po_number"], po["id"], weights[0] * a + weights[1] * l + weights[2] * d, a, l, d)


def rank(inv: Invoice, candidates: list[dict], **kw) -> list[PoScore]:
    return sorted((score_po(inv, po, **kw) for po in candidates), key=lambda s: -s.total)


def is_confident(ranked: list[PoScore], min_score: float, min_margin: float) -> bool:
    if not ranked or ranked[0].total < min_score:
        return False
    return len(ranked) == 1 or ranked[0].total - ranked[1].total >= min_margin
