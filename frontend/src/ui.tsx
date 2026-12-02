import { Check, CircleSlash, Clock, Minus, RefreshCw, TriangleAlert, X } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Decision, Effect, FinalStatus } from './api'
import { ApiError } from './api'
import { DECISION_TONE, STATUS_TONE, STATUS_WORD, type Tone } from './format'

export function Stamp({ tone, word, sub, size, fresh }: { tone: Tone; word: string; sub?: string; size?: 'sm'; fresh?: boolean }) {
  return (
    <div className="stamp" data-tone={tone} data-size={size} data-fresh={fresh ? 'true' : undefined} role="img" aria-label={`${word}${sub ? ', ' + sub : ''}`}>
      <b>{word}</b>
      {sub && <span>{sub}</span>}
    </div>
  )
}
export const decisionStamp = (d: Decision) => ({ tone: DECISION_TONE[d], word: d === 'APPROVE' ? 'Approved' : d === 'HOLD' ? 'Held for review' : 'Rejected' })

const TONE_ICON = { approve: Check, hold: TriangleAlert, reject: X }
export function StatusChip({ status }: { status: FinalStatus | null }) {
  if (!status) return <span className="chip" data-tone="run"><Clock size={13} aria-hidden />Processing</span>
  const tone = STATUS_TONE[status]
  const Icon = TONE_ICON[tone]
  return <span className="chip" data-tone={tone}><Icon size={13} strokeWidth={2.6} aria-hidden />{STATUS_WORD[status]}</span>
}

/** A stage result. Colour follows what the result does to the invoice, not merely pass or fail. */
export function StageChip({ state, effect }: { state: string; effect?: Effect }) {
  if (state === 'PENDING') return <span className="chip" data-tone="pending">Waiting</span>
  if (state === 'RUNNING') return <span className="chip" data-tone="run"><i className="pulse" aria-hidden />Checking</span>
  if (state === 'SKIPPED') return <span className="chip"><Minus size={13} aria-hidden />Skipped</span>
  if (state === 'PASS') return <span className="chip" data-tone="approve"><Check size={13} strokeWidth={2.6} aria-hidden />Passed</span>
  const tone: Tone = effect === 'REJECT' ? 'reject' : effect === 'HOLD' ? 'hold' : 'approve'
  const Icon = effect === 'REJECT' ? X : TriangleAlert
  const word = effect === 'REJECT' ? 'Failed: reject' : effect === 'HOLD' ? (state === 'WARN' ? 'Needs a person' : 'Failed: hold') : 'Passed with a note'
  return <span className="chip" data-tone={tone}><Icon size={13} strokeWidth={2.4} aria-hidden />{word}</span>
}

export function CheckMark({ status, effect }: { status: string; effect: Effect }) {
  if (status === 'PASS') return <Check size={15} strokeWidth={2.6} className="tone-approve" aria-label="Passed" />
  if (status === 'SKIP') return <CircleSlash size={14} className="faint" aria-label="Not applicable" />
  if (effect === 'REJECT') return <X size={15} strokeWidth={2.6} className="tone-reject" aria-label="Failed" />
  return <TriangleAlert size={14} strokeWidth={2.4} className={effect === 'HOLD' ? 'tone-hold' : 'tone-approve'} aria-label={effect === 'HOLD' ? 'Needs review' : 'Note'} />
}

export function Loading({ lines = 4 }: { lines?: number }) {
  return (
    <div className="p-5 space-y-3" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => <div key={i} className="skeleton h-4" style={{ width: `${88 - i * 12}%` }} />)}
    </div>
  )
}
export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const message = error instanceof ApiError || error instanceof Error ? error.message : 'Something went wrong.'
  return (
    <div className="notice m-4 flex items-center justify-between gap-4" data-tone="reject" role="alert">
      <span>{message}</span>
      {retry && <button className="btn btn-sm" onClick={retry}><RefreshCw size={14} aria-hidden />Try again</button>}
    </div>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="p-8 text-center muted">{children}</div>
}
export function KeyValue({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1">
      {rows.map(([k, v]) => (<div key={k} className="contents"><dt className="muted">{k}</dt><dd>{v}</dd></div>))}
    </dl>
  )
}
