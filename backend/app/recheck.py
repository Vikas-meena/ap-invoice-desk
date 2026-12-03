"""Re-check a held invoice against today's reference data.

A held invoice is often held because the reference data was incomplete: the vendor was not yet approved, or the
PO was not yet in the system. Once that is fixed, the same file goes through all nine stages again as a new run.
The held run is kept, unchanged, and marked `superseded_by` the new run: it then no longer waits for review and
no longer counts as an earlier copy in the duplicate check. The system's first decision is never rewritten.
"""
from __future__ import annotations

import threading
from pathlib import Path

from . import db
from .pipeline.stages.s1_intake import create_run
from .repo import audit, runs

_lock = threading.Lock()                 # one re-check at a time, so a run cannot be superseded twice


class RecheckError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


def start(conn, run_id: int, *, requested_by: str, note: str = "") -> dict:
    actor, note = (requested_by or "").strip()[:80], (note or "").strip()[:1000]
    if len(actor) < 2:
        raise RecheckError(422, "ACTOR_REQUIRED", "Enter your name. It is recorded in the audit trail.")
    with _lock:
        old = runs.get(conn, run_id)
        if old is None:
            raise RecheckError(404, "RUN_NOT_FOUND", "There is no run with that ID.")
        if old["superseded_by"]:
            new = runs.get(conn, old["superseded_by"])
            raise RecheckError(409, "ALREADY_RECHECKED", f"This invoice was already re-checked as {new['run_code']}.")
        if old["final_status"] != "HELD":
            state = (old["final_status"] or "still being processed").lower()
            raise RecheckError(409, "RUN_NOT_HELD", f"Only held invoices can be re-checked. This one is {state}.")
        path = Path(old["file_path"])
        if not path.is_file():
            raise RecheckError(410, "FILE_GONE", "The stored PDF is no longer on this server. Upload the invoice again.")
        new_id = create_run(conn, path.read_bytes(), old["file_name"],
                            source="UPLOAD" if old["source"] == "SEED" else old["source"], sample_id=old["sample_id"])
        with db.write_tx(conn):
            runs.update(conn, new_id, recheck_of=run_id)
            runs.update(conn, run_id, superseded_by=new_id)
            new = runs.get(conn, new_id)
            audit.append(conn, run_id, "HUMAN", actor, "RECHECK_REQUESTED", from_status="HELD", to_status="HELD",
                         note=note or None, payload={"new_run_id": new_id, "new_run_code": new["run_code"]})
    return {"run_id": new_id, "run_code": new["run_code"], "file_name": new["file_name"]}
