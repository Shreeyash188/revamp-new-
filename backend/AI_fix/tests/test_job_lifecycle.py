import asyncio
import subprocess
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from fastapi import HTTPException

from backend.AI_fix import deadline, jobs, job_service, pipeline, routes
from backend.AI_fix.evaluation import scale
from backend.AI_fix.validation import isolation


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.delenv("AI_FIX_JOB_PERSIST", raising=False)
    monkeypatch.delenv("AI_FIX_ASYNC_JOBS", raising=False)
    monkeypatch.setattr(job_service, "job_store", jobs.FixJobStore(max_count=2))


def test_transition_guards():
    job = jobs.FixJob("id", "owner", "key")
    for bad in ["testing", "unknown", "done"]:
        with pytest.raises(ValueError):
            job.transition(bad)
    assert job.transition("retrieval")
    assert job.transition("cancelled")
    assert not job.transition("done", result={"status": "verified"})
    assert job.result is None and job.stages == ["authorization", "queued", "retrieval", "cancelled"]


@pytest.mark.asyncio
async def test_active_capacity_and_expiry():
    first, _ = await job_service.create("a", "key")
    second, _ = await job_service.create("b", "key")
    assert (await job_service.create("a", "key")) == (first, False)
    with pytest.raises(HTTPException) as error:
        await job_service.create("c", "key")
    assert error.value.status_code == 503
    assert await job_service.owned(second.job_id, "b") is second
    first.updated_at -= deadline.JOB_STALE + 1
    assert (await job_service.owned(first.job_id, "a")).stage == "failed"
    assert (await job_service.create("c", "key"))[1]
    assert not await job_service.owned(first.job_id, "a")


@pytest.mark.asyncio
async def test_claim_precedes_source_and_duplicate_rejoins(monkeypatch):
    payload = SimpleNamespace(repo_name="r", repo_owner="o", scan_id="s", finding_id="f")
    request = SimpleNamespace(cookies={"github_access_token": "fixture"}, query_params={})
    finding = dict(commit_sha="a"*40, file_path="x.py", rule_id="sample")
    from backend.scanning_repos import routes as scanning
    monkeypatch.setattr(scanning, "get_user_id", AsyncMock(return_value="owner"))
    authorize = AsyncMock(return_value=finding)
    monkeypatch.setattr(routes, "_authorize_and_load_finding", authorize)
    monkeypatch.setattr(routes, "get_settings", lambda: dict(models=["mock"], base_url="https://test.invalid"))
    ready = asyncio.Event()
    async def source(*args):
        await ready.wait()
        return "source"
    read = AsyncMock(side_effect=source)
    monkeypatch.setattr(routes, "_source", read)
    generate = AsyncMock(return_value=routes.AIFixResponse(status="no_fix"))
    monkeypatch.setattr(routes, "_prepared_fix", generate)
    one = await routes.queue_fix_vulnerability(payload, request)
    task = job_service.tasks[one["job_id"]]
    await asyncio.sleep(.01)
    two = await routes.queue_fix_vulnerability(payload, request)
    assert one["created"] and not two["created"] and one["job_id"] == two["job_id"]
    assert two["stage"] == "retrieval" and authorize.await_count == 2
    ready.set()
    await task
    read.assert_awaited_once()
    assert generate.await_args.args[2][3] == "source"
    response = await routes.get_fix_job(one["job_id"], request)
    assert response["stages"] == ["authorization", "queued", "retrieval", "analysis", "done"]
    assert one["job_id"] not in job_service.tasks


@pytest.mark.asyncio
@pytest.mark.parametrize("error,state", [(TimeoutError(), "timeout"), (OSError("private"), "error")])
async def test_project_outage_preserves_only_unverified_candidate(monkeypatch, error, state):
    monkeypatch.setattr(routes.evidence, "evaluate", Mock(side_effect=error))
    result = pipeline.FixResult(status="verified", diff="patch", candidate="candidate",
        checks=dict.fromkeys(routes.verification_policy.REQUIRED, "pass"))
    with deadline.interactive(web=True, background=True):
        response = routes._to_response(await routes._validate_candidates(result, "image", "x.py", "source"))
    assert response.status == "unverified" and response.diff and not response.success
    assert response.checks["project_tests"] == state and "private" not in str(response)


@pytest.mark.asyncio
async def test_cancellation_reaches_nested_threads():
    job, _ = await job_service.create("a", "k")
    entered, released = threading.Event(), threading.Event()
    def run():
        with deadline.cancel_on(threading.Event()):
            entered.set()
            try:
                for _ in range(100):
                    deadline.remaining()
                    released.wait(.01)
            except deadline.Expired:
                released.set()
    task = asyncio.create_task(job_service.execute(job, lambda: asyncio.to_thread(run)))
    assert await asyncio.to_thread(entered.wait, 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert job.stage == "cancelled" and await asyncio.to_thread(released.wait, 2)


def test_worker_cancel_cleanup(monkeypatch):
    stopped = threading.Event()
    process = MagicMock()
    process.__enter__.return_value = process
    process.poll.return_value = None
    def wait(*args, **kwargs):
        stopped.set()
        raise subprocess.TimeoutExpired("docker", .5)
    process.communicate.side_effect = wait
    cleanup = Mock()
    monkeypatch.setattr(isolation.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(isolation.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(isolation.subprocess, "run", cleanup)
    with deadline.interactive(web=True, background=True), deadline.cancel_on(stopped):
        assert isolation.run("image", b"fixture") == 124
    process.kill.assert_called_once()
    assert cleanup.call_args.args[0][:3] == ["docker", "rm", "-f"]


def test_scripted_progress_transitions(monkeypatch):
    trial = scale.trial
    def with_job(*args):
        job = jobs.FixJob("id", "a", "key")
        job.transition("analysis")
        token = job_service.current.set(job)
        try:
            return trial(*args)
        finally:
            job_service.current.reset(token)
    monkeypatch.setattr(scale, "trial", with_job)
    assert not scale.run(4)["failures"]
