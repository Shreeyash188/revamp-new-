"""
Production background scanning with database-backed commit caching.

The API reuses successful results. Workers pin a commit and run full scans.
"""
import asyncio
import os
import re
import shutil
import stat
import threading
from datetime import datetime
from typing import Optional, Dict, Any, Set


def _force_rmtree(path: str) -> None:
    """
    Remove a directory tree on Windows, handling read-only files inside
    .git folders (git marks pack files and objects as read-only).
    Uses onerror to strip the read-only flag and retry deletion.
    """
    def _remove_readonly(func, fpath, _):
        os.chmod(fpath, stat.S_IWRITE)
        func(fpath)

    shutil.rmtree(path, onerror=_remove_readonly)

from .config import logger, MAX_REPO_SIZE_MB, REPO_CACHE_DIR, FETCH_TIMEOUT
from .utils import (
    detect_languages,
    calculate_severity_summary,
    clone_github_repo,
    get_dir_size,
)
from .git_runner import run_git as _run_git
from .scanner_core import VulnerabilityScanner
from .storage import (
    save_scan_to_db,
    complete_scan_in_db,
    update_scan_status_in_db,
    mark_scan_failed_in_db,
)

# Thread-safe global state
_lock = threading.Lock()
_scan_results: Dict[str, Dict[str, Any]] = {}
_active_scans = 0
_repo_locks: Dict[str, threading.Lock] = {}   # per-repository locks


def get_repo_lock(repo_full_name: str) -> threading.Lock:
    """Get or create a lock for a specific repository."""
    with _lock:
        if repo_full_name not in _repo_locks:
            _repo_locks[repo_full_name] = threading.Lock()
        return _repo_locks[repo_full_name]


_SAFE_PATH_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]")

def _cached_repo_path(repo_owner: str, repo_name: str) -> str:
    """Deterministic on-disk path for a repo's cached working clone.

    Owner/name are sanitized to a single safe path segment so a crafted value
    containing path separators (``/`` or ``\\``) can never escape
    REPO_CACHE_DIR and feed ``_force_rmtree`` a path outside the cache root.
    """
    def _safe(value: str) -> str:
        return _SAFE_PATH_CHARS_RE.sub("_", value or "")[:200]

    safe = f"{_safe(repo_owner)}__{_safe(repo_name)}"
    return os.path.join(REPO_CACHE_DIR, safe)


async def get_or_refresh_repo_clone(
    github_token: str,
    repo_owner: str,
    repo_name: str,
    branch: str,
    head_sha: str,
    scan_id: str,
    base_sha: Optional[str] = None,
) -> tuple:
    """
    Reuse a cached local clone for this repo when possible, instead of a
    fresh full `git clone` on every scan.

    This is the fix for the biggest hidden cost in incremental scanning:
    previously, EVERY scan — incremental or not — did a full clone via
    tempfile.mkdtemp() + clone_github_repo(), which means incremental mode
    was only saving scanner CPU time, not the clone/IO time that usually
    dominates wall-clock for larger repos.

    IMPORTANT — shallow clone interaction:
    clone_github_repo() does `git clone --depth 1`, i.e. a shallow clone
    with NO ancestor history. A plain `git fetch origin <branch>` on a
    shallow repo only advances the tip — it does NOT give you base_sha's
    history, so a later `git diff base_sha head_sha` would fail with
    "unknown revision" almost every time. To keep the local-diff fallback
    (incremental_scanning._local_git_diff) actually usable, on reuse we:
      - fetch with `--deepen=200` (bounded — NOT --unshallow, which would
        pull the entire history and defeat the point of a shallow clone
        for large/old repos) to extend history a bounded amount, AND
      - explicitly fetch base_sha by SHA if it's not already present.
    If base_sha still isn't reachable after that (e.g. it's more than
    ~200 commits back, or was force-pushed away), the fetch/checkout of
    base_sha silently fails and _local_git_diff() will error — which is
    fine, that's an expected, handled failure mode that falls through to
    full scan, same as before this fix existed.

    Strategy:
      1. If a cached clone exists at REPO_CACHE_DIR for this repo:
           - Refresh the remote URL (github_token may have rotated since
             the clone was created)
           - `git fetch` with bounded deepening + explicit base_sha fetch
           - `git checkout <head_sha>` (detached, exact commit)
           - On any failure (corrupted clone, fetch error, missing commit),
             discard the cached dir and fall through to a fresh full clone.
      2. If no cached clone exists, or the fallback above triggered:
           - Fresh full clone via the existing clone_github_repo() into the
             SAME cached path (not a throwaway tempdir), so future scans
             of this repo can reuse it. This is still a shallow (--depth 1)
             clone — base_sha likely won't be reachable on THIS scan, so
             the local-diff fallback naturally has no effect until the
             NEXT scan (once the cache exists and gets deepened above).

    Returns (repo_path, used_cache: bool, message: str).
    The caller is responsible for NOT deleting repo_path when used_cache
    is True (or generally now) — see cleanup note in perform_scan().
    """
    os.makedirs(REPO_CACHE_DIR, exist_ok=True)
    cache_path = _cached_repo_path(repo_owner, repo_name)
    clone_url = f"https://{github_token}@github.com/{repo_owner}/{repo_name}.git"

    if os.path.isdir(os.path.join(cache_path, ".git")):
        try:
            cache_size_mb = await asyncio.to_thread(get_dir_size, cache_path) / (1024 * 1024)
            from .config import REPO_CACHE_MAX_MB
            if cache_size_mb > REPO_CACHE_MAX_MB:
                raise RuntimeError(
                    f"cached clone too large ({cache_size_mb:.0f}MB > "
                    f"{REPO_CACHE_MAX_MB}MB) — discarding"
                )

            logger.info(f"[{scan_id}] ♻️  Reusing cached clone for {repo_owner}/{repo_name}")

            # Refresh remote URL in case the token rotated since this clone
            # was created — avoids fetch failing on a stale embedded token.
            await _run_git(
                ["remote", "set-url", "origin", clone_url],
                cwd=cache_path, timeout=FETCH_TIMEOUT,
            )

            # Bounded deepen (not --unshallow) so large/old repos don't pay
            # full-history cost on every scan, just enough to usually cover
            # one scan interval's worth of commits.
            await _run_git(
                ["fetch", "--deepen=200", "origin", branch],
                cwd=cache_path, timeout=FETCH_TIMEOUT,
            )

            # If base_sha isn't reachable yet, try fetching it explicitly by
            # SHA — GitHub supports fetching arbitrary SHAs directly. This
            # is what actually makes the local-diff fallback usable; the
            # --deepen above alone won't reach base_sha if it's older than
            # 200 commits back or on a different ref path.
            if base_sha:
                try:
                    await _run_git(
                        ["fetch", "origin", base_sha],
                        cwd=cache_path, timeout=FETCH_TIMEOUT,
                    )
                except Exception:
                    # Not fatal — local diff fallback just won't be available
                    # this scan if base_sha truly isn't reachable. The GitHub
                    # Compare API path is still tried first anyway.
                    logger.info(
                        f"[{scan_id}] base_sha {base_sha[:7]} not reachable "
                        f"via direct fetch — local diff fallback may be unavailable"
                    )

            await _run_git(["checkout", "-f", "--detach", head_sha], cwd=cache_path, timeout=FETCH_TIMEOUT)
            logger.info(f"[{scan_id}] ✅ Cached clone refreshed to {head_sha[:7]}")
            return cache_path, True, "reused cached clone"

        except Exception as exc:
            logger.warning(
                f"[{scan_id}] ⚠️ Cached clone reuse failed ({exc}) — "
                f"discarding cache and doing a fresh clone"
            )
            for attempt in range(3):
                try:
                    _force_rmtree(cache_path)
                    await asyncio.sleep(0.5)
                    break
                except Exception:
                    if attempt == 2:
                        try:
                            _force_rmtree(cache_path)
                        except Exception:
                            pass
                    await asyncio.sleep(1.0)

    # No usable cache — fresh full (shallow) clone, but INTO the cache path
    # so it's reusable next time. Note: this scan itself won't benefit from
    # the local-diff fallback (base_sha won't be in a depth-1 clone) — that
    # only becomes available starting from the NEXT scan of this repo, once
    # the cache exists and the deepen/explicit-fetch logic above can run.
    if os.path.isdir(cache_path):
        logger.info(
            f"[{scan_id}] 🧹 Removing stale non-git cache dir before fresh clone: {cache_path}"
        )
        # Windows needs retries — file handles get released slowly
        # _force_rmtree handles read-only .git objects via onerror handler
        for attempt in range(3):
            try:
                _force_rmtree(cache_path)
                await asyncio.sleep(0.5)  # Give Windows time to release handles
                break
            except Exception as rm_err:
                if attempt == 2:
                    logger.error(f"[{scan_id}] ❌ Failed to remove stale cache after 3 attempts: {rm_err}")
                    raise RuntimeError(f"Cannot remove stale cache dir: {cache_path}") from rm_err
                logger.warning(f"[{scan_id}] Retry {attempt+1}/3 removing cache dir: {rm_err}")
                await asyncio.sleep(1.0)
    logger.info(f"[{scan_id}] 📥 No cached clone available — full clone")
    success, message = await clone_github_repo(
        github_token, repo_owner, repo_name, branch, cache_path,
    )
    if not success:
        try:
            _force_rmtree(cache_path)
        except Exception:
            pass
        raise RuntimeError(f"Clone failed: {message}")

    try:
        await _run_git(["checkout", "--detach", head_sha], cwd=cache_path, timeout=FETCH_TIMEOUT)
    except RuntimeError:
        await _run_git(["fetch", "--depth=1", "origin", head_sha], cwd=cache_path, timeout=FETCH_TIMEOUT)
        await _run_git(["checkout", "--detach", head_sha], cwd=cache_path, timeout=FETCH_TIMEOUT)
    return cache_path, False, message


async def perform_scan(
    scan_id: str,
    user_id: str,
    github_token: str,
    repo_owner: str,
    repo_name: str,
    branch: str,
    semgrep_token: Optional[str],
    scanner_choice: str,
    max_files: int,
    current_commit_sha: str,
):
    """Run a full-repository scan of the requested commit."""
    global _active_scans

    repo_full_name = f"{repo_owner}/{repo_name}"
    temp_dir = None
    start_time = datetime.now()

    # ══════════════════════════════════════════════════════════
    # STEP 0: ACQUIRE REPOSITORY LOCK
    # ══════════════════════════════════════════════════════════
    repo_lock = get_repo_lock(repo_full_name)

    if not repo_lock.acquire(blocking=False):
        error_msg = f"A scan is already in progress for {repo_full_name}"
        logger.warning(f"[{scan_id}] {error_msg}")

        await mark_scan_failed_in_db(
            scan_id=scan_id,
            error_message=error_msg,
            error_code="SCAN_IN_PROGRESS",
        )

        with _lock:
            if scan_id in _scan_results:
                _scan_results[scan_id].update({
                    "status": "failed",
                    "error_message": error_msg,
                    "completed_at": datetime.now().isoformat(),
                })
        return

    try:
        error_msg = None  # Initialize early to avoid UnboundLocalError in short-circuit path
        if not re.fullmatch(r"[0-9a-f]{40}", current_commit_sha):
            raise RuntimeError("GitHub did not provide a valid commit SHA")
        logger.info(f"[{scan_id}] 🔒 Repository lock acquired for {repo_full_name}")

        # ══════════════════════════════════════════════════════════
        # STEP 1: INITIALIZE IN DATABASE
        # ══════════════════════════════════════════════════════════
        db_saved = await save_scan_to_db(
            scan_id=scan_id,
            user_id=user_id,
            repo_owner=repo_owner,
            repo_name=repo_name,
            branch=branch,
            scanner_mode=scanner_choice,
            commit_sha=current_commit_sha,
        )

        if db_saved:
            logger.info(f"[{scan_id}] ✅ Scan initialized in database")
        else:
            logger.warning(f"[{scan_id}] ⚠️ Database save failed, using memory only")

        with _lock:
            _active_scans += 1
            _scan_results[scan_id] = {
                "scan_id": scan_id,
                "user_id": user_id,
                "repo_owner": repo_owner,
                "repo_name": repo_name,
                "repo_url": f"https://github.com/{repo_owner}/{repo_name}",
                "status": "queued",
                "vulnerabilities": [],
                "scanner_used": "",
                "total_issues": 0,
                "severity_summary": None,
                "detected_languages": [],
                "error_message": None,
                "scan_duration": None,
                "repo_size_mb": None,
                "started_at": start_time.isoformat(),
                "completed_at": None,
                "commit_sha": current_commit_sha,
                # Incremental metadata — populated below
                "is_incremental": False,
                "files_scanned": None,
                "files_skipped": None,
                "changed_files_count": None,
            }

        # ══════════════════════════════════════════════════════════
        # STEP 2: REUSE OR REFRESH LOCAL CLONE
        # ══════════════════════════════════════════════════════════
        # Reuse the clone when possible to reduce checkout overhead, but still
        # run the scanner over the entire repository for every new commit.
        await update_scan_status_in_db(scan_id, "cloning", started_at=start_time)
        with _lock:
            _scan_results[scan_id]["status"] = "cloning"

        temp_dir, used_cache, clone_message = await get_or_refresh_repo_clone(
            github_token=github_token,
            repo_owner=repo_owner,
            repo_name=repo_name,
            branch=branch,
            head_sha=current_commit_sha,
            scan_id=scan_id,
            # A new commit is always a whole-repository scan.  Do not fetch
            # commit history solely to calculate an incremental diff.
            base_sha=None,
        )
        checked_out_commit = await _run_git(["rev-parse", "HEAD"], cwd=temp_dir, timeout=FETCH_TIMEOUT)
        if checked_out_commit != current_commit_sha:
            raise RuntimeError("Checked-out commit differs from the requested scan commit")

        repo_size_mb = await asyncio.to_thread(get_dir_size, temp_dir) / (1024 * 1024)
        if repo_size_mb > MAX_REPO_SIZE_MB:
            raise RuntimeError(
                f"Repository too large: {repo_size_mb:.1f} MB "
                f"(max: {MAX_REPO_SIZE_MB} MB)"
            )

        logger.info(
            f"[{scan_id}] ✅ Repository ready ({repo_size_mb:.2f} MB) "
            f"[{'cached clone reused' if used_cache else 'fresh clone'}]"
        )

        # A changed commit invalidates the previous result.  Always scan the
        # complete checked-out repository so findings cannot become stale when
        # a change affects a dependency, configuration file, or deleted file.
        strategy = "full"
        is_incremental = False
        files_skipped = None
        logger.info(f"[{scan_id}] Scan strategy: FULL (whole repository)")

        # ══════════════════════════════════════════════════════════
        # STEP 4: ANALYZE LANGUAGES
        # ══════════════════════════════════════════════════════════
        await update_scan_status_in_db(scan_id, "analyzing")
        with _lock:
            _scan_results[scan_id]["status"] = "analyzing"

        languages = await asyncio.to_thread(detect_languages, temp_dir, max_files=max_files)
        logger.info(f"[{scan_id}] 🔍 Languages detected: {languages}")

        # ══════════════════════════════════════════════════════════
        # STEP 5: SCAN FOR VULNERABILITIES
        # ══════════════════════════════════════════════════════════
        await update_scan_status_in_db(scan_id, "scanning")
        with _lock:
            _scan_results[scan_id]["status"] = "scanning"

        scanner = VulnerabilityScanner(temp_dir, languages)

        logger.info(f"[{scan_id}] 🔎 Full scan (whole repository)...")
        # The synchronous scanner waits for subprocesses. Keep the API loop
        # available for status requests throughout the scan.
        vulnerabilities, error_msg = await asyncio.to_thread(scanner.scan, use_cache=False)
        if error_msg:
            # Empty results need at least one confirmed successful scanner.
            completed = getattr(scanner, "completed_scanners", None)
            if not vulnerabilities and not (isinstance(completed, set) and completed):
                raise RuntimeError(error_msg)
            missing = getattr(scanner, "incomplete_scanners", None)
            names = ", ".join(sorted(missing)) if isinstance(missing, set) and missing else "One or more scanners"
            error_msg = f"Partial results. {names} did not finish successfully. Coverage is incomplete."
            logger.warning("[%s] %s", scan_id, error_msg)
        # Semgrep records the exact size-aware target plan.
        scan_metrics = getattr(scanner, "last_scan_metrics", {})
        files_scanned = scan_metrics.get("files") or None

        """FIX: Normalize vulnerability structure
        Scanners return data with a nested 'location' dict.
        The frontend expects flat top-level fields: file_path, start_line, etc.
        Without this, file_path is empty and search by filename doesn't work."""

        normalized = []
        for v in vulnerabilities:
            loc = v.get('location', {})
            normalized.append({
                **v,
                'file_path':    v.get('file_path') or loc.get('file', ''),
                'start_line':   v.get('start_line') or loc.get('start_line', 0),
                'end_line':     v.get('end_line') or loc.get('end_line', 0),
                'start_column': v.get('start_column') or loc.get('start_column', 0),
                'code_snippet': (
                    v.get('code_snippet') or
                    loc.get('code_snippet') or
                    v.get('snippet', '')
                ),
            })
        vulnerabilities = normalized
        logger.info(f"[{scan_id}] ✅ Normalized {len(vulnerabilities)} vulnerabilities (file_path mapped)")

        severity = calculate_severity_summary(vulnerabilities)
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()

        severity_dict = {
            "critical": severity.critical,
            "high": severity.high,
            "medium": severity.medium,
            "low": severity.low,
            "info": severity.info,
            "warning": severity.warning,
        }

        logger.info(
            f"[{scan_id}] 📊 Scan completed: {len(vulnerabilities)} vulnerabilities found"
        )
        logger.info(
            f"[{scan_id}] 📊 Severity: "
            f"{severity.critical}C/{severity.high}H/"
            f"{severity.medium}M/{severity.low}L"
        )

        # ══════════════════════════════════════════════════════════
        # STEP 6: SAVE TO DATABASE
        # ══════════════════════════════════════════════════════════
        logger.info(f"[{scan_id}] 💾 Saving results to database...")

        db_completed = await complete_scan_in_db(
            scan_id=scan_id,
            vulnerabilities=vulnerabilities,
            scanner_used=scanner_choice,
            languages=list(languages),
            duration=round(duration, 2),
            size_mb=round(repo_size_mb, 2),
            files=files_scanned if files_scanned is not None else max_files,
            coverage_warning=error_msg or None,
        )

        if not db_completed:
            logger.warning(f"[{scan_id}] Database save failed, results in memory only")

        # Update in-memory state
        with _lock:
            _scan_results[scan_id].update({
                "status": "completed",
                "vulnerabilities": vulnerabilities,
                "scanner_used": scanner_choice,
                "total_issues": len(vulnerabilities),
                "severity_summary": severity_dict,
                "detected_languages": list(languages),
                "error_message": error_msg,
                "scan_duration": round(duration, 2),
                "completed_at": end_time.isoformat(),
                "repo_size_mb": round(repo_size_mb, 2),
                # Full-scan metadata for frontend
                "is_incremental": is_incremental,
                "files_scanned": files_scanned,
                "files_skipped": files_skipped,
                "scan_metrics": getattr(scanner, "last_scan_metrics", {}),
                "changed_files_count": None,
                "scan_strategy": strategy,
            })

        logger.info(f"[{scan_id}] ✅ Scan complete ({duration:.2f}s) [{strategy}]")

    except Exception as e:
        error_msg = f"Scan failed: {str(e)}"
        logger.error(f"[{scan_id}] ❌ {error_msg}", exc_info=True)

        await mark_scan_failed_in_db(
            scan_id=scan_id,
            error_message=error_msg,
            error_code="SCAN_ERROR",
        )

        with _lock:
            if scan_id in _scan_results:
                _scan_results[scan_id].update({
                    "status": "failed",
                    "error_message": error_msg,
                    "completed_at": datetime.now().isoformat(),
                })

    finally:
        with _lock:
            _active_scans = max(0, _active_scans - 1)

        repo_lock.release()
        logger.info(f"[{scan_id}] 🔓 Repository lock released for {repo_full_name}")

        # NOTE: temp_dir is now a PERSISTENT cached clone under
        # config.REPO_CACHE_DIR (see get_or_refresh_repo_clone), reused
        # across scans of this repo — NOT a throwaway tempdir. It is
        # intentionally NOT deleted here. Deleting it on every scan would
        # silently defeat the clone-reuse optimization and put every
        # incremental scan back to paying full-clone cost.
        #
        # Cache eviction (size-based) is handled separately at the start
        # of get_or_refresh_repo_clone() via REPO_CACHE_MAX_MB, and repos
        # can be purged manually from REPO_CACHE_DIR if ever needed.


# ─────────────────────────────────────────────────────────────
# Public helpers (backward compatible)
# ─────────────────────────────────────────────────────────────

def initialize_scan(
    scan_id: str,
    repo_owner: str,
    repo_name: str,
    user_id: Optional[str] = None,
    branch: str = "main",
) -> None:
    """Create in-memory entry for a new scan."""
    with _lock:
        if scan_id in _scan_results:
            logger.warning(f"[{scan_id}] Scan already exists")
            return

        _scan_results[scan_id] = {
            "scan_id": scan_id,
            "user_id": user_id,
            "repo_owner": repo_owner,
            "repo_name": repo_name,
            "repo_url": f"https://github.com/{repo_owner}/{repo_name}",
            "status": "queued",
            "vulnerabilities": [],
            "scanner_used": "",
            "total_issues": 0,
            "severity_summary": None,
            "detected_languages": [],
            "error_message": None,
            "scan_duration": None,
            "repo_size_mb": None,
            "started_at": None,
            "completed_at": None,
            "queued_at": datetime.utcnow().isoformat(),
            "branch": branch,
            "is_incremental": False,
            "files_scanned": None,
            "files_skipped": None,
            "changed_files_count": None,
            "scan_strategy": "pending",
        }
        logger.info(f"[{scan_id}] Initialized in-memory state")


def get_scan_result(scan_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        return _scan_results.get(scan_id)


def get_all_scan_results() -> Dict[str, Dict[str, Any]]:
    with _lock:
        return dict(_scan_results)


def get_user_scans(user_id: str) -> Dict[str, Dict[str, Any]]:
    with _lock:
        return {
            k: v for k, v in _scan_results.items()
            if v.get("user_id") == user_id
        }


def get_active_scans() -> int:
    with _lock:
        return _active_scans


def delete_scan(scan_id: str) -> bool:
    with _lock:
        return _scan_results.pop(scan_id, None) is not None
