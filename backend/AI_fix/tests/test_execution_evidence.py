"""Execution comparisons use only reviewed fixtures authored in this file."""
import json
import subprocess
import sys
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, routes, verification_policy
from backend.AI_fix.validation import build, evidence, functional, isolation, local


@pytest.mark.parametrize("ext", ["js", "ts"])
def test_node_equivalent_and_broken_edits(tmp_path, ext):
    if not shutil.which("node"):
        pytest.skip("Node runtime absent")
    root = tmp_path / "project"
    root.mkdir()
    (root / "package.json").write_text(json.dumps({"type": "module", "scripts": {"test": "node --test"}}))
    name = "calc." + ext
    annotation = ": number" if ext == "ts" else ""
    signature = f"export function double(n{annotation})"
    original = signature + " {return n * 2}"
    (root / name).write_text(original)
    test = root / ("calc.test." + ext)
    code = ("import test from 'node:test'; import assert from 'node:assert/strict'; "
            f"import {{double}} from './{name}'; test('preserves value',()=>assert.equal(double(4),8));")
    test.write_text(code)
    candidate = tmp_path / name
    def compare():
        return local.verify(root, name, candidate, trusted=True)[0]
    candidate.write_text(signature + " {return n+n}")
    assert compare() == "pass"
    candidate.write_text(signature + " {return 0}")
    assert compare() == "fail"
    test.write_text(code.replace("double(4),8", "double(4),7"))
    assert compare() == "error"
    test.write_text(code.replace("test('preserves", "test.skip('preserves"))
    assert compare() == "skipped"
    test.write_text("// No collected cases")
    assert compare() != "pass"
    assert (root / name).read_text() == original


@pytest.mark.parametrize("runs,status", [
    ([23], "no_fix"), ([24], "unverified"), ([25], "unverified"), ([27], "unverified"),
    ([12], "unverified"), ([b"same", 12], "no_fix"), ([b"same", 13], "no_fix"),
    ([b"same", 26], "unverified"), ([b"same", 23], "no_fix"),
    ([b"same", b"different"], "unverified"), ([b"same", b"same"], "verified"),
])
@pytest.mark.asyncio
async def test_web_verdict_and_review_evidence(monkeypatch, runs, status):
    run = Mock(side_effect=runs)
    monkeypatch.setattr(isolation, "run", run)
    result = pipeline.FixResult(status="verified", diff="patch", candidate="candidate",
        checks=dict.fromkeys(verification_policy.REQUIRED, "pass"))
    response = routes._to_response(await routes._validate_candidates(result, "image", "x.ts", "original"))
    assert response.status == status and bool(response.diff) == (status != "no_fix")
    assert response.success == (status == "verified")
    assert response.verification_evidence["project_tests"]["required"]
    assert run.call_count == len(runs)
    inputs = [json.loads(c.args[1]) for c in run.call_args_list]
    assert inputs[0]["candidate"] is None
    if len(inputs) == 2:
        assert inputs[1]["candidate"] == "candidate" and inputs[1]["sha"] == inputs[0]["sha"]


def test_worker_runtime_is_mandatory(monkeypatch):
    monkeypatch.setattr(isolation.shutil, "which", lambda _: "docker")
    run = Mock(return_value=SimpleNamespace(returncode=125, stdout=b""))
    monkeypatch.setattr(isolation.subprocess, "run", run)
    monkeypatch.setenv("AI_FIX_WORKER_RUNTIME", "runc")
    assert isolation.run("image", b"fixture") == 27 and not run.called
    monkeypatch.setenv("AI_FIX_WORKER_RUNTIME", "runsc")
    assert isolation.run("image", b"fixture") == 27
    assert "--runtime=runsc" in run.call_args.args[0]
    assert set(run.call_args.kwargs["env"]) <= {"PATH", "SystemRoot"}


def test_no_automatic_package_build(tmp_path, monkeypatch):
    package = tmp_path / "package.json"
    package.write_text(json.dumps({"scripts": {"build": "never run this"}}))
    command = Mock()
    monkeypatch.setattr(functional.subprocess, "run", command)
    assert functional.checked_project(tmp_path, tmp_path / "x.js", {}, False) == 25
    (tmp_path / "tsconfig.json").touch()
    assert functional.checked_project(tmp_path, tmp_path / "x.ts", {}, False) == 24
    command.assert_not_called()


def test_approved_prechecks_and_patch_only_regression(tmp_path, monkeypatch):
    plan = dict(typecheck=["checker"], build=["builder"], tests=["existing"], regression_tests=["extra"])
    run = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(functional.subprocess, "run", run)
    focused = Mock(side_effect=[0, 0, 11])
    monkeypatch.setattr(functional, "focused", focused)
    for edited, expected in [(False, 0), (True, 13)]:
        assert functional.checked_project(tmp_path, tmp_path / "x.py", plan, edited) == expected
    assert [c.args[0] for c in run.call_args_list] == [["checker"], ["builder"]] * 2
    assert [c.args[2]["tests"] for c in focused.call_args_list] == [["existing"], ["existing"], ["extra"]]


def test_registry_fails_closed_for_duplicate_revision(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    key = "owner/project@" + "a"*40
    pair = json.dumps(key) + ":" + json.dumps("sha256:" + "b"*64)
    registry.write_text("{" + pair + "," + pair + "}")
    monkeypatch.setenv("AI_FIX_BUILD_REGISTRY", str(registry))
    monkeypatch.setenv("AI_FIX_BUILD", "1")
    assert build.snapshot("owner", "project", "a"*40) is None
    assert "registry_missing_or_invalid" in build.readiness()["issues"]


def test_worker_rejects_empty_or_unstructured_success(monkeypatch):
    monkeypatch.setattr(isolation.shutil, "which", lambda _: "docker")
    monkeypatch.setenv("AI_FIX_WORKER_RUNTIME", "runsc")
    for data in [b"", b"a"*64, b"a"*64+b":0", b"a"*64+b":1\nextra"]:
        monkeypatch.setattr(isolation.subprocess, "run", Mock(return_value=SimpleNamespace(returncode=0, stdout=data)))
        assert isolation.run("image", b"fixture") == 20


def test_worker_protocol_with_reviewed_node_fixture(tmp_path):
    """Run the actual worker program on this synthetic fixture, without Docker."""
    if not shutil.which("node"):
        pytest.skip("Node runtime absent")
    root = tmp_path / "snapshot"
    root.mkdir()
    original = "export function clamp(n) {return n}"
    (root / "calc.js").write_text(original)
    (root / "package.json").write_text('{"type":"module"}')
    prefix = ("import test from 'node:test'; import assert from 'node:assert/strict'; "
              "import {clamp} from './calc.js'; ")
    (root / "normal.test.js").write_text(prefix + "test('positive',()=>assert.equal(clamp(3),3));")
    (root / "extra.test.js").write_text(prefix + "test('negative',()=>assert.equal(clamp(-1),0));")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"calc.js":dict(runner="node", tests=["normal.test.js"],
                                               regression_tests=["extra.test.js"])}))
    script = ("from pathlib import Path; import sys; "
              "exec(compile(Path(sys.argv[1]).read_text(encoding='utf8'), 'worker', 'exec'), "
              "scope := {'__name__':'fixture'}); scope['__name__']='__main__'; "
              "sys.exit(scope['main'](*map(Path,sys.argv[2:])))")
    def run(edited, candidate=None, source=original):
        number = len(list(tmp_path.glob("work*")))
        result = subprocess.run([sys.executable, "-I", "-B", "-c", script, functional.__file__,
                                 tmp_path / f"work{number}", root, plan],
                                input=build.request("calc.js", source, candidate if edited else None),
                                capture_output=True, timeout=20)
        return result.returncode or result.stdout.strip()
    before = run(False)
    assert isinstance(before, bytes) and before.endswith(b":1")
    assert run(True, original.replace("return n", "return Math.max(n,0)")) == before
    assert run(True, original.replace("return n", "return n+0")) == 13
    assert run(True, original.replace("return n", "return 0")) == 11
    assert run(False, source="wrong revision") == 23
    assert (root / "calc.js").read_text() == original
