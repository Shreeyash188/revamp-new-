"""Offline replay of response shapes. No external calls or repository source."""
import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import deadline, failure_log, pipeline, verification, telemetry
from backend.AI_fix.evaluation import priority_trial
from backend.AI_fix.guardrails import validate_patch
from backend.AI_fix.repair import strategies


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(failure_log, "PATH", tmp_path / "trial.jsonl")
    monkeypatch.setenv("AI_FIX_PROVIDER", "kitani-qwen")
    monkeypatch.setenv("AI_FIX_SMART_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_RETRY_POLICY", "focused")


@pytest.mark.parametrize("index", range(6))
@pytest.mark.parametrize("shape", ["plain", "action", "id"])
def test_delivery(index, shape):
    old, new = priority_trial.CASES[index][-2:]
    item = {"search": old, "replace": new}
    payload = {"edits": [item]}
    if shape == "action":
        payload["action"] = "edit"
    if shape == "id":
        item["id"] = "edit_1"
    assert priority_trial.check(index, Mock(return_value=json.dumps(payload)))["matched"]


@pytest.mark.parametrize("module,allowed", [
    ("java.io.ObjectInputFilter", True), ("java.io.FileNotFoundException", True),
    ("java.io.IOException", True), ("java.io.ObjectStreamClass", True),
    ("java.net.URI", True), ("java.util.Base64", True),
    ("java.io.*", False), ("java.io.Fake", False), ("vendor.URI", False),
    ("static java.util.Base64.getEncoder", False)])
def test_imports(module, allowed):
    source = "class T {\n    int value = 0;\n}\n"
    candidate = f"import {module};\n" + source.replace("0", "1")
    ref = verification.FindingRef("CustomRules", "sample", "T.java", 2, 2)
    guard = validate_patch(source, candidate, "T.java", ref)
    assert guard.ok == allowed
    assert guard.requires_review != allowed


@pytest.mark.parametrize("extra", [
    {"action":"defer"}, {"action":"edit","reason":"stop"}, {"source_fingerprint":"wrong"},
    {"edits":[{"search":"x"}, 'replace": ']},
    {"edits":[{"search":"x","replace":"y","id":"edit_2"}]},
    {"edits":[{"search":"x","replace":"y","id":"edit_1","path":"other"}]}])
def test_ambiguous(extra):
    data = {"edits":[{"search":"x","replace":"y"}], **extra}
    assert strategies.normalize(data, "x", "sample.py", None, "id")[1]


def reply(value):
    return json.dumps({"edits":[{"search":"x = 0","replace":value}]})


def job(monkeypatch, first, second, repairs=1):
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        {"id":"sample", "languages":["python"], "pattern":"x = 0"}])
    backup = Mock(side_effect=[second, reply("x = 1")])
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py", models=["qwen"],
            finding=verification.FindingRef("CustomRules","sample","sample.py",1,1),
            generate=Mock(return_value=first), fallback_provider=(pipeline.APINEX_FREE_MODEL, backup),
            recover_model_timeout=True, enforce_contract=True, max_repairs=repairs)
    return result, backup


def test_dependency_parse_repair(monkeypatch):
    result, backup = job(monkeypatch, reply("import private_lib\nx = 1"), "invalid")
    assert result.candidate == "x = 1\n"
    assert backup.call_count == 2
    prompt = str(backup.call_args.args[1])
    assert "existing imports" in prompt and "private_lib" not in prompt


def test_duplicate_dependency(monkeypatch):
    bad = reply("import private_lib\nx = 1")
    result, backup = job(monkeypatch, bad, bad, repairs=0)
    assert not result.diff and backup.call_count == 1
    assert result.attempt_history[-1]["outcome"] == "duplicate"


def test_remaining_finding_context(monkeypatch):
    result, backup = job(monkeypatch, reply("x = 0 # private"), "invalid")
    assert result.candidate == "x = 1\n"
    prompt = str(backup.call_args.args[1])
    assert "still matches" in prompt and "original line 1" in prompt and "private" not in prompt


def test_summary():
    entries = [dict(provider="Kitani", outcome="dependency",role="primary"),
               dict(provider="untrusted", outcome="private",role="backup")]
    assert telemetry.outcome_summary(entries) == "primary/Kitani=dependency,backup/unknown=unknown"
