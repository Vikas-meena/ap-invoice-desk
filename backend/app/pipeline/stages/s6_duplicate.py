"""Stage 6: has this invoice, or one that looks like it, been received before?"""
from __future__ import annotations

from datetime import date

from ...config import settings
from ...money import inr
from ...repo import runs
from ...rules.duplicates import InvoiceKey, find_duplicates, n1, n2
from ...rules.reasons import make
from ..context import RunContext, StageResult, from_checks


def _key(row: dict) -> InvoiceKey:
    d = date.fromisoformat(row["invoice_date"]) if row["invoice_date"] else None
    return InvoiceKey(row["id"], row["run_code"], row["invoice_number"], row["invoice_number_n1"],
                      row["invoice_number_n2"], d, row["grand_total_paise"], row["final_status"])


def run(ctx: RunContext) -> StageResult:
    inv = ctx.invoice
    me = InvoiceKey(ctx.run_id, ctx.run["run_code"], inv.invoice_number, n1(inv.invoice_number),
                    n2(inv.invoice_number), inv.invoice_date, inv.total)
    earlier = [_key(r) for r in runs.earlier_live_invoices(
        ctx.conn, ctx.run_id, ctx.vendor["id"] if ctx.vendor else None, inv.vendor_gstin)]
    hits = find_duplicates(me, earlier, eps=settings.EPS_PAISE, window_days=settings.DUPLICATE_WINDOW_DAYS,
                           max_distance=settings.DUPLICATE_MAX_EDIT_DISTANCE)
    vendor = ctx.vendor["legal_name"] if ctx.vendor else (inv.vendor_name or "this vendor")
    checks = [make(h.rule, h.code, "FAIL", h.effect,
                   {"other_run_id": h.other.run_id, "other_run_code": h.other.run_code,
                    "other_invoice_number": h.other.number, "other_status": h.other.status},
                   number=inv.invoice_number or "(no number)", other=h.other.number or "(no number)",
                   run=h.other.run_code, vendor=vendor, total=inr(inv.total),
                   status=(h.other.status or "").lower())
              for h in hits]
    return from_checks(6, checks, "NO_DUPLICATE", {"compared_with": len(earlier)})
