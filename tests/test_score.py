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
