"""Stage 8: invoice total against the PO's remaining balance. Runs inside the decision transaction."""
from __future__ import annotations

from ...config import settings
from ...repo import reference
from ...rules import tolerance
from ..context import RunContext, StageResult, from_checks


def run(ctx: RunContext) -> StageResult:
    po = ctx.po
    remaining = reference.remaining_paise(ctx.conn, po["id"])       # read under the write lock
    provisional = ctx.po_match_type == "INFERRED"
    check = tolerance.evaluate(ctx.invoice.total, remaining, percent=settings.TOLERANCE_PERCENT,
                               amount_limit=settings.TOLERANCE_AMOUNT_PAISE, po_number=po["po_number"],
                               po_total=po["total_paise"], provisional=provisional)
    result = from_checks(8, [check], check.code, {**check.data, "po": po["po_number"], "po_total": po["total_paise"]})
    if check.status == "PASS":
        result.message = check.message
    if provisional:
        result.message += " (Provisional: the PO is a suggestion until a reviewer confirms it.)"
    return result
