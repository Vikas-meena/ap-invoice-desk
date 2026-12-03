"""Adding approved vendors by hand, and blocking them."""
from fastapi.testclient import TestClient

from app.gstin import check_char
from app.repo import audit

NEW_GSTIN = "29AABCT1234F1Z" + check_char("29AABCT1234F1Z")       # synthetic, valid checksum
ADMIN = {"X-Admin-Token": "t0ken"}
NEW = {"legal_name": "Tungabhadra Electricals Pvt Ltd", "gstin": NEW_GSTIN,
       "contact_email": "Accounts@Tungabhadra.example", "payment_terms_days": 45, "added_by": "Priya", "note": "Onboarded for store lighting"}


def client(monkeypatch):
    from app.config import settings
    from app.main import app
    monkeypatch.setattr(settings, "ADMIN_TOKEN", "t0ken")
    return TestClient(app)


def test_add_vendor_happy_path(fresh, monkeypatch):
    with client(monkeypatch) as c:
        r = c.post("/api/vendors", json=NEW, headers=ADMIN)
        assert r.status_code == 201, r.json()
        v = r.json()["vendor"]
        assert (v["vendor_code"], v["state_code"], v["status"], v["payment_terms_days"]) == ("V007", "29", "ACTIVE", 45)
        assert v["contact_email"] == "accounts@tungabhadra.example"
        assert any(x["vendor_code"] == "V007" for x in c.get("/api/vendors").json()["items"])
        row = c.get("/api/audit", params={"limit": 1}).json()["items"][0]
        assert (row["action"], row["actor_type"], row["actor"]) == ("VENDOR_ADDED", "HUMAN", "Priya")
        assert c.get("/api/audit/verify").json()["ok"]


def test_add_vendor_needs_token_and_valid_input(fresh, monkeypatch):
    with client(monkeypatch) as c:
        assert c.post("/api/vendors", json=NEW).json()["error"]["code"] == "BAD_ADMIN_TOKEN"
        bad = lambda **k: c.post("/api/vendors", json=NEW | k, headers=ADMIN).json()["error"]["code"]
        assert bad(gstin=NEW_GSTIN[:-1] + ("A" if NEW_GSTIN[-1] != "A" else "B")) == "GSTIN_CHECKSUM_INVALID"
        assert bad(gstin="ABC") == "GSTIN_FORMAT_INVALID"
        assert bad(contact_email="nobody") == "EMAIL_INVALID"
        assert bad(added_by="") == "ACTOR_REQUIRED"
        assert bad(payment_terms_days=400) == "TERMS_INVALID"
        assert bad(gstin="29AAKCS7312P1ZM") == "GSTIN_EXISTS"           # V001's GSTIN
        assert len(c.get("/api/vendors").json()["items"]) == 6


def test_similar_name_needs_confirmation(fresh, monkeypatch):
    with client(monkeypatch) as c:
        lookalike = NEW | {"legal_name": "Sahyadri Office Supplies Private Limited"}
        r = c.post("/api/vendors", json=lookalike, headers=ADMIN)
        assert r.status_code == 409 and r.json()["error"]["code"] == "SIMILAR_VENDOR_NAME"
        assert r.json()["error"]["data"]["similar"][0]["vendor_code"] == "V001"
        ok = c.post("/api/vendors", json=lookalike | {"confirm_similar_name": True}, headers=ADMIN)
        assert ok.status_code == 201
        assert c.get("/api/audit", params={"limit": 1}).json()["items"][0]["payload"]["similar_name_confirmed"] is True


def test_reset_disabled_without_token_also_blocks_vendor_edits(fresh):
    from app.main import app
    with TestClient(app) as c:
        assert c.post("/api/vendors", json=NEW, headers=ADMIN).json()["error"]["code"] == "VENDOR_EDITS_DISABLED"


def test_blocked_vendor_is_held_then_unblocked(fresh, run_sample, monkeypatch):
    with client(monkeypatch) as c:
        assert c.post("/api/vendors/1/status", json={"status": "BLOCKED", "changed_by": "Priya"}, headers=ADMIN) \
            .json()["error"]["code"] == "NOTE_REQUIRED"
        r = c.post("/api/vendors/1/status", json={"status": "BLOCKED", "changed_by": "Priya", "note": "Bank details under review"}, headers=ADMIN)
        assert r.json()["vendor"]["status"] == "BLOCKED"
    final = run_sample("S-01")
    assert final["system_decision"] == "HOLD"
    assert any(s["reason_code"] == "VENDOR_BLOCKED" for s in final["stages"])
    with client(monkeypatch) as c:
        c.post("/api/vendors/1/status", json={"status": "ACTIVE", "changed_by": "Priya", "note": "Cleared"}, headers=ADMIN)
    assert [a["action"] for a in audit.recent(fresh, limit=50) if a["action"].startswith("VENDOR_")] == ["VENDOR_UNBLOCKED", "VENDOR_BLOCKED"]
    assert audit.verify(fresh)["ok"]
