import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, RotateCcw, ShieldAlert, ShieldCheck } from 'lucide-react'
import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, api } from '../api'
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
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Purchase orders</h2><span className="small muted">Billed and remaining are recalculated from approved invoices every time</span></div>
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

function Vendors() {
  const q = useQuery({ queryKey: ['vendors'], queryFn: api.vendors, staleTime: 60_000 })
  return (
    <section className="sheet">
      <div className="sheet-head"><h2>Approved vendors</h2></div>
      {q.isLoading && <Loading />}
      {q.isError && <ErrorState error={q.error} retry={q.refetch} />}
      {q.data && (
        <table className="ledger">
          <thead><tr><th>Code</th><th>Legal name</th><th>GSTIN</th><th>State</th></tr></thead>
          <tbody>
            {q.data.items.map((v) => (
              <tr key={v.id}><td className="font-semibold">{v.vendor_code}</td>
                <td>{v.legal_name}<div className="small muted">{v.contact_email}</div></td>
                <td className="whitespace-nowrap">{v.gstin}</td><td>{v.state_code}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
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
