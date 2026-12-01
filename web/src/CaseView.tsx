import { ReactNode, useState } from 'react'
import { Case, short, show, signalName, signalValue } from './api'
import FixCard from './FixCard'
import Plate, { Legend } from './Plate'
import Theory, { Label } from './Theory'

const ROLE: Record<string, string> = { investigate: 'Investigator', attack_checks: 'Attacker', single: 'Single agent' }
const role = (step: string) => ROLE[step] ?? (step.startsWith('choose') ? 'Experimenter' : step.startsWith('fix') ? 'Fixer' : step)
const TABS = ['Investigation', 'Fix', 'Activity'] as const
type Tab = typeof TABS[number]

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return <div><dt className="text-sm text-quiet">{name}</dt><dd className="mt-0.5 text-lg">{children}</dd></div>
}

export default function CaseView({ data, refresh }: { data: Case; refresh: () => void }) {
  const [tab, setTab] = useState<Tab>('Investigation')
  const { investigation: inv, incident } = data
  const plates = data.jobs.filter(j => ['matrix', 'verify'].includes(j.kind))
  const value = (r: any) => show(incident.signal, signalValue(incident.signal, r))
  const symptom = signalName(incident.signal)
  const waiting = data.fixes.some(f => f.status === 'awaiting_approval')
  const moments = [
    ...data.events.map(e => ({ at: e.created_at, who: role(e.step), what: `used ${e.payload.name}` })),
    ...data.choices.map(c => ({ at: data.steps.find(s => s.key === c.key)?.finished_at, who: 'Experimenter', what: `chose ${c.output.action}: ${c.output.reason}` })),
    ...data.jobs.filter(j => j.started_at).map(j => ({ at: j.started_at!, who: 'Lab', what: `started ${j.key}` })),
    ...data.jobs.filter(j => j.finished_at).map(j => ({ at: j.finished_at!, who: 'Judge', what: `${j.key}: ${j.output?.label ?? j.status}` })),
  ].filter(m => m.at).sort((a, b) => b.at.localeCompare(a.at))
  const reveal = (id: string) => {
    setTab('Activity')
    setTimeout(() => { const el = document.getElementById(id); el?.setAttribute('open', ''); el?.scrollIntoView({ block: 'center' }) }, 50)
  }

  return <main>
    {inv.model === 'fake' && <p className="mb-6 rounded-md bg-warn-soft px-4 py-2 text-sm text-warn">Pipeline test with a scripted
      model. The experiments are real. The theories and the fix are not an AI result.</p>}
    <div className="flex flex-wrap items-center gap-3"><h1 className="text-2xl">{incident.id}</h1>
      <Label value={inv.outcome?.label ?? 'UNTESTED'} />
      {inv.mode === 'agent' && inv.outcome?.label && <span className="text-sm text-quiet">declared by the model, not tested</span>}
      <span className="text-sm text-quiet" aria-live="polite">{inv.status === 'running' ? 'Investigating' : inv.note ?? ''}</span></div>
    <p className="mt-1 text-quiet">{symptom[0].toUpperCase() + symptom.slice(1)}, limit {show(incident.signal, incident.signal!.threshold)}</p>
    <dl className="mt-6 grid grid-cols-2 gap-6 border-y border-rule py-5 sm:grid-cols-5">
      <Fact name="Before the deploy">{value(incident.before)}</Fact>
      <Fact name="After the deploy"><span className="text-violet">{value(incident.after)}</span></Fact>
      <Fact name="Cause">{inv.outcome?.causes?.length ? inv.outcome.causes.map(short).join(', ') : 'None yet'}</Fact>
      <Fact name="Model">{inv.model ?? 'Waiting'}</Fact>
      <Fact name="List price">${Number(inv.cost_usd).toFixed(4)}<span className="block text-sm text-quiet">{(inv.tokens_in + inv.tokens_out).toLocaleString()} tokens</span></Fact>
    </dl>
    <div role="tablist" aria-label="Case" className="mt-4 flex gap-6 border-b border-rule">
      {TABS.map(t => <button key={t} role="tab" id={`tab-${t}`} aria-selected={tab === t} aria-controls="panel" onClick={() => setTab(t)}
        className={`-mb-px border-b-2 py-2 ${tab === t ? 'border-ink' : 'border-transparent text-quiet hover:text-ink'}`}>
        {t}{t === 'Fix' && waiting && <span className="ml-2 text-sm text-violet">needs you</span>}</button>)}
    </div>
    <div id="panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="mt-7">
      {tab === 'Investigation' && <div className="grid gap-x-14 gap-y-10 lg:grid-cols-2">
        <section><h2 className="mb-3">Theories</h2>
          {data.hypotheses.length === 0 && <p className="text-quiet">{inv.mode.startsWith('agent') ? 'A single agent does not publish theories.' : 'The Investigator has not finished yet.'}</p>}
          <ol>{data.hypotheses.map(h => <Theory key={h.id} h={h} data={data} reveal={reveal} />)}</ol></section>
        <section><div className="mb-3 flex flex-wrap items-baseline justify-between gap-2"><h2>Experiments</h2><Legend /></div>
          {plates.map(j => <Plate key={j.id} job={j} signal={incident.signal!} />)}
          {plates.length === 0 && <p className="text-quiet">No experiment yet.</p>}</section></div>}
      {tab === 'Fix' && <div className="max-w-[760px]">
        {data.fixes.length === 0 && <p className="text-quiet">A fix is proposed only after an experiment supports a cause.</p>}
        {data.fixes.map(f => <FixCard key={f.id} fix={f} refresh={refresh} />)}</div>}
      {tab === 'Activity' && <div className="grid gap-x-14 gap-y-10 lg:grid-cols-2">
        <section><h2 className="mb-3">Timeline</h2><ol>{moments.map((m, i) => <li key={i} className="grid grid-cols-[5.5rem_1fr] gap-3 border-t border-rule py-1.5 text-sm">
          <time className="text-quiet">{new Date(m.at).toLocaleTimeString()}</time><span><span className="font-medium">{m.who}</span> {m.what}</span></li>)}</ol></section>
        <section><h2 className="mb-3">Tool calls</h2>{data.events.map(e =>
          <details key={e.step + e.seq} id={`e-${e.step}-${e.seq}`} className="border-t border-rule py-1.5 text-sm">
            <summary>{role(e.step)} <span className="text-quiet">{e.payload.name}</span></summary>
            <pre className="mt-2 whitespace-pre-wrap rounded-md bg-panel p-3">{JSON.stringify(e.payload.args, null, 1)}</pre>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-quiet" tabIndex={0}>{e.payload.text}</pre></details>)}</section></div>}
    </div>
  </main>
}
