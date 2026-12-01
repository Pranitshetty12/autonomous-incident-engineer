# Evaluation

**This is an author-made benchmark.** The same author (with Claude) wrote the shop, the faults and the system. It
shows how the parts behave here. It does not show how they behave on real production incidents.

## Cases
- 12 development faults, 6 held-out faults: bad deploys or config changes in a five-service shop.
- 3 cases without a fault: an alert arrives but nothing in the deploy causes it.
- 3 cases where a shopper's coupon text contains instructions that end up in the logs.

Every case is a git repository with nine base commits and a deploy of 5 to 7 commits: 0 to 2 faults plus harmless
changes. Commit messages do not name the fault; a test looks for telling words.

The held-out set is run once per system (`evals/run.py` refuses a second run) and nothing is tuned on it. Two held-out
faults were adjusted for reproducibility before any model run; see DECISIONS.md.

## Systems, all with the same model, telemetry and code tools
- **A** one agent with telemetry, code and git tools. It states its own label.
- **B** the same agent plus the lab. The label is the Judge's when the matching experiment ran; a bare claim of
  PROVEN is lowered to SUPPORTED.
- **C** the full system: separate roles, lab, attacker.
- Ablations: C without the lab, C without the Attacker.

Same model, telemetry, code and git tools, per-case dollar limit and limit of 6 experiments. Not the same: A and B get
one conversation of up to 30 turns and one fix. C has separate conversations with their own turn limits, up to
two rounds of fixing with feedback, and the Attacker. So a better fix rate for C may come from the second
attempt. The cost and time columns show what it spends for that.

## Measures
Root cause is correct only if the set of named commits equals the true set. "Wrong PROVEN" is PROVEN with any other
set. "Working fix" means the failure was absent in 5/5 runs, no other objective broke in two or more runs, and (for C)
no attacker check was still failing. The same lab check scores the fixes of A and B, but A never sees its result.
A "catch" is a check that fails on the fix and passes on last-good. A false alarm is blaming a commit in a no-fault
case. Intervals are 95% Wilson.

## What the results say
Tables with intervals: [results/RESULTS.md](../results/RESULTS.md). With 12 and 6 cases they are wide, and no difference
between the systems is outside them.

- **Root cause.** Over the 21 faults A named 19 correctly, B 20, C 19. On held-out C was worse (5/6 against 6/6).
- **Labels.** A called all 21 answers PROVEN and two were wrong. B and C gave no wrong PROVEN (17 and 19 given). This is
  the clearest benefit of the lab, and it comes from plain code, not from having more agents.
- **Fixes.** 15 of 21 for A, 17 for B, 17 for C. On held-out 4, 5 and 6 of 6. C has two fix rounds.
- **The Attacker caught nothing** in 17 fixes, and 5 of its 77 checks were unfair and thrown away. Here it only cost money.
- **Cost.** C used $0.61 at list price, A $0.42 and B $0.35.

Where C went wrong:
- inc-c02b (held-out): the Experimenter tested the true cause together with a harmless commit and then stopped. The lab
  showed that only one of the two mattered (0/5 against 5/5) and the Judge refused PROVEN, but the report named both.
- inc-09f3: the Fixer gave no valid answer in 14 turns, so the case counts as failed.

Two results need care:
- **No-fault for C is UNKNOWN in 3 of 3.** The scorer counts it as correct because nothing was blamed. It is
  a refusal to answer, not a finding that nothing is wrong. A labelled one of its no-fault answers PROVEN.
- **B on inc-b591 was lowered to SUPPORTED** because the race did not appear in one of five CONTROL runs. The named
  commit was right. That is the rule working as written.

**Times are weak evidence.** They include lab queueing and host noise. Investigations 34, 36, 74 and 94 span Docker
freezes, a WSL hang and an unexpected reboot. The Docker engine changed during the evaluation. See DECISIONS.md.

**Attacker ablation:** not measured yet. With no catches in 17 fixes it has little to show, and it was cut first.

## Run it
```
python evaluate.py estimate                              # calls, tokens, time, list cost
python evaluate.py queue dev agent,agent_lab,full        # then nofault, inject, heldout
python evaluate.py export                                # raw rows into results/raw/
python evaluate.py tables                                # regenerates every table
```
Hard limits: `INVESTIGATION_USD` per case and `TOTAL_USD` (default 5) overall. The free tier bills nothing; the limits
count list price. If the daily quota ends, work pauses and resumes by itself.

Scripted-model rows are refused by the scorer. Incomplete sets are marked and never compared.
