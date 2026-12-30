"""Offline phase 11 controls. All project sources here are authored fixtures."""
import shutil
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from backend.AI_fix import routes, verification as v
from backend.AI_fix.validation import contracts, local, functional


@pytest.mark.parametrize("ext,source,before,after,risk", [
    ("py", "def save(user):\n    authorize(user)\n    store(user)", "authorize", "log", "authorization"),
    ("java", "class A {void save(User u){checkPermission(u); db.save(u);}}", "db.save", "log.info", "side effect"),
    ("ts","function read(a:boolean,b:boolean){return a && b;}","&&","||","logical"),
    ("js","function read(a,b){return a - b;}","a - b","b - a","operand"),
    ("py","def permitted(a,b):\n    return a and b"," and "," or ","logical"),
    ("java","class A {boolean can(User u){return u.isAdmin();}}","isAdmin","isActive","authorization"),
    ("py","@require_login\ndef f(x):\n    return x","@require_login\n","","decorator"),
    ("java","class A {void set(int n){this.count = n;}}","this.count","this.other","assignment"),
])
def test_review_signals(ext,source,before,after,risk):
    result = contracts.check(source,source.replace(before,after),"A."+ext,2 if ext=="py" else 1)
    assert result.status == "review_required" and risk in result.detail


@pytest.mark.parametrize("ext,source,before,after,risk", [
    ("py", "def area(w,h): return w*h", "w*h", "w*h+2", "return calculation"),
    ("js", "function total(a,b){if(a+b>9)return 0;return a+b;}", "return a+b", "return a", "return calculation"),
    ("ts", "function net(a:number,b:number){return a-b;}", "a-b", "a+b", "return calculation"),
    ("java", "class A {int f(int n){if(n<2)return 0;return n;}}", "n<2", "n<2 && n>0", "guard"),
    ("py", "def f(n):\n    if n<2: return 0\n    return n", "n<2", "n<2 and n>0", "guard"),
])
def test_changed_result_or_weakened_guard(ext, source, before, after, risk):
    check = contracts.check(source, source.replace(before, after), "A."+ext, 1)
    assert check.status == "review_required" and risk in check.detail


@pytest.mark.parametrize("path, source, suite", [
    ("a.py", "def fee(z): return z+1", "def test_fee(): assert 9 == fee(9)"),
    ("a.js", "function fee(z){return z+1;}", "assert.strictEqual(fee(9),9);"),
    ("a.ts", "function fee(z:number){if(z<0){return 0;}return z+1;}", "expect(fee(9)).toBe(9);"),
    ("A.java", "class A {static int fee(int z){return z+1;}}",
     "class T {void testFee(){Assertions.assertEquals(9,A.fee(9));}}"),
])
def test_additional_repository_assertions(path, source, suite):
    from backend.AI_fix.validation import expectations
    assert expectations.conflicts(source, path, "fee", suite)
    assert not expectations.conflicts(source.replace("z+1", "z"), path, "fee", suite)
    assert not expectations.conflicts(source, path, "fee", suite.replace("fee(9)", "other(9)"))


@pytest.mark.parametrize("ext,source", [
    ("py", "def score(a,b):\n    if b<0:return 0\n    return a+0"),
    ("js", "function score(a,b){if(b<0)return 0;return a+0;}"),
])
def test_neutral_term_must_preserve_operand(ext, source):
    assert contracts.check(source, source.replace("a+0", "a"), "score."+ext, 1).ok
    result = contracts.check(source, source.replace("a+0", "b"), "score."+ext, 1)
    assert "return calculation" in result.detail


def test_boundary_after_many_examples():
    from backend.AI_fix.validation import expectations
    tests = "def test_fee():\n" + "".join(f"    assert fee({i}) == {i}\n" for i in range(41))
    assert expectations.conflicts("def fee(v):\n    if v>=40:return -1\n    return v", "fee.py", "fee", tests)


def test_parameterized_boundaries():
    from backend.AI_fix.validation import expectations
    source = "def price(count):\n    if count>=5:return -1\n    return count*3"
    tests = """@pytest.mark.parametrize("count, expected", [(4,12),(5,15),(6,-1)])
def test_price(count,expected):
    assert price(count) == expected
"""
    assert expectations.conflicts(source, "price.py", "price", tests)
    assert not expectations.conflicts(source.replace(">=", ">"), "price.py", "price", tests)
    assert not expectations.conflicts(source, "price.py", "price", tests.replace("(5,15)", "(get(),15)"))


# Supplemental repository examples, separate from the frozen single-assertion benchmark.
# Inputs are deliberately different from the benchmark's five runtime samples.
@pytest.mark.parametrize("language", ["python", "java", "javascript", "typescript"])
@pytest.mark.parametrize("family,examples", [
    ("distance", [(0, 13, 13), (-1, 13, -1), (14, 13, -1), (15, 13, -1), (2, 13, 11)]),
    ("credits", [(6, 4, 10), (6, 5, -1), (6, 3, 9), (6, -1, -1)]),
    ("threshold", [(11, 1, 12), (11, 0, -1), (-2, 1, -1), (0, 1, 1)]),
    ("booking", [(1, 8, 8), (2, 8, 16), (3, 8, -1), (0, 8, -1)]),
])
def test_supplemental_boundary_evidence(language, family, examples):
    from backend.AI_fix.evaluation import behavior
    from backend.AI_fix.validation import expectations
    samples, _, variants = behavior.HOLDOUT[family]
    assert not {s[:2] for s in samples}.intersection(s[:2] for s in examples)
    if language == "python":
        suite = "def test_edges():\n" + "".join(
            f"    assert charge({a},{b}) == {value}\n" for a,b,value in examples)
    elif language == "java":
        suite = "class Check {void testEdges(){" + "".join(
            f"Assertions.assertEquals({value},Bill.charge({a},{b}));" for a,b,value in examples) + "}}"
    else:
        suite = "".join(f"assert.strictEqual(charge({a},{b}),{value});" for a,b,value in examples)
    for variant, spec in variants.items():
        source = behavior._function(language, "charge", spec)
        if language == "java":
            source = "class Bill {" + source + "}"
        conflict = expectations.conflicts(source, behavior.FILES[language], "charge", suite)
        assert conflict == (variant != "repair"), (family, variant)


def test_optional_limit_review_on_real_fixture_diffs():
    """Provide explicit business limits to the browser. No inferred ground truth."""
    import json
    import subprocess
    from pathlib import Path
    from backend.AI_fix.evaluation import behavior
    from backend.AI_fix.guardrails import make_diff

    if not shutil.which("node"):
        pytest.skip("Node with TypeScript stripping required")
    limits = {"distance": ("x", "minimum", 0), "credits": ("x + y", "maximum", 10),
              "threshold": ("y", "minimum", 1), "booking": ("x", "maximum", 2)}
    cases = []
    for language, path in behavior.FILES.items():
        for family, (_, original, variants) in behavior.HOLDOUT.items():
            def source(spec):
                fn = behavior._function(language, "charge", spec)
                return "class Probe {\n" + fn + "}" if language == "java" else fn

            for name in ("repair", "endpoint", "threshold"):
                if name in variants:
                    diff = make_diff(source(original), source(variants[name]), path)
                    cases.append([diff, *limits[family], "match" if name == "repair" else "conflict"])
    assert len(cases) == 36
    script = """
import {boundaryChecks, compareLimit} from './client/src/lib/boundaryReview.ts';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
for (const [diff, expression, side, expected, verdict] of JSON.parse(readFileSync(0,'utf8'))) {
  const checks = boundaryChecks(diff);
  const check = checks.find(c => c.expression === expression && c.side === side);
  assert.ok(check, diff);
  const result = compareLimit(check, String(expected));
  assert.equal(result.status, verdict, diff);
  if (verdict === 'conflict') {
    const outside = side === 'minimum' ? result.witness < expected : result.witness > expected;
    assert.notEqual(result.rejected, outside, diff);
  }
}
"""
    subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", script],
                   input=json.dumps(cases), text=True, timeout=30, check=True,
                   cwd=Path(__file__).resolve().parents[3] / "frontend")


def test_python_compile_without_execution():
    assert v.check_syntax("return 1", "demo.py").status=="fail"
    assert v.check_syntax("raise RuntimeError('never run')","demo.py").ok


def test_trusted_standalone_java(tmp_path):
    if not shutil.which("javac") or not shutil.which("java"):
        pytest.skip("JDK required")
    root = tmp_path/"project"
    root.mkdir()
    original = "class Limit {static int apply(int x){return Math.max(x,0);}}"
    (root/"Limit.java").write_text(original)
    (root/"LimitTest.java").write_text(
        "class LimitTest {public static void main(String[] args){assert Limit.apply(-3)==0; assert Limit.apply(1)==1;}}")
    replacement = tmp_path/"candidate.java"
    for expr,expected in [("x < 0 ? 0 : x","pass"),("x","fail"),("missing","fail")]:
        replacement.write_text(original.replace("Math.max(x,0)",expr))
        status,detail = local.verify(root,"Limit.java",replacement,trusted=True)
        assert status==expected,detail
        if expr=="missing":
            assert "build" in detail
    assert (root/"Limit.java").read_text()==original and not list(root.glob("*.class"))


def test_no_standalone_java_without_actual_test(tmp_path):
    (tmp_path/"Limit.java").write_text("class Limit {}")
    assert functional.java_focused(tmp_path,tmp_path/"Limit.java",native=True)==21
    (tmp_path/"LimitTest.java").write_text(
        'class LimitTest {public static void main(String[] args){/* assert Limit.apply(1)==1; */'
        'String example="assert Limit.apply(1)==1;"; assert true;}}')
    assert functional.java_focused(tmp_path,tmp_path/"Limit.java",native=True)==21


def test_focused_python_rejects_bad_compile_even_when_test_skips_import(tmp_path):
    source = tmp_path / "demo.py"
    source.write_text("return 1")
    (tmp_path / "test_demo.py").write_text("def test_example(): assert True")
    plan = {"runner": "pytest", "tests": ["test_demo.py"]}
    assert functional.focused(tmp_path, source, plan, tmp_path / "report", native=True) == 10


@pytest.mark.parametrize("first", [routes.requests.Timeout(), routes.requests.ConnectionError(),
                                  Mock(status_code=502), Mock(status_code=503), Mock(status_code=504)])
def test_retry_pinned_get(monkeypatch,first):
    response=Mock(status_code=200,json=lambda:dict(type="file",path="Demo.java",encoding="base64",content="eA=="))
    get=Mock(side_effect=[first,response])
    monkeypatch.setattr(routes.requests,"get",get)
    assert routes.load_source("o","r","Demo.java","1"*40,"fixture")=="x"
    assert get.call_count==2
    assert all(c.kwargs["params"]=={"ref":"1"*40} and not c.kwargs["allow_redirects"] for c in get.call_args_list)


@pytest.mark.parametrize("status", [401,403,404,429])
def test_never_retry_auth_or_throttled(monkeypatch,status):
    get=Mock(return_value=Mock(status_code=status,raise_for_status=Mock(side_effect=routes.requests.HTTPError())))
    monkeypatch.setattr(routes.requests,"get",get)
    with pytest.raises(HTTPException):
        routes.load_source("o","r","Demo.java","1"*40,"fixture")
    get.assert_called_once()


def test_offline_retry_bounded(monkeypatch):
    get=Mock(side_effect=routes.requests.ConnectionError())
    monkeypatch.setattr(routes.requests,"get",get)
    with pytest.raises(HTTPException) as error:
        routes.load_source("o","r","Demo.java","1"*40,"fixture")
    assert error.value.status_code==502 and get.call_count==2
