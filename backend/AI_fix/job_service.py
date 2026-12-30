"""Owner-scoped jobs. Persist only evidence and responses, never credentials or full input."""
import asyncio
from contextvars import ContextVar
from dataclasses import asdict
import json
import logging
import os
import time
from threading import Event

from fastapi import HTTPException
from sqlalchemy import text

from .jobs import FixJob, job_store, JOB_MAX_AGE_S, JOB_MAX_COUNT, CapacityError, TERMINAL, state_lock
from . import deadline

logger = logging.getLogger(__name__)
current = ContextVar("ai_job", default=None)
tasks = {}
terminal = TERMINAL


def durable():
    return os.getenv("AI_FIX_JOB_PERSIST") == "1"


def progress(stage, model=None, checks=None):
    job = current.get()
    if job is None or job.stage not in terminal:
        if model:
            logger.info("AI fix stage=%s model=%s", stage, model)
        elif job is None or job.stage != stage:
            logger.info("AI fix stage=%s", stage)
    if job is None:
        return
    deadline.remaining()
    if not job.transition(stage, model=model, checks=checks):
        raise deadline.Expired()


async def query(statement, **params):
    from backend.database import config
    try:
        async with config.AsyncSessionLocal() as session:
            rows = await session.execute(text(statement), params)
            answer = rows.scalar() if rows.returns_rows else None
            await session.commit()
            return answer
    except Exception:
        raise HTTPException(503, "Job storage unavailable") from None


def fields(job):
    with state_lock:
        return dict(id=job.job_id, owner=job.user_id, scope=job.dedup_key, stage=job.stage,
                    now=job.updated_at, data=json.dumps(asdict(job)))


async def create(owner, key):
    if not durable():
        try:
            return job_store.create_or_get(owner, key)
        except CapacityError:
            raise HTTPException(503, "AI fix queue full. Retry later.") from None
    now = time.time()
    await query("DELETE FROM ai_fix_jobs WHERE updated < :cut OR id IN "
                "(SELECT id FROM ai_fix_jobs WHERE stage IN ('done','failed','cancelled') "
                "ORDER BY updated DESC OFFSET :count)", cut=now-JOB_MAX_AGE_S, count=JOB_MAX_COUNT)
    await query("UPDATE ai_fix_jobs SET stage='failed' WHERE updated < :cut "
                "AND stage NOT IN ('done','failed','cancelled')", cut=now-deadline.JOB_STALE)
    job = FixJob(os.urandom(32).hex(), owner, key)
    claimed = await query("INSERT INTO ai_fix_jobs(id, owner_id, scope, stage, updated, payload) "
                          "VALUES (:id,:owner,:scope,:stage,:now,:data) ON CONFLICT DO NOTHING RETURNING id",
                          **fields(job))
    if claimed:
        return job, True
    data = await query("SELECT payload FROM ai_fix_jobs WHERE owner_id=:owner AND scope=:scope "
                       "ORDER BY CASE WHEN stage IN ('done','failed','cancelled') THEN 1 ELSE 0 END, updated DESC LIMIT 1", owner=owner, scope=key)
    if not data:
        raise HTTPException(503, "Job storage unavailable")
    return FixJob(**json.loads(data)), False


async def save(job):
    if durable():
        updated = await query("UPDATE ai_fix_jobs SET stage=:stage,updated=:now,payload=:data "
                              "WHERE id=:id AND owner_id=:owner AND stage NOT IN ('done','cancelled','failed') "
                              "RETURNING id", **fields(job))
        if not updated:
            return False
    return True


async def owned(job_id, owner):
    if not durable():
        return job_store.get_owned(job_id, owner)
    data = await query("SELECT payload FROM ai_fix_jobs WHERE id=:id AND owner_id=:owner AND updated>=:cut",
                       id=job_id, owner=owner, cut=time.time()-JOB_MAX_AGE_S)
    if not data:
        return None
    job = FixJob(**json.loads(data))
    if job.stage not in terminal and time.time()-job.updated_at > deadline.JOB_STALE:
        job.transition("failed", error="Worker interrupted. Retry explicitly.")
    return job


async def execute(job, worker):
    if job.stage in terminal:
        tasks.pop(job.job_id, None)
        return
    token = current.set(job)
    stopped = Event()
    with deadline.cancel_on(stopped):
        task = asyncio.create_task(worker())
    try:
        while not task.done():
            await asyncio.wait([task], timeout=1)
            if job.stage in terminal:
                return
            if not task.done() and not await save(job):
                job.transition("cancelled")
                return
        if job.stage not in terminal:
            job.transition("done", result=task.result())
    except asyncio.CancelledError:
        job.transition("cancelled")
        raise
    except TimeoutError:
        job.transition("failed", error="AI fix deadline exceeded. Retry explicitly.")
    except HTTPException as error:
        job.transition("failed", error=f"AI fix stopped during {job.stage} (HTTP {error.status_code}). Retry explicitly.")
    except Exception as exc:
        logger.error("AI fix worker failed during %s (%s)", job.stage, type(exc).__name__)
        job.transition("failed", error="AI fix job failed. Retry explicitly.")
    finally:
        stopped.set()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        tasks.pop(job.job_id, None)
        current.reset(token)
        logger.info("AI fix job status=%s", job.stage)
        job.updated_at = time.time()
        try:
            await save(job)
        except HTTPException:
            logger.error("AI fix final job state could not be persisted")
