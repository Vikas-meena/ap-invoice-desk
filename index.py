"""Vercel entrypoint. The application lives in backend/app; this file only puts it on the import path.

Vercel runs this one FastAPI app as one Python function: the API, the event stream and the built React screens.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from app.main import app  # noqa: E402,F401
