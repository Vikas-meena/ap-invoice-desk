"""Human review of held invoices: what a person may do, and what is recorded."""
import pytest

from app import review
from app.repo import audit, reference, runs


def po(conn, number):
    return reference.po_by_number(conn, number)


def test_inferred_po_must_be_confirmed_and_then_consumes_the_balance(fresh, run_sample):
    held = run_sample("S-03")                                    # scan with no PO number: PO-2026-0103 is suggested
    assert held["final_status"] == "HELD" and held["po_match_type"] == "INFERRED"
    opts = review.options(fresh, runs.get(fresh, held["id"]))
    assert opts["can_approve"] and opts["po_must_be_confirmed"]
    assert [o["po_number"] for o in opts["po_options"] if o["suggested"]] == ["PO-2026-0103"]

    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, held["id"], action="APPROVE", reviewer="Vikas", note="ok")
    assert e.value.code == "PO_REQUIRED"
    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, held["id"], action="APPROVE", reviewer="Vikas", note="ok", po_id=po(fresh, "PO-2026-0101")["id"])
    assert e.value.code == "PO_VENDOR_MISMATCH"
    assert runs.get(fresh, held["id"])["final_status"] == "HELD"            # refused attempts change nothing

    before = po(fresh, "PO-2026-0103")["remaining_paise"]
    out = review.apply(fresh, held["id"], action="approve", reviewer=" Vikas Meena ", note="Confirmed with facilities.",
                       po_id=held["po_id"])
    after = runs.get(fresh, held["id"])
    assert (after["final_status"], after["system_decision"], after["po_match_type"]) == ("APPROVED", "HOLD", "CONFIRMED")
    assert after["reviewed_by"] == "Vikas Meena" and after["review_note"] == "Confirmed with facilities."
    assert out["po"] == {"po_number": "PO-2026-0103", "remaining_before_paise": before,
                         "remaining_after_paise": before - held["grand_total_paise"]}
    assert po(fresh, "PO-2026-0103")["remaining_paise"] == before - held["grand_total_paise"]
    row = audit.for_run(fresh, held["id"])[-1]
    assert (row["actor_type"], row["actor"], row["action"], row["from_status"], row["to_status"]) == \
           ("HUMAN", "Vikas Meena", "HUMAN_APPROVED", "HELD", "APPROVED")
    assert row["payload"]["remaining_before_paise"] == before and row["id"] == out["audit_id"]

    with pytest.raises(review.ReviewError) as e:                             # a second click on the same button
        review.apply(fresh, held["id"], action="APPROVE", reviewer="Vikas", note="again", po_id=held["po_id"])
    assert (e.value.status, e.value.code) == (409, "RUN_NOT_HELD")
    assert audit.verify(fresh)["ok"]


def test_approving_over_the_po_balance_needs_an_explicit_confirmation(fresh, run_sample):
    run_sample("S-04"), run_sample("S-05")
    held = run_sample("S-06")                                    # ₹29,500 over what is left on the PO
    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, held["id"], action="APPROVE", reviewer="Vikas", note="Buyer accepted the extra cartons.")
    assert (e.value.status, e.value.code) == (409, "OVERAGE_NOT_CONFIRMED")
    assert e.value.data["over_balance_by_paise"] == 2_950_000 and "₹29,500" in str(e.value)
    assert runs.get(fresh, held["id"])["final_status"] == "HELD"

    out = review.apply(fresh, held["id"], action="APPROVE", reviewer="Vikas", note="Buyer accepted the extra cartons.",
                       confirm_overage=True)
    assert out["over_balance_by_paise"] == 2_950_000 and out["po"]["remaining_after_paise"] == -2_950_000
    assert runs.get(fresh, held["id"])["po_match_type"] == "EXPLICIT"        # the PO on the invoice was kept
    assert audit.for_run(fresh, held["id"])[-1]["payload"]["overage_confirmed"] is True


def test_the_balance_is_read_again_at_review_time(fresh, run_sample):
    """Two invoices are held against one PO. Approving the first leaves less for the second."""
    run_sample("S-04"), run_sample("S-05")
    first = run_sample("S-06")
    review.apply(fresh, first["id"], action="APPROVE", reviewer="A", note="ok", confirm_overage=True)
    second = run_sample("S-06")                                  # same file again: exact duplicate, rejected
    assert second["system_decision"] == "REJECT"
    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, second["id"], action="APPROVE", reviewer="A", note="ok")
    assert e.value.code == "RUN_NOT_HELD"                        # a system rejection is final


def test_reject_drafts_an_email_from_the_note_and_frees_nothing(fresh, run_sample):
    held = run_sample("S-10")
    before = po(fresh, "PO-2026-0110")["remaining_paise"]
    out = review.apply(fresh, held["id"], action="REJECT", reviewer="Vikas", note="Quantity exceeds the PO. Please re-invoice.")
    after = runs.get(fresh, held["id"])
    assert (after["final_status"], after["system_decision"]) == ("REJECTED", "HOLD")
    assert out["email_draft"]["template"] == "HUMAN_REJECTED" and out["email_draft"]["to"].endswith(".example")
    assert "Quantity exceeds the PO. Please re-invoice." in out["email_draft"]["body"]
    assert after["email_draft"] == out["email_draft"]
    assert po(fresh, "PO-2026-0110")["remaining_paise"] == before
    assert [a["action"] for a in audit.for_run(fresh, held["id"])][-2:] == ["HUMAN_REJECTED", "EMAIL_DRAFTED"]
    with pytest.raises(review.ReviewError):                      # rejected is terminal
        review.apply(fresh, held["id"], action="APPROVE", reviewer="Vikas", note="changed my mind")


@pytest.mark.parametrize("kwargs,code", [
    (dict(action="APPROVE", reviewer="", note="x"), "REVIEWER_REQUIRED"),
    (dict(action="APPROVE", reviewer="V", note="   "), "NOTE_REQUIRED"),
    (dict(action="PAY", reviewer="V", note="x"), "INVALID_ACTION"),
])
def test_a_review_needs_a_name_a_note_and_a_valid_action(fresh, run_sample, kwargs, code):
    held = run_sample("S-10")
    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, held["id"], **kwargs)
    assert (e.value.status, e.value.code) == (422, code)


def test_review_of_an_approved_or_unknown_run_is_refused(fresh, run_sample):
    approved = run_sample("S-01")
    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, approved["id"], action="REJECT", reviewer="V", note="x")
    assert e.value.code == "RUN_NOT_HELD" and "approved" in str(e.value)
    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, 9999, action="REJECT", reviewer="V", note="x")
    assert e.value.status == 404


def test_an_invoice_with_no_known_vendor_can_be_rejected_but_not_approved(fresh):
    from app.pipeline.orchestrator import run_pipeline
    from app.pipeline.stages.s1_intake import create_run
    run_id = create_run(fresh, b"%PDF-1.7\n garbage garbage", "broken.pdf", source="UPLOAD")
    held = run_pipeline(run_id)
    assert held["final_status"] == "HELD"
    opts = review.options(fresh, held)
    assert opts["can_review"] and not opts["can_approve"] and "vendor master" in opts["approve_blocker"]
    with pytest.raises(review.ReviewError) as e:
        review.apply(fresh, run_id, action="APPROVE", reviewer="V", note="x", po_id=1)
    assert e.value.code == "VENDOR_REQUIRED"
    out = review.apply(fresh, run_id, action="REJECT", reviewer="V", note="The file is corrupt. Please send it again.")
    assert out["final_status"] == "REJECTED" and out["email_draft"]["to"] == ""
