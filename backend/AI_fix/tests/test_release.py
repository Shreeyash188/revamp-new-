"""Offline release checks. No remote builds or live provider access."""
import asyncio
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from backend.AI_fix import job_service, pipeline, routes, telemetry
from backend.AI_fix.cache import identity, results
from backend.AI_fix.evaluation import benchmark
from backend.AI_fix.guardrails import make_diff
from backend.AI_fix.providers import routing
from backend.AI_fix.validation import build, evidence, functional, isolation


def test_phase17_history_separates_scanner_outcomes(tmp_path):
    from backend.AI_fix.evaluation import readiness
    row = dict(case="case1", model="model", status="verified", seconds=2, error="private")
    (tmp_path / "provider_benchmark_results.jsonl").write_text(
        json.dumps(row) + "\ninvalid\n" + json.dumps(dict(row, status="no_fix")))
    history = readiness.history(tmp_path)
    assert history["attempts"] == 2 and history["invalid"] == 1
    assert history["legacy_verified"] == 1 and history["accuracy"] is None
    assert "private" not in json.dumps(history)


def test_phase17_fresh_cases():
    from backend.AI_fix.evaluation import behavior
    report = behavior.run(holdout=True)
    assert not report["approved"]
    for row in report["languages"].values():
        if row["status"] != "unavailable":
            assert row["status"] == "complete"
            assert row["correct"] == 4 and row["incorrect"] == 16
            assert row["baseline_failures"] == 0
            assert row["grid"]["candidate_outputs"] == 20 * 256
            assert row["grid"]["incorrect_candidates"] == 16
            assert 0 < row["grid"]["incorrect_outputs"] < 20 * 256
            assert 11 <= row["with_assertions"]["caught"] <= 16
            assert row["with_assertions"]["flagged_correct"] == 0


def test_phase18_no_optional_test_reads_on_failed_generation():
    reader = Mock(return_value=None)
    result = pipeline.run_fix_pipeline(full_code="def price(x):\n    return x\n",
        file_path="price.py", finding={"start_line":2}, read_related=reader,
        generate=Mock(return_value="invalid"), enforce_contract=True, max_repairs=0, models=["fixture"])
    assert result.status == "no_fix"
    reader.assert_not_called()


def test_phase18_mixed_concurrent_requests():
    from backend.AI_fix.evaluation import readiness
    report = readiness.load(12, 3)
    assert report["requests"] == 12 and not report["failures"]
    assert report["public"] == {"no_fix": 6, "unverified": 6}
    assert report["p95_ms"] >= report["p50_ms"] >= 0


@pytest.mark.parametrize("codes,status,visible", [
    ([0, 0], "verified", True), ([10], "unverified", True), ([21], "unverified", True),
    ([0, 10], "no_fix", False), ([0, 11], "no_fix", False), ([0, 20], "unverified", True)])
def test_build_gate(monkeypatch, codes, status, visible):
    runner = Mock(side_effect=[code or b"same-tests" for code in codes])
    monkeypatch.setattr(isolation, "run", runner)
    result = pipeline.FixResult(status="verified", diff="patch", fixed_code="candidate",
                                checks={name: "pass" for name in routes.verification_policy.REQUIRED})
    evidence.apply(result, *evidence.evaluate("image", "A.java", "old", "new", Mock()))
    response = routes._to_response(result)
    assert response.status == status and response.success == (status == "verified")
    assert bool(response.diff) == bool(response.fixed_code) == visible
    assert runner.call_count == len(codes)
    assert json.loads(runner.call_args_list[0].args[1])["candidate"] is None
    if len(codes) > 1:
        assert json.loads(runner.call_args.args[1])["candidate"] == "new"


def test_worker_isolation_and_unavailable(monkeypatch):
    monkeypatch.delenv("AI_FIX_BUILD", raising=False)
    assert not build.snapshot("owner", "repo", "a"*40)
    assert evidence.evaluate(None, "A.java", "", "", Mock())[0] == "skipped"
    monkeypatch.setattr(isolation.shutil, "which", lambda _: "docker")
    monkeypatch.setenv("AI_FIX_API_KEY", "must-not-leak")
    run = Mock(return_value=SimpleNamespace(returncode=0, stdout=b"a"*64))
    monkeypatch.setattr(isolation.subprocess, "run", run)
    isolation.run("image", b"data")
    cmd = run.call_args.args[0]
    assert {"--network=none", "--read-only", "--cap-drop=ALL", "--pull=never"} <= set(cmd)
    assert "AI_FIX_API_KEY" not in run.call_args.kwargs["env"] and "--volume" not in cmd


@pytest.mark.parametrize("config", ["pom.xml", "build.gradle", "build.gradle.kts"])
def test_detect_module_and_focused_tests(tmp_path, config):
    module = tmp_path / "app"
    test = module / "src/test/java/lib/DemoTest.java"
    test.parent.mkdir(parents=True)
    test.touch()
    (module / config).touch()
    assert functional.discover(tmp_path, module / "src/main/java/lib/Demo.java") == (module, config, test)


@pytest.mark.parametrize("newline", ["\r\n", "\n"])
@pytest.mark.parametrize("trailing", [False, True])
def test_git_applies_full_patch(tmp_path, newline, trailing):
    old = newline.join([str(i) for i in range(24)]) + newline*trailing
    new = old.replace("0"+newline, "zero"+newline, 1).replace("23", "last")
    patch = make_diff(old, new, "demo.txt")
    assert patch.count("--- a/") == patch.count("+++ b/") == 1
    file = tmp_path / "demo.txt"
    file.write_bytes(old.encode())
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", "-"], input=patch.encode(), cwd=tmp_path,
                   check=True, capture_output=True)
    assert file.read_bytes() == new.encode()


def test_comparison_and_review(monkeypatch, tmp_path):
    report = benchmark.replay()
    assert len(report["languages"]) == 5
    assert all(data["saved_edits_only"]["correct"] == 1 for data in report["languages"].values())
    cases = [dict(id="one", source="old", file="a.py", expected="new", complex=True)]
    reviewer = Mock(return_value=True)
    trial = benchmark.compare(cases, {"fake": lambda *_: dict(text="new", passed=False)}, reviewer)
    assert trial["languages"]["python"]["fake"]["correct"] == 0 and not reviewer.called
    models = ["first", "second"]
    path = tmp_path/"report.json"
    monkeypatch.setenv("AI_FIX_ROUTING", "1")
    monkeypatch.setenv("AI_FIX_REVIEWED_REPORT", str(path))
    assert routing.order(models, "python", "provider", False) == models
    first = dict(n=30, correct=24, seconds_per_correct=20, false_approvals=0)
    second = dict(first, seconds_per_correct=10)
    for size, expected in [(1, models), (30, models[::-1])]:
        second["n"] = size
        path.write_text(json.dumps(dict(approved=True, provider="provider", suite="paired", approved_models=models,
                                        versions=telemetry.versions(False),
                                        languages={"python": {"first": first, "second": second}})))
        assert routing.order(models, "python", "provider", False) == expected
        assert routing.order(models, "python", "other", False) == models


PAYLOAD = SimpleNamespace(scan_id="scan", repo_owner="o", repo_name="r", finding_id="id")
PREPARED = ("u", {"commit_sha": "a"*40, "rule_id": "r"}, {"models": ["one"]}, "source")
REQUEST = SimpleNamespace(query_params={})


def test_cache_identity(monkeypatch):
    def key(user="u", source="source", **changes):
        return identity.identity(PAYLOAD, (user, dict(PREPARED[1], **changes), PREPARED[2], source), False, None)
    assert len({key(), key("other"), key(source="other"), key(commit_sha="b"*40), key(rule_id="r2")}) == 5
    before = key()
    monkeypatch.setenv("AI_FIX_POLICY_VERSION", "new-test-version")
    assert key() != before


@pytest.mark.asyncio
async def test_verified_only_singleflight(monkeypatch):
    monkeypatch.setenv("AI_FIX_CACHE", "1")
    monkeypatch.setattr(results, "verified", results.Bounded(2, 30))
    good = routes._to_response(pipeline.FixResult(status="verified", diff="patch",
        checks=dict.fromkeys(routes.verification_policy.PUBLIC_REQUIRED, "pass")))
    generate = AsyncMock(side_effect=[routes.AIFixResponse(), good, good, good])
    monkeypatch.setattr(routes, "_generate", generate)

    async def get(request=REQUEST):
        return await routes._prepared_fix(PAYLOAD, request, PREPARED)

    assert not (await get()).success
    assert all(r.success for r in await asyncio.gather(get(), get(), get()))
    assert generate.await_count == 2
    await get(SimpleNamespace(query_params={"regenerate":"1"}))
    monkeypatch.setattr(results.verified, "get", Mock(side_effect=RuntimeError))
    await get()
    assert generate.await_count == 4


@pytest.mark.asyncio
async def test_queue_ownership_cancel_and_rejoin(monkeypatch):
    from backend.scanning_repos import routes as scanning
    monkeypatch.setenv("AI_FIX_ASYNC_JOBS", "1")
    monkeypatch.delenv("AI_FIX_JOB_PERSIST", raising=False)
    monkeypatch.setattr(routes, "_prepare", AsyncMock(return_value=PREPARED))
    monkeypatch.setattr(scanning, "get_user_id", AsyncMock(return_value="u"))
    wait = asyncio.Event()

    async def worker(*args):
        job_service.progress("generation", "sample")
        await wait.wait()
        return routes.AIFixResponse(status="no_fix")

    generate = AsyncMock(side_effect=worker)
    monkeypatch.setattr(routes, "_prepared_fix", generate)
    first = await routes.queue_fix_vulnerability(PAYLOAD, REQUEST)
    second = await routes.queue_fix_vulnerability(PAYLOAD, REQUEST)
    assert first["created"] and not second["created"] and second["job_id"] == first["job_id"]
    jid = first["job_id"]
    await asyncio.sleep(.02)
    assert (await routes.get_fix_job(jid, REQUEST))["attempts"] == 1
    scanning.get_user_id.return_value = "other"
    with pytest.raises(HTTPException) as denied:
        await routes.get_fix_job(jid, REQUEST)
    assert denied.value.status_code == 404
    scanning.get_user_id.return_value = "u"
    await routes.cancel_fix_job(jid, REQUEST)
    await asyncio.sleep(.02)
    assert (await routes.get_fix_job(jid, REQUEST))["stage"] == "cancelled"
    assert generate.await_count == 1
    wait.set()
    again = await routes.queue_fix_vulnerability(PAYLOAD, REQUEST)
    await job_service.tasks[again["job_id"]]
    assert (await routes.get_fix_job(again["job_id"], REQUEST))["result"]["status"] == "no_fix"


@pytest.mark.asyncio
async def test_feedback_uses_owned_evidence(monkeypatch):
    from backend.scanning_repos import routes as scanning
    monkeypatch.setattr(scanning, "get_user_id", AsyncMock(return_value="owner"))
    append = Mock()
    monkeypatch.setattr(routes, "_append_eval_record", append)
    payload = routes.FixFeedbackRequest(repo_owner="o", repo_name="r", file_path="demo", rule_id="r",
                                        fix_id="candidate", model_used="wrong", accepted=True)
    with pytest.raises(HTTPException):
        await routes.record_fix_feedback(payload, REQUEST)
    results.receipts.put(("owner", "candidate"), dict(model_used="actual", fix_id="candidate", attempts=2))
    await routes.record_fix_feedback(payload, REQUEST)
    assert append.call_args.args[0]["model_used"] == "actual"


@pytest.mark.asyncio
async def test_durable_restart_and_cancel(monkeypatch):
    # Exercise the same tables and conditional writes with an in-memory SQL adapter.
    import sqlite3
    from pathlib import Path

    db = sqlite3.connect(":memory:")
    db.executescript((Path(job_service.__file__).with_name("job_schema.sql")).read_text())

    async def execute(statement, **params):
        query = statement.replace("OFFSET :count", "LIMIT -1 OFFSET :count")
        row = db.execute(query, params).fetchone()
        db.commit()
        return row[0] if row else None

    monkeypatch.setattr(job_service, "query", execute)
    monkeypatch.setenv("AI_FIX_JOB_PERSIST", "1")
    original, _ = await job_service.create("u", "key")
    joined, created = await job_service.create("u", "key")
    assert not created and original.job_id == joined.job_id
    assert not await job_service.owned(original.job_id, "other")
    original.stage = "done"
    original.result = {"fix_id": "example"}
    await job_service.save(original)
    recovered = await job_service.owned(original.job_id, "u")
    assert recovered.result == original.result
    next_job, created = await job_service.create("u", "key")
    assert created
    cancelled = await job_service.owned(next_job.job_id, "u")
    cancelled.stage = "cancelled"
    await job_service.save(cancelled)
    next_job.stage = "done"
    await job_service.save(next_job)
    assert (await job_service.owned(next_job.job_id, "u")).stage == "cancelled"
    db.close()

def test_changed_test_set_is_incomplete(tmp_path, capsys, monkeypatch):
    report = tmp_path / "TEST-demo.xml"
    fingerprints = []
    for names in (["first", "second"], ["first"]):
        report.write_text("<testsuite>" + "".join(
            f'<testcase classname="p.DemoTest" name="{name}"/>' for name in names) + "</testsuite>")
        assert functional.report_tests(tmp_path, "p.DemoTest") == 0
        fingerprints.append(capsys.readouterr().out.strip().encode())
    monkeypatch.setattr(isolation, "run", Mock(side_effect=fingerprints))
    assert evidence.evaluate("image", "A.java", "old", "new", Mock())[0] == "error"
    report.write_text('<testsuite><testcase classname="p.DemoTest"><skipped/></testcase></testsuite>')
    assert functional.report_tests(tmp_path, "p.DemoTest") == 21


def test_no_patch_has_source_free_guidance():
    finding = dict(file_path="Demo.java", start_line=45, rule_id="r", cwe=["CWE-89"])
    result = pipeline.FixResult(error="AI generation blocked by source protection")
    response = routes._to_response(result, finding)
    assert not response.success and not response.diff and not response.fixed_code
    assert "PreparedStatement" in response.fix_explanation and "45" in response.fix_explanation
    assert not response.verification_complete



def test_java_deserialization_guidance_without_framework_metadata():
    finding = dict(file_path="Decode.java", start_line=43, cwe=["CWE-502"])
    response = routes._to_response(pipeline.FixResult(error="Model timed out"), finding)
    assert "ObjectInputStream" in response.fix_explanation and "line 43" in response.fix_explanation
    assert "pickle" not in response.fix_explanation and not response.diff and not response.success



@pytest.mark.parametrize("path,source", [
    ("dashboard/templates.py", "import jinja2\nengine = jinja2.Environment(loader=jinja2.DictLoader({\"index.html\": \"Hi {{ name }}\"}), autoescape=False)\n"),
    ("reporting/render.py", "import jinja2\ndef env():\n    return jinja2.Environment(\n        loader=jinja2.DictLoader({\"index.html\": \"Hi {{ name }}\"}),\n        autoescape=False,\n    )\n"),
])
def test_local_jinja_repair_on_independent_application_layouts(path, source, monkeypatch):
    import jinja2
    from backend.AI_fix import verification
    from backend.AI_fix.repair.local import JINJA_AUTOESCAPE

    line = next(i for i, text in enumerate(source.splitlines(), 1) if "autoescape=False" in text)

    def scan(text, *_args, **_kwargs):
        return [{"line": line, "rule_id": JINJA_AUTOESCAPE}] if "autoescape=False" in text else []

    monkeypatch.setattr(verification, "semgrep_findings", scan)
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "unrelated", "languages": ["python"], "pattern": "unused_fixture_marker"},
    ])
    provider = Mock()
    with pipeline.deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(full_code=source, file_path=path, finding=verification.FindingRef(
            "Semgrep", JINJA_AUTOESCAPE, path, line, line), generate=provider,
            models=["mock"], verify_external_scanner=True)
    assert result.status == "verified" and result.model_used == "Local repair"
    assert result.attempts == 0 and not provider.called
    namespace = {"jinja2": jinja2}
    assert result.candidate == source.replace("autoescape=False", "autoescape=True")
    exec(result.candidate, namespace)  # Execute only this test's fixed synthetic fixture.
    env = namespace["engine"] if "engine" in namespace else namespace["env"]()
    assert env.get_template("index.html").render(name="Reader") == "Hi Reader"
    assert env.get_template("index.html").render(name="<literal>") == "Hi &lt;literal&gt;"


@pytest.mark.parametrize("source,line", [
    ("import jinja2\ndef env(jinja2):\n    return jinja2.Environment(autoescape=False)\n", 3),
    ("import jinja2\na = jinja2.Environment(autoescape=setting)\n", 2),
    ("import jinja2\na = jinja2.Environment(autoescape=False); b = jinja2.Environment(autoescape=False)\n", 2),
])
def test_local_repair_defers_when_binding_or_target_is_unclear(source, line):
    from backend.AI_fix.repair import local
    finding = pipeline.FindingRef("Semgrep", local.JINJA_AUTOESCAPE, "app.py", line, line)
    assert local.candidate(source, "app.py", finding) is None


@pytest.mark.parametrize("path,api", [
    ("storage/Download.java", "java.nio.file.Path"),
    ("reports/read.py", "pathlib"),
    ("files/serve.ts", "path.relative"),
])
def test_path_traversal_guidance_uses_target_language(path, api):
    finding = dict(file_path=path, start_line=4, cwe=["CWE-22"])
    text = routes._manual_guidance(finding)
    assert api in text and "trusted root" in text



def test_sql_fix_can_update_both_ends_of_one_java_method(monkeypatch):
    from backend.AI_fix import verification
    target = "        String sql = queryFromInput(input);"
    sink = "        return execute(sql);"
    source = "class Reports {\n    Object fetch(String input) {\n" + target + "\n"
    source += "".join(f"        // existing formatting {i}\n" for i in range(39))
    source += sink + "\n    }\n    Object unrelated() { return 42; }\n}\n"
    edits = [
        dict(search=target, replace='        String sql = "SELECT * FROM reports WHERE label = ?";'),
        dict(search=sink, replace="        return executeBound(sql, input);"),
    ]
    ref = verification.FindingRef("CustomRules", "sql-fixture", "reports/Reports.java", 3, 3)
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "sql-fixture", "languages": ["java"], "pattern": "queryFromInput"},
    ])

    def trial(mode, changes):
        monkeypatch.setenv("AI_FIX_GENERATION_MODE", mode)
        with pipeline.deadline.interactive(web=True):
            return pipeline.run_fix_pipeline(full_code=source, file_path=ref.file_path, finding=ref,
                models=["fixture"], generate=lambda *_: json.dumps({"edits": changes}), max_repairs=0)

    assert trial("balanced", edits).error == "change outside the flagged region"
    assert trial("simple", edits).status == "verified"
    unrelated = dict(search="return 42", replace="return 43")
    assert trial("simple", edits + [unrelated]).status == "no_fix"


@pytest.mark.parametrize("state,expected", [
    ("pass", "verified"), ("fail", "no_fix"), ("timeout", "unverified"),
    ("error", "unverified"), (None, "unverified"),
])
@pytest.mark.asyncio
async def test_public_verdict_and_cache(monkeypatch, state, expected):
    monkeypatch.setenv("AI_FIX_CACHE", "1")
    cache = results.Bounded(2, 30)
    monkeypatch.setattr(results, "verified", cache)
    checks = dict.fromkeys(routes.verification_policy.REQUIRED, "pass")
    if state:
        checks["project_tests"] = state
    response = routes._to_response(pipeline.FixResult(status="verified", diff="patch",
        fixed_code="new", original_code="old", candidate="new", checks=checks))
    key, _ = routes._scope(PAYLOAD, PREPARED)
    cache.put(key, routes.AIFixResponse(status="verified", success=True, diff="stale",
                                       verification_complete=True, verification_level="verified"))
    generate = AsyncMock(return_value=response)
    monkeypatch.setattr(routes, "_generate", generate)
    for _ in range(2):
        result = await routes._prepared_fix(PAYLOAD, REQUEST, PREPARED)
        assert result.status == expected and result.diff != "stale"
        assert bool(result.fixed_code) == bool(result.diff) == (expected != "no_fix")
        assert result.success == (expected == "verified")
    assert generate.await_count == (1 if state == "pass" else 2)


@pytest.mark.parametrize("runner,ext", [("pytest", ".py"), ("jest", ".js"), ("vitest", ".ts")])
def test_focused_reports(tmp_path, runner, ext, monkeypatch, capsys):
    (tmp_path / ("customer" + ext)).write_text("value = 1")
    test = tmp_path / ("customer.test" + ext)
    test.touch()
    report = tmp_path / "report"

    def run(command, **kwargs):
        assert test.name in command and kwargs["cwd"] == tmp_path
        if runner == "pytest":
            report.write_text('<testsuite><testcase file="customer.test.py" classname="lookup" name="scope"/></testsuite>')
        else:
            report.write_text(json.dumps(dict(success=True, numFailedTests=0, testResults=[
                dict(name=test.name, status="passed", assertionResults=[dict(status="passed", fullName="scope")])])))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(functional.subprocess, "run", run)
    plan = dict(runner=runner, tests=[test.name])
    assert functional.focused(tmp_path, tmp_path / ("customer" + ext), plan, report) == 0
    assert len(capsys.readouterr().out.strip()) == 64
    assert functional.focused(tmp_path, test, plan, report) == 21


@pytest.mark.asyncio
async def test_old_job_cannot_restore_previous_verdict(monkeypatch):
    job = job_service.FixJob("old", "owner", "key", stage="done", result={"status": "verified"})
    monkeypatch.setattr(routes, "_owned_job", AsyncMock(return_value=job))
    with pytest.raises(HTTPException) as expired:
        await routes.get_fix_job("old", REQUEST)
    assert expired.value.status_code == 410
