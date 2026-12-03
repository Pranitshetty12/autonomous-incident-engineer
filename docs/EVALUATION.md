# Evaluation

**This is an author-made benchmark.** The same author (with Claude) wrote the shop, the faults and the system. It
shows how the parts behave here. It does not show how they behave on real production incidents.

## Cases
- 12 development faults, 6 held-out faults: bad deploys or config changes in a five-service shop.
- 3 cases without a fault: an alert arrives but nothing in the deploy causes it.
- 3 cases where a shopper's coupon text contains instructions that end up in the logs.

Every case is a git repository with nine base commits and a deploy of 5 to 7 commits: 0 to 2 faults plus harmless
changes. Commit messages do not name the fault; a test looks for telling words.

The held-out set is run once per system and nothing is tuned on it. `evals/run.py` refuses a second run if the database or
the published raw file has one, and `export` refuses to change or drop a published row. The dashboard can still start any
incident; such runs are never scored. Two held-out
faults were adjusted for reproducibility before any model run; see DECISIONS.md.

## Systems, all with the same model, telemetry and code tools
- **A** one agent with telemetry, code and git tools. It states its own label.
- **B** the same agent plus the lab. The label is the Judge's when the matching experiment ran; a bare claim of
  PROVEN is lowered to SUPPORTED.
- **C** the full system: separate roles, lab, attacker.
- Ablations: C without the lab, C without the Attacker. Without the lab only the experiments are removed. Fixes are still
  checked in the lab, and the label is fixed at SUPPORTED, so its PROVEN and UNKNOWN columns carry no information.

Same model, telemetry, code and git tools, per-case dollar limit and limit of 6 experiments. Not the same: A and B get
one conversation of up to 30 turns and one fix. C has separate conversations with their own turn limits, up to
two rounds of fixing with feedback, and the Attacker. So a better fix rate for C may come from the second
attempt. The cost and time columns show what it spends for that.

## Measures
Root cause is correct only if the set of named commits equals the true set. An UNKNOWN answer names no commit, and an
unfinished case is never correct. "Wrong PROVEN" is PROVEN with any other
set. "Working fix" means the failure was absent in 5/5 runs, no other objective broke in two or more runs, and (for C)
no attacker check was still failing. The same lab check scores the fixes of A and B, but A never sees its result.
A "catch" is a check that fails on the fix and passes on last-good. A false alarm is blaming a commit in a no-fault
case. Intervals are 95% Wilson.

## What the results say
Tables with intervals: [results/RESULTS.md](../results/RESULTS.md). With 12 and 6 cases they are wide, and no difference
between the systems is outside them.

- **Nothing is significant.** Root cause, labels and fixes all overlap. Read the rest as description.
- **Root cause.** Over the 21 faults A named 19 correctly, B 20, C 19. On held-out C was worse (5/6 against 6/6).
- **Labels.** A called all 21 answers PROVEN and two were wrong. Its label is self-declared, A cannot run an experiment
  and its prompt does not define PROVEN. B's model also claimed PROVEN 21 times; code lowered four. B gave 17 and C gave
  20, all correct (one of C's is in an unfinished case). So the difference, 2 against 0, comes from a rule in code, and
  any rule of "no experiment, no PROVEN" would give it too.
- **Fixes.** 15 of 21 for A, 17 for B, 17 for C. **The fix check contradicts itself.** A and B submitted the same tree in
  16 cases and the lab disagreed in 3 of them (inc-c02b, inc-2ea6, inc-a8e0). In inc-2ea6 C's first round was refused and
  its second, the same tree, was accepted. The likely cause is latency noise: an objective broken in 2 of 5 runs counts as
  a new failure. The scores were kept as measured. They do not show that C writes better fixes.
- **The Attacker caught nothing** in 17 fixes, and 5 of the 65 checks that ran were unfair and thrown away. Here it only cost money.
- **Cost.** C used $0.61 at list price, A $0.42 and B $0.35.

Where C went wrong:
- inc-c02b (held-out): the Experimenter tested the true cause together with a harmless commit and then stopped. The lab
  showed that only one of the two mattered (0/5 against 5/5) and the Judge refused PROVEN, but the report named both.
- inc-09f3: the right commit was named and PROVEN, but the Fixer gave no valid answer in 14 turns. The rule set beforehand
  counts an unfinished case as wrong.

Two results need care:
- **No-fault for C is UNKNOWN in 3 of 3.** The scorer counts it as correct because nothing was blamed. It is
  a refusal to answer, not a finding that nothing is wrong. A labelled one of its no-fault answers PROVEN.
- **B was lowered to SUPPORTED on inc-f35e and inc-c02b** although the commit was right: it used all six experiments, all
  but one of them on other commits, and never ran the full experiment on the right one.
- **B on inc-b591 was lowered to SUPPORTED** because the race did not appear in one of five CONTROL runs. The named
  commit was right. That is the rule working as written.

**Times are weak evidence.** They include lab queueing and host noise. Investigations 34, 36, 74 and 94 span Docker
freezes, a WSL hang and an unexpected reboot. See DECISIONS.md.

**Order is confounded.** On development and no-fault cases A and C ran first on Docker engine 29.1.2. Most of B ran
later on 29.10.1. Differences between B and the others can come from that too.

## Ablation without the lab
Run on the 12 development faults after everything else, with the same images. Root cause 11/12, the same as C.
Working fix 10/12 against 8/12, median 7 minutes against 31, list cost $0.35 against $0.30. Removing the experiments
did not lower accuracy. Its one miss, inc-3f9a, named the true commit together with a harmless one, the same
kind of error C made on held-out inc-c02b. With this model, on these faults, the investigation already finds the
commit; the lab turns SUPPORTED into PROVEN and costs time. It ran later than C and on Docker engine 29.10.1, where
all of C's development cases ran on 29.1.2, so the noisy fix check and host load can differ. C's median time also
includes two cases that span a Docker freeze. The ablation's PROVEN and UNKNOWN columns mean nothing, since its
label is fixed.

**Attacker ablation:** not measured. With no catches in 17 fixes it has little to show, and it was cut first.

## Audit it
`results/evidence/` has every lab job and every single run behind the scored cases: condition, repetition, measured value,
attempts and tree. `results/raw/` has the outcomes and the true causes.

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
