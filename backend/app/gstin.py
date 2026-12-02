"""GSTIN format, checksum and OCR repair. Pure functions shared by the reader and the rules."""
from __future__ import annotations

import re

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
VALID_STATES = {f"{n:02d}" for n in range(1, 39)} | {"97", "99"}

# OCR look-alikes, applied only where the GSTIN layout says the character type is wrong.
TO_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"}
TO_LETTER = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"}
LAYOUT = "DDLLLLLDDDDLAZA"            # D digit, L letter, A either, Z the literal Z
CANDIDATE = re.compile(r"(?<![A-Z0-9])([0-9OISBZDQLG]{2}(?: ?[A-Z0-9]){13})(?![A-Z0-9])")


def check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        p = ALPHABET.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return ALPHABET[(36 - total % 36) % 36]


def validate(gstin: str | None) -> tuple[bool, str]:
    if not gstin:
        return False, "GSTIN_MISSING"
    if not GSTIN_RE.match(gstin):
        return False, "GSTIN_FORMAT_INVALID"
    if gstin[:2] not in VALID_STATES:
        return False, "GSTIN_STATE_INVALID"
    if check_char(gstin[:14]) != gstin[14]:
        return False, "GSTIN_CHECKSUM_INVALID"
    return True, "GSTIN_OK"


def repair(raw: str) -> str | None:
    """Fix OCR look-alikes in a GSTIN. Returns a value only when exactly one repair has a valid checksum."""
    s = re.sub(r"\s+", "", raw).upper()
    if len(s) != 15:
        return None
    if validate(s)[0]:
        return s
    fixed = []
    for ch, kind in zip(s, LAYOUT):
        if kind == "D" and not ch.isdigit():
            ch = TO_DIGIT.get(ch)
        elif kind == "L" and not ch.isalpha():
            ch = TO_LETTER.get(ch)
        elif kind == "Z" and ch != "Z":
            ch = "Z" if ch == "2" else None
        if ch is None:
            return None
        fixed.append(ch)
    options = {"".join(fixed)}
    for pos in (12, 14):                       # positions that may be a letter or a digit: try both readings
        for cand in list(options):
            swap = TO_DIGIT.get(cand[pos]) or TO_LETTER.get(cand[pos])
            if swap:
                options.add(cand[:pos] + swap + cand[pos + 1:])
    valid = [c for c in options if validate(c)[0]]
    return valid[0] if len(valid) == 1 else None


def repair_in_text(text: str) -> str:
    """Repair GSTINs on lines that mention GST. Other lines are left alone."""
    out = []
    for line in text.split("\n"):
        if re.search(r"GST", line, re.I):
            for m in CANDIDATE.finditer(line.upper()):
                raw = line[m.start(1):m.end(1)]
                good = repair(raw)
                if good and good != raw:
                    line = line.replace(raw, good)
        out.append(line)
    return "\n".join(out)
