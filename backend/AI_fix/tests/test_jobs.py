import asyncio
import logging

from backend.AI_fix.jobs import FixJobStore


def test_progress_visible_for_sync_and_background_requests(caplog):
    from backend.AI_fix import job_service
    job, _ = FixJobStore().create_or_get("private-owner", "private-key")
    with caplog.at_level(logging.INFO):
        job_service.progress("generation", "sample-model")
        token = job_service.current.set(job)
        try:
            job_service.progress("repair", "sample-model")
            job_service.progress("validation", checks={"secret": "private-value"})
        finally:
            job_service.current.reset(token)
    assert "AI fix stage=generation model=sample-model" in caplog.text
    assert "AI fix stage=repair model=sample-model" in caplog.text
    assert "AI fix stage=validation" in caplog.text
    assert "private-" not in caplog.text


def test_backend_access_logs_use_route_templates_only(caplog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.request_logging import RequestLogMiddleware

    app = FastAPI()
    app.add_middleware(RequestLogMiddleware)

    @app.get("/jobs/{job_id}")
    def read(job_id: str):
        return {"ok": True}

    with caplog.at_level(logging.INFO, logger="backend.requests"):
        client = TestClient(app)
        assert client.get("/jobs/private-id?key=private-query").status_code == 200
        assert client.get("/private-path").status_code == 404
    messages = [r.message for r in caplog.records if r.name == "backend.requests"]
    assert len(messages) == 2
    assert "GET /jobs/{job_id} status=200" in messages[0]
    assert "status=404" in messages[1]
    assert "private-" not in str(messages)


def test_job_store_deduplicates_and_hides_foreign_jobs():
    store = FixJobStore(max_count=4, max_age_s=60)
    first, created = store.create_or_get("user-a", "same-content")
    assert created is True
    second, created = store.create_or_get("user-a", "same-content")
    assert created is False
    assert second.job_id == first.job_id
    assert store.get_owned(first.job_id, "user-b") is None
    assert store.get_owned("missing", "user-a") is None


def test_job_store_crash_becomes_failed():
    store = FixJobStore(max_count=4, max_age_s=60)
    job, _ = store.create_or_get("user-a", "crash")

    async def run():
        await store.run(job.job_id, lambda: (_ for _ in ()).throw(RuntimeError("boom")))

    asyncio.run(run())
    failed = store.get_owned(job.job_id, "user-a")
    assert failed is not None
    assert failed.stage == "failed"
    assert failed.error == "AI fix job failed; please try again"


def test_job_store_retains_only_bounded_count():
    store = FixJobStore(max_count=2, max_age_s=60)
    first, _ = store.create_or_get("user-a", "one")
    store.update(first.job_id, stage="done", result={"status": "no_fix"})
    store.create_or_get("user-a", "two")
    store.create_or_get("user-a", "three")
    assert store.get_owned(first.job_id, "user-a") is None
