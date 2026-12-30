import json
from types import SimpleNamespace

import httpx
import pytest

from backend.AI_fix import provider_health, pipeline
from backend.AI_fix.evaluation import provider_trial as trial


def test_same_controls_with_separate_credentials():
    endpoints = [pipeline.GROQ_BASE_URL, trial.GUEST, trial.OPENROUTER, pipeline.APINEX_BASE_URL]
    env = dict(GROQ_API_KEY="groq-test", GROQ_MODEL="openai/gpt-oss-120b",
               INFERWAY_BASE_URL=trial.GUEST, INFERWAY_API_KEY="never-send",
               OPENROUTER_API_KEY="router-test", APINEX_API_KEY="apinex-test",
               AI_FIX_ALLOWED_BASE_URLS=",".join(endpoints), AI_FIX_PROVIDER="openrouter-particle",
               AI_FIX_FALLBACK_REVIEWED="1", AI_FIX_FALLBACK_PROVIDER="apinex")
    seen = []

    def respond(req):
        i = len(seen) // 4
        assert str(req.url) == endpoints[i] + "/chat/completions"
        assert req.headers.get("authorization") == ["Bearer groq-test", None, "Bearer router-test",
                                                    "Bearer apinex-test"][i]
        seen.append(json.loads(req.content)["messages"])
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"edits":[]}'}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        for name in ("GROQ", "INFERWAY", "PARTICLE", "APINEX"):
            report = trial.run(name, env, client, live=True, compare=True)
            assert report["approved"] is False and report["metrics"]["attempted"] == 4
            assert report["metrics"]["applicable"] == 0 and report["metrics"]["reported_cost"] is None
        assert seen[:4] == seen[4:8] == seen[8:12] == seen[12:16]
        env["AI_FIX_ALLOWED_BASE_URLS"] = ""
        for name in ("GROQ", "INFERWAY"):
            assert trial.run(name, env, client, live=True, compare=True)["status"] == "configuration"


@pytest.mark.parametrize("status", [401, 402, 403, 404, 410])
def test_repeated_unusable_model_is_skipped_then_probed(monkeypatch, status):
    now = [100]
    monkeypatch.setattr(provider_health, "time", SimpleNamespace(monotonic=lambda: now[0]))
    health = provider_health.ProviderHealth()
    def call(code):
        health.call("base", lambda: SimpleNamespace(status_code=code), lambda _: None, model="a")
    call(status)
    assert health.available("base", "a")
    call(status)
    assert not health.available("base", "a") and health.available("base", "b")
    with pytest.raises(provider_health.Paused):
        call(200)
    now[0] += 31
    call(200)
    assert health.available("base", "a")


def test_stale_limit_does_not_release_active_recovery_probe(monkeypatch):
    now = [100]
    monkeypatch.setattr(provider_health, "time", SimpleNamespace(monotonic=lambda: now[0]))
    health = provider_health.ProviderHealth()
    old = health._enter("base")
    health.call("base", lambda: SimpleNamespace(status_code=429), lambda _: 1)
    now[0] += 31
    def probe():
        health._finish("base", old, False, 1)
        now[0] += 2
        assert not health.available("base")
        return SimpleNamespace(status_code=200)
    health.call("base", probe, lambda _: 0)
    assert health.available("base")

