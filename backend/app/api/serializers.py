"""Shapes the API returns. Amounts stay integer paise; the front end formats them."""
from __future__ import annotations

from ..extraction.confidence import band
from ..extraction.schema import SCORED_FIELDS
from ..pipeline.context import STAGE_TITLE
from .. import review
from ..repo import audit, reference, runs

RUN_KEYS = ("id", "run_code", "source", "sample_id", "file_name", "page_count", "state", "read_path",
            "extraction_source", "extractor_model", "fallback_reason", "invoice_number", "invoice_date",
            "taxable_paise", "tax_paise", "grand_total_paise", "system_decision", "final_status",
            "decision_summary", "reviewed_by", "reviewed_at", "review_note", "created_at", "completed_at",
            "duration_ms")


def _main_reason(run: dict) -> dict | None:
    reasons = run.get("reasons") or []
    blocking = [r for r in reasons if r["effect"] != "NONE"] or reasons
    return {"code": blocking[0]["code"], "message": blocking[0]["message"]} if blocking else None


def run_summary(run: dict) -> dict:
    return {**{k: run[k] for k in ("id", "run_code", "created_at", "source", "sample_id", "file_name", "state",
                                   "invoice_number", "invoice_date", "grand_total_paise", "system_decision",
                                   "final_status", "extraction_source", "duration_ms", "po_match_type",
                                   "reviewed_by", "reviewed_at")},
            "vendor_name": run.get("vendor_name"), "po_number": run.get("po_number"),
            "main_reason": _main_reason(run),
            "can_review": run["final_status"] == "HELD" and not run.get("superseded_by"),
            "superseded_by": run.get("superseded_by"), "superseded_by_code": run.get("superseded_by_code")}


def _link(conn, run_id: int | None) -> dict | None:
    other = runs.get(conn, run_id) if run_id else None
    return {"id": other["id"], "run_code": other["run_code"], "final_status": other["final_status"]} if other else None


def run_detail(conn, run_id: int) -> dict | None:
    run = runs.get(conn, run_id)
    if run is None:
        return None
    vendor = reference.vendor(conn, run["vendor_id"]) if run["vendor_id"] else None
    po = reference.po_by_id(conn, run["po_id"]) if run["po_id"] else None
    fields, line_items, extras = [], [], {}
    for f in runs.fields(conn, run_id):
        if f["field_name"] == "line_items":
            line_items = f["value_json"] or []
        elif f["field_name"] in SCORED_FIELDS:
            fields.append({"name": f["field_name"], "value": f["value_text"], "clarity": f["clarity"],
                           "evidence": f["evidence"], "confidence": f["confidence"], "band": band(f["confidence"]),
                           "source": f["source"], "flagged": f["flagged"]})
        else:
            extras[f["field_name"]] = f["value_text"]
    stages = [{"stage_no": s["stage_no"], "stage_key": s["stage_key"], "title": STAGE_TITLE[s["stage_no"]],
               "status": s["status"], "effect": s["effect"], "reason_code": s["reason_code"], "message": s["message"],
               "duration_ms": s["duration_ms"], "details": s["details"]} for s in runs.stage_results(conn, run_id)]
    duplicates = [c["data"] | {"rule": c["id"], "code": c["code"], "message": c["message"]}
                  for s in stages if s["stage_no"] == 6 for c in s["details"].get("checks", []) if c.get("data")]
    return {
        "run": {**{k: run[k] for k in RUN_KEYS},
                "recheck_of": _link(conn, run.get("recheck_of")), "superseded_by": _link(conn, run.get("superseded_by")),
                "can_recheck": run["final_status"] == "HELD" and not run.get("superseded_by"),
                "vendor_name_on_invoice": run["vendor_name_raw"], "vendor_gstin_on_invoice": run["vendor_gstin_raw"],
                "vendor": {"id": vendor["id"], "code": vendor["vendor_code"], "legal_name": vendor["legal_name"],
                           "gstin": vendor["gstin"], "contact_email": vendor["contact_email"]} if vendor else None,
                "po": {"id": po["id"], "po_number": po["po_number"], "match_type": run["po_match_type"],
                       "score": run["po_match_score"], "description": po["description"], "total_paise": po["total_paise"],
                       "billed_paise": po["billed_paise"], "remaining_paise": po["remaining_paise"]} if po else None},
        "fields": fields, "line_items": line_items, "extras": extras, "stages": stages,
        "reasons": run["reasons"] or [], "duplicates": duplicates, "email_draft": run["email_draft"],
        "review": review.options(conn, run),
        "audit": [{k: a[k] for k in ("id", "created_at", "actor_type", "actor", "action", "from_status", "to_status",
                                     "note", "payload")} for a in audit.for_run(conn, run_id)],
        "page_images": [f"/api/runs/{run_id}/pages/{n}.jpg" for n in range(1, run["page_count"] + 1)],
        "pdf_url": f"/api/runs/{run_id}/pdf",
    }
