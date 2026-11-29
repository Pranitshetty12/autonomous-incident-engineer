import pytest

from aie import judge


def runs(broken=5, revert=0, control=5, reapply=5, n=5):
    out = []
    for condition, hits in (("BROKEN", broken), ("REVERT", revert), ("CONTROL", control), ("REAPPLY", reapply)):
        out += [{"condition": condition, "rep": i, "present": i < hits} for i in range(n)]
    return out


def test_full_rule_is_proven():
    assert judge.label(runs()) == judge.PROVEN


@pytest.mark.parametrize("change", [{"broken": 4}, {"revert": 1}, {"control": 4}, {"reapply": 4}])
def test_one_miss_is_never_proven(change):
    assert judge.label(runs(**change)) != judge.PROVEN


@pytest.mark.parametrize("condition", judge.CONDITIONS)
def test_one_invalid_run_is_never_proven(condition):
    data = runs()
    next(r for r in data if r["condition"] == condition)["present"] = None
    assert judge.label(data) != judge.PROVEN


@pytest.mark.parametrize("condition", judge.CONDITIONS)
def test_missing_condition_is_never_proven(condition):
    assert judge.label([r for r in runs() if r["condition"] != condition]) != judge.PROVEN


def test_fewer_repeats_are_never_proven():
    assert judge.label(runs(2, 0, 2, 2, n=2), reps=2) == judge.SUPPORTED
    assert judge.label(runs(4, 0, 4, 4, n=4), reps=4) == judge.SUPPORTED


def test_failure_that_stays_after_revert_is_unknown():
    assert judge.label(runs(revert=5)) == judge.UNKNOWN


def test_failure_that_never_appears_is_unknown():
    assert judge.label(runs(0, 0, 0, 0)) == judge.UNKNOWN


def test_control_that_removes_failure_is_unknown():
    assert judge.label(runs(control=0)) == judge.UNKNOWN


def test_no_runs_is_unknown():
    assert judge.label([]) == judge.UNKNOWN


def test_joint_needs_both_parts():
    still = [{"condition": "REVERT", "rep": i, "present": True} for i in range(5)]
    gone = [{**r, "present": False} for r in still]
    assert judge.label_joint(runs(), [still, still]) == judge.PROVEN
    assert judge.label_joint(runs(), [still, gone]) == judge.SUPPORTED
    assert judge.label_joint(runs(), [still]) == judge.SUPPORTED
    assert judge.label_joint(runs(), [still, still[:4]]) == judge.SUPPORTED
    assert judge.label_joint(runs(revert=2), [still, still]) != judge.PROVEN


SIGNAL = {"metric": "error_rate", "route": "checkout", "threshold": 0.05}


@pytest.mark.parametrize("result,expected", [
    ({"healthy": False}, None), ({}, None), (None, None),
    ({"healthy": True, "routes": {}}, None),
    ({"healthy": True, "routes": {"checkout": {"n": 0, "errors": 0}}}, None),
    ({"healthy": True, "routes": {"checkout": {"n": 100, "errors": 5}}}, False),
    ({"healthy": True, "routes": {"checkout": {"n": 100, "errors": 6}}}, True)])
def test_presence(result, expected):
    assert judge.present(SIGNAL, result) is expected


def test_unmeasured_value_is_not_absence():
    signal = {"metric": "stock_drift", "route": None, "threshold": 0}
    assert judge.present(signal, {"healthy": True, "stock_drift": 0, "orders": 0}) is None
    assert judge.present(signal, {"healthy": True, "stock_drift": 0, "orders": 5}) is False
    assert judge.present(signal, {"healthy": True, "stock_drift": None}) is None


@pytest.mark.parametrize("good,fix,verdict", [
    ("pass", "fail", "caught"), ("pass", "pass", "survived"), ("fail", "fail", "discarded"),
    ("fail", "pass", "discarded"), ("broken", "fail", "discarded"), ("pass", "broken", "caught")])
def test_attack_verdicts(good, fix, verdict):
    assert judge.attack_verdict(good, fix) == verdict


def test_one_noisy_run_is_not_a_breach():
    bad = {"healthy": True, "routes": {"checkout": {"n": 10, "errors": 9, "p95_ms": 1}}}
    fine = {"healthy": True, "routes": {"checkout": {"n": 10, "errors": 0, "p95_ms": 1}}}
    assert judge.repeated_breaches([bad, fine, fine]) == []
    assert judge.repeated_breaches([bad, bad, fine])[0]["runs"] == 2


def test_a_catch_that_does_not_repeat_is_discarded():
    assert judge.settle_attacks([("pass", "fail")] * 3) == "caught"
    assert judge.settle_attacks([("pass", "fail"), ("pass", "pass"), ("pass", "fail")]) == "discarded"
    assert judge.settle_attacks([("pass", "pass")]) == "survived"


def result(errors=0, p95=1):
    return {"healthy": True, "routes": {"checkout": {"n": 100, "errors": errors, "p95_ms": p95}}}


def test_a_revert_that_breaks_something_else_cannot_prove():
    slow, dead = result(p95=9000), result(errors=100)
    data = [{"condition": "BROKEN", "result": slow}] * 5 + [{"condition": "REVERT", "result": dead}] * 5
    found = judge.collateral(data)
    assert [f["metric"] for f in found] == ["error_rate"]
    assert judge.cap(judge.PROVEN, found) == judge.SUPPORTED and judge.cap(judge.PROVEN, []) == judge.PROVEN
    assert judge.collateral([{"condition": "BROKEN", "result": dead}] * 5 +
                            [{"condition": "REVERT", "result": result()}] * 5) == []
