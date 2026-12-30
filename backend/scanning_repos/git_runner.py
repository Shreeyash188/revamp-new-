"""Git operations shared by checkout and local commit comparison."""
import asyncio
import re
import subprocess


# Matches the userinfo part of a URL, e.g. "https://<token>@host", so that
# GitHub tokens embedded in clone URLs can be stripped before they are logged.
_TOKEN_IN_URL_RE = re.compile(r"://[^@/\s]+@")


def _redact(text: str) -> str:
    """Redact credentials embedded in URLs (e.g. git clone tokens) from text."""
    return _TOKEN_IN_URL_RE.sub("://***@", str(text))


async def run_git(args: list, cwd: str, timeout: int) -> str:
    """Keep Git off the API loop, including Windows loops without subprocess support."""
    try:
        result = await asyncio.to_thread(
            subprocess.run, ["git", *args], cwd=cwd, timeout=timeout,
            stdin=subprocess.DEVNULL, capture_output=True,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"git {_redact(' '.join(args))} timed out after {timeout}s") from None
    if result.returncode:
        raise RuntimeError(
            f"git {_redact(' '.join(args))} failed: "
            f"{_redact(result.stderr.decode(errors='replace'))[:300]}"
        )
    return result.stdout.decode(errors="replace").strip()
