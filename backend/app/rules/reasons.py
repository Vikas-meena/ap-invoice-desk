"""Reason-code catalogue: the single place where reviewer-facing wording lives."""
from __future__ import annotations

from .model import Check

TEMPLATES: dict[str, str] = {
    # stage 4
    "VALIDATION_OK": "All required fields are present and the totals reconcile to the rupee.",
    "FIELDS_PRESENT": "Invoice number and grand total are present.",
    "REQUIRED_PRESENT": "Invoice date, vendor identity and tax breakdown are present.",
    "MISSING_CRITICAL_FIELD": "The invoice does not show {fields}. It cannot be processed without it.",
    "UNREADABLE_CRITICAL_FIELD": "{fields} could not be read reliably from this document. Please check it.",
    "MISSING_REQUIRED_FIELD": "The invoice is missing {fields}.",
    "LINES_OK": "Quantity x rate equals the amount on every line.",
    "LINE_ARITHMETIC_MISMATCH": "Line \"{line}\": {qty} x {rate} is {expected}, but the line amount is {amount}.",
    "SUBTOTAL_OK": "Line amounts add up to {expected}.",
    "SUBTOTAL_MISMATCH": "Line amounts add up to {lines}, but the invoice shows {expected}.",
    "NO_LINE_ITEMS": "No line items were extracted, so line totals were not checked.",
    "GST_STRUCTURE_OK": "Tax is charged as {form}.",
    "GST_STRUCTURE_INVALID": "Tax must be CGST with an equal SGST, or IGST alone. Found CGST {cgst}, SGST {sgst}, IGST {igst}.",
    "NO_GST_CHARGED": "No GST is charged on this invoice.",
    "GST_REGIME_OK": "Vendor state {vs} and buyer state {bs}: {form} is the correct tax.",
    "GST_REGIME_MISMATCH": "Vendor state {vs} and buyer state {bs} require {expected}, but the invoice charges {actual}.",
    "GST_REGIME_UNCHECKED": "Tax regime not checked: {why}.",
    "TOTAL_OK": "Taxable {taxable} + tax {tax} = {total}.",
    "TOTAL_MISMATCH": "Taxable {taxable} plus tax {tax} gives {expected}, but the invoice total is {total}.",
    "TOTAL_UNCHECKED": "Grand total not checked: {why}.",
    "GST_RATE_OK": "Effective GST rate is {rate}%.",
    "NONSTANDARD_GST_RATE": "Effective GST rate is {rate}%, which is not a configured slab.",
    "DATE_OK": "Invoice date {date} is valid.",
    "FUTURE_DATED": "Invoice date {date} is in the future.",
    "STALE_INVOICE": "Invoice date {date} is more than {days} days old.",
    "INVOICE_NUMBER_FORMAT": "Invoice number \"{number}\" is longer than 16 characters or uses unusual characters.",
    "CONFIDENCE_OK": "Every decision-critical field was read with sufficient confidence.",
    "LOW_CONFIDENCE_FIELD": "{fields} was read with low confidence ({conf}).",
    # stage 5
    "VENDOR_MATCHED": "GSTIN {gstin} matches approved vendor {vendor}.",
    "VENDOR_NAME_VARIANT": "GSTIN {gstin} matches {vendor}; the name on the invoice (\"{name}\") is a variant.",
    "VENDOR_NAME_MISMATCH": "GSTIN {gstin} belongs to {vendor}, but the invoice names \"{name}\".",
    "VENDOR_GSTIN_MISMATCH": "The name matches {vendor}, but the GSTIN on the invoice ({gstin}) is not the one on record.",
    "VENDOR_NOT_APPROVED": "GSTIN {gstin} is not on the approved vendor list.",
    "VENDOR_MATCHED_BY_NAME": "No valid GSTIN on the invoice; matched to {vendor} by name only.",
    "VENDOR_NOT_IDENTIFIED": "The vendor could not be identified: no valid GSTIN and no unique name match.",
    "VENDOR_BLOCKED": "{vendor} is blocked in the vendor master.",
    # stage 6
    "NO_DUPLICATE": "No earlier invoice from this vendor matches.",
    "EXACT_DUPLICATE": "Invoice {number} from {vendor} was already received ({run}, {status}).",
    "DUPLICATE_NUMBER_VARIANT": "Invoice number {number} differs from {other} ({run}) only in punctuation.",
    "DUPLICATE_AMOUNT_DATE": "Same vendor, amount ({total}) and date as invoice {other} ({run}).",
    "DUPLICATE_SIMILAR_NUMBER": "Invoice number {number} is nearly identical to {other} ({run}) and the amount is the same.",
    # stage 7
    "PO_MATCHED_EXPLICIT": "PO {po} found for {vendor}.",
    "PO_NOT_FOUND": "PO {po} printed on the invoice does not exist.",
    "PO_VENDOR_MISMATCH": "PO {po} belongs to {owner}, not to {vendor}.",
    "PO_NOT_OPEN": "PO {po} is {status}.",
    "PO_INFERRED": "No PO number on the invoice. Suggested {po} (match score {score}). Please confirm.",
    "PO_AMBIGUOUS": "No PO number on the invoice and no single PO stands out. Candidates: {candidates}.",
    "NO_PO_CANDIDATE": "No PO number on the invoice and {vendor} has no open PO with a balance.",
    # stage 8
    "WITHIN_PO_BALANCE": "Invoice total {total} is within the PO's remaining balance of {remaining}. {after} will remain.",
    "WITHIN_TOLERANCE": "Invoice exceeds the PO balance by {over} ({pct}%), within the tolerance of {tol_pct}% and {tol_amt}.",
    "EXCEEDS_PO_BALANCE": "Invoice total {total} exceeds the PO's remaining balance of {remaining} by {over} ({pct}%).",
    "PO_FULLY_BILLED": "PO {po} has no remaining balance; {billed} has already been approved against it.",
    # stages 2, 3, pipeline
    "PIPELINE_ERROR": "An unexpected error occurred in this stage: {error}. Held for a person to check.",
}


class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def text(code: str, **params) -> str:
    return TEMPLATES.get(code, code).format_map(_Safe(params))


def make(id_: str, code: str, status: str, effect: str, data: dict | None = None, /, **p) -> Check:
    return Check(id_, code, status, effect, text(code, **p), data or {})
