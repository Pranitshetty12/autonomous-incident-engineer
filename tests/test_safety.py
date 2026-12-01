import json
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("MCP_SIGNING_KEY", "t" * 32)

from aie import security  # noqa: E402
from aie.lab import gitops, sandbox  # noqa: E402

ROOT = Path(__file__).parent.parent
BOX = sandbox.compose("a" * 40, "x.json", template="_pg")


@pytest.mark.parametrize("name", sorted(BOX["services"]))
def test_every_sandbox_container_is_locked_down(name):
    s = BOX["services"][name]
    assert s["cap_drop"] == ["ALL"] and s["read_only"] and "no-new-privileges:true" in s["security_opt"]
    assert s["user"].split(":")[0] not in ("0", "root")
    assert s["mem_limit"] == s["memswap_limit"] and s["cpus"] and s["pids_limit"]
    assert s["networks"] == (["edge"] if name == "traffic" else ["inside"] if name.startswith("db") else
                             ["inside", "edge"])
    assert "ports" not in s and "privileged" not in s
    for volume in s.get("volumes", []):
        assert volume["read_only"] and volume["source"] == "trees"
    assert "docker.sock" not in json.dumps(s)


def test_sandbox_network_is_internal_and_images_pinned():
    assert all(n.get("internal") for n in BOX["networks"].values())
    assert "@sha256:" in BOX["services"]["db"]["image"]
    for line in (ROOT / "docker/Dockerfile").read_text().splitlines():
        if line.startswith("FROM python") or line.startswith("COPY --from=docker"):
            assert "@sha256:" in line


def test_only_the_lab_gets_the_docker_socket_and_never_the_model_key():
    yaml = pytest.importorskip("yaml")
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    for name, s in services.items():
        text = json.dumps(s)
        assert ("docker.sock" in text) == (name == "lab"), name
        assert ("GEMINI_API_KEY" in text) == (name == "coordinator"), name
        assert ("CLICKHOUSE_PASSWORD" in text) == (name in ("clickhouse", "otel-collector", "lab")), name
    assert services["mcp"]["volumes"] == ["repos:/repos:ro"]
    assert "volumes" not in services["coordinator"] and "volumes" not in services["api"]
    assert "internet" not in services["lab"]["networks"] + services["mcp"]["networks"]


def test_answers_are_only_in_the_lab_image():
    text = (ROOT / "docker/Dockerfile").read_text()
    for part in re.split(r"^FROM ", text, flags=re.M)[1:]:
        name = re.search(r"AS (\w+)", part).group(1)
        copies = [x for x in part.splitlines() if x.startswith("COPY")]
        if name != "lab":
            assert not any("shopgen" in c or "COPY . " in c for c in copies), name
            assert all(c == "COPY results/summary.json /app/results/" for c in copies if "results" in c), name


def test_tokens_cannot_be_forged_or_changed():
    token = security.issue("attacker", "inc-0000", 1)
    assert security.verify(token)["role"] == "attacker"
    body, sig = token.split(".")
    other = security.issue("investigator", "inc-0000", 1).split(".")[0]
    for bad in ("", "x", f"{other}.{sig}", f"{body}.{'0' * 64}", body, token + ".x"):
        assert security.verify(bad) is None
    assert security.verify(security.issue("fixer", "inc-0000", 1, ttl=-1)) is None
    with pytest.raises(ValueError):
        security.issue("admin", "inc-0000", 1)


def test_role_permissions():
    assert not security.allowed("attacker", "read_file") and not security.allowed("attacker", "git_show")
    assert not security.allowed("attacker", "search_code") and security.allowed("attacker", "read_contract")
    assert not security.allowed("fixer", "run_sql") and not security.allowed("experimenter", "run_sql")
    assert not security.allowed("nobody", "git_log")


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    from shopgen.generate import build
    from shopgen.scenarios import BY_ID
    path = tmp_path_factory.mktemp("r") / "x"
    info = build(BY_ID["inc-81de"], path)
    info["repo"] = path
    info["known"] = [c["sha"] for c in gitops.recent(path, info["good"], info["head"])]
    return info


def fix(repo, edits=(), revert=()):
    return gitops.fix_tree(repo["repo"], repo["head"], list(edits), list(revert), repo["known"])


@pytest.mark.parametrize("path", ["../x.py", "shop/../../x", ".git/config", "/etc/passwd", "CONTRACT.md",
                                  "runbooks/latency.md", "shop/.git/hooks/x", "migrations/001_tables.sql"])
def test_fix_cannot_leave_the_allowed_files(repo, path):
    with pytest.raises(gitops.GitError):
        fix(repo, [{"file": path, "old": "", "new": "x"}])


def test_fix_must_be_small_exact_and_one_kind(repo):
    with pytest.raises(gitops.GitError, match="lines"):
        fix(repo, [{"file": "shop/new.py", "old": "", "new": "x = 1\n" * 80}])
    with pytest.raises(gitops.GitError, match="times"):
        fix(repo, [{"file": "config/checkout.yaml", "old": "_timeout_s", "new": "_t"}])
    with pytest.raises(gitops.GitError):
        fix(repo, [{"file": "config/checkout.yaml", "old": "0.02", "new": "2.0"}], repo["causes"])
    with pytest.raises(gitops.GitError):
        fix(repo)
    with pytest.raises(gitops.GitError):
        fix(repo, revert=["f" * 40])


def test_fix_happens_in_a_worktree_and_leaves_the_repository_alone(repo):
    before = gitops.git(repo["repo"], "rev-parse", "HEAD")
    tree, diff = fix(repo, [{"file": "config/checkout.yaml", "old": "payment_timeout_s: 0.02",
                             "new": "payment_timeout_s: 2.0"}])
    assert "+payment_timeout_s: 2.0" in diff and len(tree) == 40
    assert gitops.git(repo["repo"], "rev-parse", "HEAD") == before
    assert gitops.git(repo["repo"], "status", "--porcelain") == ""
    assert gitops.git(repo["repo"], "worktree", "list").count("\n") == 1


def test_branch_is_local_and_named_safely(repo):
    tree, _ = fix(repo, revert=repo["causes"])
    for bad in ("main", "fix/../x", "fix/A B", "--force"):
        with pytest.raises(gitops.GitError):
            gitops.make_branch(repo["repo"], repo["head"], tree, bad, "m")
    sha = gitops.make_branch(repo["repo"], repo["head"], tree, "fix/test-1", "m")
    assert gitops.git(repo["repo"], "rev-parse", "main").strip() == repo["head"] != sha
    assert gitops.git(repo["repo"], "remote").strip() == ""
