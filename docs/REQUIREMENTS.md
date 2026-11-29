# Original requirements (saved from the owner's prompt)

PITCH: A system breaks. AI agents investigate, recreate the failure in a safe copy, test each
suspected cause with controls, write a fix, try to break that fix, and prepare a pull request
for human approval. Flagship portfolio project for SDE and AI engineer roles.

## HOW TO WORK
- One round of questions, then docs/PLAN.md, then continue without waiting unless marked ASK.
- Work in the main session. No subagents, except one read-only reviewer at the end of M4 and M8.
- Test as you go. Never weaken a test to pass. If one bug survives 3 attempts, stop and explain.
- Update docs/PROGRESS.md after every milestone. Check current docs for library versions and the
  MCP SDK. Prefer simple code. No feature outside this document.

## STACK
Python + FastAPI, React + TypeScript + Tailwind, Postgres + pgvector, OpenTelemetry, ClickHouse,
MCP, Docker Compose. Must start with one command.

## DEMO SYSTEM
A small shop with 5 services: gateway, catalog, cart, checkout, payments (fake), plus a seeded
traffic generator. A separate git repo inside the workspace, with realistic history and harmless
decoy commits. Commit messages and filenames must not reveal faults. Faults: bad deploys and
config changes ONLY (slow query, connection leak, wrong timeout, retry storm, bad currency
rounding, missing index, pool too small, race condition).

## AGENTS
1. Investigator: read-only SQL over telemetry, code/runbook RAG, git history. Chooses its own
   queries and returns ranked, falsifiable hypotheses with evidence links.
2. Experimenter: picks the next experiment. Deterministic code executes it.
3. Fixer: smallest code/config fix or rollback, in an isolated worktree.
4. Attacker: writes tests from the incident and service contract WITHOUT seeing the fix.
5. Judge: plain code, NOT AI.

One model, separate context and tool permissions per role. A plain-code coordinator controls
order, retries, time, token and dollar limits, and saves every step so a crash resumes without
repeating completed experiments.

## EXPERIMENT LAB
Isolated Compose copies, same data seed and recorded traffic. Per suspect: BROKEN (failure
appears), REVERT (only the suspect reversed), CONTROL (an unrelated change reversed), REAPPLY
(suspect restored). Each 5 times, random order, health checks and cleanup.
- PROVEN: predefined failure signal in 5/5 BROKEN, absent in 5/5 REVERT, present in 5/5 CONTROL
  and 5/5 REAPPLY
- SUPPORTED: evidence agrees but that rule was not fully met
- UNKNOWN: insufficient or conflicting evidence

"Proven" means shown in this reproduction, not certain in production. Detect multiple causes or
interactions where possible; otherwise UNKNOWN. Never fake a label.

## SAFETY
- Agents never get the Docker socket, secrets, host shell or production write access.
- Sandboxes: no internet, non-root, CPU/memory/time limits, pinned images, cleanup.
- Logs, code and documents are untrusted. Instructions in them cannot change permissions.
- MCP identity and role come from the server, never model arguments. Check every call.
- Fixes only create a local branch and PR description. A human approves. No auto-deploy.
- Audit every query, experiment, tool call and approval.

## MILESTONES
- M1 Repo, Compose, shop, telemetry, traffic, CI
- M2 GATE: 3 bad deploys through the lab with scripted suspects; all must satisfy the four
  conditions. If not, fix the lab. If it still fails, STOP and tell the owner.
- M3 MCP tools, RAG, Investigator, simple one-agent baseline
- M4 Coordinator, Experimenter, Judge, crash resume. One full incident end to end. Review, v0.1.
- M5 Fixer, Attacker, approval flow and PR text
- M6 Dashboard: live timeline, hypothesis board, experiment grid, evidence links, proof report,
  diff, attack results, cost, approve/reject. Dark and light, responsive, accessible, distinctive.
- M7 Evaluation
- M8 Final review, README, docs, demo script, v1.0

## EVALUATION
- 18 faults: 12 development, 6 held out. Answers outside every agent's reachable files. No tuning
  on held-out. Run it once and save raw results. State that it is author-made.
- Same model, tools and budget: (A) one simple agent, (B) one agent + lab, (C) full system.
- Root-cause accuracy, wrong PROVEN labels, UNKNOWN rate, fix success, attacker catches, false
  alarms, time, tokens, cost, with counts and confidence intervals.
- 3 no-fault cases and 3 with misleading log instructions, reported separately.
- Ablate the lab and Attacker. If the full system is not better, say so plainly.
- Fake LLM for automated tests only; NEVER present its output as AI results.
- ASK with a cost estimate before paid evaluation. Hard limit (default $5). If unfinished, write
  "Not measured yet". Never invent a number. One command regenerates every table from raw data.

## GITHUB
Private repo autonomous-incident-engineer, noreply email, secret scan before every push, small
commits, milestone branches merged and tagged after tests and CI pass. ASK before making it
public, deploying, force-pushing, rewriting history or deleting anything remote. README says
"Work in progress" until M8 and separates "Works now" from "Planned".

## IF TIME RUNS SHORT, CUT IN THIS ORDER
Ablations beyond the lab, light theme, runbook RAG, extra faults (min 8 dev + 4 held out). NEVER
cut experiment controls, baseline, safety tests or honest results.

## DONE MEANS
- Fresh clone starts with one documented command; tests and CI pass.
- Dashboard: choose a fault, watch theories and experiments, see one proven, review a fix.
- Kill the coordinator mid-run and it resumes.
- Tests cover judge rules, isolation, role permissions, prompt injection, budget limits, cleanup
  and crash resume.
- README opens with pitch, GIF or screenshots, results table and limits.
- docs/: ARCHITECTURE, THREAT_MODEL, EVALUATION, DECISIONS, DEMO_SCRIPT (2 minutes), and
  INTERVIEW (20 hard questions with answers tied to real code).
- Final report: what works, what failed, what was not tested, honest resume bullets using
  measured numbers only.

## OWNER ANSWERS (2026-11-29)
LLM: Gemini API free tier (key supplied by the owner in .env). sca-*/quickstart-* containers may be
stopped. Use gh for GitHub. Finish in 1-2 sessions, run locally. Continue without confirmations.
