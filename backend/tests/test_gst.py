from decimal import Decimal

import pytest

from app.rules import gst
from app.rules.model import Invoice, Line
from app.seed import dataset

EPS = 100


def test_checksum_matches_published_example():
    assert gst.gstin_check_char("27AAPFU0939F1Z") == "V"
    assert gst.validate_gstin("27AAPFU0939F1ZV") == (True, "GSTIN_OK")


def test_every_synthetic_gstin_is_valid():
    for g in [dataset.BUYER["gstin"]] + [v["gstin"] for v in dataset.VENDORS]:
        assert gst.validate_gstin(g) == (True, "GSTIN_OK"), g


@pytest.mark.parametrize("gstin,code", [
    (None, "GSTIN_MISSING"), ("", "GSTIN_MISSING"), ("29AAKCS7312P1Z", "GSTIN_FORMAT_INVALID"),
    ("29aakcs7312p1zm", "GSTIN_FORMAT_INVALID"), ("45AAKCS7312P1ZM", "GSTIN_STATE_INVALID"),
    ("29AAKCS7312P1ZX", "GSTIN_CHECKSUM_INVALID"),
])
def test_invalid_gstins(gstin, code):
    assert gst.validate_gstin(gstin) == (False, code)


def inv(**kw):
    base = dict(vendor_gstin="29AAKCS7312P1ZM", taxable=25_000_000, cgst=2_250_000, sgst=2_250_000, igst=0,
                total=29_500_000, lines=(Line("Chair", 25_000_000, quantity=Decimal(20), unit_price=1_250_000),))
    return Invoice(**{**base, **kw})


def test_total_reconciles_and_rounding_boundary():
    assert gst.check_total(inv(), EPS).status == "PASS"
    assert gst.check_total(inv(total=29_500_100), EPS).status == "PASS"       # exactly Rs 1.00 off
    assert gst.check_total(inv(total=29_500_101), EPS).code == "TOTAL_MISMATCH"  # Rs 1.01 off


def test_tax_structure_and_regime():
    assert gst.check_tax_structure(inv(), EPS).status == "PASS"
    assert gst.check_tax_structure(inv(cgst=2_250_000, sgst=1_000_000), EPS).code == "GST_STRUCTURE_INVALID"
    assert gst.check_tax_structure(inv(igst=100), EPS).code == "GST_STRUCTURE_INVALID"
    buyer = dataset.BUYER["gstin"]
    assert gst.check_regime(inv(), buyer, EPS).status == "PASS"                # same state, CGST + SGST
    wrong = inv(cgst=0, sgst=0, igst=4_500_000)                                # same state but IGST charged
    assert gst.check_regime(wrong, buyer, EPS).code == "GST_REGIME_MISMATCH"
    other_state = inv(vendor_gstin="27AAFCD5568K1Z6")                          # other state but CGST + SGST
    assert gst.check_regime(other_state, buyer, EPS).code == "GST_REGIME_MISMATCH"


def test_line_and_subtotal_checks():
    assert gst.check_lines(inv(), EPS).status == "PASS"
    bad = inv(lines=(Line("Chair", 25_000_000, quantity=Decimal(20), unit_price=1_000_000),))
    assert gst.check_lines(bad, EPS).code == "LINE_ARITHMETIC_MISMATCH"
    assert gst.check_subtotal(inv(taxable=24_000_000), EPS).code == "SUBTOTAL_MISMATCH"


def test_tax_inclusive_invoice():
    i = Invoice(vendor_gstin="29AAKCS7312P1ZM", inclusive=True, taxable=4_500_000, cgst=405_000, sgst=405_000,
                total=5_310_000, lines=(Line("Toner", 5_310_000, quantity=Decimal(30), unit_price=177_000),))
    assert gst.check_subtotal(i, EPS).status == "PASS"                         # lines add up to the grand total
    assert gst.check_total(i, EPS).status == "PASS"
    derived = Invoice(inclusive=True, total=5_310_000, rate_percent=Decimal(18))
    assert gst.taxable_value(derived) == 4_500_000


def test_rate_slab():
    assert gst.check_rate(inv(), (0, 5, 18, 40)).status == "PASS"
    assert gst.check_rate(inv(cgst=1_875_000, sgst=1_875_000), (0, 5, 18, 40)).code == "NONSTANDARD_GST_RATE"
