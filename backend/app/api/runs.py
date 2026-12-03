"""Start runs and read them back."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from .. import db, recheck
from ..config import settings
from ..pipeline import orchestrator
from ..pipeline.stages.s1_intake import IntakeError, create_run
from ..repo import runs
from ..seed import dataset
from .serializers import run_detail, run_summary

router = APIRouter(prefix="/api")
MAX_QUEUE = 20


def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"error": {"code": code, "message": message}})


@router.post("/runs", status_code=202)
async def start_run(request: Request):
    """Accepts a PDF upload (multipart field `file`) or a sample ({"sample_id": "S-03"})."""
    content_type = request.headers.get("content-type", "")
    data, file_name, sample_id = None, None, None
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload, sample_id = form.get("file"), form.get("sample_id")
        if upload is not None and hasattr(upload, "read"):
            data, file_name = await upload.read(), upload.filename or "invoice.pdf"
    elif content_type.startswith("application/json"):
        body = await request.json()
        sample_id = body.get("sample_id") if isinstance(body, dict) else None
    if data is None and sample_id:
        sample = dataset.sample(str(sample_id).upper())
        if sample is None:
            raise error(404, "SAMPLE_NOT_FOUND", f"There is no sample called {sample_id}.")
        path = settings.SAMPLES_DIR / sample["file"]
        data, file_name, sample_id = path.read_bytes(), path.name, sample["id"]
    if data is None:
        raise error(400, "NO_INPUT", "Send a PDF file or a sample_id.")
    if orchestrator.queued() >= MAX_QUEUE:
        raise error(429, "QUEUE_FULL", "Too many invoices are waiting. Try again in a moment.")

    conn = db.connect()
    try:
        run_id = create_run(conn, data, file_name, source="SAMPLE" if sample_id else "UPLOAD", sample_id=sample_id)
        run = runs.get(conn, run_id)
    except IntakeError as exc:
        raise error(exc.http_status, exc.code, str(exc)) from exc
    finally:
        conn.close()
    return await dispatch(run_id)


async def dispatch(run_id: int) -> dict:
    """Start stages 2 to 9: inside this request on a serverless host, otherwise on the worker."""
    if orchestrator.inline():
        await run_in_threadpool(orchestrator.run_now, run_id)    # the events URL then replays the finished run
    else:
        orchestrator.submit(run_id)
    conn = db.connect()
    try:
        run = runs.get(conn, run_id)
    finally:
        conn.close()
    return {"run_id": run_id, "run_code": run["run_code"], "state": run["state"], "file_name": run["file_name"],
            "events_url": f"/api/runs/{run_id}/events", "detail_url": f"/api/runs/{run_id}"}


@router.post("/runs/{run_id}/recheck", status_code=202)
async def recheck_run(run_id: int, request: Request):
    """Run a held invoice's file through all nine stages again, against today's vendors and POs."""
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise error(400, "INVALID_BODY", "Send a JSON object with requested_by and an optional note.")
    if orchestrator.queued() >= MAX_QUEUE:
        raise error(429, "QUEUE_FULL", "Too many invoices are waiting. Try again in a moment.")
    conn = db.connect()
    try:
        started = recheck.start(conn, run_id, requested_by=str(body.get("requested_by") or ""), note=str(body.get("note") or ""))
    except recheck.RecheckError as exc:
        raise error(exc.status, exc.code, str(exc)) from exc
    finally:
        conn.close()
    return await dispatch(started["run_id"]) | {"recheck_of": run_id}


@router.get("/runs")
def list_runs(status: str | None = None, decision: str | None = None, q: str | None = None,
              limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    conn = db.connect()
    try:
        total, items = runs.list_runs(conn, status=status, decision=decision, q=q, limit=limit, offset=offset)
        return {"total": total, "items": [run_summary(r) for r in items]}
    finally:
        conn.close()


@router.get("/runs/{run_id}")
def get_run(run_id: int):
    conn = db.connect()
    try:
        detail = run_detail(conn, run_id)
    finally:
        conn.close()
    if detail is None:
        raise error(404, "RUN_NOT_FOUND", "There is no run with that ID.")
    return detail


def _run_or_404(run_id: int) -> dict:
    conn = db.connect()
    try:
        run = runs.get(conn, run_id)
    finally:
        conn.close()
    if run is None:
        raise error(404, "RUN_NOT_FOUND", "There is no run with that ID.")
    return run


@router.get("/runs/{run_id}/pdf")
def get_pdf(run_id: int):
    run = _run_or_404(run_id)
    return FileResponse(run["file_path"], media_type="application/pdf", filename=run["file_name"],
                        content_disposition_type="inline")


@router.get("/runs/{run_id}/pages/{page}.jpg")
def get_page(run_id: int, page: int):
    _run_or_404(run_id)
    path = Path(settings.DATA_DIR) / "pages" / str(run_id) / f"{page}.jpg"
    if not path.exists():
        raise error(404, "PAGE_NOT_FOUND", "That page image does not exist.")
    return FileResponse(path, media_type="image/jpeg")
