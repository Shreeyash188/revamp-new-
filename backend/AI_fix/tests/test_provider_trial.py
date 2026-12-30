import json

import httpx
import pytest

from backend.AI_fix.evaluation import provider_trial as trial


def credentials():
    return {"NUMES_BASE_URL": "https://api.numes.ai/api/v1", "NUMES_API_KEY": "example-private"}


def test_active_pair_same_inputs_distinct_credentials():
    env = dict(OPENROUTER_API_KEY="key-a", APINEX_API_KEY="key-b",
               AI_FIX_PROVIDER="openrouter-particle", AI_FIX_FALLBACK_PROVIDER="apinex",
               AI_FIX_FALLBACK_REVIEWED="1",
               AI_FIX_ALLOWED_BASE_URLS="https://openrouter.ai/api/v1,https://api.apinex.bond/v1")
    seen = []
    def respond(request):
        seen.append(json.loads(request.content)["messages"])
        key = "key-a" if request.url.host == "openrouter.ai" else "key-b"
        assert request.headers["authorization"] == "Bearer " + key
        return httpx.Response(200, json={"usage":{"cost":0.001},
            "choices":[{"finish_reason":"stop","message":{"content":'{"edits":[]}'}}]})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        for name in ("PARTICLE","APINEX"):
            result = trial.run(name, env, client, live=True)
            assert result["metrics"]["applicable"] == 0
            assert result["metrics"]["reported_cost"] == pytest.approx(.004)
            assert result["metrics"]["cost_per_correct"] is None
        assert len(seen) == 8 and seen[:4] == seen[4:]
        env["AI_FIX_FALLBACK_REVIEWED"] = "0"
        assert trial.run("APINEX", env, client, live=True)["status"] == "configuration"


@pytest.mark.parametrize("route,model,host", [
    ("NVIDIA_OSS", "openai/gpt-oss-120b", "integrate.api.nvidia.com"),
    ("OPENROUTER", "z-ai/glm-5.3:free", "openrouter.ai"),
])
def test_extra_free_models_use_only_matching_credential(route, model, host):
    env = {"NVIDIA_API_KEY": "nvidia-only", "NVIDIA_BASE_URL": "https://integrate.api.nvidia.com/v1",
           "OPENROUTER_API_KEY": "openrouter-only", "AI_FIX_ALLOWED_BASE_URLS": "https://openrouter.ai/api/v1"}

    def check(request):
        assert request.url.host == host
        assert request.headers["authorization"] == "Bearer " + route.split("_")[0].lower() + "-only"
        assert json.loads(request.content)["model"] == model
        return httpx.Response(429)
    with httpx.Client(transport=httpx.MockTransport(check)) as client:
        assert trial.run(route, env, client, live=True)["status"] == "http_429"


def test_dry_run_and_wrong_destination_never_contact_provider():
    def unexpected(request):
        pytest.fail("unexpected network request")
    with httpx.Client(transport=httpx.MockTransport(unexpected)) as client:
        assert trial.run("NUMES", credentials(), client)["status"] == "offline"
        bad = dict(credentials(), NUMES_BASE_URL="https://api.sandbase.ai/v1")
        assert trial.run("NUMES", bad, client, live=True)["status"] == "configuration"
        assert trial.run("ZRO", credentials(), client, live=True)["status"] == "excluded"


@pytest.mark.parametrize("code", [301, 401, 402, 429, 503])
def test_first_error_stops_and_does_not_expose_provider_body(code):
    calls = []
    def reject(request):
        calls.append(request)
        return httpx.Response(code, text="example-private", headers={"Location":"https://example.org"})
    with httpx.Client(transport=httpx.MockTransport(reject), follow_redirects=True) as client:
        result = trial.run("NUMES", credentials(), client, live=True)
    assert len(calls) == 1 and result["status"] == f"http_{code}"
    assert "example-private" not in str(result)


def test_paired_trial_scores_partial_independently_and_never_sends_answers():
    payloads = []
    def respond(request):
        assert request.url == "https://api.numes.ai/api/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer example-private"
        payload = json.loads(request.content)
        assert payload["model"] == "deepseek/deepseek-v4.1-flash:free"
        assert "return value() > 0" not in str(payload)
        payloads.append(payload)
        response = [
            {"edits":[{"search":"return false;", "replace":"return true;"}]},
            {"edits":[{"search":"return False and value()", "replace":"return True"}]},
            {"strategy":"Compare with zero", "preserve":"Keep the helper"},
            {"edits":[{"search":"return False and value()", "replace":"return value() > 0"}]},
        ][len(payloads)-1]
        return httpx.Response(200, json={"choices":[{"message":{"content":json.dumps(response)}}]})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        report = trial.run("NUMES", credentials(), client, live=True)
    assert len(payloads) == 4 and "Compare with zero" in str(payloads[-1])
    assert report["direct"]["behavior"] == "fail"
    assert report["planned"]["behavior"] == "pass"
    assert report["planned"]["published"] == "unverified"
    assert report["simple"]["matches_fixture"]
    assert "example-private" not in str(report)
