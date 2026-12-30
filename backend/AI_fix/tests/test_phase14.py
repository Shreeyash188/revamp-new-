"""Offline repository assertion fixtures. Never execute test strings."""
import json
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, verification, verification_policy
from backend.AI_fix.context import project
from backend.AI_fix.validation import expectations

PY = "def fee(n):\n    if n >= 9: return -1\n    else: return n"
JAVA = "class Fee {static int fee(int n){if(n>=9){return -1;}else{return n;}}}"
JS = "function fee(n){if(n>=9){return -1;}else{return n;}}"
TS = JS.replace("fee(n)", "fee(n:number)")
UNIT = "import unittest\nclass TestFees(unittest.TestCase):\n    def test_limit(self): self.assertEqual(fee(9),9)"
JTEST = "class FeeTest {void testLimit(){%s}}"


@pytest.mark.parametrize("path, source, suite", [
    ("fee.py", PY, UNIT),
    ("fee.py", PY, UNIT.replace("fee(9),9", "9,fee(9)")),
    ("fee.py", PY, "class TestPrice:\n    def test_total(self): assert fee(9)==9"),
    ("fee.py", PY, "def test_fee(): assert fee(9)==9"),
    ("Fee.java", JAVA, JTEST % "assert Fee.fee(9)==9;"),
    ("Fee.java", JAVA, JTEST % "assert 9==Fee.fee(9);"),
    ("Fee.java", JAVA, JTEST % "Assertions.assertEquals(Fee.fee(9),9);"),
    ("Fee.java", JAVA, JTEST % "assertEquals(9,Fee.fee(9));"),
    ("fee.js", JS, "assert.strictEqual(9,fee(9));"),
    ("fee.js", JS, "expect(9).toBe(fee(9));"),
    ("fee.ts", TS, "expect(fee(9)).toStrictEqual(9);"),
    ("fee.ts", TS, "assert.deepStrictEqual(fee(9),9);"),
])
def test_direct_assertion_variants(path, source, suite):
    detail = expectations.conflict_detail(source,path,"fee",suite)
    assert "equality" in detail and "9" not in detail
    assert not expectations.conflicts(source.replace(">=",">"),path,"fee",suite)
    assert not expectations.conflicts(source,path,"fee",suite.replace("fee(9)", "other(9)"))


@pytest.mark.parametrize("path,source,suite", [
    ("fee.py", PY, "@pytest.mark.skip\ndef test_skip(): assert fee(9)==9"),
    ("fee.py", PY, UNIT.replace("unittest.TestCase","Unrelated")),
    ("fee.py", PY, UNIT.replace("self.assertEqual","self.assertNotEqual")),
    ("fee.py", PY, UNIT.replace("fee(9)", "fee(dynamic())")),
    ("Fee.java", JAVA, JTEST % "assert Other.fee(9)==9;"),
    ("Fee.java", JAVA, JTEST % "assert Fee.fee(9)!=9;"),
    ("Fee.java", JAVA, "class T {@Disabled void off(){assertEquals(9,Fee.fee(9));}}"),
    ("Fee.java", JAVA, "class T {void t(){assertfee(9)==9;}}"),
    ("fee.py", PY, "def test_fee(fee): assert fee(9)==9"),
    ("fee.py", PY, "def test_fee():\n    fee = lambda n: n\n    assert fee(9)==9"),
    ("fee.py", PY, "@pytest.mark.parametrize('n', [(9,)])\ndef test_fee(n): assert fee(n)==9"),
    ("fee.ts", TS, "expect(fee(9)).not.toBe(9);"),
    ("fee.js", JS, "test.skip('disabled',()=>{expect(fee(9)).toBe(9);});"),
    ("fee.js", JS, "assert.strictEqual(fee(9),2+7);"),
])
def test_unsupported_is_not_a_conflict(path, source, suite):
    assert not expectations.conflicts(source,path,"fee",suite)


def test_skipped_tests_and_invalid_literals_do_not_hide_valid_examples():
    source = "function fee(n){return n;}"
    tests = "assert.strictEqual(fee(09),9); assert.strictEqual(fee(1),2);"
    assert expectations.conflicts(source, "fee.js","fee",tests)
    assert not expectations.conflicts(source,"fee.js","fee","assert.strictEqual(fee(09),7);")
    assert not expectations.conflicts(source,"fee.js","fee","test.skip('x',()=>{expect(fee(4)).toBe(9);});")


def test_local_assertion_paths_include_plain_java_only_when_safe():
    assert list(project.assertion_paths("Fee.java","java")) == ["FeeTest.java"]
    assert list(project.assertion_paths("../Fee.java","java")) == []
    assert list(project.assertion_paths("src/main/java/a/Fee.java","java")) == [
        "src/test/java/a/FeeTest.java","src/test/java/a/FeeTests.java"]
    assert list(project.assertion_paths("fee.py","python")) == ["tests/test_fee.py","test_fee.py"]


@pytest.mark.parametrize("language",["python","java","javascript","typescript"])
@pytest.mark.parametrize("family,variant,x,y,expected",[
    ("distance","endpoint",0,15,15), ("credits","endpoint",7,3,10),
    ("credits","threshold",7,4,-1), ("threshold","endpoint",14,1,15),
    ("booking","endpoint",2,12,24),
    ("postage","cap",8,3,26), ("postage","minimum",4,0,2),
    ("offset","upper",2,4,6), ("offset","lower",-2,4,2),
])
def test_supplemental_assertions_on_known_boundaries(language,family,variant,x,y,expected):
    from backend.AI_fix.evaluation import behavior
    _, _, variants = (behavior.HOLDOUT | behavior.FRESH)[family]
    assert behavior._grid_expected(family,x,y) == expected
    call = f"fee({x},{y})"
    examples = {
        "python": f"from unittest import TestCase\nclass TestFees(TestCase):\n    def test_limit(self): self.assertEqual({expected},{call})",
        "java": JTEST % f"assert Fee.{call} == {expected};",
        "javascript": f"assert.deepStrictEqual({expected},{call});",
        "typescript": f"expect({call}).toStrictEqual({expected});",
    }
    for version in (variant,"repair"):
        source = behavior._function(language,"fee",variants[version])
        if language == "java":
            source = "class Fee {\n"+source+"}"
        conflict = expectations.conflicts(source,behavior.FILES[language],"fee",examples[language])
        assert conflict == (version == variant)


@pytest.mark.parametrize("mode", ["repair","disabled","missing","timeout","malformed"])
def test_assertion_in_pipeline(monkeypatch,mode):
    monkeypatch.setattr(verification,"_custom_rules",lambda:[
        dict(id="sample",languages=["python"],pattern="if n < 0:")])
    source = "def fee(n):\n    if n < 0: return -1\n    return n\n"
    def read(path):
        if path != "tests/test_fee.py" or mode == "missing":
            return None
        if mode == "timeout":
            raise TimeoutError
        if mode == "malformed":
            return "def test_(:"
        return UNIT + "\n# PRIVATE_TEST"
    reader = Mock(side_effect=read)
    model = Mock(side_effect=[json.dumps({"edits":[dict(search="if n < 0:",
        replace=f"if n < 0 or n {op} 9:")]}) for op in (">=",">")])
    result = pipeline.run_fix_pipeline(full_code=source,file_path="fee.py",models=["fixture"],
        generate=model,read_related=reader,enforce_contract=True,max_repairs=int(mode!="disabled"),
        finding=verification.FindingRef("CustomRules","sample","fee.py",2,2))
    verification_policy.publish(result)
    assert result.diff and result.status=="unverified"
    assert model.call_count == (2 if mode=="repair" else 1)
    assert reader.call_count <= 2 and "PRIVATE_TEST" not in str(model.call_args_list)
    assert result.checks["source_contract"] == ("review_required" if mode=="disabled" else "pass")
    if mode=="repair":
        assert "n > 9" in result.candidate and "repository assertion" in str(model.call_args)

