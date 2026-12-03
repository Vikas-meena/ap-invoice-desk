"""Purchase orders from a spreadsheet (CSV or Excel).

One row per PO line. Rows that share a PO number make one PO; its header columns must agree on every row.

  required  po_number, vendor_gstin (or vendor_code), po_date, po_total (GST-inclusive, rupees)
  optional  description, gst_rate (percent, default 18), status (OPEN | CLOSED | CANCELLED),
            item_description, hsn_sac, quantity, unit, unit_price (before GST, rupees)

The import is planned first (nothing written), then applied all-or-nothing. A PO already in the system is
updated in place; a PO missing from the file is left alone, so a sheet can carry only the changes.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from . import db
from .config import settings
from .money import inr
from .repo import audit, reference

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
STATUSES = ("OPEN", "CLOSED", "CANCELLED")
COLUMNS = ["po_number", "vendor_gstin", "vendor_code", "po_date", "po_total", "description", "gst_rate", "status",
           "item_description", "hsn_sac", "quantity", "unit", "unit_price"]
ALIASES = {
    "po": "po_number", "po_no": "po_number", "po_num": "po_number", "purchase_order": "po_number",
    "purchase_order_number": "po_number", "gstin": "vendor_gstin", "supplier_gstin": "vendor_gstin",
    "vendor": "vendor_code", "date": "po_date", "total": "po_total", "po_value": "po_total",
    "total_incl_gst": "po_total", "po_amount": "po_total", "gst": "gst_rate", "gst_percent": "gst_rate",
    "tax_rate": "gst_rate", "item": "item_description", "line_description": "item_description",
    "hsn": "hsn_sac", "sac": "hsn_sac", "qty": "quantity", "uom": "unit", "price": "unit_price", "rate": "unit_price",
}


class ImportError_(Exception):
    def __init__(self, status: int, code: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.data = status, code, data


def _key(header) -> str:
    k = re.sub(r"[^a-z0-9]+", "_", str(header or "").strip().lower()).strip("_")
    return ALIASES.get(k, k)


def read_rows(data: bytes, file_name: str) -> list[dict]:
    """Rows as {column: text}, with the spreadsheet row number. Blank rows are dropped."""
    if len(data) > MAX_BYTES:
        raise ImportError_(413, "FILE_TOO_LARGE", "The spreadsheet is larger than 2 MB.")
    name = (file_name or "").lower()
    if data[:2] == b"PK" or name.endswith((".xlsx", ".xlsm")):
        table = _xlsx(data)
    elif name.endswith((".csv", ".txt")) or not name:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252")
        table = list(csv.reader(io.StringIO(text)))
    else:
        raise ImportError_(415, "UNSUPPORTED_FILE", "Upload a .csv or .xlsx file.")
    header_at = next((i for i, r in enumerate(table) if any(str(c or "").strip() for c in r)), None)
    if header_at is None:
        raise ImportError_(422, "EMPTY_FILE", "The spreadsheet has no rows.")
    header = [_key(h) for h in table[header_at]]
    missing = [c for c in ("po_number", "po_date", "po_total") if c not in header]
    if not ("vendor_gstin" in header or "vendor_code" in header):
        missing.append("vendor_gstin or vendor_code")
    if missing:
        raise ImportError_(422, "MISSING_COLUMNS", f"The header row is missing: {', '.join(missing)}.",
                           {"expected": COLUMNS, "found": header})
    rows = []
    for offset, raw in enumerate(table[header_at + 1:], start=header_at + 2):
        cells = {h: raw[i] if i < len(raw) else None for i, h in enumerate(header) if h}
        if not any(str(v or "").strip() for v in cells.values()):
            continue
        rows.append({"_row": offset, **cells})
    if len(rows) > MAX_ROWS:
        raise ImportError_(413, "TOO_MANY_ROWS", f"The spreadsheet has more than {MAX_ROWS} rows.")
    if not rows:
        raise ImportError_(422, "EMPTY_FILE", "The spreadsheet has a header row but no data rows.")
    return rows


def _xlsx(data: bytes) -> list[list]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ImportError_(415, "UNREADABLE_FILE", "The Excel file could not be opened.") from exc
    try:
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()


# ---------------------------------------------------------------- cell parsing
def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _paise(v) -> int | None:
    s = re.sub(r"(?i)(rs\.?|inr|₹|,|\s)", "", _text(v))
    if not s:
        return None
    try:
        return int((Decimal(s) * 100).quantize(Decimal("1")))
    except InvalidOperation:
        raise ValueError(f"\"{_text(v)}\" is not an amount")


def _decimal(v, what: str) -> Decimal | None:
    s = _text(v).replace(",", "").rstrip("%")
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(f"\"{_text(v)}\" is not a valid {what}")


def _date(v) -> str:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = _text(v)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"\"{s}\" is not a date (use YYYY-MM-DD or DD-MM-YYYY)")


# ---------------------------------------------------------------- planning
@dataclass
class PlannedPo:
    po_number: str
    rows: list[int]
    vendor: dict
    po_date: str
    description: str
    gst_rate_bp: int
    total_paise: int
    taxable_paise: int
    status: str
    lines: list[dict]
    existing: dict | None = None
    changes: list[str] = field(default_factory=list)

    @property
    def action(self) -> str:
        return "CREATE" if self.existing is None else ("UPDATE" if self.changes else "UNCHANGED")

    def as_dict(self) -> dict:
        return {"po_number": self.po_number, "action": self.action, "rows": self.rows,
                "vendor_code": self.vendor["vendor_code"], "vendor_name": self.vendor["legal_name"],
                "po_date": self.po_date, "description": self.description, "gst_rate": self.gst_rate_bp / 100,
                "total_paise": self.total_paise, "status": self.status, "line_count": len(self.lines),
                "changes": self.changes,
                "billed_paise": self.existing["billed_paise"] if self.existing else 0}


def plan(conn, rows: list[dict]) -> dict:
    vendors = reference.vendors(conn)
    by_gstin = {v["gstin"]: v for v in vendors}
    by_code = {v["vendor_code"].upper(): v for v in vendors}
    existing = {p["po_number"]: p for p in reference.purchase_orders(conn)}
    errors, warnings, groups = [], [], {}

    for r in rows:
        number = _text(r.get("po_number")).upper()
        if not number:
            errors.append({"row": r["_row"], "po_number": None, "message": "PO number is empty."})
            continue
        groups.setdefault(number, []).append(r)

    planned: list[PlannedPo] = []
    for number, group in groups.items():
        row_nos = [r["_row"] for r in group]
        err = lambda msg, row=None: errors.append({"row": row or row_nos[0], "po_number": number, "message": msg})
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9/_.-]{1,39}", number):
            err("PO number may use letters, digits and / _ . - only (2 to 40 characters).")
            continue

        def header(col, parse=None):             # the one value a header column takes across the PO's rows
            raw = [r.get(col) for r in group if _text(r.get(col))]
            if not raw:
                return ""
            parsed = {(parse(v) if parse else _text(v)) for v in raw}
            if len(parsed) > 1:
                shown = sorted({_text(v) for v in raw})
                raise ValueError(f"the rows of this PO disagree on {col}: {', '.join(shown)}")
            return raw[0] if parse else parsed.pop()

        try:
            gstin, code = header("vendor_gstin").replace(" ", "").upper(), header("vendor_code").upper()
            vendor = by_gstin.get(gstin) if gstin else by_code.get(code)
            if vendor is None:
                raise ValueError(f"vendor {gstin or code or '(blank)'} is not on the approved vendor list; add it first")
            if gstin and code and by_code.get(code) is not vendor:
                raise ValueError(f"vendor_code {code} does not belong to GSTIN {gstin}")
            po_date = _date(header("po_date", _date))
            if date.fromisoformat(po_date) > settings.today():
                raise ValueError(f"PO date {po_date} is in the future")
            total = _paise(header("po_total", _paise))
            if not total or total <= 0:
                raise ValueError("po_total must be a positive amount, including GST")
            rate = _decimal(header("gst_rate", lambda v: _decimal(v, "GST rate")), "GST rate")
            rate = Decimal(18) if rate is None else rate
            if float(rate) not in settings.GST_SLABS:
                raise ValueError(f"GST rate {rate}% is not a configured slab ({', '.join(f'{s:g}' for s in settings.GST_SLABS)})")
            status = (header("status") or "OPEN").upper()
            if status not in STATUSES:
                raise ValueError(f"status must be one of {', '.join(STATUSES)}")
            lines = []
            for r in group:
                desc = _text(r.get("item_description"))
                qty, price = _decimal(r.get("quantity"), "quantity"), _paise(r.get("unit_price"))
                if not desc and qty is None and price is None:
                    continue
                if not desc:
                    raise ValueError(f"row {r['_row']}: a line needs item_description")
                if (qty is None) != (price is None) or (qty is not None and (qty <= 0 or price <= 0)):
                    raise ValueError(f"row {r['_row']}: give both a positive quantity and unit_price, or neither")
                lines.append({"description": desc, "hsn_sac": _text(r.get("hsn_sac")) or None,
                              "quantity": None if qty is None else (int(qty) if qty == qty.to_integral_value() else float(qty)), "unit": _text(r.get("unit")) or None,
                              "unit_price_paise": price})
        except ValueError as exc:
            msg = str(exc)
            err(msg[0].upper() + msg[1:] + ("" if msg.endswith(".") else "."))
            continue

        rate_bp = int(rate * 100)
        priced = [ln for ln in lines if ln["unit_price_paise"] is not None]
        if priced and len(priced) == len(lines):
            taxable = sum(int(Decimal(str(ln["quantity"])) * ln["unit_price_paise"]) for ln in lines)
            expected = taxable + int((Decimal(taxable) * rate / 100).quantize(Decimal("1")))
            if abs(expected - total) > settings.EPS_PAISE * len(lines):
                err(f"Lines add up to {inr(expected)} including {rate:g}% GST, but po_total is {inr(total)}.")
                continue
        else:
            taxable = int((Decimal(total) * 100 / (100 + rate)).quantize(Decimal("1")))
        description = header("description") or (lines[0]["description"] if lines else "")
        if not description:
            err("Give a description, or at least one item_description.")
            continue

        p = PlannedPo(number, row_nos, vendor, po_date, description[:200], rate_bp, total, taxable, status, lines,
                      existing.get(number))
        if p.existing:
            old = p.existing
            if old["vendor_id"] != vendor["id"]:
                err(f"{number} already exists for {old['vendor_code']} {old['vendor_name']}; a PO cannot move to another vendor.")
                continue
            if total < old["billed_paise"]:
                err(f"po_total {inr(total)} is below the {inr(old['billed_paise'])} already approved against {number}.")
                continue
            p.changes = [label for label, a, b in (
                ("date", old["po_date"], po_date), ("description", old["description"], p.description),
                ("GST rate", old["gst_rate_bp"], rate_bp), ("total", old["total_paise"], total),
                ("status", old["status"], status),
                ("lines", _lines_key(old["line_items"]), _lines_key(lines) if lines else _lines_key(old["line_items"])),
            ) if a != b]
            if not lines:
                p.lines = old["line_items"]          # a header-only row keeps the lines already on record
            if old["status"] == "OPEN" and status != "OPEN" and old["remaining_paise"] > 0:
                warnings.append({"row": row_nos[0], "po_number": number,
                                 "message": f"{number} is being {status.lower()} with {inr(old['remaining_paise'])} unbilled."})
        if vendor["status"] == "BLOCKED":
            warnings.append({"row": row_nos[0], "po_number": number,
                             "message": f"{vendor['legal_name']} is blocked; invoices against {number} will be held."})
        planned.append(p)

    counts = {a: sum(1 for p in planned if p.action == a) for a in ("CREATE", "UPDATE", "UNCHANGED")}
    return {"rows": len(rows), "pos": [p.as_dict() for p in planned], "counts": counts,
            "errors": sorted(errors, key=lambda e: e["row"]), "warnings": warnings, "ok": not errors,
            "_planned": planned}


def _lines_key(lines: list[dict]) -> str:
    norm = lambda k, v: float(v) if k == "quantity" and v is not None else v
    return json.dumps([{k: norm(k, ln.get(k)) for k in ("description", "hsn_sac", "quantity", "unit", "unit_price_paise")}
                       for ln in lines], sort_keys=True)


def public(p: dict) -> dict:
    return {k: v for k, v in p.items() if not k.startswith("_")}


def run(conn, data: bytes, file_name: str, *, dry_run: bool, imported_by: str = "", note: str = "") -> dict:
    rows = read_rows(data, file_name)
    if dry_run:
        return public(plan(conn, rows)) | {"applied": False}
    actor = _text(imported_by)
    if len(actor) < 2:
        raise ImportError_(422, "ACTOR_REQUIRED", "Enter your name; the import is recorded against a person.")
    with db.write_tx(conn):                      # re-planned under the write lock, so the preview cannot go stale
        result = plan(conn, rows)
        if not result["ok"]:
            raise ImportError_(422, "IMPORT_HAS_ERRORS", f"{len(result['errors'])} problem(s) in the spreadsheet. Nothing was imported.",
                               public(result))
        changed = [p for p in result["_planned"] if p.action != "UNCHANGED"]
        for p in changed:
            values = (p.po_date, p.description, json.dumps(p.lines), p.taxable_paise, p.gst_rate_bp, p.total_paise, p.status)
            if p.existing is None:
                conn.execute("INSERT INTO purchase_orders (po_number, vendor_id, po_date, description, line_items_json,"
                             " taxable_paise, gst_rate_bp, total_paise, status) VALUES (?,?,?,?,?,?,?,?,?)",
                             (p.po_number, p.vendor["id"], *values))
            else:
                conn.execute("UPDATE purchase_orders SET po_date=?, description=?, line_items_json=?, taxable_paise=?,"
                             " gst_rate_bp=?, total_paise=?, status=? WHERE id = ?", (*values, p.existing["id"]))
        audit.append(conn, None, "HUMAN", actor, "PO_IMPORTED", note=_text(note) or None,
                     payload={"file_name": file_name, "sha256": hashlib.sha256(data).hexdigest(), "rows": result["rows"],
                              "created": [p.po_number for p in changed if p.existing is None],
                              "updated": {p.po_number: p.changes for p in changed if p.existing is not None}})
    return public(result) | {"applied": True}


def export_csv(conn) -> str:
    """Every PO in the import format: one row per line. Edit it and import it back."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    vendors = {v["id"]: v for v in reference.vendors(conn)}
    rupees = lambda p: "" if p is None else (f"{p // 100}" if p % 100 == 0 else f"{p / 100:.2f}")
    for po in reference.purchase_orders(conn):
        v = vendors[po["vendor_id"]]
        head = [po["po_number"], v["gstin"], v["vendor_code"], po["po_date"], rupees(po["total_paise"]),
                po["description"], f"{po['gst_rate_bp'] / 100:g}", po["status"]]
        for ln in po["line_items"] or [{}]:
            qty = ln.get("quantity")
            w.writerow(head + [ln.get("description", ""), ln.get("hsn_sac") or "",
                               "" if qty is None else f"{qty:g}", ln.get("unit") or "", rupees(ln.get("unit_price_paise"))])
    return out.getvalue()
