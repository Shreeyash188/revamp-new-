import json
import logging
import re
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, routes, telemetry
from backend.AI_fix.API_key_rotation import APIKeyRotationManager


PRIMARY = "https://primary.invalid/v1"
SECRET = "private-source-938471"
SCANNER = "private-scanner-94851"
REPAIR = "private-repair-75134"
EDIT = {"search": "enabled = False", "replace": "enabled = True"}


def run(generate, fallback=None, **kwargs):
    return pipeline.run_fix_pipeline(
        full_code=kwargs.pop("source", f'password = "{SECRET}"\nenabled = False if password else False\n'),
        file_path="sample.py", finding={"scanner": "CustomRules", "rule_id": "r", "start_line": 2, "end_line": 2},
        finding_message=f'api_key="{SCANNER}" and repeated {SECRET}',
        generate=generate, models=["main"], fallback_provider=fallback, max_repairs=1, **kwargs,
    )


def reply(edit):
    return Mock(status_code=200, json=lambda: {
        "choices": [{"message": {"content": json.dumps({"edits": [edit]})}}],
    })


@pytest.fixture(autouse=True)
def configure(monkeypatch):
    monkeypatch.setattr("backend.AI_fix.verification._CUSTOM_RULES", [
        {"id": "r", "languages": ["python"], "pattern": "enabled = False"},
    ])
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", PRIMARY + "," + pipeline.GROQ_BASE_URL)
    monkeypatch.setattr(pipeline, "_pace_provider_calls", lambda: None)


@pytest.mark.parametrize("rotation", [True, False])
def test_primary_retry_and_fallback_boundary(monkeypatch, caplog, rotation):
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    monkeypatch.setenv("GROQ_API_KEY", "backup-credential")
    monkeypatch.setenv("AI_FIX_FALLBACK_REVIEWED", "1")
    monkeypatch.setenv("AI_FIX_FALLBACK_PROVIDER", "groq")
    client = Mock(side_effect=[
        reply(dict(EDIT, replace=f'password = "{REPAIR}"\nenabled = (')),
        Mock(status_code=503), reply(EDIT),
    ])
    monkeypatch.setattr("requests.post", client)
    key = "test-key-ABCDEFGH"
    manager = APIKeyRotationManager([key]) if rotation else None
    primary = pipeline.make_openai_compatible_generator(manager, key, PRIMARY)
    with telemetry.request_report():
        result = run(primary, routes._groq_fallback(PRIMARY))
    assert result.status == "verified" and result.fixed_code == "enabled = True"
    assert client.call_count == 3
    markers = []
    for index, call in enumerate(client.call_args_list):
        base = PRIMARY if index < 2 else pipeline.GROQ_BASE_URL
        assert call.args[0] == base + "/chat/completions"
        assert call.kwargs["allow_redirects"] is False
        assert call.kwargs["headers"]["Authorization"] == "Bearer " + (key if index < 2 else "backup-credential")
        body = json.dumps(call.kwargs["json"])
        assert not any(value in body for value in (SECRET, SCANNER, REPAIR, key))
        assert "enabled = False" in body
        matches = re.findall(r"__REVAMP_SECRET_[a-f0-9]+__", body)
        assert len(matches) >= 3 and matches[1] == matches[2]
        markers.append(matches[:3])
        if index == 1:
            assert "Rejected replacements" in body and len(set(matches)) >= 3
    assert markers[0] == markers[1] == markers[2]
    if manager:
        manager.mark_key_failed(key, rate_limited=True)
        assert "ABCDEFGH" not in str(manager.get_status())
    assert not any(v in caplog.text for v in (SECRET, SCANNER, REPAIR, "ABCDEFGH"))


@pytest.mark.parametrize("base", [
    "https://primary.invalid.evil/v1", "https://primary.invalid@evil.invalid/v1",
    "https://primary.invalid/v1?x=1", "http://primary.invalid/v1",
    "https://primary.invalid:444/v1", "https://primary.invalid/v1/../other",
])
def test_unapproved_destination_stops_all_providers(base):
    client, backup = Mock(), Mock()
    primary = pipeline.make_openai_compatible_generator(single_api_key="test", base_url=base, session=client)
    result = run(primary, ("backup", backup))
    assert result.status == "no_fix"
    client.post.assert_not_called()
    backup.assert_not_called()


def test_protection_failure_blocks_generation(monkeypatch):
    from backend.AI_fix import privacy
    monkeypatch.setattr(privacy.Sanitizer, "clean", Mock(side_effect=ValueError(SECRET)))
    primary, backup = Mock(), Mock()
    result = run(primary, ("backup", backup))
    assert result.status == "no_fix" and SECRET not in result.error
    primary.assert_not_called()
    backup.assert_not_called()


def test_markers_never_reach_a_patch():
    seen = []

    def generate(model, messages):
        marker = re.search(r"__REVAMP_SECRET_[a-f0-9]+__", messages[-1]["content"])[0]
        seen.append(marker)
        return json.dumps({"edits": [dict(EDIT, replace=f'enabled = "{marker}"')]})

    for _ in range(2):
        result = run(generate)
        assert result.status == "no_fix" and not result.diff
    assert len(seen) == 4 and seen[0] == seen[1] and seen[0] != seen[2]


def test_direct_client_token_retry_and_multiline_secrets():
    values = ["config-secret-3412", "bearer-private-729", "db-private-9482",
              "ghp_" + "d" * 36, "private-key-line-5823", "config-multiline-731"]
    source = (
        f'{{"client_secret": "{values[0]}"}}\nAuthorization: Bearer {values[1]}\n'
        f'postgres://user:{values[2]}@db.example/app\n{values[3]}\n'
        f'-----BEGIN RSA PRIVATE KEY-----\n{values[4]}\n-----END RSA PRIVATE KEY-----\n'
        f'password = """{values[5]}\nsecond-half"""\n'
        "enabled = False"
    )
    messages = [{"role": "user", "content": source}]
    session = Mock()
    session.post.side_effect = [
        Mock(status_code=400, json=lambda: {"error": {"message": "max_tokens unsupported"}}),
        reply(EDIT),
    ]
    pipeline.chat_completion(messages, "m", "key", base_url=PRIMARY, session=session)
    assert messages[0]["content"] == source
    first, retry = session.post.call_args_list
    assert first.kwargs["json"]["messages"] == retry.kwargs["json"]["messages"]
    for call in (first, retry):
        body = json.dumps(call.kwargs["json"])
        assert not any(value in body for value in values + ["second-half"])
        assert "enabled = False" in body
        assert not call.kwargs["allow_redirects"]


@pytest.mark.parametrize("source", [
    "-----BEGIN OPENSSH PRIVATE KEY-----\npartial",
    'password = "unterminated',
])
def test_incomplete_secret_fails_closed(source):
    generate = Mock()
    assert run(generate, source=source + "\nenabled = False").status == "no_fix"
    generate.assert_not_called()


def test_redirect_is_terminal():
    client, backup = Mock(), Mock()
    client.post.return_value = Mock(status_code=307, headers={"Location": "https://evil.invalid"})
    primary = pipeline.make_openai_compatible_generator(single_api_key="k", base_url=PRIMARY, session=client)
    result = run(primary, ("other", backup))
    assert result.status == "no_fix"
    client.post.assert_called_once()
    assert client.post.call_args.kwargs["allow_redirects"] is False
    backup.assert_not_called()


def test_backup_must_be_separately_approved(monkeypatch):
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", PRIMARY)
    client = Mock()
    client.post.return_value = Mock(status_code=503)
    primary = pipeline.make_openai_compatible_generator(single_api_key="k", base_url=PRIMARY, session=client)
    backup = pipeline.make_openai_compatible_generator(single_api_key="g", base_url=pipeline.GROQ_BASE_URL, session=client)
    assert run(primary, ("other", backup)).status == "no_fix"
    client.post.assert_called_once()


@pytest.mark.parametrize("status", [400, 402, 403, 500])
def test_provider_error_body_is_private(caplog, status):
    session = Mock()
    session.post.return_value = Mock(status_code=status, json=lambda: {"error": {"message": SECRET}})
    primary = pipeline.make_openai_compatible_generator(single_api_key="k", base_url=PRIMARY, session=session)
    result = run(primary)
    assert result.status == "no_fix"
    assert SECRET not in str(routes._to_response(result)) and SECRET not in caplog.text


def test_default_destinations(monkeypatch):
    from backend.AI_fix import privacy
    monkeypatch.delenv("AI_FIX_ALLOWED_BASE_URLS", raising=False)
    for base in ("https://freemodel.in/v1", pipeline.GROQ_BASE_URL):
        assert privacy.approved_base(base) == base
    with pytest.raises(privacy.ProtectionError):
        privacy.approved_base(PRIMARY)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "")
    with pytest.raises(privacy.ProtectionError):
        privacy.approved_base(pipeline.GROQ_BASE_URL)


def test_ordinary_comparisons_and_assignments_keep_exact_text():
    source = "if password == candidate:\n    enabled = False\n"
    assert pipeline.scrub_secrets(source) == source


@pytest.mark.parametrize("sep", [" ", "\n    ", "\n>>    12 |   "])
def test_split_java_expression_preserves_only_variable(sep):
    from backend.AI_fix import privacy
    source = ('String password = "secret-value-852";\n'
              'String label = "password = \'"' + sep + '+ password' + sep + '+ "\'";')
    sanitized = privacy.Sanitizer().messages([{"role": "user", "content": source}])[0]["content"]
    assert "secret-value-852" not in sanitized and "+ password" in sanitized
    assert privacy.contains_marker(sanitized)


def test_overlapping_secret_occurrences_are_fully_masked():
    source = 'password = "abcde"; token = "defgh"; // abcdefgh'
    scrubbed = pipeline.scrub_secrets(source)
    assert all(value not in scrubbed for value in ["abcde", "defgh", "fgh"])
    assert scrubbed.count("__REVAMP_SECRET_") == 3


def test_quoted_secret_in_split_expression_fails_closed():
    from backend.AI_fix import privacy
    with pytest.raises(privacy.ProtectionError):
        pipeline.scrub_secrets('String label = "password = \'" \n + "literal-private-value"\n + "\'";')


def test_unsafe_replacement_excerpt_is_omitted_before_repair():
    broken = dict(EDIT, replace='password = "unclosed-private-string')
    provider = Mock(side_effect=[json.dumps({"edits": [broken]}), json.dumps({"edits": [EDIT]})])
    result = run(provider)
    assert result.status == "verified" and provider.call_count == 2
    repair_prompt = str(provider.call_args)
    assert "syntax=fail" in repair_prompt and "unclosed-private-string" not in repair_prompt


def test_java_field_prompt_to_replacement(monkeypatch):
    monkeypatch.setattr("backend.AI_fix.verification._CUSTOM_RULES", [
        {"id": "sample", "languages": ["java"], "pattern": "enabled = false"},
    ])
    source = ('class Sample {\n  String password = "private-credential-273";\n'
              '  String display() {\n    boolean enabled = false;\n'
              '    return "password = \'"\n        + password\n        + "\'";\n  }\n}')
    client = Mock()
    client.post.return_value = reply({"search": "enabled = false", "replace": "enabled = true"})
    generator = pipeline.make_openai_compatible_generator(single_api_key="k", base_url=PRIMARY, session=client)
    result = pipeline.run_fix_pipeline(full_code=source, file_path="Sample.java",
        finding={"scanner": "CustomRules", "rule_id": "sample", "start_line": 4, "end_line": 4},
        models=["main"], generate=generator)
    assert result.diff and "enabled = true" in result.fixed_code
    body = str(client.post.call_args.kwargs["json"])
    assert "private-credential-273" not in body and "+ password" in body
