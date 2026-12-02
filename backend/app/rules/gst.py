"""GSTIN validation and GST arithmetic (stage 4 sub-checks V3 to V8)."""
from __future__ import annotations

from decimal import Decimal

from .. import gstin
from ..money import inr
from .model import Check, Invoice
from .reasons import make

gstin_check_char = gstin.check_char
validate_gstin = gstin.validate


def tax_form(inv: Invoice, eps: int) -> str | None:
    """'CGST + SGST', 'IGST', 'NONE' (no tax at all) or None when the structure is invalid."""
    c, s, i = inv.cgst or 0, inv.sgst or 0, inv.igst or 0
    if c > 0 and s > 0 and i == 0 and abs(c - s) <= eps:
        return "CGST + SGST"
    if i > 0 and c == 0 and s == 0:
        return "IGST"
    if c == 0 and s == 0 and i == 0:
        return "NONE"
    return None


def taxable_value(inv: Invoice) -> int | None:
    """Printed taxable value, or derived from a tax-inclusive total when it is not printed."""
    if inv.taxable is not None:
        return inv.taxable
    if inv.inclusive and inv.total is not None and inv.rate_percent is not None:
        return int((Decimal(inv.total) / (1 + inv.rate_percent / 100)).quantize(Decimal("1")))
    return None


def check_lines(inv: Invoice, eps: int) -> Check:                                   # V3
    priced = [ln for ln in inv.lines if ln.quantity is not None and ln.unit_price is not None]
    if not priced:
        return make("V3", "NO_LINE_ITEMS", "SKIP", "NONE")
    for ln in priced:
        expected = int((ln.quantity * ln.unit_price).quantize(Decimal("1")))
        if abs(expected - ln.amount) > eps:
            return make("V3", "LINE_ARITHMETIC_MISMATCH", "FAIL", "HOLD", line=ln.description[:60],
                        qty=f"{ln.quantity.normalize():f}", rate=inr(ln.unit_price), expected=inr(expected),
                        amount=inr(ln.amount))
    return make("V3", "LINES_OK", "PASS", "NONE")


def check_subtotal(inv: Invoice, eps: int) -> Check:                                # V4
    if not inv.lines:
        return make("V4", "NO_LINE_ITEMS", "SKIP", "NONE")
    target = inv.total if inv.inclusive else inv.taxable
    if target is None:
        return make("V4", "TOTAL_UNCHECKED", "SKIP", "NONE", why="the comparison value is missing")
    lines_sum = sum(ln.amount for ln in inv.lines)
    if abs(lines_sum - target) > eps:
        return make("V4", "SUBTOTAL_MISMATCH", "FAIL", "HOLD", {"lines_sum": lines_sum, "expected": target},
                    lines=inr(lines_sum), expected=inr(target))
    return make("V4", "SUBTOTAL_OK", "PASS", "NONE", expected=inr(target))


def check_tax_structure(inv: Invoice, eps: int) -> Check:                            # V5
    form = tax_form(inv, eps)
    if form is None:
        return make("V5", "GST_STRUCTURE_INVALID", "FAIL", "HOLD", cgst=inr(inv.cgst or 0),
                    sgst=inr(inv.sgst or 0), igst=inr(inv.igst or 0))
    if form == "NONE":
        return make("V5", "NO_GST_CHARGED", "WARN", "NONE")
    return make("V5", "GST_STRUCTURE_OK", "PASS", "NONE", form=form)


def check_regime(inv: Invoice, buyer_gstin: str, eps: int) -> Check:                 # V6
    form = tax_form(inv, eps)
    if form in (None, "NONE"):
        return make("V6", "GST_REGIME_UNCHECKED", "SKIP", "NONE", why="no valid tax breakdown")
    if not validate_gstin(inv.vendor_gstin)[0]:
        return make("V6", "GST_REGIME_UNCHECKED", "SKIP", "NONE", why="the vendor GSTIN is missing or invalid")
    vs, bs = inv.vendor_gstin[:2], buyer_gstin[:2]
    expected = "CGST + SGST" if vs == bs else "IGST"
    if form != expected:
        return make("V6", "GST_REGIME_MISMATCH", "FAIL", "HOLD", vs=vs, bs=bs, expected=expected, actual=form)
    return make("V6", "GST_REGIME_OK", "PASS", "NONE", vs=vs, bs=bs, form=form)


def check_total(inv: Invoice, eps: int) -> Check:                                    # V7
    taxable = taxable_value(inv)
    if inv.total is None or taxable is None:
        return make("V7", "TOTAL_UNCHECKED", "SKIP", "NONE", why="taxable value or grand total is missing")
    expected = taxable + inv.tax + (inv.round_off or 0)
    data = {"taxable": taxable, "tax": inv.tax, "round_off": inv.round_off or 0, "expected": expected,
            "total": inv.total}
    if abs(expected - inv.total) > eps:
        return make("V7", "TOTAL_MISMATCH", "FAIL", "HOLD", data, taxable=inr(taxable), tax=inr(inv.tax),
                    expected=inr(expected), total=inr(inv.total))
    return make("V7", "TOTAL_OK", "PASS", "NONE", data, taxable=inr(taxable), tax=inr(inv.tax), total=inr(inv.total))


def check_rate(inv: Invoice, slabs: tuple[float, ...]) -> Check:                     # V8
    taxable = taxable_value(inv)
    if not taxable or inv.tax == 0:
        return make("V8", "GST_RATE_OK", "SKIP", "NONE", rate="0")
    rate = Decimal(inv.tax) * 100 / Decimal(taxable)
    shown = f"{rate.quantize(Decimal('0.01')).normalize():f}"
    if any(abs(rate - Decimal(str(s))) <= Decimal("0.1") for s in slabs):
        return make("V8", "GST_RATE_OK", "PASS", "NONE", rate=shown)
    return make("V8", "NONSTANDARD_GST_RATE", "WARN", "NONE", rate=shown)


def reconciles(inv: Invoice, eps: int) -> bool:
    """Used for confidence scoring: do the invoice's own numbers agree with each other?"""
    return (check_total(inv, eps).status == "PASS" and tax_form(inv, eps) in ("CGST + SGST", "IGST")
            and check_subtotal(inv, eps).status in ("PASS", "SKIP"))
