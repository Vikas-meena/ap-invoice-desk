"""Stage 4: is the invoice complete, and do its own numbers agree with each other? (V1 to V10)"""
from __future__ import annotations

import re
from datetime import timedelta

from ...config import settings
from ...extraction.confidence import band
from ...extraction.schema import CRITICAL_FIELDS
from ...rules import gst
from ...rules.model import Check
from ...rules.reasons import make
from ..context import RunContext, StageResult, from_checks

LABEL = {"invoice_number": "an invoice number", "grand_total": "a grand total", "vendor_gstin": "Vendor GSTIN",
         "po_number": "PO number"}
NICE = {"invoice_number": "Invoice number", "grand_total": "Grand total", "vendor_gstin": "Vendor GSTIN",
        "po_number": "PO number"}


def _trusted_read(ctx: RunContext, field: str) -> bool:
    """A REJECT blames the vendor, so it needs proof the field is really missing, not merely unread."""
    if ctx.read.read_path == "NATIVE_TEXT":                    # the text layer was read directly
        return True
    clarity = ctx.outcome.extraction.clarity.get(field)
    return ctx.outcome.source == "VISION_LLM" and getattr(clarity, "value", clarity) == "absent"


def check_critical(ctx: RunContext) -> Check:                                        # V1
    inv = ctx.invoice
    missing = [f for f, v in (("invoice_number", inv.invoice_number), ("grand_total", inv.total)) if v is None]
    if not missing:
        return make("V1", "FIELDS_PRESENT", "PASS", "NONE")
    names = " or ".join(LABEL[f] for f in missing) if len(missing) > 1 else LABEL[missing[0]]
    data = {"missing": missing}
    if all(_trusted_read(ctx, f) for f in missing):
        return make("V1", "MISSING_CRITICAL_FIELD", "FAIL", "REJECT", data, fields=names.replace(" or ", " and "))
    return make("V1", "UNREADABLE_CRITICAL_FIELD", "FAIL", "HOLD", data,
                fields=" and ".join(NICE[f] for f in missing))


def check_required(ctx: RunContext) -> Check:                                        # V2
    inv = ctx.invoice
    missing = []
    if inv.invoice_date is None:
        missing.append("the invoice date")
    if not inv.vendor_name and not inv.vendor_gstin:
        missing.append("the vendor's name and GSTIN")
    if inv.total is not None and (gst.taxable_value(inv) is None or (inv.cgst is None and inv.sgst is None and inv.igst is None)):
        missing.append("a tax breakdown (taxable value and GST)")
    if missing:
        return make("V2", "MISSING_REQUIRED_FIELD", "FAIL", "HOLD", {"missing": missing}, fields=", ".join(missing))
    return make("V2", "REQUIRED_PRESENT", "PASS", "NONE")


def check_dates_and_format(ctx: RunContext) -> list[Check]:                          # V9
    inv, today, out = ctx.invoice, settings.today(), []
    if inv.invoice_date is not None:
        if inv.invoice_date > today:
            out.append(make("V9", "FUTURE_DATED", "FAIL", "HOLD", date=inv.invoice_date.isoformat()))
        elif inv.invoice_date < today - timedelta(days=settings.STALE_INVOICE_DAYS):
            out.append(make("V9", "STALE_INVOICE", "WARN", "NONE", date=inv.invoice_date.isoformat(),
                            days=settings.STALE_INVOICE_DAYS))
        else:
            out.append(make("V9", "DATE_OK", "PASS", "NONE", date=inv.invoice_date.isoformat()))
    if inv.invoice_number and not re.fullmatch(r"[A-Za-z0-9/\-]{1,16}", inv.invoice_number):
        out.append(make("V9", "INVOICE_NUMBER_FORMAT", "WARN", "NONE", number=inv.invoice_number))
    return out


def check_confidence(ctx: RunContext) -> Check:                                      # V10
    low = [f for f in CRITICAL_FIELDS if band(ctx.confidence.get(f)) == "LOW"]
    if low:
        return make("V10", "LOW_CONFIDENCE_FIELD", "FAIL", "HOLD", {"fields": low},
                    fields=", ".join(NICE[f] for f in low), conf=", ".join(f"{ctx.confidence[f]:.2f}" for f in low))
    return make("V10", "CONFIDENCE_OK", "PASS", "NONE")


def run(ctx: RunContext) -> StageResult:
    inv, eps = ctx.invoice, settings.EPS_PAISE
    checks = [check_critical(ctx), check_required(ctx)]
    if inv.total is not None:                                  # arithmetic needs a grand total
        checks += [gst.check_lines(inv, eps), gst.check_subtotal(inv, eps), gst.check_tax_structure(inv, eps),
                   gst.check_regime(inv, settings.BUYER_GSTIN, eps), gst.check_total(inv, eps),
                   gst.check_rate(inv, settings.GST_SLABS)]
    checks += check_dates_and_format(ctx)
    checks.append(check_confidence(ctx))
    return from_checks(4, checks, "VALIDATION_OK")
