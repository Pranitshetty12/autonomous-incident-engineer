# Autonomous Incident Engineer

> **Work in progress.** Built and tested: everything under "Works now". The comparison with a real model is running and not finished.

A system breaks. AI agents investigate, recreate the failure in a safe copy, test each suspected cause with controls,
write a fix, try to break that fix, and prepare a pull request for human approval. A label of PROVEN comes from plain
code after 20 controlled runs, never from a model.

![A real case, start to fix](docs/real_case.gif)

*A real case with `gemini-3.5-flash-lite` (pilot, development incident inc-3f9a, not part of the scored results). The
first fix was refused by the lab, the second one held.*

## Results

| What | Measured |
|---|---|
| M2 gate: 4 bad deploys, one with two causes, scripted suspects, full controlled experiment | 4 of 4 PROVEN, 90 of 90 runs as the rule requires (`results/m2_gate_after_resize.jsonl`; the run before the sandbox was made smaller, `results/m2_gate.jsonl`, gave the same) |
| Earlier gate attempts, kept | One UNKNOWN from host noise, one SUPPORTED because a race did not show in one run (`results/m2_gate_*_attempt_*.jsonl`) |
| All 24 scenarios run once | 21 of 21 faults break their signal, 0 false breaches in 27 healthy runs (`results/calibration_check.txt`) |
| Coordinator and lab killed mid-experiment | Resumed, 20 of 20 runs, none repeated |
| Root-cause accuracy, wrong PROVEN, fix success for A, B, C | Not measured yet (running) |

Tables are regenerated from raw data with `python evaluate.py tables` into [results/RESULTS.md](results/RESULTS.md).

## Limits
- Author-made benchmark: one person, with Claude, wrote the shop, the faults and the system.
- "Proven" means shown in this reproduction, not certain in production.
- One laptop. Only one sandbox runs at a time, so a full experiment takes about 15 minutes, and up to 40 when the fault makes every request hang.
- Faults are bad deploys and config changes only. Retrieval is lexical. See [THREAT_MODEL](docs/THREAT_MODEL.md).

## Start

Needs Docker (about 4 GB for it) and Python 3.11+.

```
python start.py
```

Then open http://127.0.0.1:8300. To let agents work, put a Gemini API key in `.env` as `GEMINI_API_KEY` and run the
command again. Capture an incident, then press Investigate.

## Works now
- A five-service shop, as a separate git repository per scenario with ordinary history and harmless changes: 12
  development faults, 6 held out, 3 without a fault, 3 with misleading log instructions
- Real telemetry: OpenTelemetry to ClickHouse, captured before and after each deploy with identical traffic
- The lab: BROKEN, REVERT, CONTROL, REAPPLY, random order, host-noise check, joint causes, cleanup
- Role-checked MCP tools, hybrid retrieval, per-incident read-only database users
- Coordinator with durable steps, budgets and crash resume; Investigator, Experimenter, Fixer, Attacker; Judge in code
- Approval flow: local branch and PR text only
- Dashboard, dark and light, phone to desktop
- Evaluation harness that refuses scripted results and marks incomplete sets

## Planned
- Finish the evaluation with a real model and publish the tables
- v1.0 tag

## Docs
[Architecture](docs/ARCHITECTURE.md), [Threat model](docs/THREAT_MODEL.md), [Evaluation](docs/EVALUATION.md),
[Decisions](docs/DECISIONS.md), [Demo script](docs/DEMO_SCRIPT.md), [Interview questions](docs/INTERVIEW.md),
[Progress](docs/PROGRESS.md), [Original requirements](docs/REQUIREMENTS.md)

## Tests
```
pip install -r docker/platform.txt -r docker/shop.txt -r docker/test.txt
pytest                         # database tests need AIE_TEST_DATABASE_URL
```
CI also builds the images and runs isolation probes inside a real sandbox. `tests/live_mcp_probe.py` makes 32 checks
against the running MCP server.
