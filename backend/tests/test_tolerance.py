import pytest

from app.rules.tolerance import evaluate

KW = dict(percent=2, amount_limit=100_000)      # 2% and under Rs 1,000


@pytest.mark.parametrize("total,remaining,code,status,effect", [
    (29_500_000, 29_500_000, "WITHIN_PO_BALANCE", "PASS", "NONE"),      # exact
    (23_600_000, 59_000_000, "WITHIN_PO_BALANCE", "PASS", "NONE"),      # part-billing
    (14_809_000, 14_750_000, "WITHIN_TOLERANCE", "WARN", "NONE"),       # +Rs 590, 0.40%
    (50_400_000, 50_000_000, "EXCEEDS_PO_BALANCE", "FAIL", "HOLD"),     # 0.8% but Rs 4,000: amount limit fails
    (2_060_000, 2_000_000, "EXCEEDS_PO_BALANCE", "FAIL", "HOLD"),       # Rs 600 but 3%: percent limit fails
    (20_650_000, 17_700_000, "EXCEEDS_PO_BALANCE", "FAIL", "HOLD"),     # third partial
    (7_080_000, 0, "PO_FULLY_BILLED", "FAIL", "HOLD"),
    (100, -500, "PO_FULLY_BILLED", "FAIL", "HOLD"),
])
def test_cases(total, remaining, code, status, effect):
    c = evaluate(total, remaining, **KW)
    assert (c.code, c.status, c.effect) == (code, status, effect)


def test_percent_limit_is_inclusive():
    # exactly 2% over, and under Rs 1,000: approved with a note
    assert evaluate(4_080_000, 4_000_000, **KW).code == "WITHIN_TOLERANCE"
    assert evaluate(4_080_001, 4_000_000, **KW).code == "EXCEEDS_PO_BALANCE"


def test_amount_limit_is_exclusive():
    # "under Rs 1,000": exactly Rs 1,000 over is held even at 0.1%
    assert evaluate(100_099_999, 100_000_000, **KW).code == "WITHIN_TOLERANCE"
    assert evaluate(100_100_000, 100_000_000, **KW).code == "EXCEEDS_PO_BALANCE"


def test_numbers_reported():
    c = evaluate(20_650_000, 17_700_000, **KW)
    assert c.data["over_by"] == 2_950_000 and c.data["over_percent"] == 16.67
    assert c.data["po_remaining_after"] == -2_950_000
