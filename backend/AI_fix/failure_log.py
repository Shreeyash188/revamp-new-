"""Local diagnostics. Never attach model text to attempt history or telemetry."""
import json
import logging
import os
import re
import threading
import time
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from . import privacy

PATH = Path(__file__).resolve().parents[2] / ".local" / "ai-fix" / "failures.jsonl"
_active = ContextVar("ai_fix_response", default=None)
_lock = threading.Lock()
logger = logging.getLogger(__name__)


def sanitize(text):
    try:
        # Decode escaped string literals before scrubbing nested code assignments.
        cleaner = privacy.Sanitizer()
        # A provider may echo an unlabelled credential in an error message.
        secrets = {part.strip() for name, value in os.environ.items()
                   if name.upper().endswith(("_API_KEY", "_API_KEYS", "_TOKEN", "_PASSWORD",
                                             "_SECRET", "_SECRET_KEY", "_PASS", "DATABASE_URL"))
                   for part in value.split(",") if len(part.strip()) >= 8}

        def redact(value):
            for secret in secrets:
                value = value.replace(secret, "[redacted]")
            value = re.sub(r"""(?im)\b(?:set-cookie|cookie|authorization|x-api-key)["']?\s*:[^\r\n]*""",
                           '[redacted header]', value)
            return cleaner.clean(value)

        def string(match):
            value = json.loads(match[0])
            clean = redact(value)
            return match[0] if clean == value else json.dumps(clean)
        text = re.sub(r'"(?:[^"\\]|\\.)*"', string, text)
        return redact(text)
    except Exception:
        return "[withheld: sanitization failed]"


def http_failure(model, response, started):
    """Keep rejected HTTP bodies even if the client negotiates a successful retry."""
    if _active.get() is None:
        return
    try:
        reject(dict(model=model, response=response.text, finish_reason=None,
                    duration_ms=round((time.monotonic()-started)*1000, 2)),
               f"http_{response.status_code}")
    except Exception:
        logger.warning("Failed to capture AI Fix HTTP error")


def received(raw, finish=None):
    capture = _active.get()
    if capture is not None:
        capture["response"] = raw
        capture["finish_reason"] = finish if isinstance(finish, str) else None


def invoke(record, generate, model, messages):
    start = time.monotonic()
    token = _active.set(record)
    record.update(model=model, finish_reason=None)
    try:
        raw = generate(model, messages)
        record["response"] = raw
        return raw
    finally:
        record["duration_ms"] = round((time.monotonic()-start)*1000, 2)
        _active.reset(token)
        if "response" in record:
            record["response"] = sanitize(str(record["response"]))


def reject(record, reason, detail=None):
    if not record or "response" not in record:
        return
    try:
        event = dict(record, timestamp=datetime.now(timezone.utc).isoformat(),
                     rejection_reason=reason, detail=detail)
        for key in ("response", "model", "finish_reason", "detail"):
            if event[key] is not None:
                event[key] = sanitize(str(event[key]))
        line = json.dumps(event, ensure_ascii=True) + "\n"
        with _lock:
            PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(PATH, "a", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
                stream.write(line)
    except Exception:
        logger.warning("Failed to persist sanitized AI Fix diagnostic")
