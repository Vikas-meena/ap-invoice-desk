# Demo runbook

Exact click order for the 5-minute video and for the live interview demo.
Public URL: https://ap-invoice-desk.onrender.com

## Before recording

1. Open the public URL at least 5 minutes early. A sleeping service takes about a minute to wake.
2. Check the top-right line reads "Invoices are read by gemini-3.5-flash-lite, checked by fixed rules".
3. Go to **POs, vendors and rules**, press **Reset demo data**, and enter the admin token. The desk now holds
   only the two seeded invoices (H-01, H-02).
4. Go back to **Process an invoice**. Set the browser zoom so all nine checks fit without scrolling.
5. Start `make dev` on the laptop in a second terminal as the standby (http://localhost:8000, admin token `demo`).
6. Close other tabs and silence notifications.

Each run through the model uses one of the day's free Gemini requests. Rehearse on the laptop with
`EXTRACTION_MODE=fallback make dev` (no model calls, same decisions) and keep the model for the recording.

## The 5-minute video

| Time | Do | Say |
|---|---|---|
| 0:00 to 0:25 | **Process an invoice** screen, nothing running | The problem in one sentence. Then the principle: AI reads the invoice, fixed rules make the decision |
| 0:25 to 1:10 | Click **S-01**. When the stamp lands, click **Open the invoice**, then go back | Check 3 is the only step that uses AI. Check 4 re-does the GST arithmetic to the rupee. Approved by the rules. On the invoice page: the document beside what was read from it |
| 1:10 to 2:00 | Click **S-03**. Open check 7. Click **Approve for payment**, keep the suggested PO, type a name and a note, approve | No text layer, so it is read as an image. No PO number is printed, so the rules score the vendor's open POs and suggest one. A suggestion never approves by itself: held. The approval is recorded with who and why |
| 2:00 to 2:55 | Click **S-04**, then **S-05**, then **S-06** | Three invoices against one PO. The first two fit the balance. The third is over by ₹29,500, so it is held. Same PO number, different answer, because the balance is recalculated from approved invoices |
| 2:55 to 3:35 | Click **S-07** | Same vendor, amount and date as an invoice approved earlier; only the number has a suffix. Two duplicate rules fire, and the PO is already fully billed: two independent barriers |
| 3:35 to 4:10 | Click **S-08**. **Open the invoice**, scroll to the email draft | No invoice number. A reviewer cannot fix that, so it is rejected and an email to the vendor is drafted, not sent |
| 4:10 to 4:45 | **All invoices**. Click **Needs review**. Then **POs, vendors and rules** | Every invoice with its outcome and reason. Held invoices can be reviewed here. PO balances and the audit chain |
| 4:45 to 5:00 | Stay on that screen | If the model is down, the same pipeline runs on local OCR and the screen says so. Next: 3-way match against goods receipts |

Expected outcomes, in order: S-01 approved; S-03 held, then approved by you; S-04 approved; S-05 approved;
S-06 held; S-07 held; S-08 rejected.

## If something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| The page takes a minute to load | The free service was asleep | Wait; it starts in the seeded state |
| A run says "the model provider is rate limiting" or "returned an error" | Gemini's free quota or an outage | Nothing. The local reader took over and the decision is the same. Say so: it is a designed behaviour |
| The top-right line says the model is paused | Two model failures in a row; it retries after 60 seconds | Carry on; runs use the local reader meanwhile |
| The public URL will not open | Vercel (or Render) is down or still building | Switch to http://localhost:8000 |
| An outcome differs from the list above | The desk was not reset, so earlier runs changed the PO balances or duplicates | Reset demo data and start again |
| On Vercel, an invoice just processed shows "There is no run with that ID" | Vercel served the request from a second instance, which has its own temporary database | Reload; if it persists, reset and rerun. Use localhost for the recorded video |

## Kept ready for questions in the interview

- **S-02:** over the PO by ₹590, inside the 2% and ₹1,000 tolerance: approved with a note.
- **S-10:** over the PO by 6%: held. Then fix it the way an AP team would: **POs, vendors and rules**, **Import
  spreadsheet**, a sheet raising PO-2026-0109 to ₹2,50,160 (preview, then import). Open the held invoice, **Re-check
  with current data**: approved. The held run stays as history, marked "re-checked as RUN-x".
- **New vendor:** **Add vendor** with a GSTIN that fails the checksum (refused), then a valid one (added and
  audited). Block a vendor and run its invoice: held at stage 5.
- **S-09:** a scan with GST-inclusive prices: approved.
- **S-01 a second time:** exact duplicate: rejected, with an "already received" email draft.
- **S-06, approve it:** the dialog states the ₹29,500 overage and needs an explicit tick.
- **Offline:** `EXTRACTION_MODE=fallback make dev` shows the whole pipeline with no model at all.

## Submission checklist

- [ ] The public URL opens in a private browser window with no login.
- [ ] The outcomes above match on the public URL after a reset.
- [ ] The video is at most 5:00, unedited, and shows the happy path and at least one edge case.
- [ ] The video link opens without asking for access.
- [ ] No API key or admin token is visible in the video.
- [ ] The email has both links, says the first load can take about a minute, and is sent before the deadline.
- [ ] A local copy of the video is saved, and `make dev` was tried on the laptop the day before the interview.
