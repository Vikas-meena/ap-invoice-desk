"""Human review, dashboard counters, the audit trail and the demo reset."""
from __future__ import annotations

import hmac
import shutil

from fastapi import APIRouter, HTTPException, Query, Request

from .. import db, review
from ..config import settings
from ..pipeline import orchestrator
from ..pipeline.hub import hub
from ..repo import audit, reference, runs
from ..seed.seed_db import seed_if_empty

router = APIRouter(prefix="/api")


def error(status: int, code: str, message: str, data: dict | None = None) -> HTTPException:
    body = {"code": code, "message": message}
    if data:
        body["data"] = data
    return HTTPException(status, {"error": body})


@router.post("/runs/{run_id}/review")
async def review_run(run_id: int, request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise error(400, "INVALID_BODY", "Send a JSON object with action, reviewer and note.")
    po_id = body.get("po_id")
    if po_id is not None and not (isinstance(po_id, int) and not isinstance(po_id, bool)):
        raise error(422, "PO_NOT_FOUND", "That purchase order does not exist.")
    conn = db.connect()
    try:
        return review.apply(conn, run_id, action=str(body.get("action") or ""), reviewer=str(body.get("reviewer") or ""),
                            note=str(body.get("note") or ""), po_id=po_id,
                            confirm_overage=body.get("confirm_overage") is True)
    except review.ReviewError as exc:
        raise error(exc.status, exc.code, str(exc), exc.data) from exc
    finally:
        conn.close()


@router.get("/dashboard/kpis")
def kpis():
    conn = db.connect()
    try:
        return runs.kpis(conn)
    finally:
        conn.close()


@router.get("/purchase-orders/{po_id}")
def purchase_order(po_id: int):
    conn = db.connect()
    try:
        po = reference.po_by_id(conn, po_id)
        if po is None:
            raise error(404, "PO_NOT_FOUND", "That purchase order does not exist.")
        return {"po": po, "invoices": runs.for_po(conn, po_id)}
    finally:
        conn.close()


@router.get("/audit")
def audit_rows(run_id: int | None = None, limit: int = Query(100, ge=1, le=500)):
    conn = db.connect()
    try:
        return {"items": audit.recent(conn, run_id=run_id, limit=limit)}
    finally:
        conn.close()


@router.get("/audit/verify")
def audit_verify():
    conn = db.connect()
    try:
        return audit.verify(conn)
    finally:
        conn.close()


@router.post("/admin/reset")
def reset(request: Request):
    """Demo control: wipes every run and the audit trail, then reseeds. It would not exist in production."""
    if not settings.ADMIN_TOKEN:
        raise error(403, "RESET_DISABLED", "Reset is switched off: no ADMIN_TOKEN is set on the server.")
    if not hmac.compare_digest(request.headers.get("x-admin-token", ""), settings.ADMIN_TOKEN):
        raise error(403, "BAD_ADMIN_TOKEN", "The admin token is not correct.")
    try:
        with orchestrator.exclusive():                      # no run is in progress, and none can start
            for suffix in ("", "-wal", "-shm"):
                settings.db_path.with_name(settings.db_path.name + suffix).unlink(missing_ok=True)
            for folder in ("uploads", "pages"):
                shutil.rmtree(settings.DATA_DIR / folder, ignore_errors=True)
                (settings.DATA_DIR / folder).mkdir(parents=True, exist_ok=True)
            hub.clear()
            conn = db.connect()
            try:
                db.init_schema(conn)
                seeded = seed_if_empty(conn)
            finally:
                conn.close()
    except orchestrator.Busy as exc:
        raise error(409, "BUSY", "An invoice is being processed. Try again in a moment.") from exc
    return {"ok": True, "vendors": seeded.get("vendors", 0), "purchase_orders": seeded.get("purchase_orders", 0),
            "seeded_runs": seeded.get("seeded_runs", 0)}
