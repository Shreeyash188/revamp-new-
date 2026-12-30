"""Paired trials only. Unavailable costs are never counted as zero."""
import math
from statistics import median


def metrics(rows):
    times = sorted(row["seconds"] for row in rows)
    correct = sum(row["correct"] for row in rows)
    costs = [r.get("cost") for r in rows]
    return dict(n=len(rows), correct=correct, false_approvals=sum(r["false_approval"] for r in rows),
                abstentions=sum(r["abstained"] for r in rows),
                median_s=median(times), p95_s=times[math.ceil(.95*len(times))-1],
                seconds_per_correct=sum(times)/correct if correct else None,
                cost_per_correct=sum(costs)/correct if correct and None not in costs else None)
