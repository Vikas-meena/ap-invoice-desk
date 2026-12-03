"""Human review, dashboard counters, the audit trail and the demo reset."""
from __future__ import annotations

import hmac
import shutil

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from .. import db, po_import, review, vendors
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


def require_admin(request: Request, off_code: str, off_message: str) -> None:
    if not settings.ADMIN_TOKEN:
        raise error(403, off_code, off_message)
    if not hmac.compare_digest(request.headers.get("x-admin-token", ""), settings.ADMIN_TOKEN):
        raise error(403, "BAD_ADMIN_TOKEN", "The admin token is not correct.")


async def json_object(request: Request, hint: str) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise error(400, "INVALID_BODY", hint)
    return body


VENDOR_EDITS_OFF = "Vendor master changes are switched off: no ADMIN_TOKEN is set on the server."


@router.post("/vendors", status_code=201)
async def add_vendor(request: Request):
    """Add an approved vendor by hand. A privileged change: it needs the admin token and a named person."""
    require_admin(request, "VENDOR_EDITS_DISABLED", VENDOR_EDITS_OFF)
    body = await json_object(request, "Send a JSON object with legal_name, gstin, contact_email and added_by.")
    conn = db.connect()
    try:
        return vendors.add(conn, legal_name=body.get("legal_name"), gstin=body.get("gstin"),
                           contact_email=body.get("contact_email"), payment_terms_days=body.get("payment_terms_days", 30),
                           added_by=body.get("added_by"), note=body.get("note") or "",
                           confirm_similar_name=body.get("confirm_similar_name") is True)
    except vendors.VendorError as exc:
        raise error(exc.status, exc.code, str(exc), exc.data) from exc
    finally:
        conn.close()


@router.post("/vendors/{vendor_id}/status")
async def vendor_status(vendor_id: int, request: Request):
    """Block or unblock a vendor. Invoices from a blocked vendor are held at stage 5."""
    require_admin(request, "VENDOR_EDITS_DISABLED", VENDOR_EDITS_OFF)
    body = await json_object(request, "Send a JSON object with status, changed_by and note.")
    conn = db.connect()
    try:
        return vendors.set_status(conn, vendor_id, status=body.get("status"), changed_by=body.get("changed_by"),
                                  note=body.get("note"))
    except vendors.VendorError as exc:
        raise error(exc.status, exc.code, str(exc), exc.data) from exc
    finally:
        conn.close()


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


@router.get("/purchase-orders/export.csv")
def export_pos():
    """Every PO in the import format. Also the template for a new spreadsheet."""
    conn = db.connect()
    try:
        body = po_import.export_csv(conn)
    finally:
        conn.close()
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="purchase-orders.csv"'})


@router.post("/purchase-orders/import")
async def import_pos(request: Request):
    """Multipart: file (.csv or .xlsx), dry_run ("true" to preview), imported_by, note.
    A preview needs nothing else; applying needs the admin token."""
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise error(400, "INVALID_BODY", "Send the spreadsheet as multipart form data in a field called file.")
    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read"):
        raise error(400, "NO_FILE", "Choose a .csv or .xlsx file.")
    dry_run = str(form.get("dry_run") or "").lower() in ("1", "true", "yes")
    if not dry_run:
        require_admin(request, "PO_IMPORT_DISABLED", "PO import is switched off: no ADMIN_TOKEN is set on the server.")
    data = await upload.read()
    conn = db.connect()
    try:
        return po_import.run(conn, data, upload.filename or "", dry_run=dry_run,
                             imported_by=str(form.get("imported_by") or ""), note=str(form.get("note") or ""))
    except po_import.ImportError_ as exc:
        raise error(exc.status, exc.code, str(exc), exc.data) from exc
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
    require_admin(request, "RESET_DISABLED", "Reset is switched off: no ADMIN_TOKEN is set on the server.")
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
