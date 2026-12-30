import json
from unittest.mock import Mock

import pytest
import requests

from backend.AI_fix import pipeline, routes
from backend.AI_fix.ratelimit import CallLimiter


EDIT = json.dumps({"edits": [{"search": "greeting = 'Hello'", "replace": "greeting = 'Hello!'"}]})


@pytest.fixture(autouse=True)
def greeting_rule(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.AI_fix.failure_log.PATH", tmp_path / "failures.jsonl")
    monkeypatch.setattr("backend.AI_fix.verification._CUSTOM_RULES", [
        {"id": "greeting", "languages": ["python"], "pattern": "greeting = 'Hello'"},
    ])


def run(primary, backup, limiter=None):
    return pipeline.run_fix_pipeline(
        full_code="greeting = 'Hello'\n",
        file_path="sample.py",
        finding={"scanner": "CustomRules", "rule_id": "greeting", "start_line": 1, "end_line": 1},
        generate=primary,
        models=["first", "same-host"],
        fallback_provider=("independent", backup),
        max_repairs=0,
        limiter=limiter,
    )


@pytest.mark.parametrize("failure", [522, 503, 401, 429, 402, "timeout"])
def test_provider_failure_skips_same_host_and_verifies_backup(monkeypatch, failure):
    monkeypatch.setattr(pipeline, "_pace_provider_calls", lambda: None)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://primary.invalid")
    client = Mock()
    if failure == "timeout":
        client.post.side_effect = requests.Timeout()
    else:
        client.post.return_value = Mock(status_code=failure, headers={}, text="")
    primary = pipeline.make_openai_compatible_generator(
        single_api_key="test", base_url="https://primary.invalid", session=client, max_cooldown_wait=0,
    )
    backup = Mock(return_value=EDIT)
    result = run(primary, backup)
    assert result.status == "verified"
    assert result.checks["syntax"] == "pass"
    assert result.model_used == "independent"
    assert result.attempts == 2
    client.post.assert_called_once()
    backup.assert_called_once()


def test_primary_success_does_not_send_source_to_backup():
    backup = Mock()
    assert run(Mock(return_value=EDIT), backup).model_used == "first"
    backup.assert_not_called()


def test_rejected_edits_stay_with_primary_and_only_new_code_is_checked(monkeypatch):
    verify = Mock(wraps=pipeline.verify_patch)
    monkeypatch.setattr(pipeline, "verify_patch", verify)
    primary = Mock(return_value=EDIT.replace("Hello!'", "unfinished"))
    backup = Mock(return_value=EDIT)
    result = run(primary, backup)
    assert result.status == "verified"
    assert verify.call_count == 2
    assert "unfinished" in primary.call_args_list[1].args[1][-1]["content"]
    assert "unfinished" not in backup.call_args.args[1][-1]["content"]


def test_failover_respects_shared_budget():
    primary = Mock(side_effect=pipeline.ProviderUnavailableError("unavailable"))
    backup = Mock()
    assert run(primary, backup, CallLimiter(per_finding_max=1)).status == "rate_limited"
    backup.assert_not_called()


def test_backup_credentials_stay_with_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "backup-only")
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "groq")
    assert routes._api_key_for("https://api.groq.com.example.org", None) is None
    assert routes._groq_fallback(pipeline.GROQ_BASE_URL) is None
    factory = Mock()
    monkeypatch.setattr(routes, "make_openai_compatible_generator", factory)
    routes._groq_fallback("https://primary.invalid")
    assert factory.call_args.kwargs["single_api_key"] == "backup-only"
    assert factory.call_args.kwargs["base_url"] == pipeline.GROQ_BASE_URL
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "none")
    assert routes._groq_fallback("https://primary.invalid") is None



def test_free_groq_profile_isolates_provider_keys(monkeypatch):
    monkeypatch.setenv("AI_FIX_PROVIDER", "groq")
    monkeypatch.setenv("AI_FIX_API_KEY", "different-provider-key")
    monkeypatch.setenv("AI_FIX_API_KEYS", "different-provider-pool")
    monkeypatch.setenv("GROQ_API_KEY", "groq-fixture-key")
    settings = routes.get_settings()
    assert settings["base_url"] == pipeline.GROQ_BASE_URL
    assert settings["models"] == ["openai/gpt-oss-120b"]
    assert settings["single_api_key"] == "groq-fixture-key"
    assert routes.get_rotation_manager() is None


@pytest.mark.parametrize("provider,env_key,base,model", [
    ("openrouter", "OPENROUTER_API_KEY", routes.OPENROUTER_BASE_URL, routes.OPENROUTER_FREE_MODEL),
    ("apinex", "APINEX_API_KEY", routes.APINEX_BASE_URL, routes.APINEX_FREE_MODEL),
])
def test_free_gateway_fallback_on_primary_rate_limit(monkeypatch, provider, env_key, base, model):
    monkeypatch.setattr(pipeline, "_pace_provider_calls", lambda: None)
    from backend.AI_fix import deadline, provider_health
    monkeypatch.setattr(provider_health, "health", provider_health.ProviderHealth())
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", provider)
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", pipeline.GROQ_BASE_URL + "," + base)
    monkeypatch.delenv(env_key, raising=False)
    monkeypatch.delenv("APINEX_KEY", raising=False)
    assert routes._configured_fallback(pipeline.GROQ_BASE_URL) == (None, None)
    monkeypatch.setenv(env_key, "backup-fixture-key")
    requests_post = Mock(side_effect=[
        Mock(status_code=429, headers={"Retry-After": "12"}, text=""),
        Mock(status_code=200, json=lambda: {"choices": [{"message": {"content": EDIT}}]}),
    ])
    monkeypatch.setattr("requests.post", requests_post)
    main = pipeline.make_openai_compatible_generator(
        single_api_key="groq-fixture-key", base_url=pipeline.GROQ_BASE_URL)
    fallback, fallback_base = routes._configured_fallback(pipeline.GROQ_BASE_URL)
    assert fallback[0] == model and fallback_base == base
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code="greeting = 'Hello'\n",
            file_path="sample.py",
            finding={"scanner": "CustomRules", "rule_id": "greeting", "start_line": 1, "end_line": 1},
            generate=main, models=["openai/gpt-oss-120b"], fallback_provider=fallback, max_repairs=0,
        )
    assert result.status == "verified" and result.attempts == 2, (result.error, result.checks)
    for call, base, key in zip(requests_post.call_args_list,
                             [pipeline.GROQ_BASE_URL, base],
                             ["groq-fixture-key", "backup-fixture-key"]):
        assert call.args[0] == base + "/chat/completions"
        assert call.kwargs["headers"]["Authorization"] == "Bearer " + key
        assert call.kwargs["timeout"] <= 55
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", pipeline.GROQ_BASE_URL)
    assert routes._configured_fallback(pipeline.GROQ_BASE_URL) == (None, None)



def test_gemini_primary_selects_only_its_dedicated_key(monkeypatch):
    monkeypatch.setenv("AI_FIX_PROVIDER", "gemini")
    monkeypatch.setenv("GROQ_API_KEY", "other-provider-key")
    monkeypatch.setenv("AI_FIX_API_KEYS", "legacy-key-pool")
    for key in ("AIza" + "A"*35, "AQ." + "B"*40):
        monkeypatch.setenv("GEMINI_API_KEY", key)
        settings = routes.get_settings()
        assert settings["base_url"] == routes.GEMINI_BASE_URL
        assert settings["models"] == ["gemini-3.1-flash-lite"]
        assert settings["single_api_key"] == key
        assert routes.get_rotation_manager() is None
    monkeypatch.setenv("APINEX_API_KEY", key)
    assert routes.get_settings()["single_api_key"] is None
