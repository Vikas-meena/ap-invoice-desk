# Assumptions

Recorded so each can be cited in the interview. "Effect if wrong" says how much would change.

| # | Assumption | Effect if it is wrong |
|---|---|---|
| A1 | The company is in India; amounts are in INR and tax is GST | The validation stage changes; the pipeline shape does not |
| A2 | The buyer has one GSTIN, in Karnataka (state 29) | Place of supply would have to come from the PO or the invoice |
| A3 | One invoice per PDF, up to 3 pages and 10 MB | Multi-invoice PDFs would need a splitting stage before Stage 2 |
| A4 | An invoice refers to at most one PO | Multi-PO invoices would need line-level allocation |
| A5 | PO values are GST-inclusive and are compared with the invoice grand total | If POs are tax-exclusive, compare taxable values instead |
| A6 | Invoice numbers are unique per vendor, not globally | None: this is the stricter, more realistic reading |
| A7 | Only approved invoices consume PO balance; held invoices reserve nothing | Two held invoices could both be approved past the balance; review re-checks |
| A8 | The tolerance percentage is measured against the PO's remaining balance | One-line change to use the PO value instead |
| A9 | Tolerance applies to overage only; billing less than the balance is part-billing | Under-billing a final invoice would need a "close PO short" rule |
| A10 | An inferred PO always needs human confirmation | A higher threshold could allow auto-approval later, with review data as evidence |
| A11 | Vendor emails are drafted, never sent | Sending needs an approved sender identity and a human approval step |
| A12 | No login is needed for the case study; the reviewer types a name | Roles and approval limits are on the roadmap |
| A13 | All synthetic POs use 18% GST | The arithmetic is rate-independent; only the test data is uniform |
| A14 | A missing critical field is a REJECT only when the read is trusted (text layer, or the vision model reports it absent); otherwise HOLD | Vendors could be blamed for our misread |
| A15 | Rejected invoices are excluded from duplicate comparison | A corrected resubmission would be wrongly flagged |
| A16 | Edit distance on the invoice number counts as a duplicate signal only together with the same amount | Consecutive invoice numbers would all be flagged |
| A17 | The reading model is a setting: Gemini by default, open-source Qwen on Groq as the second option; the rules never depend on which one read the invoice | Changing provider would change decisions |
| A18 | Only synthetic invoices are sent to the free model tier; real invoices would need a paid tier with a no-training data policy | Supplier data could be retained by the provider |
| A19 | Changing the vendor master is privileged: it needs the admin token and a named person, and is audited | Real roles (maker-checker on vendor onboarding) would replace the shared token |
| A20 | On Vercel the database lives in the function's temporary disk and is reseeded on a cold start | A hosted database is needed before any real data is kept |
| A21 | A PO import updates POs in place and never deletes; closing or cancelling is done through the status column | A full replace would need a rule for POs that already have invoices |
| A22 | A re-check creates a new run; the held run is kept, marked superseded, and leaves the review queue | Re-deciding in place would rewrite the system's first decision, which the schema forbids |
