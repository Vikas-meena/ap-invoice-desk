"""The live event stream (Server-Sent Events): replay what already happened, then follow.

A client may connect late or reconnect; it still sees every stage. `Last-Event-ID` resumes after
the last event the browser received. After a restart the in-memory log is empty, so the events of
a finished run are rebuilt from the stored stage results.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from .. import db
from ..pipeline.context import STAGE_TITLE
from ..pipeline.hub import hub
from ..repo import runs

router = APIRouter(prefix="/api")
PING_SECONDS = 15.0
TERMINAL = ("run.completed", "run.error")


def encode(event: dict) -> str:
    return f"id: {event['seq']}\nevent: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"


def rebuilt(run: dict, stages: list[dict]) -> list[dict]:
    """The events of a finished run, reconstructed from the database."""
    if run["state"] not in ("COMPLETED", "ERROR"):
        return []
    rid = run["id"]
    out = [("run.started", {"run_code": run["run_code"], "file_name": run["file_name"],
                            "stages": [STAGE_TITLE[n] for n in range(1, 10)]})]
    out += [("stage.completed", {"stage_no": s["stage_no"], "stage_key": s["stage_key"],
                                 "title": STAGE_TITLE[s["stage_no"]], "status": s["status"], "effect": s["effect"],
                                 "reason_code": s["reason_code"], "message": s["message"],
                                 "duration_ms": s["duration_ms"], "details": s["details"]}) for s in stages]
    out.append(("run.completed", {"run_code": run["run_code"], "system_decision": run["system_decision"],
                                  "final_status": run["final_status"], "summary": run["decision_summary"],
                                  "reasons": run["reasons"] or [], "duration_ms": run["duration_ms"],
                                  "detail_url": f"/api/runs/{rid}"}))
    return [{"seq": i, "event": name, "run_id": rid, "data": {"run_id": rid, **data}}
            for i, (name, data) in enumerate(out, start=1)]


@router.get("/runs/{run_id}/events")
async def run_events(run_id: int, request: Request):
    conn = db.connect()
    try:
        run = runs.get(conn, run_id)
        stages = runs.stage_results(conn, run_id) if run else []
    finally:
        conn.close()
    if run is None:
        raise HTTPException(404, {"error": {"code": "RUN_NOT_FOUND", "message": "There is no run with that ID."}})
    try:
        last_id = int(request.headers.get("last-event-id") or request.query_params.get("after") or 0)
    except ValueError:
        last_id = 0

    loop = asyncio.get_running_loop()
    live: asyncio.Queue = asyncio.Queue()

    def on_event(rid: int, event: dict) -> None:            # called from the pipeline worker thread
        if rid == run_id:
            loop.call_soon_threadsafe(live.put_nowait, event)

    async def stream():
        hub.subscribe(on_event)                              # subscribe first, so nothing is missed
        try:
            sent = last_id
            for event in hub.events(run_id) or rebuilt(run, stages):
                if event["seq"] > sent:
                    sent = event["seq"]
                    yield encode(event)
                if event["event"] in TERMINAL:
                    return
            while True:
                try:
                    event = await asyncio.wait_for(live.get(), timeout=PING_SECONDS)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        return
                    yield ": ping\n\n"                       # keeps idle connections and proxies open
                    continue
                if event["seq"] <= sent:                     # already replayed
                    continue
                sent = event["seq"]
                yield encode(event)
                if event["event"] in TERMINAL:
                    return
        finally:
            hub.unsubscribe(on_event)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
