"""Offline repair scenarios with deterministic generators and real verification."""
import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import deadline, pipeline, verification as v


def edit(search="value = False", replacement="value = True"):
    return json.dumps({"edits": [{"search": search, "replace": replacement}]})


@pytest.fixture(autouse=True)
def fixture(monkeypatch):
    monkeypatch.setenv("AI_FIX_RETRY_POLICY", "focused")
    monkeypatch.setattr(v, "_CUSTOM_RULES", [
        {"id": "sample", "languages": ["python"], "pattern": "value = False"},
    ])


def run(model, source="value = False\n", **kwargs):
    return pipeline.run_fix_pipeline(full_code=source, file_path="test.py",
                                     finding=v.FindingRef("CustomRules", "sample", "test.py", 1, 1),
                                     generate=model, models=kwargs.pop("models", ["one"]), **kwargs)


def test_format_then_transport_then_repair():
    model = Mock(side_effect=["bad", OSError("private transport"), edit()])
    assert run(model, max_repairs=1).status == "verified"
    prompts = [call.args[1][-1]["content"] for call in model.call_args_list]
    assert prompts[1] == prompts[2] and "nonempty edits array" in prompts[1]
    assert "private transport" not in prompts[2]


def test_ambiguous_anchor_refresh():
    model = Mock(side_effect=[edit(), json.dumps({"edits": [dict(json.loads(edit())["edits"][0], anchor=1)]})])
    run(model, "value = False\nvalue = False\n")
    prompt = model.call_args.args[1][-1]["content"]
    assert "[1, 2]" in prompt and "integer anchor" in prompt


def test_missing_symbol_refresh_and_secret_mask(monkeypatch):
    old = pipeline.verify_patch
    failure = v.VerifyResult(False, {"syntax": "fail"}, {"syntax": "name 'helper' is not defined"})
    verify = Mock(side_effect=[failure, old("value = False\n", "value = True\n", "test.py",
                                          v.FindingRef("CustomRules", "sample", "test.py", 1, 1))])
    monkeypatch.setattr(pipeline, "verify_patch", verify)
    model = Mock(side_effect=[edit(replacement="value = helper()"), edit()])
    result = run(model, "value = False\n" + "# gap\n"*50 + "def helper(password='private-thing'):\n    return True\n")
    assert result.status == "verified"
    prompt = model.call_args.args[1][-1]["content"]
    assert "52 | def helper" in prompt and "private-thing" not in prompt
    assert "syntax=fail" in prompt and "value = helper()" in prompt


@pytest.mark.parametrize("strategy", ["focused", "legacy", "extended"])
@pytest.mark.parametrize("recovers", [True, False])
def test_scanner_recheck_never_regenerates(strategy, recovers, monkeypatch):
    monkeypatch.setenv("AI_FIX_RETRY_POLICY", strategy)
    outage = v.Check("finding_removed", "timeout", "Check timed out")
    scan = Mock(side_effect=[outage, v.Check("finding_removed") if recovers else outage])
    monkeypatch.setattr(v, "check_finding_removed", scan)
    model, backup = Mock(return_value=edit()), Mock()
    result = run(model, fallback_provider=("other", backup))
    assert result.status == ("verified" if recovers else "unverified")
    assert model.call_count == 1 and scan.call_count == 2 and not backup.called
    assert scan.call_args_list[0] == scan.call_args_list[1]


def test_mixed_outage_never_returns_failed_patch(monkeypatch):
    monkeypatch.setattr(v, "check_finding_removed", Mock(return_value=v.Check("finding_removed", "error")))
    monkeypatch.setattr(v, "check_no_new_findings", Mock(return_value=v.Check("no_new_findings", "fail")))
    model, backup = Mock(return_value=edit()), Mock()
    result = run(model, fallback_provider=("other", backup))
    assert not result.diff and result.status == "no_fix" and model.call_count == 1 and not backup.called


def test_duplicate_guard_history_is_request_local(monkeypatch):
    guard = Mock(wraps=pipeline.validate_patch)
    monkeypatch.setattr(pipeline, "validate_patch", guard)
    model = Mock(return_value=edit(replacement=""))
    for _ in range(2):
        assert run(model).status == "no_fix"
    assert guard.call_count == 2 and model.call_count == 4


def test_interactive_ceiling_survives_extension(monkeypatch):
    monkeypatch.setenv("AI_FIX_RETRY_POLICY", "extended")
    model = Mock(return_value="bad")
    with deadline.interactive():
        result = run(model, models=["one", "two", "three"])
    assert result.attempts == model.call_count == 2


def test_policy_comparison(monkeypatch):
    # First success, repair, alternative model, malformed pool, exhausted pool.
    def trial(strategy):
        monkeypatch.setenv("AI_FIX_RETRY_POLICY", strategy)
        calls = correct = 0
        for scenario in range(5):
            def generate(model, messages):
                if (scenario == 0 or scenario == 1 and "rejected" in messages[-1]["content"]
                        or scenario == 2 and model == "two" or scenario == 3 and model == "three"):
                    return edit()
                return "bad" if scenario == 3 else edit(replacement="value = (")
            result = run(generate, models=["one", "two", "three"])
            calls += result.attempts
            correct += result.status == "verified" and result.fixed_code == "value = True"
        return correct, calls

    assert trial("legacy") == (4, 23)
    assert trial("focused") == (4, 13)
    assert trial("extended") == (4, 23)


def test_explicit_extended_processing(monkeypatch):
    monkeypatch.setenv("AI_FIX_RETRY_POLICY", "extended")
    model = Mock(side_effect=["bad", "bad", edit()])
    result = run(model)
    assert result.status == "verified" and result.attempts == 3


PAIR = json.dumps({"edits":[{"search":"value = False","replace":"value = True"},
                            {"search":"other = 1","replace":"other = ("}]})
SOURCE = "value = False\nother = 1\n"


@pytest.mark.parametrize("index,code,success", [
    (2, "other = 2", True), (2, "other = (", False), (2, "other = [", False),
    (True, "value = True", False), (3, "other = 2", False)])
def test_targeted_revision(monkeypatch, index, code, success):
    checker = Mock(wraps=pipeline.verify_patch)
    monkeypatch.setattr(pipeline, "verify_patch", checker)
    model = Mock(side_effect=[PAIR, json.dumps({"revision":{"index":index,"replace":code}})])
    result = run(model, SOURCE, max_repairs=1)
    assert model.call_count == 2 and "revision" in str(model.call_args.args[1])
    assert bool(result.diff) == success
    if success:
        assert result.candidate == "value = True\nother = 2\n"
        assert checker.call_count == 2
        assert result.attempt_history[-1]["repair"] == "revision"
    elif code == "other = (":
        assert checker.call_count == 1 and result.attempt_history[-1]["outcome"] == "duplicate"


def test_no_revision_across_providers():
    backup = Mock(return_value='{"revision":{"index":2,"replace":"other = 2"}}')
    with deadline.interactive(web=True, background=True):
        result = run(Mock(return_value=PAIR), SOURCE, max_repairs=1, fallback_provider=("two", backup))
    assert not result.diff
    assert "other = (" not in str(backup.call_args)


@pytest.mark.asyncio
@pytest.mark.parametrize("repeat", [False, True])
async def test_confirmed_regression_retry(monkeypatch, repeat):
    from backend.AI_fix import routes
    evaluate = Mock(side_effect=[("fail","Patch failed focused tests (private output)"), ("pass","ok")])
    monkeypatch.setattr(routes.evidence, "evaluate", evaluate)
    model = Mock(side_effect=[edit(), edit(replacement="value = True" if repeat else "value = bool(1)")])
    with deadline.interactive(web=True, background=True):
        result = run(model, max_repairs=1, project_image="fixture")
        result = await routes._validate_candidates(result, "fixture", "test.py", "value = False\n")
    assert model.call_count == 2
    prompt = str(model.call_args.args[1])
    assert "focused tests" in prompt and "private output" not in prompt
    assert result.attempt_history[0]["outcome"] == "project_failed"
    assert evaluate.call_count == (1 if repeat else 2)
    assert bool(result.diff) == (not repeat)


@pytest.mark.asyncio
@pytest.mark.parametrize("status,detail", [
    ("skipped", "No runnable tests"), ("timeout", "Patched tests timed out"),
    ("error", "Original build failed"), ("fail", "Snapshot source differs"),
    ("pass", "Same suite passed"),
])
async def test_project_evidence_is_consumed_once(monkeypatch, status, detail):
    from backend.AI_fix import routes
    evaluate = Mock(return_value=(status, detail))
    monkeypatch.setattr(routes.evidence, "evaluate", evaluate)
    model = Mock(return_value=edit())
    with deadline.interactive(web=True, background=True):
        result = run(model, max_repairs=1, project_image="fixture")
        result = await routes._validate_candidates(result, "fixture", "test.py", "value = False\n")
    assert model.call_count == evaluate.call_count == 1
    assert result.checks["project_tests"] == status
    assert result.status == {"pass":"verified", "fail":"no_fix"}.get(status,"unverified")
