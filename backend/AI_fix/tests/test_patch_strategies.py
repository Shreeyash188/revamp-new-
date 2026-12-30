import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, routes, verification


SOURCE = "def first():\n    return False\n\ndef second():\n    return False\n"
DIFF = "--- a/app.py\n+++ b/app.py\n@@ -4,2 +4,2 @@\n def second():\n-    return False\n+    return True\n"


@pytest.fixture(autouse=True)
def rules(monkeypatch):
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "sample", "languages": ["python"], "pattern": "return False"}])


def run(reply, source=SOURCE, path="app.py", line=5, reader=None):
    return pipeline.run_fix_pipeline(
        full_code=source, file_path=path, models=["test"], max_repairs=0,
        finding=verification.FindingRef("CustomRules", "sample", path, line, line),
        generate=Mock(return_value=reply if isinstance(reply, str) else json.dumps(reply)), read_related=reader)


@pytest.mark.parametrize("reply,kind", [
    ({"method": {"name": "second", "replace": "def second():\n    return True"}}, "method"),
    ({"diff": DIFF}, "unified_diff"),
    ("\x60\x60\x60diff\n" + DIFF + "\x60\x60\x60", "unified_diff"),
    (DIFF, "unified_diff"),
    ({"edits":[{"method":"second","search":"return False","replace":"return True"}]}, "exact"),
])
def test_equivalent_strategies_preserve_other_method_and_crlf(reply, kind):
    result = run(reply, SOURCE.replace("\n", "\r\n"))
    assert result.status == "verified"
    assert result.candidate == SOURCE.replace("second():\n    return False", "second():\n    return True").replace("\n", "\r\n")
    assert result.attempt_history[0]["strategy"] == kind


@pytest.mark.parametrize("reply", [
    DIFF.replace("a/app.py", "a/../app.py"), DIFF.replace("b/app.py", "b/other.py"),
    DIFF.replace("-4,2", "-1,2"), DIFF.replace("+4,2", "+4,3"),
    DIFF.replace("return False", "return 123"), DIFF + DIFF,
    {"diff": DIFF, "edits":[]}, {"diff": DIFF, "source_fingerprint":"stale"},
    {"method":{"name":"first","replace":"def first(): return True"}},
    {"method":{"name":"second","replace":"def second(): return True\ndef extra(): return 1"}},
    {"method":{"name":"second","replace":"def renamed(): return True"}},
])
def test_reject_ambiguous_stale_or_out_of_scope_patch(reply):
    assert not run(reply).diff


@pytest.mark.parametrize("path,source,line,reply,expected", [
    ("config.json", '{\n  "debug": true,\n  "port": 42\n}\n', 2,
     {"setting":{"key":"debug","value":False}}, '"debug": false'),
    ("app.properties", "debug=true\nport=42\n", 1, {"setting":{"key":"debug","value":False}}, "debug=false"),
    ("config.toml", "[app]\ndebug = true\n", 2, {"setting":{"key":"debug","value":False}}, "debug = false"),
    ("package.json", '{\n "dependencies": {\n  "lib": "1.0.0"\n }\n}', 3,
     {"dependency":{"name":"lib","version":"1.0.1"}}, '"lib": "1.0.1"'),
    ("requirements.txt", "lib==1.0.0\nother==2.0.0", 1,
     {"dependency":{"name":"lib","version":"1.1.0"}}, "lib==1.1.0"),
])
def test_data_patch_is_review_only(path, source, line, reply, expected):
    result = run(reply, source, path, line)
    assert expected in result.candidate and result.checks["syntax"] == "pass"
    assert routes._to_response(result).status == "unverified"


@pytest.mark.parametrize("version", ["0.9.9", "1.0.0", "latest", "1.2.0\nother==1", "https://example.invalid"])
def test_dependency_cannot_downgrade_or_inject(version):
    assert not run({"dependency":{"name":"lib","version":version}}, "lib==1.0.0", "requirements.txt", 1).diff


def pair(path="pkg/util.py", search="return 10", replace="return 11"):
    return {"edits":[{"search":"return False","replace":"return value() > 0"}],
            "companion":{"path":path,"edits":[{"search":search,"replace":replace}]}}


def paired(reply, reader):
    return run(reply, "from .util import value\ndef run():\n    return False and value()\n",
               "pkg/app.py", 3, reader)


def test_companion_cannot_break_shared_signature():
    reader = Mock(return_value="def value():\n    return 10\n")
    assert not paired(pair(search="def value():", replace="def value(x):"), reader).diff


def test_companion_must_remain_referenced():
    reply = pair()
    reply["edits"] = [{"search":"return False and value()", "replace":"return enabled()"}]
    assert not paired(reply, Mock(return_value="def value():\n    return 10\n")).diff


def test_ambiguous_dependency_edits_are_withheld():
    update = {"dependency": {"name": "my-lib", "version": "1.2.0"}}
    assert not run(update, "my-lib==1.0.0\nMy_Lib>=1.1.0", "requirements.txt", 1).diff
    package = '{\n"dependencies":{\n"my-lib":"1.0.0"\n},\n"devDependencies":{"my-lib":"1.0.0"}\n}'
    assert not run(update, package, "package.json", 3).diff


def test_major_upgrade_explains_risk():
    result = run({"dependency": {"name": "lib", "version": "2.0.0"}}, "lib==1.0.0", "requirements.txt", 1)
    assert result.status == "unverified" and "major" in result.check_details["dependencies"].lower()


def test_package_lock_mismatch():
    reader = Mock(return_value=json.dumps({"packages":{"node_modules/lib":{"version":"1.0.0"}}}))
    result = run({"dependency":{"name":"lib","version":"1.1.0"}},
                 '{\n"dependencies":{\n"lib":"1.0.0"\n}}', "src/package.json", 3, reader)
    reader.assert_called_once_with("src/package-lock.json")
    assert result.status == "unverified" and "lockfile mismatch" in result.check_details["dependencies"].lower()


@pytest.mark.asyncio
async def test_two_files_are_reviewed_as_a_unit(monkeypatch):
    reader = Mock(return_value="def value():\n    return 10\n")
    result = paired(pair(), reader)
    reader.assert_called_once_with("pkg/util.py")
    assert "--- a/pkg/app.py" in result.diff and "--- a/pkg/util.py" in result.diff
    evaluate = Mock(return_value=("pass","primary passed"))
    monkeypatch.setattr(routes.evidence, "evaluate", evaluate)
    result = await routes._validate_candidates(result, "image", "pkg/app.py", "source")
    assert routes._to_response(result).status == "unverified"
    assert result.checks["project_tests"] == "skipped"
    evaluate.assert_not_called()


@pytest.mark.parametrize("reply", [
    pair("../other.py"), pair("pkg/tests/test_app.py"), pair("pkg/app.py"),
    pair(search="return 80"), pair(replace="return ("), pair(replace="return False"),
])
def test_invalid_companion_withholds_entire_patch(reply):
    reader = Mock(return_value="def value():\n    return 10\n\ndef hidden():\n    return 80\n")
    assert not paired(reply, reader).diff
    reader.assert_called_once_with("pkg/util.py")


@pytest.mark.parametrize("path,source,format_key", [
    ("config.json", '{"debug":true}', '"setting"'),
    ("requirements.txt", "lib==1.0.0", '"dependency"'),
    ("app.py", SOURCE, '"method"'),
    ("pkg/app.py", "from .util import value\ndef run(): return value()", '"companion"'),
])
def test_web_prompt_offers_relevant_strategy(path, source, format_key):
    from backend.AI_fix import deadline
    generate = Mock(return_value='{"action":"defer","reason":"wider edit required"}')
    with deadline.interactive(web=True):
        pipeline.run_fix_pipeline(full_code=source, file_path=path, models=["test"], generate=generate,
            max_repairs=1, read_related=lambda _: "def value(): return 42",
            finding={"start_line":len(source.splitlines())})
    if path.endswith(".py"):
        assert generate.call_count == 2
        assert '"replacement"' in generate.call_args_list[0].args[1][0]["content"]
        assert '"edits"' in generate.call_args.args[1][0]["content"]
    assert format_key in generate.call_args.args[1][0]["content"]


def test_structural_correction_after_unmatched_search():
    model = Mock(side_effect=[
        '{"edits":[{"search":"absent","replace":"return True"}]}',
        '{"method":{"name":"second","replace":"def second():\\n    return True"}}'])
    result = pipeline.run_fix_pipeline(full_code=SOURCE, file_path="app.py", models=["main"],
        max_repairs=1, finding=verification.FindingRef("CustomRules", "sample", "app.py", 5, 5), generate=model)
    assert result.diff and result.attempts == 2
    assert "method replacement" in model.call_args.args[1][-1]["content"].lower()


def test_disallow_configuration_script_changes_and_mixed_edits():
    package = '{\n "scripts": {\n  "lib": "1.0.0"\n }\n}'
    assert not run({"dependency":{"name":"lib","version":"2.0.0"}}, package, "package.json", 3).diff
    assert not run({"edits":[{"search":"1.0.0","replace":"2.0.0"}]}, package, "package.json", 3).diff


def test_companion_diff_is_applicable_as_one_patch(tmp_path):
    import subprocess
    reader = Mock(return_value="def value():\n    return 10\n")
    result = paired(pair(), reader)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/app.py").write_bytes(b"from .util import value\ndef run():\n    return False and value()\n")
    (tmp_path / "pkg/util.py").write_bytes(reader.return_value.encode())
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--check", "-"], input=result.diff.encode(),
                   cwd=tmp_path, check=True, capture_output=True)
