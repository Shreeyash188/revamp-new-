"""Regression cases for background AI Fix delivery and evidence."""
import pytest
from backend.AI_fix import verification, pipeline, deadline, ratelimit
from backend.AI_fix.validation import contracts
from backend.AI_fix.tests.test_smart_routing import outage_job, edit


@pytest.mark.parametrize("second", ["invalid", edit("x = 0  # ineffective")])
def test_correct_failed_backup_after_responsive_primary(monkeypatch, second):
    result, _ = outage_job(monkeypatch, second, primary_reply="invalid")
    assert result.candidate == "x = 1\n" and result.attempts == 3


def test_background_waits_for_short_user_window():
    limiter = ratelimit.CallLimiter(per_user_per_min=1, window_seconds=0.02)
    limiter.consume("other", "u")
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py", models=["main"],
            finding=verification.FindingRef("CustomRules","sample","sample.py",1,1),
            generate=lambda *_: edit("x = 1"), limiter=limiter, user_key="u")
    assert result.candidate == "x = 1\n"


def test_html_reaches_existing_checks(monkeypatch):
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        {"id":"demo", "languages":["html"], "pattern":"old"}])
    result = verification.verify_patch("<b>old</b>", "<b>new</b>", "view.html",
        verification.FindingRef("CustomRules","demo","view.html",1,1))
    assert result.checks["finding_removed"] == "pass"
    assert verification.check_syntax("<b></div>", "view.html").status == "fail"


@pytest.mark.parametrize("expr", ["sanitize(x)", "new SafeReader(x)", "log.info(x)", "org.demo.Helper.clean(x)"])
def test_unconfirmed_java_reference_needs_review(expr):
    src = "class A { void run(String x) { use(x); } }"
    result = contracts.check(src, src.replace("use(x)", expr), "A.java", 1)
    assert result.status == "review_required" and "reference" in result.detail


def test_declared_java_method_allowed():
    src = "class A { void clean(String x) { use(x); } void run(String x) { use(x); } }"
    assert contracts.check(src, src.replace("use(x); } }", "clean(x); } }"), "A.java", 1).status == "pass"


def test_verification_can_recover_after_stage_expiry(monkeypatch):
    calls = []
    def verify(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise deadline.Expired()
        return verification.VerifyResult(True, {"syntax":"pass","finding_removed":"pass","no_new_findings":"pass"})
    monkeypatch.setattr(pipeline, "verify_patch", verify)
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(full_code="x = 0\n", file_path="sample.py", models=["main"],
            finding=verification.FindingRef("Semgrep","demo","sample.py",1,1),
            generate=lambda *_: edit("x = 1"), verify_external_scanner=True)
    assert result.checks.get("finding_removed") == "pass" and result.attempts == 1


def test_cooling_primary_backup_recovers_after_short_throttle():
    replies = iter([pipeline.ProviderRateLimitError("limited", retry_after=0.01), edit("x = 1")])
    def generate(*args):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(full_code="x = 0\n", file_path="sample.py", models=["main"],
            finding=verification.FindingRef("CustomRules","demo","sample.py",1,1),
            generate=generate, backup_only=True, recover_model_timeout=True)
    assert result.candidate == "x = 1\n" and result.attempts == 2


def test_cookie_guidance_preserves_attributes():
    seen = []
    def generate(_, messages):
        seen.extend(m["content"] for m in messages)
        return '{"action":"defer","reason":"needs context"}'
    with deadline.interactive(web=True, background=True):
        pipeline.run_fix_pipeline(full_code="class A { void run() { response.addCookie(c); } }\n",
            file_path="A.java", models=["main"], generate=generate,
            finding=verification.FindingRef("Semgrep","java.servlets.security.audit.cookie-missing-samesite.cookie-missing-samesite","A.java",1,1))
    assert "SameSite" in " ".join(seen) and "Max-Age" in " ".join(seen)


def test_properties_literal_colon():
    from backend.AI_fix.repair.strategies import data_edit
    e = data_edit({"key":"app.debug","value":False}, "app.debug: true", "a.properties",
                  verification.FindingRef(start_line=1))
    assert e["replace"] == "app.debug: false"


def test_backup_only_correction_keeps_first_rejection_and_uses_last_slot(monkeypatch):
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        {"id":"demo", "languages":["python"], "pattern":"x = 0"}])
    replies = iter(["invalid", edit("x = 0  # ineffective"), edit("x = 1")])
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(full_code="x = 0\n", file_path="sample.py", models=["main"],
            finding=verification.FindingRef("CustomRules","demo","sample.py",1,1),
            generate=lambda *_: next(replies), backup_only=True, recover_model_timeout=True)
    assert result.candidate == "x = 1\n" and result.attempts == 3
    assert [entry["outcome"] for entry in result.attempt_history] == ["parse", "verification", "passed"]


def test_backup_only_never_retries_explicit_full_edit_defer():
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(full_code="x = 0\n", file_path="sample.py", models=["main"],
            finding=verification.FindingRef("CustomRules","demo","sample.py",1,1),
            generate=lambda *_: '{"action":"defer","reason":"needs context"}',
            backup_only=True, recover_model_timeout=True)
    assert not result.candidate and result.attempts <= 2
