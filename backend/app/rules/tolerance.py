"""Stage 8: invoice total against the PO's remaining unbilled balance."""
from __future__ import annotations

from ..money import inr
from .model import Check
from .reasons import make


def evaluate(total: int, remaining: int, *, percent: int, amount_limit: int, po_number: str = "",
             po_total: int | None = None, provisional: bool = False) -> Check:
    over = total - remaining
    pct = round(over * 100 / remaining, 2) if remaining > 0 and over > 0 else 0
    data = {"invoice_total": total, "po_remaining_before": remaining, "over_by": max(over, 0),
            "over_percent": pct, "po_remaining_after": remaining - total, "provisional": provisional,
            "tolerance_percent": percent, "tolerance_amount": amount_limit}
    if remaining <= 0:
        billed = inr(po_total - remaining) if po_total is not None else "the full value"
        return make("S8", "PO_FULLY_BILLED", "FAIL", "HOLD", data, po=po_number, billed=billed)
    if over <= 0:
        return make("S8", "WITHIN_PO_BALANCE", "PASS", "NONE", data, total=inr(total), remaining=inr(remaining),
                    after=inr(remaining - total))
    # Both limits must hold: at most `percent` of the remaining balance AND strictly under the amount limit.
    if over * 100 <= percent * remaining and over < amount_limit:
        return make("S8", "WITHIN_TOLERANCE", "WARN", "NONE", data, over=inr(over), pct=f"{pct:.2f}",
                    tol_pct=percent, tol_amt=inr(amount_limit))
    return make("S8", "EXCEEDS_PO_BALANCE", "FAIL", "HOLD", data, total=inr(total), remaining=inr(remaining),
                over=inr(over), pct=f"{pct:.2f}")
