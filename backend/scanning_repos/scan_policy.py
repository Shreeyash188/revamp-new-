"""Commit-based scan routing rules.

The scan result is valid for one exact repository commit.  Keeping this rule
small and pure makes it usable by the API and easy to verify without a GitHub
or database connection.
"""

from typing import Optional


def scan_strategy(
    last_scan_commit_sha: Optional[str],
    current_commit_sha: str,
    force: bool = False,
) -> str:
    """Return ``cached`` for a reusable commit, otherwise ``full``."""
    if (
        not force
        and last_scan_commit_sha
        and current_commit_sha
        and last_scan_commit_sha == current_commit_sha
    ):
        return "cached"
    return "full"


def can_serve_cached_result(
    last_scan_commit_sha: Optional[str],
    current_commit_sha: str,
    cached_result: Optional[dict],
    force: bool = False,
) -> bool:
    """Whether a completed DB result can be returned without scanning.

    An empty vulnerability list is a successful result, so only ``None``
    means that the database did not return a completed result.
    """
    return (
        scan_strategy(last_scan_commit_sha, current_commit_sha, force) == "cached"
        and cached_result is not None
        and not cached_result.get("error_message")
    )
