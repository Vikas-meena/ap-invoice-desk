"""Chooses the extraction path and returns a validated InvoiceExtraction.

This package is the AI boundary: nothing outside app/extraction calls a model.

  text layer + model      -> NATIVE_LLM      (page text sent as text)
  scan + model            -> VISION_LLM      (page images sent; Tesseract runs beside it as a second reader)
  text layer, no model    -> NATIVE_REGEX    (label parser on the text layer)
  scan, no model          -> OCR_REGEX       (Tesseract, then the label parser)
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from pydantic import ValidationError

from ..config import settings
from . import llm_client, ocr, prompts, regex_parser
from .llm_client import ModelError
from .pdf_reader import ReadResult
from .schema import InvoiceExtraction

log = logging.getLogger("extraction")


class ExtractionUnavailable(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ExtractionOutcome:
    extraction: InvoiceExtraction
    source: str                          # NATIVE_LLM | VISION_LLM | NATIVE_REGEX | OCR_REGEX
    model_id: str | None
    page_text: str | None                # text from a second, model-free reader (text layer or OCR)
    fallback_reason: str | None          # why the model was not used, if it was not
    latency_ms: int
    raw_response: str | None = None
    model_calls: int = 0


def _validate(data: dict) -> InvoiceExtraction:
    return InvoiceExtraction.model_validate(data)


def _error_summary(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "\n".join(f"- {'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:8])
    return f"- {exc}"


def _model_extract(read: ReadResult) -> tuple[InvoiceExtraction, str, str, int]:
    """One call, plus at most one repair call when the answer fails the schema gate."""
    messages = prompts.build_messages(read)
    content, meta = llm_client.chat(messages)
    try:
        return _validate(llm_client.parse_json(content)), content, meta["model"], 1
    except (ModelError, ValidationError) as first:
        if isinstance(first, ModelError) and first.code != "INVALID_JSON":
            raise
        repair = messages + [{"role": "assistant", "content": content[:6000]},
                             {"role": "user", "content": prompts.REPAIR_PROMPT.format(errors=_error_summary(first))}]
        content, meta = llm_client.chat(repair)
        try:
            return _validate(llm_client.parse_json(content)), content, meta["model"], 2
        except (ModelError, ValidationError) as second:
            raise ModelError("INVALID_JSON", "The model's answer failed the schema twice.") from second


def _regex_extract(text: str, ocr_text: bool) -> InvoiceExtraction:
    data = regex_parser.parse(text, buyer_gstin=settings.BUYER_GSTIN, buyer_name=settings.BUYER_NAME, ocr=ocr_text)
    try:
        return _validate(data)
    except ValidationError as exc:
        raise ExtractionUnavailable("INVALID_JSON", f"The local reader produced invalid data ({exc.error_count()} error(s)).") from exc


def _ocr_text(read: ReadResult) -> str | None:
    if not ocr.available():
        return None
    try:
        return ocr.read_text(read.images)
    except Exception:
        log.exception("OCR failed")
        return None


def extract(read: ReadResult, mode: str | None = None) -> ExtractionOutcome:
    mode = mode or settings.EXTRACTION_MODE
    started = time.perf_counter()
    elapsed = lambda: int((time.perf_counter() - started) * 1000)
    native = read.read_path == "NATIVE_TEXT"

    reason = None
    if mode == "fallback":
        reason = "FALLBACK_MODE"
    elif settings.llm() is None:
        reason = "NO_API_KEY"
    elif llm_client.breaker_open():
        reason = "CIRCUIT_OPEN"
    else:
        try:
            ext, raw, model_id, calls = _model_extract(read)
            llm_client.record_success()
            second = read.text if native else (_ocr_text(read) if settings.OCR_CROSSCHECK == "on" else None)
            return ExtractionOutcome(ext, "NATIVE_LLM" if native else "VISION_LLM", model_id, second, None,
                                     elapsed(), raw, calls)
        except ModelError as exc:
            llm_client.record_failure()
            log.warning("model extraction failed (%s): %s", exc.code, exc)
            if mode == "model":                               # fallback disabled on purpose (testing)
                raise ExtractionUnavailable(exc.code, f"{exc} The fallback reader is switched off.") from exc
            reason = exc.code

    if native:
        return ExtractionOutcome(_regex_extract(read.text, False), "NATIVE_REGEX", None, read.text, reason, elapsed())
    text = _ocr_text(read)
    if text is None:
        why = {"NO_API_KEY": "no model API key is set", "FALLBACK_MODE": "the model is switched off",
               "CIRCUIT_OPEN": "the model is temporarily unavailable"}.get(reason, f"the model failed ({reason})")
        raise ExtractionUnavailable(
            "OCR_NOT_AVAILABLE", f"This is a scanned document, {why}, and Tesseract OCR is not installed.")
    return ExtractionOutcome(_regex_extract(text, True), "OCR_REGEX", None, text, reason, elapsed())
