import json
import logging
from types import SimpleNamespace

import pytest

from backend.AI_fix import telemetry, verification_policy
from backend.AI_fix.evaluation.provider_evidence import aggregate


def capture(monkeypatch, caplog, enabled=True):
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1" if enabled else "0")
    caplog.set_level(logging.INFO, logger=telemetry.__name__)
    entries = [
        dict(provider="OpenRouter", role="primary", outcome="rate_limit", selected=False),
        dict(provider="Apinex", role="backup", outcome="incomplete", selected=True,
             message="PRIVATE", checks={"finding_removed": "pass", "project_tests": "skipped"}),
        dict(provider="PRIVATE", role="PRIVATE", outcome="PRIVATE", checks={"finding_removed": "PRIVATE"}),
    ]
    with telemetry.request_report():
        telemetry.record_delivery(SimpleNamespace(attempt_history=entries, model_used="PRIVATE"),
                                  SimpleNamespace(status="unverified", diff="PRIVATE"))
        telemetry.finish("unverified")
    return [r.getMessage() for r in caplog.records if r.name == telemetry.__name__]


def test_opt_out(monkeypatch, caplog):
    assert capture(monkeypatch, caplog, False) == []


def test_private_and_distinct(monkeypatch, caplog):
    lines = capture(monkeypatch, caplog)
    assert len(lines) == 1 and "PRIVATE" not in lines[0]
    rows = aggregate(lines + lines + ["unrelated", "ai_fix_metrics {bad"])
    assert rows["requests"] == 1
    assert rows["duplicates"] == rows["invalid"] == 1
    primary, backup = [next(x for x in rows["groups"] if x["provider"] == name)
                       for name in ("OpenRouter", "Apinex")]
    assert primary["rate_limits"] == 1 and not primary["delivered"]
    assert primary["outcomes"] == {"rate_limit": 1}
    assert backup["outcomes"] == {"incomplete": 1}
    assert backup["removed"] == backup["delivered"] == 1
    assert backup["verified"] == 0 and backup["policy"] == verification_policy.POLICY_VERSION
    assert "PRIVATE" not in json.dumps(rows)


@pytest.mark.parametrize("role,provider", [("local", "Local"), ("backup", "unknown")])
def test_unselected_and_failed(monkeypatch, caplog, role, provider):
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    caplog.set_level(logging.INFO, logger=telemetry.__name__)
    with telemetry.request_report():
        telemetry.record_delivery(SimpleNamespace(attempt_history=[
            dict(role=role, selected=True, outcome="project_failed", checks={"finding_removed": "pass"})],
            model_used="anything"), SimpleNamespace(diff="", status="no_fix"))
        telemetry.finish("no_fix")
    group, = aggregate([caplog.records[-1].getMessage()])["groups"]
    assert group["provider"] == provider
    assert group["attempts"] == 1
    assert group["outcomes"] == {"project_failed": 1}
    assert group["removed"] == group["verified"] == group["delivered"] == 0


def test_untrusted_input():
    bad = {"request_id": "a"*32, "policy": "PRIVATE", "delivery": [{"provider": "PRIVATE"}]}
    summary = aggregate(["ai_fix_metrics " + json.dumps(bad)])
    assert summary["invalid"] == 1 and not summary["groups"]
    assert "PRIVATE" not in json.dumps(summary)

