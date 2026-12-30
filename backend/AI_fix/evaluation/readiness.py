"""Offline release evidence. Never submit these aggregate results to provider routing."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import logging
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from .. import deadline, pipeline, verification, verification_policy
from . import behavior


def history(root):
    """Summarize existing audit rows without publishing paths, source or provider text."""
    files = {f for pattern in ("*_audit.jsonl", "*benchmark*results.jsonl", "kilo_particle_results.jsonl")
             for f in root.glob(pattern) if f.is_file() and not f.is_symlink()}
    statuses = Counter()
    models, cases, repos = set(), set(), set()
    invalid = pinned = 0
    for path in sorted(files):
        with path.open(encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                    if (not isinstance(row, dict) or row.get("status") not in ("verified", "unverified", "no_fix")
                            or not all(isinstance(row.get(k), str) and row[k] for k in ("case", "model"))):
                        raise ValueError
                except (ValueError, RecursionError):
                    invalid += 1
                    continue
                statuses[row["status"]] += 1
                models.add(row["model"])
                cases.add(row["case"])
                if all(isinstance(row.get(k), str) and row[k] for k in ("repo", "revision", "source_sha256")):
                    pinned += 1
                    repos.add(row["repo"])
    return dict(files=len(files), attempts=sum(statuses.values()), invalid=invalid, model_names=len(models),
                case_labels=len(cases), pinned_rows=pinned, repositories=len(repos),
                legacy_verified=statuses["verified"], unverified=statuses["unverified"],
                no_fix=statuses["no_fix"], accuracy=None)


def _request(i):
    started = perf_counter()
    name = f"amount_{i}"
    path = name + ".py"
    original = f"def {name}(x):\n    return x + 0\n"
    fixed = original.replace("x + 0", "x")
    reply = json.dumps({"edits": [{"search": "return x + 0", "replace": "return x"}]})
    reads = []

    def read(test):
        reads.append(test)
        return None

    with deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code=original, file_path=path, models=["offline"], max_repairs=0,
            finding=verification.FindingRef("CustomRules", "fixture", path, 2, 2),
            enforce_contract=True, read_related=read, generate=lambda *a, **kw: reply if i % 2 else "invalid")
    verification_policy.publish(result)
    if i % 2:
        ok = (result.status == "unverified" and result.candidate == fixed
              and f"+++ b/{path}" in result.diff and result.checks.get("source_contract") == "pass")
    else:
        ok = result.status == "no_fix" and not result.diff and not result.candidate and not reads
    return result.status, ok, (perf_counter() - started) * 1000, len(reads)


def load(count=200, workers=4):
    """CLI/test use only. Install one fixed scanner fixture before launching workers."""
    if not 1 <= workers <= 16 or not 1 <= count <= 5000:
        raise ValueError("Unexpected load size")
    rule = dict(id="fixture", languages=["python"], pattern=r"return x \+ 0")
    started = perf_counter()
    with patch.object(verification, "_custom_rules", lambda: [rule]), ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(_request, range(count)))
    elapsed = perf_counter() - started
    times = sorted(row[2] for row in rows)
    return dict(requests=count, workers=workers, public=dict(Counter(row[0] for row in rows)),
                failures=[i for i, row in enumerate(rows) if not row[1]],
                failed_generation_reads=sum(row[3] for row in rows[::2]),
                p50_ms=round(times[(count*50-1)//100], 2), p95_ms=round(times[(count*95-1)//100], 2),
                elapsed_seconds=round(elapsed, 3), requests_per_second=round(count/elapsed, 2))


def run():
    fresh = behavior.run(holdout=True)
    runs = [load(200, workers) for workers in (1, 4, 8)]
    checks = fresh["complete"] and all(not row["failures"] for row in runs)
    return dict(mode="offline", approved=False, production_ready=False,
                historical=history(Path(__file__).resolve().parents[3]), holdout=fresh, load=runs,
                execution_complete=checks, missing=["independent model correctness", "operational rollout evidence"])


if __name__ == "__main__":
    logging.disable(logging.WARNING)
    report = run()
    print(json.dumps(report, indent=2))
    raise SystemExit(int(not report["execution_complete"]))
