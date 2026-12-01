# Progress

Last updated 2026-12-01, 23:05.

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
- Hostile MCP probe on the live local stack: 32 of 32 checks passed on 2026-12-01 at 06:19, and again at
  23:03 with the stricter role check from the second review.
- All 72 cases ended (71 done, 1 failed) and are scored in `results/RESULTS.md`. The held-out set was run once.
- Second read-only review: 15 findings, fixed or documented (DECISIONS.md).

## Running
- Lab ablation, 12 development cases: 5 done, 7 waiting for the daily model quota. Until it finishes its row is marked incomplete.

## Not done
- The Attacker ablation was cut.
- The scripted kill-and-resume test was not repeated after the sandbox was made smaller. Four real cases did resume after
  Docker was force-killed, WSL hung or Windows rebooted (investigations 34, 36, 74 and 94).
- The exact command `python start.py` is not run in CI, which builds and starts the stack separately.
- v1.0.
