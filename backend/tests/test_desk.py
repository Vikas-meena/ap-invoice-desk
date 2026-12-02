"""Phase 3 API: the live event stream, review over HTTP, dashboard counters, audit and the demo reset."""
import json

from fastapi.testclient import TestClient

from app.config import settings
from app.pipeline.hub import hub
from test_api import wait_done


def sse(client, url, headers=None):
    """Reads a finished stream into [(id, event, data)]."""
    out, cur = [], {}
    with client.stream("GET", url, headers=headers or {}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["cache-control"] == "no-cache" and r.headers["x-accel-buffering"] == "no"
        for line in r.iter_lines():
            if line.startswith(":"):
                continue
            if not line:
                if cur:
                    out.append((int(cur["id"]), cur["event"], json.loads(cur["data"])))
                cur = {}
                continue
            key, _, value = line.partition(": ")
            cur[key] = value
    return out


def start(client, sample_id):
    return client.post("/api/runs", json={"sample_id": sample_id}).json()


def test_event_stream_replays_every_stage_and_resumes(fresh):
    from app.main import app
    with TestClient(app) as client:
        run = start(client, "S-03")
        events = sse(client, run["events_url"])                 # connected while running or after: same result
        names = [e[1] for e in events]
        assert names[0] == "run.started" and names[-1] == "run.completed"
        assert [e[0] for e in events] == list(range(1, len(events) + 1))
        done = [e[2] for e in events if e[1] == "stage.completed"]
        assert [d["stage_no"] for d in done] == list(range(1, 10))
        assert {d["stage_no"] for _, n, d in events if n == "stage.started"} == set(range(2, 10))
        assert done[6]["reason_code"] == "PO_INFERRED" and done[6]["effect"] == "HOLD"
        assert events[-1][2]["system_decision"] == "HOLD" and events[-1][2]["detail_url"] == run["detail_url"]

        tail = sse(client, run["events_url"], headers={"Last-Event-ID": str(events[-3][0])})
        assert [e[0] for e in tail] == [events[-2][0], events[-1][0]]
        assert sse(client, run["events_url"], headers={"Last-Event-ID": str(events[-1][0])}) == []

        hub.clear()                                             # as after a restart: rebuilt from the database
        rebuilt = sse(client, run["events_url"])
        assert [e[1] for e in rebuilt] == ["run.started"] + ["stage.completed"] * 9 + ["run.completed"]
        assert rebuilt[-1][2]["summary"] == events[-1][2]["summary"]
        assert client.get("/api/runs/9999/events").json()["error"]["code"] == "RUN_NOT_FOUND"


def test_review_over_http_updates_po_balance_dashboard_and_audit(fresh):
    from app.main import app
    with TestClient(app) as client:
        held = wait_done(client, start(client, "S-03")["run_id"])
        run_id, po_id = held["run"]["id"], held["run"]["po"]["id"]
        assert held["review"]["can_approve"] and held["review"]["po_must_be_confirmed"]
        url = f"/api/runs/{run_id}/review"
        assert client.post(url, content=b"not json").json()["error"]["code"] == "INVALID_BODY"
        r = client.post(url, json={"action": "APPROVE", "reviewer": "Vikas", "note": "ok"})
        assert (r.status_code, r.json()["error"]["code"]) == (422, "PO_REQUIRED")
        k = client.get("/api/dashboard/kpis").json()
        assert (k["awaiting_review"], k["by_decision"]["HOLD"], k["total_runs"], k["seeded_runs"]) == (1, 1, 3, 2)

        r = client.post(url, json={"action": "APPROVE", "reviewer": "Vikas", "note": "Confirmed.", "po_id": po_id})
        assert r.status_code == 200 and r.json()["final_status"] == "APPROVED"
        assert r.json()["po"]["remaining_after_paise"] == 0
        assert client.post(url, json={"action": "REJECT", "reviewer": "V", "note": "x"}).status_code == 409

        k = client.get("/api/dashboard/kpis").json()
        assert (k["awaiting_review"], k["by_status"]["APPROVED"], k["reviewed_by_person"]) == (0, 3, 1)
        assert k["by_decision"]["HOLD"] == 1                    # the system's own decision is unchanged
        assert k["extraction_sources"]["OCR_REGEX"] == 1 and k["held_value_paise"] == 0

        detail = client.get(f"/api/runs/{run_id}").json()
        assert detail["run"]["po"]["match_type"] == "CONFIRMED" and detail["review"]["can_review"] is False
        po = client.get(f"/api/purchase-orders/{po_id}").json()
        assert po["po"]["remaining_paise"] == 0
        assert [(i["run_code"], i["counts_against_balance"]) for i in po["invoices"]] == [(held["run"]["run_code"], True)]
        assert client.get("/api/purchase-orders/9999").status_code == 404

        rows = client.get("/api/audit", params={"run_id": run_id}).json()["items"]
        assert rows[0]["action"] == "HUMAN_APPROVED" and rows[0]["run_code"] == held["run"]["run_code"]
        assert client.get("/api/audit/verify").json() == {"ok": True, "rows_checked": len(client.get("/api/audit").json()["items"]),
                                                          "first_bad_id": None}
        listing = client.get("/api/runs", params={"status": "HELD"}).json()
        assert listing["total"] == 0


def test_overage_confirmation_over_http(fresh):
    from app.main import app
    with TestClient(app) as client:
        for s in ("S-04", "S-05"):
            wait_done(client, start(client, s)["run_id"])
        held = wait_done(client, start(client, "S-06")["run_id"])
        url = f"/api/runs/{held['run']['id']}/review"
        body = {"action": "APPROVE", "reviewer": "Vikas", "note": "Accepted by the buyer."}
        r = client.post(url, json=body)
        assert r.status_code == 409 and r.json()["error"]["data"]["over_balance_by_paise"] == 2_950_000
        assert client.post(url, json=body | {"confirm_overage": True}).json()["over_balance_by_paise"] == 2_950_000


def test_reset_needs_the_admin_token_and_restores_the_seed_state(fresh, monkeypatch):
    from app.main import app
    with TestClient(app) as client:
        wait_done(client, start(client, "S-01")["run_id"])
        assert client.post("/api/admin/reset").json()["error"]["code"] == "RESET_DISABLED"
        monkeypatch.setattr(settings, "ADMIN_TOKEN", "letmein")
        r = client.post("/api/admin/reset", headers={"X-Admin-Token": "wrong"})
        assert (r.status_code, r.json()["error"]["code"]) == (403, "BAD_ADMIN_TOKEN")
        assert client.get("/api/runs").json()["total"] == 3

        r = client.post("/api/admin/reset", headers={"X-Admin-Token": "letmein"})
        assert r.json() == {"ok": True, "vendors": 6, "purchase_orders": 10, "seeded_runs": 2}
        assert client.get("/api/runs").json()["total"] == 2
        assert client.get("/api/audit/verify").json()["ok"]
        again = wait_done(client, start(client, "S-01")["run_id"])          # the desk works after a reset
        assert again["run"]["system_decision"] == "APPROVE"
        assert sse(client, f"/api/runs/{again['run']['id']}/events")[-1][1] == "run.completed"


def test_a_run_interrupted_by_a_restart_is_finished_on_startup(fresh):
    from app.main import app
    from app.pipeline.stages.s1_intake import create_run
    path = settings.SAMPLES_DIR / "S01_clean_po.pdf"
    path = path if path.exists() else next(settings.SAMPLES_DIR.glob("S01*.pdf"))
    run_id = create_run(fresh, path.read_bytes(), path.name, source="SAMPLE", sample_id="S-01")   # queued, never run
    with TestClient(app) as client:
        assert wait_done(client, run_id)["run"]["system_decision"] == "APPROVE"


def test_unknown_api_paths_answer_json_not_the_web_page(fresh):
    from app.main import app
    with TestClient(app) as client:
        r = client.get("/api/nope")
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
