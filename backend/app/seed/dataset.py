"""Synthetic reference data and sample invoices: the single source of truth.

Every company, PAN and GSTIN here is synthetic. Amounts are whole rupees before conversion.
The sample PDFs, the database seed and the scenario tests are all generated from this module,
so an invoice can never disagree with the PO it is tested against.
"""
from __future__ import annotations

GST_RATE = 18  # percent, used by every synthetic PO

BUYER = {
    "name": "Kaveri Retail Technologies Pvt Ltd",
    "address": ["4th Floor, 100 Feet Road, Indiranagar", "Bengaluru, Karnataka 560038"],
    "state": "29",
    "gstin": "29AAGCK4821M1Z4",
}

VENDORS = [
    {"code": "V001", "name": "Sahyadri Office Supplies Pvt Ltd", "gstin": "29AAKCS7312P1ZM", "state": "29",
     "address": ["No. 18, 2nd Cross, Peenya Industrial Area", "Bengaluru, Karnataka 560058"],
     "email": "accounts@sahyadri-office.example", "prefix": "SOS"},
    {"code": "V002", "name": "Deccan Cloud Systems Pvt Ltd", "gstin": "27AAFCD5568K1Z6", "state": "27",
     "address": ["Unit 502, Baner Tech Park, Baner Road", "Pune, Maharashtra 411045"],
     "email": "billing@deccancloud.example", "prefix": "DCS"},
    {"code": "V003", "name": "Nilgiri Facility Services LLP", "gstin": "29AATFN2947H1ZM", "state": "29",
     "address": ["41, Hosur Main Road, Madiwala", "Bengaluru, Karnataka 560068"],
     "email": "accounts@nilgirifacility.example", "prefix": "NFS"},
    {"code": "V004", "name": "Aravalli Print & Packaging Pvt Ltd", "gstin": "06AAHCA9034R1Z4", "state": "06",
     "address": ["Plot 77, Sector 37, Udyog Vihar", "Gurugram, Haryana 122001"],
     "email": "ar@aravallipack.example", "prefix": "APP"},
    {"code": "V005", "name": "Vaigai Freight & Warehousing Pvt Ltd", "gstin": "33AADCV6120B1ZY", "state": "33",
     "address": ["12, GNT Road, Madhavaram", "Chennai, Tamil Nadu 600060"],
     "email": "finance@vaigaifreight.example", "prefix": "VFW"},
    {"code": "V006", "name": "Malabar IT Hardware Traders Pvt Ltd", "gstin": "32AAECM3785L1Z6", "state": "32",
     "address": ["2nd Floor, MG Road, Ravipuram", "Kochi, Kerala 682016"],
     "email": "accounts@malabarit.example", "prefix": "MIH"},
]

# line = (description, HSN/SAC, quantity, unit, unit price before GST)
PURCHASE_ORDERS = [
    {"number": "PO-2026-0101", "vendor": "V001", "date": "2026-10-12", "description": "Office furniture and stationery",
     "lines": [("Ergonomic office chair", "9403", 20, "Nos", 7500),
               ("Height-adjustable desk", "9403", 5, "Nos", 16000),
               ("Stationery starter kit", "4820", 100, "Nos", 200)]},
    {"number": "PO-2026-0102", "vendor": "V002", "date": "2026-10-01", "description": "Managed cloud hosting, Q3 FY 2026-27",
     "lines": [("Managed cloud hosting - Q3 FY 2026-27", "998315", 1, "Lot", 125000)]},
    {"number": "PO-2026-0103", "vendor": "V003", "date": "2026-10-28", "description": "Housekeeping services, November 2026",
     "lines": [("Housekeeping staff - November 2026", "998533", 8, "Staff", 10000)]},
    {"number": "PO-2026-0104", "vendor": "V004", "date": "2026-10-20", "description": "Corrugated cartons, 5-ply (call-off order)",
     "lines": [("Corrugated carton 5-ply 18x12x10 in", "4819", 50000, "Nos", 10)]},
    {"number": "PO-2026-0105", "vendor": "V005", "date": "2026-10-03", "description": "Warehousing and last-mile support, October 2026",
     "lines": [("Warehousing and last-mile support - October 2026", "996729", 1, "Lot", 60000)]},
    {"number": "PO-2026-0106", "vendor": "V006", "date": "2026-11-09", "description": "Business laptops, 14 inch",
     "lines": [("Business laptop 14 inch, 16 GB / 512 GB", "8471", 7, "Nos", 60000)]},
    {"number": "PO-2026-0107", "vendor": "V001", "date": "2026-11-12", "description": "Printer toner cartridges",
     "lines": [("Laser toner cartridge, black", "8443", 30, "Nos", 1500)]},
    {"number": "PO-2026-0108", "vendor": "V003", "date": "2026-10-28", "description": "Security guard services, November 2026",
     "lines": [("Security guard services - November 2026", "998525", 6, "Guards", 20000)]},
    {"number": "PO-2026-0109", "vendor": "V002", "date": "2026-11-02", "description": "Endpoint security licences (annual)",
     "lines": [("Endpoint security licence, 1 year", "997331", 200, "Users", 1000)]},
    {"number": "PO-2026-0110", "vendor": "V006", "date": "2026-10-15", "description": "24-port managed network switches",
     "lines": [("24-port managed switch", "8517", 10, "Nos", 15000)]},
]

# Sample invoices. template: A classic, B modern, C services. scan: None, "skew" or "lowcontrast".
INVOICES = [
    {"id": "S-01", "file": "S01_happy_path.pdf", "label": "Happy path", "title": "Clean invoice, PO present",
     "number": "SOS/26-27/0412", "vendor": "V001", "po": "PO-2026-0101", "date": "2026-11-24", "template": "A",
     "lines": [("Ergonomic office chair", "9403", 20, "Nos", 7500),
               ("Height-adjustable desk", "9403", 5, "Nos", 16000),
               ("Stationery starter kit", "4820", 100, "Nos", 200)], "expect": "APPROVE"},
    {"id": "S-02", "file": "S02_within_tolerance.pdf", "label": "Tolerance", "title": "Slightly over the PO, within tolerance",
     "number": "DCS/26-27/1187", "vendor": "V002", "po": "PO-2026-0102", "date": "2026-11-25", "template": "B",
     "lines": [("Managed cloud hosting - Q3 FY 2026-27 incl. usage overage", "998315", 1, "Lot", 125500)],
     "expect": "APPROVE"},
    {"id": "S-03", "file": "S03_scan_no_po.pdf", "label": "Edge 1", "title": "Scanned, no PO number",
     "number": "NFS/26-27/0093", "vendor": "V003", "po": None, "date": "2026-11-30", "template": "C", "scan": "skew",
     "lines": [("Housekeeping staff - November 2026", "998533", 8, "Staff", 10000)], "expect": "HOLD"},
    {"id": "S-04", "file": "S04_partial_1_of_3.pdf", "label": "Edge 2", "title": "Partial 1 of 3 on one PO",
     "number": "APP/26-27/0311", "vendor": "V004", "po": "PO-2026-0104", "date": "2026-11-10", "template": "A",
     "lines": [("Corrugated carton 5-ply 18x12x10 in", "4819", 20000, "Nos", 10)], "expect": "APPROVE"},
    {"id": "S-05", "file": "S05_partial_2_of_3.pdf", "label": "Edge 2", "title": "Partial 2 of 3 on one PO",
     "number": "APP/26-27/0327", "vendor": "V004", "po": "PO-2026-0104", "date": "2026-11-18", "template": "A",
     "lines": [("Corrugated carton 5-ply 18x12x10 in", "4819", 15000, "Nos", 10)], "expect": "APPROVE"},
    {"id": "S-06", "file": "S06_partial_3_over.pdf", "label": "Edge 2", "title": "Partial 3 of 3, over the PO balance",
     "number": "APP/26-27/0342", "vendor": "V004", "po": "PO-2026-0104", "date": "2026-11-27", "template": "A",
     "lines": [("Corrugated carton 5-ply 18x12x10 in", "4819", 17500, "Nos", 10)], "expect": "HOLD"},
    {"id": "S-07", "file": "S07_resubmitted_altered_no.pdf", "label": "Edge 3", "title": "Resubmitted, number altered",
     "number": "VFW/26-27/0457-A", "vendor": "V005", "po": "PO-2026-0105", "date": "2026-11-05", "template": "C",
     "lines": [("Warehousing and last-mile support - October 2026", "996729", 1, "Lot", 60000)], "expect": "HOLD"},
    {"id": "S-08", "file": "S08_missing_invoice_no.pdf", "label": "Edge 4", "title": "Invoice number missing",
     "number": None, "vendor": "V006", "po": "PO-2026-0106", "date": "2026-11-26", "template": "B",
     "lines": [("Business laptop 14 inch, 16 GB / 512 GB", "8471", 7, "Nos", 60000)], "expect": "REJECT"},
    {"id": "S-09", "file": "S09_scan_tax_inclusive.pdf", "label": "Scan", "title": "Scanned, GST-inclusive prices",
     "number": "SOS/26-27/0431", "vendor": "V001", "po": "PO-2026-0107", "date": "2026-11-28", "template": "A",
     "scan": "lowcontrast", "inclusive": True,
     "lines": [("Laser toner cartridge, black", "8443", 30, "Nos", 1500)], "expect": "APPROVE"},
    {"id": "S-10", "file": "S10_over_tolerance.pdf", "label": "Over PO", "title": "Over the PO by more than tolerance",
     "number": "DCS/26-27/1203", "vendor": "V002", "po": "PO-2026-0109", "date": "2026-11-29", "template": "B",
     "lines": [("Endpoint security licence, 1 year", "997331", 212, "Users", 1000)], "expect": "HOLD"},
]

# Seeded history: processed at startup through the real pipeline (local reader, no network).
SEED_INVOICES = [
    {"id": "H-01", "file": "history/H01_vaigai_october.pdf", "number": "VFW/26-27/0457", "vendor": "V005",
     "po": "PO-2026-0105", "date": "2026-11-05", "template": "C",
     "lines": [("Warehousing and last-mile support - October 2026", "996729", 1, "Lot", 60000)]},
    {"id": "H-02", "file": "history/H02_malabar_switches.pdf", "number": "MIH/26-27/0198", "vendor": "V006",
     "po": "PO-2026-0110", "date": "2026-11-12", "template": "B",
     "lines": [("24-port managed switch", "8517", 5, "Nos", 15000)]},
]


def vendor(code: str) -> dict:
    return next(v for v in VENDORS if v["code"] == code)


def taxable(lines) -> int:
    return sum(q * p for _, _, q, _, p in lines)


def gst_amount(amount: int) -> int:
    assert (amount * GST_RATE) % 100 == 0, amount
    return amount * GST_RATE // 100


def totals(inv: dict) -> dict:
    """Rupee amounts for an invoice or a PO, with the tax split the vendor's state requires."""
    t = taxable(inv["lines"])
    tax = gst_amount(t)
    intra = vendor(inv["vendor"])["state"] == BUYER["state"]
    return {"taxable": t, "tax": tax, "total": t + tax, "intra_state": intra,
            "cgst": tax // 2 if intra else 0, "sgst": tax // 2 if intra else 0, "igst": 0 if intra else tax}


def sample(sample_id: str) -> dict | None:
    return next((i for i in INVOICES if i["id"] == sample_id), None)
