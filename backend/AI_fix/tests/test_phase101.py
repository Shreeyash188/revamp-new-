import json

import httpx
import pytest


def test_inactive_blocks_isolate_keys_and_preserve_comments():
    from backend.AI_fix.evaluation import matrix as m
    env = m.inventory("""
AI_FIX_BASE_URL=https://freemodel.in/v1
AI_FIX_API_KEY=one
# AI_FIX_BASE_URL=https://api.xkiro.com/v1
# AI_FIX_API_KEY=two
# AI_FIX_BASE_URL=https://unlisted.invalid
# AI_FIX_API_KEY=three
# AI_FIX_BASE_URL=https://codecraftapi.com/v1
""")
    assert env["FreeModel"] == "one" and env["XKiro"] == "two"
    assert not env.get("CodeCraft")
    assert "three" not in env.values()


def test_controls_and_independent_score():
    from backend.AI_fix.evaluation import matrix as m
    assert len(m.CASES) == len(set(c[2] for c in m.CASES)) == 30
    assert m.score(m.CASES[0], {"search": "absent", "replace": "pass"}) == "unmatched"
    assert m.score(m.CASES[0], {"search": m.CASES[0][2], "replace": "pass"}) == "different"
    assert m.score(m.CASES[0], {"search": m.CASES[0][2], "replace": m.CASES[0][3]}) == "match"


def test_no_redirect_or_raw_responses():
    from backend.AI_fix.evaluation import matrix as m
    seen = []
    def check(req):
        seen.append(req.url.host)
        assert req.headers["authorization"] == "Bearer secret"
        return httpx.Response(307, headers={"Location":"https://other.invalid"}, text="private")
    with httpx.Client(transport=httpx.MockTransport(check), follow_redirects=True) as client:
        row = m.evaluate(client, "Groq", "openai/gpt-oss-120b", "secret")
    assert seen == ["api.groq.com"] and row["status"] == "http_307"
    assert "private" not in json.dumps(row) and "secret" not in json.dumps(row)


def test_model_and_target_are_pinned():
    from backend.AI_fix.evaluation import matrix as m
    with pytest.raises(ValueError):
        m.evaluate(None, "Groq", "arbitrary", "key")

def test_catalog_skips_missing_model_without_generation(tmp_path, monkeypatch):
    from backend.AI_fix.evaluation import matrix as m
    monkeypatch.setattr(m, "catalog", lambda n,k: (n, "ok", []))
    m.run_provider("Groq", "test", tmp_path)
    assert json.loads((tmp_path/"Groq-0.json").read_text())["status"] == "not_listed"

def test_primary_isolated(monkeypatch):
    from backend.AI_fix import routes
    monkeypatch.setenv("AI_FIX_PROVIDER", "kitani-qwen")
    monkeypatch.setenv("KITANI_API_KEY", "dedicated")
    monkeypatch.setenv("KITANI_BASE_URL", routes.KITANI_BASE_URL)
    monkeypatch.setenv("AI_FIX_API_KEY", "different")
    monkeypatch.setenv("AI_FIX_API_KEYS", "wrong")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.KITANI_BASE_URL)
    settings = routes.get_settings()
    assert settings["base_url"] == routes.KITANI_BASE_URL
    assert settings["models"] == ["qwen/qwen4-35b-a3b"]
    assert settings["single_api_key"] == "dedicated" and routes.get_rotation_manager() is None
    monkeypatch.setenv("KITANI_BASE_URL", "https://unlisted.invalid")
    assert routes.get_settings()["single_api_key"] is None
    monkeypatch.setenv("KITANI_BASE_URL", routes.KITANI_BASE_URL)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://other.invalid")
    assert routes.get_settings()["single_api_key"] is None


def test_control_scanner_isolation():
    from backend.AI_fix.evaluation import matrix_holdout as h
    for i, (_, _, old, new) in enumerate(h.FIXTURES):
        def ask(model, messages, *args, **kwargs):
            assert new not in str(messages)
            return json.dumps({"edits":[{"search":old,"replace":new}]})
        result = h.check(i, ask)
        assert result["matched"] and result["removal"] == "pass"


def test_priority_controls(tmp_path, monkeypatch):
    from backend.AI_fix.evaluation import priority_trial as trial
    monkeypatch.setattr(trial.h.failure_log, "PATH", tmp_path / "trial.jsonl")
    for name, models in trial.MODELS.items():
        assert set(models) <= set(trial.m.ROUTES[name])
    for i, (severity, category, _, _, old, new) in enumerate(trial.CASES):
        assert severity in {"high", "critical"}
        for replacement in (old, new):
            seen = []

            def ask(model, messages, *args, **kwargs):
                seen.append(str(messages))
                return json.dumps({"edits": [{"search": old, "replace": replacement}]})

            row = trial.check(i, ask)
            assert len(seen) == 1 and new not in seen[0]
            assert row["category"] == category
            assert row["matched"] == (replacement == new)
