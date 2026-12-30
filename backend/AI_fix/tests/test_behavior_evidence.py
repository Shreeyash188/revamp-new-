"""Use only synthetic data and temporary test modules. No user project execution."""
import json
import os
import py_compile
import subprocess
import sys
from types import SimpleNamespace

import pytest

from backend.AI_fix.validation import functional


@pytest.mark.parametrize("runner", ["pytest", "jest", "vitest"])
def test_unrelated_green_suite_is_incomplete(tmp_path, monkeypatch, runner):
    ext = ".py" if runner == "pytest" else ".js"
    expected = tmp_path / ("test_customer" + ext)
    (tmp_path / ("customer" + ext)).write_text("value = 1")
    expected.touch()
    report = tmp_path / "report"

    def run(*args, **kwargs):
        if runner == "pytest":
            report.write_text('<testsuite><testcase file="test_other.py" classname="other" name="ok"/></testsuite>')
        else:
            report.write_text(json.dumps(dict(success=True, numFailedTests=0, testResults=[
                dict(name="other.js", status="passed", assertionResults=[dict(status="passed", fullName="ok")])])))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", run)
    plan = dict(runner=runner, tests=[expected.name])
    assert functional.focused(tmp_path, tmp_path / ("customer" + ext), plan, report) == 21


def test_java_wrong_package_cannot_verify(tmp_path):
    source = tmp_path / "src/main/java/customer/Lookup.java"
    wrong = tmp_path / "src/test/java/inventory/LookupTest.java"
    wrong.parent.mkdir(parents=True)
    wrong.touch()
    (tmp_path / "pom.xml").touch()
    assert functional.discover(tmp_path, source) == (tmp_path, "pom.xml", None)


def test_java_report_requires_exact_package(tmp_path):
    report = tmp_path / "TEST-Lookup.xml"
    report.write_text('<testsuite><testcase classname="other.LookupTest" name="scope"/></testsuite>')
    assert functional.report_tests(tmp_path, "customer.LookupTest") == 21


@pytest.mark.parametrize("body,expected", [
    ("return [id for id, n, org in rows if n == name and org == scope]", 0),
    ("return []", 11),
    ("return [id for id, n, org in rows if n == name]", 11),
    ("return [id for id, n, org in rows if n == name and org != scope]", 11),
])
def test_customer_lookup_real_pytest(tmp_path, monkeypatch, body, expected):
    source = tmp_path / "customer.py"
    source.write_text("rows = [(17, 'Lee', 1), (18, \"O'Neil\", 1), (19, 'Lee', 2)]\n"
                      "def lookup(name, scope):\n    " + body + "\n")
    if "org !=" in body:
        # A same-size edit within one second can leave the old .pyc valid.
        original = source.read_bytes()
        source.write_bytes(original.replace(b"org !=", b"org =="))
        stamp = source.stat().st_mtime
        py_compile.compile(str(source), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        source.write_bytes(original)
        os.utime(source, (stamp, stamp))
    test = tmp_path / "test_lookup.py"
    test.write_text("""from customer import lookup
def test_known():
    assert lookup("Lee", 1) == [17]
def test_quote():
    assert lookup("O'Neil", 1) == [18]
def test_unknown():
    assert lookup("Unknown", 1) == []
def test_scope():
    assert lookup("Lee", 2) == [19]
""")
    # Use this interpreter on Windows, where python3 may be a Store alias.
    run = subprocess.run
    def local_python(command, **kwargs):
        assert command[:3] == ["python3", "-m", "pytest"]
        return run([sys.executable, *command[1:]], timeout=25, **kwargs)

    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setattr(subprocess, "run", local_python)
    plan = dict(runner="pytest", tests=[test.name])
    assert functional.focused(tmp_path, source, plan, tmp_path / "results.xml") == expected
