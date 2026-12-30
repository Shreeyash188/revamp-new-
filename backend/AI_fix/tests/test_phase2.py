import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, routes, semgrep_evidence, verification as v
from backend.AI_fix.rulebook import confidence_from
from backend.AI_fix.verification_policy import REQUIRED, complete


@pytest.fixture
def rules(monkeypatch):
    monkeypatch.setattr(v, "_CUSTOM_RULES", [
        {"id": name, "languages": ["java", "python"], "pattern": name}
        for name in ("flagged", "other")
    ])


def test_java_fails_before_scanners(monkeypatch):
    scan = Mock()
    monkeypatch.setattr(v, "semgrep_findings", scan)
    monkeypatch.setattr(v, "scan_custom", scan)
    result = v.verify_patch("class X {}", "class X { void broken( { }", "X.java",
                            v.FindingRef("Semgrep", "rule", "X.java", 1, 1))
    assert not result.ok and result.checks == {"syntax": "fail"}
    scan.assert_not_called()


JAVA = """class Example {
    void first() {
        flagged();
    }
    void second() {
        flagged();
    }
    void third() {
        flagged();
    }
}"""


def java_check(candidate):
    return v.verify_patch(JAVA, candidate, "Example.java",
                          v.FindingRef("CustomRules", "flagged", "Example.java", 6, 6))


def test_three_occurrences_only_selected_removed(rules):
    lines = JAVA.splitlines()
    lines[5] = "        clean();\n        audit();"
    result = java_check("\n".join(lines))
    assert result.ok, result.details
    assert "3 before, 2 after" in result.details["finding_removed"]


def test_three_occurrences_wrong_one_removed(rules):
    result = java_check(JAVA.replace("flagged();", "clean();", 1))
    assert not result.ok and result.checks["finding_removed"] == "fail"


def test_relocated_occurrence_fails(rules):
    lines = JAVA.splitlines()
    lines[5] = "        clean();"
    lines.insert(10, "    void fourth() { flagged(); }")
    assert java_check("\n".join(lines)).checks["finding_removed"] == "fail"


def test_same_count_different_occurrence(rules):
    ref = v.FindingRef("CustomRules", "flagged", "a.py", 1, 1)
    result = v.verify_patch("flagged()\nother(1)\n", "clean()\nother(2)\n", "a.py", ref)
    assert result.checks["finding_removed"] == "pass"
    assert result.checks["no_new_findings"] == "fail"


@pytest.mark.parametrize("state", ["skipped", "fail", "not_applicable", "timeout", "error"])
def test_required_checks_only_accept_pass(state):
    checks = dict.fromkeys(REQUIRED, "pass")
    checks["finding_removed"] = state
    assert not complete(checks) and confidence_from(checks) == "low"
    response = routes._to_response(pipeline.FixResult(status="verified", checks=checks))
    assert not response.success and response.status != "verified"
    assert response.verification_evidence["finding_removed"]["required"]


@pytest.mark.parametrize("failure,expected", [
    (TimeoutError(), "timeout"), (ValueError("private"), "error"), (None, "skipped"),
])
def test_incomplete_scanner_returns_partial_candidate(monkeypatch, rules, failure, expected):
    monkeypatch.setattr(v, "semgrep_findings", Mock(side_effect=failure, return_value=None))
    edit = {"search": "value = False", "replace": "value = True"}
    generate = Mock(return_value=json.dumps({"edits": [edit]}))
    result = pipeline.run_fix_pipeline(
        full_code="value = False\n", file_path="a.py", models=["one", "two"], generate=generate,
        finding=v.FindingRef("Semgrep", "rule", "a.py", 1, 1), verify_external_scanner=True,
    )
    response = routes._to_response(result)
    assert response.status == "unverified" and not response.success and response.diff
    assert response.checks["finding_removed"] == expected
    assert response.verification_level == "partial" and not response.verification_complete
    assert response.verification_reasons and "private" not in str(response)
    generate.assert_called_once()


def test_missing_custom_rule_and_empty_catalog(monkeypatch):
    monkeypatch.setattr(v, "_CUSTOM_RULES", [])
    result = v.verify_patch("x = 1", "x = 2", "a.py", v.FindingRef("CustomRules", "missing", "a.py", 1, 1))
    assert not result.ok
    assert result.checks["finding_removed"] == result.checks["no_new_findings"] == "skipped"


def test_unsupported_and_unavailable_parsers(monkeypatch):
    assert v.check_syntax("text", "file.txt").status == "not_applicable"
    monkeypatch.setattr(v, "java_parser", Mock(side_effect=ImportError()))
    assert v.check_syntax("class X {}", "X.java").status == "skipped"


@pytest.mark.parametrize("change", [
    {"errors": [{"type": "Parse error"}]}, {"time": {"rules": ["wrong"]}},
    {"paths": {"scanned": ["another.py"]}}, {"results": None},
])
def test_empty_semgrep_output_requires_positive_evidence(change):
    data = {"results": [], "errors": [], "time": {"rules": ["r"]}, "paths": {"scanned": ["a.py"]}}
    assert semgrep_evidence.parse_report(data, "a.py", "r") == []
    with pytest.raises(ValueError):
        semgrep_evidence.parse_report({**data, **change}, "a.py", "r")


def test_missing_baseline_occurrence_cannot_pass(rules):
    ref = v.FindingRef("CustomRules", "flagged", "a.py", 2, 2)
    result = v.verify_patch("flagged()\nx = 1", "clean()\nx = 1", "a.py", ref)
    assert not result.ok and result.checks["finding_removed"] == "error"


@pytest.mark.parametrize("selected", [1, 2, 3])
def test_adjacent_identical_occurrences(rules, selected):
    before = "flagged()\n" * 3
    ref = v.FindingRef("CustomRules", "flagged", "a.py", selected, selected)
    for index in range(3):
        lines = before.splitlines()
        lines[index] = "clean()"
        result = v.verify_patch(before, "\n".join(lines) + "\n", "a.py", ref)
        assert result.ok == (index + 1 == selected)
    assert not v.verify_patch(before, "flagged()\n" * 2, "a.py", ref).ok


def test_unknown_scanner_must_not_inherit_custom_verification(rules):
    ref = v.FindingRef("", "flagged", "a.py", 1, 1)
    result = v.verify_patch("flagged()", "clean()", "a.py", ref)
    assert result.checks["finding_removed"] == "not_applicable" and not result.ok



def test_repair_reports_remaining_candidate_location(monkeypatch, rules):
    def scan(source, *_args, **_kwargs):
        return [{"line": i, "rule_id": "selected"} for i, line in enumerate(source.splitlines(), 1)
                if "value = False" in line]

    monkeypatch.setattr(v, "semgrep_findings", scan)
    old = "value = False\n"
    edit = {"search": "value = False", "replace": "other = True\nvalue = False"}
    generate = Mock(return_value=json.dumps({"edits": [edit]}))
    result = pipeline.run_fix_pipeline(full_code=old, file_path="a.py", models=["test-model"],
        finding=v.FindingRef("Semgrep", "selected", "a.py", 1, 1), generate=generate,
        verify_external_scanner=True, max_repairs=1)
    assert result.status == "no_fix" and not result.diff
    assert result.model_used == "test-model"
    assert "candidate line(s) 2" in result.check_details["finding_removed"]
    assert "original finding at line 1" in str(generate.call_args)



def test_repair_reuses_original_scan_and_checks_each_candidate(monkeypatch, rules):
    old = "flagged()\n"
    rejected = "flagged()  # comment\n"
    fixed = "clean()\n"
    original_hit = [{"line": 1, "rule_id": "flagged"}]
    scan = Mock(side_effect=[original_hit, original_hit, []])
    monkeypatch.setattr(v, "semgrep_findings", scan)
    generate = Mock(side_effect=[
        json.dumps({"edits": [{"search": old, "replace": candidate}]})
        for candidate in (rejected, fixed)
    ])
    result = pipeline.run_fix_pipeline(full_code=old, file_path="a.py", models=["test"],
        finding=v.FindingRef("Semgrep", "flagged", "a.py", 1, 1), generate=generate,
        verify_external_scanner=True, max_repairs=1)
    assert result.status == "verified" and result.fixed_code == fixed
    assert [call.args[0] for call in scan.call_args_list] == [old, rejected, fixed]
