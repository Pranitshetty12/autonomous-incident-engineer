"""Execute an experiment: every condition, repeated, in a random but recorded order."""
import os
import random
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aie import judge
from aie.lab import gitops, sandbox

TREES = Path(os.environ.get("TREES_ROOT", "/trees"))
PARALLEL = int(os.environ.get("LAB_PARALLEL", "2"))


def install_assets():
    target = TREES / "_lab"
    target.mkdir(parents=True, exist_ok=True)
    for file in (Path(__file__).parent / "assets").iterdir():
        if file.is_file():
            shutil.copyfile(file, target / file.name)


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
            done=(), on_run=lambda run: None, run=sandbox.run, stop=lambda: False) -> list[dict]:
    """Run what is not in `done`. Each finished run is handed to `on_run` before the next starts."""
    for tree in set(plan["trees"].values()):
        gitops.materialise(plan["repo"], tree, TREES)
    finished = {(r["condition"], r["rep"]) for r in done}
    todo = [x for x in order(conditions, reps, seed) if x not in finished]

    def one(item):
        condition, rep = item
        if stop():
            return None
        for attempt in (1, 2):  # an invalid run says nothing, so it is repeated once
            result = run(plan["trees"][condition], script)
            seen = judge.present(signal, result)
            if seen is not None:
                break
        record = {"condition": condition, "rep": rep, "attempts": attempt, "present": seen,
                  "value": judge.value(signal, result), "tree": plan["trees"][condition], "result": result}
        on_run(record)
        return record

    with ThreadPoolExecutor(PARALLEL) as pool:
        fresh = [r for r in pool.map(one, todo) if r]
    return list(done) + fresh
