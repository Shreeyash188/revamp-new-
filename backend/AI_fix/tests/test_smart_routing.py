"""Offline routing scenarios. All generators are simulated."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.AI_fix import deadline, pipeline, provider_health, routes, verification
from backend.AI_fix.providers import routing


def edit(value):
    return json.dumps({"edits": [{"search": "x = 0", "replace": value}]})


def test_repeated_short_cooldowns_back_off_and_reset(monkeypatch):
    clock = SimpleNamespace(monotonic=Mock(return_value=100))
    monkeypatch.setattr(provider_health, "time", clock)
    h = provider_health.ProviderHealth()
    def limit():
        h.call("primary", lambda: SimpleNamespace(status_code=429), lambda _: 1)
    limit()
    clock.monotonic.return_value = 131
    limit()
    clock.monotonic.return_value = 200
    assert not h.available("primary") and h.available("backup")
    clock.monotonic.return_value = 252
    h.call("primary", lambda: SimpleNamespace(status_code=200), lambda _: None)
    limit()
    clock.monotonic.return_value = 283
    assert h.available("primary")


def test_split_exact_response_requires_unique_original():
    from backend.AI_fix.repair import strategies
    ref = verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1)
    payload = {"edits":[{"search":"x = 0"}, {"replace":"x = 1"}]}
    def parse(source):
        return strategies.normalize(payload, source, "sample.py", ref, "id")
    assert parse("x = 0\n")[0] == [{"search":"x = 0","replace":"x = 1"}]
    assert parse("x = 0\nx = 0\n")[1] and parse("x = 2\n")[1]
    payload["edits"][1]["extra"] = True
    assert parse("x = 0\n")[1]


def test_truncated_backup_gets_bounded_fresh_response(monkeypatch):
    with deadline.interactive(web=True, background=True):
        with deadline.generation(repair_reserve=30, backup=True):
            assert 44 < deadline.remaining() <= 45
    result, backup = outage_job(monkeypatch, pipeline.schemas.Incomplete())
    assert result.candidate == "x = 1\n" and result.attempts == 3
    assert "shortest unique searches" in str(backup.call_args.args[1])


def test_background_scans_overlap_and_reuse_original(monkeypatch):
    from threading import Barrier
    pair = Barrier(2, timeout=3)
    calls = []
    def scan(source, *args, **kwargs):
        if kwargs.get("rule_id") != "sample":
            return []
        calls.append(source)
        if len(calls) <= 2:
            pair.wait()
        return [{"line":1, "rule_id":"sample"}] if source == "x = 0" else []
    monkeypatch.setattr(verification, "semgrep_findings", scan)
    cache = {}
    with deadline.interactive(web=True, background=True):
        for value in ("x = 1", "x = 2"):
            result = verification.check_finding_removed(value, "sample.py",
                verification.FindingRef("Semgrep","sample","sample.py",1,1),
                original="x = 0", baseline=cache)
            assert result.ok
    assert sorted(calls) == ["x = 0", "x = 1", "x = 2"]


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(provider_health, "health", provider_health.ProviderHealth())
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "sample", "languages": ["python"], "pattern": "x = 0"}])
    monkeypatch.setenv("AI_FIX_GENERATION_MODE", "simple")
    monkeypatch.setenv("AI_FIX_SMART_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_RETRY_POLICY", "focused")
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "groq,kitani")
    monkeypatch.setenv("GROQ_API_KEY", "fixture-1")
    monkeypatch.setenv("KITANI_API_KEY", "fixture-2")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", ",".join(
        [routes.GEMINI_BASE_URL, routes.GROQ_BASE_URL, routes.KITANI_BASE_URL]))


def run(primary, backup, models=None):
    with deadline.interactive(web=True):
        return pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py",
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
            generate=primary, models=models or ["main"], max_repairs=1,
            fallback_provider=("other", backup), recover_model_timeout=True)


@pytest.mark.parametrize("reply,reason", [
    ("private prose", "parse"),
    (edit("x = 'private_broken"), "verification"),
    (edit(""), "guardrails"),
    (edit("x = 0"), "apply"),
    ('{"action":"defer","reason":"private reason"}', "defer"),
    ('{"edits":[{"search":"absent","replace":"private text"}]}', "apply"),
    (pipeline.ProviderRateLimitError("private limit"), "rate_limit"),
    (pipeline.ProviderTimeoutError("private timeout"), "timeout"),
    (OSError("private network"), "provider"),
])
def test_second_slot_goes_to_approved_backup(reply, reason):
    primary = Mock(side_effect=[reply, "must not run"])
    backup = Mock(return_value=edit("x = 1"))
    result = run(primary, backup, ["main", "same-host"])
    assert result.status == "verified" and result.model_used == "other"
    assert primary.call_count == backup.call_count == 1
    assert [(a["role"], a["outcome"]) for a in result.attempt_history] == [
        ("primary", reason), ("backup", "passed")]
    assert "private" not in str(backup.call_args)
    if reason == "verification":
        assert "syntax" in backup.call_args.args[1][-1]["content"].lower()


@pytest.mark.parametrize("repeat", [False, True])
def test_guest_dependency_retry_keeps_guardrails(monkeypatch, repeat):
    monkeypatch.setenv("AI_FIX_PROVIDER", "inferway-guest")
    rejected = edit("import newlib\nx = 1")
    primary = Mock(side_effect=[rejected, rejected if repeat else edit("x = 1")])
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py",
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
            generate=primary, models=[pipeline.INFERWAY_MODEL], max_repairs=1)
    assert primary.call_count == 2
    assert "Use existing imports only" in str(primary.call_args)
    assert result.status == ("no_fix" if repeat else "verified")
    assert [a["outcome"] for a in result.attempt_history] == [
        "dependency", "dependency" if repeat else "passed"]


def test_primary_has_bounded_window_and_success_stops():
    def primary(*args):
        windows.append(deadline.remaining())
        return edit("x = 1")
    windows, backup = [], Mock()
    result = run(primary, backup)
    assert result.status == "verified" and not backup.called
    assert 20 < windows[0] <= 40


def test_no_backup_without_validation_reserve():
    def primary(*args):
        deadline.current().end = deadline.time.monotonic() + deadline.OVERHEAD + deadline.VERIFY + 3
        raise pipeline.ProviderTimeoutError("timeout")
    backup = Mock()
    run(primary, backup)
    backup.assert_not_called()


def test_opt_out_preserves_primary_retry(monkeypatch):
    monkeypatch.setenv("AI_FIX_SMART_ROUTING", "0")
    backup = Mock()
    result = run(Mock(side_effect=["bad", edit("x = 1")]), backup)
    assert result.status == "verified" and not backup.called


def test_incomplete_scanner_does_not_spend_a_provider_attempt(monkeypatch):
    checker = Mock(return_value=verification.VerifyResult(False, {
        "syntax": "pass", "finding_removed": "timeout", "no_new_findings": "pass"}))
    monkeypatch.setattr(pipeline, "verify_patch", checker)
    backup = Mock()
    result = run(Mock(return_value=edit("x = 1")), backup)
    assert result.diff and result.status == "unverified" and checker.call_count == 2
    backup.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("paused", [True, False])
async def test_web_provider_handoff_and_credentials(monkeypatch, paused):
    monkeypatch.setenv("AI_FIX_COORDINATED", "0")
    monkeypatch.setenv("AI_FIX_MIN_CALL_INTERVAL_S", "0")
    monkeypatch.setattr(routes, "get_rotation_manager", lambda: None)
    monkeypatch.setattr(routes, "_limiter", pipeline.CallLimiter())
    primary = routes.GEMINI_BASE_URL
    if paused:
        provider_health.health.call(primary, lambda: Mock(status_code=429), lambda _: 60)
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs["headers"]["Authorization"]))
        content = edit("x = 0  # ineffective") if url.startswith(primary) else edit("x = 1")
        return Mock(status_code=200, json=lambda: {"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(routes.requests, "post", post)
    monkeypatch.setattr(routes, "load_source", Mock(return_value=""))
    finding = dict(file_path="sample.py", start_line=1, end_line=1, commit_sha="a"*40,
                   rule_id="sample", scanner="CustomRules")
    settings = dict(base_url=primary, models=["main"], single_api_key="fixture-main", fallback_model=None)
    with deadline.interactive(web=True):
        response = await routes._generate(SimpleNamespace(repo_owner="owner", repo_name="repo"),
            SimpleNamespace(cookies={}), ("user", finding, settings, "x = 0\n"), "key", None)
    assert response.diff and response.status == "unverified"
    expected = [] if paused else [(primary + "/chat/completions", "Bearer fixture-main")]
    assert calls == expected + [(routes.GROQ_BASE_URL + "/chat/completions", "Bearer fixture-1")]
    assert response.attempt_history[-1]["role"] == "backup"
    assert response.attempt_history[-1]["provider"] == "Groq"
    assert response.attempt_history[-1]["route_reason"] == ("cooldown" if paused else "verification")
    assert "fixture-" not in str(response)


def test_reviewed_provider_pair(monkeypatch, tmp_path):
    path = tmp_path / "pair.json"
    monkeypatch.setenv("AI_FIX_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_REVIEWED_REPORT", str(path))
    def row(model, seconds, cost):
        return dict(model=model, cases={str(i):dict(outcome="correct", seconds=seconds,
                    responded=True, applicable=True, cost=cost) for i in range(30)})
    rows = {"main":row("a", 3, 0.1), "backup":row("b", 2, 0.1)}
    data = dict(mode="paired", approved=True, independent=True, suite="frozen",
                versions=routing.telemetry.versions(False), routes={"python":{"CWE-20":rows}})
    def prefer(issue="CWE-20"):
        path.write_text(json.dumps(data))
        return routing.prefer_backup("main","a","backup","b","python",issue,False)
    assert prefer() and not prefer("CWE-22")
    rows["backup"]["cases"]["0"]["cost"] = 1
    assert not prefer()
    rows["backup"] = row("b", 4, 0.01)
    assert prefer()
    for field, value in [("outcome","false_approval"), ("applicable",False),
                         ("responded",False), ("cost",-1), ("seconds",0)]:
        rows["backup"] = row("b", 1, 0.01)
        rows["backup"]["cases"]["0"][field] = value
        assert not prefer()
    rows["backup"] = row("unlisted", 1, 0)
    assert not prefer()
    rows["backup"] = row("b", 1, 0)
    rows["backup"]["cases"].pop("0")
    assert not prefer()
    rows["backup"] = row("b", 1, 0)
    data["independent"] = False
    assert not prefer()


@pytest.mark.asyncio
async def test_ranked_provider_retains_credential_and_fallback(monkeypatch):
    monkeypatch.setattr(routes, "get_rotation_manager", lambda: None)
    monkeypatch.setattr(routes, "_limiter", pipeline.CallLimiter())
    monkeypatch.setenv("AI_FIX_MIN_CALL_INTERVAL_S", "0")
    monkeypatch.setattr(routing, "prefer_backup", lambda *args: True)
    calls = []
    def post(url, **kwargs):
        calls.append((url, kwargs["headers"]["Authorization"]))
        content = "bad" if len(calls) == 1 else edit("x = 1")
        return Mock(status_code=200, json=lambda: {"choices":[{"message":{"content":content}}]})
    monkeypatch.setattr(routes.requests, "post", post)
    monkeypatch.setattr(routes, "load_source", Mock(return_value=""))
    finding = dict(file_path="sample.py", start_line=1, end_line=1, commit_sha="a"*40,
                   rule_id="sample", scanner="CustomRules")
    settings = dict(base_url=routes.GEMINI_BASE_URL, models=["main"], single_api_key="fixture-main", fallback_model=None)
    with deadline.interactive(web=True):
        response = await routes._generate(SimpleNamespace(repo_owner="owner", repo_name="repo"),
            SimpleNamespace(cookies={}), ("user", finding, settings, "x = 0\n"), "key", None)
    assert response.diff
    assert calls == [(routes.GROQ_BASE_URL + "/chat/completions", "Bearer fixture-1"),
                     (routes.GEMINI_BASE_URL + "/chat/completions", "Bearer fixture-main")]


def test_cooldown_skips_only_unavailable_approved_endpoint(monkeypatch):
    def pick():
        return routes._configured_fallback(routes.GEMINI_BASE_URL)[1]
    assert pick() == routes.GROQ_BASE_URL
    provider_health.health.call(routes.GROQ_BASE_URL, lambda: Mock(status_code=429), lambda _: 60)
    assert pick() == routes.KITANI_BASE_URL
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.GROQ_BASE_URL)
    assert pick() is None
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "0")
    assert pick() is None


def test_paired_behavior_scores(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_FIX_ROUTING", "1")
    path = tmp_path / "scores.json"
    monkeypatch.setenv("AI_FIX_REVIEWED_REPORT", str(path))
    pool = ["fast", "accurate"]
    def row(count, seconds):
        return dict(cases={str(i): dict(outcome="correct" if i < count else "failed", seconds=seconds)
                           for i in range(30)})
    scores = {"fast": row(20, 2), "accurate": row(25, 4)}
    data = dict(mode="paired", approved=True, provider="local", approved_models=pool,
                versions=routing.telemetry.versions(False), suite="v1", languages={"python": scores})
    def pick():
        path.write_text(json.dumps(data))
        return routing.order(pool, "python", "local", False)[0]
    assert pick() == "accurate"
    data["versions"] = {}
    assert pick() == "fast"
    data["versions"] = routing.telemetry.versions(False)
    cases = scores["accurate"]["cases"]
    cases["0"]["outcome"] = "false_approval"
    assert pick() == "fast"
    cases["0"]["outcome"] = "correct"
    cases["other"] = cases.pop("0")
    assert pick() == "fast"


def test_paired_backup_preserves_model_identity(monkeypatch, tmp_path):
    path = tmp_path / "paired.json"
    monkeypatch.setenv("AI_FIX_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_SMART_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_REVIEWED_REPORT", str(path))
    options = {name: ((name + "-model", None), name) for name in ("first", "second")}
    scores = {name: dict(model=name + "-model", cases={
        str(i):dict(seconds=seconds, outcome="correct") for i in range(30)})
        for name, seconds in (("first", 3), ("second", 2))}
    data = dict(mode="paired", approved=True, suite="trial", versions=routing.telemetry.versions(False),
                backups={"python":{"*":scores}})
    def pick():
        path.write_text(json.dumps(data))
        return routing.choose_backup(options, "python", "CWE-20", False)
    assert pick() == "second"
    scores["second"]["model"] = "unlisted"
    assert pick() == "first"


def test_reviewed_evidence_is_scoped_to_language_and_issue(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_FIX_ROUTING", "1")
    report = tmp_path / "review.json"
    monkeypatch.setenv("AI_FIX_REVIEWED_REPORT", str(report))
    scores = {
        "groq": dict(model="openai/gpt-oss-120b", n=40, correct=25, false_approvals=0, seconds_per_correct=12),
        "kitani": dict(model=routes.KITANI_FREE_MODEL, n=40, correct=31, false_approvals=0, seconds_per_correct=9),
    }
    data = dict(approved=True, suite="paired", versions=routing.telemetry.versions(False),
                backups={"python": {"CWE-89": scores}})
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    def pick(language="python"):
        report.write_text(json.dumps(data))
        return routes._configured_fallback(routes.GEMINI_BASE_URL, language, "CWE-89", False)[1]
    assert pick() == routes.KITANI_BASE_URL
    assert pick("javascript") == routes.GROQ_BASE_URL
    scores["kitani"]["false_approvals"] = 1
    assert pick() == routes.GROQ_BASE_URL
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "groq")
    assert pick() == routes.GROQ_BASE_URL

@pytest.mark.parametrize("repairs", [0, 1])
def test_nvidia_timeout_recovery(monkeypatch, repairs):
    import requests
    monkeypatch.setenv("AI_FIX_PROVIDER", "nvidia")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.NVIDIA_BASE_URL)
    session = Mock()
    session.post.side_effect = [requests.Timeout(), SimpleNamespace(
        status_code=200, json=lambda: {"choices":[{"message":{"content":edit("x = 1")}}]})]
    generate = pipeline.make_openai_compatible_generator(single_api_key="test",
        base_url=routes.NVIDIA_BASE_URL, session=session)
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py", models=[routes.NVIDIA_PRIMARY_MODEL],
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
            generate=generate, recover_model_timeout=True, max_repairs=repairs)
    assert session.post.call_count == 1 + repairs
    assert bool(result.diff) == bool(repairs)
    first = session.post.call_args_list[0].kwargs
    assert first["json"]["response_format"] == {"type": "json_object"}
    assert first["json"]["chat_template_kwargs"]["enable_thinking"] is False
    if repairs:
        assert first["timeout"] <= 35
        assert session.post.call_args.kwargs["json"]["chat_template_kwargs"]["enable_thinking"] is False
        assert [e["outcome"] for e in result.attempt_history] == ["timeout", "passed"]


def test_nvidia_correction_keeps_bounded_reasoning(monkeypatch):
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.NVIDIA_BASE_URL)
    session = Mock()
    session.post.return_value = SimpleNamespace(status_code=200,
        json=lambda: {"choices":[{"message":{"content":edit("x = 1")}}]})
    with deadline.interactive(web=True) as budget:
        budget.reserve_attempt()
        budget.reserve_attempt()
        pipeline.chat_completion([], routes.NVIDIA_PRIMARY_MODEL, "test",
                                 base_url=routes.NVIDIA_BASE_URL, session=session)
    payload = session.post.call_args.kwargs["json"]
    assert payload["reasoning_budget"] == 384
    assert payload["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("bad", ["not JSON", '{"edits":[{"search":"absent","replace":"x = 2"}]}'])
def test_nvidia_repair_uses_pinned_lines(monkeypatch, bad):
    monkeypatch.setenv("AI_FIX_PROVIDER", "nvidia")
    generator = Mock(side_effect=[bad, '{"replacement":"return x + 1"}'])
    source = "def number(x):\n    return x + 0\n"
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id":"sample","languages":["python"],"pattern":r"return x \+ 0"}])
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code=source, file_path="sample.py", models=[routes.NVIDIA_PRIMARY_MODEL],
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 2, 2),
            generate=generator, enforce_contract=True, max_repairs=1)
    assert result.candidate == source.replace("+ 0", "+ 1")
    assert '"replacement"' in generator.call_args.args[1][0]["content"]
    assert result.checks["finding_removed"] == "pass"


@pytest.mark.parametrize("reply", ['{"replacement":"x = ("}', '{"replacement":"x = 1","line":2}',
                                   '{"replacement":"x = 0"}', '{"replacement":"x = 0 # unchanged"}'])
def test_nvidia_repair_cannot_bypass_validation(monkeypatch, reply):
    monkeypatch.setenv("AI_FIX_PROVIDER", "nvidia")
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py", models=[routes.NVIDIA_PRIMARY_MODEL],
            finding=verification.FindingRef("CustomRules","sample","sample.py",1,1),
            generate=Mock(side_effect=["invalid",reply]), enforce_contract=True, max_repairs=1)
    assert not result.diff


def test_pinned_retry_requires_visible_unmasked_source():
    from backend.AI_fix.repair import strategies
    ref = verification.FindingRef("CustomRules", "sample", "test.py", 2, 2)
    original = "def f():\n    return 0\n"
    assert strategies.pinned_target(original, "test.py", ref, Mock(clean=lambda _: "hidden")) is None
    target = strategies.pinned_target(original, "test.py", ref, Mock(clean=lambda s: s))
    assert strategies.pinned_edit({"replacement": "return 1"}, target, {1}) is None
    assert strategies.pinned_edit({"replacement": "2 | return 1"}, target, {2}) is None
    three = "def f():\n    if x: return 1\n    return 0"
    target = strategies.pinned_target(three, "test.py", ref, Mock(clean=lambda s: s))
    assert strategies.pinned_edit({"replacement":"    if y: return 1\n    return 0"}, target, {2}) is None
    assert strategies.pinned_target(original, "package.json", ref, Mock()) is None


@pytest.mark.parametrize("failure", ["timeout", "rate_limit", "parse", "apply"])
def test_particle_deepseek_recovery(monkeypatch, failure):
    monkeypatch.setenv("AI_FIX_PROVIDER", "openrouter-particle")
    # Background initialization can populate the live rule cache during a test.
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        {"id":"sample", "languages":["python"], "pattern":"x = 0"}])
    primary = Mock()
    if failure == "timeout":
        primary.side_effect = pipeline.ProviderTimeoutError("fixture")
    elif failure == "rate_limit":
        primary.side_effect = pipeline.ProviderRateLimitError("fixture", retry_after=1)
    else:
        primary.return_value = "bad" if failure == "parse" else edit("x = 1").replace("x = 0", "missing")
    backup = Mock(return_value='{"replacement":"x = 1"}')
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py", models=[pipeline.PARTICLE_FREE_MODEL],
            finding=verification.FindingRef("CustomRules","sample","sample.py",1,1),
            generate=primary, fallback_provider=(routes.APINEX_FREE_MODEL, backup),
            recover_model_timeout=True, enforce_contract=True, max_repairs=1)
    assert result.candidate == "x = 1\n"
    assert '"replacement"' in backup.call_args.args[1][0]["content"]
    assert [e["outcome"] for e in result.attempt_history] == [failure, "passed"], result.check_details
    assert result.checks["finding_removed"] == "pass"


@pytest.mark.parametrize("reply,reason", [
    ('{"replacement":"x = ("}', "verification"),
    ('{"replacement":"x = 0"}', "apply"),
    ('{"replacement":"x = 0  # unchanged"}', "verification"),
    ("bad", "parse"),
])
def test_background_outage_repair(monkeypatch, reply, reason):
    result, backup = outage_job(monkeypatch, reply)
    assert [e["outcome"] for e in result.attempt_history] == ["rate_limit", reason, "passed"]
    assert result.candidate == "x = 1\n"
    assert result.checks["finding_removed"] == "pass"
    assert '"edits"' in backup.call_args.args[1][0]["content"]


def outage_job(monkeypatch, reply, *, background=True, repairs=1, last=None, primary_reply=None):
    monkeypatch.setenv("AI_FIX_PROVIDER", "openrouter-particle")
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        {"id":"sample", "languages":["python"], "pattern":"x = 0"}])
    primary = Mock(side_effect=[primary_reply or pipeline.ProviderRateLimitError("fixture", retry_after=1)])
    backup = Mock(side_effect=[reply, last or edit("x = 1")])
    with deadline.interactive(web=True, background=background):
        result = pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py", models=[pipeline.PARTICLE_FREE_MODEL],
            finding=verification.FindingRef("CustomRules","sample","sample.py",1,1),
            generate=primary, fallback_provider=(routes.APINEX_FREE_MODEL, backup),
            recover_model_timeout=True, enforce_contract=True, max_repairs=repairs)
    primary.assert_called_once()
    return result, backup


DEFER = '{"action":"defer","reason":"private blocker"}'


@pytest.mark.parametrize("first", [DEFER, "invalid response", edit("x = 0  # ineffective")])
def test_source_range_recovery(first):
    model = Mock(side_effect=[first, '{"span":{"start":2,"end":3,"replace":"x = 1\\nreturn x"}}'])
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(
            full_code="def f():\n    x = 0\n    return x\n", file_path="sample.py", models=["backup"],
            finding=verification.FindingRef("CustomRules","sample","sample.py",2,2),
            generate=model, backup_only=True, max_repairs=1)
    assert result.candidate == "def f():\n    x = 1\n    return x\n", (result.attempt_history, result.error)
    assert result.checks["finding_removed"] == "pass"
    assert '"span"' in str(model.call_args.args[1])


def test_range_requires_visible_unmasked_finding():
    from backend.AI_fix.repair import strategies
    ref = verification.FindingRef("Semgrep","sample","sample.py",2,2)
    source = "a = 1\nx = 0\ny = x"
    def convert(first, last, visible, safe=source):
        return strategies.span_edit({"span":{"start":first,"end":last,"replace":"x = 1"}},
                                    source, "sample.py", ref, Mock(clean=lambda s:safe), visible)
    assert convert(1, 2, {1,2})["edits"][0]["search"] == "a = 1\nx = 0"
    for args in [(1,2,{2}), (1,1,{1}), (True,2,{1,2}), (2,4,{2,3,4}),
                 (2,2,{2},"masked"), (2,14,set(range(2,15)))]:
        assert convert(*args) is None


def test_failure_handoff_describes_remaining_finding():
    primary = Mock(return_value=edit("x = 0 # private"))
    backup = Mock(return_value=edit("x = 1"))
    assert run(primary, backup).candidate
    prompt = str(backup.call_args.args[1])
    assert "still matches" in prompt and "private" not in prompt


@pytest.mark.parametrize("first,second", [
    (None, DEFER),
    (DEFER, '{"action":"defer","edits":[{}]}'),
])
def test_background_defer_recovery(monkeypatch, first, second):
    result, backup = outage_job(monkeypatch, second, primary_reply=first)
    assert result.candidate == "x = 1\n" and result.attempts == 3
    prompt = str(backup.call_args.args[1])
    assert '"edits"' in prompt and "private blocker" not in prompt


def test_full_edit_defer_is_terminal(monkeypatch):
    result, backup = outage_job(monkeypatch, DEFER, primary_reply=DEFER)
    assert result.status == "no_fix"
    backup.assert_called_once()


@pytest.mark.parametrize("background,window", [(True, 45), (False, 30)])
def test_external_verification_window(monkeypatch, background, window):
    observed = []
    def check(*args, **kwargs):
        observed.append(deadline.remaining())
        return verification.VerifyResult(True, {
            "syntax":"pass", "finding_removed":"pass", "no_new_findings":"pass"})
    monkeypatch.setattr(pipeline, "verify_patch", check)
    monkeypatch.setenv("AI_FIX_LOCAL_REPAIRS", "0")
    with deadline.interactive(web=True, background=background):
        pipeline.run_fix_pipeline(
            full_code="x = 0\n", file_path="sample.py", models=["main"],
            finding=verification.FindingRef("Semgrep","sample","sample.py",1,1),
            generate=Mock(return_value=edit("x = 1")), verify_external_scanner=True)
    assert len(observed) == 1 and window - 1 < observed[0] <= window


@pytest.mark.parametrize("options", [{"background":False}, {"repairs":0}, {"last":'{"replacement":"x = ("}'}])
def test_outage_repair_limits(monkeypatch, options):
    result, backup = outage_job(monkeypatch, '{"replacement":"x = ("}', **options)
    assert backup.call_count == (2 if "last" in options else 1)
    assert result.status == "no_fix" and not result.candidate


@pytest.mark.parametrize("base,model", [(routes.OPENROUTER_BASE_URL, pipeline.PARTICLE_FREE_MODEL),
                                        (routes.APINEX_BASE_URL, routes.APINEX_FREE_MODEL)])
def test_active_pair_requests_json(monkeypatch, base, model):
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", base)
    session = Mock()
    session.post.return_value = SimpleNamespace(status_code=200,
        json=lambda: {"choices":[{"message":{"content":edit("x = 1")}}]})
    pipeline.chat_completion([], model, "test", base_url=base, session=session)
    payload = session.post.call_args.kwargs["json"]
    assert payload["response_format"] == {"type": "json_object"}
    if base == routes.APINEX_BASE_URL:
        assert payload["thinking"] == {"type":"disabled"}


def test_particle_profile_is_free_and_isolates_credentials(monkeypatch):
    monkeypatch.setenv("AI_FIX_PROVIDER", "openrouter-particle")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.OPENROUTER_BASE_URL)
    monkeypatch.setenv("AI_FIX_API_KEY", "old-gateway")
    monkeypatch.setenv("AI_FIX_API_KEYS", "old-rotation")
    monkeypatch.setenv("NVIDIA_API_KEY", "old-nvidia")
    monkeypatch.setenv("FIX_MODELS", "other")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fixture-openrouter")
    settings = routes.get_settings()
    assert settings["models"] == ["particle-ai/particle-1:free"]
    assert settings["base_url"] == "https://openrouter.ai/api/v1"
    assert settings["single_api_key"] == "fixture-openrouter"
    assert routes.get_rotation_manager() is None
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert not routes.get_settings()["single_api_key"]


def test_nvidia_profile_uses_only_its_own_credentials(monkeypatch):
    base = "https://integrate.api.nvidia.com/v1"
    monkeypatch.setenv("AI_FIX_PROVIDER", "nvidia")
    monkeypatch.setenv("NVIDIA_BASE_URL", base)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", base)
    monkeypatch.setenv("AI_FIX_API_KEYS", "unrelated")
    monkeypatch.setenv("AI_FIX_API_KEY", "legacy")
    monkeypatch.setenv("FIX_MODELS", "other")
    monkeypatch.setenv("NVIDIA_API_KEY", "fixture-nvidia")
    settings = routes.get_settings()
    assert settings["base_url"] == base
    assert settings["models"] == ["nvidia/nemotron-3.5-lightning-30b-a3b"]
    assert settings["single_api_key"] == "fixture-nvidia"
    assert routes.get_rotation_manager() is None
    assert routes.PROVIDER_LABELS[base] == "NVIDIA"
    monkeypatch.delenv("NVIDIA_API_KEY")
    assert not routes.get_settings()["single_api_key"]
    monkeypatch.setenv("NVIDIA_API_KEY", "fixture-nvidia")
    monkeypatch.setenv("NVIDIA_BASE_URL", "https://example.invalid/v1")
    assert not routes.get_settings()["single_api_key"]


@pytest.mark.asyncio
async def test_inferway_guest_trial_is_isolated(monkeypatch):
    from backend.AI_fix import privacy
    base = "https://api.inferway.ai/v1"
    model = "qwen/qwen4-35b-a3b-uncensored"
    monkeypatch.setenv("AI_FIX_PROVIDER", "inferway-guest")
    monkeypatch.setenv("AI_FIX_API_KEY", "dummy-gateway")
    monkeypatch.setenv("INFERWAY_API_KEY", "dummy-inferway")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", base + "," + routes.GROQ_BASE_URL)
    settings = routes.get_settings()
    assert settings["models"] == [model] and settings["base_url"] == base
    assert settings["single_api_key"] is None
    assert routes.get_rotation_manager() is None
    assert routes._configured_fallback(base) == (None, None)
    status = await routes.api_key_status()
    assert status["configured"] and status["mode"] == "guest"
    session = Mock()
    session.post.return_value.status_code = 200
    session.post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
    generate = pipeline.make_openai_compatible_generator(base_url=base, session=session)
    assert generate(model, [{"role": "user", "content": "sample"}]) == "ok"
    args, kwargs = session.post.call_args
    assert args == (base + "/chat/completions",)
    assert "Authorization" not in kwargs["headers"]
    assert kwargs["json"]["reasoning_effort"] == "none"
    assert kwargs["allow_redirects"] is False
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.GROQ_BASE_URL)
    with pytest.raises(privacy.ProtectionError):
        generate(model, [])
    assert session.post.call_count == 1
    monkeypatch.setenv("AI_FIX_PROVIDER", "gemini")
    assert routes.get_settings()["models"] == [routes.GEMINI_PRIMARY_MODEL]
    assert routes._configured_fallback(routes.GEMINI_BASE_URL)[1] == routes.GROQ_BASE_URL
