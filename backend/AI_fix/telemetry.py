"""Optional request-scoped diagnostics. Never serialize payloads or exception text."""
import hashlib
import json
import logging
import math
import os
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)
_current = ContextVar("ai_fix_report", default=None)


def fingerprint(value):
    return hashlib.sha256(value.encode(errors="replace")).hexdigest()[:16]


@lru_cache(maxsize=2)
def versions(external):
    root = Path(__file__).parent
    scanners = root.parent / "scanning_repos"

    def digest(path):
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        except OSError:
            return None

    rules = {"custom": digest(scanners / "scanner_custom.py"), "templates": digest(root / "rulebook.py")}
    if external:
        for path in sorted((scanners / "semgrep_rules").glob("master-*.yaml")):
            rules[fingerprint(path.name)] = digest(path)
    modules = [digest(path) for path in sorted(root.glob("*.py")) if not path.stem.endswith("_tests")]
    modules.extend(digest(path) for path in sorted((root / "context").glob("*.py")))
    modules.extend(digest(path) for path in sorted((root / "prompts").glob("*.py")))
    modules.extend(digest(path) for path in sorted((root / "repair").glob("*.py")))
    for folder in ("validation", "providers", "cache"):
        modules.extend(digest(path) for path in sorted((root / folder).glob("*.py")))
    knowledge = [digest(path) for path in sorted((root / "knowledge").glob("*.py"))]
    rules["guidance"] = fingerprint(json.dumps(knowledge))
    modules.extend(knowledge)
    modules.append(digest(root.parent.parent / "main.py"))
    return {"ai_fix_build": fingerprint(json.dumps(modules)), "rules": rules}


@contextmanager
def request_report():
    if os.getenv("AI_FIX_TELEMETRY", "0").lower() not in {"1", "true", "on", "yes"}:
        yield
        return
    report = {"request_id": uuid.uuid4().hex, "attempts": [], "ms": {}, "http": 500}
    token = _current.set(report)
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:
        code = getattr(exc, "status_code", None)
        if isinstance(code, int):
            report["http"] = code
        raise
    finally:
        _current.reset(token)
        if "database" in report["ms"] and "authorization" in report["ms"]:
            report["ms"]["authorization"] = round(max(
                0, report["ms"]["authorization"] - report["ms"]["database"]
            ), 3)
        report["logical_attempts"] = len(report["attempts"])
        report["http_calls"] = sum(len(item["calls"]) for item in report["attempts"])
        report["cooldowns"] = sum(item["cooldowns"] for item in report["attempts"])
        for item in report["attempts"]:
            times = item["ms"]
            if "model" in times:
                times["generation"] = round(max(0, times["model"] - times.get("provider_wait", 0)), 3)
        report["total_ms"] = round((time.perf_counter() - start) * 1000, 3)
        try:
            logger.info("ai_fix_metrics %s", json.dumps(report, allow_nan=False))
        except Exception:
            pass  # Diagnostics must never replace the endpoint result.


def configure(base, models, fallback, rotation, external, **limits):
    report = _current.get()
    if report is None:
        return
    try:
        report.update(versions(external))
        report.update(provider=fingerprint(base), groq=urlsplit(base).hostname == "api.groq.com",
                      models=[fingerprint(m) for m in models],
                      groq_fallback=fingerprint(fallback[0]) if fallback else None,
                      rotation=bool(rotation), external_scanner=external, limits=limits)
    except Exception:
        report["configuration_unavailable"] = True


PROVIDERS = frozenset({"OpenRouter", "Apinex", "NVIDIA", "Inferway (guest)", "Gemini", "Groq", "Kitani"})
ROLES = ("primary", "backup", "local", "unknown")


def outcome_summary(entries):
    """Bounded labels for operator logs even when detailed telemetry is disabled."""
    from .repair.delivery import MESSAGES
    labels = []
    for entry in entries:
        role, provider, outcome = (entry.get(k) for k in ("role", "provider", "outcome"))
        role = role if role in ROLES else "unknown"
        provider = "Local" if role == "local" else provider if provider in PROVIDERS else "unknown"
        outcome = outcome if outcome in MESSAGES else "unknown"
        labels.append(f"{role}/{provider}={outcome}")
    return ",".join(labels) or "none"


def record_delivery(result, response):
    """Project final decisions into a bounded vocabulary, separate from HTTP attempts."""
    report = _current.get()
    if report is None:
        return
    from .repair.delivery import MESSAGES
    from .verification_policy import POLICY_VERSION

    rows = []
    for entry in result.attempt_history:
        role = entry.get("role")
        provider = entry.get("provider")
        outcome = entry.get("outcome")
        checks = entry.get("checks") or {}
        selected = bool(entry.get("selected") and response.diff and response.status in ("verified", "unverified"))
        rows.append(dict(
            role=role if role in ROLES else "unknown",
            provider="Local" if role == "local" else provider if provider in PROVIDERS else "unknown",
            outcome=outcome if outcome in MESSAGES else "unknown",
            delivered=selected,
            removed=selected and checks.get("finding_removed") == "pass",
            verified=selected and response.status == "verified",
            model=fingerprint(result.model_used) if selected and result.model_used else None,
        ))
    report.update(policy=POLICY_VERSION, delivery=rows)


def finish(status):
    report = _current.get()
    if report is not None:
        report.update(http=200, status=status if status in {"verified", "unverified", "cache_hit"} else "no_fix")


def attempt(model, backup, retry_policy=None):
    report = _current.get()
    if report is not None:
        report["attempts"].append({
            "number": len(report["attempts"]) + 1, "model": fingerprint(model),
            "retry_policy": retry_policy, "backup": backup, "failure": "internal", "calls": [], "cooldowns": 0, "ms": {},
        })
        return report["attempts"][-1]


@contextmanager
def attempt_scope(entry):
    """Keep simultaneous HTTP calls and their evidence attached to their own attempt."""
    report = _current.get()
    token = _current.set({**report, "attempts": [entry]} if report and entry else None)
    try:
        yield
    finally:
        _current.reset(token)


def cooldown():
    report = _current.get()
    if report and report["attempts"]:
        report["attempts"][-1]["cooldowns"] += 1


def outcome(category):
    report = _current.get()
    if report and report["attempts"]:
        report["attempts"][-1]["failure"] = category


@contextmanager
def stage(name):
    report = _current.get()
    if report is None:
        yield
        return
    timings = (report["attempts"][-1] if report["attempts"] else report)["ms"]
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[name] = round(timings.get(name, 0) + (time.perf_counter() - start) * 1000, 3)


def timed(name, fn, *args, **kwargs):
    with stage(name):
        return fn(*args, **kwargs)


def post(fn, model, *args, **kwargs):
    report = _current.get()
    if not report or not report["attempts"]:
        return fn(*args, **kwargs)
    call = {"model": fingerprint(model), "http": None}
    report["attempts"][-1]["calls"].append(call)
    start = time.perf_counter()
    try:
        response = fn(*args, **kwargs)
        call["http"] = response.status_code if isinstance(response.status_code, int) else None
        return response
    finally:
        call["ms"] = round((time.perf_counter() - start) * 1000, 3)

def context_summary(context, tokens):
    report = _current.get()
    if report and report["attempts"]:
        report["attempts"][-1]["context"] = {
            "mode": context.mode, "tier": context.tier, "input_tokens_estimate": tokens,
            "truncated": context.truncated, "related_files": context.related_files,
            "index_hits": context.index_hits,
        }


def context_overflow():
    report = _current.get()
    if report is not None:
        report["context_limit_reached"] = True

def guidance(record):
    report = _current.get()
    if report is not None:
        selected = {"key": record.key, "version": record.version} if record else None
        report["guidance"] = selected
        if report["attempts"]:
            report["attempts"][-1]["guidance"] = selected


def usage(values, limit, incomplete):
    report = _current.get()
    if not report or not report["attempts"] or not report["attempts"][-1]["calls"]:
        return
    call = report["attempts"][-1]["calls"][-1]
    call.update(output_limit=limit, incomplete=incomplete)
    for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cost"):
        number = values.get(key) if isinstance(values, dict) else None
        call[key] = number if type(number) in (float, int) and 0 <= number < math.inf else None
