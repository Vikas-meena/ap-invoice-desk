import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Kpis } from '../api'
import { READER_SHORT, dayTime, money, percent, seconds } from '../format'
import { ReviewDialog } from '../ReviewDialog'
import { Empty, ErrorState, Loading, StatusChip } from '../ui'

const FILTERS = [['', 'All'], ['HELD', 'Needs review'], ['APPROVED', 'Approved'], ['REJECTED', 'Rejected']] as const
const PAGE = 25

export function DashboardPage() {
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const q = params.get('q') ?? ''
  const offset = Number(params.get('offset') ?? 0)
  const [typed, setTyped] = useState(q)
  const [reviewing, setReviewing] = useState<{ id: number; action: 'APPROVE' | 'REJECT' } | null>(null)
  const navigate = useNavigate()

  const set = (change: Record<string, string>) => {
    const next = new URLSearchParams(params)
    Object.entries(change).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)))
    if (!('offset' in change)) next.delete('offset')
    setParams(next, { replace: true })
  }
  useEffect(() => {
    const t = window.setTimeout(() => { if (typed !== q) set({ q: typed }) }, 250)
    return () => window.clearTimeout(t)
  })

  const kpis = useQuery({ queryKey: ['kpis'], queryFn: api.kpis, refetchInterval: 10_000 })
  const runs = useQuery({
    queryKey: ['runs', status, q, offset], queryFn: () => api.runs({ status, q, limit: PAGE, offset }),
    placeholderData: keepPreviousData, refetchInterval: 10_000,
  })

  return (
    <div className="space-y-5">
      <h1>All invoices</h1>
      <div className="sheet">
        {kpis.isLoading && <Loading lines={3} />}
        {kpis.isError && <ErrorState error={kpis.error} retry={kpis.refetch} />}
        {kpis.data && <Tally k={kpis.data} onFilter={(s) => set({ status: s })} />}
      </div>

      <div className="sheet">
        <div className="sheet-head flex-wrap">
          <div className="seg" role="group" aria-label="Filter by status">
            {FILTERS.map(([value, label]) => (
              <button key={value} aria-pressed={status === value} onClick={() => set({ status: value })}>
                {label}{value === 'HELD' && kpis.data ? ` (${kpis.data.awaiting_review})` : ''}
              </button>
            ))}
          </div>
          <label className="relative">
            <span className="sr-only">Search invoices</span>
            <Search size={15} className="absolute left-2.5 top-1/2 -translate-y-1/2 faint" aria-hidden />
            <input className="input pl-8 w-72" placeholder="Vendor, invoice number or run" value={typed} onChange={(e) => setTyped(e.target.value)} />
          </label>
        </div>
        {runs.isLoading && <Loading lines={6} />}
        {runs.isError && <ErrorState error={runs.error} retry={runs.refetch} />}
        {runs.data && runs.data.items.length === 0 && (
          <Empty>{status || q ? 'No invoice matches this filter.' : <>No invoices yet. <Link to="/">Process the first one.</Link></>}</Empty>
        )}
        {runs.data && runs.data.items.length > 0 && (
          <div className="overflow-x-auto">
            <table className="ledger">
              <thead>
                <tr><th>Run</th><th>Received</th><th>Vendor and invoice</th><th className="num">Amount</th><th>Status</th><th>Why</th><th><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody>
                {runs.data.items.map((r) => (
                  <tr key={r.id} className="rowlink" onClick={() => navigate(`/invoices/${r.id}`)}>
                    <td className="whitespace-nowrap">
                      <Link to={`/invoices/${r.id}`} onClick={(e) => e.stopPropagation()} className="font-semibold">{r.run_code}</Link>
                      {r.source === 'SEED' && <div className="small faint">seeded history</div>}
                    </td>
                    <td className="whitespace-nowrap muted">{dayTime(r.created_at)}<div className="small faint">{seconds(r.duration_ms)}{r.extraction_source ? `, ${READER_SHORT[r.extraction_source]}` : ''}</div></td>
                    <td>{r.vendor_name ?? <span className="muted">Vendor not identified</span>}
                      <div className="small muted">{r.invoice_number ?? 'no invoice number'}{r.po_number ? `, ${r.po_number}` : ''}</div></td>
                    <td className="num">{money(r.grand_total_paise)}</td>
                    <td className="whitespace-nowrap">
                      <StatusChip status={r.final_status} />
                      {r.reviewed_by && <div className="small muted mt-1">by {r.reviewed_by}, after a hold</div>}
                      {!r.reviewed_by && r.final_status && r.final_status !== 'HELD' && <div className="small faint mt-1">by the rules</div>}
                      {r.superseded_by_code && <div className="small muted mt-1">re-checked as {r.superseded_by_code}</div>}
                    </td>
                    <td className="max-w-[26rem]">{r.main_reason?.message ?? <span className="muted">Every check passed.</span>}</td>
                    <td className="whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      {r.can_review && (
                        <div className="flex gap-1.5 justify-end">
                          <button className="btn btn-sm btn-approve" onClick={() => setReviewing({ id: r.id, action: 'APPROVE' })}>Approve</button>
                          <button className="btn btn-sm btn-reject" onClick={() => setReviewing({ id: r.id, action: 'REJECT' })}>Reject</button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {runs.data && runs.data.total > PAGE && (
          <div className="flex items-center justify-between px-4 py-3 border-t border-rule small">
            <span className="muted">{offset + 1} to {Math.min(offset + PAGE, runs.data.total)} of {runs.data.total}</span>
            <span className="flex gap-2">
              <button className="btn btn-sm" disabled={offset === 0} onClick={() => set({ offset: String(Math.max(offset - PAGE, 0)) })}>Newer</button>
              <button className="btn btn-sm" disabled={offset + PAGE >= runs.data.total} onClick={() => set({ offset: String(offset + PAGE) })}>Older</button>
            </span>
          </div>
        )}
      </div>
      {reviewing && <ReviewDialog runId={reviewing.id} action={reviewing.action} onClose={() => setReviewing(null)} />}
    </div>
  )
}

/** Where every invoice ended up, as one bar and three lines, then how the desk is performing. */
function Tally({ k, onFilter }: { k: Kpis; onFilter: (status: string) => void }) {
  const total = k.total_runs || 1
  const rows = [
    ['APPROVED', 'approve', 'Approved', k.by_status.APPROVED, k.approved_value_paise],
    ['HELD', 'hold', 'Waiting for a person', k.by_status.HELD, k.held_value_paise],
    ['REJECTED', 'reject', 'Rejected', k.by_status.REJECTED, k.rejected_value_paise],
  ] as const
  const local = (k.extraction_sources.NATIVE_REGEX ?? 0) + (k.extraction_sources.OCR_REGEX ?? 0)
  const model = (k.extraction_sources.NATIVE_LLM ?? 0) + (k.extraction_sources.VISION_LLM ?? 0)
  return (
    <div className="grid gap-6 p-5 lg:grid-cols-[1.25fr_1fr]">
      <div>
        <div className="flex h-3 rounded-[1px] overflow-hidden bg-rule-soft" role="img"
             aria-label={`${k.by_status.APPROVED} approved, ${k.by_status.HELD} waiting, ${k.by_status.REJECTED} rejected`}>
          <i className="bg-approve" style={{ width: `${(k.by_status.APPROVED / total) * 100}%` }} />
          <i className="bg-hold" style={{ width: `${(k.by_status.HELD / total) * 100}%` }} />
          <i className="bg-reject" style={{ width: `${(k.by_status.REJECTED / total) * 100}%` }} />
        </div>
        <table className="w-full mt-3">
          <tbody>
            {rows.map(([status, tone, label, count, value]) => (
              <tr key={status}>
                <td className="py-1 w-12 text-2xl font-bold [font-stretch:80%]"><span className={`tone-${tone}`}>{count}</span></td>
                <td className="py-1"><button className="linkish" onClick={() => onFilter(status)}>{label}</button></td>
                <td className="py-1 num muted">{money(value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 content-start lg:border-l lg:border-rule lg:pl-6">
        <div><dt className="small muted">Invoices processed</dt><dd className="text-xl font-bold">{k.total_runs}{k.seeded_runs > 0 && <span className="small faint font-normal"> incl. {k.seeded_runs} seeded</span>}{k.rechecked_runs > 0 && <span className="small faint font-normal">; {k.rechecked_runs} held run{k.rechecked_runs === 1 ? '' : 's'} replaced by a re-check</span>}</dd></div>
        <div><dt className="small muted">Approved without a person</dt><dd className="text-xl font-bold">{percent(k.auto_approval_rate) || 'none yet'}</dd></div>
        <div><dt className="small muted">Median time per invoice</dt><dd className="text-xl font-bold">{seconds(k.median_duration_ms) || 'none yet'}</dd></div>
        <div><dt className="small muted">Decided by a reviewer</dt><dd className="text-xl font-bold">{k.reviewed_by_person}</dd></div>
        <div className="col-span-2 small muted">Read by the AI model: {model}. Read by the local reader: {local}.</div>
      </dl>
    </div>
  )
}
