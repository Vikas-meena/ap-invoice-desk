"""SQLite access: one connection factory and one explicit write-transaction helper."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import settings

SCHEMA_SQL = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")


def now_iso() -> str:
    n = datetime.now(timezone.utc)
    return n.strftime("%Y-%m-%dT%H:%M:%S.") + f"{n.microsecond // 1000:03d}Z"


def connect() -> sqlite3.Connection:
    """isolation_level=None: statements autocommit unless wrapped in write_tx()."""
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, isolation_level=None, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


# Columns added after the first release. CREATE TABLE IF NOT EXISTS does not add them to an existing database.
ADDED_COLUMNS = {"invoice_runs": {"recheck_of": "INTEGER REFERENCES invoice_runs(id)",
                                  "superseded_by": "INTEGER REFERENCES invoice_runs(id)"}}


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode = WAL")
    for table, cols in ADDED_COLUMNS.items():
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            for name, decl in cols.items():
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    conn.executescript(SCHEMA_SQL)


@contextmanager
def write_tx(conn: sqlite3.Connection):
    """Take the write lock before any read, so a balance read and its use cannot be separated."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
