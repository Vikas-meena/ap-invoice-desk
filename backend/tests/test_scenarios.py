"""The verification matrix from the blueprint (section 9.5), for every sample the local reader can read.

Columns: statuses of stages 1 to 8, the decision, and the reason codes that must be present.
The two scanned samples are covered once phase 2 adds the vision model and OCR.
"""
import pytest

from app.repo import reference
from conftest import needs_ocr

P, W, F, S = "PASS", "WARN", "FAIL", "SKIPPED"
MATRIX = {
    # run          prerequisites            stages 1..8                 decision    reason codes
    "S-01": ([],                            [P, P, P, P, P, P, P, P],   "APPROVE",  []),
    "S-02": ([],                            [P, P, P, P, P, P, P, W],   "APPROVE",  ["WITHIN_TOLERANCE"]),
    "S-04": ([],                            [P, P, P, P, P, P, P, P],   "APPROVE",  []),
    "S-05": (["S-04"],                      [P, P, P, P, P, P, P, P],   "APPROVE",  []),
    "S-06": (["S-04", "S-05"],              [P, P, P, P, P, P, P, F],   "HOLD",     ["EXCEEDS_PO_BALANCE"]),
    "S-07": ([],                            [P, P, P, P, P, F, P, F],   "HOLD",     ["DUPLICATE_AMOUNT_DATE", "DUPLICATE_SIMILAR_NUMBER", "PO_FULLY_BILLED"]),
    "S-08": ([],                            [P, P, P, F, P, S, S, S],   "REJECT",   ["MISSING_CRITICAL_FIELD"]),
    "S-10": ([],                            [P, P, P, P, P, P, P, F],   "HOLD",     ["EXCEEDS_PO_BALANCE"]),
}


@pytest.mark.parametrize("sample_id", MATRIX)
def test_matrix(sample_id, run_sample):
    prerequisites, statuses, decision, codes = MATRIX[sample_id]
    for step in prerequisites:
        run_sample(step)
    final = run_sample(sample_id)
    assert [s["status"] for s in final["stages"][:8]] == statuses
    assert final["system_decision"] == decision
    assert final["state"] == "COMPLETED"
    got = {r["code"] for r in final["reasons"]}
    assert set(codes) <= got, got


def test_happy_path_consumes_the_po_balance(fresh, run_sample):
    assert reference.po_by_number(fresh, "PO-2026-0101")["remaining_paise"] == 29_500_000
    final = run_sample("S-01")
    assert final["final_status"] == "APPROVED" and final["extraction_source"] == "NATIVE_REGEX"
    assert reference.po_by_number(fresh, "PO-2026-0101")["remaining_paise"] == 0


def test_three_partial_invoices_on_one_po(fresh, run_sample):
    remaining = lambda: reference.po_by_number(fresh, "PO-2026-0104")["remaining_paise"]
    assert remaining() == 59_000_000
    run_sample("S-04"); assert remaining() == 35_400_000
    run_sample("S-05"); assert remaining() == 17_700_000
    third = run_sample("S-06")
    assert third["system_decision"] == "HOLD"
    s8 = third["stages"][7]["details"]
    assert s8["over_by"] == 2_950_000 and s8["over_percent"] == 16.67
    assert remaining() == 17_700_000                       # a held invoice consumes nothing


def test_within_tolerance_note(run_sample):
    final = run_sample("S-02")
    s8 = final["stages"][7]["details"]
    assert s8["over_by"] == 59_000 and s8["over_percent"] == 0.4
    assert final["decision_summary"].startswith("Approved with a note")


def test_resubmission_links_to_the_seeded_original(run_sample):
    final = run_sample("S-07")
    checks = final["stages"][5]["details"]["checks"]
    assert {c["id"] for c in checks} == {"D3", "D4"}
    assert all(c["data"]["other_run_code"] == "H-01" for c in checks)


def test_missing_invoice_number_rejects_and_drafts_an_email(run_sample):
    final = run_sample("S-08")
    email = final["email_draft"]
    assert email["template"] == "MISSING_CRITICAL_FIELD"
    assert email["to"] == "accounts@malabarit.example"          # stage 5 still ran to find the recipient
    assert "Invoice number" in email["body"] and "PO-2026-0106" in email["body"]


def test_rerun_of_an_approved_invoice_is_an_exact_duplicate(run_sample):
    assert run_sample("S-01")["system_decision"] == "APPROVE"
    again = run_sample("S-01")
    assert [s["status"] for s in again["stages"][:8]] == [P, P, P, P, P, F, S, S]
    assert again["system_decision"] == "REJECT"
    assert again["email_draft"]["template"] == "EXACT_DUPLICATE"


def test_a_rejected_invoice_does_not_block_a_corrected_resubmission(fresh, run_sample):
    """Rejected runs are excluded from the duplicate comparison set on purpose."""
    assert run_sample("S-08")["final_status"] == "REJECTED"
    again = run_sample("S-08")
    assert again["stages"][5]["status"] == S                # skipped because V1 rejects again, not a duplicate
    assert "EXACT_DUPLICATE" not in {r["code"] for r in again["reasons"]}


def test_scan_with_no_model_and_no_ocr_is_held_not_guessed(run_sample, no_ocr):
    final = run_sample("S-03")
    assert final["system_decision"] == "HOLD" and final["read_path"] == "SCANNED"
    assert final["stages"][2]["reason_code"] == "OCR_NOT_AVAILABLE"
    assert [s["status"] for s in final["stages"][3:8]] == [S, S, S, S, S]


@needs_ocr
def test_edge1_scanned_invoice_without_po_via_ocr(fresh, run_sample):
    final = run_sample("S-03")
    assert [s["status"] for s in final["stages"][:8]] == [P, P, P, P, P, P, W, P]
    assert final["system_decision"] == "HOLD" and final["extraction_source"] == "OCR_REGEX"
    s7 = final["stages"][6]
    assert s7["reason_code"] == "PO_INFERRED" and s7["details"]["suggested_po"] == "PO-2026-0103"
    assert [c["po"] for c in s7["details"]["candidates"]] == ["PO-2026-0103", "PO-2026-0108"]
    assert final["stages"][7]["details"]["provisional"] is True
    assert reference.po_by_number(fresh, "PO-2026-0103")["remaining_paise"] == 9_440_000    # a suggestion consumes nothing


@needs_ocr
def test_scanned_tax_inclusive_invoice_via_ocr(run_sample):
    final = run_sample("S-09")
    assert [s["status"] for s in final["stages"][:8]] == [P] * 8
    assert final["system_decision"] == "APPROVE" and final["taxable_paise"] == 4_500_000


def test_seeded_history(fresh):
    rows = {r["run_code"]: r for r in fresh.execute("SELECT * FROM invoice_runs WHERE source = 'SEED'")}
    assert set(rows) == {"H-01", "H-02"} and all(r["final_status"] == "APPROVED" for r in rows.values())
    assert reference.po_by_number(fresh, "PO-2026-0105")["remaining_paise"] == 0
    assert reference.po_by_number(fresh, "PO-2026-0110")["remaining_paise"] == 8_850_000
    assert fresh.execute("SELECT COUNT(*) FROM vendors").fetchone()[0] == 6
    assert fresh.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 10
