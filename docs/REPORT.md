# Final report, v1.0

Written 2026-12-03. Every number here comes from `results/` or the evaluation database, and the benchmark is author-made.

## What works
- A five-service shop with 24 scenarios, each its own git repository: 12 development faults, 6 held-out faults,
  3 without a fault, 3 with misleading instructions in the logs.
- A lab that recreates an incident in sandboxes and runs BROKEN, REVERT, CONTROL and REAPPLY five times each in random
  order. Plain code decides the label. The M2 gate gave 4 of 4 PROVEN with 90 of 90 runs, also after the sandbox was
  made smaller.
- Investigator, Experimenter, Fixer and Attacker. Role and incident come from a signed token, and each incident gets its
  own read-only database user. A hostile probe against the live tool server passed 32 of 32 checks.
- Approval creates a local branch and PR text only. Nothing can deploy.
- Crash resume. The scripted test kills the coordinator at all 7 turns. In real use, four cases resumed after Docker was
  force-killed, WSL hung or Windows rebooted, and no stored run was repeated.
- A dashboard in dark and light, from phone to desktop.
- An evaluation harness that refuses scripted results, marks incomplete sets, protects the held-out set and published
  rows, and regenerates every table with one command.
- 192 tests, counting the 4 sandbox tests. CI passes.

## What the evaluation found
84 real-model cases with `gemini-3.5-flash-lite` on the free tier: 1,339 model calls, 4.8 million tokens, $1.74 at list
price against a $5 limit.

- **The full system was not better.** Over the 21 faults, root cause was correct in 19 for the single agent, 20 with
  the lab and 19 for the full system. On held-out the full system was worse: 5/6 against 6/6 for both others.
- **The lab did not add accuracy either.** Without it, the full system got 11 of 12 development root causes, the same,
  and was about four times faster.
- **What the lab does add is a trustworthy label.** The single agent declared all 21 of its answers PROVEN, and 2 were
  wrong. The systems with the lab gave 37 PROVEN labels, none wrong. That comes from a rule in code. 2 of 21 against
  0 of 21 is not statistically significant.
- **The Attacker caught nothing** in 17 fixes. 5 of the 65 checks that ran were unfair and were discarded.
- **The fix check is noisy.** In 3 incidents the lab accepted a fix for one system and refused the byte-identical fix
  for another, so working-fix rates say little.
- No-fault cases: no system blamed a commit. The full system answered UNKNOWN in 3 of 3, which is a refusal and not a
  finding.

## What failed or went wrong
- inc-09f3, full system: the Fixer gave no valid answer in 14 turns, so the case is unfinished. The cause it found was
  right and PROVEN.
- inc-c02b, held-out, full system: it named the true commit together with a harmless one. The lab showed that only one
  mattered, but the Experimenter stopped after one experiment.
- The laptop (8 GB of RAM) froze or restarted five times: two Docker freezes, one WSL hang and two unexpected reboots.
  Times of the four cases that spanned one are marked unusable.
- Gemini's daily free quota and some model errors paused the work for many hours. Paused cases resumed; none were rerun.
- The Docker engine changed mid-evaluation, so system order is confounded with the engine.

## What was not tested
- The ablation without the Attacker. It was cut, as the plan allows.
- The scripted kill-and-resume test after the sandbox was made smaller.
- `python start.py` exactly as written on a fresh clone. CI builds and starts the stack in its own steps.
- Any second model, real production incidents or an independent benchmark.

## Resume bullets
Each one uses measured numbers only.

- Built an incident-investigation system in Python (FastAPI, MCP, Postgres/pgvector, ClickHouse, OpenTelemetry,
  Docker) in which AI agents propose causes and a deterministic lab confirms them with 20 controlled sandbox runs before
  any cause is labelled proven.
- Designed a 24-scenario benchmark with a held-out set run once, and compared one agent, one agent with the lab, and a
  four-role system over 84 real-model cases for $1.74 at list price. Reported plainly that the multi-agent system was
  not more accurate (19, 20 and 19 of 21 root causes).
- Showed that the lab's value is calibration, not accuracy: 0 wrong of 37 PROVEN labels, against 2 wrong of 21 for a
  self-labelling agent. Also showed that removing the lab kept accuracy (11/12) and cut median time about fourfold.
- Enforced security by design rather than by prompt: signed per-role tokens, per-incident read-only database users,
  internal-only sandboxes and approval-only output. Verified it with 32 hostile calls against the live server and
  192 automated tests in CI.
- Made the pipeline survive crashes: durable steps and per-run storage resumed experiments without repeating runs after
  Docker crashes, a WSL hang and two unexpected reboots.
