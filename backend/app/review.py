"""Human review of a held invoice. Deterministic: a person decides, this module checks and records it.

Everything runs inside one write transaction, so the status and the PO balance that are checked are
the ones that are changed. The pipeline's own decision (`system_decision`) is never touched.
"""
from __future__ import annotations

from datetime import date

from . import db
from .config import settings
from .money import inr
from .repo import audit, reference, runs
from .rules import email_draft

MAX_NOTE, MAX_NAME = 1000, 80


class ReviewError(Exception):
    def __init__(self, status: int, code: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.data = status, code, data or {}


def approve_blocker(run: dict) -> str | None:
    """Why this invoice cannot be approved at all, whatever the reviewer chooses."""
    if run["vendor_id"] is None:
        return "The vendor is not in the vendor master. Add the vendor first, or reject the invoice."
    if run["grand_total_paise"] is None:
        return "No grand total was read from this invoice, so there is no amount to approve."
    return None


def options(conn, run: dict) -> dict:
    """What the review dialog needs: whether a PO must be chosen, and the POs that may be chosen."""
    held = run["final_status"] == "HELD" and not run.get("superseded_by")
    blocker = approve_blocker(run) if held else None
    pos = []
    if held and run["vendor_id"] is not None:
        for po in reference.pos_for_vendor(conn, run["vendor_id"]):
            if po["status"] != "OPEN":
                continue
            pos.append({"id": po["id"], "po_number": po["po_number"], "description": po["description"],
                        "total_paise": po["total_paise"], "remaining_paise": po["remaining_paise"],
                        "suggested": po["id"] == run["po_id"]})
    if held and not blocker and not pos:
        blocker = "This vendor has no open purchase order to approve the invoice against."
    return {"can_review": held, "can_approve": held and blocker is None, "approve_blocker": blocker,
            "po_must_be_confirmed": held and run["po_match_type"] != "EXPLICIT", "po_options": pos}


def apply(conn, run_id: int, *, action: str, reviewer: str, note: str, po_id: int | None = None,
          confirm_overage: bool = False) -> dict:
    action = (action or "").strip().upper()
    reviewer, note = (reviewer or "").strip()[:MAX_NAME], (note or "").strip()[:MAX_NOTE]
    if action not in ("APPROVE", "REJECT"):
        raise ReviewError(422, "INVALID_ACTION", "The action must be APPROVE or REJECT.")
    if not reviewer:
        raise ReviewError(422, "REVIEWER_REQUIRED", "Enter your name. It is recorded in the audit trail.")
    if not note:
        raise ReviewError(422, "NOTE_REQUIRED", "Enter a note that explains the decision.")

    with db.write_tx(conn):
        run = runs.get(conn, run_id)                         # re-read under the write lock
        if run is None:
            raise ReviewError(404, "RUN_NOT_FOUND", "There is no run with that ID.")
        if run.get("superseded_by"):
            raise ReviewError(409, "RUN_RECHECKED", "This invoice was re-checked; review the newer run instead.")
        if run["final_status"] != "HELD":
            state = (run["final_status"] or "still being processed").lower()
            raise ReviewError(409, "RUN_NOT_HELD", f"Only held invoices can be reviewed. This one is {state}.")
        now = db.now_iso()
        if action == "APPROVE":
            return _approve(conn, run, reviewer, note, po_id, confirm_overage, now)
        return _reject(conn, run, reviewer, note, now)


def _approve(conn, run: dict, reviewer: str, note: str, po_id: int | None, confirm_overage: bool, now: str) -> dict:
    blocker = approve_blocker(run)
    if blocker:
        code = "VENDOR_REQUIRED" if run["vendor_id"] is None else "TOTAL_REQUIRED"
        raise ReviewError(422, code, blocker)
    chosen = po_id if po_id is not None else (run["po_id"] if run["po_match_type"] == "EXPLICIT" else None)
    if chosen is None:
        raise ReviewError(422, "PO_REQUIRED", "Choose the purchase order this invoice is approved against.")
    po = reference.po_by_id(conn, chosen)
    if po is None:
        raise ReviewError(422, "PO_NOT_FOUND", "That purchase order does not exist.")
    if po["vendor_id"] != run["vendor_id"]:
        raise ReviewError(422, "PO_VENDOR_MISMATCH", f"{po['po_number']} belongs to {po['vendor_name']}, not to this vendor.")
    if po["status"] != "OPEN":
        raise ReviewError(422, "PO_NOT_OPEN", f"{po['po_number']} is {po['status'].lower()}.")

    total, before = run["grand_total_paise"], po["remaining_paise"]   # this run is held, so it is not in `before`
    over = max(total - before, 0)
    if over and not confirm_overage:
        raise ReviewError(409, "OVERAGE_NOT_CONFIRMED",
                          f"Approving {inr(total)} exceeds the remaining balance of {po['po_number']} "
                          f"({inr(before)}) by {inr(over)}. Confirm the overage to approve.",
                          {"po_number": po["po_number"], "remaining_before_paise": before, "over_balance_by_paise": over})
    unchanged = run["po_match_type"] == "EXPLICIT" and po["id"] == run["po_id"]
    runs.update(conn, run["id"], final_status="APPROVED", po_id=po["id"],
                po_match_type="EXPLICIT" if unchanged else "CONFIRMED",
                reviewed_by=reviewer, reviewed_at=now, review_note=note)
    balance = {"po_number": po["po_number"], "remaining_before_paise": before, "remaining_after_paise": before - total}
    audit_id = audit.append(conn, run["id"], "HUMAN", reviewer, "HUMAN_APPROVED", from_status="HELD",
                            to_status="APPROVED", note=note,
                            payload={**balance, "invoice_total_paise": total, "over_balance_by_paise": over,
                                     "overage_confirmed": bool(over), "po_was": run["po_match_type"]})
    return {"run_id": run["id"], "final_status": "APPROVED", "reviewed_by": reviewer, "reviewed_at": now,
            "po": balance, "over_balance_by_paise": over, "audit_id": audit_id, "email_draft": None}


def _reject(conn, run: dict, reviewer: str, note: str, now: str) -> dict:
    vendor = reference.vendor(conn, run["vendor_id"]) if run["vendor_id"] else None
    invoice_date = date.fromisoformat(run["invoice_date"]).strftime("%d %b %Y") if run["invoice_date"] else None
    email = email_draft.draft(
        "HUMAN_REJECTED", to=vendor["contact_email"] if vendor else None,
        vendor_name=vendor["legal_name"] if vendor else run["vendor_name_raw"],
        invoice_number=run["invoice_number"], invoice_date=invoice_date,
        total=inr(run["grand_total_paise"]) if run["grand_total_paise"] is not None else None,
        po_number=None, buyer_name=settings.BUYER_NAME, today=settings.today().strftime("%d %b %Y"),
        review_note=note)
    runs.update(conn, run["id"], final_status="REJECTED", reviewed_by=reviewer, reviewed_at=now, review_note=note,
                email_draft=email)
    audit_id = audit.append(conn, run["id"], "HUMAN", reviewer, "HUMAN_REJECTED", from_status="HELD",
                            to_status="REJECTED", note=note, payload={})
    audit.append(conn, run["id"], "SYSTEM", "pipeline", "EMAIL_DRAFTED",
                 payload={"template": email["template"], "to": email["to"]})
    return {"run_id": run["id"], "final_status": "REJECTED", "reviewed_by": reviewer, "reviewed_at": now,
            "po": None, "over_balance_by_paise": 0, "audit_id": audit_id, "email_draft": email}
