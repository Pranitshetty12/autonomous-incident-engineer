import json

import pytest

from evals import score


def row(incident, mode="full", causes=("a",), truth=("a",), label="PROVEN", split="dev", model="gemini-x", **extra):
    return {"incident": incident, "split": split, "mode": mode, "model": model, "truth": list(truth),
            "status": extra.get("status", "done"), "batch": extra.get("batch", "eval"),
            "outcome": {"label": label, "causes": list(causes), "fix": extra.get("fix")}, "tokens_in": 10,
            "tokens_out": 1, "cost_usd": 0.01, "seconds": 60}


def write(root, rows):
    (root / "raw").mkdir()
    (root / "raw" / "dev.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_scripted_results_are_refused(tmp_path):
    write(tmp_path, [row("inc-1", model="fake")])
    with pytest.raises(ValueError):
        score.main(tmp_path)


def test_rows_outside_the_evaluation_are_refused(tmp_path):
    write(tmp_path, [row("inc-1", batch=None)])
    with pytest.raises(ValueError):
        score.main(tmp_path)


def test_a_crash_is_never_correct():
    crashed = row("x", causes=[], truth=[], label="UNKNOWN", split="nofault", status="failed")
    assert not score.judge_row(crashed)["correct"] and score.judge_row(crashed)["unfinished"]


def test_unknown_never_earns_the_root_cause():
    assert not score.judge_row(row("x", label="UNKNOWN"))["correct"]


def test_duplicates_are_refused(tmp_path):
    write(tmp_path, [row("inc-1"), row("inc-1")])
    with pytest.raises(ValueError):
        score.main(tmp_path)


def test_empty_says_not_measured(tmp_path):
    (tmp_path / "raw").mkdir()
    score.main(tmp_path)
    text = (tmp_path / "RESULTS.md").read_text()
    assert text.count("Not measured yet") >= 5 and "%-" not in text


def test_incomplete_is_marked_and_not_compared(tmp_path):
    write(tmp_path, [row("inc-1"), row("inc-2", causes=["b"])])
    score.main(tmp_path)
    text = (tmp_path / "RESULTS.md").read_text()
    assert "2 of 12 (incomplete)" in text and "1/2" in text and "no split has complete results" in text


def test_row_rules():
    assert score.judge_row(row("x", causes=["b"]))["wrong_proven"]
    assert not score.judge_row(row("x", causes=["b"], label="SUPPORTED"))["wrong_proven"]
    assert score.judge_row(row("x", causes=["a", "b"]))["correct"] is False
    none = score.judge_row(row("x", causes=[], truth=[], label="UNKNOWN", split="nofault"))
    assert none["correct"] and none["unknown"] and not none["false_alarm"]
    assert score.judge_row(row("x", causes=["a"], truth=[], split="nofault"))["false_alarm"]


def test_worse_is_said_plainly():
    d = {"n": 12, "expected": 12, "correct": 5}
    text = score.verdict({"dev": {"agent": {**d, "correct": 7}, "agent_lab": d, "full": d}})
    assert "WORSE than A. One agent" in text and "equal to B" in text


def test_wilson():
    low, high = score.wilson(5, 6)
    assert low == pytest.approx(0.4365, abs=1e-4) and high == pytest.approx(0.9699, abs=1e-4)


def test_same_fix_with_opposite_verdicts_is_reported():
    rows = [row("inc-1", mode="agent", fix={"tree": "t1", "ready": True}),
            row("inc-1", mode="full", fix={"tree": "t1", "ready": False}),
            row("inc-1", mode="agent_lab", fix={"tree": "t2", "ready": False})]
    assert score.contradictions(rows) == [{"incident": "inc-1", "tree": "t1", "accepted": ["agent"], "refused": ["full"]}]


def test_checks_that_never_ran_are_not_counted():
    assert score.judge_row(row("x", fix={"checks": 4, "attacked": False}))["checks"] == 0
    assert score.judge_row(row("x", fix={"checks": 4, "attacked": True}))["checks"] == 4


def test_published_results_cannot_change_or_vanish():
    from evals.run import check_unchanged
    check_unchanged([row("inc-1")], [row("inc-1"), row("inc-2")])
    for new in ([], [row("inc-1", label="UNKNOWN")]):
        with pytest.raises(SystemExit):
            check_unchanged([row("inc-1")], new)


def test_heldout_stays_closed_when_the_database_is_empty(tmp_path, monkeypatch):
    from evals import run
    (tmp_path / "heldout.jsonl").write_text(json.dumps(row("inc-1", mode="full", split="heldout")) + "\n")
    monkeypatch.setattr(run, "RAW", tmp_path)
    with pytest.raises(SystemExit, match="runs once"):
        run.queue("heldout", ["full"])
