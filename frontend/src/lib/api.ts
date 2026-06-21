export interface Stats {
  total: number
  gambling: number
  not_gambling: number
  pending: number
  status: string
}

export interface DomainItem {
  id: number
  url: string
  status: string
  confidence_score: number
  first_seen: string | null
  processed_at: string | null
  operator_id: number | null
  priority: string
}

export interface DomainsResponse {
  total: number
  page: number
  per_page: number
  results: DomainItem[]
}

export interface StageData {
  stage: number
  name: string
  result: string
  score: number
  details: string
}

export interface EvidenceItem {
  id: number
  type: string
  path: string
  sha256: string
  captured_at: string | null
}

export interface ForensicEvidenceItem {
  id: number
  domain_id: number
  evidence_type: string
  label: string | null
  value: string
  confidence: number
  source: string
  captured_at: string | null
  extra: string | null
}

export interface DomainDetail {
  id: number
  url: string
  status: string
  confidence_score: number
  priority: string
  first_seen: string | null
  processed_at: string | null
  last_active: string | null
  operator_id: number | null
  stages: StageData[]
  explanation: Record<string, unknown>
  evidences: EvidenceItem[]
  forensic_evidences: ForensicEvidenceItem[]
  forensics: Record<string, unknown>
  ai_report: string | null
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

async function fetchJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}/api/v1${path}`, { cache: 'no-store' })
  if (!res.ok) throw new Error(`API ${res.status}: ${res.statusText}`)
  return res.json()
}

export async function getStats(): Promise<Stats> {
  return fetchJSON<Stats>('/stats')
}

export async function getDomains(params: {
  page?: number
  per_page?: number
  status?: string
  search?: string
} = {}): Promise<DomainsResponse> {
  const qs = new URLSearchParams()
  if (params.page) qs.set('page', String(params.page))
  if (params.per_page) qs.set('per_page', String(params.per_page))
  if (params.status) qs.set('status', params.status)
  if (params.search) qs.set('search', params.search)
  return fetchJSON<DomainsResponse>(`/domains?${qs}`)
}

export async function getDomain(id: number): Promise<DomainDetail> {
  return fetchJSON<DomainDetail>(`/domains/${id}`)
}
