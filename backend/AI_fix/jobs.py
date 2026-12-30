"""Process-local background job storage for AI fixes.

This module deliberately has no persistence or external dependencies. Jobs are
owned by the authenticated user and are bounded by both age and count.
"""
from __future__ import annotations

import asyncio
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional


from .deadline import JOB_STALE

JOB_MAX_AGE_S = max(JOB_STALE, int(os.getenv("AI_FIX_JOB_MAX_AGE_S", "1800")))
JOB_MAX_COUNT = max(1, int(os.getenv("AI_FIX_JOB_MAX_COUNT", "256")))
TERMINAL = frozenset({"done", "failed", "cancelled"})
NEXT = {
    "queued": {"retrieval", "analysis", "generation", "repair"},
    "retrieval": {"analysis", "generation"},
    "analysis": {"context", "applying", "generation"},
    "context": {"planning", "generation"},
    "planning": {"generation"},
    "generation": {"validation", "repair", "reviewing"},
    "repair": {"validation", "reviewing"},
    "validation": {"applying", "repair", "reviewing", "baseline"},
    "applying": {"security", "context", "repair", "reviewing", "validation"},
    "security": {"context", "repair", "reviewing", "validation"},
    "reviewing": {"validation"},
    "baseline": {"testing", "validation"},
    "testing": {"validation"},
}
state_lock = threading.RLock()


class CapacityError(Exception):
    pass


@dataclass
class FixJob:
    job_id: str
    user_id: str
    dedup_key: str
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    stage: str = "queued"
    result: Optional[Dict[str, Any]] = None
    error: str = ""
    attempts: int = 0
    model: str = ""
    checks: dict = field(default_factory=dict)
    stages: list = field(default_factory=lambda: ["authorization", "queued"])
    receipt: Optional[dict] = None
    policy_version: str = ""

    def transition(self, stage, *, result=None, error="", model=None, checks=None):
        with state_lock:
            if self.stage in TERMINAL:
                return False
            if stage != self.stage and stage not in TERMINAL and stage not in NEXT[self.stage]:
                raise ValueError(f"Invalid AI fix transition {self.stage} -> {stage}")
            if stage == "done" and result is None:
                raise ValueError("Completed job requires a result")
            if model is not None:
                self.attempts += 1
                self.model = model
            if checks is not None:
                self.checks = dict(checks)
            if stage == "done":
                self.result = result
                self.checks = dict(result.get("checks", self.checks))
            self.error = error[:300]
            self.updated_at = time.time()
            if self.stage != stage:
                self.stages.append(stage)
            self.stage = stage
            return True


class FixJobStore:
    def __init__(self, max_count: int = JOB_MAX_COUNT, max_age_s: int = JOB_MAX_AGE_S):
        self.max_count = max_count
        self.max_age_s = max_age_s
        self._jobs: Dict[str, FixJob] = {}
        self._by_key: Dict[tuple[str, str], str] = {}
        self._lock = threading.RLock()

    def _prune(self) -> None:
        now = time.time()
        cutoff = now - self.max_age_s
        for job in self._jobs.values():
            if job.stage not in TERMINAL and now - job.updated_at > JOB_STALE:
                job.transition("failed", error="Worker interrupted. Retry explicitly.")
        expired = [jid for jid, job in self._jobs.items() if job.updated_at < cutoff and job.stage in TERMINAL]
        for jid in expired:
            self._remove(jid)

    def _remove(self, job_id: str) -> None:
        job = self._jobs.pop(job_id, None)
        if job is not None and self._by_key.get((job.user_id, job.dedup_key)) == job_id:
            self._by_key.pop((job.user_id, job.dedup_key), None)

    def create_or_get(self, user_id: str, dedup_key: str) -> tuple[FixJob, bool]:
        with self._lock:
            self._prune()
            scope = (user_id, dedup_key)
            existing_id = self._by_key.get(scope)
            if existing_id:
                existing = self._jobs.get(existing_id)
                if existing and existing.stage not in TERMINAL:
                    return existing, False
            if len(self._jobs) >= self.max_count:
                oldest = min((j for j in self._jobs.values() if j.stage in TERMINAL),
                             key=lambda j: j.updated_at, default=None)
                if oldest is None:
                    raise CapacityError()
                self._remove(oldest.job_id)
            job = FixJob(
                job_id=secrets.token_urlsafe(32),
                user_id=user_id,
                dedup_key=dedup_key,
            )
            self._jobs[job.job_id] = job
            self._by_key[scope] = job.job_id
            return job, True

    def get_owned(self, job_id: str, user_id: str) -> Optional[FixJob]:
        with self._lock:
            self._prune()
            job = self._jobs.get(job_id)
            return job if job and job.user_id == user_id else None

    def update(self, job_id: str, *, stage: Optional[str] = None,
               result: Optional[Dict[str, Any]] = None, error: str = "") -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            return bool(job and job.transition(stage or job.stage, result=result, error=error))

    async def run(self, job_id: str, worker: Callable[[], Dict[str, Any]]) -> None:
        if not self.update(job_id, stage="generation"):
            return
        try:
            result = await asyncio.to_thread(worker)
            self.update(job_id, stage="done", result=result)
        except Exception:
            self.update(job_id, stage="failed", error="AI fix job failed; please try again")


job_store = FixJobStore()
