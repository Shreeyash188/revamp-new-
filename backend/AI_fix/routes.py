"""
AI Vulnerability Fix Backend
============================

Hardened, verification-first AI fix endpoint.

Flow (see the design doc for the full description):
  1. Authenticate the caller and authorise the finding against the database
     (the finding is loaded from the DB, never trusted from the request body).
  2. Read the source from GitHub at the verified scan commit.
  3. Run the primary model pool and optional independent Groq fallback through
     ``pipeline.py``. The normal AI-fix path uses syntax and local
     deterministic checks; the expensive external Semgrep verification is
     opt-in with ``AI_FIX_VERIFY_EXTERNAL_SCANNER=1``.
"""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from typing import Dict, List, Optional
import asyncio
import time
import base64
import hashlib
import json
import logging
import os
import re
import requests
import threading
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit
from uuid import UUID

from .pipeline import (
    FixResult,
    GROQ_BASE_URL,
    INFERWAY_BASE_URL,
    INFERWAY_MODEL,
    NVIDIA_BASE_URL,
    NVIDIA_PRIMARY_MODEL,
    OPENROUTER_BASE_URL,
    APINEX_BASE_URL,
    APINEX_FREE_MODEL,
    inferway_guest,
    make_openai_compatible_generator,
    resolve_base_url,
    run_fix_pipeline,
)
from .ratelimit import CallLimiter
from .rulebook import lookup, guidance_for, language_template
from . import job_service, provider_health, roles
from .cache import identity, results, source
from .context import index
from .validation import build, evidence
from .repair.delivery import MESSAGES
from .providers import routing
from .verification import detect_language

from . import deadline, telemetry, pipeline, privacy, verification_policy

logger = logging.getLogger(__name__)

router = APIRouter()
_rotation_manager = None


def _async_jobs_enabled() -> bool:
    """Keep the original synchronous endpoint available for older clients."""
    return os.getenv("AI_FIX_ASYNC_JOBS", "1").strip().lower() in {"1", "true", "yes", "on"}


def _external_scanner_verification_enabled() -> bool:
    """Keep the slow, one-file Semgrep verification available as an opt-in."""
    return os.getenv("AI_FIX_VERIFY_EXTERNAL_SCANNER", "0").strip().lower() in {
        "1", "true", "yes", "on",
    }

MAX_FILE_BYTES = int(os.getenv("AI_FIX_MAX_FILE_BYTES", str(200 * 1024)))
# Accept/Reject decisions are appended here (JSONL) for offline evaluation.
AI_FIX_EVAL_LOG = os.getenv("AI_FIX_EVAL_LOG", "ai_fix_evaluations.jsonl")
_limiter = CallLimiter(
    per_finding_max=int(os.getenv("AI_FIX_MAX_CALLS_PER_FINDING", "8")),
    per_user_per_min=int(os.getenv("AI_FIX_MAX_CALLS_PER_USER_PER_MIN", "20")),
)

# ============================================================================
# MODELS
# ============================================================================

class VulnerabilityLocation(BaseModel):
    file: str
    start_line: int
    end_line: int


class Vulnerability(BaseModel):
    scanner: str
    rule_id: str
    severity: str
    message: str
    vulnerability_type: str
    location: VulnerabilityLocation
    code_snippet: Optional[str] = None
    cwe: Optional[List[str]] = None
    owasp: Optional[List[str]] = None


class AIFixRequest(BaseModel):
    scan_id: str
    finding_id: Optional[UUID] = None
    vulnerability: Vulnerability
    repo_owner: str
    repo_name: str
    file_path: str


class AIFixResponse(BaseModel):
    model_config = {"protected_namespaces": ()}

    # Legacy fields (kept so the existing frontend keeps working)
    fix_id: str = ""
    success: bool = False
    vulnerability_analysis: str = ""
    code_analysis: str = ""
    fix_explanation: str = ""
    original_code: str = ""
    fixed_code: str = ""
    changes_made: List[str] = []
    security_improvement: str = ""
    api_key_used: Optional[str] = None

    verification_level: str = "none"
    verification_complete: bool = False
    verification_evidence: Dict[str, dict] = {}
    verification_reasons: List[str] = []
    attempt_history: List[dict] = []

    # New verification-first fields
    status: str = "no_fix"                 # verified | unverified | no_fix
    diff: str = ""
    checks: Dict[str, str] = {}
    check_details: Dict[str, str] = {}
    guardrails: List[str] = []
    critic: Dict = {}
    orchestration: Dict = {}
    confidence: str = "low"
    attempts: int = 0
    model_used: str = ""


# ============================================================================
# CONFIGURATION
# ============================================================================

def get_rotation_manager():
    global _rotation_manager
    if os.getenv("AI_FIX_PROVIDER") in {"groq", "gemini", "inferway-guest", "nvidia", "openrouter-particle", "kitani-qwen"}:
        # A generic key or key pool may belong to the current gateway.
        return None
    if _rotation_manager is None:
        # Keep the legacy rotation behavior, while allowing the active
        # OpenAI-compatible provider to use the same manager.
        api_keys_str = (
            os.getenv("AI_FIX_API_KEYS")
            or (os.getenv("GROQ_API_KEYS") if urlsplit(resolve_base_url()).hostname == "api.groq.com" else None)
            or ""
        )
        api_keys = [k.strip() for k in api_keys_str.split(",") if k.strip()]
        if not api_keys:
            # Single-key or non-Groq providers don't need rotation.
            return None
        try:
            from .API_key_rotation import APIKeyRotationManager
            _rotation_manager = APIKeyRotationManager(
                api_keys=api_keys,
                requests_per_day=int(
                    os.getenv("AI_FIX_REQUESTS_PER_DAY")
                    or os.getenv("GROQ_REQUESTS_PER_DAY", "1000")
                ),
                cooldown_minutes=int(
                    os.getenv("AI_FIX_COOLDOWN_MINUTES")
                    or os.getenv("GROQ_COOLDOWN_MINUTES", "1")
                ),
            )
            logger.info("✅ Key rotation manager ready (%d key(s))", len(api_keys))
        except ImportError:
            logger.warning("Rotation manager not available — single key mode")
        except Exception as e:
            logger.error("Rotation manager init failed: %s", type(e).__name__)
    return _rotation_manager


def _split_models(value: Optional[str]) -> List[str]:
    return [m.strip() for m in (value or "").split(",") if m.strip()]


def _api_key_for(base_url: str, explicit: Optional[str]) -> Optional[str]:
    if explicit:
        return explicit
    if urlsplit(base_url).hostname == "api.groq.com":
        # Only reuse the Groq key when we're actually talking to Groq.
        return os.getenv("GROQ_API_KEY")
    return None


def _groq_fallback(primary_url: str, *, pinned=False):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if key == os.getenv("GEMINI_API_KEY", "").strip():
        return None
    if not key or urlsplit(primary_url).hostname == "api.groq.com":
        return None
    if os.getenv("AI_FIX_FALLBACK_REVIEWED", "0") != "1":
        return None
    if ("groq-gpt-oss-120b" if pinned else "groq") not in routing.configured_names():
        return None
    model = (None if pinned else os.getenv("GROQ_MODEL")) or "openai/gpt-oss-120b"
    return model, make_openai_compatible_generator(
        single_api_key=key, base_url=GROQ_BASE_URL, max_cooldown_wait=0,
    )


OPENROUTER_FREE_MODEL = "qwen/qwen3.6-plus:free"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_PRIMARY_MODEL = "gemini-3.1-flash-lite"
KITANI_BASE_URL = "https://api.kitani.ai/v1"
KITANI_FREE_MODEL = "qwen/qwen4-35b-a3b-abliterated"
KITANI_QWEN_MODEL = "qwen/qwen4-35b-a3b"
PROVIDER_LABELS = {
    NVIDIA_BASE_URL: "NVIDIA",
    INFERWAY_BASE_URL: "Inferway (guest)",
    GEMINI_BASE_URL: "Gemini", GROQ_BASE_URL: "Groq", KITANI_BASE_URL: "Kitani",
    APINEX_BASE_URL: "Apinex", OPENROUTER_BASE_URL: "OpenRouter",
}


def _free_gateway_fallback(primary_url, provider, base, model, key):
    if (provider not in routing.configured_names()
            or os.getenv("AI_FIX_FALLBACK_REVIEWED") != "1"
            or urlsplit(primary_url).hostname == urlsplit(base).hostname
            or not key or privacy.public_origin(base) == "blocked"):
        return None
    return model, make_openai_compatible_generator(
        single_api_key=key, base_url=base, max_cooldown_wait=0,
    )


def _openrouter_fallback(primary_url: str):
    return _free_gateway_fallback(
        primary_url, "openrouter", OPENROUTER_BASE_URL, OPENROUTER_FREE_MODEL, os.getenv("OPENROUTER_API_KEY"),
    )


def _apinex_fallback(primary_url: str):
    return _free_gateway_fallback(
        primary_url, "apinex", APINEX_BASE_URL, APINEX_FREE_MODEL,
        os.getenv("APINEX_API_KEY") or os.getenv("APINEX_KEY"),
    )


def _kitani_fallback(primary_url: str):
    return _free_gateway_fallback(
        primary_url, "kitani", KITANI_BASE_URL, KITANI_FREE_MODEL, os.getenv("KITANI_API_KEY"),
    )


def _coordinated(primary, backup):
    return (os.getenv("AI_FIX_COORDINATED") == "1"
            and os.getenv("AI_FIX_FALLBACK_REVIEWED") == "1"
            and primary.rstrip("/") == GEMINI_BASE_URL
            and backup in (KITANI_BASE_URL, GROQ_BASE_URL))


def _configured_fallback(primary_url, language="", cwe="", external=False):
    if inferway_guest(primary_url):
        return None, None
    selectors = {
        "groq": (_groq_fallback, GROQ_BASE_URL),
        "groq-gpt-oss-120b": (lambda url: _groq_fallback(url, pinned=True), GROQ_BASE_URL),
        "kitani": (_kitani_fallback, KITANI_BASE_URL),
        "apinex": (_apinex_fallback, APINEX_BASE_URL),
        "openrouter": (_openrouter_fallback, OPENROUTER_BASE_URL),
    }
    options = {}
    for name in routing.configured_names():
        if name not in selectors:
            continue
        select, base = selectors[name]
        if privacy.public_origin(base) == "blocked" or not provider_health.health.available(base):
            continue
        generator = select(primary_url)
        if generator and provider_health.health.available(base, generator[0]):
            options[name] = (generator, base)
    if not options:
        return None, None
    return options[routing.choose_backup(options, language, cwe, external)]


def get_settings() -> dict:
    # Generator pool (legacy primary/fallback behavior): FIX_MODELS wins,
    # otherwise use the explicit primary/fallback variables. The defaults are
    # the two active AI-fix models; no verifier/critic model is read.
    pool = _split_models(os.getenv("FIX_MODELS"))
    if not pool:
        primary = os.getenv("FIX_MODEL") or "glm-5.3-flash"
        fallback = os.getenv("FIX_MODEL_2") or "deepseek-v4.1"
        pool = _split_models(",".join(filter(None, [primary, fallback])))
    if not pool:
        pool = ["glm-5.3-flash", "deepseek-v4.1"]

    base_url = resolve_base_url(os.getenv("AI_FIX_BASE_URL"))
    profile = os.getenv("AI_FIX_PROVIDER")
    if profile == "inferway-guest":
        base_url = INFERWAY_BASE_URL
        pool = [INFERWAY_MODEL]
        api_key = None
    elif profile == "kitani-qwen":
        base_url = KITANI_BASE_URL
        pool = [KITANI_QWEN_MODEL]
        configured = os.getenv("KITANI_BASE_URL", base_url).strip().rstrip("/")
        key = os.getenv("KITANI_API_KEY", "").strip()
        api_key = (key if configured == base_url and privacy.public_origin(base_url) != "blocked"
                   and key and key.isascii() and key.isprintable() and " " not in key else None)
    elif profile == "openrouter-particle":
        base_url = OPENROUTER_BASE_URL
        pool = [pipeline.PARTICLE_FREE_MODEL]
        api_key = os.getenv("OPENROUTER_API_KEY", "").strip() or None
    elif profile == "nvidia":
        base_url = NVIDIA_BASE_URL
        pool = [NVIDIA_PRIMARY_MODEL]
        configured = os.getenv("NVIDIA_BASE_URL", NVIDIA_BASE_URL).strip().rstrip("/")
        key = os.getenv("NVIDIA_API_KEY", "").strip()
        api_key = key if (configured == base_url and key and key.isascii()
                          and key.isprintable() and " " not in key) else None
    elif profile == "gemini":
        base_url = GEMINI_BASE_URL
        pool = [GEMINI_PRIMARY_MODEL]
        key = (os.getenv("GEMINI_API_KEY") or "").strip()
        other_keys = {os.getenv(n) for n in ("GROQ_API_KEY", "APINEX_API_KEY", "OPENROUTER_API_KEY", "AI_FIX_API_KEY", "KITANI_API_KEY")}
        api_key = key if key not in other_keys and re.fullmatch(
            r"(?:AIza[A-Za-z0-9_-]{35}|AQ\.[A-Za-z0-9._=-]{12,})", key
        ) else None
    elif profile == "groq":
        base_url = GROQ_BASE_URL
        pool = ["openai/gpt-oss-120b"]
        api_key = os.getenv("GROQ_API_KEY")
    else:
        api_key = _api_key_for(base_url, os.getenv("AI_FIX_API_KEY"))

    return {
        "base_url": base_url,
        "models": pool,
        "model": pool[0],
        "fallback_model": pool[1] if len(pool) > 1 else None,
        "single_api_key": api_key,
    }


# ============================================================================
# GITHUB HELPERS (fallback source loader)
# ============================================================================

def normalize_path(file_path: str) -> str:
    if not file_path:
        return ""
    p = file_path.replace("\\", "/")
    if p.startswith("./"):
        p = p[2:]
    p = PurePosixPath(p).as_posix()
    while "//" in p:
        p = p.replace("//", "/")
    return p.strip("/")


def _fetch_pinned_source(url, commit_sha, github_token):
    """One bounded retry for a transient failure reading an immutable file."""
    end = time.monotonic() + deadline.remaining(15)
    for attempt in range(2):
        remaining = min(deadline.remaining(15), end - time.monotonic())
        if remaining <= 0:
            raise requests.Timeout()
        try:
            response = requests.get(
                url, params={"ref": commit_sha},
                headers={"Authorization": f"Bearer {github_token}", "Accept": "application/vnd.github+json"},
                timeout=(min(3, remaining), min(7, remaining) if not attempt else remaining),
                allow_redirects=False)
            if attempt or response.status_code not in (502, 503, 504):
                return response
        except requests.exceptions.SSLError:
            raise
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
            if attempt:
                raise
        if end - time.monotonic() < 1:
            raise requests.Timeout()
        time.sleep(0.2)


def load_source(
    repo_owner: str, repo_name: str, file_path: str, commit_sha: str, github_token: Optional[str],
) -> str:
    """Read the file from GitHub at the recorded commit using the caller's access."""
    if not github_token:
        raise HTTPException(status_code=401, detail="GitHub session required")
    if not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
        raise HTTPException(status_code=409, detail="Scan again to record the source commit")
    path = normalize_path(file_path)
    if not path or ".." in PurePosixPath(path).parts:
        raise HTTPException(status_code=400, detail="Invalid file path")

    owner = quote(repo_owner, safe="")
    repo = quote(repo_name, safe="")
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{quote(path, safe='/')}"
    try:
        response = _fetch_pinned_source(url, commit_sha, github_token)
        if response.status_code in (401, 403):
            raise HTTPException(status_code=403, detail="GitHub access denied for the scanned source")
        if response.status_code == 404:
            raise HTTPException(status_code=404, detail="File unavailable at the scanned commit")
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get("type") != "file":
            raise HTTPException(status_code=415, detail="Scanned source is not a regular file")
        if data.get("path", path) != path:
            raise HTTPException(status_code=409, detail="Source path does not match the scanned file")
        size = data.get("size")
        if isinstance(size, int) and size > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Source file is too large to analyse")
        content = data.get("content")
        if data.get("encoding") != "base64" or not isinstance(content, str):
            raise HTTPException(status_code=415, detail="Scanned source has an unsupported encoding")
        raw = base64.b64decode("".join(content.split()), validate=True)
        if len(raw) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Source file is too large to analyse")
        if b"\x00" in raw:
            raise HTTPException(status_code=415, detail="Unable to analyse a binary file")
        # GitHub's blob id covers the original bytes, including CRLF. The
        # commit remains pinned by ref and the authoritative scan metadata.
        if "sha" in data:
            blob = b"blob %d\0" % len(raw) + raw
            if data["sha"] != hashlib.sha1(blob, usedforsecurity=False).hexdigest():
                raise HTTPException(status_code=409, detail="Source blob does not match GitHub metadata")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(status_code=415, detail="Scanned source is not valid UTF-8") from None
    except HTTPException:
        raise
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("GitHub source fetch failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Unable to read the scanned source from GitHub") from exc


async def _authorize_and_load_finding(user_id: str, payload: AIFixRequest) -> dict:
    """Select a finding from the specific scan owned by the caller."""
    from sqlalchemy import select
    from backend.database import config as db_config
    from backend.database.scan_models import Repository, ScanHistory, Vulnerability as VulnModel

    if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
        raise HTTPException(status_code=503, detail="Database unavailable — try again shortly")

    owner_id = UUID(user_id)
    vuln = payload.vulnerability
    location = vuln.location
    query = (
        select(VulnModel, ScanHistory.last_commit_sha, ScanHistory.scan_metadata)
        .join(ScanHistory, VulnModel.scan_id == ScanHistory.id)
        .join(Repository, Repository.id == ScanHistory.repository_id)
        .where(
            ScanHistory.scan_id == payload.scan_id,
            ScanHistory.user_id == owner_id,
            ScanHistory.status == "completed",
            Repository.user_id == owner_id,
            Repository.owner == payload.repo_owner,
            Repository.name == payload.repo_name,
        )
    )
    if payload.finding_id is not None:
        query = query.where(VulnModel.id == payload.finding_id)
    else:
        query = query.where(
            VulnModel.rule_id == vuln.rule_id,
            VulnModel.start_line == location.start_line,
            VulnModel.end_line == location.end_line,
        )

    with telemetry.stage("database"):
        async with db_config.AsyncSessionLocal() as db:
            rows = (await db.execute(query)).all()

    if payload.finding_id is None:
        path = normalize_path(location.file)
        rows = [item for item in rows if normalize_path(item[0].file_path) == path]
    if not rows:
        raise HTTPException(status_code=404, detail="Finding not found in this scan")
    if len(rows) != 1:
        raise HTTPException(status_code=409, detail="Finding is ambiguous; reload the scan results")
    row, commit_sha, metadata = rows[0]
    if not commit_sha or (metadata or {}).get("scanned_commit") != commit_sha:
        raise HTTPException(status_code=409, detail="Scan again to record the exact source commit")

    return {
        "scanner": row.scanner_name or "",
        "rule_id": row.rule_id,
        "severity": row.severity or "",
        "message": row.message or "",
        "vulnerability_type": row.vulnerability_type or "",
        "file_path": normalize_path(row.file_path),
        "start_line": row.start_line,
        "end_line": row.end_line,
        "commit_sha": commit_sha,
        "cwe": list(row.cwe_ids or []),
        "guidance_metadata": getattr(row, "vulnerability_metadata", None),
        "owasp": list(row.owasp_categories or []),
    }


def _manual_guidance(finding):
    """Use local guidance only. Never turn generic advice into a downloadable diff."""
    cwe, pattern = lookup(finding.get("rule_id", ""), finding.get("cwe"),
                          finding.get("vulnerability_type", ""))
    line = finding.get("start_line")
    where = f"At line {line}, " if line else ""
    path = finding.get("file_path", "")
    record = guidance_for(cwe, detect_language(path), finding.get("guidance_metadata"), "", path, None)
    if record:
        location = f"Review line {line}. " if line else ""
        return (f"{location}{record.required} {record.apis}\n"
                f"Preserve {record.preserve}\nCheck {record.verify}")
    if cwe == "CWE-502" and path.lower().endswith(".java"):
        return (where + "replace ObjectInputStream on untrusted input with a parser that binds to a "
                "fixed Java request type. Validate field values and limit input size. Keep unrestricted "
                "polymorphic typing disabled. If existing clients send Java-serialized objects, coordinate "
                "the format migration with those clients. Test valid requests and rejection of malformed, "
                "oversized and unexpected input.")
    if cwe == "CWE-89" and path.lower().endswith(".java"):
        return (where + "keep the SQL structure constant. With JDBC, use a PreparedStatement with ? "
                "for each value, bind each parameter with the matching setter and call executeQuery() "
                "or executeUpdate() without a SQL argument. With an ORM, use its parameter binding. "
                "Test normal input and a value containing an apostrophe.")
    pattern = language_template(cwe, detect_language(path), pattern)
    if not pattern:
        return ""
    return (f"Review line {line}. " if line else "") + pattern


def _to_response(result: FixResult, finding=None) -> AIFixResponse:
    evidence = verification_policy.publish(result)
    status = result.status
    verified = status == "verified"
    level = "verified" if verified else "partial" if status == "unverified" else "failed" if evidence else "none"
    reasons = [result.check_details.get(name) or f"{name} was not completed"
               for name, item in evidence.items() if item["status"] != "pass"]
    analysis = result.analysis or result.error
    changes = result.changes_made or ([result.error] if result.error else [])
    if status == "no_fix" and result.attempt_history and not evidence:
        # Exception text and repair prompts can contain provider or source data.
        analysis = next((entry["message"] for entry in reversed(result.attempt_history)
                         if entry["outcome"] != "unused"), "No response was evaluated before the deadline.")
        changes = [analysis]
    return AIFixResponse(
        success=verified,
        vulnerability_analysis=analysis,
        code_analysis="",
        fix_explanation=(_manual_guidance(finding) if finding and status == "no_fix" and not result.diff
                         else result.explanation),
        original_code=result.original_code,
        fixed_code=result.fixed_code,
        changes_made=changes,
        security_improvement="",
        status=status,
        verification_level=level,
        verification_complete=bool(evidence) and all(
            item["status"] in {"pass", "fail"} for item in evidence.values()
        ),
        verification_evidence=evidence,
        verification_reasons=reasons,
        attempt_history=result.attempt_history,
        diff=result.diff,
        checks=result.checks,
        check_details=result.check_details,
        guardrails=result.guardrails,
        critic=result.critic,
        orchestration=result.orchestration,
        confidence=result.confidence if verified else "low",
        attempts=result.attempts,
        model_used=result.model_used,
    )


class FixFeedbackRequest(BaseModel):
    model_config = {"protected_namespaces": ()}
    fix_id: str = ""
    repo_owner: str
    repo_name: str
    file_path: str
    rule_id: str
    start_line: int = 0
    accepted: bool
    status: str = ""
    confidence: str = ""
    model_used: str = ""
    attempts: int = 0
    note: str = ""


def _append_eval_record(record: dict) -> None:
    with open(AI_FIX_EVAL_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


@router.post("/fix-feedback")
async def record_fix_feedback(payload: FixFeedbackRequest, request: Request):
    """Record the developer's Accept/Reject decision for offline evaluation."""
    from backend.scanning_repos.routes import get_user_id
    user_id = await get_user_id(request)
    if user_id == "anonymous":
        raise HTTPException(status_code=401, detail="Authentication required")

    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "user_id": user_id,
        "repo_owner": payload.repo_owner,
        "repo_name": payload.repo_name,
        "file_path": payload.file_path,
        "rule_id": payload.rule_id,
        "start_line": payload.start_line,
        "accepted": bool(payload.accepted),
        "status": payload.status,
        "confidence": payload.confidence,
        "model_used": payload.model_used,
        "attempts": payload.attempts,
        "note": payload.note[:500],
    }
    if payload.fix_id:
        receipt = results.receipts.get((user_id, payload.fix_id))
        if not receipt:
            raise HTTPException(status_code=404, detail="Fix expired or unavailable")
        record.update(receipt)
    try:
        await asyncio.to_thread(_append_eval_record, record)
    except Exception as exc:  # eval capture must never break the UI
        logger.warning("eval capture failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Feedback could not be saved") from None
    return {"ok": True}


def _record_configuration(base_url, models, fallback, rotation_mgr, external):
    mode = os.getenv("AI_FIX_GENERATION_MODE", "simple")
    window = deadline.PRIMARY_WINDOW if mode == "simple" else deadline.GENERATION + deadline.BORROW
    if (models == [NVIDIA_PRIMARY_MODEL] and not fallback and pipeline.MAX_REPAIRS > 0
            and os.getenv("AI_FIX_TIMEOUT_RECOVERY", "1") != "0"):
        window = deadline.GENERATION
    background = bool(deadline.current() and deadline.current().background)
    telemetry.configure(
        base_url, models, fallback, rotation_mgr, external, generation_mode=mode,
        timeout_s=deadline.JOB_PRIMARY if background else window, cooldown_s=0,
        total_s=deadline.JOB_TOTAL if background else min(deadline.TOTAL, deadline.WEB_REQUEST_LIMIT),
        setup_s=deadline.SETUP, verification_s=deadline.VERIFY, attempts=deadline.ATTEMPTS,
        overhead_s=deadline.OVERHEAD,
        fallback_timeout_s=(deadline.JOB_BACKUP if background else deadline.GENERATION + deadline.BORROW) if fallback else None,
        per_finding=_limiter.per_finding_max, per_user_min=_limiter.per_user_per_min,
        min_interval_s=pipeline._min_call_interval(), repairs=pipeline.MAX_REPAIRS,
        temperature=pipeline.TEMPERATURE, max_tokens=pipeline.MAX_TOKENS,
    )


@router.post("/fix-vulnerability", response_model=AIFixResponse)
async def fix_vulnerability_with_ai(payload: AIFixRequest, request: Request):
    with telemetry.request_report(), deadline.interactive(web=True):
        try:
            async with asyncio.timeout(deadline.remaining()):
                return await _fix(payload, request)
        except TimeoutError:
            raise HTTPException(status_code=504, detail="AI fix request timed out") from None


async def _prepare(payload: AIFixRequest, request: Request, *, defer_source=False):
    logger.info("AI fix stage=preparation")
    # 1) Authenticate
    from backend.scanning_repos.routes import get_user_id
    with telemetry.stage("authentication"):
        user_id = await get_user_id(request)
    if user_id == "anonymous":
        raise HTTPException(status_code=401, detail="Authentication required")

    # 2) Authorise + load the authoritative finding from the database
    with telemetry.stage("authorization"):
        finding = await _authorize_and_load_finding(user_id, payload)
    settings = get_settings()
    if not settings["models"]:
        raise HTTPException(
            status_code=500,
            detail="No fix model configured (set FIX_MODELS or FIX_MODEL)",
        )

    if defer_source and not request.cookies.get("github_access_token"):
        raise HTTPException(401, "GitHub session required")
    full_code = None if defer_source else await _source(payload, request, finding)

    settings = dict(settings)
    settings["models"] = routing.order(settings["models"], detect_language(finding["file_path"]),
                                       settings["base_url"], _external_scanner_verification_enabled(),
                                       finding.get("cwe") or "")
    return user_id, finding, settings, full_code


async def _source(payload, request, finding):
    return await asyncio.to_thread(
        telemetry.timed, "source", load_source, payload.repo_owner, payload.repo_name, finding["file_path"],
        finding["commit_sha"], request.cookies.get("github_access_token"),
    )


def _related_reader(owner, repo, commit, token):
    """Bind optional context to the target's authorized repository and immutable revision."""
    def read(path):
        try:
            return load_source(owner, repo, path, commit, token)
        except HTTPException as error:
            return None if error.status_code == 404 else ""
    return read


async def _fix(payload: AIFixRequest, request: Request):
    with deadline.stage(deadline.SETUP):
        async with asyncio.timeout(deadline.remaining()):
            prepared = await _prepare(payload, request)
    return await _prepared_fix(payload, request, prepared)


def _scope(payload, prepared):
    image = build.snapshot(payload.repo_owner, payload.repo_name, prepared[1]["commit_sha"])
    return identity.identity(payload, prepared, _external_scanner_verification_enabled(), image), image


async def _prepared_fix(payload, request, prepared):
    key, image = _scope(payload, prepared)
    retry = getattr(request, "query_params", {}).get("regenerate") == "1"
    if job_service.current.get() is None:
        return await results.share_generation(
            (key, retry), lambda: _cached_fix(payload, request, prepared, key, image, retry))
    return await _cached_fix(payload, request, prepared, key, image, retry)


async def _cached_fix(payload, request, prepared, key, image, retry):
    if os.getenv("AI_FIX_CACHE") != "1":
        return await _generate(payload, request, prepared, key, image)
    async with results.serialize(key):
        try:
            hit = results.verified.get(key)
        except Exception:
            hit = None
        if verification_policy.cacheable(hit) and not retry:
            telemetry.finish("cache_hit")
            logger.info("AI fix stage=cache_hit")
            return hit
        response = await _generate(payload, request, prepared, key, image)
        job = job_service.current.get()
        if (verification_policy.cacheable(response)
                and not (job and job.stage == "cancelled")):
            try:
                results.verified.put(key, response)
            except Exception:
                logger.warning("Result cache unavailable")
        return response


async def _validate_candidates(result, image, path, original):
    """Only try another distinct candidate after a confirmed regression."""
    options = [result, *result.alternatives]
    result.alternatives = []
    for candidate in options:
        if not candidate.diff or not candidate.candidate:
            return candidate
        candidate.attempts = result.attempts
        candidate.attempt_history = result.attempt_history
        job_service.progress("validation", checks=candidate.checks)
        if getattr(candidate, "_project_evidence", None) is not None:
            status, detail = candidate._project_evidence
        elif candidate.patch_strategy == "multi_file":
            status, detail = "skipped", "Review both files together. The test worker only applies a single file."
        else:
            try:
                # Leave time to publish a source-checked candidate even if
                # the project runner cannot return evidence before expiry.
                with deadline.stage(deadline.JOB_PROJECT, deadline.OVERHEAD):
                    async with asyncio.timeout(deadline.remaining()):
                        status, detail = await asyncio.to_thread(evidence.evaluate, image, path, original,
                                                                 candidate.candidate, job_service.progress)
            except TimeoutError:
                status, detail = "timeout", "Project verification timed out. Runtime behavior is unverified."
            except Exception as exc:
                logger.warning("AI fix project verification unavailable (%s)", type(exc).__name__)
                status, detail = "error", "Project verification unavailable. Runtime behavior is unverified."
        evidence.apply(candidate, status, detail)
        if status == "skipped":
            logger.info("AI fix project_tests=skipped reason=%s", detail)
        entry = candidate.delivery_entry
        if entry is not None:
            entry["checks"] = dict(candidate.checks)
            entry["project_test_detail"] = detail
            entry["selected"] = bool(candidate.diff)
            if status == "fail":
                entry.update(outcome="project_failed", message=MESSAGES["project_failed"])
                from . import failure_log
                failure_log.reject(getattr(candidate, "_diagnostic", None), "project_failed")
        if status != "fail":
            return candidate
    return result


async def _generate(payload, request, prepared, key, image):
    user_id, finding, settings, full_code = prepared
    settings = dict(settings)
    # 4) Build the model callables (any OpenAI-compatible endpoint)
    base_url = settings["base_url"]
    # The legacy key rotation manager is provider-agnostic; use it whenever a
    # rotation list is configured, including the active Vyce-compatible base.
    rotation_mgr = get_rotation_manager()
    cwe, fix_template = lookup(
        finding["rule_id"], finding.get("cwe"), finding.get("vulnerability_type", ""),
    )
    language = detect_language(finding["file_path"])
    external = _external_scanner_verification_enabled()
    fallback, fallback_base = _configured_fallback(base_url, language, cwe, external)
    available = [model for model in settings["models"] if provider_health.health.available(base_url, model)]
    if available:
        settings["models"] = available
    cooling = bool(routing.smart() and fallback and privacy.public_origin(base_url) != "blocked"
                   and not available)
    backup_only = cooling or not (inferway_guest(base_url) or rotation_mgr or settings["single_api_key"])
    if not backup_only:
        generate = make_openai_compatible_generator(
            rotation_mgr, settings["single_api_key"], base_url,
            settings["fallback_model"] if settings["fallback_model"] in settings["models"][1:] else None,
            timeout=(deadline.JOB_PRIMARY if deadline.current() and deadline.current().background
                     else deadline.PRIMARY_WINDOW), max_cooldown_wait=0,
        )
        if (fallback and len(available) == 1 and not rotation_mgr
                and privacy.public_origin(base_url) != "blocked"
                and not _coordinated(base_url, fallback_base)
                and routing.prefer_backup(base_url, available[0], fallback_base, fallback[0],
                                          language, cwe, external)):
            # Move the complete generator, including its endpoint-bound credential.
            preferred, fallback = fallback, (available[0], generate)
            settings["models"], generate = [preferred[0]], preferred[1]
            base_url, fallback_base = fallback_base, base_url
            logger.info("AI fix routing=reviewed_pair")
    elif fallback:
        base_url = fallback_base
        rotation_mgr = None
        model, generate = fallback
        settings["models"] = [model]
        fallback = None
    else:
        raise HTTPException(
            status_code=500,
            detail="No AI provider configured. Set AI_FIX_API_KEY (and AI_FIX_BASE_URL) in .env",
        )
    fix_template = language_template(cwe, language, fix_template)

    finding_key = (
        f"{payload.repo_owner}/{payload.repo_name}:{finding['commit_sha']}:"
        f"{finding['rule_id']}:{finding['file_path']}:{finding['start_line']}"
    )

    _record_configuration(base_url, settings["models"], fallback, rotation_mgr, external)
    # 5) Run the verification-first pipeline off the event loop
    try:
        result = await asyncio.to_thread(
            run_fix_pipeline,
            full_code=full_code,
            file_path=finding["file_path"],
            finding=finding,
            generate=generate,
            fallback_provider=fallback,
            cwe=cwe,
            fix_template=fix_template,
            finding_message=finding.get("message", ""),
            vulnerability_type=finding.get("vulnerability_type", ""),
            severity=finding.get("severity", ""),
            models=settings["models"],
            limiter=_limiter,
            finding_key=finding_key,
            user_key=user_id,
            verify_external_scanner=external,
            project_image=image,
            enforce_contract=True,
            repository_index=index.for_revision(user_id, payload.repo_owner, payload.repo_name, finding["commit_sha"]),
            roles=roles.configured(make_openai_compatible_generator),
            recover_model_timeout=os.getenv("AI_FIX_TIMEOUT_RECOVERY", "1") != "0",
            backup_only=backup_only,
            multi_model_repair=bool(fallback and _coordinated(base_url, fallback_base)),
            read_related=source.once(_related_reader(payload.repo_owner, payload.repo_name, finding["commit_sha"],
                                         request.cookies.get("github_access_token"))),
        )
    except Exception as e:
        logger.error("AI fix pipeline error: %s", type(e).__name__)
        raise HTTPException(status_code=500, detail="AI fix failed — please try again")

    if result.status == "rate_limited":
        raise HTTPException(status_code=429, detail=result.error or "Too many AI fix requests")

    result = await _validate_candidates(result, image, finding["file_path"], full_code)
    for entry in result.attempt_history:
        if entry["role"] == "local":
            continue
        origin = fallback_base if entry["role"] == "backup" else base_url
        entry["provider"] = PROVIDER_LABELS.get(origin, "Configured endpoint")
        if backup_only:
            entry["route_reason"] = "cooldown" if cooling else "primary_unconfigured"
    logger.info("AI fix attempt outcomes=%s", telemetry.outcome_summary(result.attempt_history))
    response = _to_response(result, finding)
    logger.info("AI fix result status=%s attempts=%d patch=%s checks=%s",
                response.status, result.attempts, bool(response.diff),
                ",".join(f"{name}={value}" for name, value in result.checks.items()) or "none")
    if response.diff:
        fingerprint = identity.digest(response.diff)
        response.fix_id = identity.digest([key, fingerprint, result.model_used, result.attempts, result.checks])
        meta = finding.get("guidance_metadata")
        results.receipts.put((user_id, response.fix_id), dict(
            fix_id=response.fix_id, candidate_fingerprint=fingerprint,
            language=detect_language(finding["file_path"]),
            framework=meta.get("framework") if isinstance(meta, dict) else None,
            file_path=finding["file_path"], rule_id=finding["rule_id"], start_line=finding["start_line"],
            repo_name=payload.repo_name, repo_owner=payload.repo_owner, model_used=result.model_used,
            attempts=result.attempts, checks=result.checks, status=response.status, confidence=response.confidence))
    telemetry.record_delivery(result, response)
    telemetry.finish(response.status)
    return response


@router.post("/fix-vulnerability-async")
async def queue_fix_vulnerability(payload: AIFixRequest, request: Request):
    """Queue an AI fix without changing the legacy synchronous endpoint."""
    if not _async_jobs_enabled():
        raise HTTPException(status_code=404, detail="Background AI fix jobs are disabled")

    try:
        with deadline.interactive(web=True, background=True) as budget, deadline.stage(deadline.SETUP):
            async with asyncio.timeout(deadline.remaining()):
                prepared = await _prepare(payload, request, defer_source=True)
                owner = prepared[0]
                # Scope by authorized finding and immutable commit. Result
                # caches still require the fingerprint of the retrieved bytes.
                key, _ = _scope(payload, prepared)
                job, created = await job_service.create(owner, key)
    except TimeoutError:
        raise HTTPException(504, "AI fix job preparation timed out") from None
    if created:
        async def execute():
            with telemetry.request_report(), deadline.interactive(web=True, background=True, end=budget.end):
                async with asyncio.timeout(deadline.remaining()):
                    job.policy_version = verification_policy.POLICY_VERSION
                    ready = prepared
                    if prepared[3] is None:
                        job_service.progress("retrieval")
                        with deadline.stage(deadline.JOB_SOURCE):
                            async with asyncio.timeout(deadline.remaining()):
                                source_text = await _source(payload, request, prepared[1])
                        ready = (*prepared[:3], source_text)
                    job_service.progress("analysis")
                    response = await _prepared_fix(payload, request, ready)
                    job.receipt = results.receipts.get((owner, response.fix_id))
                    return response.model_dump()

        job_service.tasks[job.job_id] = asyncio.create_task(job_service.execute(job, execute))
    return {"job_id": job.job_id, "stage": job.stage, "created": created,
            "status_url": f"/api/ai/fix-jobs/{job.job_id}"}


async def _owned_job(job_id, request):
    from backend.scanning_repos.routes import get_user_id
    owner = await get_user_id(request)
    if owner == "anonymous":
        raise HTTPException(401, "Authentication required")
    job = await job_service.owned(job_id, owner)
    if not job:
        raise HTTPException(404, "AI fix job not found or expired")
    return job


@router.delete("/fix-jobs/{job_id}")
async def cancel_fix_job(job_id: str, request: Request):
    job = await _owned_job(job_id, request)
    if job.stage not in job_service.terminal:
        job.transition("cancelled")
        if not await job_service.save(job):
            return {"stage": (await _owned_job(job_id, request)).stage}
        task = job_service.tasks.pop(job_id, None)
        if task:
            task.cancel()
    return {"stage": job.stage}


@router.get("/fix-jobs/{job_id}")
async def get_fix_job(job_id: str, request: Request):
    job = await _owned_job(job_id, request)
    if job.stage == "done" and job.policy_version != verification_policy.POLICY_VERSION:
        raise HTTPException(410, "Verification policy changed. Request a fresh review.")
    if job.receipt and job.stage == "done":
        results.receipts.put((job.user_id, job.receipt["fix_id"]), job.receipt)
    return dict(job_id=job.job_id, stage=job.stage, stages=job.stages,
                created_at=job.created_at, updated_at=job.updated_at,
                expires_in=max(0, job.updated_at + job_service.JOB_MAX_AGE_S - time.time()),
                attempts=job.attempts, model=job.model, checks=job.checks,
                result=job.result if job.stage == "done" else None, error=job.error)


@router.get("/health")
async def health_check():
    settings = get_settings()
    rotation_mgr = get_rotation_manager()
    key_status = rotation_mgr.get_status() if rotation_mgr else {}
    return {
        "status": "healthy",
        "project_verification": build.readiness(),
        "provider": privacy.public_origin(settings["base_url"]),
        "base_url": privacy.public_origin(settings["base_url"]),
        "models": settings["models"],
        "critic": "disabled",
        "github_configured": bool(os.getenv("GITHUB_TOKEN")),
        "rotation_enabled": rotation_mgr is not None,
        "api_keys": {
            "total": len(key_status),
            "available": sum(1 for s in key_status.values() if s["available"]),
        } if rotation_mgr else {"single_key": bool(settings["single_api_key"])},
        "version": "4.0.0",
    }


@router.get("/api-status")
async def api_key_status():
    rotation_mgr = get_rotation_manager()
    if not rotation_mgr:
        settings = get_settings()
        return {
            "configured": bool(settings["single_api_key"]) or (
                inferway_guest(settings["base_url"]) and privacy.public_origin(settings["base_url"]) != "blocked"
            ),
            "mode": "guest" if inferway_guest(settings["base_url"]) else "single_key",
            "rotation_enabled": False,
            "provider": privacy.public_origin(settings["base_url"]),
            "models": settings["models"],
            "critic": "disabled",
        }
    status = rotation_mgr.get_status()
    return {
        "configured": True,
        "mode": "rotation",
        "provider": privacy.public_origin(get_settings()["base_url"]),
        "base_url": privacy.public_origin(get_settings()["base_url"]),
        "models": get_settings()["models"],
        "critic": "disabled",
        "rotation_enabled": True,
        "total_keys": len(rotation_mgr.api_keys),
        "available_keys": sum(1 for s in status.values() if s["available"]),
        "has_available": rotation_mgr.has_available_keys(),
        "next_available": rotation_mgr.get_next_available_time(),
    }


# ============================================================================
# Startup warm-up
# ============================================================================
#
# The custom-rule set is loaded in the background so the first real request does
# not pay its import cost. External Semgrep warm-up is only done when the slow
# opt-in verification path is enabled.

def _warm_verification_caches() -> None:
    try:
        from .repair.local import JINJA_AUTOESCAPE
        from .verification import _custom_rules, _semgrep_available, _single_rule_yaml, warm_scan_path
        _custom_rules()
        if _external_scanner_verification_enabled():
            _semgrep_available()
            warm_scan_path()
            _single_rule_yaml(JINJA_AUTOESCAPE, "warmup.py")
    except Exception as e:  # pragma: no cover - never block startup
        logging.getLogger(__name__).debug("ai-fix warm-up skipped: %s", e)


threading.Thread(target=_warm_verification_caches, daemon=True,
                 name="ai-fix-warmup").start()
