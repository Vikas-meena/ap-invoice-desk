"""FastAPI application: the REST API, the live event stream, and the built React screens."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import db
from .api import desk, events, reference, runs
from .config import settings
from .pipeline import orchestrator
from .repo import runs as run_repo
from .seed.seed_db import seed_if_empty

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    (settings.DATA_DIR / "uploads").mkdir(parents=True, exist_ok=True)
    (settings.DATA_DIR / "pages").mkdir(parents=True, exist_ok=True)
    conn = db.connect()
    db.init_schema(conn)                         # every statement is IF NOT EXISTS
    seeded = seed_if_empty(conn)                 # vendors, POs and two historical invoices
    interrupted = run_repo.unfinished(conn)      # accepted before a restart, never decided
    conn.close()
    if orchestrator.inline():                    # serverless: no worker thread; finish leftovers now
        for run_id in interrupted:
            orchestrator.run_now(run_id)
    else:
        orchestrator.start()                     # the single pipeline worker
        for run_id in interrupted:
            orchestrator.submit(run_id)
    llm = settings.llm()
    log.info("startup complete: seeded=%s pipeline=%s mode=%s model=%s", seeded, settings.PIPELINE_MODE,
             settings.EXTRACTION_MODE,
             f"{llm.provider}:{llm.model_id}" if llm else "none (local readers only)")
    yield
    if not orchestrator.inline():
        orchestrator.stop()


app = FastAPI(title="AP Invoice Desk", version="0.1.0", lifespan=lifespan)
app.include_router(runs.router)
app.include_router(events.router)
app.include_router(desk.router)
app.include_router(reference.router)


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    """One error shape everywhere: {"error": {"code", "message"}}."""
    body = exc.detail if isinstance(exc.detail, dict) and "error" in exc.detail else {
        "error": {"code": "HTTP_ERROR", "message": str(exc.detail)}}
    return JSONResponse(body, status_code=exc.status_code)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api(path: str):
    raise HTTPException(404, {"error": {"code": "NOT_FOUND", "message": f"There is no API endpoint at /api/{path}."}})


STATIC = Path(__file__).parent / "static"
if (STATIC / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        """The built React app. Any path that is not a file returns index.html, so deep links work."""
        target = (STATIC / path).resolve()
        if path and target.is_file() and STATIC.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})
else:
    LANDING = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AP Invoice Desk</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:4rem auto;padding:0 1rem;color:#1e293b}
h1{font-size:1.5rem;color:#14264a}code{background:#eef2f7;padding:.1rem .35rem;border-radius:.25rem}
a{color:#1d4ed8}li{margin:.35rem 0}</style></head><body>
<h1>AP Invoice Desk: the API is running</h1>
<p>The screens are not built yet. Run <code>make ui</code>, or use the API directly:</p>
<ul>
<li><a href="/docs">/docs</a>: try every endpoint in the browser</li>
<li><a href="/api/health">/api/health</a>: status and row counts</li>
<li><a href="/api/samples">/api/samples</a>: the ten sample invoices</li>
<li><a href="/api/runs">/api/runs</a>: every processed invoice</li>
<li><a href="/api/purchase-orders">/api/purchase-orders</a>: PO values, billed and remaining</li>
</ul>
<p>Start a run: open <a href="/docs#/default/start_run_api_runs_post">POST /api/runs</a> in the docs, or run
<code>make demo</code> in a terminal.</p></body></html>"""

    @app.get("/", include_in_schema=False)
    def landing():
        return HTMLResponse(LANDING)

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(status_code=204)
