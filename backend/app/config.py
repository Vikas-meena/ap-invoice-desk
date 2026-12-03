"""Settings and every rule threshold. Nothing else in the code base hard-codes a limit."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
# Vercel sets VERCEL=1 in every function. There the defaults change: no long-lived worker thread, a smaller
# upload (Vercel refuses request bodies over 4.5 MB) and no Tesseract cross-check. Env vars still override.
ON_VERCEL = bool(os.environ.get("VERCEL"))


@dataclass(frozen=True)
class LLM:
    """The one model endpoint in use. Both providers speak the OpenAI chat-completions format."""
    provider: str                          # gemini | groq
    api_key: str
    model_id: str
    base_url: str


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # storage
    DATA_DIR: Path = Path("/tmp/apflow")
    SAMPLES_DIR: Path = BACKEND_DIR / "samples"

    # extraction (the only AI-related settings)
    LLM_PROVIDER: str = "auto"             # auto | gemini | groq  (auto: Gemini if its key is set, else Groq)
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL_ID: str = "gemini-3.5-flash-lite"   # verified 2 Dec 2026; gemini-3.8-flash allows only 20 free requests a day
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    GROQ_API_KEY: str | None = None
    GROQ_MODEL_ID: str = "qwen/qwen3.8-27b"
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    EXTRACTION_MODE: str = "auto"          # auto | model (no local fallback) | fallback (no model)
    OCR_CROSSCHECK: str = "off" if ON_VERCEL else "on"   # on | off
    MODEL_TIMEOUT_SECONDS: float = 25.0
    MODEL_MAX_TOKENS: int = 4096           # Gemini counts its thinking inside this limit
    MODEL_REASONING_EFFORT: str = "low"    # Gemini only; empty string leaves the provider default
    TESSERACT_CMD: str | None = None       # default: found on PATH, else the project-local copy in .tools/
    TESSDATA_DIR: str | None = None
    MAX_PAGES: int = 3
    MAX_UPLOAD_BYTES: int = (4 if ON_VERCEL else 10) * 1024 * 1024

    # buyer (used in the prompt and in the GST regime check)
    BUYER_NAME: str = "Kaveri Retail Technologies Pvt Ltd"
    BUYER_GSTIN: str = "29AAGCK4821M1Z4"

    # rules
    EPS_PAISE: int = 100                   # rounding allowance: Rs 1.00
    TOLERANCE_PERCENT: int = 2
    TOLERANCE_AMOUNT_PAISE: int = 100_000  # Rs 1,000
    DUPLICATE_WINDOW_DAYS: int = 30
    DUPLICATE_MAX_EDIT_DISTANCE: int = 2
    GST_SLABS: tuple[float, ...] = (0, 0.25, 3, 5, 12, 18, 28, 40)
    STALE_INVOICE_DAYS: int = 180
    CONF_HIGH: float = 0.85
    CONF_LOW: float = 0.60
    PO_MIN_SCORE: float = 0.60
    PO_MIN_MARGIN: float = 0.15
    PO_WEIGHT_AMOUNT: float = 0.50
    PO_WEIGHT_LINES: float = 0.35
    PO_WEIGHT_DATE: float = 0.15
    PO_DATE_WINDOW_DAYS: int = 180

    # operations
    PIPELINE_MODE: str = "inline" if ON_VERCEL else "worker"   # worker: background thread | inline: inside the request
    ADMIN_TOKEN: str | None = None
    TODAY: date | None = None              # override "today" in tests and replays

    @property
    def db_path(self) -> Path:
        return self.DATA_DIR / "app.db"

    def llm(self) -> LLM | None:
        """The configured model endpoint, or None when no usable key is set."""
        gemini = (self.GEMINI_API_KEY or "").strip()
        groq = (self.GROQ_API_KEY or "").strip()
        want = self.LLM_PROVIDER.lower()
        if gemini and want in ("auto", "gemini"):
            return LLM("gemini", gemini, self.GEMINI_MODEL_ID, self.GEMINI_BASE_URL)
        if groq and want in ("auto", "groq"):
            return LLM("groq", groq, self.GROQ_MODEL_ID, self.GROQ_BASE_URL)
        return None

    def today(self) -> date:
        return self.TODAY or date.today()


settings = Settings()
