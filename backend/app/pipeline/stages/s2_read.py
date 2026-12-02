"""Stage 2: read the PDF. Native text layer, or rendered pages for a scan."""
from __future__ import annotations

from pathlib import Path

from ...config import settings
from ...extraction.pdf_reader import Unreadable, read_pdf
from ...repo import runs
from ..context import RunContext, StageResult, failed


def run(ctx: RunContext) -> StageResult:
    try:
        read = read_pdf(Path(ctx.run["file_path"]))
    except Unreadable as exc:
        return failed(2, exc.code, "HOLD", message=f"{exc} Held for a person to check.")
    ctx.read = read
    pages_dir = settings.DATA_DIR / "pages" / str(ctx.run_id)
    pages_dir.mkdir(parents=True, exist_ok=True)
    for n, jpeg in enumerate(read.images, start=1):
        (pages_dir / f"{n}.jpg").write_bytes(jpeg)
    runs.update(ctx.conn, ctx.run_id, read_path=read.read_path, page_count=len(read.pages))
    chars = sum(p.chars for p in read.pages)
    n = len(read.pages)
    details = {"read_path": read.read_path, "pages": [{"chars": p.chars, "alnum_ratio": p.alnum_ratio} for p in read.pages]}
    if read.read_path == "NATIVE_TEXT":
        return StageResult(2, "PASS", "NONE", "READ_NATIVE_TEXT",
                           f"Native text layer found: {chars:,} characters on {n} page{'s' if n != 1 else ''}.", details)
    return StageResult(2, "PASS", "NONE", "READ_SCANNED",
                       f"No usable text layer ({chars} characters). Treated as a scan; {n} page{'s' if n != 1 else ''} rendered.",
                       details)
