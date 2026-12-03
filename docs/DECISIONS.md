# Decisions

1. **One sandbox at a time.** The first M2 gate attempt ran two in parallel while other work loaded the laptop, and
   two REVERT runs looked slow. The Judge answered UNKNOWN, which was right. Instead of loosening the rule, the lab
   now runs one sandbox at a time and refuses to count runs on a busy host. The noise check reads only the probe's
   own scheduling delay, so it cannot favour a condition.
2. **Thresholds were set from healthy runs before the gate**, with room on both sides (checkout p95 about 0.5 s
   healthy, limit 1.5 s, broken about 3.2 s).
3. **Two race faults were made wider** because they did not reproduce every time. Two held-out faults (missing cart
   index, duplicate order race) were changed for this reason, before any model had seen any case.
4. **Trees instead of images.** Building 20 images per suspect is slow on 8 GB. A git tree in a volume is exact,
   cacheable and read-only.
5. **Lexical retrieval.** pgvector holds hashed word vectors fused with Postgres full-text rank. It needs no model
   and no quota. A neural embedding is the first upgrade.
6. **Per-incident database users instead of SQL filtering.** Checking SQL text is easy to get wrong.
7. **Plain REST for the model.** Model turns are stored and echoed unchanged so provider thought signatures survive.
8. **The alert is part of the scenario.** It is fixed before any experiment. The system does not choose which
   symptom it will be judged on.
9. **Screens cannot prove.** Two runs per condition can at most give SUPPORTED.
10. **Gemini free tier.** The owner's choice. Daily quota pauses an investigation and it resumes later.
11. **Schema fixes.** Sandboxes build a fresh database, so reverting a migration file works there. Production would
    need a new forward migration; the Fixer is told to prefer one, but the lab does not enforce it.

## Pilot run and the one change it caused

The first development incident (inc-3f9a) was run with all three systems and the fourth case had started. The
single agent with the lab failed: it named the right commit, but wrote sentences in the list of causes, and the
answer format never said that only commit ids belong there. Three answers were rejected and the case ended. That was
a fault of the harness, not of the baseline, so the format now says it, for every system alike. The four pilot
cases stay in the database marked `pilot` and are not scored. All development cases, including these, were queued
again after the change.

## Changes after the first gate

- Every scenario's traffic has five bursts, because a race fault once failed to show in a BROKEN run.
- The seed data and sandbox memory were made smaller after Docker ran out of memory on an 8 GB laptop. Scenarios were
  calibrated again. The gate was repeated on 2026-12-01 and gave 4 of 4 PROVEN again.
- A run on a busy host is invalid and is retried up to eight times with growing pauses. It is never counted.
- The database was emptied once while the lab was finishing a job. Its result was written to a new capture job that
  had reused the number, so inc-81de looked captured and was not. It was captured again before any scored case on it.

**2026-11-30, Docker outage during the evaluation.** Windows logged low virtual memory at 16:33 IST and the Docker
engine stopped answering at about that time. It was force-restarted at about 18:32. Investigation 34 (inc-4d97, agent)
was waiting on a lab job and resumed it afterwards. Its stored working time was left as recorded, so it includes
about two hours of outage and must not be used for speed comparisons. No other finished case was running then.

**2026-11-30, second Docker freeze.** Docker stopped answering at about 19:30 IST and was force-restarted at about
19:52. Investigation 36 (inc-4d97, full) resumed, and its stored working time includes the freeze, so it must not be
used for speed comparisons. Both freezes coincide with Docker Desktop's `monitor.log` stopping near 1 MB while its
dashboard polled every container and log rotation failed. That is a likely cause, not a proven one. The dashboard
window is now kept closed.

**2026-12-01, WSL hang.** Windows logged low memory at 00:26, 00:33 and 00:39 IST, the last lab run was stored at
00:28, and WSL then hung until Windows was restarted at 01:47. Docker's data file was copied first and no result was
lost. Investigation 74 (inc-d4a1, agent_lab) resumed. Its experiment spans the hang, and its working time must not be
used for speed comparisons. The Docker engine changed from 29.1.2 to 29.10.1 at this restart, so later cases ran on a
newer engine. The laptop has 8 GB of RAM, so low memory is now the main suspected cause of all the freezes, rather
than Docker's logging alone.

**2026-12-01, daily quota and held-out.** Gemini's free daily quota ran out early on 2026-12-01 and six cases paused.
They resume; they are not rerun. The development set was scored first and nothing was tuned from it. The held-out set
was then queued once (18 cases) with the code unchanged since the evaluation began, apart from documentation and results.

**2026-12-01, unexpected reboot.** Windows restarted without a clean shutdown at 17:02 IST, cause unknown (Windows event
41). The stack came back by itself and no result was lost. Investigation 94 (inc-97d2, agent_lab) was in the middle of
an experiment: 8 of its 20 runs were stored before and 12 after. Its working time must not be used for speed
comparisons.

**2026-12-01, lab ablation.** After all 72 cases had ended and been exported, C without the lab was queued on the
development set only, with the same images. The Attacker ablation was cut, as the plan allows. All 12 cases finished
on 2026-12-02 at 19:30 IST, after pauses for the daily quota and for model errors. Its export used the scoring code
from the second review, mounted into the unchanged lab image.

**2026-12-01, second review.** A read-only reviewer reported 15 findings after the results were in. No score was
changed or rerun. One printed number was corrected: attacker checks that were written but never ran are no longer
in the denominator (5 of 65 unfair, not 5 of 77). The tables now also list identical fixes with opposite verdicts. The
api image used to contain `results/raw` with the true causes. No agent could reach it, but it contradicted the
documents, so only the totals are copied now. The noisy fix check was left as it is, because changing it after seeing
the results would be tuning.

**2026-12-02, second unexpected reboot.** Windows restarted without a clean shutdown at 03:02 IST (event 41). Docker
Desktop did not start by itself and was started at 09:57. No case was running: the seven remaining ablation cases were
paused for the daily quota. Nothing was lost.
