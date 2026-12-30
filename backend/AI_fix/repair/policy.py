"""Choose generation attempts within the caller's limits and the shared deadline."""
import os

from .. import deadline


def mode():
    value = os.getenv("AI_FIX_RETRY_POLICY", "focused")
    return value if value in {"extended", "legacy"} else "focused"


def allowed(history, strategy, on_model, max_repairs):
    if history.scanner_blocked or on_model > max_repairs:
        return False
    if history.budget and history.budget.attempts >= deadline.ATTEMPTS:
        return False
    if strategy != "focused":
        return True
    # A provider failure consumes the deadline and quota, not a candidate slot.
    # Preserve the extended pool when no model has produced a usable structure.
    if history.candidates >= 3 and history.structured:
        return False
    if on_model:
        return history.candidates <= 1
    return True


def can_recheck():
    try:
        return not deadline.current() or deadline.remaining() > 0.05
    except deadline.Expired:
        return False
