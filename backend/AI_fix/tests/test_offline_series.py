"""Synthetic fixtures only. No provider credentials or network calls required."""
import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import deadline, pipeline, verification


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    from backend.AI_fix import failure_log
    monkeypatch.setattr(failure_log, "PATH", tmp_path / "failed.jsonl")
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "sample", "languages": ["python"], "pattern": "x = 0"}])
    monkeypatch.setenv("AI_FIX_GENERATION_MODE", "simple")
    monkeypatch.setenv("AI_FIX_SMART_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_PROMPT_V2", "1")


def run(primary, backup=None, **kw):
    with deadline.interactive(web=True):
        return pipeline.run_fix_pipeline(
            full_code=kw.pop("source", "x = 0\n"), file_path="sample.py",
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
            generate=primary, models=["main"], max_repairs=1,
            fallback_provider=("other", backup) if backup else None, **kw)


def test_failed_capture(tmp_path):
    bad = 'password="private123"'
    result = run(Mock(return_value=bad), Mock(return_value='{"edits":[{"search":"x = 0","replace":"x = 1"}]}'))
    assert result.diff
    record = json.loads((tmp_path / "failed.jsonl").read_text())
    assert record["model"] == "main" and record["rejection_reason"] == "parse"
    assert record["duration_ms"] >= 0 and "finish_reason" in record
    assert "private123" not in str(record) and "password" in record["response"]
    assert "private123" not in str(result.attempt_history)


def test_truncated_response_and_check_failure(tmp_path):
    from backend.AI_fix import failure_log
    def primary(*args):
        failure_log.received("partial", "length")
        raise pipeline.schemas.Incomplete()
    run(primary, Mock(return_value='{"edits":[{"search":"x = 0","replace":"x = ("}]}'))
    rows = [json.loads(line) for line in (tmp_path / "failed.jsonl").read_text().splitlines()]
    assert rows[0]["finish_reason"] == "length" and rows[0]["response"] == "partial"
    assert rows[1]["rejection_reason"] == "verification"
    assert "private123" not in failure_log.sanitize(json.dumps({"replace": 'password="private123"'}))


def test_pinned_first_and_exact_after_defer():
    primary = Mock(side_effect=['{"action":"defer","reason":"needs wider edit"}',
                                '{"edits":[{"search":"x = 0","replace":"x = 1"}]}'])
    assert run(primary).diff
    prompts = [call.args[1][0]["content"] for call in primary.call_args_list]
    assert '"replacement"' in prompts[0] and '"edits"' in prompts[1]


@pytest.mark.parametrize("mode", ["simple", "structured"])
def test_short_first_and_ineligible_exact(monkeypatch, mode):
    monkeypatch.setenv("AI_FIX_GENERATION_MODE", mode)
    short = Mock(return_value='{"replacement":"x = 1"}')
    assert run(short).diff and short.call_count == 1
    long = Mock(return_value='{"action":"defer","reason":"too long"}')
    run(long, source="x = 0 #" + "a"*2450)
    assert '"edits"' in long.call_args.args[1][0]["content"]


def test_async_windows_leave_sync_unchanged(monkeypatch):
    from backend.AI_fix import jobs
    now = [1000.]
    monkeypatch.setattr(deadline.time, "monotonic", lambda: now[0])
    for background, total, first, second in [(False, 90, 25, 40), (True, 240, 60, 90)]:
        with deadline.interactive(web=True, background=background) as budget:
            assert deadline.remaining() == total
            budget.reserve_attempt()
            with deadline.generation(simple=True, reserve_backup=True):
                assert deadline.remaining() == first
                now[0] += first - 1
            budget.reserve_attempt()
            with deadline.generation(simple=True, backup=True):
                assert deadline.remaining() == second
    assert jobs.JOB_MAX_AGE_S >= 270


def test_explicit_gemini_gpt_oss_pair(monkeypatch):
    from backend.AI_fix import routes, provider_health
    monkeypatch.setattr(provider_health, "health", provider_health.ProviderHealth())
    monkeypatch.setenv("AI_FIX_PROVIDER", "gemini")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", ",".join([routes.GEMINI_BASE_URL, routes.GROQ_BASE_URL]))
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "groq-gpt-oss-120b")
    monkeypatch.setenv("GROQ_MODEL", "unrelated")
    monkeypatch.setenv("GEMINI_API_KEY", "AQ." + "a"*42)
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-groq")
    settings = routes.get_settings()
    assert settings["models"] == ["gemini-3.1-flash-lite"]
    assert settings["single_api_key"] == "AQ." + "a"*42
    backup, base = routes._configured_fallback(settings["base_url"])
    assert base == routes.GROQ_BASE_URL and backup[0] == "openai/gpt-oss-120b"
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "0")
    assert routes._configured_fallback(settings["base_url"]) == (None, None)
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    monkeypatch.setenv("GROQ_API_KEY", settings["single_api_key"])
    assert routes._configured_fallback(settings["base_url"]) == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("project_failure", [False, True])
async def test_offline_job_full_handoff(monkeypatch, tmp_path, project_failure):
    """Real queue, routing, HTTP payloads, parser and policy. Synthetic inputs only."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from backend.AI_fix import routes, job_service, jobs, provider_health

    for key, value in {
        "AI_FIX_ASYNC_JOBS": "1", "AI_FIX_JOB_PERSIST": "0", "AI_FIX_CACHE": "0",
        "AI_FIX_MIN_CALL_INTERVAL_S": "0", "AI_FIX_COORDINATED": "0",
        "AI_FIX_PLANNER": "", "AI_FIX_REVIEWER": "", "AI_FIX_PROVIDER": "gemini",
        "AI_FIX_FALLBACK_REVIEWED": "1", "AI_FIX_FALLBACK_PROVIDER": "groq-gpt-oss-120b",
        "AI_FIX_ALLOWED_BASE_URLS": ",".join([routes.GEMINI_BASE_URL, routes.GROQ_BASE_URL]),
        "GEMINI_API_KEY": "AQ." + "a"*42, "GROQ_API_KEY": "synthetic-groq",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(provider_health, "health", provider_health.ProviderHealth())
    monkeypatch.setattr(job_service, "job_store", jobs.FixJobStore())
    monkeypatch.setattr(routes, "_limiter", pipeline.CallLimiter())
    monkeypatch.setattr(routes, "_scope", lambda *args: ("fixture", None))
    finding = dict(file_path="sample.py", start_line=1, end_line=1, commit_sha="a"*40,
                   rule_id="sample", scanner="CustomRules")
    monkeypatch.setattr(routes, "_prepare", AsyncMock(return_value=(
        "synthetic", finding, routes.get_settings(), "x = 0\n")))
    monkeypatch.setattr(routes, "load_source", Mock(return_value=""))
    if project_failure:
        monkeypatch.setattr(routes.evidence, "evaluate", lambda *args: ("fail", "synthetic regression"))
    sent = []
    def post(url, **kwargs):
        data = kwargs["json"]
        sent.append((url, data["model"], kwargs["timeout"], data["messages"][0]["content"]))
        text = ('{"action":"defer","reason":"needs wider change"}' if len(sent) == 1
                else '{"edits":[{"search":"x = 0","replace":"x = 1"}]}')
        return Mock(status_code=200, json=lambda: {
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}]})
    monkeypatch.setattr(routes.requests, "post", post)
    queued = await routes.queue_fix_vulnerability(
        SimpleNamespace(repo_owner="owner", repo_name="demo"), SimpleNamespace(cookies={}))
    await job_service.tasks[queued["job_id"]]
    job = await job_service.owned(queued["job_id"], "synthetic")
    assert job.stage == "done"
    assert len(sent) == 2
    assert sent[0][:2] == (routes.GEMINI_BASE_URL + "/chat/completions", "gemini-3.1-flash-lite")
    assert sent[1][:2] == (routes.GROQ_BASE_URL + "/chat/completions", "openai/gpt-oss-120b")
    assert 55 < sent[0][2] <= 60 and 85 < sent[1][2] <= 90
    assert '"replacement"' in sent[0][3] and '"edits"' in sent[1][3]
    assert job.result["status"] == ("no_fix" if project_failure else "unverified")
    assert bool(job.result["diff"]) is not project_failure
    rows = [json.loads(line) for line in (tmp_path / "failed.jsonl").read_text().splitlines()]
    assert [r["rejection_reason"] for r in rows] == (["defer", "project_failed"] if project_failure else ["defer"])
    assert all(r["finish_reason"] == "stop" for r in rows)
    assert "needs wider change" not in str(job.result)


def test_failed_transport_negotiation_is_not_lost(tmp_path, monkeypatch):
    from backend.AI_fix import failure_log, routes, provider_health
    monkeypatch.setattr(provider_health, "health", provider_health.ProviderHealth())
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.GROQ_BASE_URL)
    session = Mock()
    session.post.side_effect = [
        Mock(status_code=400, text="max_tokens unsupported", json=lambda: {"error":{"message":"max_tokens"}}),
        Mock(status_code=200, json=lambda: {"choices":[{"message":{"content":"ok"}}]}),
    ]
    def request(model, messages):
        return pipeline.chat_completion(messages, model, "fixture", base_url=routes.GROQ_BASE_URL, session=session)
    assert failure_log.invoke({}, request, "sample", []) == "ok"
    event = json.loads((tmp_path / "failed.jsonl").read_text())
    assert event["response"] == "max_tokens unsupported"
    assert event["rejection_reason"] == "http_400" and event["finish_reason"] is None


@pytest.mark.parametrize("body", [
    'Cookie: session=private123; other=private123',
    '{"Cookie":"session=private123"}',
    '{"error":"credentials private123"}',
    '{"replace":"password=\\"private123\\""}',
])
def test_failure_redaction_covers_credentials_and_headers(monkeypatch, body):
    from backend.AI_fix import failure_log
    if "credentials" in body:
        monkeypatch.setenv("GROQ_API_KEY", "private123")
    assert "private123" not in failure_log.sanitize(body)
