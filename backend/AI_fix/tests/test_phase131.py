"""Offline patch-format regressions. All inputs are synthetic."""
import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, privacy, verification
from backend.AI_fix.repair import strategies


SOURCE = """class Billing {
  int fee(int n) {
    int a = rate(n);
    int b = rate(n);
    return a + b;
  }
}"""
REF = verification.FindingRef("CustomRules", "sample", "Billing.java", 3, 3)
ITEM = dict(search="rate(n)", replace="price(n)", replace_all=True)


def expand(source=SOURCE, item=ITEM, visible=(3, 4), extra=None):
    data = {"edits": [item], **(extra or {})}
    return strategies.scoped_edits(data, source, "Billing.java", REF, privacy.Sanitizer(), visible)


def test_expand_only_complete_calls_as_individual_anchored_edits():
    data = expand()
    assert [edit["anchor"] for edit in data["edits"]] == [3, 4]
    edits, err, _ = strategies.normalize(data, SOURCE, "Billing.java", REF, "key")
    assert not err
    assert verification.apply_edits(SOURCE, edits)[0] == SOURCE.replace("rate(n)", "price(n)")


@pytest.mark.parametrize("changes", [
    {"visible": (3,)}, {"source": SOURCE.replace("return a", "// rate(n)\n    return a"), "visible": (3,4,5)},
    {"source": SOURCE.replace("int b = rate(n);", 'String b = "rate(n)";')},
    {"source": SOURCE.replace("int b = rate(n);", "int b = rate(n) + rate(n);")},
    {"source": SOURCE.replace("int b = rate(n);", "int b = prorate(n);")},
    {"source": SOURCE.replace("int b = rate(n);", "return a;\n  }\n  int other(int n) { int b = rate(n);"),
     "visible": (3,6)},
    {"item": dict(ITEM,replace_all="true")}, {"item": dict(ITEM,anchor=3)},
    {"item": dict(ITEM,replace_all=1)}, {"item": dict(ITEM,replace="")},
    {"extra": {"action":"defer"}}, {"extra":{"source_fingerprint":"stale"}},
])
def test_ambiguous_or_incomplete_reply_stays_rejected(changes):
    original = {"edits":[changes.get("item", ITEM)], **changes.get("extra", {})}
    assert expand(**changes) == original


def test_hidden_or_masked_line_is_not_reconstructed():
    masked = Mock()
    masked.clean.return_value = SOURCE.replace("int a =", "hidden")
    raw = {"edits":[ITEM]}
    assert strategies.scoped_edits(raw, SOURCE, "Billing.java", REF, masked, (3,4)) == raw
    edits = [dict(search=">>     3 |     int a = rate(n);", replace="    int a = 0;")]
    assert not strategies.recover_display(edits, SOURCE, REF, masked, (3,))


def test_recover_marker_in_second_edit_without_modifying_other_edits():
    edits = [dict(search="return a + b;", replace="return a - b;"),
             dict(search="    int a = rate(n);\n>>     4 |     int b = rate(n);",replace="    int a = 1, b = 2;")]
    ref = verification.FindingRef("CustomRules","sample","Billing.java",4,4)
    def recover(rows, visible=(3,4)):
        return strategies.recover_display(rows, SOURCE, ref, privacy.Sanitizer(), visible)
    fixed = recover(edits)
    assert fixed[0] == edits[0] and fixed[1]["anchor"] == 3
    assert ">>" in edits[1]["search"]
    assert verification.apply_edits(SOURCE, fixed)[0].count("rate(n)") == 0
    assert not recover(edits, (4,))
    for change in (dict(anchor=4),dict(replace=">>     4 | changed"),
                   dict(search=edits[1]["search"].replace("4 |","3 |")),
                   dict(search=edits[1]["search"].replace("int a","int z"))):
        assert not recover([edits[0],dict(edits[1],**change)])


def test_marker_recovery_rechecks_entire_patch(monkeypatch):
    monkeypatch.setattr(verification,"_custom_rules",lambda:[
        dict(id="sample",languages=["python"],pattern="return n")])
    source = "def fee(n):\n    return n\n"
    for replacement, accepted in [("    return abs(n)",True), ("    return n + 1",False)]:
        model = Mock(return_value=json.dumps({"edits":[dict(search=">>     2 |     return n",replace=replacement)]}))
        result = pipeline.run_fix_pipeline(full_code=source, file_path="fee.py", models=["fixture"],
            generate=model, max_repairs=0, enforce_contract=True,
            finding=verification.FindingRef("CustomRules","sample","fee.py",2,2))
        assert model.call_count == 1
        assert bool(result.diff) == accepted
        assert result.checks["finding_removed"] == ("pass" if accepted else "fail")


def test_combined_java_edits_pass_through_pipeline(monkeypatch):
    source = SOURCE.replace("return a + b;", "return a + b + 0;")
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        dict(id="sample", languages=["java"], pattern=r"rate\(n\)")])
    model = Mock(return_value=json.dumps({"edits":[dict(search="return a + b + 0;", replace="return a + b;"),
                                                    dict(ITEM,replace="Math.abs(n)")]}))
    result = pipeline.run_fix_pipeline(full_code=source, file_path="Billing.java", models=["fixture"],
        generate=model, max_repairs=0, enforce_contract=True, finding=REF)
    assert model.call_count == 1
    assert result.diff and result.candidate.count("Math.abs(n)") == 2
    assert "rate(n)" not in result.candidate and "return a + b;" in result.candidate
    assert result.checks["finding_removed"] == "pass"


def test_multi_edit_display_repair_is_atomic(monkeypatch):
    source = "def fee(n):\n    a = n\n    b = a\n    return b\n"
    monkeypatch.setattr(verification,"_custom_rules",lambda:[
        dict(id="sample",languages=["python"],pattern="return b")])
    for first, success in [("a = n", True), ("a = z", False), ("b = a", False)]:
        model = Mock(return_value=json.dumps({"edits":[dict(search=first, replace="a = abs(n)"),
            dict(search="    b = a\n>>     4 |     return b",replace="    return abs(a)")]}))
        result = pipeline.run_fix_pipeline(full_code=source, file_path="fee.py", models=["fixture"],
            generate=model, max_repairs=0, enforce_contract=True,
            finding=verification.FindingRef("CustomRules","sample","fee.py",4,4))
        assert bool(result.diff) == success
        if success:
            assert "a = abs(n)" in result.candidate and "return abs(a)" in result.candidate


def test_no_repeat_of_failed_candidate(monkeypatch):
    monkeypatch.setattr(verification,"_custom_rules",lambda:[
        dict(id="sample",languages=["python"],pattern="return n")])
    model = Mock(return_value=json.dumps({"edits":[dict(search="return n",replace="return n + 1")]}))
    result = pipeline.run_fix_pipeline(full_code="def fee(n):\n    return n\n", file_path="fee.py",
        models=["fixture"], generate=model, max_repairs=1, enforce_contract=True,
        finding=verification.FindingRef("CustomRules","sample","fee.py",2,2))
    assert not result.diff and model.call_count == 2
    assert "Do not repeat" in str(model.call_args)
    assert result.attempt_history[-1]["outcome"] == "duplicate"

