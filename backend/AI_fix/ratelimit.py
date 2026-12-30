"""Rate limiting for the AI fix cascade.

A single fix request can trigger several model calls (generate + repairs +
fallback escalation). Two limits protect the provider quota and the server:

  * a per-finding budget for the current cascade (prevents runaway loops)
  * a per-user sliding-window cap (prevents one user hammering the endpoint)
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Deque, Dict, Optional


class RateLimitExceeded(Exception):
    def __init__(self, detail: str, retry_after: Optional[float] = None):
        super().__init__(detail)
        self.detail = detail
        self.retry_after = retry_after


def wait_for_window(seconds):
    """Wait once for an explicit short throttle, retaining verification time."""
    from . import deadline
    budget = deadline.current()
    if not (budget and budget.background and seconds is not None and 0 <= seconds <= 60
            and deadline.remaining() > seconds + deadline.OVERHEAD + 60):
        return False
    end = time.monotonic() + seconds + 0.01
    while (left := end - time.monotonic()) > 0:
        deadline.remaining()
        time.sleep(min(left, 0.25))
    return True


def reserve_call(limiter, finding_key, user_key):
    try:
        limiter.consume(finding_key, user_key)
    except RateLimitExceeded as exc:
        if not wait_for_window(exc.retry_after):
            raise
        limiter.consume(finding_key, user_key)


class CallLimiter:
    def __init__(self, per_finding_max: int = 8, per_user_per_min: int = 20,
                 window_seconds: float = 60.0):
        self.per_finding_max = per_finding_max
        self.per_user_per_min = per_user_per_min
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._finding_calls: Dict[str, int] = defaultdict(int)
        self._user_calls: Dict[str, Deque[float]] = defaultdict(deque)

    def consume(self, finding_key: str, user_key: str) -> None:
        """Reserve one model call. Raises RateLimitExceeded when over budget."""
        now = time.monotonic()
        with self._lock:
            window = self._user_calls[user_key]
            while window and now - window[0] > self.window_seconds:
                window.popleft()
            if len(window) >= self.per_user_per_min:
                retry_after = self.window_seconds - (now - window[0])
                raise RateLimitExceeded(
                    f"Too many AI fix requests — try again in ~{int(retry_after) + 1}s",
                    retry_after=retry_after,
                )
            if self._finding_calls[finding_key] >= self.per_finding_max:
                raise RateLimitExceeded(
                    f"AI fix attempt limit ({self.per_finding_max} model calls) "
                    f"reached for this finding"
                )
            self._finding_calls[finding_key] += 1
            window.append(now)

    def finish(self, finding_key: str) -> None:
        """Release the per-finding budget once a cascade completes."""
        with self._lock:
            self._finding_calls.pop(finding_key, None)

    def reset(self) -> None:
        with self._lock:
            self._finding_calls.clear()
            self._user_calls.clear()


# Module-level default used by the routes.
default_limiter = CallLimiter()


class RoleBudget:
    """One request's planning, generation, retries and review share four calls."""
    def __init__(self, outer):
        self.outer = outer
        self.lock = threading.Lock()
        self.remaining = 4
        self.closed = False

    def consume(self, finding_key, user_key):
        with self.lock:
            if self.closed or self.remaining <= 0:
                raise RateLimitExceeded("AI Fix request budget exhausted")
            if self.outer is not None:
                self.outer.consume(finding_key, user_key)
            self.remaining -= 1

    def finish(self, finding_key):
        with self.lock:
            self.closed = True
            if self.outer is not None:
                self.outer.finish(finding_key)

# The first call was reserved by the logical attempt. Transport-level retries
# (including token-field negotiation) must spend quota too.
_active = ContextVar("ai_fix_http_quota", default=None)


@contextmanager
def attempt_quota(limiter, finding, user):
    token = _active.set([limiter, finding, user, 0])
    try:
        yield
    finally:
        _active.reset(token)


def reserve_http():
    quota = _active.get()
    if quota is not None:
        limiter, finding, user, count = quota
        if isinstance(limiter, RoleBudget) and limiter.closed:
            raise RateLimitExceeded("AI Fix request ended")
        if count and limiter is not None:
            limiter.consume(finding, user)
        quota[3] += 1
