from app.rules.vendor_match import match_vendor, normalise_name

V = [{"id": 1, "vendor_code": "V001", "legal_name": "Sahyadri Office Supplies Pvt Ltd", "gstin": "29AAKCS7312P1ZM",
      "status": "ACTIVE"},
     {"id": 2, "vendor_code": "V002", "legal_name": "Deccan Cloud Systems Pvt Ltd", "gstin": "27AAFCD5568K1Z6",
      "status": "ACTIVE"}]


def code(name, gstin, vendors=V):
    m = match_vendor(name, gstin, vendors)
    return m.check.code, m.check.effect, (m.vendor or {}).get("vendor_code")


def test_normalise():
    assert normalise_name("Sahyadri Office Supplies Private Limited") == normalise_name("SAHYADRI OFFICE SUPPLIES PVT. LTD.")


def test_gstin_and_name_match():
    assert code("Sahyadri Office Supplies Pvt Ltd", "29AAKCS7312P1ZM") == ("VENDOR_MATCHED", "NONE", "V001")
    assert code("Sahyadri Office Supplies Private Limited", "29AAKCS7312P1ZM") == ("VENDOR_MATCHED", "NONE", "V001")


def test_gstin_matches_but_name_is_someone_else():
    assert code("Completely Different Traders", "29AAKCS7312P1ZM") == ("VENDOR_NAME_MISMATCH", "HOLD", "V001")


def test_known_name_with_a_different_valid_gstin_is_a_fraud_signal():
    assert code("Sahyadri Office Supplies Pvt Ltd", "27AAPFU0939F1ZV") == ("VENDOR_GSTIN_MISMATCH", "HOLD", None)


def test_unknown_vendor():
    assert code("Nobody Enterprises", "27AAPFU0939F1ZV") == ("VENDOR_NOT_APPROVED", "HOLD", None)


def test_no_gstin():
    assert code("Deccan Cloud Systems Pvt Ltd", None) == ("VENDOR_MATCHED_BY_NAME", "NONE", "V002")
    assert code("Nobody Enterprises", None) == ("VENDOR_NOT_IDENTIFIED", "HOLD", None)
    assert code(None, "29AAKCS7312P1ZX") == ("VENDOR_NOT_IDENTIFIED", "HOLD", None)     # bad checksum, no name


def test_blocked_vendor():
    blocked = [dict(V[0], status="BLOCKED"), V[1]]
    assert code("Sahyadri Office Supplies Pvt Ltd", "29AAKCS7312P1ZM", blocked) == ("VENDOR_BLOCKED", "HOLD", "V001")
