# AP Invoice Desk

Takes a vendor invoice PDF and returns a reasoned decision: **APPROVE**, **HOLD** (a person reviews it) or
**REJECT** (returned to the vendor with a drafted email). Every one of the nine stages leaves a visible result.

**AI reads the invoice; fixed rules make the decision.** A model only turns the PDF into fields. Vendor checks,
duplicate detection, PO matching, tolerance and the outcome are deterministic Python rules.

The design and build plan is a separate document, `Invoice_Processing_Architecture_and_Build_Plan.pdf`, kept outside this repository.

## Status

| Phase | What | State |
|---|---|---|
| 1 | Schema, synthetic data, sample PDFs, nine-stage pipeline, REST API | done |
| 2 | Rule engine (stages 4 to 9), model client (Gemini by default, Groq optional), Tesseract OCR fallback, confidence scoring | done; all ten samples give the expected decision with the real model (`gemini-3.5-flash-lite`, 2 Dec 2026) and with the local readers |
| 3 | Live stage stream (SSE), human review, dashboard counters, audit and reset endpoints, four React screens | built; checked in a real browser |
| 4 | Docker image, Render deployment | live at https://ap-invoice-desk.onrender.com; the image is built and tested by GitHub Actions on every push |

Free-tier note: `gemini-3.8-flash` allows 20 requests a day on the free tier, which one rehearsal uses up, so the
default is `gemini-3.5-flash-lite`. When a quota runs out the app says so on the run and reads locally instead.

Without a model key every invoice is read locally: a label parser for PDFs with a text layer, Tesseract for scans.
All ten samples give their expected decision that way. With `GEMINI_API_KEY` set, the model reads first and the
local readers become the cross-check and the fallback.

## Run it

```bash
make install        # once: Python and front-end packages
make test           # 149 tests, no network needed (the model is simulated)
make demo           # all ten sample invoices in the terminal, stage by stage
make ui             # build the screens (once, and again after front-end changes)
make dev            # the app on http://localhost:8000, API docs at /docs
```

## The screens

| Screen | Address | What it is for |
|---|---|---|
| Process an invoice | `/` | Upload a PDF or pick a sample; the nine checks report live, then the decision is stamped |
| All invoices | `/invoices` | Counts and value by outcome, filters, search, approve or reject held invoices |
| One invoice | `/invoices/3` | The page image beside what was read, why it was decided, PO balance, email draft, audit trail |
| POs, vendors and rules | `/reference` | PO balances, PO spreadsheet import and export, the vendor master (add a vendor, block or unblock one), the thresholds in force, audit-chain check, demo reset |

A held invoice is approved or rejected in the review dialog. It needs a name and a note, a suggested PO must be
confirmed, and approving over the PO balance needs an explicit tick. The server re-checks all of this inside one
transaction. Reset needs the admin token (`demo` under `make dev`; set `ADMIN_TOKEN` on a server).

For front-end work, run `make dev` and `make dev-ui` together and open http://localhost:5173.

Try the API:

```bash
curl -s -X POST localhost:8000/api/runs -H 'content-type: application/json' -d '{"sample_id":"S-06"}'
curl -s localhost:8000/api/runs/3 | python3 -m json.tool | head -60
```

## Layout

```
backend/app/
  extraction/   the AI boundary: PDF reader, schema gate, fallback parser, confidence scoring
  rules/        deterministic checks; no network, file or model access (a test enforces this)
  pipeline/     the nine stages and the orchestrator that sequences them
  repo/         SQL, the PO balance view, the hash-chained audit log
  seed/         synthetic vendors, POs, invoices and the PDF generator
  api/          REST endpoints and the event stream
  review.py     human approve or reject of a held invoice
frontend/src/   React screens (Vite, TypeScript, Tailwind); built into backend/app/static
backend/samples/  generated invoice PDFs (ten samples, two seeded history invoices)
backend/tests/    unit tests, the scenario matrix, API tests
```

## Vendor master

**Add vendor** on `/reference` puts a new vendor on the approved list. The GSTIN must pass format, state and
checksum checks, and the state code is taken from it. A GSTIN can belong to one vendor only. A name almost
identical to an existing vendor needs an explicit "different registration" tick. Each change needs a person's
name and the admin token, and it is written to the hash-chained audit trail. Blocking a vendor holds its
next invoices at stage 5. The API is `POST /api/vendors` and `POST /api/vendors/{id}/status`, both with the
`X-Admin-Token` header.

## Purchase orders from a spreadsheet

**Import spreadsheet** on `/reference` takes a `.csv` or `.xlsx` file with one row per PO line. Rows with the same
`po_number` form one PO.

| Column | Required | Notes |
|---|---|---|
| `po_number` | yes | Letters, digits and `/ _ . -` |
| `vendor_gstin` or `vendor_code` | yes | The vendor must already be approved |
| `po_date` | yes | `YYYY-MM-DD`, `DD-MM-YYYY` or `DD/MM/YYYY`; not in the future |
| `po_total` | yes | Rupees, including GST; `₹` and Indian commas are fine |
| `description`, `gst_rate` (default 18), `status` (`OPEN`, `CLOSED`, `CANCELLED`) | no | |
| `item_description`, `hsn_sac`, `quantity`, `unit`, `unit_price` | no | `unit_price` is before GST; with prices on every line, the lines must add up to `po_total` |

Common header spellings (`PO No`, `GSTIN`, `Total`, `Qty`) are recognised. The file is checked first and every
change is shown. Nothing is saved until a named person confirms with the admin token. A file with any error
imports nothing. A PO already in the system is updated in place, but it cannot move to another vendor or drop
below what is already approved against it. POs missing from the file are left alone. **Download as CSV**
exports the current POs in the same format, so it doubles as the template.

## Re-checking a held invoice

Many holds are caused by missing reference data: the vendor was not approved yet, or the PO was short. Once
that is fixed, **Re-check with current data** on the invoice page sends the same PDF through all nine stages as
a new run. The held run is kept as history and linked to the new one. It leaves the review queue and no longer
counts as an earlier copy in the duplicate check. The rules' first decision is never rewritten.

Demo story: run S-10 (held, 6% over PO-2026-0109). Import `docs/po_import_example.csv`, which raises that PO to ₹2,50,160 and adds a new one. Open the held
invoice and re-check it: it is approved, and the PO shows ₹0 remaining.

## Deploy (Vercel)

`vercel.json`, `pyproject.toml` (repository root) and `index.py` make the whole app one Vercel Python function. The
build command builds the React screens; FastAPI serves them and the API.

1. Push to GitHub, then in Vercel: **Add New, Project**, import the repository. Leave the root directory as the
   repository root; the settings come from `vercel.json`.
2. Add environment variables: `GEMINI_API_KEY` (the model key) and `ADMIN_TOKEN` (needed for adding vendors and
   for demo reset). Optional: `GEMINI_MODEL_ID`.
3. Deploy. `GET /api/health` shows which reader is in use.

What changes on Vercel (the app detects the `VERCEL` variable and switches by itself):

- **No background worker.** A function can be paused between requests, so each invoice is processed inside the
  request that uploads it (`PIPELINE_MODE=inline`). The screen then replays the nine stages from the database.
- **Storage is temporary.** The SQLite database is in the function's `/tmp`. It is seeded on a cold start and lost
  when the instance is recycled, much like the Render free tier. Under concurrent traffic Vercel can start a
  second instance with its own copy. For a lasting deployment, move the database to a hosted one (Turso, Neon).
- **Uploads up to 4 MB**, because Vercel refuses request bodies over 4.5 MB.
- **No Tesseract.** Scans are read by the Gemini vision model. If the model is unavailable, a scan is held for
  a person instead of being read by local OCR. Text PDFs still have the local parser as a fallback.

## Deploy (Render, free tier)

One container: the Dockerfile builds the React screens, then the Python runtime with Tesseract. `render.yaml`
describes the service, so the only things typed by hand are two secrets.

1. Push this repository to GitHub.
2. In the Render dashboard: **New**, then **Blueprint**, and pick the repository.
3. Enter `GEMINI_API_KEY` and an `ADMIN_TOKEN` of your choice when Render asks for them.
4. Apply. The app is served at `https://<service-name>.onrender.com`; later pushes redeploy by themselves.

Things to know about the free tier: the service sleeps after 15 idle minutes and takes about a minute to wake;
its disk is wiped on every restart, so the app starts from the seeded state each time; it has 0.1 CPU, so a
scanned invoice is slower than on a laptop (set `OCR_CROSSCHECK=off` if it is too slow).

Measured on the live service on 2 Dec 2026: a text invoice takes about 3 s. A scanned invoice took 31 s with the
Tesseract cross-check running beside the model, so `render.yaml` sets `OCR_CROSSCHECK=off`; scans now take about 4 s
with the same decisions. Tesseract stays in the image as the fallback reader.

GitHub Actions (`.github/workflows/ci.yml`) runs the tests, builds this image and processes a text invoice and a
scanned invoice inside the container on every push. The click order for the demo is in `docs/DEMO_RUNBOOK.md`.

## Model and OCR

- **Model:** copy `.env.example` to `backend/.env` and set `GEMINI_API_KEY`, then run `make check-model`. It makes
  one small call and, if the model name is wrong, lists the names the key can use. `GET /api/health` shows which
  reader is in use. Groq (open-source Qwen) is a second provider: set `GROQ_API_KEY` and `LLM_PROVIDER=groq`.
  Both use the same OpenAI-style request, so the provider is a setting, not code.
- **Tesseract:** found on `PATH` if installed (`sudo apt install tesseract-ocr`). On this laptop it runs from
  `.tools/tesseract`, unpacked from the Ubuntu packages without root; that folder is git-ignored. The Docker
  image installs the package normally.

All companies, PANs and GSTINs are synthetic.
