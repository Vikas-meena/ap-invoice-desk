// One typed door to the backend. Amounts are integer paise everywhere; formatting happens in format.ts.

export type Decision = 'APPROVE' | 'HOLD' | 'REJECT'
export type FinalStatus = 'APPROVED' | 'HELD' | 'REJECTED'
export type Effect = 'NONE' | 'HOLD' | 'REJECT'
export type StageStatus = 'PASS' | 'WARN' | 'FAIL' | 'SKIPPED'

export type Check = { id: string; code: string; status: 'PASS' | 'WARN' | 'FAIL' | 'SKIP'; effect: Effect; message: string; data?: Record<string, any> }
export type Stage = {
  stage_no: number; stage_key: string; title: string; status: StageStatus; effect: Effect
  reason_code: string; message: string; duration_ms: number; details: { checks?: Check[]; [k: string]: any }
}
export type Reason = { code: string; stage_no: number; stage: string; effect: Effect; status: string; message: string }
export type EmailDraft = { to: string; subject: string; body: string; template: string }
export type PoOption = { id: number; po_number: string; description: string; total_paise: number; remaining_paise: number; suggested: boolean }
export type ReviewOptions = { can_review: boolean; can_approve: boolean; approve_blocker: string | null; po_must_be_confirmed: boolean; po_options: PoOption[] }
export type Field = { name: string; value: string | null; clarity: string | null; evidence: string | null; confidence: number | null; band: 'HIGH' | 'MEDIUM' | 'LOW' | null; source: string; flagged: boolean }
export type LineItem = { description: string; hsn_sac: string | null; quantity: string | null; unit: string | null; unit_price: string | null; amount: string | null }
export type AuditRow = { id: number; created_at: string; actor_type: 'SYSTEM' | 'HUMAN'; actor: string; action: string; from_status: string | null; to_status: string | null; note: string | null; payload: Record<string, any>; run_id?: number | null; run_code?: string | null; row_hash?: string }

export type RunCore = {
  id: number; run_code: string; source: 'UPLOAD' | 'SAMPLE' | 'SEED'; sample_id: string | null; file_name: string
  state: string; invoice_number: string | null; invoice_date: string | null; grand_total_paise: number | null
  system_decision: Decision | null; final_status: FinalStatus | null; extraction_source: string | null
  duration_ms: number | null; created_at: string; reviewed_by: string | null; reviewed_at: string | null
}
export type RunSummary = RunCore & { vendor_name: string | null; po_number: string | null; po_match_type: string | null; main_reason: { code: string; message: string } | null; can_review: boolean; superseded_by: number | null; superseded_by_code: string | null }
export type RunLink = { id: number; run_code: string; final_status: FinalStatus | null }
export type RunDetail = {
  run: RunCore & {
    page_count: number; read_path: string | null; extractor_model: string | null; fallback_reason: string | null
    taxable_paise: number | null; tax_paise: number | null; decision_summary: string | null; review_note: string | null
    vendor_name_on_invoice: string | null; vendor_gstin_on_invoice: string | null
    recheck_of: RunLink | null; superseded_by: RunLink | null; can_recheck: boolean
    vendor: { id: number; code: string; legal_name: string; gstin: string; contact_email: string } | null
    po: { id: number; po_number: string; match_type: string | null; score: number | null; description: string; total_paise: number; billed_paise: number; remaining_paise: number } | null
  }
  fields: Field[]; line_items: LineItem[]; extras: Record<string, string | null>; stages: Stage[]; reasons: Reason[]
  duplicates: Record<string, any>[]; email_draft: EmailDraft | null; review: ReviewOptions; audit: AuditRow[]
  page_images: string[]; pdf_url: string
}
export type Sample = { id: string; label: string; title: string; file_name: string; scan: boolean; expected_decision: Decision; total_paise: number }
export type PurchaseOrder = {
  id: number; po_number: string; vendor_code: string; vendor_name: string; po_date: string; description: string; status: string
  total_paise: number; billed_paise: number; remaining_paise: number; invoices_billed: number
}
export type PoInvoice = { id: number; run_code: string; invoice_number: string | null; invoice_date: string | null; grand_total_paise: number | null; final_status: FinalStatus; po_match_type: string | null; counts_against_balance: boolean }
export type Vendor = { id: number; vendor_code: string; legal_name: string; gstin: string; state_code: string; contact_email: string; payment_terms_days: number; status: string }
export type Kpis = {
  total_runs: number; by_decision: Record<Decision, number>; by_status: Record<FinalStatus, number>
  auto_approval_rate: number | null; awaiting_review: number; reviewed_by_person: number; in_progress: number; seeded_runs: number; rechecked_runs: number
  approved_value_paise: number; held_value_paise: number; rejected_value_paise: number; median_duration_ms: number | null
  extraction_sources: Record<string, number>
}
export type Extraction = { mode: string; provider: string | null; model_id: string | null; api_key_present: boolean; model_in_use: boolean; model_paused: boolean; ocr_available: boolean; ocr_crosscheck: boolean }
export type Config = {
  buyer: { name: string; gstin: string; state_code: string }
  tolerance: { percent: number; amount_paise: number }
  duplicates: { window_days: number; max_edit_distance: number }
  confidence: { high: number; low: number }
  po_inference: { min_score: number; min_margin: number; weights: { amount: number; lines: number; date: number } }
  extraction: Extraction
  limits: { max_upload_bytes: number; max_pages: number }
  pipeline_mode: 'worker' | 'inline'
}
export type NewVendor = { legal_name: string; gstin: string; contact_email: string; payment_terms_days: number; added_by: string; note: string; confirm_similar_name?: boolean }
export type AddedVendor = { vendor: Vendor; same_pan_as: string[]; held_invoices_with_gstin: { id: number; run_code: string; invoice_number: string | null; grand_total_paise: number | null }[] }
export type PlannedPo = { po_number: string; action: 'CREATE' | 'UPDATE' | 'UNCHANGED'; rows: number[]; vendor_code: string; vendor_name: string; po_date: string; description: string; gst_rate: number; total_paise: number; status: string; line_count: number; changes: string[]; billed_paise: number }
export type ImportProblem = { row: number; po_number: string | null; message: string }
export type ImportResult = { rows: number; pos: PlannedPo[]; counts: { CREATE: number; UPDATE: number; UNCHANGED: number }; errors: ImportProblem[]; warnings: ImportProblem[]; ok: boolean; applied: boolean }
export type ReviewResult = { run_id: number; final_status: FinalStatus; reviewed_by: string; po: { po_number: string; remaining_before_paise: number; remaining_after_paise: number } | null; over_balance_by_paise: number; email_draft: EmailDraft | null }
export type StartedRun = { run_id: number; run_code: string; file_name: string; events_url: string }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public data?: Record<string, any>) { super(message) }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, init)
  } catch {
    throw new ApiError(0, 'NETWORK', 'The server could not be reached. Check that it is running, then try again.')
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    const e = body?.error
    throw new ApiError(res.status, e?.code ?? 'HTTP_ERROR', e?.message ?? `The server answered ${res.status}.`, e?.data)
  }
  return body as T
}
const json = (body: unknown, headers: Record<string, string> = {}): RequestInit =>
  ({ method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body) })

export const api = {
  health: () => call<{ ok: boolean; extraction: Extraction; counts: Record<string, number> }>('/api/health'),
  config: () => call<Config>('/api/config'),
  samples: () => call<{ items: Sample[] }>('/api/samples'),
  startSample: (sample_id: string) => call<StartedRun>('/api/runs', json({ sample_id })),
  startUpload: (file: File) => { const form = new FormData(); form.append('file', file); return call<StartedRun>('/api/runs', { method: 'POST', body: form }) },
  runs: (p: { status?: string; q?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    Object.entries(p).forEach(([k, v]) => { if (v !== undefined && v !== '') qs.set(k, String(v)) })
    return call<{ total: number; items: RunSummary[] }>(`/api/runs?${qs}`)
  },
  run: (id: number) => call<RunDetail>(`/api/runs/${id}`),
  review: (id: number, body: { action: 'APPROVE' | 'REJECT'; reviewer: string; note: string; po_id?: number; confirm_overage?: boolean }) =>
    call<ReviewResult>(`/api/runs/${id}/review`, json(body)),
  recheck: (id: number, body: { requested_by: string; note: string }) => call<StartedRun>(`/api/runs/${id}/recheck`, json(body)),
  importPos: (file: File, opts: { dryRun: boolean; importedBy?: string; note?: string; token?: string }) => {
    const form = new FormData()
    form.append('file', file); form.append('dry_run', String(opts.dryRun))
    if (opts.importedBy) form.append('imported_by', opts.importedBy)
    if (opts.note) form.append('note', opts.note)
    return call<ImportResult>('/api/purchase-orders/import', { method: 'POST', body: form, headers: opts.token ? { 'X-Admin-Token': opts.token } : {} })
  },
  exportPosUrl: '/api/purchase-orders/export.csv',
  kpis: () => call<Kpis>('/api/dashboard/kpis'),
  purchaseOrders: () => call<{ items: PurchaseOrder[] }>('/api/purchase-orders'),
  purchaseOrder: (id: number) => call<{ po: PurchaseOrder; invoices: PoInvoice[] }>(`/api/purchase-orders/${id}`),
  vendors: () => call<{ items: Vendor[] }>('/api/vendors'),
  addVendor: (token: string, body: NewVendor) => call<AddedVendor>('/api/vendors', json(body, { 'X-Admin-Token': token })),
  setVendorStatus: (token: string, id: number, body: { status: 'ACTIVE' | 'BLOCKED'; changed_by: string; note: string }) =>
    call<{ vendor: Vendor }>(`/api/vendors/${id}/status`, json(body, { 'X-Admin-Token': token })),
  audit: (limit = 50) => call<{ items: AuditRow[] }>(`/api/audit?limit=${limit}`),
  auditVerify: () => call<{ ok: boolean; rows_checked: number; first_bad_id: number | null }>('/api/audit/verify'),
  reset: (token: string) => call<{ ok: boolean; seeded_runs: number }>('/api/admin/reset', json({}, { 'X-Admin-Token': token })),
}
