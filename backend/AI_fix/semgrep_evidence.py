"""Inspect raw single-rule scanner evidence before trusting an empty result."""
import json
import logging
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import time
from collections import OrderedDict
from hashlib import sha256
from threading import Lock

from contextlib import contextmanager
from contextvars import ContextVar

from . import deadline

_retry = ContextVar("ai_fix_scan_retry", default=False)
_original = ContextVar("ai_fix_original", default=False)
_baselines = OrderedDict()
_lock = Lock()
_TTL = 180
_MAX = 128
logger = logging.getLogger(__name__)


@contextmanager
def original_scan():
    token = _original.set(True)
    try:
        yield
    finally:
        _original.reset(token)


def _identity(binary, content, file_path, rule, config, native):
    # Hash inputs before storing a key. Only line/column evidence is retained.
    executable = Path(binary).resolve()
    core = executable.parent.parent / "Lib/site-packages/semgrep/bin/semgrep-core.exe"
    tools = [executable, core] if core.is_file() else [executable]
    versions = []
    for path in tools:
        stat = path.stat()
        versions.append((str(path), stat.st_size, stat.st_mtime_ns))
    return sha256(json.dumps([versions, file_path, rule, config, native,
                              sha256(content.encode()).hexdigest()]).encode()).digest()


@contextmanager
def retry_scan():
    token = _retry.set(True)
    try:
        yield
    finally:
        _retry.reset(token)


def rule_timeout():
    budget = deadline.current()
    return 20 if budget and budget.background and _retry.get() else 10



def parse_report(report, target, rule):
    errors = report["errors"]
    if errors:
        if any("timeout" in str(item.get("type", "")).lower() for item in errors):
            raise TimeoutError()
        raise ValueError("scanner errors")
    if errors != [] or report["time"]["rules"] != [rule]:
        raise ValueError("rule evidence unavailable")
    if not isinstance(report["paths"]["scanned"], list) or not isinstance(report["results"], list):
        raise ValueError("invalid scanner evidence")

    def matches(path):
        return PurePosixPath(path.replace("\\", "/")) == PurePosixPath(target)

    if not any(matches(path) for path in report["paths"]["scanned"]):
        raise ValueError("target not analyzed")
    hits = []
    for result in report["results"]:
        if result["check_id"] != rule or not matches(result["path"]):
            raise ValueError("unexpected result")
        first, last, column = result["start"]["line"], result["end"]["line"], result["start"]["col"]
        if any(type(n) is not int or n < 1 for n in (first, last, column)) or last < first:
            raise ValueError("invalid scanner location")
        hits.append({"rule_id": rule, "line": first, "end_line": last, "column": column})
    return hits


def run_scan(content, file_path, rule, config):
    from backend.scanning_repos.semgrep_cli import semgrep_executable

    binary = semgrep_executable()
    if not binary:
        return None
    mode = os.getenv("AI_FIX_SEMGREP_MODE", "auto")
    native = file_path.lower().endswith(".java") and (
        mode == "native" or (mode == "auto" and os.name == "nt"))
    key = None
    if _original.get() and not _retry.get() and os.getenv("AI_FIX_BASELINE_CACHE", "1") != "0":
        try:
            key = _identity(binary, content, file_path, rule, config, native)
        except OSError:
            pass
    if key is not None:
        with _lock:
            cached = _baselines.get(key)
            if cached and cached[0] > time.monotonic():
                _baselines.move_to_end(key)
                logger.info("AI fix Semgrep baseline cache hit")
                return [dict(hit) for hit in cached[1]]
    try:
        hits = _execute(content, file_path, rule, config, binary, native)
    except (ValueError, KeyError, TypeError):
        if not native or mode != "auto":
            raise
        # Older CLIs may lack native timing evidence. Re-run with the original
        # CLI and the same strict report checks. Never cache a mixed-mode run.
        return _execute(content, file_path, rule, config, binary, False)
    if key is not None and hits and len(hits) <= 256:
        with _lock:
            _baselines[key] = (time.monotonic() + _TTL, tuple(dict(hit) for hit in hits))
            _baselines.move_to_end(key)
            while len(_baselines) > _MAX:
                _baselines.popitem(last=False)
    return hits


def _execute(content, file_path, rule, config, binary, native):
    rel = PurePosixPath(file_path.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts or ":" in str(rel) or not rel.name:
        raise ValueError("invalid target")
    with tempfile.TemporaryDirectory(prefix="revamp_verify_", ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        target = root.joinpath(*rel.parts)
        if not target.resolve().is_relative_to(root.resolve()):
            raise ValueError("invalid target")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
        (root / "single-rule.yaml").write_text(config, encoding="utf-8")
        env = os.environ.copy()
        env["PATH"] = os.path.dirname(binary) + os.pathsep + env.get("PATH", "")
        started = time.monotonic()
        result = subprocess.run(
            [binary, "scan", *(["--experimental"] if native else []),
             "--config", "single-rule.yaml", "--json", "--time",
             "--quiet", "--no-rewrite-rule-ids", "--disable-version-check", "--metrics", "off",
             "--disable-nosem", "--jobs", "1", "--timeout", str(rule_timeout()), "--", rel.as_posix()],
            cwd=temp, env=env, timeout=deadline.remaining(45), capture_output=True, encoding="utf-8",
        )
        report = json.loads(result.stdout)
        hits = parse_report(report, rel.as_posix(), rule)
        if result.returncode != 0:
            raise ValueError("incomplete scan")
        logger.info("AI fix Semgrep role=%s mode=%s seconds=%.2f",
                    "original" if _original.get() else "candidate",
                    "native" if native else "standard", time.monotonic() - started)
        return hits
