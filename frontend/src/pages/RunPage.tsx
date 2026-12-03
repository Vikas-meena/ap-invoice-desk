import { useMutation, useQuery } from '@tanstack/react-query'
import { FileUp, ScanLine } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError, api, type StartedRun } from '../api'
import { FALLBACK_WHY, READER_PHRASE, STATUS_TONE, money, seconds } from '../format'
import { ReviewDialog } from '../ReviewDialog'
import { StageSlip } from '../StageSlip'
import { ErrorState, Loading, Stamp, decisionStamp } from '../ui'
import { useRunStream } from '../useRunStream'

const DEFAULT_MAX_BYTES = 10 * 1024 * 1024
const mb = (bytes: number) => `${Math.round(bytes / (1024 * 1024))} MB`

export function RunPage() {
  const [params, setParams] = useSearchParams()
  const runId = params.get('run') ? Number(params.get('run')) : null
  const [activeSample, setActiveSample] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [over, setOver] = useState(false)
  const [reviewing, setReviewing] = useState<'APPROVE' | 'REJECT' | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const slip = useRef<HTMLElement>(null)
  useEffect(() => {                                   // on a narrow screen the slip is below the sample list
    const el = slip.current
    if (runId != null && el && el.getBoundingClientRect().top > window.innerHeight * 0.6) el.scrollIntoView({ block: 'start' })
  }, [runId])

  const samples = useQuery({ queryKey: ['samples'], queryFn: api.samples, staleTime: Infinity })
  const config = useQuery({ queryKey: ['config'], queryFn: api.config, staleTime: 60_000 })
  const maxBytes = config.data?.limits.max_upload_bytes ?? DEFAULT_MAX_BYTES     // 4 MB on Vercel, 10 MB elsewhere
  const stream = useRunStream(runId)
  const busy = stream.phase === 'waiting' || stream.phase === 'running'
  const detail = useQuery({ queryKey: ['run', runId], queryFn: () => api.run(runId!), enabled: runId != null && stream.phase === 'done' })

  const onStarted = (r: StartedRun) => { setProblem(null); setParams({ run: String(r.run_id) }) }
  const onFailed = (e: unknown) => setProblem(e instanceof ApiError ? e.message : 'The invoice could not be started.')
  const startSample = useMutation({ mutationFn: api.startSample, onSuccess: onStarted, onError: onFailed })
  const startUpload = useMutation({ mutationFn: api.startUpload, onSuccess: onStarted, onError: onFailed })
  const starting = startSample.isPending || startUpload.isPending

  const upload = (file: File | undefined) => {
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf') return setProblem(`${file.name} is not a PDF. Choose a PDF invoice.`)
    if (file.size > maxBytes) return setProblem(`${file.name} is larger than ${mb(maxBytes)}.`)
    setActiveSample(null)
    startUpload.mutate(file)
  }

  const extract = stream.stages[2]
  const reader = extract.details?.source as string | undefined
  const fallback = extract.details?.fallback_reason as string | undefined
  const finalStatus = detail.data?.run.final_status ?? stream.result?.final_status
  const reviewed = detail.data?.run.reviewed_by

  return (
    <div className="grid gap-6 lg:grid-cols-[23rem_1fr] items-start">
      <section aria-labelledby="start-title" className="space-y-4">
        <h1 id="start-title">Process an invoice</h1>
        <div className="dropzone" data-over={over}
             onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
             onDrop={(e) => { e.preventDefault(); setOver(false); if (!busy && !starting) upload(e.dataTransfer.files[0]) }}>
          <FileUp size={22} aria-hidden className="muted" />
          <div>Drop a PDF invoice here</div>
          <button className="btn btn-pen" disabled={busy || starting} onClick={() => fileInput.current?.click()}>Choose a PDF</button>
          <div className="small faint">One file, up to {mb(maxBytes)}. Text PDFs and scans both work.</div>
          <input ref={fileInput} type="file" accept="application/pdf,.pdf" hidden
                 onChange={(e) => { upload(e.target.files?.[0]); e.target.value = '' }} />
        </div>
        {problem && <div className="notice" data-tone="reject" role="alert">{problem}</div>}

        <div className="sheet">
          <div className="sheet-head"><h2>Or run a sample invoice</h2><span className="small faint">in this order</span></div>
          {samples.isLoading && <Loading lines={5} />}
          {samples.isError && <ErrorState error={samples.error} retry={samples.refetch} />}
          {samples.data?.items.map((s) => (
            <button key={s.id} className="sample" disabled={busy || starting} data-active={activeSample === s.id && runId != null}
                    onClick={() => { setActiveSample(s.id); startSample.mutate(s.id) }}>
              <b>{s.id}</b>
              <span>
                {s.title}
                <span className="block small muted">
                  {s.label}{s.scan && <span className="ml-2 inline-flex items-center gap-1"><ScanLine size={12} aria-hidden />scanned image</span>}
                </span>
              </span>
              <span className="small num">{money(s.total_paise)}</span>
            </button>
          ))}
        </div>
      </section>

      <section ref={slip} aria-labelledby="slip-title" className="sheet scroll-mt-3" aria-live="polite">
        <div className="sheet-head">
          <div>
            <h2 id="slip-title">{stream.runCode ? `${stream.runCode}: ${stream.fileName}` : 'Nine checks, in order'}</h2>
            <div className="small muted">
              {stream.phase === 'idle' && !starting && 'Choose an invoice. Each check reports here as it finishes.'}
              {stream.phase === 'idle' && starting && (config.data?.pipeline_mode === 'inline'
                ? 'Reading and checking the invoice on the server. A scanned page can take up to half a minute.'
                : 'Sending the invoice.')}
              {stream.phase === 'waiting' && 'Waiting for the worker to pick it up.'}
              {stream.phase === 'running' && (stream.reconnecting ? 'Connection lost. Reconnecting; no stage will be missed.' : 'Checking now.')}
              {stream.phase === 'done' && `Finished in ${seconds(stream.result?.duration_ms)}.`}
              {stream.phase === 'error' && (stream.error ?? 'The run stopped unexpectedly.')}
              {reader && <> Read by {READER_PHRASE[reader]}{fallback && FALLBACK_WHY[fallback] ? ` (${FALLBACK_WHY[fallback]})` : ''}.</>}
            </div>
          </div>
          {runId != null && !busy && <button className="btn btn-sm" onClick={() => { setActiveSample(null); setParams({}) }}>Clear</button>}
        </div>

        <StageSlip key={runId ?? 'idle'} stages={stream.stages} openFlagged={stream.phase === 'done'} />

        {stream.phase === 'done' && stream.result && (
          <div className="border-t-2 border-ink p-5 grid gap-5 sm:grid-cols-[auto_1fr] items-center">
            <div className="px-3 py-2 justify-self-center">
              {reviewed && finalStatus && finalStatus !== 'HELD'
                ? <Stamp tone={STATUS_TONE[finalStatus]} word={finalStatus === 'APPROVED' ? 'Approved' : 'Rejected'} sub={`by ${reviewed}`} />
                : <Stamp {...decisionStamp(stream.result.system_decision)} sub="by the rules" fresh />}
            </div>
            <div className="space-y-3">
              <p className="text-[1.05rem] font-semibold">{stream.result.summary}</p>
              {stream.result.reasons.length > 1 && (
                <ul className="space-y-1">
                  {stream.result.reasons.map((r, i) => (
                    <li key={i} className="small"><span className="muted">{r.stage}: </span>{r.message}</li>
                  ))}
                </ul>
              )}
              <div className="flex flex-wrap gap-2">
                <Link className="btn" to={`/invoices/${runId}`}>Open the invoice</Link>
                {finalStatus === 'HELD' && detail.data?.review.can_review && (
                  <>
                    <button className="btn btn-approve" onClick={() => setReviewing('APPROVE')}>Approve for payment</button>
                    <button className="btn btn-reject" onClick={() => setReviewing('REJECT')}>Reject and return</button>
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </section>
      {reviewing && runId != null && <ReviewDialog runId={runId} action={reviewing} onClose={() => setReviewing(null)} />}
    </div>
  )
}
