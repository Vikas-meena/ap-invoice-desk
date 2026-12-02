"""The schema gate: nothing a reader returns reaches a rule until it parses as InvoiceExtraction."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

Money = Annotated[Decimal, Field(ge=0, le=Decimal("100000000"))]      # up to 10 crore


def _to_number(v):
    """Models sometimes return "Rs. 1,48,090.00" or "18%". Take the number; anything else becomes null."""
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:\.\d+)?", v.replace(",", "").replace(" ", ""))
        return m.group(0) if m else None
    return v


class Clarity(str, Enum):
    CLEAR = "clear"
    UNCLEAR = "unclear"
    ABSENT = "absent"


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, coerce_numbers_to_str=True)
    description: str = Field(min_length=1, max_length=300)
    hsn_sac: str | None = None
    quantity: Decimal | None = Field(default=None, ge=0)
    unit: str | None = None
    unit_price: Money | None = None
    amount: Money

    @field_validator("quantity", "unit_price", "amount", mode="before")
    @classmethod
    def _number(cls, v):
        return _to_number(v)


class InvoiceExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    vendor_name: str | None = None
    vendor_gstin: str | None = None
    buyer_gstin: str | None = None
    invoice_number: str | None = Field(default=None, max_length=40)
    invoice_date: date | None = None
    po_number: str | None = Field(default=None, max_length=40)
    line_items: list[LineItem] = Field(default_factory=list, max_length=50)
    amounts_tax_inclusive: bool = False
    taxable_subtotal: Money | None = None
    cgst: Money | None = None
    sgst: Money | None = None
    igst: Money | None = None
    gst_rate_percent: Decimal | None = Field(default=None, ge=0, le=100)
    round_off: Decimal | None = Field(default=None, ge=-1, le=1)
    grand_total: Money | None = None
    clarity: dict[str, Clarity] = Field(default_factory=dict)
    evidence: dict[str, str] = Field(default_factory=dict)

    @field_validator("taxable_subtotal", "cgst", "sgst", "igst", "grand_total", "round_off", "gst_rate_percent",
                     mode="before")
    @classmethod
    def _number(cls, v):                     # models sometimes return "Rs. 1,48,090.00" or "18%"
        return _to_number(v)

    @field_validator("invoice_date", mode="before")
    @classmethod
    def _empty_date(cls, v):
        return v if not isinstance(v, str) or v.strip() else None

    @field_validator("clarity", "evidence", mode="before")
    @classmethod
    def _drop_nulls(cls, v):
        return {k: x for k, x in v.items() if x is not None} if isinstance(v, dict) else {}

    @field_validator("vendor_gstin", "buyer_gstin", mode="before")
    @classmethod
    def _gstin(cls, v):                      # format is judged in stage 4; here we only normalise
        return re.sub(r"\s+", "", v).upper() if isinstance(v, str) and v.strip() else None

    @field_validator("invoice_number", "po_number", "vendor_name", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        return v if isinstance(v, str) and v.strip() else None


# Fields that carry a confidence score and are shown on the Invoice Detail screen, in display order.
SCORED_FIELDS = ("vendor_name", "vendor_gstin", "invoice_number", "invoice_date", "po_number",
                 "taxable_subtotal", "cgst", "sgst", "igst", "grand_total")
CRITICAL_FIELDS = ("vendor_gstin", "invoice_number", "grand_total", "po_number")
