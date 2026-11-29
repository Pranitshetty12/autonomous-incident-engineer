"""Turn (repository, condition) into a directory of files the sandbox can mount read-only."""
import os
import random
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{40}$")


class GitError(RuntimeError):
    pass


def git(repo, *args, input=None) -> str:
    env = {"PATH": os.environ["PATH"], "HOME": tempfile.gettempdir(), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "lab", "GIT_AUTHOR_EMAIL": "lab@local",
           "GIT_COMMITTER_NAME": "lab", "GIT_COMMITTER_EMAIL": "lab@local", "GIT_TERMINAL_PROMPT": "0",
           "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    out = subprocess.run(["git", "-c", "safe.directory=*", "-c", "core.autocrlf=false", "-c", "core.hooksPath=/dev/null",
                          "-C", str(repo), *args], env=env, capture_output=True, text=True, encoding="utf-8",
                         input=input, timeout=60)
    if out.returncode:
        raise GitError(f"git {args[0]} failed: {(out.stderr or out.stdout)[:400]}")
    return out.stdout


def recent(repo, good, head="main") -> list[dict]:
    """Commits in the deploy under investigation, oldest first."""
    rows = []
    for line in git(repo, "log", "--reverse", "--format=%H%x09%an%x09%aI%x09%s", f"{good}..{head}").splitlines():
        sha, author, date, subject = line.split("\t", 3)
        files = git(repo, "show", "--format=", "--name-only", sha).split()
        rows.append({"sha": sha, "author": author, "date": date, "subject": subject, "files": files})
    return rows


def pick_control(commits: list[dict], suspects: list[str], seed: int) -> str | None:
    """An unrelated change: not a suspect, touches no suspect file, and is not only documentation."""
    touched = {f for c in commits if c["sha"] in suspects for f in c["files"]}
    options = [c["sha"] for c in commits if c["sha"] not in suspects and not touched & set(c["files"])
               and any(not f.endswith(".md") for f in c["files"])]
    return random.Random(seed).choice(sorted(options)) if options else None


def tree_for(repo, head, reverse=(), reapply=(), patch=None, checkout_from=None) -> str:
    """Return the tree id of head with commits reversed, optionally restored, optionally patched."""
    for sha in (head, *reverse, *reapply):
        if not SHA.match(sha):
            raise GitError("not a commit id")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "w"
        git(repo, "worktree", "add", "--detach", str(work), head)
        try:
            for sha in reversed(list(reverse)):
                git(work, "revert", "--no-edit", sha)
            for sha in reapply:
                git(work, "cherry-pick", sha)
            if patch:
                git(work, "apply", "--index", "--recount", "--whitespace=nowarn", "-", input=patch)
            return git(work, "write-tree").strip()
        finally:
            git(repo, "worktree", "remove", "--force", str(work))


def materialise(repo, tree: str, trees_root: Path) -> str:
    """Export a tree once. Its id is its directory name, so equal inputs share one copy."""
    target = trees_root / tree
    if target.exists():
        return tree
    partial = trees_root / f".{tree}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    archive = subprocess.run(["git", "-c", "safe.directory=*", "-c", "core.autocrlf=false", "-C", str(repo),
                              "archive", "--format=tar", tree], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(partial)], input=archive, check=True)
    partial.rename(target)
    return tree


def plan(repo, head, good, suspects: list[str], seed: int) -> dict:
    """Trees for the four conditions plus the control that was chosen."""
    commits = recent(repo, good, head)
    known = [c["sha"] for c in commits]
    if not suspects or any(s not in known for s in suspects):
        raise GitError("suspect is not part of this deploy")
    ordered = [s for s in known if s in suspects]
    control = pick_control(commits, ordered, seed)
    if control is None:
        raise GitError("no unrelated change available as control")
    trees = {
        "BROKEN": tree_for(repo, head),
        "REVERT": tree_for(repo, head, reverse=ordered),
        "CONTROL": tree_for(repo, head, reverse=[control]),
        "REAPPLY": tree_for(repo, head, reverse=ordered, reapply=ordered),
    }
    return {"trees": trees, "control": control, "suspects": ordered}


EDITABLE = ("shop/", "config/", "migrations/")
MAX_CHANGED_LINES = 60


def fix_tree(repo, head: str, edits: list[dict], revert: list[str], known: list[str]) -> tuple[str, str]:
    """Apply a proposed fix in an isolated worktree. Returns (tree id, diff). Rejects anything unsafe."""
    if bool(edits) == bool(revert):
        raise GitError("a fix is either edits or a revert")
    if any(s not in known for s in revert):
        raise GitError("only commits of this deploy can be reverted")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "w"
        git(repo, "worktree", "add", "--detach", str(work), head)
        try:
            for sha in [s for s in reversed(known) if s in revert]:
                git(work, "revert", "--no-edit", sha)
            for edit in edits:
                path = edit["file"]
                target = (work / path).resolve()
                # 001 is the base of the shared database template, which is built outside the sandbox.
                if path == "migrations/001_tables.sql":
                    raise GitError("applied base tables may not be edited; add a new migration")
                if not path.startswith(EDITABLE) or not target.is_relative_to(work.resolve()) or ".git" in path:
                    raise GitError(f"a fix may not touch {path}")
                if not edit.get("old"):
                    if target.exists():
                        raise GitError(f"{path} exists; give the text to replace")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(edit["new"].encode())
                    continue
                if not target.is_file():
                    raise GitError(f"{path} does not exist")
                text = target.read_bytes().decode()
                if text.count(edit["old"]) != 1:
                    raise GitError(f"text to replace was found {text.count(edit['old'])} times in {path}")
                target.write_bytes(text.replace(edit["old"], edit["new"]).encode())
            git(work, "add", "-A")
            for line in git(work, "diff", "--cached", "--raw", head).splitlines():
                if line.split()[1] not in ("100644", "000000"):
                    raise GitError("a fix may only contain ordinary files")
            diff = git(work, "diff", "--cached", head)
            changed = sum(line[:1] in "+-" and not line.startswith(("+++", "---")) for line in diff.splitlines())
            if not diff:
                raise GitError("the fix changes nothing")
            if changed > MAX_CHANGED_LINES:
                raise GitError(f"the fix changes {changed} lines, limit is {MAX_CHANGED_LINES}")
            return git(work, "write-tree").strip(), diff
        finally:
            git(repo, "worktree", "remove", "--force", str(work))


def make_branch(repo, head: str, tree: str, name: str, message: str) -> str:
    """Create a local branch holding the approved fix. Nothing is pushed or deployed."""
    if not re.fullmatch(r"fix/[a-z0-9-]+", name):
        raise GitError("bad branch name")
    try:
        if git(repo, "rev-parse", f"refs/heads/{name}^{{tree}}").strip() == tree:
            return git(repo, "rev-parse", f"refs/heads/{name}").strip()  # made just before a crash
    except GitError:
        pass
    sha = git(repo, "commit-tree", tree, "-p", head, "-m", message).strip()
    git(repo, "branch", name, sha)
    return sha
