"""Stage 2 support: decide whether a PDF has a usable text layer, and render its pages."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PIL import Image

from ..config import settings

MIN_CHARS_PER_PAGE = 100      # a real invoice page has several hundred; a scan has 0 to 20
MIN_ALNUM_RATIO = 0.60        # guards against garbage text layers
RASTER_DPI = 200
MAX_SIDE_PX = 2200


class Unreadable(Exception):
    """The file cannot be read as an invoice PDF. `code` becomes the stage's reason code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PageRead:
    text: str
    chars: int
    alnum_ratio: float
    is_text: bool


@dataclass(frozen=True)
class ReadResult:
    read_path: str                            # NATIVE_TEXT | SCANNED
    pages: list[PageRead]
    images: list[bytes] = field(repr=False, default_factory=list)   # one JPEG per page

    @property
    def text(self) -> str:
        return "\n\n--- page break ---\n\n".join(p.text for p in self.pages)


def page_text(page: pymupdf.Page) -> str:
    """Rebuild visual lines from word boxes, so a label and its value stay on one line."""
    words = page.get_text("words")            # (x0, y0, x1, y1, word, block, line, word_no)
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines: list[list] = []
    for w in words:
        yc = (w[1] + w[3]) / 2
        if lines and abs(yc - lines[-1][0]) <= 3.0:
            lines[-1][1].append(w)
        else:
            lines.append([yc, [w]])
    out = []
    for _, ws in lines:
        ws.sort(key=lambda w: w[0])
        parts, prev_x1 = [], None
        for w in ws:
            if prev_x1 is not None:
                parts.append("   " if w[0] - prev_x1 > 12 else " ")
            parts.append(w[4])
            prev_x1 = w[2]
        out.append("".join(parts))
    return "\n".join(out)


def rasterise(page: pymupdf.Page, dpi: int = RASTER_DPI) -> bytes:
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    img.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, optimize=True)
    return buf.getvalue()


def page_count(path: Path) -> int:
    try:
        with pymupdf.open(path) as doc:
            return doc.page_count
    except Exception:
        return 0


def read_pdf(path: Path) -> ReadResult:
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise Unreadable("UNREADABLE_FILE", f"The file could not be opened as a PDF ({type(exc).__name__}).") from exc
    with doc:
        if doc.needs_pass:
            raise Unreadable("PASSWORD_PROTECTED", "The PDF is password protected.")
        if doc.page_count == 0:
            raise Unreadable("UNREADABLE_FILE", "The PDF has no pages.")
        if doc.page_count > settings.MAX_PAGES:
            raise Unreadable("TOO_MANY_PAGES", f"The PDF has {doc.page_count} pages; the limit is {settings.MAX_PAGES}.")
        pages, images = [], []
        for page in doc:
            text = page_text(page)
            dense = re.sub(r"\s+", "", text)
            alnum = sum(c.isalnum() for c in dense) / max(len(dense), 1)
            pages.append(PageRead(text=text, chars=len(dense), alnum_ratio=round(alnum, 2),
                                  is_text=len(dense) >= MIN_CHARS_PER_PAGE and alnum >= MIN_ALNUM_RATIO))
            images.append(rasterise(page))
    read_path = "NATIVE_TEXT" if all(p.is_text for p in pages) else "SCANNED"
    return ReadResult(read_path=read_path, pages=pages, images=images)
