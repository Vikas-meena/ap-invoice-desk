"""Stage 7: find the purchase order. Explicit number, or an inferred suggestion that a person confirms."""
from __future__ import annotations

from ...config import settings
from ...repo import reference, runs
from ...rules import po_inference
from ...rules.reasons import make
from ..context import RunContext, StageResult, from_checks


def run(ctx: RunContext) -> StageResult:
    inv, vendor = ctx.invoice, ctx.vendor
    if inv.po_number:
        po = reference.po_by_number(ctx.conn, inv.po_number)
        if po is None:
            check = make("S7", "PO_NOT_FOUND", "FAIL", "HOLD", po=inv.po_number)
        elif po["vendor_id"] != vendor["id"]:
            check = make("S7", "PO_VENDOR_MISMATCH", "FAIL", "HOLD", po=po["po_number"], owner=po["vendor_name"],
                         vendor=vendor["legal_name"])
        elif po["status"] != "OPEN":
            check = make("S7", "PO_NOT_OPEN", "FAIL", "HOLD", po=po["po_number"], status=po["status"].lower())
        else:
            ctx.po, ctx.po_match_type, ctx.po_score = po, "EXPLICIT", 1.0
            runs.update(ctx.conn, ctx.run_id, po_id=po["id"], po_match_type="EXPLICIT", po_match_score=1.0)
            check = make("S7", "PO_MATCHED_EXPLICIT", "PASS", "NONE", po=po["po_number"], vendor=vendor["legal_name"])
            result = from_checks(7, [check], "PO_MATCHED_EXPLICIT", {"match_type": "EXPLICIT", "po": po["po_number"]})
            result.message = check.message
            return result
        return from_checks(7, [check], "PO_MATCHED_EXPLICIT", {"match_type": None, "po_on_invoice": inv.po_number})

    candidates = [p for p in reference.pos_for_vendor(ctx.conn, vendor["id"])
                  if p["status"] == "OPEN" and p["remaining_paise"] > 0]
    if not candidates:
        return from_checks(7, [make("S7", "NO_PO_CANDIDATE", "FAIL", "HOLD", vendor=vendor["legal_name"])],
                           "PO_MATCHED_EXPLICIT", {"match_type": None})
    ranked = po_inference.rank(
        inv, candidates, weights=(settings.PO_WEIGHT_AMOUNT, settings.PO_WEIGHT_LINES, settings.PO_WEIGHT_DATE),
        eps=settings.EPS_PAISE, percent=settings.TOLERANCE_PERCENT, amount_limit=settings.TOLERANCE_AMOUNT_PAISE,
        window_days=settings.PO_DATE_WINDOW_DAYS)
    details = {"candidates": [s.as_dict() for s in ranked[:3]]}
    if po_inference.is_confident(ranked, settings.PO_MIN_SCORE, settings.PO_MIN_MARGIN):
        best = ranked[0]
        ctx.po = next(p for p in candidates if p["id"] == best.po_id)
        ctx.po_match_type, ctx.po_score = "INFERRED", round(best.total, 2)
        runs.update(ctx.conn, ctx.run_id, po_id=best.po_id, po_match_type="INFERRED", po_match_score=ctx.po_score)
        # An inferred PO never approves by itself: status WARN, effect HOLD, until a person confirms it.
        check = make("S7", "PO_INFERRED", "WARN", "HOLD", po=best.po_number, score=f"{best.total:.2f}")
        return from_checks(7, [check], "PO_MATCHED_EXPLICIT",
                           {**details, "match_type": "INFERRED", "suggested_po": best.po_number, "score": ctx.po_score})
    check = make("S7", "PO_AMBIGUOUS", "FAIL", "HOLD",
                 candidates=", ".join(f"{s.po_number} ({s.total:.2f})" for s in ranked[:3]))
    return from_checks(7, [check], "PO_MATCHED_EXPLICIT", {**details, "match_type": None})
