# Progress

Last updated 2026-11-30.

## Done and tested
- M1 shop, seeded traffic, telemetry. M2 gate passed 2026-11-29: 3 of 3 PROVEN, 60 of 60 runs
  (`results/m2_gate.jsonl`). The first attempt gave UNKNOWN because other work loaded the laptop.
- All 24 scenarios checked once on last-good and HEAD (`results/calibration_check.txt`): 21 faults break their
  signal, all healthy and no-fault runs are clean. Afterwards the cart objective was tightened from 1500 to 700 ms
  because inc-c02b measured 1611 ms (healthy 22 ms).
- M3 to M5 code: MCP tools, retrieval, agents, coordinator, judge, fixer, attacker, approval.
- Pipeline test with a scripted model on the real lab, coordinator and lab killed midway: resumed, 20 of 20 runs.
- Approval created a local branch, no remote. Wrong token refused.
- M6 dashboard: minimal restyle, light, dark, phone.
- M7 harness: queue, export, tables. Review by a read-only reviewer; 15 findings, fixes in "Fix review findings".

## Not done
- **No real model has run.** Needs GEMINI_API_KEY in .env. Every AI result is "Not measured yet".
- **Nothing is pushed.** gh is not signed in. CI has never run on GitHub.
- No v0.1 or v1.0 tag: the rule is tag after CI passes. No GIF yet.
- The M2 gate and the kill test ran before the review fixes (sandbox networks, result nonce, side-effect rule). They
  were not repeated after them; unit, sandbox and probe tests were.
- The joint-cause experiment (inc-4d97) has unit tests but was not run in the real lab.
- The Attacker can still see traffic-free internal service ports; it cannot reach the database.

## Next
1. Put the key in .env, run `python start.py`, investigate inc-81de with the full system.
2. `gh auth login`, then create the private repository, push, confirm CI, tag v0.1.
3. `python evaluate.py estimate`, then queue dev, nofault, inject, and last heldout (once).
4. Update README tables, record a GIF, tag v1.0.
