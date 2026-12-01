# Demo, 2 minutes

Before: `python start.py`, capture one incident, start the full system on it about 25 minutes ahead and leave it
running; the plates fill slowly.

- **0:00** "A deploy of six commits went out and checkout started failing. Dashboards tell you *what* broke. I wanted
  to know *which change* broke it, and be able to prove it." Show the before and after numbers on the case page.
- **0:20** Theories. "The Investigator chose its own queries. Each theory names a commit and a prediction that can turn
  out wrong." Open Evidence and click through to the SQL it ran.
- **0:45** Plates. "Every well is a full copy of the shop replaying the same traffic. Violet means the failure is there.
  Broken, suspect reversed, an unrelated change reversed, suspect restored, five times each in random order. The label
  comes from a small file of plain code, not from the model."
- **1:10** Open a finished case of the single agent with the lab on inc-f35e, prepared beforehand. "These suspects looked
  likely. Reversing them changed nothing." The full system usually tests one suspect, so its own case has no such plate.
- **1:25** Fix and attacker. "The Attacker wrote these checks before the fix existed and cannot read the code. If one
  is marked discarded: it fails on the good version too, so it was thrown away."
- **1:40** Approve. "A person decides. It makes a local branch and PR text. Nothing can deploy."
- **1:50** Results table. Say the measured numbers, including where the full system did not win, and that the
  benchmark is author-made.

Kill demo, if asked: `docker kill aie-coordinator-1 aie-lab-1`, then `docker compose up -d`. The same experiment
continues at the next missing well.
