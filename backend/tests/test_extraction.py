"""The local label parser must read every text-layer sample exactly as the dataset defines it."""
from datetime import date
from decimal import Decimal

import pytest

from app.config import settings
from app.extraction.extractor import ExtractionUnavailable, extract
from app.extraction.pdf_reader import Unreadable, read_pdf
from app.seed import dataset
from conftest import needs_ocr

DIGITAL = [i for i in dataset.INVOICES + dataset.SEED_INVOICES if not i.get("scan")]
SCANS = [i for i in dataset.INVOICES if i.get("scan")]


@pytest.mark.parametrize("inv", DIGITAL, ids=lambda i: i["id"])
def test_text_layer_samples(inv):
    read = read_pdf(settings.SAMPLES_DIR / inv["file"])
    assert read.read_path == "NATIVE_TEXT"
    out = extract(read, "fallback")
    ext, t, v = out.extraction, dataset.totals(inv), dataset.vendor(inv["vendor"])
    assert out.source == "NATIVE_REGEX"
    assert ext.vendor_name == v["name"]
    assert ext.vendor_gstin == v["gstin"]
    assert ext.buyer_gstin == dataset.BUYER["gstin"]
    assert ext.invoice_number == inv["number"]
    assert ext.invoice_date == date.fromisoformat(inv["date"])
    assert ext.po_number == inv["po"]
    assert ext.taxable_subtotal == Decimal(t["taxable"])
    assert ext.grand_total == Decimal(t["total"])
    assert (ext.cgst or 0, ext.sgst or 0, ext.igst or 0) == (t["cgst"], t["sgst"], t["igst"])
    assert ext.gst_rate_percent == Decimal(dataset.GST_RATE)
    assert len(ext.line_items) == len(inv["lines"])
    for got, (desc, hsn, qty, _unit, price) in zip(ext.line_items, inv["lines"]):
        assert (got.description, got.hsn_sac, got.quantity, got.unit_price, got.amount) == \
               (desc, hsn, Decimal(qty), Decimal(price), Decimal(qty * price))


@pytest.mark.parametrize("inv", SCANS, ids=lambda i: i["id"])
def test_scan_samples_have_no_text_layer(inv, no_ocr):
    read = read_pdf(settings.SAMPLES_DIR / inv["file"])
    assert read.read_path == "SCANNED"
    assert sum(p.chars for p in read.pages) == 0
    assert len(read.images) == 1 and read.images[0][:2] == b"\xff\xd8"          # one JPEG page image
    with pytest.raises(ExtractionUnavailable) as exc:                            # no model and no OCR: cannot read
        extract(read, "fallback")
    assert exc.value.code == "OCR_NOT_AVAILABLE"


@needs_ocr
@pytest.mark.parametrize("inv", SCANS, ids=lambda i: i["id"])
def test_scan_samples_read_by_ocr(inv):
    """Tesseract plus the label parser must read the scan-look samples as the dataset defines them."""
    out = extract(read_pdf(settings.SAMPLES_DIR / inv["file"]), "fallback")
    ext, t, v = out.extraction, dataset.totals(inv), dataset.vendor(inv["vendor"])
    assert out.source == "OCR_REGEX" and out.fallback_reason == "FALLBACK_MODE"
    assert (ext.vendor_name, ext.vendor_gstin, ext.invoice_number) == (v["name"], v["gstin"], inv["number"])
    assert ext.invoice_date == date.fromisoformat(inv["date"]) and ext.po_number == inv["po"]
    assert ext.grand_total == Decimal(t["total"]) and ext.taxable_subtotal == Decimal(t["taxable"])
    assert ext.amounts_tax_inclusive == bool(inv.get("inclusive"))
    assert len(ext.line_items) == 1


def test_gstin_repair_fixes_ocr_lookalikes_only_when_the_checksum_validates():
    from app import gstin
    assert gstin.repair("29AAGCK4821 MIZ4") == "29AAGCK4821M1Z4"      # the misread Tesseract really produced
    assert gstin.repair("29AAKCS73I2PIZM") == "29AAKCS7312P1ZM"       # I for 1, twice
    assert gstin.repair("2OAAKCS7312P1ZM") is None                    # repairs to state 20, checksum fails
    assert gstin.repair("29AAKCS7312P1ZM") == "29AAKCS7312P1ZM"       # already valid: unchanged
    assert gstin.repair("NOT A GSTIN") is None
    text = gstin.repair_in_text("Buyer GSTIN: 29AAGCK4821 MIZ4\nTotal 29AAGCK4821 MIZ4")
    assert text.split("\n") == ["Buyer GSTIN: 29AAGCK4821M1Z4", "Total 29AAGCK4821 MIZ4"]   # only GST lines


def test_unreadable_files(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.7\nthis is not really a pdf")
    with pytest.raises(Unreadable) as exc:
        read_pdf(bad)
    assert exc.value.code == "UNREADABLE_FILE"
