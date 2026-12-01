# Architecture

```mermaid
flowchart LR
  P[Person, browser] --> API[api: state and approvals]
  API --> PG[(Postgres + pgvector)]
  CO[coordinator: plain-code order, limits, resume] --> PG
  CO -- model calls --> LLM[Gemini]
  CO -- signed role token --> MCP[mcp: read-only tools]
  MCP -- per-incident read-only user --> CH[(ClickHouse)]
  MCP -- read-only mount --> R[(shop repositories)]
  LAB[lab: deterministic runner] --> PG
  LAB -- Docker socket --> S[sandboxes: 5 services, database, traffic]
  LAB --> R
  S -- capture only --> OT[OpenTelemetry collector] --> CH
```

## Who may do what
| Process | Model key | Docker | Telemetry | Scenario answers | Internet |
|---|---|---|---|---|---|
| coordinator | yes | no | only through mcp | not in image | yes, for the model |
| mcp | no | no | one incident, SELECT only | not in image | no |
| lab | no | yes | writes | yes, needs them to build scenarios | no |
| api | no | no | no | only totals, `summary.json` | reachable, not used |

`tests/test_safety.py` checks the keys, the socket, the images and the network of lab and mcp. It does not check the
network of api. The coordinator's process holds the signing key, from which the ClickHouse passwords are derived, so "only
through mcp" describes its code, not a hard barrier.

## One incident
1. **Capture** (`aie/lab/worker.py: capture`). The lab builds the scenario's git repository, runs the recorded
   traffic on the last good revision and on HEAD, and stores traces and logs per incident.
2. **Investigate** (`aie/coordinator.py: investigate`). The Investigator picks its own SQL, searches and commits,
   and returns at most four hypotheses. Code rejects suspects that are not commits of this deploy.
3. **Test** (`test`, `choose`, `experiment`). The Experimenter picks screen, prove, prove_joint or stop. The lab
   runs it. `aie/judge.py` labels it.
4. **Fix** (`fix`). The Attacker writes checks first. The Fixer then proposes edits or a revert. The lab applies
   it in a worktree, runs the traffic five times, then runs the attacker checks on the fix and on last-good.
5. **Approve** (`aie/api.py: decide`). A person with the approval token decides. Only then does the lab create a
   local branch, and it checks the approval again itself.

## The lab
A condition is a git tree. `aie/lab/gitops.py` makes the four trees, exports each once into a volume under its
tree id, and the sandbox mounts that directory read-only. REAPPLY must equal BROKEN byte for byte; a test checks
this for every commit of every scenario. The database is a copy of one seeded template on tmpfs, traffic is one
recorded script per incident, and repetitions are shuffled inside blocks with a stored seed so slow drift on the
host touches each condition alike.

A run that is unhealthy, times out or ran on a busy host is *invalid*. It is tried again, up to eight attempts in all and
at most three that failed for another reason than a busy host. It is never counted as absence, and one run that is still
invalid after that is enough to prevent PROVEN.

## Crash resume
Steps, model turns, tool results, jobs and single runs are each stored when they finish. After a crash the
coordinator runs the same code from the top: stored steps return, stored turns are replayed, and the lab continues
with the runs that are missing. `tests/test_flow.py: test_crash_resume_repeats_nothing` kills it at every turn.
