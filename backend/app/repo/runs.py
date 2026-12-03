"""Invoice runs, their stage results and extracted fields."""
from __future__ import annotations

import json
import sqlite3

from ..db import now_iso

JSON_COLS = {"reasons_json": "reasons", "email_draft_json": "email_draft"}


def _run(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for col, key in JSON_COLS.items():
        raw = d.pop(col, None)
        d[key] = json.loads(raw) if raw else None
    return d


def insert(conn, *, run_code: str | None, source: str, sample_id: str | None, file_name: str, file_path: str,
           file_sha256: str, page_count: int) -> int:
    cur = conn.execute(
        "INSERT INTO invoice_runs (run_code, source, sample_id, file_name, file_path, file_sha256, page_count,"
        " created_at) VALUES (?,?,?,?,?,?,?,?)",
        (run_code or f"TMP-{now_iso()}", source, sample_id, file_name, file_path, file_sha256, page_count, now_iso()))
    run_id = cur.lastrowid
    if run_code is None:
        conn.execute("UPDATE invoice_runs SET run_code = ? WHERE id = ?", (f"RUN-{run_id:04d}", run_id))
    return run_id


def update(conn, run_id: int, **fields) -> None:
    if not fields:
        return
    for col, key in JSON_COLS.items():
        if key in fields:
            value = fields.pop(key)
            fields[col] = json.dumps(value, ensure_ascii=False) if value is not None else None
    cols = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE invoice_runs SET {cols} WHERE id = ?", (*fields.values(), run_id))


def get(conn, run_id: int) -> dict | None:
    return _run(conn.execute("SELECT * FROM invoice_runs WHERE id = ?", (run_id,)).fetchone())


def by_code(conn, run_code: str) -> dict | None:
    return _run(conn.execute("SELECT * FROM invoice_runs WHERE run_code = ?", (run_code,)).fetchone())


def save_stage_result(conn, run_id: int, r) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO stage_results (run_id, stage_no, stage_key, status, effect, reason_code, message,"
        " details_json, started_at, duration_ms) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (run_id, r.stage_no, r.stage_key, r.status, r.effect, r.reason_code, r.message,
         json.dumps(r.details, ensure_ascii=False, default=str), r.started_at or now_iso(), r.duration_ms))


def stage_results(conn, run_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM stage_results WHERE run_id = ? ORDER BY stage_no", (run_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["details"] = json.loads(d.pop("details_json"))
        out.append(d)
    return out


def save_fields(conn, run_id: int, fields: list[dict]) -> None:
    conn.execute("DELETE FROM extracted_fields WHERE run_id = ?", (run_id,))
    conn.executemany(
        "INSERT INTO extracted_fields (run_id, field_name, value_text, value_json, clarity, evidence, confidence,"
        " source, flagged) VALUES (?,?,?,?,?,?,?,?,?)",
        [(run_id, f["name"], f.get("value_text"),
          json.dumps(f["value_json"], ensure_ascii=False, default=str) if f.get("value_json") is not None else None,
          f.get("clarity"), f.get("evidence"), f.get("confidence"), f["source"], int(bool(f.get("flagged"))))
         for f in fields])


def fields(conn, run_id: int) -> list[dict]:
    out = []
    for r in conn.execute("SELECT * FROM extracted_fields WHERE run_id = ? ORDER BY id", (run_id,)):
        d = dict(r)
        raw = d.pop("value_json")
        d["value_json"] = json.loads(raw) if raw else None
        d["flagged"] = bool(d["flagged"])
        out.append(d)
    return out


def earlier_live_invoices(conn, run_id: int, vendor_id: int | None, vendor_gstin: str | None) -> list[dict]:
    """Comparison set for the duplicate check: same vendor, still live (approved or held), not this run."""
    if vendor_id is not None:
        where, arg = "vendor_id = ?", vendor_id
    elif vendor_gstin:
        where, arg = "vendor_id IS NULL AND vendor_gstin_raw = ?", vendor_gstin
    else:
        return []
    rows = conn.execute(
        f"SELECT id, run_code, invoice_number, invoice_number_n1, invoice_number_n2, invoice_date,"
        f" grand_total_paise, final_status, created_at FROM invoice_runs"
        f" WHERE {where} AND id != ? AND final_status IN ('APPROVED', 'HELD') AND superseded_by IS NULL ORDER BY id", (arg, run_id))
    return [dict(r) for r in rows]


def list_runs(conn, *, status: str | None = None, decision: str | None = None, q: str | None = None,
              limit: int = 25, offset: int = 0) -> tuple[int, list[dict]]:
    where, args = ["1=1"], []
    if status:
        where.append("r.final_status = ?"); args.append(status)
        if status == "HELD":
            where.append("r.superseded_by IS NULL")          # a re-checked invoice is no longer waiting
    if decision:
        where.append("r.system_decision = ?"); args.append(decision)
    if q:
        like = f"%{q.lower()}%"
        where.append("(lower(COALESCE(v.legal_name, r.vendor_name_raw, '')) LIKE ? OR"
                     " lower(COALESCE(r.invoice_number, '')) LIKE ? OR lower(r.run_code) LIKE ?)")
        args += [like, like, like]
    base = (" FROM invoice_runs r LEFT JOIN vendors v ON v.id = r.vendor_id"
            " LEFT JOIN purchase_orders po ON po.id = r.po_id WHERE " + " AND ".join(where))
    total = conn.execute("SELECT COUNT(*)" + base, args).fetchone()[0]
    rows = conn.execute(
        "SELECT r.*, COALESCE(v.legal_name, r.vendor_name_raw) AS vendor_name, po.po_number,"
        " (SELECT run_code FROM invoice_runs n WHERE n.id = r.superseded_by) AS superseded_by_code" + base
        + " ORDER BY r.id DESC LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
    return total, [_run(r) for r in rows]


def for_po(conn, po_id: int) -> list[dict]:
    """Every invoice linked to a purchase order, with whether it counts against the balance."""
    rows = conn.execute(
        "SELECT id, run_code, source, invoice_number, invoice_date, grand_total_paise, system_decision, final_status,"
        " po_match_type, reviewed_by FROM invoice_runs WHERE po_id = ? AND final_status IS NOT NULL ORDER BY id",
        (po_id,))
    return [dict(r) | {"counts_against_balance": r["final_status"] == "APPROVED"} for r in rows]


def unfinished(conn) -> list[int]:
    """Runs a restart interrupted: accepted, but no decision was committed."""
    return [r[0] for r in conn.execute(
        "SELECT id FROM invoice_runs WHERE state IN ('QUEUED', 'RUNNING') AND system_decision IS NULL ORDER BY id")]


def kpis(conn) -> dict:
    def grouped(column: str, keys: tuple[str, ...]) -> dict:
        found = dict(conn.execute(
            f"SELECT {column}, COUNT(*) FROM invoice_runs WHERE system_decision IS NOT NULL AND superseded_by IS NULL"
            f" GROUP BY {column}").fetchall())
        return {k: found.get(k, 0) for k in keys}

    def value(status: str) -> int:
        return conn.execute("SELECT COALESCE(SUM(grand_total_paise), 0) FROM invoice_runs WHERE final_status = ?"
                            " AND superseded_by IS NULL", (status,)).fetchone()[0]

    by_decision = grouped("system_decision", ("APPROVE", "HOLD", "REJECT"))
    by_status = grouped("final_status", ("APPROVED", "HELD", "REJECTED"))
    total = sum(by_decision.values())
    durations = sorted(r[0] for r in conn.execute(
        "SELECT duration_ms FROM invoice_runs WHERE system_decision IS NOT NULL AND duration_ms IS NOT NULL"
        " AND source != 'SEED'"))
    sources = grouped("extraction_source", ("NATIVE_LLM", "VISION_LLM", "NATIVE_REGEX", "OCR_REGEX"))
    one = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "total_runs": total, "by_decision": by_decision, "by_status": by_status,
        "auto_approval_rate": round(by_decision["APPROVE"] / total, 4) if total else None,
        "awaiting_review": by_status["HELD"],
        "reviewed_by_person": one("SELECT COUNT(*) FROM invoice_runs WHERE reviewed_at IS NOT NULL"),
        "in_progress": one("SELECT COUNT(*) FROM invoice_runs WHERE system_decision IS NULL"),
        "seeded_runs": one("SELECT COUNT(*) FROM invoice_runs WHERE source = 'SEED'"),
        "rechecked_runs": one("SELECT COUNT(*) FROM invoice_runs WHERE superseded_by IS NOT NULL"),
        "approved_value_paise": value("APPROVED"), "held_value_paise": value("HELD"),
        "rejected_value_paise": value("REJECTED"),
        "median_duration_ms": durations[len(durations) // 2] if durations else None,
        "extraction_sources": sources,
    }
