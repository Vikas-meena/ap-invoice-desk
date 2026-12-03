-- AP Invoice Desk schema. Every statement is idempotent; PRAGMAs are set in db.py.

CREATE TABLE IF NOT EXISTS vendors (
  id                 INTEGER PRIMARY KEY,
  vendor_code        TEXT    NOT NULL UNIQUE,
  legal_name         TEXT    NOT NULL,
  name_norm          TEXT    NOT NULL,
  gstin              TEXT    NOT NULL UNIQUE CHECK (length(gstin) = 15),
  state_code         TEXT    NOT NULL CHECK (length(state_code) = 2),
  contact_email      TEXT    NOT NULL,
  payment_terms_days INTEGER NOT NULL DEFAULT 30,
  status             TEXT    NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'BLOCKED')),
  created_at         TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS purchase_orders (
  id              INTEGER PRIMARY KEY,
  po_number       TEXT    NOT NULL UNIQUE,
  vendor_id       INTEGER NOT NULL REFERENCES vendors(id),
  po_date         TEXT    NOT NULL,
  description     TEXT    NOT NULL,
  line_items_json TEXT    NOT NULL,
  taxable_paise   INTEGER NOT NULL CHECK (taxable_paise > 0),
  gst_rate_bp     INTEGER NOT NULL CHECK (gst_rate_bp >= 0),
  total_paise     INTEGER NOT NULL CHECK (total_paise >= taxable_paise),
  status          TEXT    NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED', 'CANCELLED')),
  created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS ix_po_vendor ON purchase_orders(vendor_id, status);

CREATE TABLE IF NOT EXISTS invoice_runs (
  id                  INTEGER PRIMARY KEY,
  run_code            TEXT    NOT NULL UNIQUE,
  source              TEXT    NOT NULL CHECK (source IN ('UPLOAD', 'SAMPLE', 'SEED')),
  sample_id           TEXT,
  file_name           TEXT    NOT NULL,
  file_path           TEXT    NOT NULL,
  file_sha256         TEXT    NOT NULL,
  page_count          INTEGER NOT NULL DEFAULT 1,
  state               TEXT    NOT NULL DEFAULT 'QUEUED'
                              CHECK (state IN ('QUEUED', 'RUNNING', 'COMPLETED', 'ERROR')),
  read_path           TEXT    CHECK (read_path IN ('NATIVE_TEXT', 'SCANNED')),
  extraction_source   TEXT    CHECK (extraction_source IN
                              ('NATIVE_LLM', 'VISION_LLM', 'NATIVE_REGEX', 'OCR_REGEX')),
  extractor_model     TEXT,
  fallback_reason     TEXT,
  vendor_name_raw     TEXT,
  vendor_gstin_raw    TEXT,
  vendor_id           INTEGER REFERENCES vendors(id),
  po_id               INTEGER REFERENCES purchase_orders(id),
  po_match_type       TEXT    CHECK (po_match_type IN ('EXPLICIT', 'INFERRED', 'CONFIRMED')),
  po_match_score      REAL,
  invoice_number      TEXT,
  invoice_number_n1   TEXT,
  invoice_number_n2   TEXT,
  invoice_date        TEXT,
  taxable_paise       INTEGER,
  tax_paise           INTEGER,
  grand_total_paise   INTEGER,
  system_decision     TEXT    CHECK (system_decision IN ('APPROVE', 'HOLD', 'REJECT')),
  final_status        TEXT    CHECK (final_status IN ('APPROVED', 'HELD', 'REJECTED')),
  decision_summary    TEXT,
  reasons_json        TEXT,
  email_draft_json    TEXT,
  reviewed_by         TEXT,
  reviewed_at         TEXT,
  review_note         TEXT,
  created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  completed_at        TEXT,
  duration_ms         INTEGER,
  recheck_of          INTEGER REFERENCES invoice_runs(id),   -- this run re-checks an earlier held run
  superseded_by       INTEGER REFERENCES invoice_runs(id)    -- a held run that was re-checked; closed
);
CREATE INDEX IF NOT EXISTS ix_runs_dup_n1    ON invoice_runs(vendor_id, invoice_number_n1);
CREATE INDEX IF NOT EXISTS ix_runs_dup_total ON invoice_runs(vendor_id, grand_total_paise, invoice_date);
CREATE INDEX IF NOT EXISTS ix_runs_po        ON invoice_runs(po_id, final_status);
CREATE INDEX IF NOT EXISTS ix_runs_created   ON invoice_runs(created_at DESC);

CREATE TABLE IF NOT EXISTS stage_results (
  id           INTEGER PRIMARY KEY,
  run_id       INTEGER NOT NULL REFERENCES invoice_runs(id),
  stage_no     INTEGER NOT NULL CHECK (stage_no BETWEEN 1 AND 9),
  stage_key    TEXT    NOT NULL,
  status       TEXT    NOT NULL CHECK (status IN ('PASS', 'WARN', 'FAIL', 'SKIPPED')),
  effect       TEXT    NOT NULL CHECK (effect IN ('NONE', 'HOLD', 'REJECT')),
  reason_code  TEXT    NOT NULL,
  message      TEXT    NOT NULL,
  details_json TEXT    NOT NULL DEFAULT '{}',
  started_at   TEXT    NOT NULL,
  duration_ms  INTEGER NOT NULL DEFAULT 0,
  UNIQUE (run_id, stage_no)
);

CREATE TABLE IF NOT EXISTS extracted_fields (
  id          INTEGER PRIMARY KEY,
  run_id      INTEGER NOT NULL REFERENCES invoice_runs(id),
  field_name  TEXT    NOT NULL,
  value_text  TEXT,
  value_json  TEXT,
  clarity     TEXT    CHECK (clarity IN ('clear', 'unclear', 'absent')),
  evidence    TEXT,
  confidence  REAL    CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
  source      TEXT    NOT NULL,
  flagged     INTEGER NOT NULL DEFAULT 0 CHECK (flagged IN (0, 1)),
  UNIQUE (run_id, field_name)
);

CREATE TABLE IF NOT EXISTS audit_logs (
  id           INTEGER PRIMARY KEY,
  run_id       INTEGER REFERENCES invoice_runs(id),
  actor_type   TEXT    NOT NULL CHECK (actor_type IN ('SYSTEM', 'HUMAN')),
  actor        TEXT    NOT NULL,
  action       TEXT    NOT NULL,
  from_status  TEXT,
  to_status    TEXT,
  note         TEXT,
  payload_json TEXT    NOT NULL DEFAULT '{}',
  prev_hash    TEXT    NOT NULL,
  row_hash     TEXT    NOT NULL,
  created_at   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_run ON audit_logs(run_id, id);

-- The PO balance is derived from approved invoices on every read. Nothing stores it.
CREATE VIEW IF NOT EXISTS v_po_balances AS
SELECT po.id                                                  AS po_id,
       po.po_number,
       po.vendor_id,
       po.total_paise,
       COALESCE(SUM(r.grand_total_paise), 0)                  AS billed_paise,
       po.total_paise - COALESCE(SUM(r.grand_total_paise), 0) AS remaining_paise,
       COUNT(r.id)                                            AS invoices_billed
FROM purchase_orders po
LEFT JOIN invoice_runs r
       ON r.po_id = po.id AND r.final_status = 'APPROVED'
GROUP BY po.id;

-- Guards: these invariants hold whatever the application code does.
CREATE TRIGGER IF NOT EXISTS trg_audit_no_update BEFORE UPDATE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;

CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete BEFORE DELETE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;

CREATE TRIGGER IF NOT EXISTS trg_runs_decision_write_once
BEFORE UPDATE OF system_decision ON invoice_runs
WHEN OLD.system_decision IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'system_decision is write-once'); END;

CREATE TRIGGER IF NOT EXISTS trg_runs_final_status_terminal
BEFORE UPDATE OF final_status ON invoice_runs
WHEN OLD.final_status IN ('APPROVED', 'REJECTED')
BEGIN SELECT RAISE(ABORT, 'final_status is terminal'); END;
