"""Phase 1. Scripted provider and GitHub responses only."""
import asyncio
import base64
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import requests
from fastapi import HTTPException

from backend.AI_fix import deadline, pipeline, provider_health, routes, verification
from backend.AI_fix.cache import results


EDIT = '{"edits":[{"search":"return a","replace":"return b"}]}'


@pytest.mark.parametrize("reply", [
    EDIT, EDIT[:-1] + ",}", EDIT[:-2] + ",]}", "\ufeff" + EDIT, "```JSON\n" + EDIT + "\n```",
])
def test_recovery_preserves_edits(reply):
    assert pipeline._extract_json_object(reply) == json.loads(EDIT)


@pytest.mark.parametrize("reply", [
    EDIT + EDIT, '{"a":1,"a":2,}', EDIT[:-2], EDIT + "notes", EDIT[:-2] + ",],}",
    '{"edits":[,]}', '{"edits":[NaN,]}', '{"edits":[{"a":1,"a":2},]}',
])
def test_never_infer_or_merge(reply):
    assert pipeline._extract_json_object(reply) is None


def test_recovery_preserves_code_strings():
    reply = json.dumps({"replacement": 'return ",} ,] \\""'})
    assert pipeline._extract_json_object(reply[:-1] + ",}") == json.loads(reply)


def test_recovered_response_still_requires_verification(monkeypatch):
    generate = Mock(return_value=EDIT[:-1] + ",}")
    check = Mock(return_value=verification.VerifyResult(False, {"syntax": "fail"}, {"syntax": "bad"}))
    monkeypatch.setattr(pipeline, "verify_patch", check)
    result = pipeline.run_fix_pipeline(full_code="def f(a,b):\n    return a\n", file_path="x.py",
        finding={"rule_id": "sample", "start_line": 2, "end_line": 2},
        generate=generate, models=["m"], max_repairs=0)
    check.assert_called_once()
    generate.assert_called_once()
    assert not result.diff and result.attempt_history[0]["outcome"] == "verification"


@pytest.mark.parametrize("source,reason", [
    ("return x\n", "target_not_found"), ("return a\nreturn a\n", "conflict"),
])
def test_recovery_does_not_guess_targets(source, reason):
    result = pipeline.run_fix_pipeline(full_code=source, file_path="x.py",
        finding={"rule_id": "sample", "start_line": 1, "end_line": 1},
        generate=Mock(return_value=EDIT), models=["m"], max_repairs=1)
    assert result.status == "no_fix" and not result.diff
    assert result.attempt_history[0]["reason"] == reason
    assert result.attempt_history[-1]["repair"] == "exhausted"


@pytest.mark.parametrize("failure", [requests.Timeout(), Mock(status_code=408)])
def test_model_timeout_probe(monkeypatch, failure):
    clock = Mock(return_value=100)
    monkeypatch.setattr(provider_health, "time", SimpleNamespace(monotonic=clock))
    health = provider_health.ProviderHealth()
    send = Mock(side_effect=[failure, failure, Mock(status_code=200), Mock(status_code=200)])
    for _ in range(2):
        try:
            health.call("host", send, None, model="slow")
        except requests.Timeout:
            pass
    assert not health.available("host", "slow")
    with pytest.raises(provider_health.Paused):
        health.call("host", send, None, model="slow")
    health.call("host", send, None, model="fast")
    assert not health.available("host", "slow")
    clock.return_value += 31
    health.call("host", send, None, model="slow")
    assert health.available("host", "slow") and send.call_count == 4


def test_local_expiry_and_malformed_cooldown():
    health = provider_health.ProviderHealth(threshold=1)
    with pytest.raises(deadline.Expired):
        health.call("host", Mock(side_effect=deadline.Expired()), None, model="slow")
    assert health.available("host", "slow")
    assert pipeline._retry_after_seconds(Mock(headers={"Retry-After": "inf"})) is None


def test_stalled_call_counts_only_for_its_model():
    health = provider_health.ProviderHealth(threshold=1)
    with pytest.raises(deadline.RunningTimeout):
        health.call("host", Mock(side_effect=deadline.RunningTimeout()), None, model="slow")
    assert not health.available("host", "slow") and health.available("host", "sibling")


def test_source_path_must_match(monkeypatch):
    data = dict(type="file", path="other.py", encoding="base64", content="eA==")
    monkeypatch.setattr(routes.requests, "get", Mock(return_value=Mock(status_code=200, json=lambda: data)))
    with pytest.raises(HTTPException) as error:
        routes.load_source("o", "r", "x.py", "a"*40, "fixture")
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_failure_is_shared_only_while_running():
    async def fail():
        await asyncio.sleep(0)
        raise HTTPException(503, "unavailable")
    generate = AsyncMock(side_effect=fail)
    responses = await asyncio.gather(*(results.share_generation("x", generate) for _ in range(3)),
                                     return_exceptions=True)
    assert all(r.status_code == 503 for r in responses)
    assert generate.await_count == 1 and not results._pending
    assert await results.share_generation("x", AsyncMock(return_value="retry")) == "retry"


@pytest.mark.parametrize("raw,wrong,status", [(b"x\r\n", False, 200), (b"x", True, 409), (b"\xff", False, 415)])
def test_blob_integrity(monkeypatch, raw, wrong, status):
    sha = hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()
    data = dict(type="file", encoding="base64", content=base64.b64encode(raw).decode(),
                sha="0"*40 if wrong else sha)
    monkeypatch.setattr(routes.requests, "get", Mock(return_value=Mock(status_code=200, json=lambda: data)))
    def read():
        return routes.load_source("o", "r", "x.py", "a"*40, "fixture")
    if status == 200:
        assert read().encode() == raw
    else:
        with pytest.raises(HTTPException) as error:
            read()
        assert error.value.status_code == status


@pytest.mark.asyncio
async def test_authorized_overlap_only(monkeypatch):
    monkeypatch.delenv("AI_FIX_CACHE", raising=False)
    gate = asyncio.Event()
    async def work(*args):
        await gate.wait()
        return routes.AIFixResponse(status="unverified")
    generate = AsyncMock(side_effect=work)
    monkeypatch.setattr(routes, "_generate", generate)
    payload = SimpleNamespace(scan_id="s", repo_owner="o", repo_name="r", finding_id="f")
    def submit(owner="u", retry="0"):
        return asyncio.create_task(routes._prepared_fix(payload, SimpleNamespace(query_params={"regenerate":retry}),
            (owner, {"commit_sha":"a"*40}, {"models":["m"]}, "source")))
    first, second, cancelled, other, retry = submit(), submit(), submit(), submit("v"), submit(retry="1")
    await asyncio.sleep(0)
    cancelled.cancel()
    gate.set()
    a, b, _, _ = await asyncio.gather(first, second, other, retry)
    assert a == b and a is not b and generate.await_count == 3
    await submit()
    assert generate.await_count == 4 and not results._pending


@pytest.mark.asyncio
async def test_cancelled_owner_releases_slot():
    first = asyncio.create_task(results.share_generation("key", asyncio.Event().wait))
    next_call = AsyncMock(return_value="new")
    second = asyncio.create_task(results.share_generation("key", next_call))
    await asyncio.sleep(0)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    assert await second == "new" and not results._pending
