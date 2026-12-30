import pytest

from backend.AI_fix.validation import contracts


@pytest.mark.parametrize("path,source,test", [
    ("price.py", "def limit(x, y):\n    if x >= y: return -1\n    return x",
     "def test_limit():\n    assert limit(5, 5) == 5"),
    ("price.js", "function limit(x,y){if(x >= y) return -1; return x;}",
     "test('limit', () => {expect(limit(5,5)).toBe(5);});"),
    ("price.ts", "function limit(x:number,y:number){if(x >= y) return -1; return x;}",
     "test('limit', () => {expect(limit(5,5)).toEqual(5);});"),
    ("Price.java", "class Price {int limit(int x,int y){if(x >= y) return -1; return x;}}",
     "class PriceTest {void testLimit(){assertEquals(5, limit(5,5));}}"),
])
def test_pinned_expectations(path, source, test):
    from backend.AI_fix.validation import expectations
    assert expectations.conflicts(source, path, "limit", test)
    assert not expectations.conflicts(source.replace(">=", ">"), path, "limit", test)
    assert not expectations.conflicts(source, path, "limit", test.replace("5,5", "other(),5").replace("5, 5", "other(), 5"))


def test_pinned_evidence_reaches_retry(monkeypatch):
    import json
    from unittest.mock import Mock
    from backend.AI_fix import pipeline, verification
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        dict(id="sample", languages=["python"], pattern="if x < 0:")])
    source = "def limit(x, y):\n    if x < 0: return -1\n    return x\n"
    reader = Mock(side_effect=lambda p: "def test_limit():\n    assert limit(5, 5) == 5" if p == "tests/test_price.py" else None)
    model = Mock(side_effect=[json.dumps({"edits":[{"search":"if x < 0:", "replace":f"if x < 0 or x {op} y:"}]})
                              for op in (">=", ">")])
    result = pipeline.run_fix_pipeline(full_code=source, file_path="price.py", models=["fixture"],
        generate=model, read_related=reader, enforce_contract=True, max_repairs=1,
        finding=verification.FindingRef("CustomRules","sample","price.py",2,2))
    assert model.call_count == 2 and "repository assertion" in str(model.call_args)
    assert "x > y" in result.candidate and result.checks["source_contract"] == "pass"


def test_behavior_matrix():
    from backend.AI_fix.evaluation import behavior
    report = behavior.run()
    assert not report["approved"]
    assert set(report["languages"]) == {"python", "java", "javascript", "typescript"}
    for row in report["languages"].values():
        if row.get("status") == "unavailable":
            continue
        assert row["status"] == "complete", row
        assert row["correct"] == 3 and row["incorrect"] == 12
        assert row["missed"] + row["caught"] == row["incorrect"]
        assert row["caught"] >= 10 and row["flagged_correct"] == 0
        assert row["with_assertions"] == {"caught": 12, "flagged_correct": 0}
        by_case = {case["case"]: case["errors"] for case in row["cases"]}
        assert all(not errors for name, errors in by_case.items() if name.endswith("/repair"))
        assert any(e["actual"] == -2 for e in by_case["balance/lost_guard"])
        assert row["baseline_failures"] == 0
    assert report["languages"]["python"]["status"] == "complete"


def test_missing_runtime_does_not_count_as_pass(monkeypatch):
    from backend.AI_fix.evaluation import behavior
    monkeypatch.setattr(behavior.shutil, "which", lambda name: None)
    result = behavior.run()
    assert result["languages"]["java"] == {"status": "unavailable"}
    assert not result["complete"]


def test_behavior_baseline_mismatch_invalidates_counts(monkeypatch):
    from backend.AI_fix.evaluation import behavior
    rows = [("sample", "baseline", [(1, 2, 3, 4)], None, None)]
    monkeypatch.setattr(behavior, "_execute", lambda *_: (rows, iter([4])))
    assert behavior._score("python", []) == dict(status="invalid_baseline", baseline_failures=1)


@pytest.mark.parametrize("file,old,new,reason", [
    ("a.py", "return save(x)", "return save(1) # x", "parameter"),
    ("a.py", "if x: save(x)", "save(x)", "condition"),
    ("a.py", "return save(x)", "save(x)", "return"),
    ("a.py", "try: save(x)\n    except Error: log()", "save(x)", "exception"),
    ("a.py", "audit(x)\n    return save(x)", "return save(x)", "operation"),
    ("a.py", "return x > 0", "return x <= 0", "comparison"),
    ("a.py", "return allowed(x) and save(x)", "return save(x)", "condition"),
    ("a.js", "function f(x){return save(x)}", "function f(x){return save(obj.x)}", "parameter"),
    ("a.ts", "function f(x:number){if(x) log(x)}", "function f(x:number){log(x)}", "condition"),
    ("A.java", "class A {int f(int x){return save(x);}}", "class A {int f(int x){return save(1);}}", "parameter"),
])
def test_manual_review(file, old, new, reason):
    prefix = "def f(x):\n    " if file.endswith(".py") else ""
    result = contracts.check(prefix + old, prefix + new, file, 1)
    assert result.status == "review_required" and reason in result.detail


def test_unrelated():
    original = "def f(x): return save(x)\ndef other(): return 1"
    edit = original.replace("save(x)", "save(clean(x))")
    assert contracts.check(original, edit, "a.py", 1).ok
    assert "unrelated" in contracts.check(original, edit.replace("1", "2"), "a.py", 1).detail


@pytest.mark.parametrize("second", ["x * y", None, "x + y"])
def test_semantic_retry(monkeypatch, second):
    import json
    from unittest.mock import Mock
    from backend.AI_fix import pipeline, verification, verification_policy
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        dict(id="sample", languages=["python"], pattern="x < 0")])
    old = "if x < 0: return -1\n    return x * y"
    def reply(expr):
        return json.dumps({"edits": [{"search": old, "replace": "if x <= 0: return -1\n    return " + expr}]})
    model = Mock(side_effect=[reply("x + y"), reply(second) if second else ""])
    result = pipeline.run_fix_pipeline(
        full_code="def total(x, y):\n    " + old + "\n", file_path="price.py",
        models=["fixture"], generate=model, enforce_contract=True, max_repairs=1,
        finding=verification.FindingRef("CustomRules", "sample", "price.py", 2, 2))
    assert model.call_count == 2 and "arithmetic" in str(model.call_args)
    assert result.checks["source_contract"] == ("pass" if second == "x * y" else "review_required")
    assert result.candidate.endswith("return " + (second or "x + y") + "\n")
    verification_policy.publish(result)
    assert result.status == "unverified"


@pytest.mark.parametrize("parallel,limit,expected", [(False, 0, 1), (False, 1, 2), (True, 1, 3)])
def test_semantic_web_budget(monkeypatch, parallel, limit, expected):
    import json
    from unittest.mock import Mock
    from backend.AI_fix import deadline, pipeline, verification
    monkeypatch.setenv("AI_FIX_PARALLEL_GENERATION", "1" if parallel else "0")
    monkeypatch.setattr(verification, "_custom_rules", lambda: [
        dict(id="sample", languages=["python"], pattern="x < 0")])
    old = "if x < 0: return -1\n    return x * y"
    def reply(expr):
        return json.dumps({"edits": [{"search": old, "replace": "if x <= 0: return -1\n    return " + expr}]})
    primary = Mock(side_effect=[reply("x + y"), reply("x * y")])
    backup = Mock(return_value=reply("x - y" if parallel else "x * y"))
    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code="def total(x, y):\n    " + old + "\n", file_path="price.py",
            models=["primary"], generate=primary, enforce_contract=True, max_repairs=limit,
            fallback_provider=("backup", backup), multi_model_repair=True, cwe="CWE-22",
            finding=verification.FindingRef("CustomRules", "sample", "price.py", 2, 2))
    assert primary.call_count + backup.call_count == expected
    assert result.checks["source_contract"] == ("pass" if limit else "review_required")
    if limit:
        assert "arithmetic" in str((primary if parallel else backup).call_args)


def test_native(tmp_path):
    from backend.AI_fix.validation.local import verify
    root = tmp_path / "project"
    root.mkdir()
    source = root / "calc.py"
    source.write_text("def answer(): return 42")
    test = root / "test_calc.py"
    test.write_text("from calc import answer\ndef test_answer(): assert answer() == 42")
    candidate = tmp_path / "review.py"
    candidate.write_text("def answer(): return 43")
    with pytest.raises(ValueError):
        verify(root, "calc.py", candidate)
    with pytest.raises(ValueError):
        verify(root, "../review.py", candidate, trusted=True)
    def run():
        return verify(root, "calc.py", candidate, trusted=True)[0]
    assert run() == "fail"
    candidate.write_text("def answer(): return 40+2")
    assert run() == "pass"
    assert source.read_text() == "def answer(): return 42"
    test.write_text("def test_answer(): assert False")
    assert run() == "error"
    test.unlink()
    assert run() == "skipped"


@pytest.mark.parametrize("runner,entry", [("jest", "jest/bin/jest.js"), ("vitest", "vitest/vitest.mjs")])
def test_node_reports_compare_across_copies(tmp_path, monkeypatch, runner, entry):
    import json
    from pathlib import Path
    from subprocess import CompletedProcess
    from backend.AI_fix.validation import local

    project = tmp_path / "app"
    executable = project / "node_modules" / entry
    executable.parent.mkdir(parents=True)
    executable.touch()
    for name in ("calc.js", "calc.test.js"):
        (project / name).touch()
    edit = tmp_path / "review.js"
    edit.touch()
    monkeypatch.setenv("SECRET_TEST_VALUE", "excluded")

    def fake(command, cwd, env, timeout, **kwargs):
        assert "SECRET_TEST_VALUE" not in env
        assert command[:2] == ["node", str(cwd / "node_modules" / entry)]
        report = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--outputFile=")))
        report.write_text(json.dumps(dict(success=True, numFailedTests=0, testResults=[
            dict(name=str(cwd / "calc.test.js"), status="passed",
                 assertionResults=[dict(status="passed", fullName="sum")])])))
        return CompletedProcess(command, 0)

    monkeypatch.setattr(local.functional.subprocess, "run", fake)
    assert local.verify(project, "calc.js", edit, trusted=True)[0] == "pass"


@pytest.mark.parametrize("tool,config", [("mvn", "pom.xml"), ("gradle", "build.gradle")])
def test_java_native_offline(tmp_path, monkeypatch, tool, config):
    from subprocess import CompletedProcess
    from backend.AI_fix.validation import local

    root = tmp_path / "app"
    source = "src/main/java/Calc.java"
    for name in (source, "src/test/java/CalcTest.java", config):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    edit = tmp_path / "review.java"
    edit.touch()

    def fake(command, cwd=None, **kwargs):
        if cwd:
            assert command[0] == tool and ("-o" in command or "--offline" in command)
            if "test" in command:
                reports = cwd / ("target/surefire-reports" if tool == "mvn" else "build/test-results/test")
                reports.mkdir(parents=True)
                (reports / "TEST-CalcTest.xml").write_text(
                    '<testsuite><testcase classname="CalcTest" name="sum"/></testsuite>')
        return CompletedProcess(command, 0)

    monkeypatch.setattr(local.functional.shutil, "which", lambda name: name)
    monkeypatch.setattr(local.functional.subprocess, "run", fake)
    assert local.verify(root, source, edit, trusted=True)[0] == "pass"
