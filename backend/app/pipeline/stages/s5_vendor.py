"""Stage 5: is the vendor on the approved list, and does its tax identity match?"""
from __future__ import annotations

from ...repo import reference, runs
from ...rules.vendor_match import match_vendor
from ..context import RunContext, StageResult, from_checks


def run(ctx: RunContext) -> StageResult:
    inv = ctx.invoice
    m = match_vendor(inv.vendor_name, inv.vendor_gstin, reference.vendors(ctx.conn))
    ctx.vendor = m.vendor
    if m.vendor:
        runs.update(ctx.conn, ctx.run_id, vendor_id=m.vendor["id"])
    details = {"vendor_code": m.vendor["vendor_code"] if m.vendor else None,
               "name_on_invoice": inv.vendor_name, "gstin_on_invoice": inv.vendor_gstin}
    result = from_checks(5, [m.check], m.check.code, details)
    if m.check.status == "PASS":
        result.message = m.check.message
    return result
