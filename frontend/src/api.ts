// Types mirroring the backend Criteria IR + endpoint payloads.

export type NumOperator = '>' | '>=' | '<' | '<=' | '=='

export type Criterion =
  | { type: 'age'; operator: NumOperator; value: number }
  | { type: 'gender'; value: 'M' | 'F' }
  | { type: 'condition'; code: string; label: string }
  | { type: 'medication'; name: string; status: 'active' | 'any' }
  | { type: 'observation'; code: string; operator: NumOperator; value: number; label: string }

export interface CriteriaIR {
  inclusion: Criterion[]
  exclusion: Criterion[]
}

export interface ValidationIssue {
  severity: 'error' | 'warning'
  criterion: Record<string, unknown>
  message: string
}

export interface Breakdown {
  age_histogram: { bucket: string; count: number }[]
  gender_split: { gender: string; count: number }[]
  top_conditions: { condition: string; count: number }[]
}

export interface TherapeuticArea {
  area: string
  code_count: number
  conditions: { code: string; name: string; patients: number }[]
}

/** Present when the user asked for a concept this dataset barely has
 *  (`sparse_concept`), or asked what's queryable (`requested`). */
export interface Coverage {
  reason: 'sparse_concept' | 'requested'
  sparse: { label: string; patients: number }[]
  areas: TherapeuticArea[]
}

export interface CohortResult {
  ir: CriteriaIR
  issues: ValidationIssue[]
  count: number
  total: number
  breakdown: Breakdown
  assistant_reply?: string
  coverage?: Coverage
}

export const EMPTY_IR: CriteriaIR = { inclusion: [], exclusion: [] }

async function post<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const detail = await res.json().catch(() => null)
    throw new Error(detail?.detail ?? `${res.status} ${res.statusText}`)
  }
  return res.json()
}

export function query(message: string, cohortState: CriteriaIR): Promise<CohortResult> {
  return post('/api/query', { message, cohort_state: cohortState })
}

export function count(ir: CriteriaIR): Promise<CohortResult> {
  return post('/api/count', { ir })
}

export function describeCriterion(c: Criterion): string {
  switch (c.type) {
    case 'age':
      return `Age ${c.operator} ${c.value}`
    case 'gender':
      return c.value === 'F' ? 'Female' : 'Male'
    case 'condition':
      return `${c.label || c.code} (${c.code})`
    case 'medication':
      return c.status === 'active' ? `On ${c.name} (active)` : `${c.name}`
    case 'observation':
      return `${c.label || c.code} ${c.operator} ${c.value}`
  }
}
