import json
from threading import Barrier, Event
from unittest.mock import Mock

from backend.AI_fix import deadline, pipeline, routes, verification


def _edit(replacement):
    return json.dumps({"edits": [{"search": "greeting = 'Hello'", "replace": replacement}]})


def _run(monkeypatch, primary, backup, *, cwe="CWE-89"):
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "greeting", "languages": ["python"], "pattern": "greeting = 'Hello'"},
    ])
    with deadline.interactive(web=True):
        return pipeline.run_fix_pipeline(
            full_code="greeting = 'Hello'\n", file_path="sample.py",
            finding={"scanner": "CustomRules", "rule_id": "greeting", "start_line": 1, "end_line": 1},
            generate=primary, models=["gemini"], fallback_provider=("qwen", backup),
            cwe=cwe, multi_model_repair=True,
        )


def test_sequential_repair_shares_verified_failure(monkeypatch):
    primary = Mock(return_value=_edit("greeting = 'unterminated"))
    backup = Mock(return_value=_edit("greeting = 'Hello!'"))
    result = _run(monkeypatch, primary, backup)
    assert result.status == "verified"
    assert result.model_used == "qwen" and result.attempts == 2
    primary.assert_called_once()
    assert "unterminated" in backup.call_args.args[1][-1]["content"]
    assert "syntax" in backup.call_args.args[1][-1]["content"]


def test_primary_deferral_does_not_consume_backup(monkeypatch):
    primary = Mock(return_value='{"action":"defer","reason":"uncertain"}')
    backup = Mock(return_value=_edit("greeting = 'Hello!'"))
    result = _run(monkeypatch, primary, backup)
    assert result.status == "verified" and result.model_used == "qwen"
    assert "deferred" in backup.call_args.args[1][-1]["content"]


def test_straightforward_verified_primary_does_not_contact_backup(monkeypatch):
    primary = Mock(return_value=_edit("greeting = 'Hello!'"))
    backup = Mock()
    result = _run(monkeypatch, primary, backup)
    assert result.status == "verified" and result.model_used == "gemini"
    assert result.attempts == 1
    backup.assert_not_called()


def test_difficult_finding_generates_in_parallel_and_checks_both(monkeypatch):
    barrier = Barrier(2, timeout=5)
    monkeypatch.setenv("AI_FIX_PARALLEL_GENERATION", "1")
    rejected = Event()
    verify = pipeline.verify_patch

    def checked(*args, **kwargs):
        result = verify(*args, **kwargs)
        if not result.ok:
            rejected.set()
        return result

    monkeypatch.setattr(pipeline, "verify_patch", checked)

    def primary(*_):
        barrier.wait()
        return _edit("greeting = 'unterminated")

    def backup(*_):
        barrier.wait()
        assert rejected.wait(5)
        return _edit("greeting = 'Hello!'")

    result = _run(monkeypatch, primary, backup, cwe="CWE-22")
    assert result.status == "verified" and result.model_used == "qwen"
    assert result.attempts == 2
    assert result.checks == {"syntax": "pass", "finding_removed": "pass", "no_new_findings": "pass"}


def test_kitani_is_only_selected_when_approved(monkeypatch):
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "kitani")
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.KITANI_BASE_URL)
    monkeypatch.setenv("KITANI_API_KEY", "fixture")
    assert routes._configured_fallback(routes.GEMINI_BASE_URL)[0][0] == routes.KITANI_FREE_MODEL
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "0")
    assert routes._configured_fallback(routes.GEMINI_BASE_URL) == (None, None)


def test_kitani_respects_free_output_limit(monkeypatch):
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", routes.KITANI_BASE_URL)
    session = Mock()
    session.post.return_value = Mock(status_code=200)
    session.post.return_value.json.return_value = {"choices": [{"message": {"content": "{}"}}]}
    pipeline.chat_completion([], routes.KITANI_FREE_MODEL, "fixture", base_url=routes.KITANI_BASE_URL,
                             max_tokens=8192, session=session)
    assert session.post.call_args.kwargs["json"]["max_tokens"] == 4096


def test_invalid_abstention_uses_remaining_budget_for_third_attempt(monkeypatch):
    primary = Mock(side_effect=['{"action":"fix","edits":[]}', _edit("greeting = 'Hello!'")])
    backup = Mock(return_value='{"action":"defer","edits":[{}],"reason":"uncertain"}')
    result = _run(monkeypatch, primary, backup, cwe="CWE-22")
    assert result.status == "verified" and result.attempts == 3
    assert primary.call_count == 2 and backup.call_count == 1
    assert "without an action field" in primary.call_args.args[1][-1]["content"]


def test_retry_slow_verification_without_regenerating(monkeypatch):
    first = verification.VerifyResult(False, {"syntax":"pass", "finding_removed":"timeout", "no_new_findings":"pass"})
    verified = verification.VerifyResult(True, {"syntax":"pass", "finding_removed":"pass", "no_new_findings":"pass"})
    checker = Mock(side_effect=[first, verified])
    monkeypatch.setattr(pipeline, "verify_patch", checker)
    primary = Mock(return_value=_edit("greeting = 'Hello!'"))
    backup = Mock()
    result = _run(monkeypatch, primary, backup)
    assert result.status == "verified" and result.attempts == 1
    assert checker.call_count == 2
    backup.assert_not_called()


def test_coordination_requires_opt_in_and_review(monkeypatch):
    monkeypatch.delenv("AI_FIX_COORDINATED", raising=False)
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    for backup in (routes.GROQ_BASE_URL, routes.KITANI_BASE_URL):
        assert not routes._coordinated(routes.GEMINI_BASE_URL, backup)
    monkeypatch.setenv("AI_FIX_COORDINATED", "1")
    assert routes._coordinated(routes.GEMINI_BASE_URL, routes.GROQ_BASE_URL)
    assert routes._coordinated(routes.GEMINI_BASE_URL, routes.KITANI_BASE_URL)
    assert not routes._coordinated(routes.GEMINI_BASE_URL, routes.APINEX_BASE_URL)
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "0")
    assert not routes._coordinated(routes.GEMINI_BASE_URL, routes.GROQ_BASE_URL)


def test_dependency_retry_names_existing_imports(monkeypatch):
    primary = Mock(return_value=_edit("import newlib\ngreeting = 'Hello!'"))
    backup = Mock(return_value=_edit("greeting = 'Hello!'"))
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "greeting", "languages": ["python"], "pattern": "greeting = 'Hello'"},
    ])
    with deadline.interactive(web=True):
        pipeline.run_fix_pipeline(
            full_code="import decimal\ngreeting = 'Hello'\n", file_path="sample.py",
            finding={"scanner": "CustomRules", "rule_id": "greeting", "start_line": 2, "end_line": 2},
            generate=primary, models=["gemini"], fallback_provider=("groq", backup))
    assert "Available in this file: decimal" in backup.call_args.args[1][-1]["content"]


def test_timeout_preserves_validation_window():
    backup = Mock()
    with deadline.interactive(web=True) as budget:
        def timeout(*args):
            budget.end = deadline.time.monotonic() + deadline.VERIFY + deadline.OVERHEAD
            raise pipeline.ProviderTimeoutError("timeout")

        pipeline.run_fix_pipeline(
            full_code="greeting = 'Hello'\n", file_path="sample.py",
            finding={"scanner": "CustomRules", "rule_id": "greeting", "start_line": 1, "end_line": 1},
            generate=timeout, models=["gemini"], fallback_provider=("groq", backup),
            recover_model_timeout=True)
    assert budget.attempts == 1
    backup.assert_not_called()
