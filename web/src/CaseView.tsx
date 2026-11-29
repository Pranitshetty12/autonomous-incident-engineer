import { Case, Hypothesis, short, show, signalName, signalValue } from './api'
import FixCard from './FixCard'
import Plate, { Legend } from './Plate'

const TONE: Record<string, string> = { PROVEN: 'bg-violet text-slide', SUPPORTED: 'bg-violet-soft text-ink',
  UNKNOWN: 'bg-amber-soft text-ink', UNTESTED: 'border border-rule text-quiet' }
const Label = ({ value }: { value: string }) =>
  <span className={`inline-block rounded-full px-3 py-0.5 text-sm font-bold ${TONE[value] ?? TONE.UNTESTED}`}>
    {value[0] + value.slice(1).toLowerCase()}</span>

const ROLE: Record<string, string> = { investigate: 'Investigator', attack_checks: 'Attacker', single: 'Single agent' }
const role = (step: string) => ROLE[step] ?? (step.startsWith('choose') ? 'Experimenter' : step.startsWith('fix') ? 'Fixer' : step)

function reveal(id: string) {
  const el = document.getElementById(id)
  el?.setAttribute('open', '')
  el?.scrollIntoView({ block: 'center' })
}

function Theory({ h, data }: { h: Hypothesis; data: Case }) {
  const names = h.suspects.map(s => data.incident.commits.find(c => c.sha === s))
  return <li className="border-t border-rule py-4">
    <div className="flex items-start justify-between gap-4">
      <h3 className="text-lg leading-snug">{h.title}</h3><Label value={h.label} /></div>
    <p className="mt-1 text-sm text-quiet">{names.map(c => c && `${short(c.sha)} “${c.subject}”`).join(' and ')}</p>
    <p className="mt-2">{h.mechanism}</p>
    <p className="mt-2"><strong>Prediction:</strong> {h.prediction}</p>
    <details className="mt-2"><summary className="cursor-pointer text-violet">Evidence ({h.evidence.length})</summary>
      <ul className="mt-2 space-y-2">{h.evidence.map((e, i) => {
        const source = data.events.find(x => JSON.stringify(x.payload.args).includes(JSON.stringify(e.ref).slice(1, 30)))
        return <li key={i} className="text-sm"><span className="text-quiet">{e.kind}:</span> {e.note}
          {source ? <button className="block break-all text-left text-violet underline"
            onClick={() => reveal(`e-${source.step}-${source.seq}`)}>{e.ref}</button>
            : <span className="block break-all text-quiet">{e.ref} (no matching tool call recorded)</span>}</li>
      })}</ul></details>
  </li>
}

export default function CaseView({ data, refresh }: { data: Case; refresh: () => void }) {
  const { investigation: inv, incident } = data
  const plates = data.jobs.filter(j => ['matrix', 'verify'].includes(j.kind))
  const moments = [
    ...data.events.map(e => ({ at: e.created_at, who: role(e.step), what: `used ${e.payload.name}` })),
    ...data.choices.map(c => ({ at: data.steps.find(s => s.key === c.key)?.finished_at, who: 'Experimenter', what: `chose ${c.output.action}: ${c.output.reason}` })),
    ...data.jobs.filter(j => j.started_at).map(j => ({ at: j.started_at!, who: 'Lab', what: `started ${j.key}` })),
    ...data.jobs.filter(j => j.finished_at).map(j => ({ at: j.finished_at!, who: 'Judge', what: `${j.key}: ${j.output?.label ?? j.status}` })),
  ].filter(m => m.at).sort((a, b) => b.at.localeCompare(a.at))
  const value = (r: any) => show(incident.signal, signalValue(incident.signal, r))

  return <main>
    {inv.model === 'fake' && <p className="mb-4 rounded bg-amber-soft px-4 py-2">Pipeline test with a scripted model. The
      experiments are real, the theories and the fix are not an AI result.</p>}
    <div className="flex flex-wrap items-end justify-between gap-6">
      <div><h1 className="text-3xl sm:text-4xl">{incident.id}: {signalName(incident.signal)}</h1>
        <p className="mt-2 text-lg"><span className="text-clear">{value(incident.before)}</span> before the deploy,{' '}
          <span className="text-violet">{value(incident.after)}</span> after. Limit {show(incident.signal, incident.signal!.threshold)}.</p></div>
      <div><Label value={inv.outcome?.label ?? 'UNTESTED'} /><p className="mt-1 text-sm text-quiet" aria-live="polite">
        {inv.status === 'running' ? 'Investigating…' : inv.note ?? inv.status}</p></div>
    </div>
    <p className="mt-3 text-sm text-quiet">{inv.model ?? 'No model yet'}, {inv.llm_calls} model calls, {(inv.tokens_in + inv.tokens_out).toLocaleString()} tokens,
      ${Number(inv.cost_usd).toFixed(4)} at list price.{inv.outcome?.causes?.length ? ` Cause: ${inv.outcome.causes.map(short).join(' and ')}.` : ''}</p>

    <div className="mt-10 grid gap-x-12 gap-y-12 lg:grid-cols-[1fr_1.15fr]">
      <section><h2 className="text-2xl">Theories</h2>
        {data.hypotheses.length === 0 && <p className="mt-3 text-quiet">{inv.mode.startsWith('agent') ? 'A single agent does not publish theories.' : 'The Investigator has not finished yet.'}</p>}
        <ol className="mt-3">{data.hypotheses.map(h => <Theory key={h.id} h={h} data={data} />)}</ol></section>
      <section><h2 className="text-2xl">Experiments</h2><div className="mt-3"><Legend /></div>
        <div className="mt-4 space-y-5">{plates.map(j => <Plate key={j.id} job={j} signal={incident.signal!} />)}</div>
        {plates.length === 0 && <p className="mt-3 text-quiet">No experiment yet.</p>}</section>
    </div>
    <section className="mt-14"><h2 className="text-2xl">Fix</h2>
      {data.fixes.length === 0 && <p className="mt-3 text-quiet">A fix is proposed only after an experiment supports a cause.</p>}
      {data.fixes.map(f => <FixCard key={f.id} fix={f} refresh={refresh} />)}</section>
    <div className="mt-14 grid gap-12 lg:grid-cols-2">
      <section><h2 className="text-2xl">Timeline</h2><ol className="mt-3 max-h-[28rem] overflow-y-auto border-l-2 border-rule pl-4" tabIndex={0} aria-label="Timeline">
        {moments.map((m, i) => <li key={i} className="py-1.5"><time className="text-sm text-quiet">{new Date(m.at).toLocaleTimeString()}</time>{' '}
          <strong>{m.who}</strong> {m.what}</li>)}</ol></section>
      <section><h2 className="text-2xl">Tool calls</h2><div className="mt-3 max-h-[28rem] space-y-1 overflow-y-auto" tabIndex={0} aria-label="Tool calls">
        {data.events.map(e => <details key={e.step + e.seq} id={`e-${e.step}-${e.seq}`} className="rounded bg-slide px-3 py-1.5">
          <summary className="cursor-pointer">{role(e.step)}: {e.payload.name}</summary>
          <pre className="mt-2 whitespace-pre-wrap">{JSON.stringify(e.payload.args, null, 1)}</pre>
          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-quiet">{e.payload.text}</pre></details>)}</div></section>
    </div>
  </main>
}
