"""Aggregate opt-in AI Fix delivery traces offline. Never print raw log lines."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from ..repair.delivery import MESSAGES
from ..telemetry import PROVIDERS, ROLES


def _validate(report):
    if not isinstance(report, dict):
        raise ValueError
    if "delivery" not in report:
        return None  # Older records, cache hits and early request failures have no attribution.
    key, policy, rows = report["request_id"], report["policy"], report["delivery"]
    if (not re.fullmatch("[a-f0-9]{32}", key) or not re.fullmatch(r"execution-v[0-9]{1,6}", policy)
            or not isinstance(rows, list) or not 1 <= len(rows) <= 64):
        raise ValueError
    for row in rows:
        if (row["role"] not in ROLES or row["provider"] not in PROVIDERS | {"Local", "unknown"}
                or row["outcome"] not in MESSAGES.keys() | {"unknown"}
                or any(type(row[k]) is not bool for k in ("removed", "delivered", "verified"))
                or row["removed"] and not row["delivered"]
                or row["verified"] and not row["removed"]
                or row["model"] is not None and not re.fullmatch("[a-f0-9]{16}", row["model"])):
            raise ValueError
    if sum(row["delivered"] for row in rows) > 1:
        raise ValueError
    return key, policy, rows


def aggregate(lines):
    seen = set()
    invalid = duplicates = unattributed = 0
    groups = defaultdict(Counter)
    outcomes = defaultdict(Counter)
    models = defaultdict(Counter)
    for line in lines:
        _, marker, payload = line.partition("ai_fix_metrics ")
        if not marker:
            continue
        try:
            parsed = _validate(json.loads(payload))
        except (ValueError, KeyError, TypeError, RecursionError):
            invalid += 1
            continue
        if parsed is None:
            unattributed += 1
            continue
        key, policy, rows = parsed
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        for row in rows:
            group = (policy, row["provider"], row["role"])
            totals = groups[group]
            totals["attempts"] += 1
            outcomes[group][row["outcome"]] += 1
            totals["rate_limits"] += int(row["outcome"] == "rate_limit")
            totals["timeouts"] += int(row["outcome"] == "timeout")
            for name in ("delivered", "removed", "verified"):
                totals[name] += int(row[name])
            if row["delivered"] and row["model"]:
                models[group][row["model"]] += 1
    return dict(requests=len(seen), invalid=invalid, unattributed=unattributed, duplicates=duplicates,
                groups=[dict(policy=k[0], provider=k[1], role=k[2], delivered_models=dict(models[k]),
                             outcomes=dict(outcomes[k]), **v)
                        for k, v in sorted(groups.items())])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    with parser.parse_args().log.open(encoding="utf-8-sig", errors="replace") as stream:
        print(json.dumps(aggregate(stream), indent=2))
