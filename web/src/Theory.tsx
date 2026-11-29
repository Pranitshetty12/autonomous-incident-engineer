import { Case, Hypothesis, short } from './api'

const TONE: Record<string, string> = { PROVEN: 'bg-violet-soft text-violet', SUPPORTED: 'bg-panel text-ink',
  UNKNOWN: 'bg-warn-soft text-warn', UNTESTED: 'text-quiet' }
export const Label = ({ value }: { value: string }) =>
  <span className={`inline-block shrink-0 rounded px-2 py-0.5 text-sm font-medium ${TONE[value] ?? TONE.UNTESTED}`}>
    {value[0] + value.slice(1).toLowerCase()}</span>

export default function Theory({ h, data, reveal }: { h: Hypothesis; data: Case; reveal: (id: string) => void }) {
  const names = h.suspects.map(s => data.incident.commits.find(c => c.sha === s))
  return <li className="border-t border-rule py-5">
    <div className="flex items-start justify-between gap-4"><h3>{h.title}</h3><Label value={h.label} /></div>
    <p className="text-sm text-quiet">{names.map(c => c && `${short(c.sha)} ${c.subject}`).join(', ')}</p>
    <p className="mt-2">{h.mechanism}</p>
    <p className="mt-1.5 text-quiet">Prediction: {h.prediction}</p>
    <details className="mt-2 text-sm"><summary className="text-quiet hover:text-ink">Evidence ({h.evidence.length})</summary>
      <ul className="mt-2 space-y-2">{h.evidence.map((e, i) => {
        const source = data.events.find(x => JSON.stringify(x.payload.args).includes(JSON.stringify(e.ref).slice(1, 30)))
        return <li key={i}>{e.note}
          {source ? <button className="block break-all text-left text-violet underline"
            onClick={() => reveal(`e-${source.step}-${source.seq}`)}>{e.kind}: {e.ref}</button>
            : <span className="block break-all text-quiet">{e.kind}: {e.ref} (no matching tool call recorded)</span>}</li>
      })}</ul></details>
  </li>
}
