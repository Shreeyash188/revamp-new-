"""
Commit Tracking Service
✅ get_latest_commit now handles 422 (branch not found) by fetching the repo's
   actual default_branch from GitHub and retrying — fixes juice-shop / OWASP_juiceshop_testing
✅ check_scan_eligibility returns 4-tuple (is_eligible, reason, remaining, has_new_commits)
✅ reset_allowance_for_new_commits separated from eligibility check (side-effect free)
✅ Always allows first scan
✅ Handles edge cases gracefully
"""
import httpx
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from backend.database.scan_models import Repository, ScanHistory

logger = logging.getLogger(__name__)


class CommitTracker:
    """Handles commit tracking and scan eligibility"""

    INITIAL_SCAN_ALLOWANCE = 5

    @staticmethod
    async def get_latest_commit(
        github_token: str,
        owner: str,
        repo: str,
        branch: str = "main"
    ) -> Optional[Dict]:
        """
        Fetch latest commit from GitHub with proper error handling.

        FIX: When GitHub returns 422 (branch not found), we fetch the repo's
        actual default_branch and retry once — so repos whose default branch
        is 'master' or anything other than 'main' no longer cause 400 errors.

        Returns None on failure instead of crashing.
        """
        try:
            headers = {
                "Authorization": f"token {github_token}",
                "Accept": "application/vnd.github.v3+json"
            }

            async with httpx.AsyncClient() as client:

                url = f"https://api.github.com/repos/{owner}/{repo}/commits/{branch}"
                response = await client.get(url, headers=headers, timeout=10.0)

                # ── 422 = branch doesn't exist on this repo ───────────────────
                if response.status_code == 422:
                    logger.warning(
                        f"Branch '{branch}' not found for {owner}/{repo} (HTTP 422) "
                        f"— fetching actual default branch from GitHub"
                    )

                    repo_response = await client.get(
                        f"https://api.github.com/repos/{owner}/{repo}",
                        headers=headers,
                        timeout=10.0
                    )

                    if repo_response.status_code != 200:
                        logger.warning(
                            f"Could not fetch repo info for {owner}/{repo}: "
                            f"HTTP {repo_response.status_code}"
                        )
                        return None

                    default_branch = repo_response.json().get("default_branch", "master")
                    logger.info(
                        f"Retrying {owner}/{repo} with default branch: '{default_branch}'"
                    )

                    retry_url = (
                        f"https://api.github.com/repos/{owner}/{repo}/commits/{default_branch}"
                    )
                    response = await client.get(retry_url, headers=headers, timeout=10.0)

                # ── Success ───────────────────────────────────────────────────
                if response.status_code == 200:
                    commit_data = response.json()
                    return {
                        "sha": commit_data["sha"],
                        "date": commit_data["commit"]["committer"]["date"],
                        "author": commit_data["commit"]["author"]["name"],
                        "message": commit_data["commit"]["message"],
                    }

                logger.warning(
                    f"Failed to fetch commit for {owner}/{repo}@{branch}: "
                    f"HTTP {response.status_code}"
                )
                return None

        except httpx.TimeoutException:
            logger.error(f"Timeout fetching commit for {owner}/{repo}@{branch}")
            return None
        except httpx.HTTPError as e:
            logger.error(f"HTTP error fetching commit for {owner}/{repo}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error fetching commit for {owner}/{repo}: {e}")
            return None

    @staticmethod
    async def get_commits_since(
        github_token: str,
        owner: str,
        repo: str,
        since_sha: str,
        branch: str = "main"
    ) -> List[Dict]:
        """Get all commits since a specific SHA"""
        try:
            url = f"https://api.github.com/repos/{owner}/{repo}/commits"
            params = {"sha": branch, "per_page": 100}

            async with httpx.AsyncClient() as client:
                response = await client.get(
                    url,
                    params=params,
                    headers={
                        "Authorization": f"token {github_token}",
                        "Accept": "application/vnd.github.v3+json"
                    },
                    timeout=10.0
                )

            if response.status_code != 200:
                return []

            all_commits = response.json()

            new_commits = []
            for commit in all_commits:
                if commit["sha"] == since_sha:
                    break
                new_commits.append({
                    "sha": commit["sha"],
                    "date": commit["commit"]["committer"]["date"],
                    "author": commit["commit"]["author"]["name"],
                    "message": commit["commit"]["message"],
                })

            return new_commits

        except Exception as e:
            logger.error(f"Error fetching commits: {e}")
            return []

    @staticmethod
    async def check_scan_eligibility(
        db: AsyncSession,
        repository_id: str,
        current_commit_sha: str
    ) -> Tuple[bool, str, int, bool]:
        """
        Check if repository is eligible for scanning.

        Returns a 4-tuple:
            (is_eligible, reason, remaining_allowance, has_new_commits)
        """
        try:
            result = await db.execute(
                select(Repository).where(Repository.id == repository_id)
            )
            repo = result.scalar_one_or_none()

            if not repo:
                logger.error(f"Repository not found: {repository_id}")
                return False, "Repository not found", 0, False

            last_scan_result = await db.execute(
                select(ScanHistory)
                .where(ScanHistory.repository_id == repository_id)
                .where(ScanHistory.status == "completed")
                .where(ScanHistory.error_message.is_(None))
                .order_by(desc(ScanHistory.completed_at))
                .limit(1)
            )
            last_scan = last_scan_result.scalar_one_or_none()

            # CASE 1: First scan ever — always allow
            if not last_scan:
                logger.info(f"✅ First scan for repository {repo.full_name}")
                return True, "First scan of this repository", CommitTracker.INITIAL_SCAN_ALLOWANCE, False

            last_scanned_sha = repo.last_scan_commit_sha

            # CASE 2: No previous commit tracked — allow
            if not last_scanned_sha:
                logger.info(f"✅ No previous commit tracked for {repo.full_name}")
                return True, "First tracked scan", CommitTracker.INITIAL_SCAN_ALLOWANCE, False

            # CASE 3: New commits detected
            if current_commit_sha != last_scanned_sha:
                logger.info(
                    f"✅ New commits detected for {repo.full_name}: "
                    f"{last_scanned_sha[:7]} → {current_commit_sha[:7]}"
                )
                return (
                    True,
                    f"New commits detected ({CommitTracker.INITIAL_SCAN_ALLOWANCE} scans available)",
                    CommitTracker.INITIAL_SCAN_ALLOWANCE,
                    True,
                )

            # CASE 4: Same commit — check remaining allowance
            remaining = repo.scan_allowance_remaining or 0

            if remaining > 0:
                logger.info(
                    f"✅ Rescan allowed for {repo.full_name} "
                    f"(Allowance: {remaining}/{CommitTracker.INITIAL_SCAN_ALLOWANCE})"
                )
                return True, f"Rescan allowed ({remaining} remaining)", remaining, False

            # CASE 5: No allowance remaining
            logger.warning(f"❌ No scan allowance remaining for {repo.full_name}")
            return (
                False,
                "No new commits since last scan and no rescans remaining. "
                "Make code changes and commit to scan again.",
                0,
                False,
            )

        except Exception as e:
            logger.error(f"Error checking eligibility: {e}", exc_info=True)
            return (
                True,
                "Error checking eligibility - allowing scan anyway",
                CommitTracker.INITIAL_SCAN_ALLOWANCE,
                False,
            )

    @staticmethod
    async def reset_allowance_for_new_commits(
        db: AsyncSession,
        repository_id: str,
        current_commit_sha: str
    ):
        """
        Reset scan allowance when new commits are detected.
        Called from routes.py AFTER check_scan_eligibility confirms new commits.
        Kept separate so the eligibility check remains side-effect free.
        """
        try:
            result = await db.execute(
                select(Repository).where(Repository.id == repository_id)
            )
            repo = result.scalar_one_or_none()

            if repo:
                repo.scan_allowance_remaining = CommitTracker.INITIAL_SCAN_ALLOWANCE
                repo.last_allowance_reset = datetime.now(timezone.utc)
                await db.commit()
                logger.info(
                    f"✅ Allowance reset to {CommitTracker.INITIAL_SCAN_ALLOWANCE} "
                    f"for {repo.full_name} at commit {current_commit_sha[:7]}"
                )
        except Exception as e:
            logger.error(f"Error resetting allowance: {e}", exc_info=True)

    @staticmethod
    async def consume_scan_allowance(
        db: AsyncSession,
        repository_id: str
    ):
        """Decrease scan allowance after successful scan."""
        try:
            result = await db.execute(
                select(Repository).where(Repository.id == repository_id)
            )
            repo = result.scalar_one_or_none()

            if repo and repo.scan_allowance_remaining > 0:
                old_allowance = repo.scan_allowance_remaining
                repo.scan_allowance_remaining -= 1
                await db.commit()
                logger.info(
                    f"📉 Scan allowance consumed for {repo.full_name}: "
                    f"{old_allowance} → {repo.scan_allowance_remaining}"
                )
            elif repo:
                logger.warning(
                    f"⚠️ Tried to consume allowance for {repo.full_name} "
                    f"but already at {repo.scan_allowance_remaining}"
                )

        except Exception as e:
            logger.error(f"Error consuming allowance: {e}", exc_info=True)

    @staticmethod
    async def update_repository_commit(
        db: AsyncSession,
        repository_id: str,
        commit_sha: str
    ):
        """Update repository's last scanned commit SHA after successful scan."""
        try:
            result = await db.execute(
                select(Repository).where(Repository.id == repository_id)
            )
            repo = result.scalar_one_or_none()

            if repo:
                old_sha = repo.last_scan_commit_sha
                repo.last_scan_commit_sha = commit_sha
                repo.last_commit_sha = commit_sha
                repo.last_scan_at = datetime.now(timezone.utc)
                await db.commit()
                logger.info(
                    f"✅ Updated commit SHA for {repo.full_name}: "
                    f"{old_sha[:7] if old_sha else 'none'} → {commit_sha[:7]}"
                )
            else:
                logger.error(f"❌ Repository {repository_id} not found for commit update")

        except Exception as e:
            logger.error(f"Error updating commit SHA: {e}", exc_info=True)
