import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import deadline, pipeline, routes, verification


@pytest.mark.parametrize("configured,reason", [("0", "disabled"), ("1", "registry")])
def test_project_test_skip_explains_missing_prerequisite(monkeypatch, configured, reason):
    from backend.AI_fix.validation import evidence
    monkeypatch.setenv("AI_FIX_BUILD", configured)
    monkeypatch.delenv("AI_FIX_BUILD_REGISTRY", raising=False)
    status, detail = evidence.evaluate(None, "a.py", "", "", None)
    assert status == "skipped" and reason in detail.lower()


def test_java_overload_uses_selected_signature_and_ignores_formatting():
    from backend.AI_fix.validation.contracts import check
    source = ("class A {\n  boolean ok(String x) { return true; }\n"
              "  boolean ok(int x) { return x > 0; }\n}")
    changed = source.replace("x > 0", "false")
    assert check(source, changed, "A.java", 3).status == "fail"
    assert check(source, source.replace("int x", "int   x"), "A.java", 3).status == "pass"


def test_non_method_and_ambiguous_contracts_do_not_invent_evidence():
    from backend.AI_fix.validation.contracts import check
    assert check("x=1", "x=2", "a.py", 1) is None
    source = "def f(x): return x\ndef f(x): return x\n"
    assert check(source, source, "a.py", 1).status == "skipped"


@pytest.mark.parametrize("path,original,constant,changed,valid", [
    ("a.py", "def enabled(x):\n    return read(x)", "True", "def enabled():", "bool(x)"),
    ("A.java", "class A { boolean enabled(int x) { return read(x); } }", "true",
     "boolean enabled()", "x > 0"),
    ("a.js", "function enabled(x) { return read(x); }", "true", "function enabled()", "x > 0"),
    ("a.ts", "function enabled(x: number) { return read(x); }", "true",
     "function enabled()", "x > 0"),
])
def test_contract_blocks_stub_and_signature_drift_before_rescanning(monkeypatch, path, original, constant, changed, valid):
    line = 2 if path.endswith(".py") else 1
    ref = verification.FindingRef("CustomRules", "example", path, line, line)
    scan = Mock(return_value=verification.Check("finding_removed"))
    monkeypatch.setattr(verification, "check_finding_removed", scan)
    monkeypatch.setattr(verification, "check_no_new_findings", lambda *a: verification.Check("no_new_findings"))
    header = original.split("{ return")[0].split("class A { ")[-1].splitlines()[0].strip()
    for bad in (original.replace("read(x)", constant), original.replace(header, changed)):
        result = verification.verify_patch(original, bad, path, ref, enforce_contract=True)
        assert result.checks["source_contract"] == "fail" and not result.ok
    assert not scan.called
    fixed = verification.verify_patch(original, original.replace("read(x)", valid), path, ref, enforce_contract=True)
    assert fixed.ok and fixed.checks["source_contract"] == "pass"
    scan.assert_called_once()


def test_contract_retry_preserves_original_and_requires_project_tests(monkeypatch):
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        dict(id="sample", languages=["python"], pattern="return False")])
    source = "def enabled():\n    return False and value()\n"
    model = Mock(side_effect=[json.dumps({"edits": [
        {"search":"return False and value()", "replace": replacement}]})
        for replacement in ("return True", "return value() > 0")])
    result = pipeline.run_fix_pipeline(
        full_code=source, file_path="sample.py", models=["fixture"], generate=model,
        finding=verification.FindingRef("CustomRules","sample","sample.py",2,2),
        enforce_contract=True, max_repairs=1)
    assert result.attempt_history[0]["checks"]["source_contract"] == "fail"
    assert "source_contract" in str(model.call_args)
    assert result.candidate == "def enabled():\n    return value() > 0\n"
    assert result.checks["source_contract"] == "pass"
    routes.verification_policy.publish(result)
    assert result.status == "unverified"


def edit(value):
    return json.dumps({"edits": [{"search": "x = 0", "replace": f"x = {value}"}]})


def run(primary, backup=None):
    with deadline.interactive(web=True):
        return pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="example.py",
            finding=verification.FindingRef("CustomRules", "example", "example.py", 1, 1),
            generate=primary, models=["primary"], max_repairs=1, cwe="CWE-22",
            fallback_provider=("other", backup) if backup else None,
            multi_model_repair=bool(backup))


def checked(removal="pass", new="pass"):
    checks = dict(syntax="pass", finding_removed=removal, no_new_findings=new)
    return verification.VerifyResult(all(v == "pass" for v in checks.values()), checks,
                                     {"finding_removed": "Selected rule still matches"} if removal == "fail" else {})


def test_rejection_then_provider_timeout_keeps_evidence(monkeypatch):
    monkeypatch.setattr(pipeline, "verify_patch", Mock(return_value=checked("fail")))
    result = run(Mock(side_effect=[edit(1), pipeline.ProviderTimeoutError("secret transport")]))
    response = routes._to_response(result)
    assert response.checks.get("finding_removed") == "fail"
    assert not response.diff and not response.fixed_code and not result.candidate
    assert [a["outcome"] for a in response.attempt_history] == ["verification", "timeout"]
    assert "secret transport" not in str(response)
    assert "x = 1" not in str(response)


def test_invalid_response_and_defer_have_safe_reasons():
    response = routes._to_response(run(Mock(side_effect=[
        "private prose", '{"action":"defer","reason":"internal secret"}'])))
    assert response.status == "no_fix"
    assert [a["outcome"] for a in response.attempt_history] == ["parse", "defer"]
    assert "private prose" not in str(response) and "internal secret" not in str(response)


def test_provider_exception_text_is_private():
    response = routes._to_response(run(Mock(side_effect=pipeline.ProviderUnavailableError("private URL"))))
    assert response.attempt_history[0]["outcome"] == "unavailable"
    assert "private URL" not in str(response)


@pytest.mark.asyncio
async def test_no_reuse_of_identical_regression(monkeypatch, primary_first):
    monkeypatch.setattr(pipeline, "verify_patch", Mock(side_effect=[checked("skipped"), checked()]))
    result = run(Mock(return_value=edit(1)), Mock(return_value=edit(1)))
    evaluate = Mock(return_value=("fail", "Regression"))
    monkeypatch.setattr(routes.evidence, "evaluate", evaluate)
    selected = await routes._validate_candidates(result, "image", "example.py", "x = 0\n")
    assert evaluate.call_count == 1
    assert not selected.diff and not selected.candidate and selected.status == "no_fix"
    assert not any(a["selected"] for a in selected.attempt_history)


def test_failed_recheck_invalidates_identical_partial(monkeypatch, primary_first):
    monkeypatch.setattr(pipeline, "verify_patch", Mock(side_effect=[checked("skipped"), checked("fail", "timeout")]))
    result = run(Mock(return_value=edit(1)), Mock(return_value=edit(1)))
    assert not result.diff and not result.candidate and result.status == "no_fix"


@pytest.mark.parametrize("outcome", ["failed", "timeout", "apply"])
def test_local_attempt_is_retained_and_failed_code_cannot_return(monkeypatch, outcome):
    monkeypatch.setenv("AI_FIX_LOCAL_REPAIRS", "1")
    local_edit = {"search": "missing" if outcome == "apply" else "x = 0", "replace": "x = 1"}
    monkeypatch.setattr(pipeline.local, "candidate", Mock(return_value=local_edit))
    first = checked("fail") if outcome == "failed" else deadline.Expired()
    monkeypatch.setattr(pipeline, "verify_patch", Mock(side_effect=[first, checked("skipped")]))
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="example.py",
            finding=verification.FindingRef("CustomRules", "example", "example.py", 1, 1),
            generate=Mock(return_value=edit(1) if outcome == "failed" else "bad"),
            models=["primary"], max_repairs=0, verify_external_scanner=True)
    assert not result.diff
    assert result.attempt_history[0]["role"] == "local"
    assert result.attempt_history[0]["outcome"] == {
        "failed": "verification", "timeout": "deadline", "apply": "apply",
    }[outcome]


@pytest.fixture
def primary_first(monkeypatch):
    monkeypatch.setenv("AI_FIX_PARALLEL_GENERATION", "1")
    # Collect both simulated replies together so the primary is processed first.
    monkeypatch.setattr(pipeline, "wait", lambda pending, **kw: (set(pending), set()))


def test_partial_patch_survives_later_blocked_rejection(monkeypatch, primary_first):
    def verify(original, patched, *args, **kwargs):
        return checked("skipped") if "1" in patched else checked("fail", "timeout")
    monkeypatch.setattr(pipeline, "verify_patch", verify)
    result = run(Mock(return_value=edit(1)), Mock(return_value=edit(2)))
    assert result.status == "unverified" and result.candidate == "x = 1\n"
    assert result.checks["finding_removed"] == "skipped"
    assert result.attempt_history[1]["checks"]["finding_removed"] == "fail"


def test_more_complete_partial_wins(monkeypatch, primary_first):
    monkeypatch.setattr(pipeline, "verify_patch", Mock(side_effect=[
        checked("skipped"), checked("skipped", "skipped")]))
    result = run(Mock(return_value=edit(1)), Mock(return_value=edit(2)))
    assert result.candidate == "x = 1\n"


@pytest.mark.asyncio
async def test_project_regression_rechecks_distinct_alternative(monkeypatch, primary_first):
    monkeypatch.setattr(pipeline, "verify_patch", Mock(side_effect=[checked("skipped"), checked()]))
    result = run(Mock(return_value=edit(1)), Mock(return_value=edit(2)))
    evaluate = Mock(side_effect=[("fail", "Regression"), ("pass", "Passed")])
    monkeypatch.setattr(routes.evidence, "evaluate", evaluate)
    selected = await routes._validate_candidates(result, "image", "example.py", "x = 0\n")
    response = routes._to_response(selected)
    assert [call.args[3] for call in evaluate.call_args_list] == ["x = 2\n", "x = 1\n"]
    assert response.status == "unverified" and response.fixed_code == "x = 1"
    assert "x = 2" not in str(response)
    assert response.attempt_history[1]["checks"]["project_tests"] == "fail"
    assert response.attempt_history[0]["selected"]
