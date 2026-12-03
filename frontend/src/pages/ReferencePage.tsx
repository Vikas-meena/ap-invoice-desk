import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Ban, ChevronRight, Download, Plus, RotateCcw, ShieldAlert, ShieldCheck, Upload } from 'lucide-react'
import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, api, type AddedVendor, type ImportResult, type Vendor } from '../api'
import { ACTION_LABEL, day, dayTime, money } from '../format'
import { Empty, ErrorState, Loading, StatusChip } from '../ui'

export function ReferencePage() {
  return (
    <div className="space-y-5">
      <h1>POs, vendors and rules</h1>
      <PurchaseOrders />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] items-start">
        <Vendors />
        <Rules />
      </div>
      <AuditTrail />
      <Reset />
    </div>
  )
}

function PurchaseOrders() {
  const q = useQuery({ queryKey: ['pos'], queryFn: api.purchaseOrders })
  const [open, setOpen] = useState<number | null>(null)
  const [importing, setImporting] = useState(false)
  return (
    <section className="sheet">
      <div className="sheet-head">
        <div><h2>Purchase orders</h2><span className="small muted">Billed and remaining are recalculated from approved invoices every time</span></div>
        <div className="flex flex-wrap gap-2">
          <a className="btn btn-sm" href={api.exportPosUrl} download><Download size={14} aria-hidden />Download as CSV</a>
          {!importing && <button className="btn btn-sm" onClick={() => setImporting(true)}><Upload size={14} aria-hidden />Import spreadsheet</button>}
        </div>
      </div>
      {importing && <ImportPos onClose={() => setImporting(false)} />}
      {q.isLoading && <Loading lines={6} />}
      {q.isError && <ErrorState error={q.error} retry={q.refetch} />}
      {q.data && (
        <div className="overflow-x-auto">
          <table className="ledger">
            <thead><tr><th>PO</th><th>Vendor</th><th>For</th><th className="num">Value</th><th className="num">Billed</th><th className="num">Remaining</th><th className="w-40">Used</th></tr></thead>
            <tbody>
              {q.data.items.map((po) => {
                const used = po.billed_paise / po.total_paise
                return (
                  <Fragment key={po.id}>
                    <tr className="rowlink" onClick={() => setOpen(open === po.id ? null : po.id)}>
                      <td className="whitespace-nowrap">
                        <button className="slip-toggle font-semibold" aria-expanded={open === po.id}>{po.po_number}<ChevronRight size={14} aria-hidden /></button>
                        <div className="small faint">{day(po.po_date)}</div>
                      </td>
                      <td>{po.vendor_name}</td><td className="muted">{po.description}</td>
                      <td className="num">{money(po.total_paise)}</td><td className="num">{money(po.billed_paise)}</td>
                      <td className={`num font-semibold ${po.remaining_paise < 0 ? 'tone-reject' : ''}`}>{money(po.remaining_paise)}</td>
                      <td>
                        <div className="bar" data-tone={used > 1 ? 'reject' : used > 0 ? 'approve' : undefined}><i style={{ width: `${Math.min(used, 1) * 100}%` }} /></div>
                        <div className="small faint mt-1">{Math.round(used * 100)}%, {po.invoices_billed} invoice{po.invoices_billed === 1 ? '' : 's'}</div>
                      </td>
                    </tr>
                    {open === po.id && <tr><td colSpan={7} className="!p-0"><PoInvoices id={po.id} /></td></tr>}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function ImportPos({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient()
  const editor = useEditor()
  const [file, setFile] = useState<File | null>(null)
  const [note, setNote] = useState('')
  const preview = useMutation({ mutationFn: (f: File) => api.importPos(f, { dryRun: true }) })
  const apply = useMutation({
    mutationFn: () => api.importPos(file!, { dryRun: false, importedBy: editor.name, note, token: editor.token }),
    onSuccess: () => { editor.remember(); for (const key of ['pos', 'audit']) queryClient.invalidateQueries({ queryKey: [key] }) },
  })
  const choose = (f: File | undefined) => { if (!f) return; setFile(f); apply.reset(); preview.mutate(f) }
  const plan = apply.data ?? preview.data ?? ((apply.error as ApiError | null)?.data as ImportResult | undefined)
  const changes = plan ? plan.counts.CREATE + plan.counts.UPDATE : 0
  const failed = (preview.error ?? (apply.error && !(apply.error as ApiError).data?.pos ? apply.error : null)) as ApiError | null
  return (
    <div className="p-4 space-y-3 bg-paper border-b border-rule-soft">
      <div className="flex justify-between gap-4">
        <p className="small muted max-w-[80ch]">
          A <b>.csv</b> or <b>.xlsx</b> file, one row per PO line. Required columns: <code>po_number</code>, <code>vendor_gstin</code> (or <code>vendor_code</code>), <code>po_date</code>, <code>po_total</code> (including GST).
          Optional: <code>description</code>, <code>gst_rate</code>, <code>status</code>, <code>item_description</code>, <code>hsn_sac</code>, <code>quantity</code>, <code>unit</code>, <code>unit_price</code>.
          A PO already here is updated; POs not in the file are left alone. You see the changes before anything is saved, and a file with any error is not imported at all.
          The <a href={api.exportPosUrl} download>current POs as CSV</a> are a ready-made template.
        </p>
        <button className="linkish small self-start" onClick={onClose}>Close</button>
      </div>
      <input type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={(e) => choose(e.target.files?.[0])} aria-label="PO spreadsheet" />
      {preview.isPending && <Loading lines={2} />}
      {failed && <div className="notice" data-tone="reject" role="alert">{failed.message}</div>}
      {plan && (
        <div className="space-y-3">
          <div className="small">
            <b>{file?.name}</b>: {plan.rows} row{plan.rows === 1 ? '' : 's'}, {plan.counts.CREATE} new PO{plan.counts.CREATE === 1 ? '' : 's'}, {plan.counts.UPDATE} updated, {plan.counts.UNCHANGED} unchanged
            {plan.errors.length > 0 && <span className="tone-reject font-semibold">, {plan.errors.length} problem{plan.errors.length === 1 ? '' : 's'}</span>}.
          </div>
          {plan.errors.length > 0 && (
            <div className="notice" data-tone="reject" role="alert">
              <div className="font-semibold">Nothing will be imported until these are fixed in the file:</div>
              <ul className="small mt-1 space-y-0.5">{plan.errors.map((e, i) => <li key={i}>Row {e.row}{e.po_number ? ` (${e.po_number})` : ''}: {e.message}</li>)}</ul>
            </div>
          )}
          {plan.warnings.length > 0 && (
            <div className="notice" data-tone="hold"><ul className="small space-y-0.5">{plan.warnings.map((w, i) => <li key={i}>{w.message}</li>)}</ul></div>
          )}
          {plan.pos.some((p) => p.action !== 'UNCHANGED') && (
            <div className="overflow-x-auto sheet">
              <table className="ledger">
                <thead><tr><th>Change</th><th>PO</th><th>Vendor</th><th>Date</th><th className="num">Value</th><th>Lines</th><th>Status</th></tr></thead>
                <tbody>
                  {plan.pos.filter((p) => p.action !== 'UNCHANGED').map((p) => (
                    <tr key={p.po_number}>
                      <td><span className="chip" data-tone={p.action === 'CREATE' ? 'approve' : 'hold'}>{p.action === 'CREATE' ? 'New' : 'Update'}</span>
                        {p.changes.length > 0 && <div className="small muted mt-1">{p.changes.join(', ')}</div>}</td>
                      <td className="font-semibold whitespace-nowrap">{p.po_number}<div className="small muted font-normal">{p.description}</div></td>
                      <td>{p.vendor_code}<div className="small muted">{p.vendor_name}</div></td>
                      <td className="whitespace-nowrap">{day(p.po_date)}</td>
                      <td className="num">{money(p.total_paise)}<div className="small faint">GST {p.gst_rate}%</div></td>
                      <td>{p.line_count}</td><td>{p.status.toLowerCase()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {apply.isSuccess ? (
            <div className="notice" data-tone="approve" role="status">Imported: {apply.data.counts.CREATE} new and {apply.data.counts.UPDATE} updated purchase orders. Held invoices that were waiting for these POs can now be re-checked from their invoice page.</div>
          ) : plan.ok && changes > 0 ? (
            <form className="grid gap-3 sm:grid-cols-3 items-end" onSubmit={(e) => { e.preventDefault(); apply.mutate() }}>
              {editor.fields}
              <label className="field"><span>Note (optional)</span><input className="input w-full" value={note} onChange={(e) => setNote(e.target.value)} /></label>
              <div className="sm:col-span-3 flex gap-2">
                <button className="btn btn-pen" disabled={!editor.ready || apply.isPending}>{apply.isPending ? 'Importing' : `Import ${changes} change${changes === 1 ? '' : 's'}`}</button>
              </div>
            </form>
          ) : plan.ok ? <p className="small muted">Every PO in this file already matches what is here. There is nothing to import.</p> : null}
        </div>
      )}
    </div>
  )
}

function PoInvoices({ id }: { id: number }) {
  const q = useQuery({ queryKey: ['pos', id], queryFn: () => api.purchaseOrder(id) })
  if (q.isLoading) return <Loading lines={2} />
  if (q.isError) return <ErrorState error={q.error} retry={q.refetch} />
  const items = q.data!.invoices
  if (items.length === 0) return <div className="px-4 py-3 bg-paper muted small">No invoice has been matched to this PO yet.</div>
  return (
    <div className="bg-paper px-4 py-2">
      {items.map((i) => (
        <div key={i.id} className="flex flex-wrap items-center gap-x-5 gap-y-1 py-1.5 small">
          <Link to={`/invoices/${i.id}`} className="font-semibold w-20">{i.run_code}</Link>
          <span className="w-40">{i.invoice_number ?? 'no invoice number'}</span>
          <span className="muted w-24">{day(i.invoice_date)}</span>
          <span className="w-24 num">{money(i.grand_total_paise)}</span>
          <StatusChip status={i.final_status} />
          <span className="muted">{i.counts_against_balance ? 'counts against the balance' : 'does not count against the balance'}</span>
        </div>
      ))}
    </div>
  )
}

const NAME_KEY = 'ap-desk-reviewer'
const TOKEN_KEY = 'ap-desk-admin-token'
const GSTIN_SHAPE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/
const store = { get: (s: Storage, k: string) => { try { return s.getItem(k) ?? '' } catch { return '' } },
                set: (s: Storage, k: string, v: string) => { try { s.setItem(k, v) } catch { /* storage unavailable */ } } }

/** Who is changing the vendor master, and the admin token that allows it. Shared by both forms. */
function useEditor() {
  const [name, setName] = useState(() => store.get(localStorage, NAME_KEY))
  const [token, setToken] = useState(() => store.get(sessionStorage, TOKEN_KEY))
  const remember = () => { store.set(localStorage, NAME_KEY, name.trim()); store.set(sessionStorage, TOKEN_KEY, token) }
  const fields = (
    <>
      <label className="field"><span>Your name</span><input className="input w-full" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} /></label>
      <label className="field"><span>Admin token</span><input className="input w-full" type="password" value={token} onChange={(e) => setToken(e.target.value)} required /></label>
    </>
  )
  return { name, token, remember, fields, ready: name.trim().length >= 2 && token.length > 0 }
}

function Vendors() {
  const queryClient = useQueryClient()
  const q = useQuery({ queryKey: ['vendors'], queryFn: api.vendors, staleTime: 60_000 })
  const [adding, setAdding] = useState(false)
  const [statusFor, setStatusFor] = useState<Vendor | null>(null)
  const [added, setAdded] = useState<AddedVendor | null>(null)
  const refresh = () => { for (const key of ['vendors', 'audit']) queryClient.invalidateQueries({ queryKey: [key] }) }
  return (
    <section className="sheet">
      <div className="sheet-head">
        <h2>Approved vendors</h2>
        {!adding && <button className="btn btn-sm" onClick={() => { setAdding(true); setAdded(null); setStatusFor(null) }}><Plus size={14} aria-hidden />Add vendor</button>}
      </div>
      {adding && <AddVendorForm onDone={(r) => { setAdding(false); if (r) { setAdded(r); refresh() } }} />}
      {added && <AddedNotice result={added} onClose={() => setAdded(null)} />}
      {statusFor && <VendorStatusForm vendor={statusFor} onDone={(changed) => { setStatusFor(null); if (changed) refresh() }} />}
      {q.isLoading && <Loading />}
      {q.isError && <ErrorState error={q.error} retry={q.refetch} />}
      {q.data && (
        <div className="overflow-x-auto">
          <table className="ledger">
            <thead><tr><th>Code</th><th>Legal name</th><th>GSTIN</th><th>State</th><th className="num">Terms</th><th>Status</th></tr></thead>
            <tbody>
              {q.data.items.map((v) => (
                <tr key={v.id} data-flag={v.status === 'BLOCKED' ? 'true' : undefined}>
                  <td className="font-semibold">{v.vendor_code}</td>
                  <td>{v.legal_name}<div className="small muted">{v.contact_email}</div></td>
                  <td className="whitespace-nowrap">{v.gstin}</td><td>{v.state_code}</td>
                  <td className="num">{v.payment_terms_days} days</td>
                  <td className="whitespace-nowrap">
                    {v.status === 'ACTIVE'
                      ? <span className="chip" data-tone="approve"><ShieldCheck size={13} aria-hidden />Active</span>
                      : <span className="chip" data-tone="reject"><Ban size={13} aria-hidden />Blocked</span>}
                    <div><button className="linkish small mt-1" onClick={() => { setStatusFor(v); setAdding(false) }}>{v.status === 'ACTIVE' ? 'Block' : 'Unblock'}</button></div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="px-4 py-2 small faint border-t border-rule-soft">Stage 5 matches every invoice to this list by GSTIN. An invoice from a vendor that is not here, or is blocked, is held for a person.</p>
    </section>
  )
}

function AddVendorForm({ onDone }: { onDone: (r: AddedVendor | null) => void }) {
  const editor = useEditor()
  const [v, setV] = useState({ legal_name: '', gstin: '', contact_email: '', payment_terms_days: 30, note: '' })
  const [confirmSimilar, setConfirmSimilar] = useState(false)
  const gstin = v.gstin.replace(/\s+/g, '').toUpperCase()
  const shapeOk = GSTIN_SHAPE.test(gstin)
  const add = useMutation({
    mutationFn: () => api.addVendor(editor.token, { ...v, gstin, added_by: editor.name, confirm_similar_name: confirmSimilar }),
    onSuccess: (r) => { editor.remember(); onDone(r) },
  })
  const err = add.error as ApiError | null
  const similar = err?.code === 'SIMILAR_VENDOR_NAME' ? (err.data?.similar as { vendor_code: string; legal_name: string; gstin: string }[]) : null
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setV({ ...v, [k]: k === 'payment_terms_days' ? Number(e.target.value) : e.target.value })
  return (
    <form className="p-4 space-y-3 bg-paper border-b border-rule-soft" onSubmit={(e) => { e.preventDefault(); add.mutate() }}>
      <p className="small muted max-w-[70ch]">Changing the vendor master is a controlled action: the GSTIN is checked (format, state and checksum), a GSTIN can belong to only one vendor, and the change is written to the audit trail under your name.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field sm:col-span-2"><span>Legal name, as on the GST registration</span><input className="input w-full" value={v.legal_name} onChange={set('legal_name')} required minLength={3} maxLength={120} autoFocus /></label>
        <label className="field"><span>GSTIN</span>
          <input className="input w-full uppercase" value={v.gstin} onChange={set('gstin')} required maxLength={20} spellCheck={false} aria-describedby="gstin-hint" />
          <span id="gstin-hint" className={`small ${gstin.length === 0 ? 'faint' : shapeOk ? 'tone-approve' : 'tone-hold'}`} style={{ fontWeight: 400 }}>
            {gstin.length === 0 ? '15 characters; the state is taken from the first two digits.' : shapeOk ? `Format looks right; state ${gstin.slice(0, 2)}. The server checks the checksum.` : `${gstin.length} of 15 characters, or the pattern is not a GSTIN yet.`}
          </span>
        </label>
        <label className="field"><span>Accounts email</span><input className="input w-full" type="email" value={v.contact_email} onChange={set('contact_email')} required /></label>
        <label className="field"><span>Payment terms (days)</span><input className="input w-full" type="number" min={0} max={180} value={v.payment_terms_days} onChange={set('payment_terms_days')} required /></label>
        <label className="field"><span>Note (optional)</span><input className="input w-full" value={v.note} onChange={set('note')} placeholder="for example, onboarding reference" /></label>
        {editor.fields}
      </div>
      {similar && (
        <div className="notice space-y-2" data-tone="hold" role="alert">
          <div>{err!.message}</div>
          <ul className="small">{similar.map((s) => <li key={s.vendor_code}><b>{s.vendor_code}</b> {s.legal_name}, GSTIN {s.gstin}</li>)}</ul>
          <label className="flex items-center gap-2 small"><input type="checkbox" checked={confirmSimilar} onChange={(e) => setConfirmSimilar(e.target.checked)} />This is a different registration; add it anyway</label>
        </div>
      )}
      {err && !similar && <div className="notice" data-tone="reject" role="alert">{err.message}</div>}
      <div className="flex gap-2">
        <button className="btn btn-pen" disabled={!editor.ready || add.isPending || (!!similar && !confirmSimilar)}>{add.isPending ? 'Adding' : 'Add to approved vendors'}</button>
        <button type="button" className="btn" onClick={() => onDone(null)}>Cancel</button>
      </div>
    </form>
  )
}

function AddedNotice({ result, onClose }: { result: AddedVendor; onClose: () => void }) {
  const { vendor, held_invoices_with_gstin: held, same_pan_as: pan } = result
  return (
    <div className="notice m-4 space-y-1" data-tone="approve" role="status">
      <div className="flex justify-between gap-4"><span><b>{vendor.vendor_code} {vendor.legal_name}</b> is now an approved vendor (state {vendor.state_code}).</span>
        <button className="linkish small" onClick={onClose}>Dismiss</button></div>
      {pan.length > 0 && <div className="small">Same PAN as {pan.join(', ')}: the same company registered in another state.</div>}
      {held.length > 0 && (
        <div className="small">Held invoices with this GSTIN, which a reviewer can now look at again:{' '}
          {held.map((h, i) => <Fragment key={h.id}>{i > 0 && ', '}<Link to={`/invoices/${h.id}`}>{h.run_code}</Link></Fragment>)}</div>
      )}
    </div>
  )
}

function VendorStatusForm({ vendor, onDone }: { vendor: Vendor; onDone: (changed: boolean) => void }) {
  const editor = useEditor()
  const [note, setNote] = useState('')
  const blocking = vendor.status === 'ACTIVE'
  const change = useMutation({
    mutationFn: () => api.setVendorStatus(editor.token, vendor.id, { status: blocking ? 'BLOCKED' : 'ACTIVE', changed_by: editor.name, note }),
    onSuccess: () => { editor.remember(); onDone(true) },
  })
  return (
    <form className="p-4 space-y-3 bg-paper border-b border-rule-soft" onSubmit={(e) => { e.preventDefault(); change.mutate() }}>
      <p className="font-semibold">{blocking ? 'Block' : 'Unblock'} {vendor.vendor_code} {vendor.legal_name}</p>
      <p className="small muted">{blocking ? 'New invoices from this vendor will be held at the vendor check until it is unblocked.' : 'Invoices from this vendor will pass the vendor check again.'}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="field"><span>Reason</span><input className="input w-full" value={note} onChange={(e) => setNote(e.target.value)} required minLength={3} autoFocus /></label>
        {editor.fields}
      </div>
      {change.isError && <div className="notice" data-tone="reject" role="alert">{(change.error as ApiError).message}</div>}
      <div className="flex gap-2">
        <button className={blocking ? 'btn btn-reject' : 'btn btn-approve'} data-solid="true" disabled={!editor.ready || note.trim().length < 3 || change.isPending}>{change.isPending ? 'Saving' : blocking ? 'Block vendor' : 'Unblock vendor'}</button>
        <button type="button" className="btn" onClick={() => onDone(false)}>Cancel</button>
      </div>
    </form>
  )
}

function Rules() {
  const q = useQuery({ queryKey: ['config'], queryFn: api.config, staleTime: 60_000 })
  const c = q.data
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Rules in force</h2><span className="small faint">read from the engine</span></div>
      {q.isLoading && <Loading />}
      {q.isError && <ErrorState error={q.error} retry={q.refetch} />}
      {c && (
        <dl className="p-4 space-y-3">
          <Rule name="Buyer">{c.buyer.name}, GSTIN {c.buyer.gstin}. A vendor in state {c.buyer.state_code} must charge CGST and SGST; any other state, IGST.</Rule>
          <Rule name="Tolerance">An invoice may exceed the PO's remaining balance by up to {c.tolerance.percent}% and by less than {money(c.tolerance.amount_paise)}. Both limits must hold. Anything more is held.</Rule>
          <Rule name="Duplicates">The same invoice number from the same vendor is rejected. The same amount within {c.duplicates.window_days} days with a near-identical number is held.</Rule>
          <Rule name="Missing PO number">A PO is suggested only if its score is at least {c.po_inference.min_score} and it leads the next candidate by {c.po_inference.min_margin}. A suggested PO is always held for a person to confirm.</Rule>
          <Rule name="Reading confidence">A field scored below {Math.round(c.confidence.low * 100)}% is treated as unreliable. If it is the invoice number or the total, the invoice is held.</Rule>
          <Rule name="Who decides">The AI model only reads the document. Every approve, hold and reject comes from these fixed rules.</Rule>
        </dl>
      )}
    </section>
  )
}
const Rule = ({ name, children }: { name: string; children: React.ReactNode }) => (<div><dt className="font-semibold">{name}</dt><dd className="muted">{children}</dd></div>)

function AuditTrail() {
  const verify = useQuery({ queryKey: ['audit', 'verify'], queryFn: api.auditVerify })
  const rows = useQuery({ queryKey: ['audit', 'recent'], queryFn: () => api.audit(12) })
  return (
    <section className="sheet">
      <div className="sheet-head">
        <h2>Audit trail</h2>
        {verify.data && (verify.data.ok
          ? <span className="chip" data-tone="approve"><ShieldCheck size={14} aria-hidden />{verify.data.rows_checked} entries, hash chain intact</span>
          : <span className="chip" data-tone="reject"><ShieldAlert size={14} aria-hidden />Chain broken at entry {verify.data.first_bad_id}</span>)}
      </div>
      {rows.isLoading && <Loading />}
      {rows.isError && <ErrorState error={rows.error} retry={rows.refetch} />}
      {rows.data && rows.data.items.length === 0 && <Empty>Nothing has been recorded yet.</Empty>}
      {rows.data && rows.data.items.length > 0 && (
        <table className="ledger">
          <thead><tr><th>When</th><th>Who</th><th>What</th><th>Invoice</th><th>Entry hash</th></tr></thead>
          <tbody>
            {rows.data.items.map((a) => (
              <tr key={a.id}>
                <td className="whitespace-nowrap muted">{dayTime(a.created_at)}</td>
                <td>{a.actor_type === 'HUMAN' ? <b>{a.actor}</b> : <span className="muted">System</span>}</td>
                <td>{ACTION_LABEL[a.action] ?? a.action}{a.to_status ? `: ${a.to_status.toLowerCase()}` : ''}{a.note && <div className="small muted">“{a.note}”</div>}</td>
                <td>{a.run_id ? <Link to={`/invoices/${a.run_id}`}>{a.run_code}</Link> : ''}</td>
                <td className="faint"><code>{a.row_hash}</code></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="px-4 py-2 small faint border-t border-rule-soft">The newest 12 entries. Entries cannot be edited or deleted; each one carries the hash of the one before it.</p>
    </section>
  )
}

function Reset() {
  const queryClient = useQueryClient()
  const [token, setToken] = useState('')
  const [armed, setArmed] = useState(false)
  const reset = useMutation({
    mutationFn: () => api.reset(token),
    onSuccess: () => { setArmed(false); setToken(''); queryClient.invalidateQueries() },
  })
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Demo reset</h2><span className="small muted">for demonstrations only</span></div>
      <div className="p-4 space-y-3">
        <p className="muted max-w-[70ch]">Deletes every processed invoice and the audit trail, then restores the vendors, purchase orders and two seeded invoices. A real accounts-payable system would not offer this.</p>
        {!armed ? <button className="btn" onClick={() => setArmed(true)}><RotateCcw size={15} aria-hidden />Reset demo data</button> : (
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); reset.mutate() }}>
            <label className="field"><span>Admin token</span>
              <input className="input w-64" type="password" value={token} onChange={(e) => setToken(e.target.value)} autoFocus required /></label>
            <button className="btn btn-reject" data-solid="true" disabled={!token || reset.isPending}>{reset.isPending ? 'Resetting' : 'Delete all runs and reset'}</button>
            <button type="button" className="btn" onClick={() => { setArmed(false); reset.reset() }}>Cancel</button>
          </form>
        )}
        {reset.isError && <div className="notice" data-tone="reject" role="alert">{(reset.error as ApiError).message}</div>}
        {reset.isSuccess && <div className="notice" data-tone="approve" role="status">Demo data was reset. {reset.data.seeded_runs} seeded invoices are back in place.</div>}
      </div>
    </section>
  )
}
