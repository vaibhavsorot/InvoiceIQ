export const API = '/api'

export type InvoiceSummary = {
  id: number; processing_id: string; vendor_name: string | null; invoice_number: string | null;
  invoice_date: string | null; currency: string | null; total: number | null; po_number: string | null;
  status: string; created_at: string; decision_reason?: string; recommended_action?: string
}
export type StageEvent = { id: number; stage: string; status: string; message: string; details: Record<string, any>; created_at: string | null }
export type Dashboard = {
  total_processed: number; approved: number; rejected: number; needs_review: number; total_approved_value: number;
  approval_rate: number; recent_activity: InvoiceSummary[]; processing_trend: {date:string;processed:number}[];
  extraction_modes: {openai:number;local_fallback:number}
}
export type InvoiceDetail = InvoiceSummary & {
  vendor_tax_id: string | null; due_date: string | null; subtotal: number | null; tax_amount: number | null;
  tax_rate: number | null; extraction_method: string | null; extraction_confidence: number | null;
  extracted_data: Record<string, any>; line_items: {description:string;quantity:number|null;unit_price:number|null;amount:number|null}[];
  financial_checks: any[]; decision_reason: string|null; recommended_action: string|null; file_url:string;
  purchase_order: any; decision: any; processing_events: StageEvent[]; audit_logs: any[];
  original_filename:string; file_sha256:string; completed_at:string|null
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.detail || `Request failed (${response.status})`)
  }
  return response.json()
}

export function money(value: number | null | undefined, currency = 'USD') {
  if (value == null) return '—'
  try { return new Intl.NumberFormat('en-US', { style:'currency', currency, maximumFractionDigits:2 }).format(value) }
  catch { return `${currency} ${value.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})}` }
}

export function shortDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value.length === 10 ? `${value}T00:00:00` : value)
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',year:'numeric'}).format(date)
}
