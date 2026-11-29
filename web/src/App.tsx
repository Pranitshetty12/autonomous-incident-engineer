import { useCallback, useEffect, useState } from 'react'
import { Case, Incident, Listed, get, post, show, signalName, signalValue } from './api'
import CaseView from './CaseView'

const MODES = [['full', 'Full system'], ['agent', 'One agent, no lab'], ['agent_lab', 'One agent with the lab']]
const STATUS: Record<string, string> = { available: 'Not captured', capturing: 'Capturing…', open: 'Ready', failed: 'Capture failed, try again' }

function usePoll<T>(load: () => Promise<T>, ms: number, deps: unknown[]): [T | null, string, () => void] {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const run = useCallback(() => { load().then(d => { setData(d); setError('') }, e => setError(String(e.message))) }, deps)
  useEffect(() => { setData(null); run(); const t = setInterval(run, ms); return () => clearInterval(t) }, [run])
  return [data, error, run]
}

function Theme() {
  const [theme, set] = useState(() => { try { return localStorage.getItem('theme') ?? '' } catch { return '' } })
  useEffect(() => {
    if (theme) document.documentElement.dataset.theme = theme
    try { if (theme) localStorage.setItem('theme', theme) } catch { /* private window */ }
  }, [theme])
  const dark = theme ? theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches
  return <button className="rounded border border-rule px-3 py-1 text-sm" onClick={() => set(dark ? 'light' : 'dark')}>
    Use {dark ? 'light' : 'dark'} theme</button>
}

export default function App() {
  const [open, setOpen] = useState<number | null>(() => Number(location.hash.slice(1)) || null)
  const [mode, setMode] = useState('full')
  const [problem, setProblem] = useState('')
  const [incidents, down, reload] = usePoll(() => get<Incident[]>('/api/incidents'), 5000, [])
  const [list, , reloadList] = usePoll(() => get<Listed[]>('/api/investigations'), 5000, [])
  const [detail, , reloadCase] = usePoll(
    () => open ? get<Case>(`/api/investigations/${open}`) : Promise.resolve(null), 3000, [open])

  const go = (id: number | null) => { setOpen(id); history.replaceState(null, '', id ? `#${id}` : ' ') }
  const act = (work: Promise<any>) => work.then(r => { setProblem(''); reload(); reloadList(); if (r?.id) go(r.id) },
    e => setProblem(e.message))

  return <div className="mx-auto max-w-[1280px] px-4 pb-24 sm:px-6">
    <header className="flex flex-wrap items-center justify-between gap-3 py-5">
      <button onClick={() => go(null)} className="font-head text-xl font-semibold">Incident Engineer</button>
      <Theme />
    </header>
    {(down || problem) && <p role="alert" className="mb-4 rounded bg-amber-soft px-4 py-2">
      {problem || `Cannot reach the server (${down}). Start it with python start.py, then this page recovers by itself.`}</p>}

    {open ? detail ? <CaseView data={detail} refresh={reloadCase} /> : <p>Loading the case…</p> : <main>
      <h1 className="max-w-[22ch] text-4xl leading-tight sm:text-5xl">A deploy broke the shop. Find out which change, and prove it.</h1>
      <p className="mt-4 max-w-[62ch] text-quiet">Capture an incident to replay the same traffic on the last good version and
        on the new one. Then let the agents investigate. Each suspect is reversed in isolated copies of the shop, with controls.</p>
      <div className="mt-8 flex flex-wrap items-center gap-3">
        <label htmlFor="mode">Investigate with</label>
        <select id="mode" value={mode} onChange={e => setMode(e.target.value)}
          className="rounded border border-rule bg-slide px-3 py-1.5">
          {MODES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select>
      </div>
      <div className="mt-6 grid gap-x-10 gap-y-12 lg:grid-cols-[3fr_2fr]">
        <section aria-labelledby="inc">
          <h2 id="inc" className="text-2xl">Incidents</h2>
          <ul className="mt-3 divide-y divide-rule border-y border-rule">
            {incidents?.map(i => <li key={i.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div>
                <span className="font-bold">{i.id}</span>
                <span className="block text-sm text-quiet">{i.signal
                  ? `${signalName(i.signal)}: ${show(i.signal, signalValue(i.signal, i.before))} before, ${show(i.signal, signalValue(i.signal, i.after))} after`
                  : STATUS[i.status] ?? i.status}</span>
              </div>
              {i.status === 'open'
                ? <button className="rounded-full bg-violet px-4 py-1.5 text-slide" onClick={() => act(post('/api/investigations', { incident: i.id, mode }))}>Investigate</button>
                : <button className="rounded-full border border-ink px-4 py-1.5 disabled:opacity-50" disabled={i.status === 'capturing'}
                    onClick={() => act(post(`/api/incidents/${i.id}/capture`, {}))}>{i.status === 'capturing' ? 'Capturing…' : 'Capture'}</button>}
            </li>)}
          </ul>
        </section>
        <section aria-labelledby="cases">
          <h2 id="cases" className="text-2xl">Cases</h2>
          {list?.length === 0 && <p className="mt-3 text-quiet">No case yet. Capture an incident, then investigate it.</p>}
          <ul className="mt-3 space-y-1">
            {list?.map(c => <li key={c.id}><button onClick={() => go(c.id)}
              className="flex w-full items-baseline justify-between gap-3 rounded px-2 py-1.5 text-left hover:bg-slide">
              <span>Case {c.id}, {c.incident_id}<span className="block text-sm text-quiet">
                {MODES.find(m => m[0] === c.mode)?.[1] ?? c.mode}</span></span>
              <span className="text-sm">{c.label ?? c.note ?? c.status}</span></button></li>)}
          </ul>
        </section>
      </div>
    </main>}
  </div>
}
