"""Stage 3: turn the page content into a validated InvoiceExtraction and score each field."""
from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from ...config import settings
from ...extraction.confidence import band, score_fields
from ...extraction.extractor import ExtractionUnavailable, extract
from ...extraction.schema import SCORED_FIELDS, InvoiceExtraction
from ...money import to_paise
from ...repo import reference, runs
from ...rules import gst
from ...rules.duplicates import n1, n2
from ...rules.model import Invoice, Line
from ...rules.vendor_match import name_similarity
from ..context import RunContext, StageResult, failed

SOURCE_LABEL = {"NATIVE_LLM": "the model (text input)", "VISION_LLM": "the vision model",
                "NATIVE_REGEX": "the local label parser", "OCR_REGEX": "local OCR and the label parser"}
MODEL_PROBLEM = {"TIMEOUT": "it did not answer in time", "RATE_LIMITED": "the provider is rate limiting",
                 "PROVIDER_ERROR": "the provider returned an error", "AUTH_ERROR": "the API key was rejected",
                 "INVALID_JSON": "its answer failed the schema twice",
                 "MODEL_NOT_FOUND": "the provider does not know the configured model",
                 "OUTPUT_TRUNCATED": "its answer was cut off at the token limit", "CIRCUIT_OPEN": "it failed twice in a row, so it is paused"}
AMOUNT_FIELDS = ("taxable_subtotal", "cgst", "sgst", "igst", "grand_total")


def normalise_po(po_number: str | None) -> str | None:
    return re.sub(r"\s+", "", po_number).upper() if po_number else None


def to_invoice(ext: InvoiceExtraction) -> Invoice:
    return Invoice(
        vendor_name=ext.vendor_name, vendor_gstin=ext.vendor_gstin, invoice_number=ext.invoice_number,
        invoice_date=ext.invoice_date, po_number=normalise_po(ext.po_number), inclusive=ext.amounts_tax_inclusive,
        taxable=to_paise(ext.taxable_subtotal), cgst=to_paise(ext.cgst), sgst=to_paise(ext.sgst),
        igst=to_paise(ext.igst), round_off=to_paise(ext.round_off), total=to_paise(ext.grand_total),
        rate_percent=ext.gst_rate_percent,
        lines=tuple(Line(description=li.description, amount=to_paise(li.amount), hsn_sac=li.hsn_sac,
                         quantity=li.quantity, unit=li.unit, unit_price=to_paise(li.unit_price))
                    for li in ext.line_items))


def structure_checks(ctx: RunContext, inv: Invoice) -> dict[str, bool | None]:
    """Deterministic checks that feed the confidence score (section 5.7 of the blueprint)."""
    today = settings.today()
    reconciled = gst.reconciles(inv, settings.EPS_PAISE)
    vendors = reference.vendors(ctx.conn)
    out: dict[str, bool | None] = {
        "vendor_gstin": gst.validate_gstin(inv.vendor_gstin)[0],
        "invoice_number": bool(inv.invoice_number and re.fullmatch(r"[A-Za-z0-9/\-]{1,16}", inv.invoice_number)),
        "invoice_date": bool(inv.invoice_date and today - timedelta(days=365) <= inv.invoice_date <= today),
        "po_number": inv.po_number in reference.po_numbers(ctx.conn) if inv.po_number else None,
        "vendor_name": any(name_similarity(inv.vendor_name, v["legal_name"]) >= 90 for v in vendors) if inv.vendor_name else None,
    }
    out.update({name: reconciled for name in AMOUNT_FIELDS})
    return out


def _display(value) -> str | None:
    if value is None:
        return None
    return f"{value:.2f}" if isinstance(value, Decimal) else str(value)


def run(ctx: RunContext) -> StageResult:
    try:
        outcome = extract(ctx.read, ctx.mode)
    except ExtractionUnavailable as exc:
        runs.update(ctx.conn, ctx.run_id, fallback_reason=exc.code)
        return failed(3, exc.code, "HOLD", message=f"{exc} Held for a person to check.")
    except Exception as exc:                       # e.g. the local reader choked on unusual text
        runs.update(ctx.conn, ctx.run_id, fallback_reason="EXTRACTION_ERROR")
        return failed(3, "EXTRACTION_ERROR", "HOLD",
                      message=f"The document could not be read ({type(exc).__name__}). Held for a person to check.")
    ext = outcome.extraction
    inv = to_invoice(ext)
    conf = score_fields(ext, outcome.source, outcome.page_text, structure_checks(ctx, inv))
    ctx.outcome, ctx.invoice, ctx.confidence = outcome, inv, conf

    fields = []
    for name in SCORED_FIELDS:
        clarity = ext.clarity.get(name)
        fields.append({"name": name, "value_text": _display(getattr(ext, name)),
                       "clarity": getattr(clarity, "value", clarity) or ("absent" if getattr(ext, name) is None else "clear"),
                       "evidence": ext.evidence.get(name), "confidence": conf[name], "source": outcome.source,
                       "flagged": band(conf[name]) == "LOW"})
    fields.append({"name": "line_items", "value_text": f"{len(ext.line_items)} line(s)", "source": outcome.source,
                   "value_json": [li.model_dump(mode="json") for li in ext.line_items]})
    fields.append({"name": "amounts_tax_inclusive", "value_text": str(ext.amounts_tax_inclusive).lower(), "source": outcome.source})
    for name in ("gst_rate_percent", "round_off", "buyer_gstin"):
        fields.append({"name": name, "value_text": _display(getattr(ext, name)), "source": outcome.source})
    runs.save_fields(ctx.conn, ctx.run_id, fields)
    runs.update(ctx.conn, ctx.run_id, extraction_source=outcome.source, extractor_model=outcome.model_id,
                fallback_reason=outcome.fallback_reason, vendor_name_raw=inv.vendor_name,
                vendor_gstin_raw=inv.vendor_gstin, invoice_number=inv.invoice_number,
                invoice_number_n1=n1(inv.invoice_number), invoice_number_n2=n2(inv.invoice_number),
                invoice_date=inv.invoice_date.isoformat() if inv.invoice_date else None,
                taxable_paise=gst.taxable_value(inv), tax_paise=inv.tax if inv.total is not None else None,
                grand_total_paise=inv.total)

    present = sum(1 for name in SCORED_FIELDS if getattr(ext, name) is not None)
    flagged = [f["name"] for f in fields if f.get("flagged")]
    message = (f"{present} fields and {len(ext.line_items)} line item{'s' if len(ext.line_items) != 1 else ''} "
               f"read by {SOURCE_LABEL[outcome.source]}; schema valid.")
    if outcome.fallback_reason not in (None, "FALLBACK_MODE", "NO_API_KEY"):
        message += f" The model was not used ({MODEL_PROBLEM.get(outcome.fallback_reason, outcome.fallback_reason)})."
    crosscheck = outcome.source == "VISION_LLM" and outcome.page_text is not None
    if crosscheck:
        message += " Tesseract read the page as a second check."
    details = {"source": outcome.source, "model_id": outcome.model_id, "fallback_reason": outcome.fallback_reason,
               "latency_ms": outcome.latency_ms, "model_calls": outcome.model_calls, "ocr_crosscheck": crosscheck,
               "confidence": conf, "flagged": flagged}
    return StageResult(3, "PASS", "NONE", "EXTRACTED", message, details)
