"""Deterministic interactive budget checks. No provider or external scanner required."""
import asyncio
import json
import logging
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from fastapi import HTTPException

from backend.AI_fix import deadline, pipeline, provider_health, routes, telemetry, verification
from backend.AI_fix.ratelimit import CallLimiter

BASE = "https://trial.invalid/v1"
EDIT = json.dumps({"edits": [{"search": "value = False", "replace": "value = True"}]})


def reply(status=200, content=EDIT, headers=None):
    return Mock(status_code=status, headers=headers or {}, text="", json=lambda: {
        "choices": [{"message": {"content": content}}],
    })


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(provider_health, "health", provider_health.ProviderHealth())
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", BASE)
    monkeypatch.setenv("AI_FIX_MIN_CALL_INTERVAL_S", "0")
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "sample", "languages": ["python"], "pattern": "value = False"},
    ])


def run(client, limiter=None):
    generate = pipeline.make_openai_compatible_generator(
        session=client, single_api_key="fixture", base_url=BASE,
    )
    with deadline.interactive():
        return pipeline.run_fix_pipeline(
            full_code="value = False\n", file_path="sample.py", max_repairs=4,
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
            generate=generate, models=["one", "two"], limiter=limiter,
        )


@pytest.mark.parametrize("failure", [reply(503), requests.ConnectionError()])
def test_repeated_outage_pauses_then_recovers(monkeypatch, failure):
    clock = SimpleNamespace(monotonic=Mock(return_value=100))
    monkeypatch.setattr(provider_health, "time", clock)
    client = Mock()
    client.post.side_effect = [failure, failure, reply(), reply()]
    for _ in range(3):
        assert run(client).status == "no_fix"
    assert client.post.call_count == 2
    clock.monotonic.return_value = 131
    assert run(client).status == run(client).status == "verified"
    assert client.post.call_count == 4


def test_single_recovery_probe(monkeypatch):
    clock = SimpleNamespace(monotonic=Mock(return_value=1))
    monkeypatch.setattr(provider_health, "time", clock)
    health = provider_health.ProviderHealth(threshold=1)
    health.call(BASE, lambda: reply(503), lambda _: None)
    clock.monotonic.return_value = 32

    def probe():
        with pytest.raises(provider_health.Paused):
            health.call(BASE, lambda: reply(), lambda _: None)
        assert health.call("other", lambda: reply(), lambda _: None).status_code == 200
        return reply()

    health.call(BASE, probe, lambda _: None)


def test_rate_limit_no_sleep_and_telemetry(monkeypatch, caplog):
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    caplog.set_level(logging.INFO, logger=telemetry.__name__)
    client = Mock()
    # Token field negotiation is a real HTTP retry within a single logical attempt.
    client.post.side_effect = [Mock(status_code=400, json=lambda: {"message": "max_tokens unsupported"}),
                               reply(429, headers={"Retry-After": "120"})]
    with telemetry.request_report():
        assert run(client).status == "no_fix"
    assert run(client).status == "no_fix"
    assert client.post.call_count == 2
    report = json.loads(next(r.args[0] for r in caplog.records if r.name == telemetry.__name__))
    assert (report["logical_attempts"], report["http_calls"], report["cooldowns"]) == (1, 2, 1)
    assert report["attempts"][0]["failure"] == "rate_limit"


def test_transport_retry_consumes_quota():
    client = Mock()
    client.post.return_value = Mock(status_code=400, json=lambda: {"message": "max_tokens unsupported"})
    assert run(client, CallLimiter(per_finding_max=1)).status == "rate_limited"
    client.post.assert_called_once()


def test_bad_candidate_does_not_pause_provider():
    client = Mock()
    client.post.side_effect = [reply(content="bad") for _ in range(4)] + [reply()]
    assert run(client).attempts == run(client).attempts == 2
    assert run(client).status == "verified"
    assert client.post.call_count == 5


def test_late_provider_response_cannot_start_retry(monkeypatch):
    monkeypatch.setattr(deadline, "GENERATION", 0.08)
    monkeypatch.setattr(deadline, "BORROW", 0)
    release = Event()
    client = Mock()

    def stall(*args, **kwargs):
        release.wait(2)
        return reply()

    client.post.side_effect = stall
    started = time.monotonic()
    try:
        assert run(client).status == "no_fix"
        assert time.monotonic() - started < 1
        client.post.assert_called_once()
        assert 0 < client.post.call_args.kwargs["timeout"] <= 0.080001
    finally:
        release.set()


def test_partial_evidence_keeps_completed_checks(monkeypatch):
    monkeypatch.setattr(deadline, "VERIFY", 0.15)
    release = Event()
    monkeypatch.setattr(verification, "check_finding_removed",
                        lambda *a, **kw: release.wait(2) or verification.Check("finding_removed"))
    client = Mock()
    client.post.return_value = reply()
    try:
        result = run(client)
        assert result.status == "unverified" and result.diff
        assert result.checks == {"syntax": "pass", "finding_removed": "timeout", "no_new_findings": "pass"}
        assert not routes._to_response(result).verification_complete
        client.post.assert_called_once()
    finally:
        release.set()


def test_no_generation_without_verification_reserve(monkeypatch):
    monkeypatch.setattr(deadline, "TOTAL", deadline.VERIFY + deadline.OVERHEAD)
    client = Mock()
    assert run(client).attempts == 0
    client.post.assert_not_called()


def test_setup_timeout(monkeypatch):
    monkeypatch.setattr(deadline, "SETUP", 0.03)
    monkeypatch.setattr(routes, "_prepare", lambda *_: asyncio.sleep(2))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.fix_vulnerability_with_ai(None, None))
    assert exc.value.status_code == 504


def test_unreviewed_fallback_disabled(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture")
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "groq")
    monkeypatch.delenv("AI_FIX_FALLBACK_REVIEWED", raising=False)
    assert routes._groq_fallback(BASE) is None


@pytest.mark.parametrize("durations,old_time,new_time,old_ok,new_ok", [
    ([12], 12, 12, True, True),
    ([34], 34, 34, True, True),
    ([40], 40, 35, True, False),
    ([8, 18], 26, 26, True, True),
    ([10, 38], 48, 45, True, False),
    ([120], 120, 35, False, False),
    ([180], 120, 35, False, False),
])
def test_virtual_latency_comparison(monkeypatch, durations, old_time, new_time, old_ok, new_ok):
    """Compare one configured model, one repair and the previous 120s client timeout."""
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(deadline, "time", clock)

    def trial(interactive):
        clock.now = 0
        pending = list(durations)

        def post(*args, timeout, **kwargs):
            delay = pending.pop(0)
            clock.now += min(delay, timeout)
            if delay >= timeout:
                raise requests.Timeout()
            return reply(content="bad" if pending else EDIT)

        client = Mock()
        client.post.side_effect = post
        if interactive:
            result = run(client)
        else:
            result = pipeline.run_fix_pipeline(
                full_code="value = False\n", file_path="sample.py", max_repairs=1,
                finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
                generate=pipeline.make_openai_compatible_generator(session=client, single_api_key="fixture",
                                                                   base_url=BASE, timeout=120),
                models=["one"],
            )
        return clock.now, result.status == "verified"

    assert trial(False) == (old_time, old_ok)
    monkeypatch.setattr(deadline, "BORROW", 0)
    assert trial(True) == (new_time, new_ok)
    monkeypatch.setattr(deadline, "BORROW", 10)
    expected = (45, False) if durations[0] >= 120 else (old_time, old_ok)
    assert trial(True) == expected


def test_shared_generation_pool(monkeypatch):
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(deadline, "time", clock)
    with deadline.interactive() as budget:
        budget.reserve_attempt()
        with deadline.generation():
            assert deadline.remaining() == 45
            clock.now += 40
        budget.reserve_attempt()
        with deadline.generation():
            assert deadline.remaining() == 30
        with pytest.raises(deadline.Expired):
            budget.reserve_attempt()


def test_retry_after_date_and_503_cooldown(monkeypatch):
    from email.utils import formatdate

    now = time.time()
    response = reply(503, headers={"Retry-After": formatdate(now + 90, usegmt=True)})
    assert 88 <= pipeline._retry_after_seconds(response) <= 91
    client = Mock()
    client.post.return_value = response
    assert run(client).status == run(client).status == "no_fix"
    client.post.assert_called_once()


def test_overall_timeout_even_if_setup_has_time(monkeypatch):
    monkeypatch.setattr(deadline, "TOTAL", 0.03)
    monkeypatch.setattr(routes, "_fix", lambda *_: asyncio.sleep(2))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.fix_vulnerability_with_ai(None, None))
    assert exc.value.status_code == 504


@pytest.mark.parametrize("transport", ["stage", "socket"])
def test_slow_first_model_uses_spare_budget_for_different_model(monkeypatch, transport):
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(deadline, "time", clock)
    client = Mock()
    calls = []

    def post(*args, timeout, json, **kwargs):
        calls.append((json["model"], timeout))
        if len(calls) == 1:
            clock.now += timeout
            if transport == "socket":
                raise requests.Timeout()
            return reply()  # arrived after the first stage expired
        clock.now += 32
        return reply()

    client.post.side_effect = post
    with deadline.interactive():
        result = pipeline.run_fix_pipeline(
            full_code="value = False\n", file_path="sample.py", models=["one", "one", "two"],
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
            generate=pipeline.make_openai_compatible_generator(session=client, single_api_key="fixture",
                                                               base_url=BASE, timeout=45),
            recover_model_timeout=True)
    assert calls == [("one", 40), ("two", 40)]
    assert result.status == "verified" and result.model_used == "two" and result.diff


def test_external_scanner_gets_time_for_both_passes(monkeypatch):
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(deadline, "time", clock)

    def verify(*args, **kwargs):
        assert deadline.remaining() >= 25
        clock.now += 24
        deadline.remaining()
        return verification.VerifyResult(True, {"syntax": "pass", "finding_removed": "pass",
                                                "no_new_findings": "pass"})

    monkeypatch.setattr(pipeline, "verify_patch", verify)
    with deadline.interactive():
        result = pipeline.run_fix_pipeline(
            full_code="value = False\n", file_path="sample.py", models=["one"],
            finding=verification.FindingRef("Semgrep", "sample", "sample.py", 1, 1),
            generate=Mock(return_value=EDIT), verify_external_scanner=True)
    assert result.status == "verified"



def test_timeout_retry_keeps_original_target_in_smaller_prompt():
    source = "def configure():\n    value = False\n" + "".join(
        f"    setting_{i} = {i}  # optional configuration context\n" for i in range(100)
    ) + "    return value\n"
    generate = Mock(side_effect=[pipeline.ProviderTimeoutError("timeout"), EDIT])
    with deadline.interactive():
        result = pipeline.run_fix_pipeline(full_code=source, file_path="sample.py",
            finding=verification.FindingRef("CustomRules", "sample", "sample.py", 2, 2),
            generate=generate, models=["first", "second"], recover_model_timeout=True)
    assert result.status == "verified"
    first, second = [call.args[1][-1]["content"] for call in generate.call_args_list]
    assert len(second) < len(first)
    assert "def configure():" in second and "value = False" in second



def test_web_deadline_is_shared_with_queued_worker(monkeypatch):
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(deadline, "time", clock)
    with deadline.interactive(web=True) as submission:
        assert deadline.remaining() == 90
        clock.now += 7
    with deadline.interactive(web=True, end=submission.end):
        assert deadline.remaining() == 83


def test_web_profile_reserves_alternate_time_after_setup(monkeypatch):
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(deadline, "time", clock)
    with deadline.interactive(web=True) as budget:
        clock.now += 7
        budget.reserve_attempt()
        with deadline.generation(multiple_models=True):
            assert deadline.remaining() == 30
            clock.now += 29
        budget.reserve_attempt()
        with deadline.generation(multiple_models=True):
            assert deadline.remaining() == 31



def test_slow_model_does_not_pause_other_models():
    health = provider_health.ProviderHealth(threshold=1)
    with pytest.raises(requests.Timeout):
        health.call(BASE, Mock(side_effect=requests.Timeout()), lambda _: None)
    assert health.call(BASE, lambda: reply(), lambda _: None).status_code == 200


def test_application_deadline_does_not_pause_other_models():
    health = provider_health.ProviderHealth(threshold=1)
    with pytest.raises(deadline.Expired):
        health.call(BASE, Mock(side_effect=deadline.Expired()), lambda _: None)
    assert health.call(BASE, lambda: reply(), lambda _: None).status_code == 200


def test_simple_generation_finishes_a_useful_42_second_edit(monkeypatch):
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(deadline, "time", clock)

    def trial(mode):
        clock.now = 0
        monkeypatch.setenv("AI_FIX_GENERATION_MODE", mode)
        def generate(model, messages):
            seconds = min(42, deadline.remaining())
            clock.now += seconds
            deadline.remaining()
            assert "value = False" in messages[-1]["content"]
            return EDIT

        with deadline.interactive(web=True):
            return pipeline.run_fix_pipeline(
                full_code="value = False\n", file_path="sample.py", models=["one", "two"],
                finding=verification.FindingRef("CustomRules", "sample", "sample.py", 1, 1),
                generate=generate, recover_model_timeout=True)
    assert trial("balanced").status == "no_fix"
    result = trial("simple")
    assert result.status == "verified" and result.attempts == 1 and clock.now == 42
