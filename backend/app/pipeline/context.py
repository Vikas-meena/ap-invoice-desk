"""Shared types for the pipeline: the stage record and the per-run context."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from ..rules.model import SEVERITY, Check, Invoice, worst
from ..rules.reasons import text

STAGES = [
    (1, "intake", "Intake"), (2, "read", "Read"), (3, "extract", "Extract"), (4, "validate", "Validate"),
    (5, "vendor_check", "Vendor check"), (6, "duplicate_check", "Duplicate check"), (7, "po_match", "PO match"),
    (8, "tolerance_check", "Tolerance check"), (9, "decision", "Decision and output"),
]
STAGE_KEY = {no: key for no, key, _ in STAGES}
STAGE_TITLE = {no: title for no, _, title in STAGES}
DECISION = {0: "APPROVE", 1: "HOLD", 2: "REJECT"}
FINAL_STATUS = {"APPROVE": "APPROVED", "HOLD": "HELD", "REJECT": "REJECTED"}


@dataclass
class StageResult:
    stage_no: int
    status: str                      # PASS | WARN | FAIL | SKIPPED
    effect: str                      # NONE | HOLD | REJECT
    reason_code: str
    message: str
    details: dict = field(default_factory=dict)
    duration_ms: int = 0
    started_at: str | None = None

    @property
    def stage_key(self) -> str:
        return STAGE_KEY[self.stage_no]

    def as_event(self) -> dict:
        return {"stage_no": self.stage_no, "stage_key": self.stage_key, "title": STAGE_TITLE[self.stage_no],
                "status": self.status, "effect": self.effect, "reason_code": self.reason_code,
                "message": self.message, "duration_ms": self.duration_ms, "details": self.details}


def passed(stage_no: int, code: str, details: dict | None = None, **params) -> StageResult:
    return StageResult(stage_no, "PASS", "NONE", code, text(code, **params), details or {})


def failed(stage_no: int, code: str, effect: str, message: str | None = None, details: dict | None = None,
           **params) -> StageResult:
    return StageResult(stage_no, "FAIL", effect, code, message or text(code, **params), details or {})


def skipped(stage_no: int, why: str) -> StageResult:
    return StageResult(stage_no, "SKIPPED", "NONE", "SKIPPED", f"Skipped: {why}.")


def from_checks(stage_no: int, checks: list[Check], ok_code: str, details: dict | None = None,
                **ok_params) -> StageResult:
    """A stage reports every sub-check and takes the worst one as its own status and reason."""
    w = worst(checks)
    d = {"checks": [c.as_dict() for c in checks], **(details or {})}
    if w is None or (w.effect == "NONE" and w.status in ("PASS", "SKIP")):
        return StageResult(stage_no, "PASS", "NONE", ok_code, text(ok_code, **ok_params), d)
    status = "WARN" if w.status == "WARN" else "FAIL"
    return StageResult(stage_no, status, w.effect, w.code, w.message, d)


@dataclass
class RunContext:
    run_id: int
    conn: sqlite3.Connection
    run: dict
    mode: str | None = None                      # extraction mode override (seeding and tests)
    read: object | None = None                   # extraction.pdf_reader.ReadResult
    outcome: object | None = None                # extraction.extractor.ExtractionOutcome
    invoice: Invoice | None = None
    confidence: dict = field(default_factory=dict)
    vendor: dict | None = None
    po: dict | None = None
    po_match_type: str | None = None
    po_score: float | None = None
    results: list[StageResult] = field(default_factory=list)

    @property
    def worst_severity(self) -> int:
        return max((SEVERITY[r.effect] for r in self.results), default=0)

    @property
    def rejected(self) -> bool:
        return self.worst_severity == 2

    def result(self, stage_no: int) -> StageResult | None:
        return next((r for r in self.results if r.stage_no == stage_no), None)
