"""Shared monotonic budget for one interactive AI Fix request."""
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
import time

TOTAL = 115
WEB_REQUEST_LIMIT = 90
JOB_TOTAL = 240
JOB_PRIMARY = 60
JOB_BACKUP = 90
JOB_SOURCE = 15
JOB_PROJECT = 82
JOB_REPAIR = 45
JOB_STALE = JOB_TOTAL + 30
SETUP = 7
GENERATION = 35
BORROW = 10
MULTI_MODEL_WINDOW = 40
PRIMARY_WINDOW = 55
VERIFY = 15
OVERHEAD = 8
ATTEMPTS = 2
_current = ContextVar("ai_fix_deadline", default=None)
_stage_end = ContextVar("ai_fix_stage_end", default=None)
_cancelled = ContextVar("ai_fix_cancelled", default=())
_workers = ThreadPoolExecutor(max_workers=16, thread_name_prefix="ai-bounded")


class Expired(TimeoutError):
    pass


class RunningTimeout(Expired):
    """A running operation outlived its stage, rather than waiting in the pool."""


def request_expired():
    """Distinguish the overall request deadline from a shorter stage budget."""
    budget = current()
    return budget is not None and time.monotonic() >= budget.end


@dataclass
class Budget:
    end: float
    attempts: int = 0
    generation_used: float = 0
    web: bool = False
    attempt_limit: int = ATTEMPTS
    fast_nemotron_retry: bool = False
    background: bool = False

    def reserve_attempt(self):
        if (self.attempts >= self.attempt_limit or
                (not self.background and self.generation_used >= GENERATION * self.attempt_limit)
                or remaining() <= VERIFY + OVERHEAD):
            raise Expired()
        self.attempts += 1


def current():
    return _current.get()


@contextmanager
def interactive(*, web=False, end=None, background=False):
    seconds = JOB_TOTAL if background else min(TOTAL, WEB_REQUEST_LIMIT) if web else TOTAL
    limit = time.monotonic() + seconds
    budget = Budget(min(limit, end) if end is not None else limit, web=web, background=background)
    token = _current.set(budget)
    try:
        yield budget
    finally:
        _current.reset(token)


def remaining(cap=None):
    if any(event.is_set() for event in _cancelled.get()):
        raise Expired()
    budget = current()
    if budget is None:
        return cap
    end = _stage_end.get()
    seconds = min(budget.end, end if end is not None else budget.end) - time.monotonic()
    if seconds <= 0:
        raise Expired()
    return min(cap, seconds) if cap is not None else seconds


@contextmanager
def cancel_on(event):
    token = _cancelled.set((*_cancelled.get(), event))
    try:
        yield
    finally:
        _cancelled.reset(token)


@contextmanager
def stage(seconds, reserve=0):
    if current() is None:
        yield
        return
    available = remaining() - reserve
    if available <= 0:
        raise Expired()
    token = _stage_end.set(time.monotonic() + min(seconds, available))
    try:
        yield
    finally:
        _stage_end.reset(token)


def context_reserve():
    """Leave one model window, verification, overhead and room for a retry."""
    if current() and current().web:
        return GENERATION + VERIFY + OVERHEAD + 15
    return (GENERATION + VERIFY) * ATTEMPTS + OVERHEAD


@contextmanager
def generation(*, multiple_models=False, simple=False, reserve_backup=False, repair_reserve=None,
               reserve_retry=False, backup=False, focused_repair=False):
    budget = current()
    if budget is None:
        yield
        return
    if repair_reserve is not None:
        available = JOB_REPAIR if budget.background and backup and not focused_repair else 20
    elif budget.background:
        available = JOB_BACKUP if backup else JOB_REPAIR if budget.attempts > 1 else JOB_PRIMARY
    elif reserve_backup:
        # Leave time for the first verification, the independent repair, and
        # its verification even when the primary model is slow.
        available = min(25, remaining() - 2 * VERIFY - OVERHEAD - 10)
    elif reserve_retry:
        available = GENERATION
    elif simple:
        available = PRIMARY_WINDOW if budget.attempts == 1 else MULTI_MODEL_WINDOW
    elif multiple_models:
        available = MULTI_MODEL_WINDOW
        if budget.attempts == 1:
            # Split usable time before the first call so an alternate has time to respond.
            available = min(available, (remaining() - VERIFY - OVERHEAD) / 2)
    else:
        available = min(GENERATION + BORROW, GENERATION * ATTEMPTS - budget.generation_used)
    start = time.monotonic()
    try:
        with stage(available, (repair_reserve if repair_reserve is not None else VERIFY) + OVERHEAD):
            yield
            remaining()
    finally:
        budget.generation_used += time.monotonic() - start


def submit(fn, *args, **kwargs):
    ctx = copy_context()

    def invoke():
        remaining()  # A queued task may already be stale.
        result = fn(*args, **kwargs)
        remaining()
        return result

    return _workers.submit(ctx.run, invoke)


def bounded(fn, *args, **kwargs):
    """Bound the caller even if a blocking transport ignores its socket timeout."""
    if current() is None:
        return fn(*args, **kwargs)
    timeout = remaining()
    future = submit(fn, *args, **kwargs)
    try:
        while _cancelled.get() and timeout > 0.2:
            if wait([future], timeout=0.2).done:
                break
            timeout = remaining()
    except Expired:
        future.cancel()
        raise
    if not wait([future], timeout=timeout).done:
        if not future.cancel() and future.running():
            raise RunningTimeout()
        raise Expired()
    result = future.result()
    remaining()
    return result
