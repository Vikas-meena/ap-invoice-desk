"""Runs the nine stages in order for one invoice at a time. It sequences stages; it decides nothing."""
from __future__ import annotations

import logging
import queue
import threading
import time
from contextlib import contextmanager

from .. import db
from ..repo import audit, runs
from .context import FINAL_STATUS, STAGE_TITLE, RunContext, StageResult, failed, skipped
from .hub import hub
from .stages import s2_read, s3_extract, s4_validate, s5_vendor, s6_duplicate, s7_po_match, s8_tolerance, s9_decision

log = logging.getLogger("pipeline")
STAGE_FN = {2: s2_read.run, 3: s3_extract.run, 4: s4_validate.run, 5: s5_vendor.run, 6: s6_duplicate.run,
            7: s7_po_match.run, 8: s8_tolerance.run, 9: s9_decision.run}


def skip_reason(stage_no: int, ctx: RunContext) -> str | None:
    """A stage is skipped when its input does not exist or when continuing would be meaningless."""
    if stage_no == 3:
        return "the file could not be read" if ctx.read is None else None
    if stage_no in (4, 5):
        return "nothing was extracted" if ctx.invoice is None else None
    if stage_no == 6:
        if ctx.invoice is None:
            return "nothing was extracted"
        if ctx.rejected:
            return "the invoice is already rejected"
        return "the vendor was not identified" if ctx.vendor is None and not ctx.invoice.vendor_gstin else None
    if stage_no == 7:
        if ctx.invoice is None:
            return "nothing was extracted"
        if ctx.rejected:
            return "the invoice is already rejected"
        return "the vendor was not identified" if ctx.vendor is None else None
    if stage_no == 8:
        if ctx.rejected:
            return "the invoice is already rejected"
        if ctx.po is None:
            return "no purchase order was matched or suggested"
        return "the invoice has no grand total" if ctx.invoice is None or ctx.invoice.total is None else None
    return None


def _execute(stage_no: int, ctx: RunContext) -> StageResult:
    started, t0 = db.now_iso(), time.perf_counter()
    why = skip_reason(stage_no, ctx)
    if why:
        result = skipped(stage_no, why)
    else:
        try:
            result = STAGE_FN[stage_no](ctx)
        except Exception as exc:                       # fail towards a person, never towards a payment
            log.exception("stage %s failed for run %s", stage_no, ctx.run_id)
            if ctx.conn.in_transaction:
                raise
            result = failed(stage_no, "PIPELINE_ERROR", "HOLD", error=f"{type(exc).__name__}: {exc}"[:200])
    result.started_at, result.duration_ms = started, int((time.perf_counter() - t0) * 1000)
    return result


def run_pipeline(run_id: int, mode: str | None = None) -> dict:
    """Stages 2 to 9 for a run created by stage 1. Returns the finished run row."""
    conn = db.connect()
    t0 = time.perf_counter()
    try:
        run = runs.get(conn, run_id)
        ctx = RunContext(run_id=run_id, conn=conn, run=run, mode=mode)
        s1 = runs.stage_results(conn, run_id)[0]
        ctx.results.append(StageResult(1, s1["status"], s1["effect"], s1["reason_code"], s1["message"], s1["details"],
                                       s1["duration_ms"], s1["started_at"]))
        runs.update(conn, run_id, state="RUNNING")
        hub.publish(run_id, "run.started", {"run_code": run["run_code"], "file_name": run["file_name"],
                                            "stages": [STAGE_TITLE[n] for n in range(1, 10)]})
        hub.publish(run_id, "stage.completed", ctx.results[0].as_event())

        for stage_no in range(2, 8):
            hub.publish(run_id, "stage.started", {"stage_no": stage_no, "title": STAGE_TITLE[stage_no]})
            result = _execute(stage_no, ctx)
            runs.save_stage_result(conn, run_id, result)
            ctx.results.append(result)
            hub.publish(run_id, "stage.completed", result.as_event())

        # Stages 8 and 9 share one write transaction: the balance read and its use cannot be separated.
        hub.publish(run_id, "stage.started", {"stage_no": 8, "title": STAGE_TITLE[8]})
        try:
            with db.write_tx(conn):
                s8 = _execute(8, ctx)
                runs.save_stage_result(conn, run_id, s8)
                ctx.results.append(s8)
                s9 = _execute(9, ctx)
                runs.save_stage_result(conn, run_id, s9)
                ctx.results.append(s9)
                runs.update(conn, run_id, state="COMPLETED", completed_at=db.now_iso(),
                            duration_ms=int((time.perf_counter() - t0) * 1000))
        except Exception as exc:
            log.exception("decision transaction failed for run %s", run_id)
            _hold_on_error(conn, ctx, exc, t0)
            s8, s9 = ctx.result(8), ctx.result(9)
        hub.publish(run_id, "stage.completed", s8.as_event())
        hub.publish(run_id, "stage.started", {"stage_no": 9, "title": STAGE_TITLE[9]})
        hub.publish(run_id, "stage.completed", s9.as_event())

        final = runs.get(conn, run_id)
        hub.publish(run_id, "run.completed", {
            "run_code": final["run_code"], "system_decision": final["system_decision"],
            "final_status": final["final_status"], "summary": final["decision_summary"],
            "reasons": final["reasons"] or [], "duration_ms": final["duration_ms"],
            "detail_url": f"/api/runs/{run_id}"})
        return final
    finally:
        conn.close()


def _hold_on_error(conn, ctx: RunContext, exc: Exception, t0: float) -> None:
    """The decision transaction rolled back. Record a HOLD so the invoice is never left undecided."""
    ctx.results = [r for r in ctx.results if r.stage_no < 8]
    message = f"An unexpected error occurred while deciding: {type(exc).__name__}. Held for a person to check."
    s8 = failed(8, "PIPELINE_ERROR", "HOLD", message=message)
    s9 = StageResult(9, "PASS", "NONE", "DECISION_HOLD", f"Held for review: {message}",
                     {"decision": "HOLD", "final_status": "HELD", "reasons": []})
    for r in (s8, s9):
        r.started_at = db.now_iso()
        ctx.results.append(r)
    with db.write_tx(conn):
        runs.save_stage_result(conn, ctx.run_id, s8)
        runs.save_stage_result(conn, ctx.run_id, s9)
        runs.update(conn, ctx.run_id, state="ERROR", system_decision="HOLD", final_status=FINAL_STATUS["HOLD"],
                    decision_summary=s9.message, completed_at=db.now_iso(),
                    reasons=[{"code": "PIPELINE_ERROR", "stage_no": 8, "stage": STAGE_TITLE[8], "effect": "HOLD",
                              "status": "FAIL", "message": message}],
                    duration_ms=int((time.perf_counter() - t0) * 1000))
        audit.append(conn, ctx.run_id, "SYSTEM", "pipeline", "DECISION_ISSUED", to_status="HELD",
                     payload={"decision": "HOLD", "reason_codes": ["PIPELINE_ERROR"]})


# ---------------------------------------------------------------- single background worker
_queue: "queue.Queue[tuple[int, str | None] | None]" = queue.Queue()
_worker: threading.Thread | None = None
_run_lock = threading.Lock()                       # held while a run is in progress


class Busy(Exception):
    pass


@contextmanager
def exclusive(timeout: float = 30.0):
    """For the demo reset: waits for the current run, drops queued runs, and blocks new ones meanwhile."""
    if not _run_lock.acquire(timeout=timeout):
        raise Busy()
    try:
        stop_seen = False
        while True:
            try:
                stop_seen |= _queue.get_nowait() is None
            except queue.Empty:
                break
        if stop_seen:
            _queue.put(None)
        yield
    finally:
        _run_lock.release()


def _loop() -> None:
    while True:
        item = _queue.get()
        if item is None:
            return
        run_id, mode = item
        with _run_lock:
            try:
                run_pipeline(run_id, mode)
            except Exception:
                log.exception("run %s crashed outside a stage", run_id)
                hub.publish(run_id, "run.error", {"message": "The run stopped unexpectedly."})


def start() -> None:
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_loop, name="pipeline-worker", daemon=True)
        _worker.start()


def stop() -> None:
    _queue.put(None)


def submit(run_id: int, mode: str | None = None) -> None:
    _queue.put((run_id, mode))


def inline() -> bool:
    """Serverless hosts (Vercel) freeze a function between requests, so a background thread cannot be trusted
    to finish. There the run happens inside the request that accepted the invoice."""
    from ..config import settings
    return settings.PIPELINE_MODE == "inline"


def run_now(run_id: int, mode: str | None = None) -> None:
    """Run one invoice in the calling thread, under the same lock the worker and the demo reset use."""
    with _run_lock:
        try:
            run_pipeline(run_id, mode)
        except Exception:
            log.exception("run %s crashed outside a stage", run_id)
            hub.publish(run_id, "run.error", {"message": "The run stopped unexpectedly."})


def queued() -> int:
    return _queue.qsize()
