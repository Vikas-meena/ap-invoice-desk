import { ChevronRight } from 'lucide-react'
import { useState } from 'react'
import type { Check } from './api'
import { FALLBACK_WHY, READER, STAGE_ABOUT, money, seconds } from './format'
import { CheckMark, KeyValue, StageChip, StatusChip } from './ui'
import type { SlipStage } from './useRunStream'

/** The routing slip: nine desks the invoice passes, one line each, with the working shown on request. */
export function StageSlip({ stages, openFlagged = false }: { stages: SlipStage[]; openFlagged?: boolean }) {
  const [open, setOpen] = useState<Record<number, boolean>>({})
  return (
    <ol className="slip">
      {stages.map((s) => {
        const done = s.state !== 'PENDING' && s.state !== 'RUNNING'
        const flagged = s.state === 'WARN' || s.state === 'FAIL'
        const isOpen = open[s.stage_no] ?? (openFlagged && flagged)
        return (
          <li key={s.stage_no} className="slip-row" data-state={s.state} data-done={done}>
            <div className="slip-no" aria-hidden>{s.stage_no}</div>
            <div className="min-w-0">
              {done && s.state !== 'SKIPPED' ? (
                <button className="slip-toggle slip-title" aria-expanded={isOpen}
                        onClick={() => setOpen((o) => ({ ...o, [s.stage_no]: !isOpen }))}>
                  {s.title}<ChevronRight size={15} aria-hidden />
                </button>
              ) : <div className="slip-title">{s.title}</div>}
              <div className={done ? 'muted' : 'faint'}>{done || s.state === 'RUNNING' ? s.message ?? STAGE_ABOUT[s.stage_no - 1] : STAGE_ABOUT[s.stage_no - 1]}</div>
            </div>
            <div className="flex flex-col items-end gap-1">
              {s.stage_no === 9 && done && s.details?.final_status
                ? <StatusChip status={s.details.final_status} /> : <StageChip state={s.state} effect={s.effect} />}
              {done && s.state !== 'SKIPPED' && <span className="small faint">{seconds(s.duration_ms)}</span>}
            </div>
            {isOpen && done && <div className="slip-detail"><Working stage={s} /></div>}
          </li>
        )
      })}
    </ol>
  )
}

function Checks({ checks }: { checks: Check[] }) {
  return (
    <div>
      {checks.map((c, i) => (
        <div key={i} className="check-line">
          <span className="pt-[3px]"><CheckMark status={c.status} effect={c.effect} /></span>
          <span>{c.message}</span>
        </div>
      ))}
    </div>
  )
}

function Working({ stage }: { stage: SlipStage }) {
  const d = stage.details ?? {}
  const checks: Check[] = d.checks ?? []
  switch (stage.stage_no) {
    case 1:
      return <KeyValue rows={[['File size', `${Math.round((d.bytes ?? 0) / 1024)} KB`], ['Pages', d.pages], ['SHA-256', <code className="break-all">{d.sha256}</code>]]} />
    case 2:
      return <KeyValue rows={[['Kind of PDF', d.read_path === 'SCANNED' ? 'Scan: no usable text layer' : 'Has a text layer'],
                              ['Characters found', (d.pages ?? []).map((p: any) => p.chars).join(', ') || '0']]} />
    case 3:
      return (
        <KeyValue rows={[
          ['Read by', READER[d.source] ?? d.source ?? 'nothing'],
          ...(d.model_id ? [['Model', `${d.model_id}, ${d.model_calls} call${d.model_calls === 1 ? '' : 's'}`] as [string, string]] : []),
          ...(d.fallback_reason ? [['Model not used', FALLBACK_WHY[d.fallback_reason] ?? d.fallback_reason] as [string, string]] : []),
          ['Second reader', d.ocr_crosscheck ? 'Tesseract OCR read the page as a cross-check' : 'none for this run'],
          ['Fields flagged', (d.flagged ?? []).length ? d.flagged.join(', ') : 'none'],
          ['Time to read', seconds(d.latency_ms)],
        ]} />
      )
    case 7:
      return (
        <div className="space-y-2">
          <Checks checks={checks} />
          {(d.candidates ?? []).length > 0 && (
            <table className="ledger">
              <thead><tr><th>Candidate PO</th><th className="num">Amount fit</th><th className="num">Line match</th><th className="num">Date fit</th><th className="num">Score</th></tr></thead>
              <tbody>
                {d.candidates.map((c: any) => (
                  <tr key={c.po}><td>{c.po}</td><td className="num">{c.amount_fit.toFixed(2)}</td><td className="num">{c.line_similarity.toFixed(2)}</td>
                    <td className="num">{c.date_fit.toFixed(2)}</td><td className="num"><b>{c.score.toFixed(2)}</b></td></tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )
    case 8:
      return (
        <div className="space-y-2">
          <Checks checks={checks} />
          <KeyValue rows={[
            ['Purchase order', `${d.po} (value ${money(d.po_total)})`], ['Remaining before', money(d.po_remaining_before)],
            ['This invoice', money(d.invoice_total)], ['Remaining after', money(d.po_remaining_after)],
            ['Tolerance', `up to ${d.tolerance_percent}% of the balance and under ${money(d.tolerance_amount)}`],
          ]} />
        </div>
      )
    default:
      return checks.length ? <Checks checks={checks} /> : <span className="muted">{stage.message}</span>
  }
}
