"""Vendor emails are drafted from templates by the rule engine. They are never sent automatically."""
from __future__ import annotations

TEMPLATES = {
    "MISSING_CRITICAL_FIELD": (
        "Invoice from {vendor_name} dated {invoice_date}: please resubmit",
        "Dear {vendor_name} Accounts Team,\n\n"
        "Thank you for your invoice dated {invoice_date} for {total}{po_clause}.\n\n"
        "We are unable to process it because the following required detail is missing:\n"
        "{missing_list}\n\n"
        "Please send a corrected tax invoice that shows this detail. No other change is needed, "
        "and we will process it as soon as it arrives.\n\n"
        "Regards,\nAccounts Payable\n{buyer_name}"),
    "EXACT_DUPLICATE": (
        "Invoice {invoice_number}: already received",
        "Dear {vendor_name} Accounts Team,\n\n"
        "We received invoice {invoice_number} for {total} again on {today}. This invoice was "
        "already received earlier and is {first_status}.\n\n"
        "No action is needed from you. If this was meant to be a different invoice, please send "
        "it with its own invoice number.\n\n"
        "Regards,\nAccounts Payable\n{buyer_name}"),
    "HUMAN_REJECTED": (
        "Invoice {invoice_number}: returned",
        "Dear {vendor_name} Accounts Team,\n\n"
        "We are returning invoice {invoice_number} dated {invoice_date} for {total}.\n\n"
        "Reason: {review_note}\n\n"
        "Please reply to this email if you have any questions.\n\n"
        "Regards,\nAccounts Payable\n{buyer_name}"),
}

FIELD_LABELS = {"invoice_number": "Invoice number", "grand_total": "Grand total (amount payable)"}


def draft(template: str, *, to: str | None, vendor_name: str | None, invoice_number: str | None,
          invoice_date: str | None, total: str | None, po_number: str | None, buyer_name: str, today: str,
          missing_fields: list[str] | None = None, first_status: str | None = None,
          review_note: str | None = None) -> dict:
    subject, body = TEMPLATES[template]
    fields = {
        "vendor_name": vendor_name or "Vendor",
        "invoice_number": invoice_number or "(no number)",
        "invoice_date": invoice_date or "(date not shown)",
        "total": total or "the amount shown",
        "po_clause": f" against {po_number}" if po_number else "",
        "missing_list": "\n".join(f"  - {FIELD_LABELS.get(f, f)}" for f in (missing_fields or [])),
        "first_status": (first_status or "on record").lower(),
        "review_note": review_note or "",
        "buyer_name": buyer_name,
        "today": today,
    }
    return {"to": to or "", "subject": subject.format(**fields), "body": body.format(**fields),
            "template": template}
