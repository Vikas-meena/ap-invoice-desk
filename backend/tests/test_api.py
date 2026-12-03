import time

from fastapi.testclient import TestClient


def wait_done(client, run_id, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/runs/{run_id}").json()
        if body["run"]["state"] in ("COMPLETED", "ERROR"):
            return body
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_api_end_to_end(fresh):
    from app.main import app
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["ok"] and health["counts"]["vendors"] == 6 and health["extraction"]["api_key_present"] is False
        assert len(client.get("/api/samples").json()["items"]) == 10
        assert client.get("/api/config").json()["tolerance"] == {"percent": 2, "amount_paise": 100000, "both_required": True}

        started = client.post("/api/runs", json={"sample_id": "S-01"})
        assert started.status_code == 202
        detail = wait_done(client, started.json()["run_id"])
        assert detail["run"]["system_decision"] == "APPROVE"
        assert detail["run"]["vendor"]["code"] == "V001" and detail["run"]["po"]["remaining_paise"] == 0
        assert len(detail["stages"]) == 9 and len(detail["line_items"]) == 3
        assert {f["name"]: f["band"] for f in detail["fields"]}["grand_total"] == "HIGH"
        assert client.get(detail["pdf_url"]).headers["content-type"] == "application/pdf"
        assert client.get(detail["page_images"][0]).headers["content-type"] == "image/jpeg"

        pdf = (client.get(detail["pdf_url"])).content
        upload = client.post("/api/runs", files={"file": ("copy.pdf", pdf, "application/pdf")})
        again = wait_done(client, upload.json()["run_id"])
        assert again["run"]["system_decision"] == "REJECT" and again["email_draft"]["template"] == "EXACT_DUPLICATE"
        assert again["duplicates"][0]["other_run_code"] == detail["run"]["run_code"]

        listing = client.get("/api/runs", params={"status": "APPROVED", "q": "sahyadri"}).json()
        assert listing["total"] == 1 and listing["items"][0]["vendor_name"].startswith("Sahyadri")
        pos = {p["po_number"]: p for p in client.get("/api/purchase-orders").json()["items"]}
        assert pos["PO-2026-0101"]["billed_paise"] == 29_500_000 and pos["PO-2026-0110"]["remaining_paise"] == 8_850_000


def test_api_refuses_bad_input(fresh):
    from app.main import app
    with TestClient(app) as client:
        assert client.post("/api/runs", json={}).json()["error"]["code"] == "NO_INPUT"
        assert client.post("/api/runs", json={"sample_id": "S-99"}).status_code == 404
        r = client.post("/api/runs", files={"file": ("notes.pdf", b"hello, not a pdf", "application/pdf")})
        assert (r.status_code, r.json()["error"]["code"]) == (415, "NOT_A_PDF")
        assert client.get("/api/runs/9999").json()["error"]["code"] == "RUN_NOT_FOUND"


def test_corrupt_pdf_is_held_not_crashed(fresh):
    from app.main import app
    with TestClient(app) as client:
        r = client.post("/api/runs", files={"file": ("broken.pdf", b"%PDF-1.7\n garbage garbage", "application/pdf")})
        detail = wait_done(client, r.json()["run_id"])
        assert detail["run"]["system_decision"] == "HOLD"
        assert detail["stages"][1]["reason_code"] == "UNREADABLE_FILE"


def test_inline_mode_finishes_inside_the_request(fresh, monkeypatch):
    """The Vercel path: no worker thread; POST returns a finished run and the event stream replays it."""
    from app.config import settings
    from app.main import app
    monkeypatch.setattr(settings, "PIPELINE_MODE", "inline")
    with TestClient(app) as client:
        started = client.post("/api/runs", json={"sample_id": "S-01"}).json()
        assert started["state"] == "COMPLETED"
        assert client.get(f"/api/runs/{started['run_id']}").json()["run"]["system_decision"] == "APPROVE"
        stream = client.get(started["events_url"]).text
        assert stream.count("event: stage.completed") == 9 and "event: run.completed" in stream
        assert client.get("/api/config").json()["pipeline_mode"] == "inline"
