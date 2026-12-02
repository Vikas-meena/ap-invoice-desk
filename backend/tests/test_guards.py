"""Invariants the database enforces whatever the application code does."""
import sqlite3
import subprocess
import sys

import pytest

from app.repo import audit, runs


def test_audit_log_is_append_only(fresh, run_sample):
    run_sample("S-01")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        fresh.execute("UPDATE audit_logs SET note = 'edited' WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        fresh.execute("DELETE FROM audit_logs WHERE id = 1")


def test_hash_chain_verifies_and_detects_tampering(fresh, run_sample):
    run_sample("S-01")
    assert audit.verify(fresh)["ok"] is True
    fresh.execute("DROP TRIGGER trg_audit_no_update")            # bypass the guard, as an attacker would
    fresh.execute("UPDATE audit_logs SET to_status = 'REJECTED' WHERE action = 'DECISION_ISSUED' AND id = "
                  "(SELECT MIN(id) FROM audit_logs WHERE action = 'DECISION_ISSUED')")
    result = audit.verify(fresh)
    assert result["ok"] is False and result["first_bad_id"] is not None


def test_system_decision_is_write_once(fresh, run_sample):
    final = run_sample("S-10")                                   # over the PO balance, so held
    assert final["system_decision"] == "HOLD"
    with pytest.raises(sqlite3.IntegrityError, match="write-once"):
        runs.update(fresh, final["id"], system_decision="APPROVE")


def test_approved_and_rejected_are_terminal(fresh, run_sample):
    approved = run_sample("S-01")
    with pytest.raises(sqlite3.IntegrityError, match="terminal"):
        runs.update(fresh, approved["id"], final_status="HELD")
    held = run_sample("S-10")
    runs.update(fresh, held["id"], final_status="APPROVED")      # a held invoice may move
    with pytest.raises(sqlite3.IntegrityError, match="terminal"):
        runs.update(fresh, held["id"], final_status="REJECTED")


def test_rules_never_import_the_model_client_or_a_pdf_library():
    """The AI boundary: nothing under app/rules may reach a model, the network or a file reader."""
    code = ("import importlib, pkgutil, sys, app.rules as r\n"
            "[importlib.import_module('app.rules.' + m.name) for m in pkgutil.iter_modules(r.__path__)]\n"
            "bad = [m for m in ('httpx', 'pymupdf', 'fitz', 'pytesseract', 'app.extraction') if m in sys.modules]\n"
            "print(','.join(bad))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""
