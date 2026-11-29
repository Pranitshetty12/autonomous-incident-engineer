# Plan

Machine: Ryzen 5 4600H (12 threads), 8 GB RAM, Docker Desktop with 3.8 GB, Windows 11.
The RAM limit drives the design: one slim Python image for everything, and the shop only runs
while an incident is being captured or tested.

## Processes and what each may touch

| Service | LLM key | Docker socket | Telemetry | App DB | Internet |
|---|---|---|---|---|---|
| api (dashboard, approvals) | no | no | no | yes | not needed |
| coordinator (agents, plain-code order) | yes | **no** | via MCP only | yes | LLM only |
| mcp (role-checked tools) | no | no | read-only user | audit, RAG | not needed |
| lab (deterministic runner) | **no** | yes | no | job queue | not needed |

## Flow
1. `lab` deploys a scenario: last-good revision, then HEAD, with recorded traffic -> OTel -> ClickHouse.
2. Plain code evaluates SLOs. A breach opens an incident with a fixed failure signal.
3. Investigator (MCP tools) returns ranked hypotheses naming suspect commits.
4. Experimenter picks suspect and stage. `lab` runs sandboxes. Judge labels in plain code.
5. Fixer proposes a patch. Attacker writes checks without seeing it. `lab` runs both.
6. A human approves -> local branch + PR text. Nothing is pushed or deployed.

## Lab
One git tree per condition, mounted read-only (volume subpath) into an internal-network Compose
project with tmpfs Postgres. 4 conditions x 5 repetitions, shuffled by a stored seed.

## Order
M1 -> M2 gate -> M3 -> M4 (v0.1) -> M5 -> M6 -> M7 -> M8 (v1.0). See REQUIREMENTS.md.
