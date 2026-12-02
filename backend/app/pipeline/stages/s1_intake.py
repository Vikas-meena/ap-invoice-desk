"""Stage 1: accept the PDF, store it, hash it and create the run."""
from __future__ import annotations

import hashlib
import re
import time

from ...config import settings
from ...db import now_iso, write_tx
from ...extraction.pdf_reader import page_count
from ...repo import audit, runs
from ..context import StageResult


class IntakeError(Exception):
    def __init__(self, code: str, message: str, http_status: int):
        super().__init__(message)
        self.code, self.http_status = code, http_status


def create_run(conn, data: bytes, file_name: str, *, source: str, sample_id: str | None = None,
               run_code: str | None = None) -> int:
    started, t0 = now_iso(), time.perf_counter()
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise IntakeError("FILE_TOO_LARGE", f"The file is larger than {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.", 413)
    if b"%PDF-" not in data[:1024]:                       # judged on the bytes, not the file extension
        raise IntakeError("NOT_A_PDF", "The file is not a PDF.", 415)

    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", file_name)[-80:] or "invoice.pdf"
    sha = hashlib.sha256(data).hexdigest()
    uploads = settings.DATA_DIR / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    with write_tx(conn):
        run_id = runs.insert(conn, run_code=run_code, source=source, sample_id=sample_id, file_name=file_name,
                             file_path="", file_sha256=sha, page_count=1)
        path = uploads / f"{run_id:05d}_{safe}"
        path.write_bytes(data)
        pages = page_count(path)
        runs.update(conn, run_id, file_path=str(path), page_count=max(pages, 1))
        result = StageResult(
            1, "PASS", "NONE", "INTAKE_OK",
            f"Stored {file_name} ({len(data) / 1024:.0f} KB, {pages} page{'s' if pages != 1 else ''}).",
            {"bytes": len(data), "sha256": sha, "pages": pages, "source": source},
            duration_ms=int((time.perf_counter() - t0) * 1000), started_at=started)
        runs.save_stage_result(conn, run_id, result)
        audit.append(conn, run_id, "SYSTEM", "pipeline", "RUN_CREATED",
                     payload={"file_name": file_name, "sha256": sha, "source": source})
    return run_id
