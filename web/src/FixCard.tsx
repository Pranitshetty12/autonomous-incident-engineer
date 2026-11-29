import { useState } from 'react'
import { Fix, post } from './api'

function Diff({ text }: { text: string }) {
  return <pre className="rounded-lg bg-bench p-3" tabIndex={0} aria-label="Proposed change">{text.split('\n').map((l, i) =>
    <span key={i} className={`block ${/^\+(?!\+\+)/.test(l) ? 'bg-clear-soft' : /^-(?!--)/.test(l) ? 'bg-violet-soft' : ''}`}>{l || ' '}</span>)}</pre>
}

const VERDICT: Record<string, string> = { caught: 'Broke the fix', survived: 'Fix held', discarded: 'Not a fair check, discarded' }

export default function FixCard({ fix, refresh }: { fix: Fix; refresh: () => void }) {
  const [name, setName] = useState('')
  const [token, setToken] = useState('')
  const [error, setError] = useState('')
  const decide = (approve: boolean) => post(`/api/fixes/${fix.id}/decision`, { approve, name }, { 'x-approval-token': token })
    .then(() => { setError(''); refresh() }, e => setError(e.message))
  const field = 'rounded border border-rule bg-slide px-3 py-1.5'
  return <article className="border-t border-rule py-5">
    <h3 className="text-lg">{fix.pr_title}</h3>
    <p className="mt-1 text-quiet">Attempt {fix.round}. {fix.summary}</p>
    {fix.verify?.rejected ? <p className="mt-2">Refused by the lab: {fix.verify.rejected}</p>
      : <p className="mt-2">Failure absent in {fix.verify?.absent} of {fix.verify?.runs} runs.{' '}
        {fix.verify?.new_breaches?.length ? 'It broke something else.' : 'Nothing else broke.'}</p>}
    {fix.diff && <div className="mt-3"><Diff text={fix.diff} /></div>}
    {fix.attacks && <div className="mt-4"><h4 className="font-bold">Attacker checks, written before the fix existed</h4>
      <ul className="mt-1">{fix.attacks.map(a => <li key={a.name} className="flex flex-wrap justify-between gap-2 py-1">
        <span>{a.name}</span><span className={a.verdict === 'caught' ? 'text-violet' : 'text-quiet'}>{VERDICT[a.verdict]}</span></li>)}</ul></div>}
    <details className="mt-3"><summary className="cursor-pointer text-violet">Pull request text and proof</summary>
      <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-bench p-3">{fix.pr_body}</pre></details>
    {fix.status === 'awaiting_approval' && <form className="mt-4 grid max-w-xl gap-3" onSubmit={e => e.preventDefault()}>
      <label className="grid gap-1">Your name<input className={field} value={name} onChange={e => setName(e.target.value)} /></label>
      <label className="grid gap-1">Approval token from .env
        <input type="password" autoComplete="off" className={field} value={token} onChange={e => setToken(e.target.value)} /></label>
      <div className="flex flex-wrap gap-3">
        <button className="rounded-full bg-clear px-5 py-2 text-slide" onClick={() => decide(true)}>Approve and create branch</button>
        <button className="rounded-full border border-ink px-5 py-2" onClick={() => decide(false)}>Reject</button></div>
      {error && <p role="alert" className="text-amber">{error}</p>}
    </form>}
    {fix.decided_by && <p className="mt-3 font-bold">{fix.status === 'approved' ? 'Approved' : 'Rejected'} by {fix.decided_by}.{' '}
      {fix.branch ? `Local branch ${fix.branch} is ready. Nothing was pushed or deployed.` : ''}</p>}
  </article>
}
