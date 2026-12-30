from backend.AI_fix import verification


def test_ai_fix_can_skip_external_semgrep(monkeypatch):
    """The fast AI-fix path must not spawn Semgrep for a cached finding."""
    calls = []
    monkeypatch.setattr(
        verification,
        "semgrep_findings",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    finding = verification.FindingRef(
        scanner="Semgrep", rule_id="javascript.test-rule",
        file_path="src/app.js", start_line=1, end_line=1,
    )
    result = verification.verify_patch(
        "const value = input;\n",
        "const value = safe(input);\n",
        "src/app.js",
        finding,
        allow_external_scanner=False,
    )

    assert result.checks["finding_removed"] == "skipped"
    assert not result.ok
    assert calls == []
