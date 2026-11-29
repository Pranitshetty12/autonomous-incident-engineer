export type Signal = { metric: string; route: string | null; threshold: number }
export type Run = { condition: string; rep: number; present: boolean | null; value: number | null; attempts: number }
export type Job = {
  id: number; key: string; kind: string; status: string; request: any; plan: any; output: any; error: string | null
  created_at: string; started_at: string | null; finished_at: string | null; runs: Run[]
}
export type Hypothesis = {
  id: number; rank: number; title: string; mechanism: string; prediction: string; suspects: string[]; label: string
  evidence: { kind: string; ref: string; note: string }[]
}
export type Attack = { name: string; verdict: string; good: any; fix: any }
export type Fix = {
  id: number; round: number; kind: string; summary: string; diff: string | null; verify: any; attacks: Attack[] | null
  status: string; branch: string | null; pr_title: string; pr_body: string; decided_by: string | null
}
export type Incident = { id: string; status: string; signal: Signal | null; before: any; after: any }
export type Listed = { id: number; incident_id: string; mode: string; status: string; note: string | null; label: string | null }
export type Case = {
  investigation: any; incident: Incident & { commits: { sha: string; subject: string; author: string; files: string[] }[] }
  jobs: Job[]; hypotheses: Hypothesis[]; fixes: Fix[]; steps: any[]; choices: { key: string; output: any }[]
  events: { step: string; seq: number; payload: { name: string; args: any; text: string }; created_at: string }[]
  audit: { at: string; actor: string; role: string | null; action: string; allowed: boolean; detail: any }[]
}

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`The server answered ${r.status}`)
  return r.json()
}

export async function post(path: string, body: unknown, headers: Record<string, string> = {}) {
  const r = await fetch(path, { method: 'POST', body: JSON.stringify(body),
    headers: { 'content-type': 'application/json', 'x-requested-with': 'dashboard', ...headers } })
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `The server answered ${r.status}`)
  return r.json()
}

const NAMES: Record<string, string> = { error_rate: 'failed requests', p95_ms: 'slowest 5% of requests',
  wrong_total: 'orders with a wrong total', stock_drift: 'stock that does not match sales', double_charged: 'orders charged twice' }
const ROUTES: Record<string, string> = { checkout: 'checkout', list: 'product list', product: 'product page', cart: 'cart' }

export const signalName = (s: Signal | null) => s ? NAMES[s.metric] + (s.route ? ` on ${ROUTES[s.route] ?? s.route}` : '') : ''

export function signalValue(s: Signal | null, result: any): number | null {
  if (!s || !result) return null
  if (!s.route) return result[s.metric] ?? null
  const r = result.routes?.[s.route]
  return !r?.n ? null : s.metric === 'error_rate' ? r.errors / r.n : r[s.metric]
}

export function show(s: Signal | null, v: number | null): string {
  if (!s || v === null || v === undefined) return 'not measured'
  if (s.metric === 'p95_ms') return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`
  return s.metric === 'error_rate' || s.metric === 'wrong_total' ? `${Math.round(v * 100)}%` : String(v)
}

export const short = (sha: string) => sha.slice(0, 7)
