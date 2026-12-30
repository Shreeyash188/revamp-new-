from threading import get_ident
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request
from sqlalchemy.dialects import postgresql

from backend.AI_fix import routes as ai_routes
from backend.database import config as db_config
from backend.scanning_repos import background_tasks, routes


SCAN_SHA = "a" * 40
OWNER = uuid4()
REPOSITORY = uuid4()
REQUEST = Request({"type": "http", "headers": []})


@pytest.mark.asyncio
@pytest.mark.parametrize("handler", [
    routes.get_scan_result_endpoint,
    routes.get_scan_status,
    routes.get_scan_summary,
    routes.delete_scan_endpoint,
])
async def test_scan_endpoints_require_scan_ownership(monkeypatch, handler):
    identity = AsyncMock(return_value="anonymous")
    monkeypatch.setattr(routes, "get_user_id", identity)
    live_result = Mock(return_value={"user_id": str(OWNER), "status": "completed"})
    monkeypatch.setattr(routes, "get_scan_result", live_result)
    delete = Mock(return_value=True)
    monkeypatch.setattr(routes, "delete_scan", delete)

    with pytest.raises(HTTPException) as error:
        await handler("scan", REQUEST)
    assert error.value.status_code == 401
    live_result.assert_not_called()

    identity.return_value = str(uuid4())
    with pytest.raises(HTTPException) as error:
        await handler("scan", REQUEST)
    assert error.value.status_code == 404
    delete.assert_not_called()

    identity.return_value = str(OWNER)
    assert await handler("scan", REQUEST) is not None


def fake_database(monkeypatch, **result_methods):
    execute = AsyncMock(return_value=SimpleNamespace(**result_methods))
    session = AsyncMock()
    session.__aenter__.return_value = SimpleNamespace(execute=execute)
    monkeypatch.setattr(db_config, "is_db_available", lambda: True)
    monkeypatch.setattr(db_config, "AsyncSessionLocal", lambda: session)
    return execute


@pytest.mark.asyncio
async def test_historical_scan_lookup_filters_by_owner(monkeypatch):
    monkeypatch.setattr(routes, "get_user_id", AsyncMock(return_value=str(OWNER)))
    monkeypatch.setattr(routes, "get_scan_result", Mock(return_value=None))
    execute = fake_database(monkeypatch, first=lambda: None)

    with pytest.raises(HTTPException) as error:
        await routes.get_scan_result_endpoint("historical-scan", REQUEST)

    assert error.value.status_code == 404
    compiled = execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "scan_history.user_id =" in str(compiled)
    assert OWNER in compiled.params.values()


def test_cache_query_requires_success_at_exact_checkout():
    query = routes._cacheable_scan_query(REPOSITORY, OWNER, SCAN_SHA)
    compiled = query.compile(dialect=postgresql.dialect())
    assert "scan_history.last_commit_sha =" in str(compiled)
    assert "scan_history.user_id =" in str(compiled)
    assert "scan_history.error_message IS NULL" in str(compiled)
    assert "scanned_commit" in compiled.params.values()
    assert list(compiled.params.values()).count(SCAN_SHA) == 2
    assert "completed" in compiled.params.values()


@pytest.mark.asyncio
async def test_worker_rejects_wrong_checkout_and_scanner_errors(monkeypatch):
    monkeypatch.setattr(background_tasks, "_scan_results", {})
    monkeypatch.setattr(background_tasks, "save_scan_to_db", AsyncMock(return_value=True))
    monkeypatch.setattr(background_tasks, "update_scan_status_in_db", AsyncMock())
    monkeypatch.setattr(background_tasks, "get_or_refresh_repo_clone", AsyncMock(return_value=("worktree", False, "")))
    read_commit = AsyncMock(return_value="b" * 40)
    monkeypatch.setattr(background_tasks, "_run_git", read_commit)
    monkeypatch.setattr(background_tasks, "get_dir_size", Mock(return_value=0))
    monkeypatch.setattr(background_tasks, "detect_languages", Mock(return_value={"python"}))
    scanner = Mock()
    scan_threads = []

    def simulate_timeout(**kwargs):
        scan_threads.append(get_ident())
        return [], "Required scanner timed out"

    scanner.return_value.scan.side_effect = simulate_timeout
    monkeypatch.setattr(background_tasks, "VulnerabilityScanner", scanner)
    complete = AsyncMock()
    fail = AsyncMock()
    monkeypatch.setattr(background_tasks, "complete_scan_in_db", complete)
    monkeypatch.setattr(background_tasks, "mark_scan_failed_in_db", fail)

    args = (str(OWNER), "session", "owner", "repo", "main", None, "semgrep", 1000, SCAN_SHA)
    await background_tasks.perform_scan("wrong-commit", *args)
    assert background_tasks.get_scan_result("wrong-commit")["status"] == "failed"
    scanner.assert_not_called()

    read_commit.return_value = SCAN_SHA
    await background_tasks.perform_scan("scanner-error", *args)
    assert len(scan_threads) == 1 and scan_threads[0] != get_ident()
    assert background_tasks.get_scan_result("scanner-error")["status"] == "failed"
    assert "Required scanner timed out" in fail.call_args.kwargs["error_message"]
    complete.assert_not_awaited()

    # A failed secondary tool must not discard another tool's results.
    from backend.scanning_repos.scanner_core import VulnerabilityScanner
    worker = VulnerabilityScanner("worktree", set())
    primary = SimpleNamespace(name="Semgrep", scan=Mock())
    secondary = SimpleNamespace(name="Bandit", scan=Mock(return_value=([], "private command output")))
    worker.scanners = [primary, secondary]
    monkeypatch.setattr(background_tasks, "VulnerabilityScanner", lambda *_: worker)
    sample = {"severity": "HIGH", "scanner": "Semgrep", "message": "fixture",
              "location": {"file": "fixture.py", "start_line": 4}}
    for label, rows in [("partial", [sample]), ("partial-empty", [])]:
        primary.scan.return_value = (rows, "")
        await background_tasks.perform_scan(label, *args)
        report = background_tasks.get_scan_result(label)
        assert report["status"] == "completed", report.get("error_message")
        assert report["total_issues"] == len(rows)
        assert "Bandit" in report["error_message"] and "private" not in report["error_message"]
        assert complete.call_args.kwargs["coverage_warning"] == report["error_message"]
        if rows:
            assert complete.call_args.kwargs["vulnerabilities"][0]["file_path"] == "fixture.py"
    primary.scan.side_effect = RuntimeError("unavailable")
    await background_tasks.perform_scan("all-failed", *args)
    assert background_tasks.get_scan_result("all-failed")["status"] == "failed"
    assert complete.await_count == 2
    primary.scan.side_effect = None
    secondary.scan.return_value = ([], "")
    await background_tasks.perform_scan("full", *args)
    assert complete.await_count == 3 and complete.call_args.kwargs["coverage_warning"] is None


@pytest.mark.asyncio
async def test_partial_report_saved_without_advancing_full_scan(monkeypatch):
    from backend.scanning_repos import storage, scan_statistics_updater
    from backend.scanning_repos.scan_policy import can_serve_cached_result

    record = SimpleNamespace(user_id=OWNER, repository_id=REPOSITORY, last_commit_sha=SCAN_SHA,
                             scan_metadata={}, id=uuid4())
    execute = fake_database(monkeypatch, scalar_one_or_none=lambda: record)
    db = db_config.AsyncSessionLocal().__aenter__.return_value
    db.commit, db.rollback, db.add = AsyncMock(), AsyncMock(), Mock()
    monkeypatch.setattr(storage, "is_db_available", lambda: True)
    monkeypatch.setattr(scan_statistics_updater, "update_scan_statistics", AsyncMock())
    warning = "Partial results. Bandit did not finish successfully. Coverage is incomplete."
    rows = [{"severity": "HIGH", "file_path": "demo.py", "start_line": 1, "message": "fixture"}]
    assert await storage.complete_scan_in_db("partial", rows, "Semgrep", ["python"], 5,
                                             coverage_warning=warning)
    assert record.status == "completed" and record.error_message == warning
    assert record.error_code == "PARTIAL_COVERAGE" and record.total_vulnerabilities == 1
    assert record.scan_metadata["scanned_commit"] == SCAN_SHA
    assert not can_serve_cached_result(SCAN_SHA, SCAN_SHA, vars(record))
    db.add.assert_called_once()
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()
    assert execute.await_count == 2  # No repository update or allowance deduction.


def fix_request():
    return ai_routes.AIFixRequest(
        scan_id="selected-scan", repo_owner="owner", repo_name="repo", file_path="test.py",
        vulnerability={
            "scanner": "Semgrep", "rule_id": "rule", "severity": "HIGH", "message": "finding",
            "vulnerability_type": "test", "location": {"file": "test.py", "start_line": 3, "end_line": 4},
        },
    )


@pytest.mark.asyncio
async def test_ai_finding_is_limited_to_the_selected_scan(monkeypatch):
    finding = SimpleNamespace(
        scanner_name="Semgrep", rule_id="rule", severity="HIGH", message="finding",
        vulnerability_type="test", file_path="test.py", start_line=3, end_line=4, cwe_ids=[], owasp_categories=[],
    )
    rows = [(finding, SCAN_SHA, {"scanned_commit": SCAN_SHA})]
    execute = fake_database(monkeypatch, all=lambda: rows)
    payload = fix_request()

    result = await ai_routes._authorize_and_load_finding(str(OWNER), payload)
    assert result["commit_sha"] == SCAN_SHA
    compiled = execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "scan_history.scan_id =" in str(compiled)
    assert "scan_history.user_id =" in str(compiled)
    assert payload.scan_id in compiled.params.values()
    assert OWNER in compiled.params.values()

    finding.file_path = "different.py"
    with pytest.raises(HTTPException) as error:
        await ai_routes._authorize_and_load_finding(str(OWNER), payload)
    assert error.value.status_code == 404

    finding.file_path = "test.py"
    rows[0] = (finding, SCAN_SHA, None)
    with pytest.raises(HTTPException) as error:
        await ai_routes._authorize_and_load_finding(str(OWNER), payload)
    assert error.value.status_code == 409


def test_ai_source_request_uses_the_commit_ref(monkeypatch):
    response = Mock(status_code=200)
    response.json.return_value = {"type": "file", "size": 4, "encoding": "base64", "content": "dGVzdA=="}
    get = Mock(return_value=response)
    monkeypatch.setattr(ai_routes.requests, "get", get)

    assert ai_routes.load_source("owner", "repo", "src/test.py", SCAN_SHA, "session") == "test"
    assert get.call_args.kwargs["params"] == {"ref": SCAN_SHA}
    response.status_code = 404
    with pytest.raises(HTTPException) as error:
        ai_routes.load_source("owner", "repo", "src/test.py", SCAN_SHA, "session")
    assert error.value.status_code == 404
    assert get.call_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("filename", ["app.py", "src/index.js"])
async def test_checkout_without_async_subprocess_support(tmp_path, monkeypatch, filename):
    import asyncio
    import subprocess
    from backend.scanning_repos.incremental_scanning import IncrementalEngine

    origin = tmp_path / "source repo"
    origin.mkdir()
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.setattr(background_tasks, "REPO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(side_effect=NotImplementedError))

    def git(*args):
        return subprocess.run(["git", *args], cwd=origin, capture_output=True,
                              text=True, check=True, timeout=15).stdout.strip()

    git("init", "-b", "main")
    target = origin / filename
    target.parent.mkdir(exist_ok=True)
    commits = []
    for value in (1, 2):
        target.write_text(f"x = {value}\n")
        git("add", filename)
        git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-m", "fixture")
        commits.append(git("rev-parse", "HEAD"))

    async def clone(token, owner, name, branch, path):
        git("clone", "--depth=1", origin.as_uri(), path)
        git("-C", path, "config", f"url.{origin.as_uri()}.insteadOf",
            "https://fixture@github.com/demo/project.git")
        return True, "local fixture"

    monkeypatch.setattr(background_tasks, "clone_github_repo", clone)
    for index, sha in enumerate(commits):
        path, cached, _ = await background_tasks.get_or_refresh_repo_clone(
            "fixture", "demo", "project", "main", sha, "local")
        assert cached == bool(index)
        assert await background_tasks._run_git(["rev-parse", "HEAD"], path, 10) == sha
    assert await IncrementalEngine("fixture")._local_git_diff(path, *commits) == {filename}


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [True, False])
async def test_git_errors_hide_credentials_and_keep_timeout(monkeypatch, timeout):
    import subprocess
    from backend.scanning_repos import git_runner

    url = "https://private-value@example.invalid/repo.git"
    args = ["fetch", url]
    caller = get_ident()

    def fake_run(command, **kwargs):
        assert get_ident() != caller
        assert kwargs["timeout"] == 15
        if timeout:
            raise subprocess.TimeoutExpired(command, 15)
        return subprocess.CompletedProcess(command, 1, stderr=url.encode())

    monkeypatch.setattr(git_runner.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="timed out after 15s" if timeout else "failed") as caught:
        await git_runner.run_git(args, ".", 15)
    assert "private-value" not in str(caught.value)
