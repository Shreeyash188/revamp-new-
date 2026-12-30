"""Select a pinned, pre-provisioned worker snapshot. No local project execution."""
import hashlib
import json
import os
import re
import shutil
from pathlib import Path


def _unique(items):
    registry = dict(items)
    if len(registry) != len(items):
        raise ValueError("Duplicate worker registration")
    return registry


def _registry():
    path = Path(os.environ["AI_FIX_BUILD_REGISTRY"])
    if not path.is_absolute() or not path.is_file() or path.stat().st_size > 4_000_000:
        raise ValueError("Invalid worker registry")
    registry = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    if not isinstance(registry, dict) or not registry:
        raise ValueError("Empty worker registry")
    return registry


def readiness():
    """Configuration only. No Docker calls or repository identities in health responses."""
    from . import isolation
    issues = []
    if os.getenv("AI_FIX_BUILD") != "1":
        issues.append("disabled")
    if not shutil.which("docker"):
        issues.append("docker_missing")
    if not isolation.runtime():
        issues.append("sandbox_runtime_invalid")
    try:
        _registry()
    except (KeyError, OSError, ValueError, RecursionError):
        issues.append("registry_missing_or_invalid")
    return {"configured": not issues, "issues": issues}


def snapshot(owner, repo, commit):
    if os.getenv("AI_FIX_BUILD") != "1" or not re.fullmatch("[0-9a-fA-F]{40}", commit):
        return None
    try:
        registry = _registry()
        image = registry.get(f"{owner}/{repo}@{commit}")
        if isinstance(image, str) and re.fullmatch(r"(?:[a-z0-9][a-z0-9./_-]*@)?sha256:[0-9a-f]{64}", image):
            return image
    except (KeyError, OSError, ValueError, RecursionError):
        pass
    return None


def request(path, original, candidate):
    return json.dumps(dict(path=path, sha=hashlib.sha256(original.encode()).hexdigest(),
                           candidate=candidate)).encode()


if __name__ == "__main__":
    import argparse
    from . import isolation

    parser = argparse.ArgumentParser(description="Check isolated worker configuration or run a pinned baseline.")
    parser.add_argument("--baseline", nargs=4, metavar=("OWNER/REPO", "COMMIT", "PATH", "SOURCE_FILE"))
    args = parser.parse_args()
    state = readiness()
    print(json.dumps(state))
    if not state["configured"]:
        raise SystemExit(2)
    if args.baseline:
        repo, commit, path, source = args.baseline
        owner, sep, name = repo.partition("/")
        image = snapshot(owner, name, commit) if sep else None
        if not image or not Path(source).is_file() or Path(source).stat().st_size > 200 * 1024:
            parser.error("Provide a registered revision and a regular source file under 200 KiB.")
        outcome = isolation.run(image, request(path, Path(source).read_bytes().decode("utf-8"), None))
        if not isinstance(outcome, bytes):
            print(json.dumps({"baseline": "incomplete", "worker_code": outcome}))
            raise SystemExit(1)
        digest, count = outcome.decode("ascii").split(":")
        print(json.dumps({"baseline": "pass", "suite": digest, "completed": int(count)}))
