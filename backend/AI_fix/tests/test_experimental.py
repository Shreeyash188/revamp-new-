import json
from unittest.mock import Mock

import pytest

from backend.AI_fix.validation import build, evidence, functional


PLAN = json.dumps(dict(cause="Incorrect return", strategy="Compare the helper result",
                       preserve="Read the value once", test="Check zero and both signs"))


@pytest.mark.parametrize("bad", [
    "not JSON", PLAN.replace("Incorrect return", ""), PLAN[:-1] + ',"cause":"duplicate"}',
    PLAN[:-1] + ',"edits":[]}', PLAN.replace("Check zero", "x"*500),
    PLAN.replace("both signs", "__REVAMP_SECRET_1234"),
])
def test_planner_accepts_only_bounded_safe_advice(bad):
    from backend.AI_fix import roles
    assert roles.parse_plan(bad) is None
    assert roles.parse_plan(PLAN) == json.loads(PLAN)


def test_plan_is_user_data_and_cannot_displace_original_context():
    from backend.AI_fix import roles
    source = [{"role":"system","content":"edit only"}, {"role":"user","content":"source"}]
    result = roles.augment(source, json.loads(PLAN), "local")
    assert result[0] == source[0] and result[-1]["content"].startswith("source")
    assert "Read the value once" in result[-1]["content"]
    assert source[-1]["content"] == "source"
    source[-1]["content"] = "x"*5999
    assert roles.augment(source, json.loads(PLAN), "local") is None


@pytest.mark.parametrize("source,test,runner", [
    ("src/pkg/item.py", "tests/pkg/test_item.py", "pytest"),
    ("pkg/item.py", "pkg/item_test.py", "pytest"),
    ("src/item.ts", "src/__tests__/item.test.ts", "jest"),
    ("src/item.js", "src/item.spec.js", "vitest"),
])
def test_focused_discovery(tmp_path, source, test, runner):
    for filename in (source, test, "tests/other/test_item.py"):
        file = tmp_path / filename
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    if runner != "pytest":
        binary = tmp_path / "node_modules/.bin" / runner
        binary.parent.mkdir(parents=True)
        binary.touch()
    assert functional.discover_plan(tmp_path, tmp_path / source) == dict(runner=runner, tests=[test])


def test_ambiguous_runner_and_unrelated_test_are_not_coverage(tmp_path):
    for name in ("x.js", "x.test.js", "node_modules/.bin/jest", "node_modules/.bin/vitest"):
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    assert functional.discover_plan(tmp_path, tmp_path / "x.js") is None
    assert functional.discover_plan(tmp_path, tmp_path / "missing.py") is None


def test_no_relevant_baseline_is_explicit_and_stops_patch(monkeypatch):
    worker = Mock(return_value=21)
    monkeypatch.setattr(evidence.isolation, "run", worker)
    status, detail = evidence.evaluate("image", "x.py", "before", "after", Mock())
    assert status == "skipped" and "focused" in detail
    assert worker.call_count == 1


def test_local_image_requires_exact_digest_and_commit(monkeypatch, tmp_path):
    registry = tmp_path / "images.json"
    monkeypatch.setenv("AI_FIX_BUILD", "1")
    monkeypatch.setenv("AI_FIX_BUILD_REGISTRY", str(registry))
    sha = "c"*40
    image = "sha256:" + "f"*64
    registry.write_text(json.dumps({"o/r@" + sha: image}))
    assert build.snapshot("o", "r", sha) == image
    assert build.snapshot("o", "r", "d"*40) is None
    registry.write_text(json.dumps({"o/r@" + sha: "tag:latest"}))
    assert build.snapshot("o", "r", sha) is None


def run_flow(monkeypatch, planner=None, reviewer=None, tier="cross_file", model="qwen4", broken=False):
    from backend.AI_fix import deadline, pipeline, roles, verification
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        dict(id="sample", languages=["python"], pattern="return False")])
    monkeypatch.setenv("AI_FIX_PROMPT_V2", "1")
    source = "from .util import value\ndef enabled():\n    return False and value()\n"
    related = (lambda path: "def value():\n    return 10\n" if path=="pkg/util.py" else None)
    correct = json.dumps({"edits":[{"search":"return False and value()", "replace":"return value() > 0"}]})
    generate = Mock(side_effect=(["bad"] if broken else []) + [correct])
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code=source, file_path="pkg/a.py", models=[model], generate=generate,
            finding=verification.FindingRef("CustomRules","sample","pkg/a.py",3,3),
            read_related=related if tier=="cross_file" else None, enforce_contract=True,
            roles=roles.Flow(planner=planner, reviewer=reviewer), max_repairs=1)
    return result, generate


def test_one_plan_for_two_attempts_and_no_model_prose_in_metadata(monkeypatch):
    planner = Mock(return_value=PLAN)
    result, generator = run_flow(monkeypatch, ("deepseek-v4",planner), broken=True)
    assert result.candidate and generator.call_count == 2 and planner.call_count == 1
    assert "Compare the helper" in str(generator.call_args)
    assert result.orchestration["planner"] == "used"
    assert "Compare the helper" not in str(result.orchestration)


def test_simple_edit_skips_planning_and_provider_failure_keeps_direct_edit(monkeypatch):
    planner = Mock(side_effect=TimeoutError("provider private text"))
    result, _ = run_flow(monkeypatch, ("deepseek",planner), tier="simple")
    assert not planner.called and result.candidate
    result, generator = run_flow(monkeypatch, ("deepseek",planner))
    assert result.candidate and result.orchestration["planner"] == "unavailable"
    assert "provider private text" not in str(generator.call_args)


def test_no_roles_without_explicit_configuration_and_endpoint_approval(monkeypatch):
    from backend.AI_fix import roles
    factory = Mock()
    monkeypatch.delenv("AI_FIX_PLANNER", raising=False)
    monkeypatch.delenv("AI_FIX_REVIEWER", raising=False)
    assert roles.configured(factory) is None
    monkeypatch.setenv("AI_FIX_PLANNER", "numes")
    monkeypatch.setenv("NUMES_BASE_URL", "https://api.numes.ai/api/v1")
    monkeypatch.setenv("NUMES_API_KEY", "mock-only")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://example.org")
    assert roles.configured(factory).planner is None and not factory.called
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://api.numes.ai/api/v1")
    assert roles.configured(factory).planner[0].endswith(":free")
    assert factory.call_args.kwargs["max_retries"] == 1


@pytest.mark.parametrize("answer,expected", [
    ('{"decision":"approve","concerns":[]}', "pass"),
    ('{"decision":"review","concerns":["behavior"]}', "review_required"),
    ('{"decision":"approve","concerns":["behavior"]}', "skipped"),
    ('{"decision":"approve","concerns":[],"extra":"private"}', "skipped"),
    (TimeoutError("private"), "skipped"),
])
def test_reviewer_cannot_invent_test_evidence_or_expose_prose(monkeypatch, answer, expected):
    from backend.AI_fix import verification_policy
    review = Mock(side_effect=[answer])
    result, _ = run_flow(monkeypatch, reviewer=("glm-5.3",review))
    assert result.checks["independent_review"] == expected
    assert "return value() > 0" in str(review.call_args)
    assert "private" not in str(result.critic)
    verification_policy.publish(result)
    assert result.status == "unverified"
    result.status = "verified"
    result.checks["project_tests"] = "pass"
    verification_policy.publish(result)
    assert (result.status == "verified") == (expected == "pass")
    result.checks["project_tests"] = "fail"
    verification_policy.publish(result)
    assert result.status == "no_fix" and not result.diff


def test_reviewer_must_be_another_model_family(monkeypatch):
    review = Mock()
    result, _ = run_flow(monkeypatch, reviewer=("qwen/qwen4-35b", review))
    assert not review.called and result.checks["independent_review"] == "skipped"


def test_comparison_cannot_promote_scripted_models():
    from backend.AI_fix.evaluation import comparison
    report = comparison.run(1)
    assert report["approved"] is False
    assert report["n"] == 105
    for row in report["arms"].values():
        assert not row["failures"], row
        assert row["contract_rejections"] == 1
    assert report["arms"]["direct"]["plans"] == 0
    assert report["arms"]["planner"]["plans"] > 0
    assert report["arms"]["review"]["reviews"] > 0


def test_adaptive_order_prefers_measured_correctness_within_approved_scope(tmp_path, monkeypatch):
    from backend.AI_fix.providers import routing
    path = tmp_path / "review.json"
    monkeypatch.setenv("AI_FIX_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_REVIEWED_REPORT", str(path))
    pool = ["first", "fast", "accurate"]
    row = dict(correct=20, n=50, false_approvals=0, seconds_per_correct=10)
    scores = {"first":row, "fast":dict(row, seconds_per_correct=3),
              "accurate":dict(row, correct=41, seconds_per_correct=17)}
    data = dict(approved=True, suite="paired", provider="local", approved_models=pool,
                versions=routing.telemetry.versions(False), issues={"python":{"CWE-20":scores}})
    def order(cwe="CWE-20"):
        path.write_text(json.dumps(data))
        return routing.order(pool, "python", "local", False, cwe)
    assert order()[0] == "accurate"
    assert order("other") == pool
    scores["accurate"]["false_approvals"] = 1
    assert order()[0] == "fast"
    data["mode"] = "scripted"
    assert order() == pool


def test_role_call_bound_covers_http_retries_and_late_workers():
    from backend.AI_fix import ratelimit
    outer = Mock()
    limit = ratelimit.RoleBudget(outer)
    for _ in range(2):
        limit.consume("f", "u")
        with ratelimit.attempt_quota(limit, "f", "u"):
            ratelimit.reserve_http()
            ratelimit.reserve_http()
    with pytest.raises(ratelimit.RateLimitExceeded):
        limit.consume("f", "u")
    assert outer.consume.call_count == 4
    limit.finish("f")
    outer.finish.assert_called_once_with("f")
    early = ratelimit.RoleBudget(None)
    early.finish("f")
    with pytest.raises(ratelimit.RateLimitExceeded):
        early.consume("f", "u")


def test_role_config_rejects_another_providers_key(monkeypatch):
    from backend.AI_fix import roles
    monkeypatch.setenv("AI_FIX_PLANNER", "numes")
    monkeypatch.delenv("AI_FIX_REVIEWER", raising=False)
    monkeypatch.setenv("NUMES_BASE_URL", "https://api.numes.ai/api/v1")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://api.numes.ai/api/v1")
    monkeypatch.setenv("NUMES_API_KEY", "other-provider-secret")
    monkeypatch.setenv("GROQ_API_KEY", "other-provider-secret")
    factory = Mock()
    assert roles.configured(factory).planner is None
    assert not factory.called


def test_missing_docker_is_explicit(monkeypatch):
    monkeypatch.setattr(evidence.isolation.shutil, "which", lambda _: None)
    status, detail = evidence.evaluate("image", "x.py", "before", "after", Mock())
    assert status == "skipped" and "Docker" in detail
