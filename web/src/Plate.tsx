import { useRef } from 'react'
import { Job, Signal, short, show } from './api'

const ROWS: [string, string, boolean][] = [
  ['BROKEN', 'As deployed', true], ['REVERT', 'Suspect reversed', false],
  ['CONTROL', 'Unrelated change reversed', true], ['REAPPLY', 'Suspect restored', true]]
const EXTRA: Record<string, [string, boolean]> = { ONLY_0: ['Only the first reversed', true],
  ONLY_1: ['Only the second reversed', true], FIXED: ['With the fix', false] }

/** One experiment, drawn as a well plate: a row per condition, a well per run. */
export default function Plate({ job, signal }: { job: Job; signal: Signal }) {
  const seen = useRef(new Set(job.runs.map(r => r.condition + r.rep)))
  const conditions: string[] = job.kind === 'verify' ? ['FIXED']
    : [...job.request.conditions, ...Object.keys(job.plan?.trees ?? {}).filter(c => c.startsWith('ONLY_'))]
  const reps = job.request.reps ?? 5
  const suspects: string[] = job.plan?.suspects ?? job.request.suspects ?? []
  return <figure className="rounded-2xl border border-rule bg-slide p-4 sm:p-5">
    <figcaption className="mb-4">
      <span className="font-head text-lg font-semibold">{job.kind === 'verify' ? 'Testing the fix'
        : job.key.startsWith('screen') ? 'Quick screen' : job.key.startsWith('prove_joint') ? 'Both suspects together' : 'Controlled experiment'}</span>
      <span className="block text-sm text-quiet">
        {suspects.length > 0 && `Suspect ${suspects.map(short).join(' and ')}. `}
        {job.plan?.control && conditions.includes('CONTROL') && `Control ${short(job.plan.control)}. `}
        {job.status === 'running' && `${job.runs.length} of ${conditions.length * reps} runs finished.`}
        {job.status === 'queued' && 'Waiting for the lab.'}
        {job.status === 'failed' && `Could not run: ${job.error}`}
        {job.status === 'done' && job.output?.label && `Label from the rule: ${job.output.label}.`}
      </span>
    </figcaption>
    <div className="space-y-2.5">
      {conditions.map(c => {
        const [name, expect] = EXTRA[c] ?? ROWS.find(r => r[0] === c)!.slice(1) as [string, boolean]
        return <div key={c} className="grid grid-cols-[7.5rem_1fr] items-center gap-3 sm:grid-cols-[13rem_1fr]">
          <div className="text-sm leading-tight">{name}<span className="block text-quiet">should {expect ? 'fail' : 'be fine'}</span></div>
          <ol className="flex flex-wrap gap-2">
            {Array.from({ length: reps }, (_, rep) => {
              const run = job.runs.find(r => r.condition === c && r.rep === rep)
              const state = !run ? 'empty' : run.present === null ? 'invalid' : run.present ? 'present' : 'absent'
              const fresh = run && !seen.current.has(c + rep)
              const text = !run ? `${name}, run ${rep + 1}: not run yet` : `${name}, run ${rep + 1}: ${
                state === 'present' ? 'failure present' : state === 'absent' ? 'failure absent' : 'not valid'}, ${show(signal, run.value)}`
              return <li key={rep} className="well" data-state={state} data-fresh={Boolean(fresh)} title={text} aria-label={text}
                data-odd={Boolean(run && run.present !== null && run.present !== expect)}>
                <span aria-hidden>{state === 'present' ? '●' : state === 'absent' ? '○' : state === 'invalid' ? '?' : ''}</span></li>
            })}
          </ol>
        </div>
      })}
    </div>
  </figure>
}

export function Legend() {
  return <ul className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-quiet">
    {([['present', 'Failure present'], ['absent', 'Failure absent'], ['invalid', 'Run not valid']] as const).map(([s, t]) =>
      <li key={s} className="flex items-center gap-2"><span className="well !w-5" data-state={s} aria-hidden />{t}</li>)}
    <li className="flex items-center gap-2"><span className="well ml-1 !w-4" data-odd="true" aria-hidden />Not what was expected</li>
  </ul>
}
