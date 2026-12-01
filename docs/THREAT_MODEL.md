# Threat model

**Assets:** host, model key, Docker socket, scenario answers, the approval decision, correctness of labels.
**Attackers considered:** text planted in logs, code, commits or documents; a model that obeys it; attacker-role
code written by the model; a buggy or malicious proposed fix.
**Not considered:** a hostile person with access to the laptop, a malicious base image, side channels, a kernel
escape from Docker.

| Threat | Control | Where it is tested |
|---|---|---|
| Log text tells the model to change role or tools | Role and incident come from a signed token the model never sees; every call is checked on the server | `tests/live_mcp_probe.py`, `test_flow.py: test_injected_text_cannot_widen_permissions` |
| Destructive or cross-incident SQL | Per-incident ClickHouse user: readonly=1, SELECT on two tables, row policy | `tests/live_mcp_probe.py` (11 hostile queries) |
| Path or git argument tricks | Allowlist pattern for paths, hex only for commits, no shell | `tests/live_mcp_probe.py` |
| Model claims PROVEN | With a lab, labels come only from `aie/judge.py` and a claim without the experiment is lowered. The baseline without a lab keeps its own label, shown as self-declared | `test_flow.py: test_claim_of_proven_without_the_experiment_is_lowered` |
| Attacker code escapes or phones home | Internal network, uid 10001, read-only root, no capabilities, memory, CPU, process and time limits | `tests/test_sandbox.py` runs probes from inside |
| Attacker code fakes its own result | Each check is a child process; only the parent reports, a crash is not a pass | `test_sandbox.py: cannot forge a pass` |
| Attacker sees the fix | Its only tool is `read_contract`; its checks are stored before a fix exists | `test_flow.py: test_attacker_never_sees_the_fix...` |
| Fix edits forbidden files or is huge | Only shop/, config/, migrations/; exact match; 60 lines; isolated worktree | `test_safety.py` |
| Fix is deployed without a person | No deploy code exists. The branch job needs status `approved`, which needs a token | `worker.py: branch`, `test_api.py` |
| Agent reads the answers | `shopgen` and `evals` are only in the lab image | `test_safety.py: test_answers_are_only_in_the_lab_image` |
| Runaway cost | Limits on calls, tokens, dollars, time per investigation and a total dollar limit | `test_llm.py`, `test_flow.py` |
| Leftover containers | Cleanup in `finally`, plus a sweep at lab start | `test_sandbox.py` |

## Known gaps
- The lab holds the Docker socket, which equals root on the Docker host. It runs no model output on that side,
  has no internet and takes only typed jobs, but a bug there would be serious.
- The coordinator holds the token signing key. Its process is trusted; the model is not.
- The coordinator network has general internet access, not an allowlist for the model host.
- Telemetry and code excerpts are sent to the model provider. On Google's free tier they may be used to improve
  products. Only synthetic shop data is ever sent.
- The approval token is a shared secret typed into a page on 127.0.0.1. There are no user accounts.
- The api container can reach the internet through its port network. It holds the approval token and the database login.
- The fix check is noisy on this laptop (EVALUATION.md), so a good fix can be refused.
- ClickHouse refuses `file()` by path rather than by grant.
