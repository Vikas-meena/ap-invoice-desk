import type { Decision, FinalStatus } from './api'

const INR = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 })

/** Paise to rupees with Indian digit grouping: 29500000 -> ₹2,95,000 */
export function money(paise: number | null | undefined): string {
  if (paise == null) return 'not read'
  const rupees = paise / 100
  return Number.isInteger(rupees) ? INR.format(rupees) : INR.format(rupees).replace(/(\.\d)$/, '$10')
}
export const rupees = (text: string | null | undefined) => (text == null || text === '' ? '' : money(Math.round(Number(text) * 100)))

const DAY = new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
const TIME = new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
export const day = (iso: string | null | undefined) => (iso ? DAY.format(new Date(iso.length === 10 ? iso + 'T00:00:00' : iso)) : 'not read')
export const dayTime = (iso: string | null | undefined) => (iso ? TIME.format(new Date(iso)) : '')
export const seconds = (ms: number | null | undefined) => (ms == null ? '' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)
export const percent = (x: number | null | undefined) => (x == null ? '' : `${Math.round(x * 100)}%`)

export type Tone = 'approve' | 'hold' | 'reject'
export const DECISION_TONE: Record<Decision, Tone> = { APPROVE: 'approve', HOLD: 'hold', REJECT: 'reject' }
export const STATUS_TONE: Record<FinalStatus, Tone> = { APPROVED: 'approve', HELD: 'hold', REJECTED: 'reject' }
export const STATUS_WORD: Record<FinalStatus, string> = { APPROVED: 'Approved', HELD: 'Held', REJECTED: 'Rejected' }
export const DECISION_WORD: Record<Decision, string> = { APPROVE: 'Approved', HOLD: 'Held', REJECT: 'Rejected' }

export const READER: Record<string, string> = {
  NATIVE_LLM: 'AI model, from the PDF text', VISION_LLM: 'AI vision model, from the page image',
  NATIVE_REGEX: 'Local parser, from the PDF text', OCR_REGEX: 'Local OCR, from the page image',
}
export const READER_PHRASE: Record<string, string> = {
  NATIVE_LLM: 'the AI model, from the PDF text', VISION_LLM: 'the AI vision model, from the page image',
  NATIVE_REGEX: 'the local parser, from the PDF text', OCR_REGEX: 'local OCR, from the page image',
}
export const READER_SHORT: Record<string, string> = { NATIVE_LLM: 'AI model', VISION_LLM: 'AI vision', NATIVE_REGEX: 'Local parser', OCR_REGEX: 'Local OCR' }
export const FALLBACK_WHY: Record<string, string> = {
  NO_API_KEY: 'no model key is set', FALLBACK_MODE: 'the model is switched off', CIRCUIT_OPEN: 'the model is paused after two failures',
  TIMEOUT: 'the model did not answer in time', RATE_LIMITED: 'the model provider is rate limiting',
  PROVIDER_ERROR: 'the model provider returned an error', AUTH_ERROR: 'the model key was rejected',
  INVALID_JSON: 'the model answer failed the schema twice', MODEL_NOT_FOUND: 'the provider does not know the model',
  OUTPUT_TRUNCATED: 'the model answer was cut off',
}
export const FIELD_LABEL: Record<string, string> = {
  vendor_name: 'Vendor name', vendor_gstin: 'Vendor GSTIN', invoice_number: 'Invoice number', invoice_date: 'Invoice date',
  po_number: 'PO number', taxable_subtotal: 'Taxable value', cgst: 'CGST', sgst: 'SGST', igst: 'IGST', grand_total: 'Grand total',
}
export const MONEY_FIELDS = new Set(['taxable_subtotal', 'cgst', 'sgst', 'igst', 'grand_total'])
export const ACTION_LABEL: Record<string, string> = {
  RUN_CREATED: 'Invoice received', DECISION_ISSUED: 'System decision recorded', EMAIL_DRAFTED: 'Vendor email drafted',
  HUMAN_APPROVED: 'Approved by reviewer', HUMAN_REJECTED: 'Rejected by reviewer', DATA_SEEDED: 'Reference data loaded',
  VENDOR_ADDED: 'Vendor added to the approved list', VENDOR_BLOCKED: 'Vendor blocked', VENDOR_UNBLOCKED: 'Vendor unblocked',
  RECHECK_REQUESTED: 'Re-check requested', PO_IMPORTED: 'Purchase orders imported',
}
export const STAGE_ABOUT = [
  'Store the file and fingerprint it', 'Find out whether the PDF has text or is a scan', 'Read the fields off the invoice',
  'Check required fields and GST arithmetic', 'Match the vendor to the vendor master', 'Look for an earlier copy of this invoice',
  'Find the purchase order', 'Compare the total with the PO balance', 'Apply the worst result and record it',
]
export const STAGE_TITLES = ['Intake', 'Read', 'Extract', 'Validate', 'Vendor check', 'Duplicate check', 'PO match', 'Tolerance check', 'Decision and output']
