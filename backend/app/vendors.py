"""Vendor master maintenance: add an approved vendor by hand, block or unblock one.

Changing the vendor master is a control point in accounts payable (a fake vendor is the classic AP fraud), so:
- the GSTIN must pass format, state and checksum checks, and the state code is taken from it, never typed;
- one GSTIN can belong to one vendor only;
- a name that is nearly identical to an existing vendor needs an explicit confirmation;
- the person making the change is named and every change goes into the hash-chained audit trail.
"""
from __future__ import annotations

import re

from . import db
from .gstin import validate as validate_gstin
from .repo import audit, reference
from .rules.vendor_match import name_similarity, normalise_name

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SIMILAR_NAME = 90                      # same threshold the vendor check uses for a strong name match

GSTIN_WHY = {
    "GSTIN_MISSING": "Enter the vendor's GSTIN.",
    "GSTIN_FORMAT_INVALID": "A GSTIN is 15 characters: 2 digits, 10-character PAN, entity number, Z, check character.",
    "GSTIN_STATE_INVALID": "The first two digits of the GSTIN are not a valid state code.",
    "GSTIN_CHECKSUM_INVALID": "The last character of the GSTIN does not match its checksum. Check for a typo.",
}


class VendorError(Exception):
    def __init__(self, status: int, code: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.data = status, code, data


def _clean(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def add(conn, *, legal_name, gstin, contact_email, payment_terms_days=30, added_by, note="",
        confirm_similar_name: bool = False) -> dict:
    name = _clean(legal_name)
    gstin = re.sub(r"\s+", "", str(gstin or "")).upper()
    email = _clean(contact_email).lower()
    actor = _clean(added_by)
    note = _clean(note)

    if len(actor) < 2:
        raise VendorError(422, "ACTOR_REQUIRED", "Enter your name; every change to the vendor master is recorded against a person.")
    if not 3 <= len(name) <= 120 or not normalise_name(name):
        raise VendorError(422, "NAME_INVALID", "Enter the vendor's legal name as it appears on its GST registration (3 to 120 characters).")
    ok, why = validate_gstin(gstin)
    if not ok:
        raise VendorError(422, why, GSTIN_WHY[why])
    if not EMAIL_RE.match(email):
        raise VendorError(422, "EMAIL_INVALID", "Enter a valid accounts contact email; rejection emails are drafted to it.")
    try:
        terms = int(payment_terms_days)
    except (TypeError, ValueError):
        terms = -1
    if isinstance(payment_terms_days, bool) or not 0 <= terms <= 180:
        raise VendorError(422, "TERMS_INVALID", "Payment terms must be a whole number of days between 0 and 180.")

    with db.write_tx(conn):
        existing = reference.vendors(conn)
        same = next((v for v in existing if v["gstin"] == gstin), None)
        if same:
            raise VendorError(409, "GSTIN_EXISTS", f"GSTIN {gstin} already belongs to {same['vendor_code']} {same['legal_name']}.",
                              {"vendor_id": same["id"], "vendor_code": same["vendor_code"]})
        similar = [{"vendor_code": v["vendor_code"], "legal_name": v["legal_name"], "gstin": v["gstin"]}
                   for v in existing if name_similarity(name, v["legal_name"]) >= SIMILAR_NAME]
        if similar and not confirm_similar_name:
            raise VendorError(409, "SIMILAR_VENDOR_NAME",
                              f"{similar[0]['legal_name']} ({similar[0]['vendor_code']}) has an almost identical name. "
                              "Confirm this is a different registration (for example, the same company in another state).",
                              {"similar": similar})
        same_pan = [v["vendor_code"] for v in existing if v["gstin"][2:12] == gstin[2:12]]
        code = reference.next_vendor_code(conn)
        vendor_id = reference.insert_vendor(conn, code=code, legal_name=name, name_norm=normalise_name(name),
                                            gstin=gstin, state_code=gstin[:2], contact_email=email, terms=terms)
        audit.append(conn, None, "HUMAN", actor, "VENDOR_ADDED", to_status="ACTIVE", note=note or None,
                     payload={"vendor_id": vendor_id, "vendor_code": code, "legal_name": name, "gstin": gstin,
                              "contact_email": email, "payment_terms_days": terms,
                              "similar_name_confirmed": bool(similar), "same_pan_as": same_pan})
        held = reference.held_runs_for_gstin(conn, gstin)
    return {"vendor": reference.vendor(conn, vendor_id), "same_pan_as": same_pan, "held_invoices_with_gstin": held}


def set_status(conn, vendor_id: int, *, status, changed_by, note) -> dict:
    status = _clean(status).upper()
    actor, note = _clean(changed_by), _clean(note)
    if status not in ("ACTIVE", "BLOCKED"):
        raise VendorError(422, "STATUS_INVALID", "Status must be ACTIVE or BLOCKED.")
    if len(actor) < 2:
        raise VendorError(422, "ACTOR_REQUIRED", "Enter your name; every change to the vendor master is recorded against a person.")
    if len(note) < 3:
        raise VendorError(422, "NOTE_REQUIRED", "Say why the vendor is being blocked or unblocked.")
    with db.write_tx(conn):
        v = reference.vendor(conn, vendor_id)
        if v is None:
            raise VendorError(404, "VENDOR_NOT_FOUND", "That vendor does not exist.")
        if v["status"] == status:
            raise VendorError(409, "NO_CHANGE", f"{v['legal_name']} is already {status.lower()}.")
        conn.execute("UPDATE vendors SET status = ? WHERE id = ?", (status, vendor_id))
        audit.append(conn, None, "HUMAN", actor, "VENDOR_BLOCKED" if status == "BLOCKED" else "VENDOR_UNBLOCKED",
                     from_status=v["status"], to_status=status, note=note,
                     payload={"vendor_id": vendor_id, "vendor_code": v["vendor_code"], "legal_name": v["legal_name"]})
    return {"vendor": reference.vendor(conn, vendor_id)}
