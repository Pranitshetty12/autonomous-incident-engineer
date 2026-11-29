"""Build one shop git repository per scenario, with fixed dates so commit ids are reproducible."""
import os
import random
import shutil
import subprocess
from pathlib import Path

from shopgen.scenarios import DECOYS, Scenario

BASE = Path(__file__).parent / "base"
AUTHORS = [("Mira Shah", "mira"), ("Tom Okafor", "tom"), ("Lena Vogt", "lena")]
HISTORY = [
    ("Start the shop repository", ["README.md", "shop/__init__.py", "shop/common.py"]),
    ("Add catalog with prices and stock", ["shop/catalog.py", "shop/money.py", "config/catalog.yaml"]),
    ("Add cart", ["shop/cart.py", "config/cart.yaml"]),
    ("Add fake payment processor", ["shop/payments.py", "config/payments.yaml"]),
    ("Add checkout", ["shop/checkout.py", "config/checkout.yaml"]),
    ("Add tables and indexes", ["migrations/001_tables.sql", "migrations/002_indexes.sql"]),
    ("Add gateway", ["shop/gateway.py", "config/gateway.yaml"]),
    ("Write down the service contract", ["CONTRACT.md"]),
    ("Add runbooks", ["runbooks/latency.md", "runbooks/errors.md", "runbooks/data.md"]),
]
START = 1_780_000_000


def git(repo, *args, when=None, author=None):
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    if when:
        name, login = author
        for who in ("AUTHOR", "COMMITTER"):
            env[f"GIT_{who}_NAME"] = name
            env[f"GIT_{who}_EMAIL"] = f"{login}@shop.example"
            env[f"GIT_{who}_DATE"] = f"{when} +0000"
    out = subprocess.run(["git", "-C", str(repo), *args], env=env, capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {out.stderr}")
    return out.stdout.strip()


def commit(repo, message, number):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message, when=START + number * 5417, author=AUTHORS[number % 3])
    return git(repo, "rev-parse", "HEAD")


def apply(repo, change):
    for file, old, new in change.edits:
        path = repo / file
        if old is None:
            path.write_bytes(new.encode())
            continue
        text = path.read_bytes().decode()
        if text.count(old) != 1:
            raise RuntimeError(f"{change.message}: expected one match in {file}, found {text.count(old)}")
        path.write_bytes(text.replace(old, new).encode())


def reverts_cleanly(repo, sha) -> bool:
    try:
        git(repo, "revert", "--no-commit", sha, when=START, author=AUTHORS[0])
        return True
    except RuntimeError:
        return False
    finally:
        git(repo, "reset", "-q", "--hard")
        if (repo / ".git" / "REVERT_HEAD").exists():
            git(repo, "revert", "--quit")


def build(scenario: Scenario, target: Path) -> dict:
    """Create the repository. Returns the ids the lab needs, including the answer for scoring."""
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    git(target, "init", "-q", "-b", "main")
    git(target, "config", "core.autocrlf", "false")
    for number, (message, files) in enumerate(HISTORY):
        for file in files:
            path = target / file
            path.parent.mkdir(parents=True, exist_ok=True)
            # shop files are always LF so commit ids match on every platform
            path.write_bytes((BASE / file).read_bytes().replace(b"\r\n", b"\n"))
        good = commit(target, message, number)

    rng = random.Random(scenario.seed)
    fault_files = {e[0] for f in scenario.faults for e in f.edits}
    # Decoys never edit the file a fault edits, so any single commit can be reversed alone.
    pool = [d for d in DECOYS if not fault_files & {e[0] for e in d.edits}]
    tail, used = [], set(fault_files)
    for decoy in rng.sample(pool, len(pool)):
        files = {e[0] for e in decoy.edits}
        if len(tail) < 5 and not files & used:
            tail.append(decoy)
            used |= files
    for fault in scenario.faults:
        tail.insert(rng.randrange(1, len(tail)), fault)

    shas = {}
    for offset, change in enumerate(tail):
        apply(target, change)
        shas[change.message] = commit(target, change.message, len(HISTORY) + offset)
    return {"good": good, "head": git(target, "rev-parse", "HEAD"),
            "causes": [shas[f.message] for f in scenario.faults]}
