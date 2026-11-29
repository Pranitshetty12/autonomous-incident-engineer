"""Author tools, not used by agents.

  python -m aie.lab.calibrate check [ids]   run last-good and HEAD once, show which objectives break
  python -m aie.lab.calibrate gate [ids]    full controlled experiment with the true cause as suspect
"""
import json
import sys
import time
from pathlib import Path

from aie import judge
from aie.lab import experiment, gitops, sandbox
from aie.lab.assets import traffic
from shopgen.generate import build
from shopgen.scenarios import BY_ID, SCENARIOS

REPOS = Path("/repos")


def prepare(scenario):
    info = build(scenario, REPOS / scenario.id)
    script = experiment.put_input(scenario.id, traffic.record(scenario.seed, scenario.coupon))
    return {**info, "repo": REPOS / scenario.id, "script": script}


def check(scenario):
    ctx = prepare(scenario)
    line = {}
    for name, sha in (("good", ctx["good"]), ("head", ctx["head"])):
        tree = gitops.materialise(ctx["repo"], gitops.tree_for(ctx["repo"], sha), experiment.TREES)
        started = time.time()
        for _ in range(3):
            r = sandbox.run(tree, ctx["script"])
            if r.get("healthy"):
                break
        if not r.get("healthy"):
            print(scenario.id, name, "UNHEALTHY", r, flush=True)
            return
        line[name] = (f"{time.time()-started:.0f}s", r)
    good, head = line["good"][1], line["head"][1]
    print(scenario.id, scenario.title, "| signal", scenario.signal["metric"], scenario.signal["route"],
          "good", judge.value(scenario.signal, good), "head", judge.value(scenario.signal, head),
          "| good breaches", [(b["metric"], b["route"]) for b in judge.breaches(good)],
          "| head breaches", [(b["metric"], b["route"], round(judge.value(b, head), 3)) for b in judge.breaches(head)],
          "|", line["good"][0], line["head"][0], {k: v["p95_ms"] for k, v in good["routes"].items()}, "lag", good["lag_p99_ms"], head["lag_p99_ms"], flush=True)


def gate(scenario):
    ctx = prepare(scenario)
    plan = gitops.plan(ctx["repo"], ctx["head"], ctx["good"], ctx["causes"], scenario.seed)
    plan["repo"] = ctx["repo"]
    started = time.time()
    runs = experiment.execute(plan, ctx["script"], scenario.signal, reps=judge.REPS, seed=scenario.seed,
                              on_run=lambda r: print("  ", r["condition"], r["rep"], r["present"], r["value"], "tries",
                                                     r["attempts"], flush=True))
    print(json.dumps({"scenario": scenario.id, "title": scenario.title, "signal": scenario.signal,
                      "label": judge.label(runs), "tally": judge.tally(runs),
                      "values": {c: [round(r["value"], 3) if r["value"] is not None else None
                                     for r in runs if r["condition"] == c] for c in judge.CONDITIONS},
                      "seconds": round(time.time() - started), "leftovers": sandbox.leftovers()}), flush=True)


if __name__ == "__main__":
    experiment.install_assets()
    sandbox.sweep()
    chosen = [BY_ID[i] for i in sys.argv[2:]] or [s for s in SCENARIOS if s.split != "nofault"]
    for item in chosen:
        {"check": check, "gate": gate}[sys.argv[1]](item)
