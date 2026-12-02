from datetime import date

from app.rules.duplicates import InvoiceKey, find_duplicates, n1, n2

KW = dict(eps=100, window_days=30, max_distance=2)


def key(run_id, number, d, total, status="APPROVED"):
    return InvoiceKey(run_id, f"RUN-{run_id:04d}", number, n1(number), n2(number), d, total, status)


def rules(inv, earlier):
    return sorted(h.rule for h in find_duplicates(inv, earlier, **KW))


def test_normal_forms():
    assert n1(" sos/26-27/0412 ") == "SOS/26-27/0412"
    assert n2("SOS/26-27/0412") == "SOS26270412"
    assert n1(None) is None and n2(None) is None


def test_exact_duplicate_rejects():
    old = key(1, "SOS/26-27/0412", date(2026, 11, 24), 29_500_000)
    hits = find_duplicates(key(2, "sos/26-27/0412", date(2026, 11, 24), 29_500_000), [old], **KW)
    assert [(h.rule, h.effect) for h in hits] == [("D1", "REJECT")]


def test_punctuation_variant_holds():
    old = key(1, "SOS/26-27/0412", date(2026, 11, 24), 29_500_000)
    assert "D2" in rules(key(2, "SOS-26-27-0412", date(2026, 12, 1), 10_000), [old])


def test_resubmission_with_suffix_fires_d3_and_d4():
    old = key(1, "VFW/26-27/0457", date(2026, 11, 5), 7_080_000)
    assert rules(key(2, "VFW/26-27/0457-A", date(2026, 11, 5), 7_080_000), [old]) == ["D3", "D4"]


def test_consecutive_numbers_with_different_amounts_are_not_duplicates():
    """Edge 2: three partial invoices, numbers within edit distance 2, amounts differ."""
    first = key(1, "APP/26-27/0311", date(2026, 11, 10), 23_600_000)
    second = key(2, "APP/26-27/0327", date(2026, 11, 18), 17_700_000)
    assert rules(second, [first]) == []
    assert rules(key(3, "APP/26-27/0342", date(2026, 11, 27), 20_650_000), [first, second]) == []


def test_same_amount_similar_number_within_window_holds():
    old = key(1, "APP/26-27/0311", date(2026, 11, 10), 23_600_000)
    assert rules(key(2, "APP/26-27/0312", date(2026, 11, 20), 23_600_000), [old]) == ["D4"]
    assert rules(key(2, "APP/26-27/0312", date(2027, 1, 20), 23_600_000), [old]) == []      # outside 30 days


def test_same_amount_and_date_holds_whatever_the_number():
    old = key(1, "ABC-1", date(2026, 11, 10), 5_000_000)
    assert rules(key(2, "ZZZ-99999", date(2026, 11, 10), 5_000_000), [old]) == ["D3"]
