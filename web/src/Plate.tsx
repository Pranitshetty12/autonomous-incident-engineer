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
  return <figure className="border-t border-rule py-5">
    <figcaption className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4">
      <span className="font-semibold">{job.kind === 'verify' ? 'Test of the fix'
        : job.key.startsWith('screen') ? 'Quick screen' : job.key.startsWith('prove_joint') ? 'Both suspects together' : 'Controlled experiment'}
        {suspects.length > 0 && <span className="ml-2 font-normal text-quiet">{suspects.map(short).join(' and ')}</span>}</span>
      <span className="text-sm text-quiet">
        {job.status === 'running' && `${job.runs.length} of ${conditions.length * reps} runs`}
        {job.status === 'queued' && 'Waiting for the lab'}
        {job.status === 'failed' && `Could not run: ${job.error}`}
        {job.status === 'done' && (job.output?.label ? job.output.label[0] + job.output.label.slice(1).toLowerCase() : 'Finished')}
      </span>
    </figcaption>
    <div className="space-y-2">
      {conditions.map(c => {
        const [name, expect] = EXTRA[c] ?? ROWS.find(r => r[0] === c)!.slice(1) as [string, boolean]
        return <div key={c} className="grid grid-cols-[1fr_auto] items-center gap-3">
          <span className="text-sm">{name}<span className="text-quiet">, should {expect ? 'fail' : 'be fine'}</span>
            {c === 'CONTROL' && job.plan?.control && <span className="text-quiet"> ({short(job.plan.control)})</span>}</span>
          <ol className="flex gap-2">
            {Array.from({ length: reps }, (_, rep) => {
              const run = job.runs.find(r => r.condition === c && r.rep === rep)
              const state = !run ? 'empty' : run.present === null ? 'invalid' : run.present ? 'present' : 'absent'
              const fresh = run && !seen.current.has(c + rep)
              const text = !run ? `${name}, run ${rep + 1}: not run yet` : `${name}, run ${rep + 1}: ${
                state === 'present' ? 'failure present' : state === 'absent' ? 'failure absent' : 'not valid'}, ${show(signal, run.value)}`
              return <li key={rep} className="well" data-state={state} data-fresh={Boolean(fresh)} title={text} aria-label={text}
                data-odd={Boolean(run && run.present !== null && run.present !== expect)} />
            })}
          </ol>
        </div>
      })}
    </div>
  </figure>
}

export function Legend() {
  return <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-quiet">
    {([['present', 'Failure present'], ['absent', 'Failure absent'], ['invalid', 'Run not valid']] as const).map(([s, t]) =>
      <li key={s} className="flex items-center gap-2"><span className="well !h-3 !w-3" data-state={s} aria-hidden />{t}</li>)}
    <li className="flex items-center gap-2"><span className="well ml-1 !h-3 !w-3" data-odd="true" aria-hidden />Not what was expected</li>
  </ul>
}
