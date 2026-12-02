"""Stage 5: match the invoice's vendor to the approved vendor master."""
from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from .gst import validate_gstin
from .model import Check
from .reasons import make

SUFFIXES = re.compile(r"\b(private|pvt|limited|ltd|llp|inc|co|company|and)\b\.?", re.I)


def normalise_name(name: str) -> str:
    s = SUFFIXES.sub(" ", name.lower().replace("&", " "))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def name_similarity(a: str, b: str) -> float:
    return fuzz.token_set_ratio(normalise_name(a), normalise_name(b))


@dataclass(frozen=True)
class VendorMatch:
    vendor: dict | None          # resolved vendor row, or None
    check: Check


def match_vendor(name: str | None, gstin: str | None, vendors: list[dict]) -> VendorMatch:
    gst_ok, _ = validate_gstin(gstin)
    by_gstin = next((v for v in vendors if gst_ok and v["gstin"] == gstin), None)
    scored = sorted(((name_similarity(name, v["legal_name"]), v) for v in vendors), key=lambda x: -x[0]) if name else []

    def result(vendor, code, status, effect, /, **p):
        if vendor is not None and vendor["status"] == "BLOCKED":
            return VendorMatch(vendor, make("S5", "VENDOR_BLOCKED", "FAIL", "HOLD", vendor=vendor["legal_name"]))
        return VendorMatch(vendor, make("S5", code, status, effect, **p))

    if by_gstin:
        sim = name_similarity(name, by_gstin["legal_name"]) if name else None
        p = dict(gstin=gstin, vendor=by_gstin["legal_name"], name=name or "")
        if sim is None or sim >= 90:
            return result(by_gstin, "VENDOR_MATCHED", "PASS", "NONE", **p)
        if sim >= 70:
            return result(by_gstin, "VENDOR_NAME_VARIANT", "WARN", "NONE", **p)
        return result(by_gstin, "VENDOR_NAME_MISMATCH", "FAIL", "HOLD", **p)

    strong = [v for s, v in scored if s >= 90]
    if gst_ok:                                   # well-formed GSTIN that is not in the master
        if strong:
            return result(None, "VENDOR_GSTIN_MISMATCH", "FAIL", "HOLD", gstin=gstin, vendor=strong[0]["legal_name"])
        return result(None, "VENDOR_NOT_APPROVED", "FAIL", "HOLD", gstin=gstin)
    if len(strong) == 1:                         # no usable GSTIN, one clear name match
        return result(strong[0], "VENDOR_MATCHED_BY_NAME", "WARN", "NONE", vendor=strong[0]["legal_name"])
    return result(None, "VENDOR_NOT_IDENTIFIED", "FAIL", "HOLD")
