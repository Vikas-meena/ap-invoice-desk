"""PO spreadsheet import, and re-checking held invoices against corrected reference data."""
import io

from fastapi.testclient import TestClient

from app import po_import
from app.repo import audit, reference

ADMIN = {"X-Admin-Token": "t0ken"}
HEADER = "po_number,vendor_gstin,po_date,po_total,description,gst_rate,status,item_description,hsn_sac,quantity,unit,unit_price\n"


def client(monkeypatch):
    from app.config import settings
    from app.main import app
    monkeypatch.setattr(settings, "ADMIN_TOKEN", "t0ken")
    return TestClient(app)


def post(c, text: str | bytes, *, dry_run: bool, name="pos.csv", headers=ADMIN, by="Priya"):
    data = text.encode() if isinstance(text, str) else text
    return c.post("/api/purchase-orders/import", files={"file": (name, data)},
                  data={"dry_run": str(dry_run).lower(), "imported_by": by}, headers=headers)


def test_export_round_trips_unchanged(fresh):
    plan = po_import.public(po_import.plan(fresh, po_import.read_rows(po_import.export_csv(fresh).encode(), "x.csv")))
    assert plan["ok"] and plan["counts"] == {"CREATE": 0, "UPDATE": 0, "UNCHANGED": 10}, plan["errors"]


def test_create_po_with_lines(fresh, monkeypatch):
    sheet = HEADER + ("PO-2026-0201,29AAKCS7312P1ZM,2026-11-20,,,18,,Whiteboard markers,9608,50,Nos,40\n"
                      "PO-2026-0201,29AAKCS7312P1ZM,2026-11-20,\"₹2,950\",,18,,Desk organiser,3926,5,Nos,100\n")
    sheet = sheet.replace(",2026-11-20,,", ",2026-11-20,2950,")        # po_total on both rows, in two spellings
    with client(monkeypatch) as c:
        preview = post(c, sheet, dry_run=True, headers={}).json()
        assert preview["ok"] and preview["counts"]["CREATE"] == 1 and not preview["applied"], preview
        assert reference.po_by_number(fresh, "PO-2026-0201") is None                 # a preview writes nothing
        done = post(c, sheet, dry_run=False).json()
        assert done["applied"]
        po = reference.po_by_number(fresh, "PO-2026-0201")
        assert (po["total_paise"], po["taxable_paise"], len(po["line_items"]), po["description"]) == (295_000, 250_000, 2, "Whiteboard markers")
        last = audit.recent(fresh, limit=1)[0]
        assert (last["action"], last["actor"], last["payload"]["created"]) == ("PO_IMPORTED", "Priya", ["PO-2026-0201"])


def test_errors_reject_the_whole_file(fresh, monkeypatch):
    sheet = HEADER + ("PO-2026-0202,29AAKCS7312P1ZM,2026-11-20,1180,Good one,18,,,,,,\n"
                      "PO-2026-0203,29ZZZZZ0000Z1Z5,2026-11-20,1180,Unknown vendor,18,,,,,,\n"
                      "PO-2026-0204,29AAKCS7312P1ZM,2026-11-20,1000,Lines disagree,18,,Chair,9403,1,Nos,1000\n"
                      "PO-2026-0105,33AADCV6120B1ZY,2026-10-03,1000,Below billed,18,,,,,,\n"
                      "PO-2026-0102,29AAKCS7312P1ZM,2026-10-01,147500,Moves vendor,18,,,,,,\n"
                      "PO-2026-0205,29AAKCS7312P1ZM,2026-11-20,1180,Bad slab,7,,,,,,\n")
    with client(monkeypatch) as c:
        r = post(c, sheet, dry_run=False)
        assert r.status_code == 422 and r.json()["error"]["code"] == "IMPORT_HAS_ERRORS"
        msgs = " | ".join(e["message"] for e in r.json()["error"]["data"]["errors"])
        for bit in ("not on the approved vendor list", "Lines add up to", "already approved against", "cannot move", "not a configured slab"):
            assert bit in msgs, msgs
        assert reference.po_by_number(fresh, "PO-2026-0202") is None                 # all or nothing
        assert post(c, HEADER, dry_run=True).json()["error"]["code"] == "EMPTY_FILE"
        assert post(c, "po,amount\nX,1\n", dry_run=True).json()["error"]["code"] == "MISSING_COLUMNS"
        assert post(c, HEADER + "PO-2026-0202,29AAKCS7312P1ZM,2026-11-20,1180,x,18,,,,,,\n", dry_run=False,
                    headers={}).json()["error"]["code"] == "BAD_ADMIN_TOKEN"


def test_xlsx_and_closing_a_po(fresh, monkeypatch):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["PO No", "GSTIN", "Date", "Total", "Description", "Status"])           # aliases for the header
    ws.append(["PO-2026-0103", "29AATFN2947H1ZM", "28-10-2026", 94400, "Housekeeping services, November 2026", "closed"])
    buf = io.BytesIO()
    wb.save(buf)
    with client(monkeypatch) as c:
        r = post(c, buf.getvalue(), dry_run=False, name="pos.xlsx").json()
        assert r["applied"] and r["pos"][0]["changes"] == ["status"] and "unbilled" in r["warnings"][0]["message"]
        po = reference.po_by_number(fresh, "PO-2026-0103")
        assert po["status"] == "CLOSED" and len(po["line_items"]) >= 1              # header-only row keeps the lines


def test_recheck_after_po_is_raised(fresh, run_sample, monkeypatch):
    """S-10 is held for exceeding PO-2026-0109. The buyer raises the PO; a re-check then approves it."""
    held = run_sample("S-10")
    assert held["final_status"] == "HELD"
    with client(monkeypatch) as c:
        assert c.post(f"/api/runs/{held['id']}/recheck", json={}).json()["error"]["code"] == "ACTOR_REQUIRED"
        assert post(c, HEADER + "PO-2026-0109,27AAFCD5568K1Z6,2026-11-02,250160,Endpoint security licences (annual),18,OPEN,,,,,\n",
                    dry_run=False).json()["applied"]
        started = c.post(f"/api/runs/{held['id']}/recheck", json={"requested_by": "Priya", "note": "PO amended"})
        assert started.status_code == 202, started.json()
        new_id = started.json()["run_id"]
        import time
        for _ in range(200):
            new = c.get(f"/api/runs/{new_id}").json()
            if new["run"]["state"] == "COMPLETED":
                break
            time.sleep(0.05)
        assert new["run"]["system_decision"] == "APPROVE", new["reasons"]           # the old copy is not a duplicate
        assert new["run"]["recheck_of"]["id"] == held["id"]
        old = c.get(f"/api/runs/{held['id']}").json()
        assert old["run"]["superseded_by"]["id"] == new_id and not old["review"]["can_review"]
        assert old["run"]["final_status"] == "HELD" and old["run"]["system_decision"] == "HOLD"     # history kept
        assert c.post(f"/api/runs/{held['id']}/recheck", json={"requested_by": "Priya"}).json()["error"]["code"] == "ALREADY_RECHECKED"
        assert c.post(f"/api/runs/{held['id']}/review", json={"action": "REJECT", "reviewer": "P", "note": "x"}).json()["error"]["code"] == "RUN_RECHECKED"
        assert c.get("/api/runs", params={"status": "HELD"}).json()["total"] == 0
        assert c.get("/api/dashboard/kpis").json()["rechecked_runs"] == 1
        assert c.post(f"/api/runs/{new_id}/recheck", json={"requested_by": "Priya"}).json()["error"]["code"] == "RUN_NOT_HELD"
    assert audit.verify(fresh)["ok"]


def test_recheck_after_vendor_unblocked(fresh, run_sample, monkeypatch):
    with client(monkeypatch) as c:
        c.post("/api/vendors/1/status", json={"status": "BLOCKED", "changed_by": "Priya", "note": "KYC pending"}, headers=ADMIN)
    held = run_sample("S-01")
    assert held["final_status"] == "HELD"
    with client(monkeypatch) as c:
        c.post("/api/vendors/1/status", json={"status": "ACTIVE", "changed_by": "Priya", "note": "KYC done"}, headers=ADMIN)
    from app.config import settings
    monkeypatch.setattr(settings, "PIPELINE_MODE", "inline")
    with client(monkeypatch) as c:
        r = c.post(f"/api/runs/{held['id']}/recheck", json={"requested_by": "Priya"}).json()
        assert r["state"] == "COMPLETED"
        assert c.get(f"/api/runs/{r['run_id']}").json()["run"]["system_decision"] == "APPROVE"


def test_migration_adds_columns_to_an_old_database(tmp_path, monkeypatch):
    import sqlite3

    from app import db
    from app.config import settings
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    old = sqlite3.connect(settings.db_path)
    old.executescript(db.SCHEMA_SQL.replace(",\n  recheck_of          INTEGER REFERENCES invoice_runs(id),   -- this run re-checks an earlier held run\n"
                                            "  superseded_by       INTEGER REFERENCES invoice_runs(id)    -- a held run that was re-checked; closed\n", "\n"))
    assert "superseded_by" not in {r[1] for r in old.execute("PRAGMA table_info(invoice_runs)")}
    old.close()
    conn = db.connect()
    db.init_schema(conn)
    assert {"recheck_of", "superseded_by"} <= {r[1] for r in conn.execute("PRAGMA table_info(invoice_runs)")}
    conn.close()
