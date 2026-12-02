import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { ApiError, api } from './api'
import { money } from './format'
import { ErrorState, Loading } from './ui'

const NAME_KEY = 'ap-desk-reviewer'

/** One dialog for both decisions, from any screen. A note is always captured; the server re-checks everything. */
export function ReviewDialog({ runId, action: initial, onClose }: { runId: number; action: 'APPROVE' | 'REJECT'; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const queryClient = useQueryClient()
  const detail = useQuery({ queryKey: ['run', runId], queryFn: () => api.run(runId) })
  const [action, setAction] = useState(initial)
  const [reviewer, setReviewer] = useState(() => localStorage.getItem(NAME_KEY) ?? '')
  const [note, setNote] = useState('')
  const [poId, setPoId] = useState<number | null>(null)
  const [confirmOver, setConfirmOver] = useState(false)

  useEffect(() => { ref.current?.showModal() }, [])
  const review = detail.data?.review
  const run = detail.data?.run
  useEffect(() => {
    if (review && poId == null) setPoId(review.po_options.find((p) => p.suggested)?.id ?? review.po_options[0]?.id ?? null)
  }, [review, poId])

  const po = review?.po_options.find((p) => p.id === poId)
  const total = run?.grand_total_paise ?? 0
  const over = po ? Math.max(total - po.remaining_paise, 0) : 0
  const approving = action === 'APPROVE'
  const blocked = approving && review && !review.can_approve

  const submit = useMutation({
    mutationFn: () => api.review(runId, { action, reviewer, note, ...(approving && poId != null ? { po_id: poId, confirm_overage: confirmOver } : {}) }),
    onSuccess: () => {
      localStorage.setItem(NAME_KEY, reviewer.trim())
      for (const key of ['runs', 'run', 'pos', 'kpis', 'audit']) queryClient.invalidateQueries({ queryKey: [key] })
      ref.current?.close()
    },
  })
  const ready = reviewer.trim() && note.trim() && !blocked && (!approving || (poId != null && (over === 0 || confirmOver)))

  return (
    <dialog ref={ref} className="modal" onClose={onClose} aria-labelledby="review-title">
      <form onSubmit={(e) => { e.preventDefault(); if (ready) submit.mutate() }}>
        <div className="sheet-head">
          <h2 id="review-title">Review {run ? `${run.run_code}` : 'invoice'}</h2>
          <button type="button" className="linkish" onClick={() => ref.current?.close()}>Cancel</button>
        </div>
        {detail.isLoading && <Loading />}
        {detail.isError && <ErrorState error={detail.error} retry={detail.refetch} />}
        {run && review && (
          <div className="p-5 space-y-4">
            <p>
              <b>{run.vendor?.legal_name ?? run.vendor_name_on_invoice ?? 'Unknown vendor'}</b>, invoice {run.invoice_number ?? '(no number)'}, {money(run.grand_total_paise)}.
              <span className="muted"> {run.decision_summary}</span>
            </p>
            {!review.can_review ? (
              <div className="notice">This invoice is no longer waiting for review.</div>
            ) : (
              <>
                <div className="seg" role="group" aria-label="Decision">
                  <button type="button" aria-pressed={approving} onClick={() => setAction('APPROVE')}>Approve for payment</button>
                  <button type="button" aria-pressed={!approving} onClick={() => setAction('REJECT')}>Reject and return</button>
                </div>

                {blocked && <div className="notice" data-tone="hold">{review.approve_blocker}</div>}

                {approving && !blocked && (
                  <fieldset>
                    <legend className="font-semibold text-sm mb-1">
                      {review.po_must_be_confirmed ? 'Confirm the purchase order' : 'Purchase order'}
                    </legend>
                    <div className="sheet">
                      {review.po_options.map((p) => (
                        <label key={p.id} className="flex items-start gap-3 px-3 py-2 border-b border-rule-soft last:border-b-0 cursor-pointer">
                          <input type="radio" name="po" className="mt-1" checked={poId === p.id} onChange={() => { setPoId(p.id); setConfirmOver(false) }} />
                          <span className="flex-1">
                            <b>{p.po_number}</b>{p.suggested && <span className="chip ml-2" data-tone="run">{review.po_must_be_confirmed ? 'Suggested' : 'On the invoice'}</span>}
                            <span className="block small muted">{p.description}</span>
                          </span>
                          <span className="small num"><span className="muted">remaining</span><br />{money(p.remaining_paise)}</span>
                        </label>
                      ))}
                    </div>
                    {po && over === 0 && <p className="small muted mt-2">After approval {money(po.remaining_paise - total)} will remain on {po.po_number}.</p>}
                    {po && over > 0 && (
                      <label className="notice mt-2 flex items-start gap-2 cursor-pointer" data-tone="hold">
                        <input type="checkbox" className="mt-1" checked={confirmOver} onChange={(e) => setConfirmOver(e.target.checked)} />
                        <span>This invoice is <b>{money(over)}</b> more than the {money(po.remaining_paise)} left on {po.po_number}. I confirm approving over the PO balance.</span>
                      </label>
                    )}
                  </fieldset>
                )}
                {!approving && <p className="small muted">An email to the vendor is drafted from your note. Nothing is sent automatically.</p>}

                <label className="field"><span>Your name</span>
                  <input className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} maxLength={80} autoComplete="name" required />
                </label>
                <label className="field"><span>{approving ? 'Why this can be paid' : 'Reason for the vendor'}</span>
                  <textarea className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} required
                            placeholder={approving ? 'For example: confirmed with the facilities team, November housekeeping.' : 'For example: quantity is more than the PO allows. Please re-invoice.'} />
                </label>
                {submit.isError && <div className="notice" data-tone="reject" role="alert">{(submit.error as ApiError).message}</div>}
                <div className="flex justify-end gap-2 pt-1">
                  <button type="button" className="btn" onClick={() => ref.current?.close()}>Cancel</button>
                  <button type="submit" className={approving ? 'btn btn-approve' : 'btn btn-reject'} data-solid="true" disabled={!ready || submit.isPending}>
                    {submit.isPending ? 'Saving' : approving ? 'Approve for payment' : 'Reject and return'}
                  </button>
                </div>
              </>
            )}
          </div>
        )}
      </form>
    </dialog>
  )
}
