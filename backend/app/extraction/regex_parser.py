"""Fallback reader: finds each field by its printed label. No model involved.

It works on invoices that label their fields, and its output is scored lower than a model's,
so doubtful reads end as a HOLD. The same parser runs on a PDF text layer and on OCR text.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .. import gstin

AMOUNT = r"([\d,]+\.\d{2})"
GSTIN = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
INVOICE_NO = re.compile(
    r"(?i)\b(?:tax[ \t]+)?invoice[ \t]*(?:no\.?|number|#)[ \t]*[:\-]?[ \t]*([A-Z0-9][A-Z0-9/\-]{2,15})(?![A-Z0-9/\-])")
INVOICE_DATE = re.compile(
    r"(?i)\b(?:invoice[ \t]+)?date(?:d)?[ \t]*[:\-]?[ \t]*(\d{1,2}[\-/ .](?:\d{1,2}|[A-Za-z]{3,9})[\-/ .]\d{2,4})")
PO_NUMBER = re.compile(
    r"(?i)\b(?:p\.?[ \t]?o\.?|purchase[ \t]+order|order[ \t]+ref)[ \t]*(?:no\.?|number|#)?[ \t]*[:\-]?[ \t]*"
    r"(PO[\-/ ]?\d{4}[\-/ ]?\d{3,5})")
COMPANY = re.compile(r"([A-Z][A-Za-z0-9&.,' ]*?\b(?:Pvt\.? ?Ltd\.?|Private Limited|LLP|Limited))")
INCLUSIVE = re.compile(r"(?i)inclusive of GST|incl\.? GST|prices include GST")
LINE_ROW = re.compile(
    r"^(?P<desc>.+?)\s+(?P<qty>[\d,]+(?:\.\d+)?)\s+(?:(?P<unit>[A-Za-z]{1,8})\s+)?"
    r"(?P<rate>[\d,]+\.\d{2})\s+(?P<amount>[\d,]+\.\d{2})$")
HSN_IN_DESC = re.compile(r"\(?\b(?:HSN|SAC)(?:/SAC)?[:\s]*(\d{4,8})\)?", re.I)
TRAILING_CODE = re.compile(r"\s+(\d{4,8})$")
RATE = re.compile(r"(?i)\b(CGST|SGST|IGST)\b[^\d\n%]*(\d{1,2}(?:\.\d+)?)\s*%")
DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%Y-%m-%d", "%d-%m-%y")

LABELS = {       # field -> label patterns, first match wins
    "taxable_subtotal": [r"taxable\s+(?:value|amount)", r"sub\s*-?\s*total"],
    "cgst": [r"\bCGST\b"],
    "sgst": [r"\bSGST\b"],
    "igst": [r"\bIGST\b"],
    "round_off": [r"round(?:ing)?\s*-?\s*off"],
    "grand_total": [r"grand\s+total", r"total\s+(?:amount\s+)?payable", r"invoice\s+total", r"amount\s+due",
                    r"net\s+payable"],
}


def _money(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", ""))
    except (InvalidOperation, AttributeError):
        return None


def _date(s: str):
    s = re.sub(r"\s+", " ", s.strip())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _amount_by_label(lines: list[str], patterns: list[str]) -> tuple[Decimal | None, str | None]:
    """The last money amount on the first line that carries one of the labels."""
    for pat in patterns:
        rx = re.compile(pat, re.I)
        for line in lines:
            if rx.search(line):
                amounts = re.findall(AMOUNT, line)
                if amounts:
                    return _money(amounts[-1]), line.strip()[:60]
    return None, None


def _line_items(lines: list[str]) -> list[dict]:
    items = []
    for line in lines:
        m = LINE_ROW.match(line.strip())
        if not m:
            continue
        desc = re.sub(r"^\d{1,3}[.)]?\s+", "", m["desc"]).strip()          # drop a leading serial number
        hsn = None
        h = HSN_IN_DESC.search(desc)
        if h:
            hsn, desc = h.group(1), HSN_IN_DESC.sub("", desc).strip(" -,")
        else:
            t = TRAILING_CODE.search(desc)
            if t:
                hsn, desc = t.group(1), desc[:t.start()].strip()
        if not re.search(r"[A-Za-z]{3}", desc):
            continue
        items.append({"description": desc, "hsn_sac": hsn, "quantity": _money(m["qty"]), "unit": m["unit"],
                      "unit_price": _money(m["rate"]), "amount": _money(m["amount"])})
    return items


def parse(text: str, *, buyer_gstin: str, buyer_name: str, ocr: bool = False) -> dict:
    """Returns a dict in the shape of InvoiceExtraction (validated by the caller)."""
    if ocr:
        text = gstin.repair_in_text(text)          # O/0, I/1, S/5 ... fixed only if the checksum then validates
    lines = [ln for ln in text.split("\n") if ln.strip()]
    out: dict = {"clarity": {}, "evidence": {}}

    def put(name: str, value, evidence: str | None = None):
        out[name] = value
        out["clarity"][name] = "clear" if value is not None else "absent"
        if value is not None and evidence:
            out["evidence"][name] = evidence[:60]

    gstins = list(dict.fromkeys(GSTIN.findall(text)))
    vendor_gstins = [g for g in gstins if g != buyer_gstin]
    put("vendor_gstin", vendor_gstins[0] if vendor_gstins else None, vendor_gstins[0] if vendor_gstins else None)
    put("buyer_gstin", buyer_gstin if buyer_gstin in gstins else None)

    vendor_name = None
    for m in COMPANY.finditer(text):
        name = re.sub(r"^(?:TAX INVOICE|INVOICE|For)\s+", "", m.group(1).strip(), flags=re.I).strip(" ,")
        if name and buyer_name.lower() not in name.lower() and name.lower() not in buyer_name.lower():
            vendor_name = name
            break
    put("vendor_name", vendor_name, vendor_name)

    m = INVOICE_NO.search(text)
    number = m.group(1) if m and re.search(r"\d", m.group(1)) else None        # a real number has a digit
    put("invoice_number", number, m.group(0) if number else None)

    m = INVOICE_DATE.search(text)
    put("invoice_date", _date(m.group(1)) if m else None, m.group(0) if m else None)

    m = PO_NUMBER.search(text)
    put("po_number", re.sub(r"\s+", "", m.group(1)).upper() if m else None, m.group(0) if m else None)

    for name, patterns in LABELS.items():
        value, evidence = _amount_by_label(lines, patterns)
        put(name, value, evidence)
    if out.get("round_off") is not None and abs(out["round_off"]) > 1:
        put("round_off", None)

    rates = {k.upper(): Decimal(v) for k, v in RATE.findall(text)}
    if "IGST" in rates and out.get("igst"):
        out["gst_rate_percent"] = rates["IGST"]
    elif "CGST" in rates and "SGST" in rates and out.get("cgst"):
        out["gst_rate_percent"] = rates["CGST"] + rates["SGST"]

    out["amounts_tax_inclusive"] = bool(INCLUSIVE.search(text))
    out["line_items"] = _line_items(lines)
    return out
