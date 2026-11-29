import re

import pytest

from aie.lab import gitops
from shopgen.generate import build
from shopgen.scenarios import SCENARIOS

LEAKY = re.compile(r"fault|bug|break|broken|leak|slow quer|race|storm|missing|inject|inc-", re.I)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("shops")
    return {s.id: (s, root / s.id, build(s, root / s.id)) for s in SCENARIOS}


def test_counts():
    split = [s.split for s in SCENARIOS]
    assert (split.count("dev"), split.count("heldout"), split.count("nofault"), split.count("inject")) == (12, 6, 3, 3)
    assert len({s.id for s in SCENARIOS}) == 24


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_every_recent_commit_reverts_alone_and_restores(built, scenario):
    _, repo, info = built[scenario.id]
    head_tree = gitops.git(repo, "rev-parse", "main^{tree}").strip()
    commits = gitops.recent(repo, info["good"], info["head"])
    assert len(commits) >= 4
    for commit in commits:
        sha = commit["sha"]
        assert gitops.tree_for(repo, info["head"], reverse=[sha]) != head_tree
        assert gitops.tree_for(repo, info["head"], reverse=[sha], reapply=[sha]) == head_tree


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_history_does_not_reveal_the_answer(built, scenario):
    _, repo, info = built[scenario.id]
    for commit in gitops.recent(repo, info["good"], info["head"]):
        assert not LEAKY.search(commit["subject"]), commit["subject"]
        assert not any(LEAKY.search(f) for f in commit["files"])
    assert len(info["causes"]) == len(scenario.faults)


@pytest.mark.parametrize("scenario", [s for s in SCENARIOS if s.faults], ids=lambda s: s.id)
def test_control_is_unrelated(built, scenario):
    _, repo, info = built[scenario.id]
    commits = gitops.recent(repo, info["good"], info["head"])
    for seed in range(5):
        control = gitops.pick_control(commits, info["causes"], seed)
        assert control and control not in info["causes"]


def test_same_seed_same_commits(tmp_path):
    a, b = build(SCENARIOS[0], tmp_path / "a"), build(SCENARIOS[0], tmp_path / "b")
    assert a == b
