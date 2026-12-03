"""Reference data and the rules in force."""
from __future__ import annotations

import json

from fastapi import APIRouter

from .. import db
from ..config import settings
from ..extraction import llm_client, ocr
from ..repo import reference
from ..seed import dataset

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    conn = db.connect()
    try:
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("vendors", "purchase_orders", "invoice_runs", "audit_logs")}
    finally:
        conn.close()
    return {"ok": True, "extraction": extraction_info(), "counts": counts}


def extraction_info() -> dict:
    llm = settings.llm()
    key = llm is not None
    return {"mode": settings.EXTRACTION_MODE, "provider": llm.provider if llm else None,
            "model_id": llm.model_id if llm else None, "api_key_present": key,
            "model_in_use": key and settings.EXTRACTION_MODE != "fallback" and not llm_client.breaker_open(),
            "model_paused": llm_client.breaker_open(), "ocr_available": ocr.available(),
            "ocr_crosscheck": settings.OCR_CROSSCHECK == "on"}


@router.get("/config")
def config():
    return {
        "buyer": {"name": settings.BUYER_NAME, "gstin": settings.BUYER_GSTIN, "state_code": settings.BUYER_GSTIN[:2]},
        "tolerance": {"percent": settings.TOLERANCE_PERCENT, "amount_paise": settings.TOLERANCE_AMOUNT_PAISE,
                      "both_required": True},
        "duplicates": {"window_days": settings.DUPLICATE_WINDOW_DAYS, "max_edit_distance": settings.DUPLICATE_MAX_EDIT_DISTANCE},
        "confidence": {"high": settings.CONF_HIGH, "low": settings.CONF_LOW},
        "po_inference": {"min_score": settings.PO_MIN_SCORE, "min_margin": settings.PO_MIN_MARGIN,
                         "weights": {"amount": settings.PO_WEIGHT_AMOUNT, "lines": settings.PO_WEIGHT_LINES,
                                     "date": settings.PO_WEIGHT_DATE}},
        "extraction": extraction_info(),
        "limits": {"max_upload_bytes": settings.MAX_UPLOAD_BYTES, "max_pages": settings.MAX_PAGES},
        "pipeline_mode": settings.PIPELINE_MODE,
    }


@router.get("/samples")
def samples():
    manifest = {m["id"]: m for m in json.loads((settings.SAMPLES_DIR / "manifest.json").read_text())}
    return {"items": [{"id": s["id"], "label": s["label"], "title": s["title"], "file_name": s["file"],
                       "scan": bool(s.get("scan")), "expected_decision": s["expect"],
                       "total_paise": manifest[s["id"]]["total_paise"]} for s in dataset.INVOICES]}


@router.get("/vendors")
def vendors():
    conn = db.connect()
    try:
        return {"items": reference.vendors(conn)}
    finally:
        conn.close()


@router.get("/purchase-orders")
def purchase_orders():
    conn = db.connect()
    try:
        return {"items": reference.purchase_orders(conn)}
    finally:
        conn.close()
