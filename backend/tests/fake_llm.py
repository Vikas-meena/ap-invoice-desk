"""A stand-in for the model API (the OpenAI-compatible chat endpoint Gemini and Groq both offer). Tests script its answers; it records every request it receives."""
from __future__ import annotations

import json

import httpx

from app.seed import dataset


def model_json(sample_id: str, **overrides) -> dict:
    """What a correct reader returns for a sample invoice, built from the dataset (not from a real model)."""
    inv = next(i for i in dataset.INVOICES + dataset.SEED_INVOICES if i["id"] == sample_id)
    t, v = dataset.totals(inv), dataset.vendor(inv["vendor"])
    inclusive = bool(inv.get("inclusive"))
    factor = (100 + dataset.GST_RATE) if inclusive else 100
    data = {
        "vendor_name": v["name"], "vendor_gstin": v["gstin"], "buyer_gstin": dataset.BUYER["gstin"],
        "invoice_number": inv["number"], "invoice_date": inv["date"], "po_number": inv["po"],
        "line_items": [{"description": d, "hsn_sac": h, "quantity": q, "unit": u, "unit_price": p * factor / 100,
                        "amount": p * factor * q / 100} for d, h, q, u, p in inv["lines"]],
        "amounts_tax_inclusive": inclusive, "taxable_subtotal": t["taxable"],
        "cgst": t["cgst"] or None, "sgst": t["sgst"] or None, "igst": t["igst"] or None,
        "gst_rate_percent": dataset.GST_RATE, "round_off": None, "grand_total": t["total"],
        "clarity": {"vendor_gstin": "clear", "invoice_number": "clear" if inv["number"] else "absent",
                    "grand_total": "clear", "po_number": "clear" if inv["po"] else "absent"},
        "evidence": {"vendor_gstin": v["gstin"], "grand_total": str(t["total"])},
    }
    data.update(overrides)
    return data


class FakeLLM:
    def __init__(self):
        self.script: list = []            # each item: dict/str (200 answer), httpx.Response, or an Exception
        self.calls: list[dict] = []

    def answer(self, *items) -> "FakeLLM":
        self.script.extend(items)
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append({"url": str(request.url), "auth": request.headers.get("authorization"),
                           "json": json.loads(request.content) if request.content else None})
        if not self.script:
            raise AssertionError("the fake model received a request it had no scripted answer for")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, httpx.Response):
            return item
        content = item if isinstance(item, str) else json.dumps(item)
        return httpx.Response(200, json={"model": self.calls[-1]["json"]["model"], "usage": {"total_tokens": 1234},
                                         "choices": [{"finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": content}}]})
