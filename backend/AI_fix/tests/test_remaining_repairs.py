"""Offline controls for the second Chrome run's failure categories."""
import pytest
from backend.AI_fix import pipeline, verification, deadline
from backend.AI_fix.repair import local, strategies

COOKIE = "java.servlets.security.audit.cookie-missing-samesite.cookie-missing-samesite"
JAVA = """import org.springframework.web.bind.annotation.RestController;
import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletResponse;
class Foo {
  void reply(HttpServletResponse response) {
    Cookie session = new Cookie("id", "sample");
    session.setMaxAge(0);
    response.addCookie(session);
  }
}
"""


def cookie(source):
    n = next(i for i, line in enumerate(source.splitlines(), 1) if "response.addCookie" in line)
    return local.candidate(source, "Foo.java", verification.FindingRef("Semgrep", COOKIE, "Foo.java", n, n))


def test_spring_response_cookie_preserves_deletion_and_flags():
    edit = cookie(JAVA)
    assert edit and edit["anchor"] == 8
    fixed, error = verification.apply_edits(JAVA, [edit], "Foo.java")
    assert not error and verification.check_syntax(fixed, "Foo.java").ok
    assert "response.addCookie" not in fixed and fixed.count("response.addHeader") == 1
    assert '.sameSite("Lax")' in fixed and 'ResponseCookie.from(' in fixed
    for attr in ("getName", "getValue", "getMaxAge", "getDomain", "getPath", "getSecure", "isHttpOnly"):
        assert f"session.{attr}()" in fixed


@pytest.mark.parametrize("source", [
    JAVA.replace("session.setMaxAge(0)", 'session.setAttribute("Partitioned", "")'),
    JAVA.replace("session.setMaxAge(0)", "update(session)"),
    JAVA.replace("import org.springframework", "import other"),
    JAVA.replace("response.addCookie", "// response.addCookie"),
    JAVA.replace("new Cookie", "new UnknownCookie"),
])
def test_cookie_does_not_guess_at_unmodeled_state(source):
    assert cookie(source) is None


@pytest.mark.parametrize("old", ["*", "health,info,env", "health, info, env"])
def test_actuator_narrowing(old):
    key = "management.endpoints.web.exposure.include"
    edit = strategies.data_edit({"key":key, "value":"health"}, key+"="+old,
                                "app.properties", verification.FindingRef(start_line=1))
    assert edit["replace"] == key+"=health"


def test_actuator_cannot_expand_or_change_a_different_key():
    key = "management.endpoints.web.exposure.include"
    for name, old, new in [(key,"health","env"), (key,"env,info","health"), ("other","*","health")]:
        with pytest.raises(ValueError):
            strategies.data_edit({"key":name, "value":new}, name+"="+old,
                                 "app.properties", verification.FindingRef(start_line=1))


@pytest.mark.parametrize("cwe,rule,needed", [
    ("CWE-79","java.spring.tainted-html-string-responsebody.tainted-html-string-responsebody","Encode.forHtml"),
    ("CWE-89","java.spring.security.injection.tainted-sql-string.tainted-sql-string","ORDER BY"),
    ("CWE-22","java.spring.security.injection.tainted-file-path.tainted-file-path","java.nio.file"),
    ("CWE-352","java.audit.test","trusted"),
])
def test_flow_repairs_can_edit_producer_and_consumer(cwe,rule,needed):
    messages = []
    def reply(_, prompt):
        messages.append(prompt)
        return '{"action":"defer","reason":"needs context"}'
    source = JAVA.replace("response.addCookie(session);","use(jku.asString());")
    with deadline.interactive(web=True, background=True):
        pipeline.run_fix_pipeline(full_code=source, file_path="Foo.java", cwe=cwe, models=["test"],
            finding=verification.FindingRef("Semgrep", rule, "Foo.java", 8, 8), generate=reply)
    system = messages[0][0]["content"]
    assert "Correct only original lines" not in system
    assert needed in system and '"span"' in system


def test_provider_uses_circuit_cooldown_not_just_header(monkeypatch):
    from backend.AI_fix import provider_health
    from types import SimpleNamespace
    from unittest.mock import Mock
    health = provider_health.ProviderHealth(pause=30)
    monkeypatch.setattr(provider_health, "health", health)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS","https://example.invalid/v1")
    session = Mock()
    session.post.return_value = SimpleNamespace(status_code=429, headers={"Retry-After":"1"}, text="")
    with deadline.interactive(web=True, background=True):
        with pytest.raises(pipeline.ProviderRateLimitError) as err:
            pipeline.chat_completion([{"role":"user","content":"fixture"}], "demo", "fixture",
                                     base_url="https://example.invalid/v1", session=session)
    assert 25 < err.value.retry_after <= 30


def test_local_cookie_still_needs_review_and_scanner(monkeypatch):
    monkeypatch.setenv("AI_FIX_LOCAL_REPAIRS","1")
    monkeypatch.setattr(verification, "semgrep_findings", lambda text, *a, **k:
                        [{"line":8, "rule_id":COOKIE}] if text == JAVA else [])
    result = pipeline.run_fix_pipeline(full_code=JAVA, file_path="Foo.java", models=["main"],
        finding=verification.FindingRef("Semgrep",COOKIE,"Foo.java",8,8),
        generate=lambda *_:'{"action":"defer","reason":"fixture"}',
        enforce_contract=True, verify_external_scanner=True)
    assert result.patch_strategy == "deterministic" and result.status == "unverified"
    assert result.checks["finding_removed"] == "pass"


def test_rejected_cookie_must_not_be_delivered(monkeypatch):
    monkeypatch.setattr(verification, "semgrep_findings", lambda *a, **k: [{"line":8,"rule_id":COOKIE}])
    result = pipeline.run_fix_pipeline(full_code=JAVA, file_path="Foo.java", models=["main"],
        finding=verification.FindingRef("Semgrep",COOKIE,"Foo.java",8,8),
        generate=lambda *_:'{"action":"defer","reason":"fixture"}',
        enforce_contract=True, verify_external_scanner=True)
    assert not result.diff and not result.candidate
