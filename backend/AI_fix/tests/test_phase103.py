import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from backend.AI_fix import deadline, pipeline, routes, verification
from backend.AI_fix.repair import strategies
from backend.auth import authentication as auth


def request(origin="http://localhost:3000", cookie="refresh_token=test; github_access_token=fixture"):
    return Request(dict(type="http", headers=[
        (b"origin", origin.encode()), (b"cookie",cookie.encode()), (b"x-session-refresh",b"1")]))


@pytest.mark.asyncio
async def test_cookie_rotation(monkeypatch):
    monkeypatch.setattr(auth.Config, "FRONTEND_URL", "http://localhost:3000")
    rotate = AsyncMock(return_value=auth.TokenResponse(access_token="new-session",refresh_token="new-refresh",expires_in=300))
    monkeypatch.setattr(auth, "refresh_token", rotate)
    result = await auth.refresh_session(request())
    assert result.status_code == 204 and not result.body
    cookies = result.headers.getlist("set-cookie")
    assert {c.split("=")[0] for c in cookies} == {"access_token","session_token","refresh_token"}
    assert all("HttpOnly" in c for c in cookies)
    for req in (request("https://wrong.invalid"), request(cookie=""), request(cookie="refresh_token=test")):
        with pytest.raises(HTTPException):
            await auth.refresh_session(req)
    rotate.assert_awaited_once()


@pytest.mark.asyncio
async def test_job_auth_distinct_from_other_owner(monkeypatch):
    monkeypatch.setitem(sys.modules, "backend.scanning_repos.routes",
                        SimpleNamespace(get_user_id=AsyncMock(side_effect=["anonymous","other"])))
    owned = AsyncMock(return_value=None)
    monkeypatch.setattr(routes.job_service, "owned", owned)
    for code in [401,404]:
        with pytest.raises(HTTPException) as exc:
            await routes._owned_job("job", request())
        assert exc.value.status_code == code
    owned.assert_awaited_once_with("job","other")


def test_java_dependencies():
    ref = verification.FindingRef("Semgrep","tainted-file-path","T.java",1,1)
    hint = strategies.java_flow_guidance("T.java",ref,"CWE-22","class T {}")
    assert "FilenameUtils.getName" not in hint and "java.nio.file" in hint
    imported = "import org.apache.commons.io.FilenameUtils;\nclass T {}"
    assert "FilenameUtils.getName" in strategies.java_flow_guidance("T.java",ref,"CWE-22",imported)


def test_dependency_on_backup_gets_focused_repair(monkeypatch):
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        {"id":"sample","languages":["python"],"pattern":"x = 0"}])
    monkeypatch.setenv("AI_FIX_SMART_ROUTING","1")
    monkeypatch.setenv("AI_FIX_RETRY_POLICY","focused")
    primary = Mock(return_value='{"edits":[{"search":"x = 0","replace":"x = 0 # ineffective"}]}')
    backup = Mock(side_effect=['{"edits":[{"search":"x = 0","replace":"import missing\\nx = 1"}]}',
                               '{"edits":[{"search":"x = 0","replace":"x = 1"}]}'])
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(full_code="x = 0\n",file_path="sample.py",models=["test"],
            finding=verification.FindingRef("CustomRules","sample","sample.py",1,1),
            generate=primary, fallback_provider=("other",backup), max_repairs=1)
    assert result.candidate == "x = 1\n"
    assert [e["outcome"] for e in result.attempt_history] == ["verification","dependency","passed"]
    prompt = str(backup.call_args.args[1])
    assert "existing imports" in prompt and "still matches" in prompt and "ineffective" not in prompt


def test_focused_limit():
    with deadline.interactive(web=True,background=True):
        with deadline.generation(backup=True,repair_reserve=30,focused_repair=True):
            assert 19 < deadline.remaining() <= 20


def test_named_edit_id_is_metadata_only_for_one_unique_search():
    item = {"search":"x = 0","replace":"x = 1","id":"fileupload"}
    def parse(source, **changes):
        return strategies.normalize({"edits":[dict(item, **changes)]}, source, "T.java", None, "v1")
    assert parse("x = 0")[0] == [{"search":"x = 0","replace":"x = 1"}]
    assert parse("x = 0; x = 0")[1]
    for name in ("edit_2", "../path", "line:2", "a.java", "id field"):
        assert parse("x = 0", id=name)[1]


def test_verification_retry_uses_original_range():
    from backend.AI_fix.providers import routing
    hint = routing.retry_hint({"checks":{"finding_removed":"fail"}, "outcome":"verification"}, 8, 10)
    assert "original lines 8 through 10" in hint and "every branch" in hint


def test_split_value_requests_fresh_structure():
    from backend.AI_fix.repair import classifier
    assert "same object" in classifier.malformed("Invalid search, replacement or edit location")


@pytest.mark.asyncio
async def test_job_retention(monkeypatch):
    job = routes.job_service.FixJob("id", "owner", "scope")
    job.policy_version = routes.verification_policy.POLICY_VERSION
    job.transition("done", result={"status":"unverified"})
    monkeypatch.setattr(routes, "_owned_job", AsyncMock(return_value=job))
    response = await routes.get_fix_job("id", request())
    assert 0 < response["expires_in"] <= routes.job_service.JOB_MAX_AGE_S
