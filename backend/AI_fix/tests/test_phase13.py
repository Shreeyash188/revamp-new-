"""Synthetic local fixtures for behavior feedback and retention."""
import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, verification, verification_policy
from backend.AI_fix.ratelimit import CallLimiter
from backend.AI_fix.validation import expectations


@pytest.mark.parametrize("ext,source,suite", [
    ("py", "def fee(x,y):\n    if x < 0 or x >= y:return -1\n    return x",
     "def test_fee(): assert fee(94251,94251) == 94251"),
    ("java", "class A {int fee(int x,int y){if(x<0 || x>=y)return -1;return x;}}",
     "class T {void testFee(){assertEquals(94251,fee(94251,94251));}}"),
    ("js", "function fee(x,y){if(x<0 || x>=y)return -1;return x;}", "expect(fee(94251,94251)).toBe(94251);"),
    ("ts", "function fee(x:number,y:number){if(x<0 || x>=y)return -1;return x;}",
     "assert.strictEqual(fee(94251,94251),94251);"),
])
def test_equality_evidence_is_specific_and_private(ext, source, suite):
    detail = expectations.conflict_detail(source, "A."+ext, "fee", suite)
    assert "equality" in detail and ">=" in detail and "94251" not in detail
    assert not expectations.conflict_detail(source.replace(">=", ">"), "A."+ext, "fee", suite)
    assert not expectations.conflict_detail(source, "A."+ext, "fee", suite.replace("fee(", "other("))


def test_no_specific_hint_when_other_assertion_would_break():
    source = "def fee(x,y):\n    if x>=y:return -1\n    return x"
    tests = "def test_fee():\n    assert fee(5,5)==5\n    assert fee(6,6)==-1"
    detail = expectations.conflict_detail(source, "a.py", "fee", tests)
    assert "repository assertion" in detail and "single comparison" not in detail
    suites = ["def test_a(): assert fee(5,5)==5", "def test_b(): assert fee(6,6)==-1"]
    assert expectations.review_suites(source, "a.py", "fee", suites) == detail


@pytest.mark.parametrize("reason, hint", [
    ("return calculation removed or changed", "operand order"),
    ("authorization removed or changed", "access checks"),
    ("logical operator changed", "rejection condition"),
])
def test_targeted_retry_guidance(reason, hint):
    from backend.AI_fix.repair.classifier import behavior_feedback
    assert hint in behavior_feedback(reason)


def test_unrelated_equality_does_not_invent_boundary_guidance():
    source = "def fee(x):\n    if x<=0:return 8\n    return 7"
    detail = expectations.conflict_detail(source, "a.py", "fee", "def test_fee(): assert fee(0)==2")
    assert "repository assertion" in detail and "<=" not in detail


def run(monkeypatch, replies, limit=2, repairs=1):
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        dict(id="sample", languages=["python"], pattern="if x < 0:")])
    source = "def limit(x, y):\n    if x < 0: return -1\n    return x\n"
    def reply(op):
        return json.dumps({"edits":[{"search":"if x < 0:", "replace":f"if x < 0 or x {op} y:"}]}) if op else ""
    model = Mock(side_effect=[reply(op) for op in replies])
    reader = Mock(side_effect=lambda path: "def test_limit(): assert limit(94251,94251)==94251" if path == "tests/test_price.py" else None)
    result = pipeline.run_fix_pipeline(full_code=source, file_path="price.py", models=["fixture"],
        generate=model, read_related=reader, enforce_contract=True, max_repairs=repairs,
        limiter=CallLimiter(per_finding_max=limit),
        finding=verification.FindingRef("CustomRules","sample","price.py",2,2))
    if result.status != "rate_limited":
        verification_policy.publish(result)
    return model, result


def test_retry_retains_eligible_review_when_quota_exhausted(monkeypatch):
    model, result = run(monkeypatch, [">="], limit=1)
    assert model.call_count == 1
    assert result.diff and result.status == "unverified"
    assert result.checks["source_contract"] == "review_required"
    assert result.attempt_history[0]["selected"]
    assert "manual review" in result.attempt_history[0]["message"]


@pytest.mark.parametrize("replies,repairs,calls,expected", [
    ([">"],1,1,"pass"), ([">="],0,1,"review_required"), ([">=",">"],1,2,"pass"),
    ([">=",""],1,2,"review_required"), ([">=",">="],1,2,"review_required")
])
def test_review_repair_limits_and_no_delivery_loss(monkeypatch,replies,repairs,calls,expected):
    model, result = run(monkeypatch, replies, repairs=repairs)
    assert model.call_count == calls
    assert result.diff and result.status == "unverified"
    assert result.checks["source_contract"] == expected
    assert sum(entry["selected"] for entry in result.attempt_history) == 1
    if calls == 2:
        assert "equality" in str(model.call_args) and "94251" not in str(model.call_args)
        assert "single comparison" in str(model.call_args)


def test_no_budget_at_start_still_blocks_generation(monkeypatch):
    model, result = run(monkeypatch, [], limit=0)
    assert model.call_count == 0 and not result.diff and result.status == "rate_limited"


@pytest.mark.parametrize("missing", ["syntax", "finding_removed", "no_new_findings", "source_contract"])
def test_quota_fallback_never_restores_missing_evidence(missing):
    from backend.AI_fix.repair.delivery import Delivery
    delivery = Delivery()
    checks = dict(syntax="pass", finding_removed="pass", no_new_findings="pass", source_contract="review_required")
    del checks[missing]
    review = pipeline.FixResult(status="unverified", checks=checks, candidate="example", diff="fixture")
    delivery.keep(delivery.start("primary"), review)
    limited = pipeline.FixResult(status="rate_limited")
    assert delivery.finish(limited, 1, behavior_retry=True) is limited

