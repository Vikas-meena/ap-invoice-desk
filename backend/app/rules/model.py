"""Plain data the rules work on. No file, network or model access anywhere under rules/."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Line:
    description: str
    amount: int                          # paise
    hsn_sac: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: int | None = None        # paise


@dataclass(frozen=True)
class Invoice:
    """The extracted invoice, normalised: money in paise, date as a date."""
    vendor_name: str | None = None
    vendor_gstin: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    po_number: str | None = None
    inclusive: bool = False              # line prices include GST
    taxable: int | None = None
    cgst: int | None = None
    sgst: int | None = None
    igst: int | None = None
    round_off: int | None = None
    total: int | None = None
    rate_percent: Decimal | None = None
    lines: tuple[Line, ...] = ()

    @property
    def tax(self) -> int:
        return (self.cgst or 0) + (self.sgst or 0) + (self.igst or 0)


@dataclass(frozen=True)
class Check:
    """One sub-check. A stage reports all of its checks and takes the worst as its own result."""
    id: str
    code: str
    status: str                          # PASS | WARN | FAIL | SKIP
    effect: str                          # NONE | HOLD | REJECT
    message: str
    data: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"id": self.id, "code": self.code, "status": self.status, "effect": self.effect,
                "message": self.message, **({"data": self.data} if self.data else {})}


SEVERITY = {"NONE": 0, "HOLD": 1, "REJECT": 2}
STATUS_RANK = {"SKIP": 0, "PASS": 1, "WARN": 2, "FAIL": 3}


def worst(checks: list[Check]) -> Check | None:
    """Highest effect first, then highest status. None when the list is empty."""
    if not checks:
        return None
    return max(checks, key=lambda c: (SEVERITY[c.effect], STATUS_RANK[c.status]))
