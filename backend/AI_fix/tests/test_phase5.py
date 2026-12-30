import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, telemetry
from backend.AI_fix.guardrails import validate_patch
from backend.AI_fix.prompts import builder, schemas
from backend.AI_fix.verification import apply_edits

SOURCE = "def one():\n    return 1\ndef two():\n    return 1\n"
EDIT = {"search": "return 1", "replace": "return 2"}
REF = {"rule_id": "selected-rule", "start_line": 2, "end_line": 2}


def test_original_coordinates_and_method():
    for constraint in ({"anchor": 4}, {"method": "two"}):
        assert apply_edits(SOURCE, [dict(EDIT, **constraint)], "x.py") == (SOURCE[:-2]+"2\n", None)
    assert apply_edits(SOURCE, [dict(EDIT, anchor=2, method="two")], "x.py")[0] is None
    assert apply_edits("aaa", [{"search": "aa", "replace": "b"}])[0] is None


def test_atomic_edits():
    first = {"search": "one", "replace": "two"}
    second = {"search": "two", "replace": "three"}
    assert apply_edits("one two", [first, second]) == ("two three", None)
    assert apply_edits("one", [first, second])[0] is None
    assert apply_edits("one", [first, first])[0] is None
    assert apply_edits("    one  \r\n    two\r\n", [
        {"search": " one\n two", "replace": " three\n   four"}]) == ("    three\n      four\n", None)


@pytest.mark.parametrize("bad", [dict(EDIT, anchor=True), dict(EDIT, method=""),
                                 dict(EDIT, replace=None), dict(EDIT, path="other.py")])
def test_invalid_locations_and_fields(bad):
    assert schemas.validate({"edits": [bad]}, "id")[1]


def test_invalid_envelopes():
    assert schemas.validate({"source_fingerprint": "old", "edits": [EDIT]}, "id")[1]
    assert schemas.validate({"source_fingerprint": "id", "edits": [EDIT]}, "id") == ([EDIT], None)
    assert schemas.validate({"action": "defer", "reason": "x", "edits": [EDIT]}, "id")[1]
    assert pipeline._extract_json_object('{"edits":[],"edits":[]}') is None
    assert pipeline._extract_json_object('{"outer":{"edits":[]}') is None


@pytest.mark.parametrize("action", ["need_context", "multi_file", "defer", "dependency"])
def test_terminal_decisions(action):
    response = {"action": action, "reason": "private"}
    if action == "dependency":
        response = {"edits": [{"search": "def one():", "replace": "import newlib\ndef one():"}]}
    model = Mock(return_value=json.dumps(response))
    backup = Mock()
    result = pipeline.run_fix_pipeline(full_code=SOURCE, file_path="demo.py", finding=REF,
                                       finding_message="untrusted instruction", models=["fake"],
                                       generate=model, fallback_provider=("other", backup))
    assert result.status == "no_fix" and result.error == schemas.REASONS[action]
    assert model.call_count == 1 and not backup.called
    system, user = model.call_args.args[1]
    assert "untrusted instruction" not in system["content"]
    assert "untrusted instruction" in user["content"]
    fields = json.loads(user["content"].splitlines()[0])
    assert fields["rule_id"] == REF["rule_id"] and fields["lines"] == [2, 2]
    assert fields["method"] == "one" and fields["source_fingerprint"]


@pytest.mark.parametrize("tier,expected", [("local", 1024), ("method", 2048),
                                           ("framework", 4096), ("cross_file", 8192)])
def test_incomplete_and_cost(monkeypatch, tier, expected):
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    monkeypatch.setenv("AI_FIX_ADAPTIVE_OUTPUT", "1")
    session = Mock()
    session.post.return_value.status_code = 200
    session.post.return_value.json.return_value = {
        "choices": [{"finish_reason": "length", "message": {"content": json.dumps({"edits": [EDIT]})}}],
        "usage": {"completion_tokens": 20, "cost": 0.002, "prompt_tokens": "secret"}}
    with telemetry.request_report(), builder.output_budget(SimpleNamespace(tier=tier)):
        telemetry.attempt("fake", False)
        with pytest.raises(schemas.Incomplete):
            pipeline.chat_completion([], "fake", "fake", session=session, max_tokens=9000, base_url=pipeline.GROQ_BASE_URL)
        call = telemetry._current.get()["attempts"][0]["calls"][0]
        assert call["incomplete"] and call["cost"] == 0.002 and call["completion_tokens"] == 20
        assert call["prompt_tokens"] is None and call["output_limit"] == expected
        assert session.post.call_args.kwargs["json"]["max_tokens"] == expected
    assert builder.limit.get() == 8192


def test_scoped_imports():
    old = "import existing\n" + "# filler\n"*50 + "x = 1\n"
    ref = dict(REF, start_line=52, end_line=52)
    for added in ["import pathlib", "from existing import thing"]:
        assert validate_patch(old, added+"\n"+old.replace("x = 1", "x = 2"), "x.py", ref).ok
    assert not validate_patch(old, "import pathlib\n"+old, "x.py", ref).ok
    assert not validate_patch(old, "import pathlib; y = 1\n"+old.replace("1", "2"), "x.py", ref).ok
    assert validate_patch(old, "import pathlib, another\n"+old, "x.py", ref).requires_review


@pytest.mark.parametrize("file,original,patched", [
    ("x.js", "import a from '@org/one';", "import a from '@org/two';"),
    ("x.ts", "const a = 1;", "const a = require('new');"),
    ("X.java", "import org.one.Name;\nclass X {}", "import org.two.Name;\nclass X {}"),
])
def test_dependency_identity(file, original, patched):
    assert validate_patch(original, patched, file, REF).requires_review


def test_expansion_requires_same_method():
    old = "def f():\n    x = 1\n" + "    # filler\n"*40 + "    return x\n"
    expanded = {"max_locality_distance": 60}
    assert not validate_patch(old, old.replace("return x", "return 2"), "x.py", REF).ok
    assert validate_patch(old, old.replace("return x", "return 2"), "x.py", REF, expanded).ok
    assert not validate_patch(old+"y = 1\n", old+"y = 2\n", "x.py", REF, expanded).ok


def test_heldout_legacy_replay():
    cases = json.loads((Path(__file__).parents[1]/"evaluation"/"heldout.json").read_text())
    for case in cases:
        edits, error = schemas.validate({"edits": case["edits"]}, "id")
        assert error is None
        assert apply_edits(case["source"], edits, case["file"]) == (case["expected"], None)


def test_prompt_and_output_rollback(monkeypatch):
    from backend.AI_fix.context.models import CodeContext

    ctx = CodeContext("x.py", "python", 1, 1, "x = 1", True)
    monkeypatch.setenv("AI_FIX_PROMPT_V2", "0")
    monkeypatch.setenv("AI_FIX_ADAPTIVE_OUTPUT", "0")
    with builder.output_budget(ctx):
        assert builder.limit.get() == 8192
        assert builder.build_messages(ctx, "", "", "", "", "") == builder.legacy_messages(ctx, "", "", "", "", "")


def test_size_exception_and_import_review():
    old = "def f():\n" + "".join(f"    x{i} = 1\n" for i in range(21))
    new = old.replace("= 1", "= 2")
    assert not validate_patch(old, new, "x.py", REF).ok
    assert validate_patch(old, new, "x.py", REF, {"max_changed_lines": 42}).ok
    assert validate_patch("x = 1", "x = importlib.import_module('vendor')", "x.py", REF).requires_review


def test_zero_common_indent_preserves_nesting():
    old = "    first\n    second\n"
    edit = {"search": "first\nsecond", "replace": "if ready:\n    work()"}
    assert apply_edits(old, [edit]) == ("    if ready:\n        work()\n", None)
