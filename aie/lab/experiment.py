"""Execute an experiment: every condition, repeated, in a random but recorded order."""
import json
import os
import random
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aie import judge
from aie.lab import gitops, sandbox

TREES = Path(os.environ.get("TREES_ROOT", "/trees"))
BUSY = "host too busy to measure"
PARALLEL = int(os.environ.get("LAB_PARALLEL", "1"))


def install_assets():
    target = TREES / "_code"
    target.mkdir(parents=True, exist_ok=True)
    for file in (Path(__file__).parent / "assets").iterdir():
        if file.is_file():
            shutil.copyfile(file, target / file.name)


def put_input(name: str, data) -> str:
    """Store one input in its own directory, so a sandbox sees only what it needs."""
    target = TREES / "_in" / name
    target.mkdir(parents=True, exist_ok=True)
    (target / "data.json").write_text(json.dumps(data))
    return name


def order(conditions, reps: int, seed: int) -> list[tuple[str, int]]:
    """Shuffle within each repetition, so slow drift on the machine hits every condition alike."""
    rng = random.Random(seed)
    out = []
    for rep in range(reps):
        block = list(conditions)
        rng.shuffle(block)
        out += [(c, rep) for c in block]
    return out


def execute(plan: dict, script: str, signal: dict, *, reps: int, seed: int, conditions=judge.CONDITIONS,
            done=(), on_run=lambda run: None, run=sandbox.run, stop=lambda: False,
            pause=time.sleep) -> list[dict]:
    """Run what is not in `done`. Each finished run is handed to `on_run` before the next starts."""
    for tree in set(plan["trees"].values()):
        gitops.materialise(plan["repo"], tree, TREES)
    finished = {(r["condition"], r["rep"]) for r in done}
    todo = [x for x in order(conditions, reps, seed) if x not in finished]

    def one(item):
        condition, rep = item
        if stop():
            return None
        broken_runs = 0
        for attempt in range(1, 9):  # an invalid run says nothing, so it is repeated
            result = run(plan["trees"][condition], script)
            seen = judge.present(signal, result)
            if seen is not None:
                break
            if result.get("reason") == BUSY:
                pause(min(15 * attempt, 60))  # give the host time to calm down
                continue
            broken_runs += 1
            if broken_runs == 3:
                break
        record = {"condition": condition, "rep": rep, "attempts": attempt, "present": seen,
                  "value": judge.value(signal, result), "tree": plan["trees"][condition], "result": result}
        on_run(record)
        return record

    with ThreadPoolExecutor(PARALLEL) as pool:
        fresh = [r for r in pool.map(one, todo) if r]
    return list(done) + fresh
