"""Per-field confidence. Mostly earned by deterministic verification, not by a model's say-so."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from ..config import settings
from .schema import SCORED_FIELDS, InvoiceExtraction

BASE = {"NATIVE_LLM": 0.85, "VISION_LLM": 0.75, "NATIVE_REGEX": 0.75, "OCR_REGEX": 0.55}


def _squash(s: str) -> str:
    return re.sub(r"[\s,]", "", s).upper()


def appears_in(value, page_text: str | None) -> bool:
    """Does a second reader's text contain this value? (the text layer, or OCR output for a scan)"""
    if value is None or not page_text:
        return False
    hay = _squash(page_text)
    if isinstance(value, Decimal):
        return f"{value:.2f}" in hay or (value == value.to_integral() and re.search(rf"(?<![\d.]){int(value)}(?![\d])", hay) is not None)
    if isinstance(value, date):
        forms = [value.strftime(f) for f in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d%b%Y", "%d%B%Y", "%Y-%m-%d", "%d-%b-%Y")]
        return any(_squash(f) in hay for f in forms)
    return _squash(str(value)) in hay


def band(conf: float | None) -> str | None:
    if conf is None:
        return None
    return "HIGH" if conf >= settings.CONF_HIGH else ("MEDIUM" if conf >= settings.CONF_LOW else "LOW")


def score_fields(ext: InvoiceExtraction, source: str, page_text: str | None,
                 structure: dict[str, bool | None]) -> dict[str, float | None]:
    """confidence = clamp(base(source) + evidence bonus + structure bonus - penalties, 0, 1)

    `structure[field]` is True (structural check passed), False (failed) or None (not applicable).
    An absent field has no confidence; absence is handled by stage 4.
    """
    out: dict[str, float | None] = {}
    for name in SCORED_FIELDS:
        value = getattr(ext, name)
        if value is None:
            out[name] = None
            continue
        conf = BASE[source]
        if appears_in(value, page_text):
            conf += 0.10
        ok = structure.get(name)
        if ok is True:
            conf += 0.10
        elif ok is False:
            conf -= 0.40
        clarity = ext.clarity.get(name)
        if clarity is not None and getattr(clarity, "value", clarity) == "unclear":
            conf -= 0.25
        out[name] = round(min(1.0, max(0.0, conf)), 2)
    return out
