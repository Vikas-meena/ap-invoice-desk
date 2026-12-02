from datetime import date

import pytest

from app import db
from app.config import settings
from app.extraction import llm_client, ocr
from app.pipeline.hub import hub
from app.seed.seed_db import seed_if_empty


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A new, seeded database per test. No API key, so nothing can reach the network."""
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "TODAY", date(2026, 12, 2))
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)        # a real key in backend/.env must never be used by tests
    monkeypatch.setattr(settings, "GROQ_API_KEY", None)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(settings, "EXTRACTION_MODE", "auto")
    monkeypatch.setattr(settings, "OCR_CROSSCHECK", "on")
    llm_client.reset_breaker()
    conn = db.connect()
    db.init_schema(conn)
    seed_if_empty(conn)
    yield conn
    conn.close()
    hub.clear()


@pytest.fixture
def run_sample(fresh):
    from app.pipeline.orchestrator import run_pipeline
    from app.pipeline.stages.s1_intake import create_run
    from app.repo import runs
    from app.seed import dataset

    def _run(sample_id: str, mode: str | None = None) -> dict:
        s = dataset.sample(sample_id)
        path = settings.SAMPLES_DIR / s["file"]
        run_id = create_run(fresh, path.read_bytes(), path.name, source="SAMPLE", sample_id=sample_id)
        final = run_pipeline(run_id, mode)
        final["stages"] = runs.stage_results(fresh, run_id)
        return final

    return _run


@pytest.fixture
def llm(fresh, monkeypatch):
    """A scripted stand-in for the model API (Gemini by default). No real network call can happen."""
    import httpx

    from fake_llm import FakeLLM

    fake = FakeLLM()
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm_client, "transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)
    llm_client.reset_breaker()
    yield fake
    llm_client.reset_breaker()


@pytest.fixture
def no_ocr(monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)


needs_ocr = pytest.mark.skipif(not ocr.available(), reason="Tesseract is not installed on this machine")
