"""Append-only, hash-chained audit trail."""
from __future__ import annotations

import hashlib
import json
import sqlite3

from ..db import now_iso

ZERO_HASH = "0" * 64


def _canonical(row: dict) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hash(prev_hash: str, row: dict) -> str:
    return hashlib.sha256((prev_hash + _canonical(row)).encode("utf-8")).hexdigest()


def append(conn: sqlite3.Connection, run_id: int | None, actor_type: str, actor: str, action: str, *,
           from_status: str | None = None, to_status: str | None = None, note: str | None = None,
           payload: dict | None = None) -> int:
    last = conn.execute("SELECT row_hash FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = last["row_hash"] if last else ZERO_HASH
    row = {"run_id": run_id, "actor_type": actor_type, "actor": actor, "action": action,
           "from_status": from_status, "to_status": to_status, "note": note,
           "payload": payload or {}, "created_at": now_iso()}
    cur = conn.execute(
        "INSERT INTO audit_logs (run_id, actor_type, actor, action, from_status, to_status, note, payload_json,"
        " prev_hash, row_hash, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, actor_type, actor, action, from_status, to_status, note, _canonical(row["payload"]),
         prev_hash, _hash(prev_hash, row), row["created_at"]))
    return cur.lastrowid


def for_run(conn: sqlite3.Connection, run_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM audit_logs WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
    return [dict(r) | {"payload": json.loads(r["payload_json"])} for r in rows]


def recent(conn: sqlite3.Connection, *, run_id: int | None = None, limit: int = 100) -> list[dict]:
    """Newest first, with the run code so a row can link to its invoice."""
    where, args = ("WHERE a.run_id = ?", [run_id]) if run_id is not None else ("", [])
    rows = conn.execute(
        "SELECT a.id, a.run_id, r.run_code, a.actor_type, a.actor, a.action, a.from_status, a.to_status, a.note,"
        " a.payload_json, a.created_at, a.row_hash FROM audit_logs a LEFT JOIN invoice_runs r ON r.id = a.run_id "
        + where + " ORDER BY a.id DESC LIMIT ?", (*args, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["payload"] = json.loads(d.pop("payload_json"))
        d["row_hash"] = d["row_hash"][:12]
        out.append(d)
    return out


def verify(conn: sqlite3.Connection) -> dict:
    """Recompute the chain. Returns the first row whose hash does not match, if any."""
    prev_hash, count = ZERO_HASH, 0
    for r in conn.execute("SELECT * FROM audit_logs ORDER BY id"):
        row = {"run_id": r["run_id"], "actor_type": r["actor_type"], "actor": r["actor"], "action": r["action"],
               "from_status": r["from_status"], "to_status": r["to_status"], "note": r["note"],
               "payload": json.loads(r["payload_json"]), "created_at": r["created_at"]}
        if r["prev_hash"] != prev_hash or r["row_hash"] != _hash(prev_hash, row):
            return {"ok": False, "rows_checked": count, "first_bad_id": r["id"]}
        prev_hash, count = r["row_hash"], count + 1
    return {"ok": True, "rows_checked": count, "first_bad_id": None}
