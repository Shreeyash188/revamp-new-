"""Phase 12 offline regression controls."""
import subprocess

import pytest

from backend.AI_fix.evaluation import behavior, phase12


def test_grid_only_disagreement_counts_even_when_examples_pass(monkeypatch):
    sample = [(0, 3, 3, 3)]
    rule = ("x < 0 or x > y", "y - x")
    rows = [("distance", name, sample, rule, rule) for name in ("baseline", "grid_only")]
    values = [behavior._grid_expected("distance", x, y) for x in range(-3, 13) for y in range(-3, 13)]
    values[-1] = 9
    monkeypatch.setattr(behavior, "_execute", lambda *_: (rows, iter([3, 3, *values])))
    row = behavior._score("python", [], True)
    assert row["incorrect"] == 1 and row["correct"] == 0
    assert row["cases"][0]["grid_witness"] == dict(inputs=[12, 12], expected=0, actual=9)


def test_missing_runtime_cannot_pass_or_hide_other_results(monkeypatch):
    monkeypatch.setattr(behavior.shutil, "which", lambda _: None)
    report = phase12.run()
    assert not report["complete"] and not report["passed"] and not report["approved"]
    assert report["suites"]["original"]["languages"]["python"]["status"] == "complete"
    assert "java" in str(report["problems"])


@pytest.mark.parametrize("error", [subprocess.TimeoutExpired("fixture", 30), ValueError("private output")])
def test_bad_execution_is_incomplete_and_sanitized(monkeypatch, error):
    def fail(*args):
        raise error
    monkeypatch.setattr(behavior, "_execute", fail)
    report = phase12.run()
    assert not report["complete"] and not report["passed"]
    assert "private output" not in str(report)


def test_fresh_runtime_checks_and_regression_floor():
    row = behavior._score("python", [behavior.sys.executable, "-I", "-S"], "fresh")
    assert row["status"] == "complete" and row["baseline_failures"] == 0
    assert row["correct"] == 6 and row["incorrect"] == 9
    assert row["grid"]["candidate_outputs"] == 15 * 256
    assert all(c["grid_witness"] for c in row["cases"] if c["grid_errors"])
    assert not phase12.problems("fresh", row)
    row["cases"].pop()
    assert phase12.problems("fresh", row)


def test_changed_runtime_witness_fails_despite_equal_totals(monkeypatch):
    from copy import deepcopy

    def fake_run(*, holdout):
        row = behavior._score("python", [behavior.sys.executable, "-I", "-S"], holdout)
        languages = {language: deepcopy(row) for language in behavior.FILES}
        if holdout == "fresh":
            case = next(c for c in languages["java"]["cases"] if c.get("grid_witness"))
            case["grid_witness"]["actual"] += 1
        return dict(complete=True, languages=languages)

    monkeypatch.setattr(behavior, "run", fake_run)
    report = phase12.run()
    assert report["complete"] and not report["passed"]
    assert report["problems"] == ["fresh/java: runtime mismatch across languages"]


def test_threshold_does_not_allow_regression_or_false_flags():
    row = behavior._score("python", [behavior.sys.executable, "-I", "-S"], True)
    assert not phase12.problems("holdout", row)
    row["with_assertions"]["caught"] = 10
    assert phase12.problems("holdout", row)
    row["with_assertions"].update(caught=16, flagged_correct=1)
    assert phase12.problems("holdout", row)

