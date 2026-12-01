import { useCallback, useEffect, useState } from 'react'
import { Case, Incident, Listed, get, post, show, signalName, signalValue } from './api'
import CaseView from './CaseView'

const MODES = [['full', 'Full system'], ['agent', 'One agent, no lab'], ['agent_lab', 'One agent with the lab']]
const STATUS: Record<string, string> = { available: 'Not captured', capturing: 'Capturing', open: 'Ready', failed: 'Capture failed, try again' }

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
  return <button className="text-sm text-quiet hover:text-ink" onClick={() => set(dark ? 'light' : 'dark')}>
    {dark ? 'Light' : 'Dark'} theme</button>
}

export default function App() {
  const [open, setOpen] = useState<number | null>(() => Number(location.hash.slice(1)) || null)
  const [mode, setMode] = useState('full')
  const [problem, setProblem] = useState('')
  const [incidents, down, reload] = usePoll(() => get<Incident[]>('/api/incidents'), 5000, [])
  const [list, , reloadList] = usePoll(() => get<Listed[]>('/api/investigations'), 5000, [])
  const [detail, , reloadCase] = usePoll(
    () => open ? get<Case>(`/api/investigations/${open}`) : Promise.resolve(null), 3000, [open])

  const go = (id: number | null) => { setOpen(id); history.replaceState(null, '', id ? `#${id}` : ' '); scrollTo(0, 0) }
  const act = (work: Promise<any>) => work.then(r => { setProblem(''); reload(); reloadList(); if (r?.id) go(r.id) },
    e => setProblem(e.message))

  return <div className="mx-auto max-w-[1080px] px-5 pb-24">
    <header className="mb-10 flex items-center justify-between border-b border-rule py-4">
      <button onClick={() => go(null)} className="font-semibold">Incident Engineer</button>
      <Theme />
    </header>
    {(down || problem) && <p role="alert" className="mb-6 rounded-md bg-warn-soft px-4 py-2 text-warn">
      {problem || `Cannot reach the server (${down}). Start it with python start.py. This page recovers by itself.`}</p>}

    {open ? detail ? <CaseView data={detail} refresh={reloadCase} /> : <p className="text-quiet">Loading the case</p> : <main>
      <div className="flex flex-wrap items-end justify-between gap-5">
        <div><h1 className="text-2xl">Incidents</h1>
          <p className="mt-1 max-w-[58ch] text-quiet">Capturing replays the same traffic on the last good version and on the new deploy.
            An investigation then finds which change is responsible and tests it with controls.</p></div>
        <label className="grid gap-1 text-sm text-quiet">Investigate with
          <select value={mode} onChange={e => setMode(e.target.value)} className="field text-ink">
            {MODES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select></label>
      </div>
      {list && list.length > 0 && <section className="mt-9"><h2 className="text-base">Recent cases</h2>
        <ul className="mt-2 divide-y divide-rule border-y border-rule">
          {list.slice(0, 6).map(c => <li key={c.id}><button onClick={() => go(c.id)}
            className="grid w-full grid-cols-[1fr_auto] items-center gap-4 py-2.5 text-left hover:bg-panel sm:grid-cols-[7rem_7rem_1fr_auto]">
            <span className="font-medium">Case {c.id}</span><span className="hidden sm:block">{c.incident_id}</span>
            <span className="hidden text-quiet sm:block">{MODES.find(m => m[0] === c.mode)?.[1] ?? c.mode}</span>
            <span className="text-quiet">{c.label ? c.label[0] + c.label.slice(1).toLowerCase() + (c.mode === 'agent' ? ', self-declared' : '') : c.note ?? c.status}</span></button></li>)}
        </ul></section>}
      <section className="mt-9"><h2 className="text-base">All incidents</h2>
        <ul className="mt-2 divide-y divide-rule border-y border-rule">
          {incidents?.map(i => <li key={i.id} className="grid grid-cols-[1fr_auto] items-center gap-x-4 py-2.5 sm:grid-cols-[7rem_1fr_auto]">
            <span className="font-medium">{i.id}</span>
            <span className="order-last col-span-2 text-sm text-quiet sm:order-none sm:col-span-1">{i.signal
              ? `${signalName(i.signal)}, ${show(i.signal, signalValue(i.signal, i.before))} before and ${show(i.signal, signalValue(i.signal, i.after))} after`
              : STATUS[i.status] ?? i.status}</span>
            {i.status === 'open'
              ? <button className="btn btn-main" onClick={() => act(post('/api/investigations', { incident: i.id, mode }))}>Investigate</button>
              : <button className="btn" disabled={i.status === 'capturing'} onClick={() => act(post(`/api/incidents/${i.id}/capture`, {}))}>
                {i.status === 'capturing' ? 'Capturing' : 'Capture'}</button>}
          </li>)}
        </ul></section>
    </main>}
  </div>
}
