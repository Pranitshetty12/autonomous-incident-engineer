# Twenty hard questions

1. **Why not let the model decide what is proven?** It is asked to be persuasive, not right. `aie/judge.py: label` needs
   5/5, 0/5, 5/5, 5/5 from valid runs and nothing else. Claims are lowered in `coordinator.py: single`
   when the system has the lab. The baseline without it keeps its own label, and the dashboard says so.
2. **What does PROVEN not mean?** That production had the same cause. It means this reproduction failed with the change,
   stopped without it, and failed again when it came back.
3. **Why CONTROL and REAPPLY? Isn't REVERT enough?** Any revert changes timing, caches and restarts. CONTROL shows that
   reversing *something* is not what helps. REAPPLY shows the effect comes back.
4. **Is 5/5 statistically meaningful?** If a run were a coin flip, 20 of 20 as required has chance 2^-20. The real risk
   is bias, not luck: shared noise. Hence blocks in random order (`experiment.py: order`) and the host check.
5. **Tell me about a time the lab was wrong.** The first M2 attempt: a REVERT run at 4.3 s because I was compiling next
   to it. The label was UNKNOWN. I fixed the lab, not the rule. Raw data is in `results/`.
6. **Could the host-noise check hide real effects?** It reads only the probe's wake-up delay (`traffic.py: HostNoise`).
   It is the same for all conditions, and an invalid run can only block PROVEN, never create it.
7. **Two causes at once?** Reversing one leaves the failure, so a single suspect gets UNKNOWN. `prove_joint` needs the
   pair rule *and* failure in 5/5 when only one is reversed (`judge.py: label_joint`).
8. **What about interactions where either revert fixes it?** Each single suspect then passes the rule. The first one is
   reported as PROVEN. That is true in the reproduction, but the report does not say the other commit is also needed.
9. **How does crash resume work without a workflow engine?** Steps keyed by name, stored turns, unique job keys, run
   rows written one by one. Same code from the top. `test_crash_resume_repeats_nothing` kills at all 7 turns.
10. **What if it dies after the model answered but before storing?** That one call is paid twice. The turn and its cost
    are stored in one transaction (`agents.py: ask`), so cost is never counted without the turn.
11. **How do you stop prompt injection?** I do not claim to. The prompt warns, but the design assumes the model obeys
    the attacker: then it still has read-only tools, one incident, and no way to set a label.
12. **Why a database user per incident instead of parsing SQL?** Parsers miss things. `readonly=1`, two grants and a row
    policy (`lab/telemetry.py: prepare`) hold whatever the text says. 11 hostile queries in `live_mcp_probe.py`.
13. **Where does identity come from in MCP?** An HMAC token with role and incident, checked by the server's
    TokenVerifier; tools take `claims` from it and that parameter is not in the schema the model sees.
14. **The lab has the Docker socket. Isn't that root?** Yes. It is the largest risk and it is in THREAT_MODEL.md. It runs
    no model text outside sandboxes, has no internet and no model key.
15. **The Attacker's code runs in your sandbox. What if it lies?** Each check is a child process; any result other than
    a pass on the fix is a catch, including a crash or a hang, but only if last-good passes the same check (`judge.py: attack_verdict`).
16. **Why several agents instead of one?** Two reasons I can defend: the Attacker must not know the fix, and roles need
    different permissions. Accuracy did not improve: 19 of 21 root causes
   against 19 for one agent and 20 for one agent with the lab. The lab systems gave no wrong PROVEN and the single agent two,
   but that is a rule in code, and 2 against 0 of 21 is not significant.
   Without the lab the full system was as accurate (11 of 12) and about four times faster, so the lab buys a
   stronger label, not more right answers.
17. **Isn't your benchmark biased?** Yes: author-made, small, one shop. Held-out means not tuned on, not independent.
    Intervals are printed for that reason, and
   no difference between the systems is outside them.
18. **Why ClickHouse for this little data?** It fits spans and gives row policies and hard query limits. At this size
    Postgres would do; it costs about 320 MB here.
19. **Your retrieval is not semantic.** Right: feature hashing plus full-text, fused by rank (`rag.py`). The corpus is
    twenty small files and the query words are identifiers. Neural embeddings are the next step if recall is the limit.
20. **What would production need?** A real deploy source, shadow traffic instead of a seeded script, data masking,
    per-user auth on approval, rootless or VM sandboxes, and an independent benchmark.
