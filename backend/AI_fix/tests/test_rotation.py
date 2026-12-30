from unittest.mock import Mock

from backend.AI_fix import pipeline
from backend.AI_fix.API_key_rotation import APIKeyRotationManager


def test_rotation_waits_for_cooldown(monkeypatch):
    monkeypatch.setenv("AI_FIX_BASE_URL", pipeline.GROQ_BASE_URL)
    manager = APIKeyRotationManager(api_keys=["fake-test-key-123456"], requests_per_day=1000, cooldown_minutes=1)
    call = Mock(side_effect=[pipeline.ProviderRateLimitError("limited"), "ok"])
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if seconds > 5:
            manager.cooldown_until.clear()

    monkeypatch.setattr(pipeline.time, "sleep", sleep)
    monkeypatch.setattr(pipeline, "_pace_provider_calls", lambda: None)
    monkeypatch.setattr(pipeline, "chat_completion", call)
    generate = pipeline.make_openai_compatible_generator(rotation_mgr=manager)
    assert generate("model", []) == "ok"
    assert call.call_count == 2
    assert any(seconds >= 55 for seconds in waits)
