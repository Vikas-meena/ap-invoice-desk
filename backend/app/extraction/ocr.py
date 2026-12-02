"""Local OCR with Tesseract: the second reader for scans, and the fallback when the model is unavailable."""
from __future__ import annotations

import io
import shutil
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps

from ..config import BACKEND_DIR, settings

LOCAL = BACKEND_DIR.parent / ".tools" / "tesseract"          # unpacked without root; see README


@lru_cache(maxsize=1)
def _locate() -> tuple[str | None, str | None]:
    """(tesseract command, tessdata dir or None). System install first, then the project-local copy."""
    if settings.TESSERACT_CMD:
        return settings.TESSERACT_CMD, settings.TESSDATA_DIR
    found = shutil.which("tesseract")
    if found:
        return found, settings.TESSDATA_DIR
    local_cmd = LOCAL / "usr" / "bin" / "tesseract"
    if local_cmd.exists():
        data = next(iter((LOCAL / "usr" / "share" / "tesseract-ocr").glob("*/tessdata")), None)
        return str(local_cmd), str(data) if data else None
    return None, None


def available() -> bool:
    return _locate()[0] is not None


def image_to_text(image: bytes) -> str:
    import pytesseract

    cmd, tessdata = _locate()
    if cmd is None:
        raise RuntimeError("Tesseract is not installed")
    pytesseract.pytesseract.tesseract_cmd = cmd
    img = ImageOps.autocontrast(Image.open(io.BytesIO(image)).convert("L"))
    config = "--oem 1 --psm 6"                               # one uniform block: keeps a label and its value on a line
    if tessdata:
        config += f' --tessdata-dir "{Path(tessdata)}"'
    return pytesseract.image_to_string(img, lang="eng", config=config)


def read_text(images: list[bytes]) -> str:
    return "\n\n--- page break ---\n\n".join(image_to_text(i) for i in images)
