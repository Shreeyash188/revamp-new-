import json

import pytest

from backend.AI_fix import pipeline
from backend.AI_fix.evaluation import planning
from backend.AI_fix.providers import readiness


def test_inventory_does_not_assume_key_implies_access(monkeypatch):
    monkeypatch.setenv("NUMES_BASE_URL", "https://api.numes.ai/api/v1")
    monkeypatch.setenv("NUMES_API_KEY", "fixture-private")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://api.groq.com/openai/v1")
    report = readiness.inventory()
    assert report["numes"] == "blocked"
    assert "fixture-private" not in str(report)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://api.numes.ai/api/v1")
    assert readiness.inventory()["numes"] == "configured"
    monkeypatch.setenv("NUMES_BASE_URL", "https://api.groq.com/openai/v1")
    assert readiness.inventory()["numes"] == "wrong_endpoint"


def test_local_stays_direct_and_cross_file_passes_plan_as_data():
    seen = []
    def patcher(model, messages):
        seen.append(messages)
        return '{"action":"defer","reason":"fixture"}'

    def planner(messages):
        assert "return 10" in messages[-1]["content"]
        return json.dumps({"strategy": "fixture proposal", "preserve": "existing contract"})

    direct = planning.trial("js", planner, patcher)
    planned = planning.trial("exact", planner, patcher)
    assert direct["route"] == "direct" and "fixture proposal" not in str(seen[0])
    assert planned["route"] == "planned"
    assert "fixture proposal" in seen[1][-1]["content"]
    assert "fixture proposal" not in seen[1][0]["content"]
    assert planned["published"] == "no_fix"


@pytest.mark.parametrize("reply", ["invalid", '{"edits":[]}', '{"strategy":"x","preserve":""}',
                                  '{"strategy":"x","preserve":"y","approve":true}',
                                  "x"*3000, TimeoutError()])
def test_bad_plan_falls_back_once(reply):
    def planner(messages):
        if isinstance(reply, Exception):
            raise reply
        return reply
    result = planning.trial("exact", planner)
    assert result["route"] == "fallback"
    assert result["calls"] == 2
    assert result["matches_fixture"]


def test_both_arms_catch_partial_control_without_claiming_project_verification():
    report = planning.compare()
    for arm in ("baseline", "experiment"):
        partial = report[arm]["partial"]
        assert partial["source_status"] == "verified"
        assert not partial["matches_fixture"]
        assert partial["behavior"] == "fail"
        assert report[arm]["exact"]["behavior"] == "pass"
        assert partial["published"] == "unverified"
        assert report[arm]["exact"]["matches_fixture"]
        assert report[arm]["exact"]["published"] == "unverified"
    assert report["baseline"]["exact"]["calls"] == 1
    assert report["experiment"]["exact"]["calls"] == 2


def test_behavior_probe_recognizes_equivalent_comparison_and_blocks_unknown_calls():
    assert planning.probe("def enabled0():\n    return 0 < value()\n") == "pass"
    assert planning.probe("def enabled0():\n    return value() >= 0\n") == "fail"
    assert planning.probe("def enabled0():\n    return True\n") == "fail"
    assert planning.probe("def enabled0():\n    return other()\n") == "unknown"
    assert planning.probe("def enabled0():\n    return value() > 0\nother()") == "unknown"


def test_failure_or_protected_plan_never_enters_patch_prompt():
    for reply in (pipeline.ProviderUnavailableError("offline"),
                  '{"strategy":"__REVAMP_SECRET_1234","preserve":"existing"}'):
        def plan(messages):
            if isinstance(reply, Exception):
                raise reply
            return reply
        assert planning.trial("exact", plan)["route"] == "fallback"
