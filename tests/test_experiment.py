"""Retry rules of the lab, with a simulated sandbox."""
import pytest

from aie import judge
from aie.lab import experiment, gitops

SIGNAL = {"metric": "error_rate", "route": "checkout", "threshold": 0.05}
GOOD = {"healthy": True, "routes": {"checkout": {"n": 10, "errors": 0, "p95_ms": 1}}}
BAD = {"healthy": True, "routes": {"checkout": {"n": 10, "errors": 9, "p95_ms": 1}}}
BUSY = {"healthy": False, "reason": experiment.BUSY}
DEAD = {"healthy": False, "reason": "time limit"}


@pytest.fixture(autouse=True)
def no_files(monkeypatch):
    monkeypatch.setattr(gitops, "materialise", lambda *a: None)


def execute(replies, done=()):
    replies, waits = iter(replies), []
    runs = experiment.execute({"trees": {"BROKEN": "t"}, "repo": "r"}, "s", SIGNAL, reps=1, seed=1,
                              conditions=["BROKEN"], run=lambda *a: next(replies), pause=waits.append, done=done)
    return runs, waits


def test_a_busy_host_is_waited_for():
    runs, waits = execute([BUSY] * 5 + [BAD])
    assert runs[0]["present"] is True and runs[0]["attempts"] == 6 and len(waits) == 5


def test_a_host_that_stays_busy_gives_an_invalid_run_never_an_absent_one():
    runs, _ = execute([BUSY] * 8)
    assert runs[0]["present"] is None and judge.label(runs) == judge.UNKNOWN


def test_a_sandbox_that_never_works_is_tried_three_times():
    runs, waits = execute([DEAD] * 3)
    assert runs[0]["present"] is None and runs[0]["attempts"] == 3 and waits == []


def test_a_valid_run_is_never_repeated():
    assert execute([GOOD])[0][0]["attempts"] == 1


def test_finished_runs_are_not_run_again():
    old = {"condition": "BROKEN", "rep": 0, "present": True}
    assert execute([], done=[old])[0] == [old]


def test_order_is_random_but_recorded():
    a, b = experiment.order(judge.CONDITIONS, 5, 1), experiment.order(judge.CONDITIONS, 5, 1)
    assert a == b and a != experiment.order(judge.CONDITIONS, 5, 2) and len(set(a)) == 20
    for rep in range(5):
        assert {c for c, r in a if r == rep} == set(judge.CONDITIONS)
