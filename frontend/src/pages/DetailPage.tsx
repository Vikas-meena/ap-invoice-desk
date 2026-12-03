import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Copy, ExternalLink, Mail, RefreshCw, ZoomIn, ZoomOut } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, api, type EmailDraft, type RunDetail } from '../api'
import { ACTION_LABEL, FALLBACK_WHY, FIELD_LABEL, MONEY_FIELDS, READER, STATUS_TONE, day, dayTime, money, percent, rupees, seconds } from '../format'
import { ReviewDialog } from '../ReviewDialog'
import { StageSlip } from '../StageSlip'
import { ErrorState, Loading, Stamp, decisionStamp } from '../ui'

export function DetailPage() {
  const id = Number(useParams().id)
  const q = useQuery({ queryKey: ['run', id], queryFn: () => api.run(id), refetchInterval: (query) => (query.state.data?.run.final_status ? false : 1500) })
  const [reviewing, setReviewing] = useState<'APPROVE' | 'REJECT' | null>(null)

  if (q.isLoading) return <div className="sheet"><Loading lines={6} /></div>
  if (q.isError) return <div className="sheet"><ErrorState error={q.error} retry={q.refetch} /><p className="px-5 pb-5"><Link to="/invoices">Back to all invoices</Link></p></div>
  const d = q.data!
  const { run } = d
  const vendorName = run.vendor?.legal_name ?? run.vendor_name_on_invoice ?? 'Vendor not identified'

  return (
    <div className="space-y-5">
      <Link to="/invoices" className="inline-flex items-center gap-1 small"><ArrowLeft size={14} aria-hidden />All invoices</Link>
      <header className="sheet p-5 grid gap-5 md:grid-cols-[1fr_auto] items-center">
        <div>
          <div className="small muted">{run.run_code}, received {dayTime(run.created_at)}{run.source === 'SEED' ? ', seeded history' : ''}</div>
          <h1 className="mt-1">{vendorName}</h1>
          <div className="mt-2 flex flex-wrap gap-x-8 gap-y-1">
            <span><span className="muted">Invoice </span><b>{run.invoice_number ?? 'no number on the invoice'}</b></span>
            <span><span className="muted">Dated </span><b>{day(run.invoice_date)}</b></span>
            <span><span className="muted">Total </span><b>{money(run.grand_total_paise)}</b></span>
            {run.po && <span><span className="muted">Against </span><b>{run.po.po_number}</b></span>}
          </div>
          {run.reviewed_by && (
            <p className="mt-3 notice" data-tone={run.final_status ? STATUS_TONE[run.final_status] : undefined}>
              {run.final_status === 'APPROVED' ? 'Approved' : 'Rejected'} by <b>{run.reviewed_by}</b> on {dayTime(run.reviewed_at)}, after the rules held it: “{run.review_note}”
            </p>
          )}
          {run.recheck_of && (
            <p className="mt-3 notice">This is a re-check of <Link to={`/invoices/${run.recheck_of.id}`}>{run.recheck_of.run_code}</Link>, which the rules had held. The same file went through all nine checks again against the current vendors and purchase orders.</p>
          )}
          {run.superseded_by && (
            <p className="mt-3 notice" data-tone="hold">
              Re-checked as <Link to={`/invoices/${run.superseded_by.id}`}>{run.superseded_by.run_code}</Link>
              {run.superseded_by.final_status ? `, which is ${run.superseded_by.final_status.toLowerCase()}` : ''}. This record is kept as history and is no longer waiting for review.
            </p>
          )}
          {d.review.can_review && (
            <div className="mt-4 flex flex-wrap gap-2">
              <button className="btn btn-approve" onClick={() => setReviewing('APPROVE')}>Approve for payment</button>
              <button className="btn btn-reject" onClick={() => setReviewing('REJECT')}>Reject and return</button>
            </div>
          )}
          {run.can_recheck && <Recheck runId={id} />}
        </div>
        <div className="px-4 justify-self-center">
          {!run.system_decision ? <span className="chip" data-tone="run"><i className="pulse" aria-hidden />Processing</span>
            : run.reviewed_by && run.final_status
              ? <Stamp tone={STATUS_TONE[run.final_status]} word={run.final_status === 'APPROVED' ? 'Approved' : 'Rejected'} sub={`by ${run.reviewed_by}`} />
              : <Stamp {...decisionStamp(run.system_decision)} sub="by the rules" />}
        </div>
      </header>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] items-start">
        <Document d={d} />
        <div className="space-y-5 min-w-0">
          <Why d={d} />
          <Fields d={d} />
          {d.line_items.length > 0 && <Lines d={d} />}
          {run.po && <PoBalance d={d} />}
          {d.email_draft && <Email draft={d.email_draft} />}
          <section className="sheet">
            <div className="sheet-head"><h2>The nine checks</h2><span className="small faint">select a check to see its working</span></div>
            <StageSlip stages={d.stages.map((s) => ({ ...s, state: s.status }))} />
          </section>
          <Audit d={d} />
        </div>
      </div>
      {reviewing && <ReviewDialog runId={id} action={reviewing} onClose={() => setReviewing(null)} />}
    </div>
  )
}

const NAME_KEY = 'ap-desk-reviewer'

/** Fixed the reason it was held (added the vendor, imported the PO)? Run the same file through the checks again. */
function Recheck({ runId }: { runId: number }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState(() => { try { return localStorage.getItem(NAME_KEY) ?? '' } catch { return '' } })
  const [note, setNote] = useState('')
  const start = useMutation({
    mutationFn: () => api.recheck(runId, { requested_by: name, note }),
    onSuccess: (r) => {
      try { localStorage.setItem(NAME_KEY, name.trim()) } catch { /* storage unavailable */ }
      for (const key of ['runs', 'run', 'kpis', 'audit']) queryClient.invalidateQueries({ queryKey: [key] })
      navigate(`/?run=${r.run_id}`)
    },
  })
  if (!open) return (
    <div className="mt-3 small muted flex flex-wrap items-center gap-2">
      <span>Fixed the reason it was held, for example by adding the vendor or importing the PO?</span>
      <button className="btn btn-sm" onClick={() => setOpen(true)}><RefreshCw size={14} aria-hidden />Re-check with current data</button>
    </div>
  )
  return (
    <form className="mt-4 p-3 bg-paper space-y-3" onSubmit={(e) => { e.preventDefault(); start.mutate() }}>
      <p className="small muted">The same PDF goes through all nine checks again as a new run. This one is kept as history; nothing here is changed.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field"><span>Your name</span><input className="input w-full" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} autoFocus /></label>
        <label className="field"><span>What changed (optional)</span><input className="input w-full" value={note} onChange={(e) => setNote(e.target.value)} placeholder="for example, PO amended to the new total" /></label>
      </div>
      {start.isError && <div className="notice" data-tone="reject" role="alert">{(start.error as ApiError).message}</div>}
      <div className="flex gap-2">
        <button className="btn btn-pen" disabled={name.trim().length < 2 || start.isPending}>{start.isPending ? 'Re-checking' : 'Re-check now'}</button>
        <button type="button" className="btn" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  )
}

function Document({ d }: { d: RunDetail }) {
  const [page, setPage] = useState(0)
  const [zoom, setZoom] = useState(false)
  const [missing, setMissing] = useState(false)
  return (
    <section className="sheet lg:sticky lg:top-4" aria-label="The invoice document">
      <div className="sheet-head">
        <h2>{d.run.file_name}</h2>
        <span className="flex items-center gap-3 small">
          {d.page_images.length > 1 && d.page_images.map((_, i) => (
            <button key={i} className="linkish" aria-pressed={page === i} onClick={() => setPage(i)}>Page {i + 1}</button>
          ))}
          <button className="linkish inline-flex items-center gap-1" onClick={() => setZoom((z) => !z)}>
            {zoom ? <ZoomOut size={14} aria-hidden /> : <ZoomIn size={14} aria-hidden />}{zoom ? 'Fit' : 'Zoom'}
          </button>
          <a href={d.pdf_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1">Original PDF<ExternalLink size={13} aria-hidden /></a>
        </span>
      </div>
      <div className="p-3">
        {missing
          ? <div className="p-8 text-center muted">No page image could be rendered from this file. Open the original PDF instead.</div>
          : <div className="doc-frame max-h-[78vh]" data-zoom={zoom}>
              <img src={d.page_images[page]} alt={`Page ${page + 1} of ${d.run.file_name}, as the reader saw it`} onError={() => setMissing(true)} />
            </div>}
      </div>
    </section>
  )
}

function Why({ d }: { d: RunDetail }) {
  const blocking = d.reasons.filter((r) => r.effect !== 'NONE')
  const notes = d.reasons.filter((r) => r.effect === 'NONE')
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Why the rules decided this</h2></div>
      <div className="p-4 space-y-2">
        <p className="font-semibold">{d.run.decision_summary ?? 'Still being processed.'}</p>
        {[...blocking, ...notes].map((r, i) => (
          <div key={i} className="notice" data-tone={r.effect === 'REJECT' ? 'reject' : r.effect === 'HOLD' ? 'hold' : 'approve'}>
            <span className="small muted">Check {r.stage_no}, {r.stage}: {r.effect === 'REJECT' ? 'rejects the invoice' : r.effect === 'HOLD' ? 'needs a person' : 'a note, not a blocker'}</span>
            <div>{r.message}</div>
          </div>
        ))}
        {d.duplicates.filter((x, i, all) => x.other_run_id && all.findIndex((y) => y.other_run_id === x.other_run_id) === i).map((x, i) => (
          <p key={i} className="small">Earlier invoice: <Link to={`/invoices/${x.other_run_id}`}>{x.other_run_code}</Link>
            {x.other_invoice_number ? `, number ${x.other_invoice_number}` : ''}{x.other_status ? `, ${String(x.other_status).toLowerCase()}` : ''}.</p>
        ))}
      </div>
    </section>
  )
}

function Fields({ d }: { d: RunDetail }) {
  const { run } = d
  return (
    <section className="sheet">
      <div className="sheet-head">
        <h2>What was read from the document</h2>
        <span className="small muted text-right">
          {run.extraction_source ? READER[run.extraction_source] : 'Nothing could be read'}
          {run.extractor_model ? ` (${run.extractor_model})` : ''}
          {run.fallback_reason && FALLBACK_WHY[run.fallback_reason] ? `; ${FALLBACK_WHY[run.fallback_reason]}` : ''}
        </span>
      </div>
      {d.fields.length === 0 ? <p className="p-4 muted">No fields were read. The checks below explain why.</p> : (
        <table className="ledger">
          <thead><tr><th>Field</th><th>Value read</th><th>Confidence</th></tr></thead>
          <tbody>
            {d.fields.map((f) => (
              <tr key={f.name} data-flag={f.flagged}>
                <td className="muted whitespace-nowrap">{FIELD_LABEL[f.name] ?? f.name}</td>
                <td title={f.evidence ? `Read from: “${f.evidence}”` : undefined}>
                  {f.value == null ? <span className="faint">{f.clarity === 'unclear' ? 'unclear on the page' : 'not on the invoice'}</span>
                    : <b className="font-semibold">{MONEY_FIELDS.has(f.name) ? rupees(f.value) : f.name === 'invoice_date' ? day(f.value) : f.value}</b>}
                </td>
                <td className="w-44">
                  {f.confidence == null ? <span className="faint small">not scored</span> : (
                    <div className="flex items-center gap-2">
                      <div className="bar flex-1" data-tone={f.band === 'HIGH' ? 'approve' : f.band === 'LOW' ? 'reject' : 'hold'}><i style={{ width: percent(f.confidence) }} /></div>
                      <span className="small w-[5.2rem]">{percent(f.confidence)} {f.band === 'HIGH' ? 'high' : f.band === 'LOW' ? 'low' : 'medium'}</span>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

function Lines({ d }: { d: RunDetail }) {
  const inclusive = d.extras.amounts_tax_inclusive === 'true'
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Line items</h2>{inclusive && <span className="small muted">prices include GST</span>}</div>
      <table className="ledger">
        <thead><tr><th>Description</th><th>HSN/SAC</th><th className="num">Qty</th><th className="num">Rate</th><th className="num">Amount</th></tr></thead>
        <tbody>
          {d.line_items.map((l, i) => (
            <tr key={i}><td>{l.description}</td><td className="muted">{l.hsn_sac}</td><td className="num">{l.quantity} {l.unit}</td>
              <td className="num">{rupees(l.unit_price)}</td><td className="num">{rupees(l.amount)}</td></tr>
          ))}
          <tr><td colSpan={4} className="num muted">Taxable value</td><td className="num">{money(d.run.taxable_paise)}</td></tr>
          <tr><td colSpan={4} className="num muted">GST{d.extras.gst_rate_percent ? ` at ${Number(d.extras.gst_rate_percent)}%` : ''}</td><td className="num">{money(d.run.tax_paise)}</td></tr>
          <tr><td colSpan={4} className="num font-semibold">Grand total</td><td className="num font-bold">{money(d.run.grand_total_paise)}</td></tr>
        </tbody>
      </table>
    </section>
  )
}

function PoBalance({ d }: { d: RunDetail }) {
  const po = d.run.po!
  const total = d.run.grand_total_paise ?? 0
  const counted = d.run.final_status === 'APPROVED'
  const usedPct = Math.min((po.billed_paise / po.total_paise) * 100, 100)
  const how = po.match_type === 'INFERRED' ? 'suggested by the rules, not yet confirmed' : po.match_type === 'CONFIRMED' ? 'confirmed by the reviewer' : 'printed on the invoice'
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>{po.po_number}</h2><span className="small muted">{how}{po.match_type === 'INFERRED' && po.score != null ? `, score ${po.score.toFixed(2)}` : ''}</span></div>
      <div className="p-4 space-y-3">
        <div className="muted">{po.description}</div>
        <div className="bar" data-tone={po.remaining_paise < 0 ? 'reject' : 'approve'} role="img" aria-label={`${Math.round(usedPct)}% of the PO is billed`}><i style={{ width: `${usedPct}%` }} /></div>
        <div className="grid grid-cols-3 gap-4">
          <div><div className="small muted">PO value</div><b>{money(po.total_paise)}</b></div>
          <div><div className="small muted">Billed by approved invoices</div><b>{money(po.billed_paise)}</b></div>
          <div><div className="small muted">Remaining now</div><b className={po.remaining_paise < 0 ? 'tone-reject' : ''}>{money(po.remaining_paise)}</b></div>
        </div>
        <p className="small muted">
          {counted ? `This invoice (${money(total)}) is approved and is included in the billed amount.`
            : d.run.final_status === 'HELD' ? `This invoice (${money(total)}) is held, so it has not used any of the balance. Approving it would leave ${money(po.remaining_paise - total)}.`
              : `This invoice (${money(total)}) is rejected and uses none of the balance.`}
        </p>
      </div>
    </section>
  )
}

function Email({ draft }: { draft: EmailDraft }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => { await navigator.clipboard.writeText(`Subject: ${draft.subject}\n\n${draft.body}`); setCopied(true); window.setTimeout(() => setCopied(false), 2000) }
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Email draft for the vendor</h2><span className="small muted">written from a template, never sent automatically</span></div>
      <div className="p-4 space-y-3">
        <div><span className="muted">To </span>{draft.to || <span className="tone-hold">no address on file</span>}<br /><span className="muted">Subject </span><b>{draft.subject}</b></div>
        <pre className="letter">{draft.body}</pre>
        <div className="flex gap-2">
          <button className="btn btn-sm" onClick={copy}><Copy size={14} aria-hidden />{copied ? 'Copied' : 'Copy the email'}</button>
          {draft.to && <a className="btn btn-sm" href={`mailto:${draft.to}?subject=${encodeURIComponent(draft.subject)}&body=${encodeURIComponent(draft.body)}`}><Mail size={14} aria-hidden />Open in mail app</a>}
        </div>
      </div>
    </section>
  )
}

function Audit({ d }: { d: RunDetail }) {
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Audit trail</h2><span className="small faint">append-only, oldest first</span></div>
      <table className="ledger">
        <tbody>
          {d.audit.map((a) => (
            <tr key={a.id}>
              <td className="whitespace-nowrap muted w-32">{dayTime(a.created_at)}</td>
              <td className="w-36">{a.actor_type === 'HUMAN' ? <b>{a.actor}</b> : <span className="muted">System</span>}</td>
              <td>{ACTION_LABEL[a.action] ?? a.action}{a.to_status ? `: ${a.to_status.toLowerCase()}` : ''}
                {a.note && <div className="small muted">“{a.note}”</div>}
                {a.payload?.remaining_before_paise != null && <div className="small muted">PO balance {money(a.payload.remaining_before_paise)} before, {money(a.payload.remaining_after_paise)} after</div>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="px-4 py-2 small faint border-t border-rule-soft">Processed in {seconds(d.run.duration_ms)}.</p>
    </section>
  )
}
