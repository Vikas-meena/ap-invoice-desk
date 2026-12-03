"""Vendors and purchase orders (reference data). Balances always come from v_po_balances."""
from __future__ import annotations

import json
import sqlite3

PO_SELECT = """
SELECT po.*, v.vendor_code, v.legal_name AS vendor_name,
       b.billed_paise, b.remaining_paise, b.invoices_billed
FROM purchase_orders po
JOIN vendors v ON v.id = po.vendor_id
JOIN v_po_balances b ON b.po_id = po.id
"""


def _po(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["line_items"] = json.loads(d.pop("line_items_json"))
    return d


def vendors(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM vendors ORDER BY vendor_code")]


def vendor(conn, vendor_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,)).fetchone()
    return dict(r) if r else None


def next_vendor_code(conn) -> str:
    """V001, V002, ... Call inside the write transaction that inserts the vendor."""
    nums = [int(r[0][1:]) for r in conn.execute("SELECT vendor_code FROM vendors") if r[0][1:].isdigit()]
    return f"V{(max(nums, default=0) + 1):03d}"


def insert_vendor(conn, *, code, legal_name, name_norm, gstin, state_code, contact_email, terms) -> int:
    cur = conn.execute(
        "INSERT INTO vendors (vendor_code, legal_name, name_norm, gstin, state_code, contact_email, payment_terms_days)"
        " VALUES (?,?,?,?,?,?,?)", (code, legal_name, name_norm, gstin, state_code, contact_email, terms))
    return cur.lastrowid


def held_runs_for_gstin(conn, gstin: str) -> list[dict]:
    """Held invoices that carry this GSTIN: candidates to look at again once the vendor is on the list."""
    return [dict(r) for r in conn.execute(
        "SELECT id, run_code, invoice_number, grand_total_paise FROM invoice_runs"
        " WHERE final_status = 'HELD' AND vendor_gstin_raw = ? ORDER BY id", (gstin,))]


def purchase_orders(conn) -> list[dict]:
    return [_po(r) for r in conn.execute(PO_SELECT + " ORDER BY po.po_number")]


def po_by_id(conn, po_id: int) -> dict | None:
    r = conn.execute(PO_SELECT + " WHERE po.id = ?", (po_id,)).fetchone()
    return _po(r) if r else None


def po_by_number(conn, po_number: str) -> dict | None:
    r = conn.execute(PO_SELECT + " WHERE po.po_number = ?", (po_number,)).fetchone()
    return _po(r) if r else None


def pos_for_vendor(conn, vendor_id: int) -> list[dict]:
    return [_po(r) for r in conn.execute(PO_SELECT + " WHERE po.vendor_id = ? ORDER BY po.po_number", (vendor_id,))]


def po_numbers(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT po_number FROM purchase_orders")}


def remaining_paise(conn, po_id: int) -> int:
    return conn.execute("SELECT remaining_paise FROM v_po_balances WHERE po_id = ?", (po_id,)).fetchone()[0]
