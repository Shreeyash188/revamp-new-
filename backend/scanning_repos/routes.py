"""
API routes for repository scanning.

Three-path scanning architecture:
  PATH 1 — First scan / no previous scan → full repo scan
  PATH 2 — Same commit as last scan → return DB results instantly, no scan
  PATH 3 — New commit detected → full scan of the whole repository

FIX: branch parameter now falls back to repo.default_branch (stored in DB)
     so repos whose default branch is not 'main' (e.g. 'master') no longer
     produce 422 errors when fetching commit info from GitHub.
"""
import uuid
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, HTTPException, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from ..auth.authentication import store as auth_store, JWTManager
from .config import logger, MAX_CONCURRENT_SCANS, SEMGREP_APP_TOKEN
from .models import ScanRequest, ScanStatus, ScanResult
from .utils import get_semgrep_token
from .background_tasks import (
    perform_scan,
    initialize_scan,
    get_scan_result,
    get_all_scan_results,
    get_active_scans,
    delete_scan,
    get_user_scans,
)
from .commit_tracker import CommitTracker
from .scan_policy import scan_strategy
from sqlalchemy import select

router = APIRouter()


async def get_user_id(request: Request) -> str:
    """Extract user_id from request cookies or JWT token."""
    import uuid as uuid_module
    user_id = None

    session_token = request.cookies.get("session_token")
    if session_token:
        try:
            payload = await JWTManager.verify_token(session_token)
            if payload:
                user_id = payload.get("user_id") or payload.get("id")

                # Fallback: old tokens (issued when DB was unavailable) may have
                # user_id=None. Look up the real UUID via email (sub) from the DB.
                if not user_id and "sub" in payload:
                    email = payload["sub"]
                    try:
                        from backend.database import config as db_config
                        from backend.database.service import DatabaseService
                        if db_config.is_db_available() and db_config.AsyncSessionLocal:
                            async with db_config.AsyncSessionLocal() as db:
                                db_user = await DatabaseService.get_user_by_email(db, email)
                                if db_user:
                                    user_id = str(db_user.id)
                    except Exception as db_error:
                        logger.warning(f"Database lookup failed (session fallback): {db_error}")
        except Exception as e:
            logger.debug(f"Session decode failed: {e}")

    if not user_id:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            try:
                token = auth_header.split(" ")[1]
                payload = await JWTManager.verify_token(token)
                if payload:
                    user_id = payload.get("user_id") or payload.get("id")

                    if not user_id and "sub" in payload:
                        email = payload["sub"]
                        try:
                            from backend.database import config as db_config
                            from backend.database.service import DatabaseService
                            if db_config.is_db_available() and db_config.AsyncSessionLocal:
                                async with db_config.AsyncSessionLocal() as db:
                                    db_user = await DatabaseService.get_user_by_email(db, email)
                                    if db_user:
                                        user_id = str(db_user.id)
                        except Exception as db_error:
                            logger.warning(f"Database lookup failed: {db_error}")
            except Exception as e:
                logger.error(f"Error extracting from JWT: {e}")

    if user_id and user_id != "anonymous":
        try:
            return str(uuid_module.UUID(user_id))
        except (ValueError, AttributeError):
            logger.warning(f"Invalid UUID format: {user_id}")

    return "anonymous"


def _resolve_branch(requested_branch: Optional[str], repo_default_branch: Optional[str]) -> str:
    """
    Return the branch to use for GitHub API calls.

    Priority:
      1. The branch explicitly requested by the caller (e.g. from the frontend)
      2. The default_branch stored on the Repository record in the DB
      3. Hard fallback: "main"

    This prevents 422 errors for repos whose default branch is not 'main'.
    """
    if requested_branch and requested_branch != "main":
        # Caller explicitly chose a non-default branch — honour it.
        return requested_branch
    if repo_default_branch:
        return repo_default_branch
    return requested_branch or "main"


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: Load previous scan results from DB as in-memory format
# ─────────────────────────────────────────────────────────────────────────────

def _cacheable_scan_query(repository_id: uuid.UUID, user_id: uuid.UUID, commit_sha: str):
    from backend.database.scan_models import ScanHistory

    return select(ScanHistory).where(
        ScanHistory.repository_id == repository_id,
        ScanHistory.user_id == user_id,
        ScanHistory.status == "completed",
        ScanHistory.last_commit_sha == commit_sha,
        ScanHistory.scan_metadata["scanned_commit"].as_string() == commit_sha,
        ScanHistory.error_message.is_(None),
    ).order_by(ScanHistory.completed_at.desc()).limit(1)


async def _load_previous_scan_as_result(
    user_id: str,
    repo_owner: str,
    repo_name: str,
    commit_sha: str,
) -> Optional[dict]:
    """
    Load the most recent successful scan for the requested commit in the same
    dict format as _scan_results so the frontend gets a consistent response.
    Returns None if no completed scan exists.
    """
    try:
        from backend.database import config as db_config
        from backend.database.scan_models import Repository, Vulnerability
        from sqlalchemy import and_

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            return None

        import uuid as _uuid_mod
        try:
            user_uuid_val = _uuid_mod.UUID(user_id)
        except (ValueError, AttributeError):
            logger.warning(f"_load_previous_scan_as_result: invalid user_id {user_id!r}")
            return None

        async with db_config.AsyncSessionLocal() as db:
            repo_result = await db.execute(
                select(Repository).where(
                    and_(
                        Repository.user_id == user_uuid_val,
                        Repository.owner == repo_owner,
                        Repository.name == repo_name,
                    )
                )
            )
            repository = repo_result.scalar_one_or_none()
            if not repository:
                return None

            scan_result = await db.execute(
                _cacheable_scan_query(repository.id, user_uuid_val, commit_sha)
            )
            scan = scan_result.scalar_one_or_none()
            if not scan:
                return None

            vuln_result = await db.execute(
                select(Vulnerability).where(Vulnerability.scan_id == scan.id)
            )
            vuln_rows = vuln_result.scalars().all()

            vulnerabilities = []
            severity_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0, "warning": 0}

            for v in vuln_rows:
                sev = (v.severity or "INFO").upper()
                severity_counts[sev.lower()] = severity_counts.get(sev.lower(), 0) + 1
                vulnerabilities.append({
                    "id": str(v.id),
                    "scanner": v.scanner_name,
                    "rule_id": v.rule_id,
                    "severity": v.severity,
                    "message": v.message,
                    "vulnerability_type": v.vulnerability_type,
                    "location": {
                        "file": v.file_path,
                        "start_line": v.start_line,
                        "end_line": v.end_line,
                        "start_col": v.start_column,
                        "end_col": v.end_column,
                    },
                    "cwe": v.cwe_ids,
                    "owasp": v.owasp_categories,
                    "confidence": v.confidence,
                    "code_snippet": v.code_snippet,
                })

            return {
                "scan_id": scan.scan_id,
                "user_id": user_id,
                "repo_owner": repo_owner,
                "repo_name": repo_name,
                "repo_url": f"https://github.com/{repo_owner}/{repo_name}",
                "status": "completed",
                "vulnerabilities": vulnerabilities,
                "scanner_used": scan.scanner_used or "semgrep",
                "total_issues": scan.total_vulnerabilities or 0,
                "severity_summary": severity_counts,
                "detected_languages": list(scan.detected_languages or []),
                "error_message": None,
                "scan_duration": scan.scan_duration_seconds,
                "repo_size_mb": scan.repo_size_mb,
                "started_at": scan.started_at.isoformat() if scan.started_at else None,
                "completed_at": scan.completed_at.isoformat() if scan.completed_at else None,
                "commit_sha": scan.last_commit_sha,
                "is_incremental": False,
                "files_scanned": None,
                "files_skipped": None,
                "changed_files_count": None,
                "scan_strategy": "cached",
                "served_from_cache": True,
            }

    except Exception as exc:
        logger.error(f"Failed to load previous scan from DB: {exc}", exc_info=True)
        return None


# ─────────────────────────────────────────────────────────────────────────────
# ELIGIBILITY CHECK
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/repos/{owner}/{repo}/check-eligibility")
async def check_scan_eligibility(
    owner: str,
    repo: str,
    request: Request,
    branch: Optional[str] = "main",
):
    """
    Check if repository can be scanned and hint which path will be taken.
    Does NOT modify any database state.

    FIX: resolves the actual branch to use from the DB record's default_branch
    before calling GitHub, so repos with a non-'main' default branch no longer
    return 422 and cause the frontend to show "Could not fetch commit information".
    """
    try:
        github_token = request.cookies.get("github_access_token")
        if not github_token:
            raise HTTPException(status_code=401, detail="GitHub token required")

        user_id = await get_user_id(request)
        if user_id == "anonymous":
            raise HTTPException(status_code=401, detail="Authentication required — please log in")

        from backend.database import config as db_config
        from backend.database.scan_models import Repository

        # ── Look up repo record first so we can resolve the real branch ──────
        repository = None
        if db_config.is_db_available() and db_config.AsyncSessionLocal:
            import uuid as _uuid_mod
            try:
                user_uuid_val = _uuid_mod.UUID(user_id)
            except (ValueError, AttributeError):
                raise HTTPException(status_code=400, detail="Invalid user session")
            async with db_config.AsyncSessionLocal() as db:
                result = await db.execute(
                    select(Repository).where(
                        Repository.user_id == user_uuid_val,
                        Repository.owner == owner,
                        Repository.name == repo,
                    )
                )
                repository = result.scalar_one_or_none()

        # Resolve the branch to use for GitHub API calls
        effective_branch = _resolve_branch(
            branch,
            repository.default_branch if repository else None,
        )

        latest_commit = await CommitTracker.get_latest_commit(
            github_token, owner, repo, effective_branch
        )

        if not latest_commit:
            return {
                "eligible": True,
                "reason": "Unable to verify commits — allowing scan",
                "remaining_scans": CommitTracker.INITIAL_SCAN_ALLOWANCE,
                "latest_commit": "unknown",
                "commit_message": "Could not fetch commit info",
                "is_first_scan": True,
                "has_new_commits": False,
                "new_commits_count": 0,
                "last_scanned_commit": None,
                "scan_strategy": "full",
            }

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            return {
                "eligible": True,
                "reason": "First scan (database unavailable)",
                "remaining_scans": CommitTracker.INITIAL_SCAN_ALLOWANCE,
                "latest_commit": latest_commit["sha"][:7],
                "commit_message": latest_commit["message"][:100],
                "is_first_scan": True,
                "has_new_commits": False,
                "new_commits_count": 0,
                "last_scanned_commit": None,
                "scan_strategy": "full",
            }

        if not repository:
            return {
                "eligible": True,
                "reason": "First scan of this repository",
                "remaining_scans": CommitTracker.INITIAL_SCAN_ALLOWANCE,
                "latest_commit": latest_commit["sha"][:7],
                "commit_message": latest_commit["message"][:100],
                "is_first_scan": True,
                "has_new_commits": False,
                "new_commits_count": 0,
                "last_scanned_commit": None,
                "scan_strategy": "full",
            }

        async with db_config.AsyncSessionLocal() as db:
            result = await db.execute(
                select(Repository).where(Repository.id == repository.id)
            )
            repository_fresh = result.scalar_one_or_none()

            is_eligible, reason, remaining, has_new_commits = \
                await CommitTracker.check_scan_eligibility(
                    db, str(repository_fresh.id), latest_commit["sha"]
                )

            new_commits_count = 0
            last_scanned = None

            if repository_fresh.last_scan_commit_sha:
                last_scanned = repository_fresh.last_scan_commit_sha[:7]
                if latest_commit["sha"] != repository_fresh.last_scan_commit_sha:
                    new_commits = await CommitTracker.get_commits_since(
                        github_token, owner, repo,
                        repository_fresh.last_scan_commit_sha, effective_branch,
                    )
                    new_commits_count = len(new_commits)

            is_first = repository_fresh.last_scan_commit_sha is None
            same_commit = (
                repository_fresh.last_scan_commit_sha is not None
                and latest_commit["sha"] == repository_fresh.last_scan_commit_sha
            )

            strategy = "full"
            if same_commit:
                cached = (await db.execute(_cacheable_scan_query(
                    repository_fresh.id, user_uuid_val, latest_commit["sha"],
                ))).scalar_one_or_none()
                if cached is not None:
                    strategy = "cached"
                is_eligible = True
                reason = "Scan result is available" if cached is not None else "A fresh scan is required for this commit"

            return {
                "eligible": is_eligible,
                "reason": reason,
                "remaining_scans": remaining if not has_new_commits else CommitTracker.INITIAL_SCAN_ALLOWANCE,
                "latest_commit": latest_commit["sha"][:7],
                "commit_message": latest_commit["message"][:100],
                "is_first_scan": is_first,
                "has_new_commits": has_new_commits,
                "new_commits_count": new_commits_count,
                "last_scanned_commit": last_scanned,
                "scan_strategy": strategy,
            }

    except HTTPException:
        # Deliberate responses (401 not authenticated, 400 bad session, …) must
        # propagate to the client instead of being swallowed by the broad
        # handler below — otherwise a logged-out user gets a fake "eligible"
        # payload and the server logs a spurious ERROR.
        raise
    except Exception as e:
        logger.error(f"Eligibility check failed: {e}", exc_info=True)
        return {
            "eligible": True,
            "reason": "Eligibility check error — allowing scan",
            "remaining_scans": CommitTracker.INITIAL_SCAN_ALLOWANCE,
            "latest_commit": "error",
            "commit_message": "Error checking commits",
            "is_first_scan": True,
            "has_new_commits": False,
            "new_commits_count": 0,
            "last_scanned_commit": None,
            "scan_strategy": "full",
        }


# ─────────────────────────────────────────────────────────────────────────────
# START SCAN — Three-path routing
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/repos/{owner}/{repo}/scan")
async def start_scan(
    owner: str,
    repo: str,
    request: Request,
    background_tasks: BackgroundTasks,
    branch: Optional[str] = "main",
    force: bool = False,
):
    """
    Start vulnerability scan — routes to one of three paths:

    PATH 1 (first scan):    full scan, no DB history
    PATH 2 (no changes):    return existing DB results instantly, no scan launched
    PATH 3 (new commits):   full scan of the whole repository

    force=True skips PATH 2 — always triggers a new scan.

    FIX: resolves the effective branch from the DB record's default_branch
    before calling GitHub, preventing 422 / 400 errors for repos whose
    default branch is not 'main'.
    """
    try:
        github_token = request.cookies.get("github_access_token")
        if not github_token:
            raise HTTPException(status_code=401, detail="GitHub token required")

        user_id = await get_user_id(request)
        if user_id == "anonymous":
            raise HTTPException(status_code=401, detail="Authentication required — please log in")

        from backend.database import config as db_config
        from backend.database.scan_models import Repository

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            raise HTTPException(status_code=503, detail="Database not available")

        import uuid as _uuid_mod
        try:
            user_uuid_val = _uuid_mod.UUID(user_id)
        except (ValueError, AttributeError):
            raise HTTPException(status_code=400, detail="Invalid user session")

        last_scan_commit_sha: Optional[str] = None
        repository = None

        async with db_config.AsyncSessionLocal() as db:
            result = await db.execute(
                select(Repository).where(
                    Repository.user_id == user_uuid_val,
                    Repository.owner == owner,
                    Repository.name == repo,
                )
            )
            repository = result.scalar_one_or_none()

            if not repository:
                # PATH 1: First scan — create repo record so we can store default_branch
                from backend.database.scan_service import ScanService
                repository = await ScanService.get_or_create_repository(
                    db=db,
                    user_id=str(user_uuid_val),
                    owner=owner,
                    repo_name=repo,
                    github_url=f"https://github.com/{owner}/{repo}",
                    default_branch=branch,
                )
                await db.commit()
                await db.refresh(repository)
                logger.info(f"[PATH 1] First scan — created repo record for {owner}/{repo}")
            else:
                last_scan_commit_sha = repository.last_scan_commit_sha

        # ── Resolve the branch to use for all GitHub API calls ────────────────
        # Use the stored default_branch from the DB record so repos that don't
        # use 'main' as their default branch work correctly.
        effective_branch = _resolve_branch(
            branch,
            repository.default_branch if repository else None,
        )

        # ── Fetch latest commit using the resolved branch ─────────────────────
        latest_commit = await CommitTracker.get_latest_commit(
            github_token, owner, repo, effective_branch
        )
        if not latest_commit:
            raise HTTPException(
                status_code=400,
                detail="Could not fetch repository commit information",
            )

        current_commit_sha = latest_commit["sha"]

        async with db_config.AsyncSessionLocal() as db:
            result = await db.execute(
                select(Repository).where(Repository.id == repository.id)
            )
            repository = result.scalar_one_or_none()
            last_scan_commit_sha = repository.last_scan_commit_sha if repository else None

            # ── PATH 2: Same commit, not forced — return from DB ──────────────
            if scan_strategy(last_scan_commit_sha, current_commit_sha, force) == "cached":
                logger.info(
                    f"[PATH 2] No commits since last scan for {owner}/{repo} "
                    f"(commit: {current_commit_sha[:7]}) — serving from DB"
                )

                cached = await _load_previous_scan_as_result(
                    user_id=user_id,
                    repo_owner=owner,
                    repo_name=repo,
                    commit_sha=current_commit_sha,
                )

                # Zero findings is still a valid completed scan.  Reuse the
                # persisted result for this commit instead of rescanning it.
                if cached is not None:
                    synthetic_scan_id = cached["scan_id"]
                    from .background_tasks import _scan_results, _lock
                    with _lock:
                        _scan_results[synthetic_scan_id] = cached

                    logger.info(
                        f"[PATH 2] Returned {cached['total_issues']} cached vulnerabilities "
                        f"for {owner}/{repo} in <1s"
                    )
                    return {
                        "scan_id": synthetic_scan_id,
                        "status": "completed",
                        "message": (
                            f"No changes since last scan — results from "
                            f"{cached['completed_at'][:10] if cached.get('completed_at') else 'previous scan'}"
                        ),
                        "commit_sha": current_commit_sha[:7],
                        "scan_strategy": "cached",
                        "served_from_cache": True,
                        "total_issues": cached["total_issues"],
                    }
                else:
                    logger.warning(
                        f"[PATH 2] No cached results in DB for {owner}/{repo} "
                        f"— falling back to full scan"
                    )

            # ── Check eligibility for PATH 1 and PATH 3 ──────────────────────
            if not force:
                async with db_config.AsyncSessionLocal() as db2:
                    result2 = await db2.execute(
                        select(Repository).where(Repository.id == repository.id)
                    )
                    repo_fresh = result2.scalar_one_or_none()
                    if repo_fresh:
                        is_eligible, reason, remaining, has_new_commits = \
                            await CommitTracker.check_scan_eligibility(
                                db2, str(repo_fresh.id), current_commit_sha
                            )

                        if not is_eligible and last_scan_commit_sha != current_commit_sha:
                            raise HTTPException(status_code=403, detail=reason)

                        if has_new_commits:
                            await CommitTracker.reset_allowance_for_new_commits(
                                db2, str(repo_fresh.id), current_commit_sha
                            )

        # ── PATH 1 or PATH 3 — launch background scan ─────────────────────────
        scan_id = str(uuid.uuid4())
        semgrep_token = get_semgrep_token(SEMGREP_APP_TOKEN)

        if last_scan_commit_sha and last_scan_commit_sha != current_commit_sha:
            strategy_hint = "full"
            path = "PATH 3"
        else:
            strategy_hint = "full"
            path = "PATH 1"

        logger.info(
            f"[{path}] Launching {strategy_hint} scan [{scan_id}] "
            f"for {owner}/{repo}@{effective_branch} "
            f"(current: {current_commit_sha[:7]}, "
            f"prev: {last_scan_commit_sha[:7] if last_scan_commit_sha else 'none'})"
        )

        initialize_scan(
            scan_id=scan_id,
            repo_owner=owner,
            repo_name=repo,
            user_id=user_id,
            branch=effective_branch,
        )

        background_tasks.add_task(
            perform_scan,
            scan_id=scan_id,
            user_id=user_id,
            github_token=github_token,
            repo_owner=owner,
            repo_name=repo,
            branch=effective_branch,
            semgrep_token=semgrep_token,
            scanner_choice="semgrep",
            max_files=1000,
            current_commit_sha=current_commit_sha,
        )

        return {
            "scan_id": scan_id,
            "status": "queued",
            "message": f"Scan initiated for {owner}/{repo}",
            "commit_sha": current_commit_sha[:7],
            "scan_strategy": strategy_hint,
            "is_incremental": False,
            "served_from_cache": False,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to start scan for {owner}/{repo}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to start scan — please try again.")


# ─────────────────────────────────────────────────────────────────────────────
# SCAN HISTORY  (DB-backed, defined BEFORE /scans/{scan_id} to avoid routing clash)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/scans/history")
async def get_scan_history(
    request: Request,
    limit: Optional[int] = 50
):
    """
    Get user's scan history.
    Reads from PostgreSQL — survives uvicorn restarts.
    Falls back to in-memory store only if DB is unavailable.
    """
    try:
        user_id = await get_user_id(request)

        from backend.database import config as db_config
        from backend.database.scan_models import ScanHistory, Repository
        from sqlalchemy import select, desc

        if db_config.is_db_available() and db_config.AsyncSessionLocal:
            import uuid as _uuid_mod
            try:
                user_uuid_val = _uuid_mod.UUID(user_id)
            except (ValueError, AttributeError):
                logger.warning(f"Invalid user UUID in scan history: {user_id!r}")
                return {"total_scans": 0, "scans": []}

            async with db_config.AsyncSessionLocal() as db:
                rows = await db.execute(
                    select(ScanHistory, Repository.owner, Repository.name)
                    .join(Repository, ScanHistory.repository_id == Repository.id, isouter=True)
                    .where(ScanHistory.user_id == user_uuid_val)
                    .order_by(desc(ScanHistory.queued_at))
                    .limit(limit)
                )

                scans = []
                for scan, repo_owner, repo_name in rows:
                    critical = getattr(scan, 'critical_count', None) or 0
                    high     = getattr(scan, 'high_count', None) or 0
                    medium   = getattr(scan, 'medium_count', None) or 0
                    low      = getattr(scan, 'low_count', None) or 0

                    severity_summary = None
                    if any([critical, high, medium, low]):
                        severity_summary = {
                            "critical": critical,
                            "high":     high,
                            "medium":   medium,
                            "low":      low,
                            "info":     0,
                            "warning":  0,
                        }

                    # scan_duration_seconds is the correct model field name
                    duration = getattr(scan, 'scan_duration_seconds', None)

                    completed_at = getattr(scan, 'completed_at', None)
                    started_at   = getattr(scan, 'started_at', None)
                    queued_at    = getattr(scan, 'queued_at', None)

                    scans.append({
                        "scan_id":          str(scan.scan_id),
                        "repo_owner":       repo_owner or "unknown",
                        "repo_name":        repo_name or "unknown",
                        "status":           scan.status,
                        "total_issues":     getattr(scan, 'total_vulnerabilities', None) or 0,
                        "severity_summary": severity_summary,
                        "scan_duration":    duration,
                        "completed_at":     completed_at.isoformat() if completed_at else None,
                        "started_at":       (started_at.isoformat() if started_at else
                                             queued_at.isoformat() if queued_at else None),
                        "error_message":    getattr(scan, 'error_message', None),
                    })

                logger.info(f"Scan history fetched from DB for user {user_id}: {len(scans)} records")
                return {"total_scans": len(scans), "scans": scans}

        # Memory fallback
        logger.warning("DB unavailable — falling back to in-memory scan history")
        all_scans = get_all_scan_results()
        scans = sorted(
            all_scans.values(),
            key=lambda x: x.get('started_at') or x.get('scan_id', ''),
            reverse=True
        )[:limit]

        return {
            "total_scans": len(all_scans),
            "scans": [
                {
                    "scan_id":          s.get('scan_id'),
                    "repo_owner":       s.get('repo_owner'),
                    "repo_name":        s.get('repo_name'),
                    "status":           s.get('status'),
                    "total_issues":     s.get('total_issues', 0),
                    "severity_summary": s.get('severity_summary'),
                    "scan_duration":    s.get('scan_duration'),
                    "completed_at":     s.get('completed_at'),
                    "started_at":       s.get('started_at'),
                    "error_message":    s.get('error_message'),
                }
                for s in scans
            ]
        }

    except Exception as e:
        logger.error(f"Error retrieving scan history: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="Error retrieving scan history — please try again."
        )


@router.get("/scans/{scan_id}")
async def get_scan_result_endpoint(scan_id: str, request: Request):
    """
    Get detailed scan results by scan ID.
    Reads live state from memory and historical results from PostgreSQL.
    """
    try:
        logger.info(f"[{scan_id}] Retrieving scan result")

        user_id = await _require_scan_user(request)
        result = _get_owned_live_scan(scan_id, user_id)
        if result is not None:
            logger.info(f"[{scan_id}] Served from in-memory cache")
            return JSONResponse(content=result)

        from backend.database import config as db_config
        from backend.database.scan_models import ScanHistory, Repository, Vulnerability as VulnModel
        from sqlalchemy import select

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            raise HTTPException(status_code=404, detail=f"Scan not found: {scan_id}")

        async with db_config.AsyncSessionLocal() as db:
            row = await db.execute(
                select(ScanHistory, Repository.owner, Repository.name)
                .join(Repository, ScanHistory.repository_id == Repository.id, isouter=True)
                .where(ScanHistory.scan_id == scan_id, ScanHistory.user_id == user_id)
            )
            record = row.first()

            if not record:
                logger.warning(f"[{scan_id}] Not found in DB either")
                raise HTTPException(status_code=404, detail=f"Scan not found: {scan_id}")

            scan, repo_owner, repo_name = record

            vuln_rows = await db.execute(
                select(VulnModel).where(VulnModel.scan_id == scan.id)
            )
            vuln_records = vuln_rows.scalars().all()

            vulnerabilities = []
            for v in vuln_records:
                vulnerabilities.append({
                    "id":                   str(v.id),
                    "rule_id":              v.rule_id or "",
                    "scanner":              v.scanner_name or "",
                    "scanner_name":         v.scanner_name or "",
                    "severity":             (v.severity or "info").lower(),
                    "message":              v.message or "",
                    "vulnerability_type":   v.vulnerability_type or "",
                    "confidence":           v.confidence or "",
                    "file_path":            v.file_path or "",
                    "start_line":           v.start_line or 0,
                    "end_line":             v.end_line or 0,
                    "location": {
                        "file": v.file_path or "",
                        "start_line": v.start_line or 0,
                        "end_line": v.end_line or 0,
                    },
                    "code_snippet":         v.code_snippet or "",
                    "cwe_ids":              v.cwe_ids or [],
                    "owasp_categories":     v.owasp_categories or [],
                })

            severity_summary = {
                "critical": scan.critical_count or 0,
                "high":     scan.high_count or 0,
                "medium":   scan.medium_count or 0,
                "low":      scan.low_count or 0,
                "info":     0,
                "warning":  0,
            }

            completed_at = scan.completed_at
            started_at   = scan.started_at or scan.queued_at

            result = {
                "scan_id":            str(scan.scan_id),
                "repo_owner":         repo_owner or "unknown",
                "repo_name":          repo_name  or "unknown",
                "repo_url":           f"https://github.com/{repo_owner}/{repo_name}",
                "status":             scan.status,
                "vulnerabilities":    vulnerabilities,
                "scanner_used":       scan.scanner_mode or "",
                "total_issues":       scan.total_vulnerabilities or len(vulnerabilities),
                "severity_summary":   severity_summary,
                "detected_languages": scan.detected_languages or [],
                "scan_duration":      scan.scan_duration_seconds,
                "started_at":         started_at.isoformat()  if started_at   else None,
                "completed_at":       completed_at.isoformat() if completed_at else None,
                "error_message":      scan.error_message or None,
            }

            logger.info(f"[{scan_id}] Served from PostgreSQL — {len(vulnerabilities)} vulns")
            return JSONResponse(content=result)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[{scan_id}] Error retrieving scan result: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error retrieving scan result — please try again.")


async def _require_scan_user(request: Request) -> uuid.UUID:
    user_id = await get_user_id(request)
    if user_id == "anonymous":
        raise HTTPException(status_code=401, detail="Authentication required")
    return uuid.UUID(user_id)


def _get_owned_live_scan(scan_id: str, user_id: uuid.UUID) -> Optional[dict]:
    result = get_scan_result(scan_id)
    if result is not None and result.get("user_id") != str(user_id):
        raise HTTPException(status_code=404, detail=f"Scan not found: {scan_id}")
    return result


@router.get("/scans/{scan_id}/status", response_model=ScanStatus)
async def get_scan_status(scan_id: str, request: Request):
    try:
        result = _get_owned_live_scan(scan_id, await _require_scan_user(request))
        if result is None:
            raise HTTPException(status_code=404, detail=f"Scan not found. ID: {scan_id}")

        status = result.get("status", "unknown")

        progress_map = {
            "queued": "0%", "cloning": "10%", "analyzing": "20%",
            "scanning": "30%", "scanning_semgrep": "50%",
            "scanning_codeql": "70%", "completed": "100%", "failed": "0%",
        }

        total_issues = result.get("total_issues", 0)
        error_msg = result.get("error_message", "Unknown error")
        is_inc = result.get("is_incremental", False)
        is_cached = result.get("served_from_cache", False)
        files_scanned = result.get("files_scanned")

        if is_cached:
            suffix = " (no changes — served from cache)"
        elif is_inc and files_scanned:
            suffix = f" (incremental — {files_scanned} files)"
        elif is_inc:
            suffix = " (incremental)"
        else:
            suffix = ""

        messages = {
            "completed": result.get("error_message") or f"✓ Scan completed{suffix}! Found {total_issues} issue{'s' if total_issues != 1 else ''}",
            "failed": f"✗ Scan failed: {error_msg}",
            "queued": "⏳ Scan queued, waiting to start...",
            "cloning": "📥 Cloning repository...",
            "analyzing": "🔍 Analyzing repository structure...",
            "scanning": f"🔎 Starting security scan{suffix}...",
            "scanning_semgrep": f"🔎 Running Semgrep analysis{suffix}...",
            "scanning_codeql": "🔬 Running CodeQL analysis...",
        }

        return ScanStatus(
            scan_id=scan_id,
            status=status,
            message=messages.get(status, f"Status: {status}"),
            progress=progress_map.get(status, "0%"),
            repo_name=result.get("repo_name"),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[{scan_id}] Error in get_scan_status: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error retrieving scan status.")


@router.get("/scans/{scan_id}/summary")
async def get_scan_summary(scan_id: str, request: Request):
    try:
        result = _get_owned_live_scan(scan_id, await _require_scan_user(request))
        if result is None:
            raise HTTPException(status_code=404, detail=f"Scan not found. ID: {scan_id}")

        summary = {
            "scan_id": result.get("scan_id"),
            "repo_owner": result.get("repo_owner"),
            "repo_name": result.get("repo_name"),
            "repo_url": result.get("repo_url"),
            "status": result.get("status"),
            "total_issues": result.get("total_issues", 0),
            "severity_summary": result.get("severity_summary"),
            "scanner_used": result.get("scanner_used"),
            "detected_languages": result.get("detected_languages", []),
            "scan_duration": result.get("scan_duration"),
            "started_at": result.get("started_at"),
            "completed_at": result.get("completed_at"),
            "error_message": result.get("error_message"),
            "vulnerabilities": result.get("vulnerabilities", []),
            "is_incremental": result.get("is_incremental", False),
            "scan_strategy": result.get("scan_strategy"),
            "files_scanned": result.get("files_scanned"),
            "files_skipped": result.get("files_skipped"),
            "changed_files_count": result.get("changed_files_count"),
            "scan_metrics": result.get("scan_metrics", {}),
            "served_from_cache": result.get("served_from_cache", False),
        }

        return JSONResponse(content=summary)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[{scan_id}] Error in get_scan_summary: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error retrieving scan summary.")


@router.delete("/scans/{scan_id}")
async def delete_scan_endpoint(scan_id: str, request: Request):
    try:
        result = _get_owned_live_scan(scan_id, await _require_scan_user(request))
        if result is None:
            raise HTTPException(status_code=404, detail=f"Scan not found. ID: {scan_id}")

        in_progress = ["queued", "cloning", "analyzing", "scanning", "scanning_semgrep", "scanning_codeql"]
        if result.get("status") in in_progress:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot delete scan in progress. Status: {result.get('status')}",
            )

        from datetime import timezone as _tz
        if delete_scan(scan_id):
            return {"message": "Scan deleted successfully", "scan_id": scan_id,
                    "deleted_at": datetime.now(_tz.utc).isoformat()}
        raise HTTPException(status_code=500, detail="Failed to delete scan")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[{scan_id}] Error deleting scan: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error deleting scan — please try again.")


# ─────────────────────────────────────────────────────────────────────────────
# DASHBOARD ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/dashboard/stats")
async def get_dashboard_stats(request: Request):
    import uuid as _uuid
    user_id = await get_user_id(request)
    if user_id == "anonymous":
        return {"stats": {"totalRepos": 0, "totalScans": 0, "criticalVulns": 0,
                          "highVulns": 0, "mediumVulns": 0, "lowVulns": 0,
                          "filesScanned": 0, "recentAlerts": 0}}
    try:
        from backend.database import config as db_config
        from sqlalchemy import select, func
        from backend.database.scan_models import ScanHistory, Repository

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            return {"stats": {"totalRepos": 0, "totalScans": 0, "criticalVulns": 0,
                              "highVulns": 0, "mediumVulns": 0, "lowVulns": 0,
                              "filesScanned": 0, "recentAlerts": 0}}

        # Convert string user_id to UUID for PostgreSQL UUID column
        try:
            user_uuid = _uuid.UUID(user_id)
        except (ValueError, AttributeError):
            logger.warning(f"Invalid user UUID: {user_id}")
            return {"stats": {"totalRepos": 0, "totalScans": 0, "criticalVulns": 0,
                              "highVulns": 0, "mediumVulns": 0, "lowVulns": 0,
                              "filesScanned": 0, "recentAlerts": 0}}

        async with db_config.AsyncSessionLocal() as db:
            # Get the latest completed scan per repository to avoid double-counting
            latest_sq = (
                select(ScanHistory.repository_id,
                       func.max(ScanHistory.completed_at).label("max_completed"))
                .where(ScanHistory.user_id == user_uuid)
                .where(ScanHistory.status == "completed")
                .where(ScanHistory.error_message.is_(None))
                .group_by(ScanHistory.repository_id)
                .subquery()
            )
            latest_res = await db.execute(
                select(ScanHistory).join(
                    latest_sq,
                    (ScanHistory.repository_id == latest_sq.c.repository_id) &
                    (ScanHistory.completed_at == latest_sq.c.max_completed),
                )
            )
            tc = th = tm = tl = tf = 0
            for s in latest_res.scalars():
                tc += s.critical_count or 0
                th += s.high_count or 0
                tm += s.medium_count or 0
                tl += s.low_count or 0
                tf += s.files_scanned or 0

            repos = (await db.execute(
                select(func.count(Repository.id)).where(Repository.user_id == user_uuid)
            )).scalar() or 0
            scans = (await db.execute(
                select(func.count(ScanHistory.id)).where(ScanHistory.user_id == user_uuid)
            )).scalar() or 0

            return {"stats": {"totalRepos": repos, "totalScans": scans,
                              "criticalVulns": tc, "highVulns": th,
                              "mediumVulns": tm, "lowVulns": tl,
                              "filesScanned": tf, "recentAlerts": tc + th}}
    except Exception as e:
        logger.error(f"Dashboard stats error: {e}", exc_info=True)
        return {"stats": {"totalRepos": 0, "totalScans": 0, "criticalVulns": 0,
                          "highVulns": 0, "mediumVulns": 0, "lowVulns": 0,
                          "filesScanned": 0, "recentAlerts": 0}}


@router.get("/dashboard/trends")
async def get_vulnerability_trends(request: Request, days: int = 7):
    import uuid as _uuid
    user_id = await get_user_id(request)
    if user_id == "anonymous":
        return {"trends": [{"name": d, "critical": 0, "high": 0, "medium": 0}
                           for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]]}
    try:
        from backend.database import config as db_config
        from sqlalchemy import select, func, and_
        from backend.database.scan_models import ScanHistory
        from datetime import timezone

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            return {"trends": [{"name": d, "critical": 0, "high": 0, "medium": 0}
                               for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]]}

        try:
            user_uuid = _uuid.UUID(user_id)
        except (ValueError, AttributeError):
            return {"trends": [{"name": d, "critical": 0, "high": 0, "medium": 0}
                               for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]]}

        async with db_config.AsyncSessionLocal() as db:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            rows = await db.execute(
                select(func.date_trunc("day", ScanHistory.completed_at).label("day"),
                       func.sum(ScanHistory.critical_count).label("critical"),
                       func.sum(ScanHistory.high_count).label("high"),
                       func.sum(ScanHistory.medium_count).label("medium"))
                .where(and_(ScanHistory.user_id == user_uuid,
                            ScanHistory.status == "completed",
                            ScanHistory.error_message.is_(None),
                            ScanHistory.completed_at >= cutoff))
                .group_by("day").order_by("day")
            )
            trends = [{"name": r.day.strftime("%a"), "critical": int(r.critical or 0),
                       "high": int(r.high or 0), "medium": int(r.medium or 0)} for r in rows]
            if not trends:
                trends = [{"name": d, "critical": 0, "high": 0, "medium": 0}
                          for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]]
            return {"trends": trends}
    except Exception as e:
        logger.error(f"Dashboard trends error: {e}", exc_info=True)
        return {"trends": [{"name": d, "critical": 0, "high": 0, "medium": 0}
                           for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]]}


@router.get("/dashboard/recent-scans")
async def get_recent_scans(request: Request, limit: int = 10):
    import uuid as _uuid
    user_id = await get_user_id(request)
    if user_id == "anonymous":
        return {"recentActivity": []}
    try:
        from backend.database import config as db_config
        from sqlalchemy import select, desc
        from backend.database.scan_models import ScanHistory, Repository

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            return {"recentActivity": []}

        try:
            user_uuid = _uuid.UUID(user_id)
        except (ValueError, AttributeError):
            return {"recentActivity": []}

        async with db_config.AsyncSessionLocal() as db:
            rows = await db.execute(
                select(ScanHistory, Repository.name)
                .join(Repository, ScanHistory.repository_id == Repository.id, isouter=True)
                .where(ScanHistory.user_id == user_uuid)
                .order_by(desc(ScanHistory.queued_at)).limit(limit)
            )
            return {"recentActivity": [
                {"id": str(s.id), "repo": rn or s.scan_id or "Unknown", "status": s.status,
                 "time": _time_ago(s.completed_at or s.queued_at),
                 "issues": s.total_vulnerabilities or 0}
                for s, rn in rows
            ]}
    except Exception as e:
        logger.error(f"Dashboard recent-scans error: {e}", exc_info=True)
        return {"recentActivity": []}


@router.get("/dashboard/vulnerable-files")
async def get_vulnerable_files(request: Request, limit: int = 10):
    import uuid as _uuid
    from sqlalchemy import case
    user_id = await get_user_id(request)
    if user_id == "anonymous":
        return {"vulnerableFiles": []}
    try:
        from backend.database import config as db_config
        from sqlalchemy import select, and_, desc
        from backend.database.scan_models import Vulnerability, ScanHistory, SeverityEnum

        if not db_config.is_db_available() or not db_config.AsyncSessionLocal:
            return {"vulnerableFiles": []}

        try:
            user_uuid = _uuid.UUID(user_id)
        except (ValueError, AttributeError):
            return {"vulnerableFiles": []}

        async with db_config.AsyncSessionLocal() as db:
            # Use SeverityEnum members NOT raw strings — asyncpg cannot bind
            # plain strings to a native PostgreSQL enum (severity_enum) type.
            severity_order = case(
                (Vulnerability.severity == SeverityEnum.CRITICAL, 0),
                (Vulnerability.severity == SeverityEnum.HIGH, 1),
                (Vulnerability.severity == SeverityEnum.MEDIUM, 2),
                else_=3
            )
            rows = await db.execute(
                select(Vulnerability)
                .join(ScanHistory, Vulnerability.scan_id == ScanHistory.id)
                .where(and_(
                    ScanHistory.user_id == user_uuid,
                    Vulnerability.severity.in_([
                        SeverityEnum.CRITICAL,
                        SeverityEnum.HIGH,
                        SeverityEnum.MEDIUM,
                    ])
                ))
                .order_by(severity_order, desc(Vulnerability.detected_at))
                .limit(limit)
            )
            return {"vulnerableFiles": [
                {
                    "file":     v.file_path,
                    "type":     v.vulnerability_type or v.rule_id,
                    # Safely convert enum member or plain string back to str
                    "severity": v.severity.value if hasattr(v.severity, "value") else str(v.severity),
                }
                for v in rows.scalars()
            ]}
    except Exception as e:
        logger.error(f"Dashboard vulnerable-files error: {e}", exc_info=True)
        return {"vulnerableFiles": []}


def _time_ago(dt) -> str:
    """Return a human-readable relative time string.
    Handles both timezone-aware and timezone-naive datetimes safely.
    """
    if not dt:
        return "Unknown"
    try:
        from datetime import timezone
        now = datetime.now(timezone.utc)
        # Make dt timezone-aware if it isn't already
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        diff = now - dt
        s = diff.total_seconds()
        if s < 0:   return "Just now"   # clock skew guard
        if s < 60:  return "Just now"
        if s < 3600: return f"{int(s / 60)} min ago"
        if s < 86400: return f"{int(s / 3600)} hour ago"
        return f"{int(s / 86400)} days ago"
    except Exception:
        return "Unknown"
