import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useReducer } from 'react'
import type { Decision, FinalStatus, Reason, Stage } from './api'
import { STAGE_TITLES } from './format'

export type SlipStage = Partial<Stage> & { stage_no: number; title: string; state: 'PENDING' | 'RUNNING' | Stage['status'] }
export type RunResult = { run_code: string; system_decision: Decision; final_status: FinalStatus; summary: string; reasons: Reason[]; duration_ms: number }
export type RunStream = {
  phase: 'idle' | 'waiting' | 'running' | 'done' | 'error'
  runCode?: string; fileName?: string; stages: SlipStage[]; result?: RunResult; error?: string; reconnecting: boolean
}
type Action = { type: string; payload?: any }

const blank = (): SlipStage[] => STAGE_TITLES.map((title, i) => ({ stage_no: i + 1, title, state: 'PENDING' }))
const initial = (phase: RunStream['phase']): RunStream => ({ phase, stages: blank(), reconnecting: false })
const patch = (s: RunStream, no: number, change: Partial<SlipStage>): SlipStage[] =>
  s.stages.map((st) => (st.stage_no === no ? { ...st, ...change } : st))

function reducer(s: RunStream, a: Action): RunStream {
  const p = a.payload
  switch (a.type) {
    case 'reset': return initial(p)
    case 'lost': return s.phase === 'done' || s.phase === 'error' ? s : { ...s, reconnecting: true }
    case 'run.started': return { ...s, phase: 'running', runCode: p.run_code, fileName: p.file_name, reconnecting: false }
    case 'stage.started': return { ...s, phase: 'running', reconnecting: false, stages: patch(s, p.stage_no, { state: 'RUNNING' }) }
    case 'stage.completed': return { ...s, reconnecting: false, stages: patch(s, p.stage_no, { ...p, state: p.status }) }
    case 'run.completed': return { ...s, phase: 'done', result: p, reconnecting: false }
    case 'run.error': return { ...s, phase: 'error', error: p.message, reconnecting: false }
    default: return s
  }
}

/** The rule stages finish in a few milliseconds each. Completed stages are revealed at least this far apart
 *  so a person can follow them. Display pacing only: the durations shown are the server's real ones. */
const REVEAL_GAP_MS = 350

export function useRunStream(runId: number | null): RunStream {
  const [state, dispatch] = useReducer(reducer, initial('idle'))
  const queryClient = useQueryClient()

  useEffect(() => {
    if (runId == null) { dispatch({ type: 'reset', payload: 'idle' }); return }
    dispatch({ type: 'reset', payload: 'waiting' })
    const source = new EventSource(`/api/runs/${runId}/events`)
    const pending: Action[] = []
    let timer: number | undefined
    let lastReveal = 0
    let closed = false

    const drain = () => {
      timer = undefined
      while (pending.length && !closed) {
        const wait = pending[0].type === 'stage.completed' || pending[0].type === 'run.completed'
          ? REVEAL_GAP_MS - (performance.now() - lastReveal) : 0
        if (wait > 0) { timer = window.setTimeout(drain, wait); return }
        const next = pending.shift()!
        if (next.type === 'stage.completed') lastReveal = performance.now()
        dispatch(next)
        if (next.type === 'run.completed') {
          for (const key of ['runs', 'pos', 'kpis', 'audit']) queryClient.invalidateQueries({ queryKey: [key] })
        }
      }
    }
    const on = (name: string) => source.addEventListener(name, (e) => {
      pending.push({ type: name, payload: JSON.parse((e as MessageEvent).data) })
      if (name === 'run.completed' || name === 'run.error') source.close()   // otherwise the browser reconnects
      if (timer === undefined) drain()
    })
    ;['run.started', 'stage.started', 'stage.completed', 'run.completed', 'run.error'].forEach(on)
    source.onerror = () => { if (source.readyState !== EventSource.CLOSED) dispatch({ type: 'lost' }) }

    return () => { closed = true; source.close(); if (timer !== undefined) window.clearTimeout(timer) }
  }, [runId, queryClient])

  return state
}
