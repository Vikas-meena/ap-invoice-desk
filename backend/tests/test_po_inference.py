from datetime import date

from app.rules import po_inference
from app.rules.model import Invoice, Line

KW = dict(weights=(0.50, 0.35, 0.15), eps=100, percent=2, amount_limit=100_000, window_days=180)


def po(pid, number, remaining, desc):
    return {"id": pid, "po_number": number, "remaining_paise": remaining, "po_date": "2026-10-28",
            "description": desc, "line_items": [{"description": desc}]}


def test_edge1_suggests_the_housekeeping_po():
    inv = Invoice(total=9_440_000, invoice_date=date(2026, 11, 30),
                  lines=(Line("Housekeeping staff - November 2026", 8_000_000),))
    ranked = po_inference.rank(inv, [po(8, "PO-2026-0108", 14_160_000, "Security guard services - November 2026"),
                                     po(3, "PO-2026-0103", 9_440_000, "Housekeeping staff - November 2026")], **KW)
    assert [s.po_number for s in ranked] == ["PO-2026-0103", "PO-2026-0108"]
    assert ranked[0].amount_fit == 1.0 and ranked[1].amount_fit == 0.5
    assert ranked[0].total - ranked[1].total >= 0.15
    assert po_inference.is_confident(ranked, 0.60, 0.15)


def test_two_similar_pos_are_ambiguous():
    inv = Invoice(total=5_000_000, invoice_date=date(2026, 11, 30), lines=(Line("Cleaning services", 5_000_000),))
    ranked = po_inference.rank(inv, [po(1, "PO-A", 9_000_000, "Cleaning services"),
                                     po(2, "PO-B", 8_000_000, "Cleaning services")], **KW)
    assert not po_inference.is_confident(ranked, 0.60, 0.15)


def test_amount_fit_bands():
    f = lambda total, remaining: po_inference.amount_fit(total, remaining, eps=100, percent=2, amount_limit=100_000)
    assert f(1_000_000, 1_000_000) == 1.0
    assert f(1_005_000, 1_000_000) == 1.0          # Rs 50 over, within tolerance
    assert f(400_000, 1_000_000) == 0.5            # part-billing
    assert f(2_000_000, 1_000_000) == 0.0          # does not fit


def test_date_outside_window_scores_zero():
    assert po_inference.date_fit(date(2026, 10, 1), "2026-10-28", 180) == 0.0
    assert po_inference.date_fit(date(2026, 11, 30), "2026-10-28", 180) == 1.0
    assert po_inference.date_fit(None, "2026-10-28", 180) == 0.0
