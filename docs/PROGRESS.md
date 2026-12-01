# Progress

Last updated 2026-12-01, 15:20.

## Done and tested
- M1 shop, seeded traffic, telemetry.
- M2 gate: 4 of 4 PROVEN, 90 of 90 runs, including the two-cause case (`results/m2_gate.jsonl`). Two earlier attempts
  are kept beside it: one on a noisy host, one where a race did not show in one run.
- The gate was repeated on 2026-12-01 after the sandbox was made smaller and on Docker engine 29.10.1: 4 of 4 PROVEN,
  90 of 90 runs, no retries (`results/m2_gate_after_resize.jsonl`).
- M3 to M5: MCP tools, retrieval, agents, coordinator, judge, fixer, attacker, approval.
- First real incident with `gemini-3.5-flash-lite` (pilot, inc-3f9a, full system): right commit, PROVEN, first fix
  rejected, second fix verified 5 of 5, no attacker check broke it, one check discarded as unfair.
- Suite 184 passed and real sandbox tests 4 passed on 2026-11-30, after the sandbox was made smaller. CI passes.
- M6 dashboard. M7 harness: queue, export, tables. One read-only review, 15 findings fixed.
- Private repository pushed, v0.1 tagged.
- Hostile MCP probe on the live local stack: 32 of 32 checks passed on 2026-12-01 at 06:19.
- Development set: 36 of 36 cases ended, one failed. Scored in `results/RESULTS.md`.
- No-fault and injection sets: 18 of 18 cases finished. Single agent and full system are scored. Single agent with lab
  finished on 2026-12-01 and is not scored yet.

## Running
- Held-out set, 18 cases, queued once. 2 finished, 1 running.

## Not done
- Held-out results are "Not measured yet".
- The scripted kill-and-resume test was not repeated after the sandbox was made smaller. Three real cases did resume
  after Docker was force-killed or WSL hung (investigations 34, 36 and 74).
- Final result tables, final README, second read-only review, v1.0.
