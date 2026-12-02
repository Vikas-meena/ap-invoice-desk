"""Stage 9: the worst effect wins. Writes the decision, the ordered reasons and any vendor email draft."""
from __future__ import annotations

from ...config import settings
from ...money import inr
from ...repo import audit, runs
from ...rules import email_draft
from ...rules.model import SEVERITY
from ..context import DECISION, FINAL_STATUS, STAGE_TITLE, RunContext, StageResult


def _reasons(results: list[StageResult]) -> list[dict]:
    """Every failed or warned sub-check, worst first, then in pipeline order."""
    out = []
    for r in results:
        checks = r.details.get("checks") or []
        flagged = [c for c in checks if c["status"] in ("FAIL", "WARN")]
        if flagged:
            out += [{"code": c["code"], "stage_no": r.stage_no, "stage": STAGE_TITLE[r.stage_no], "effect": c["effect"],
                     "status": c["status"], "message": c["message"]} for c in flagged]
        elif r.status in ("FAIL", "WARN"):
            out.append({"code": r.reason_code, "stage_no": r.stage_no, "stage": STAGE_TITLE[r.stage_no],
                        "effect": r.effect, "status": r.status, "message": r.message})
    out.sort(key=lambda x: (-SEVERITY[x["effect"]], x["stage_no"]))
    return out


def _email(ctx: RunContext, results: list[StageResult]) -> dict | None:
    inv = ctx.invoice
    common = dict(
        to=ctx.vendor["contact_email"] if ctx.vendor else None,
        vendor_name=ctx.vendor["legal_name"] if ctx.vendor else (inv.vendor_name if inv else None),
        invoice_number=inv.invoice_number if inv else None,
        invoice_date=inv.invoice_date.strftime("%d %b %Y") if inv and inv.invoice_date else None,
        total=inr(inv.total) if inv and inv.total is not None else None,
        po_number=inv.po_number if inv else None, buyer_name=settings.BUYER_NAME,
        today=settings.today().strftime("%d %b %Y"))
    for r in results:
        for c in r.details.get("checks") or []:
            if c["effect"] != "REJECT":
                continue
            if c["code"] == "MISSING_CRITICAL_FIELD":
                return email_draft.draft("MISSING_CRITICAL_FIELD", missing_fields=c.get("data", {}).get("missing"), **common)
            if c["code"] == "EXACT_DUPLICATE":
                return email_draft.draft("EXACT_DUPLICATE", first_status=c.get("data", {}).get("other_status"), **common)
    return None


def run(ctx: RunContext) -> StageResult:
    """Must be called inside write_tx(): approving here is what consumes the PO balance."""
    results = ctx.results
    worst = max((SEVERITY[r.effect] for r in results), default=0)
    decision = DECISION[worst]
    reasons = _reasons(results)
    blocking = [r for r in reasons if r["effect"] != "NONE"]
    notes = [r for r in reasons if r["effect"] == "NONE"]
    if decision == "APPROVE":
        summary = "Approved: every check passed." if not notes else f"Approved with a note: {notes[0]['message']}"
    elif decision == "HOLD":
        more = f" (+{len(blocking) - 1} more)" if len(blocking) > 1 else ""
        summary = f"Held for review: {blocking[0]['message']}{more}"
    else:
        summary = f"Rejected: {blocking[0]['message']}"
    email = _email(ctx, results) if decision == "REJECT" else None

    s8 = ctx.result(8)
    balance = {k: s8.details[k] for k in ("po", "po_remaining_before", "po_remaining_after", "over_by")
               if s8 and k in s8.details} if s8 and s8.status != "SKIPPED" else {}
    runs.update(ctx.conn, ctx.run_id, system_decision=decision, final_status=FINAL_STATUS[decision],
                decision_summary=summary, reasons=reasons, email_draft=email)
    audit.append(ctx.conn, ctx.run_id, "SYSTEM", "pipeline", "DECISION_ISSUED", to_status=FINAL_STATUS[decision],
                 payload={"decision": decision, "reason_codes": [r["code"] for r in blocking], "balance": balance})
    if email:
        audit.append(ctx.conn, ctx.run_id, "SYSTEM", "pipeline", "EMAIL_DRAFTED",
                     payload={"template": email["template"], "to": email["to"]})
    return StageResult(9, "PASS", "NONE", f"DECISION_{decision}", summary,
                       {"decision": decision, "final_status": FINAL_STATUS[decision], "reasons": reasons,
                        "email_drafted": bool(email)})
