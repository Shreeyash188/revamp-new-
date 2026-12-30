"""Paired, offline AI Fix evaluation. Never execute generated edits."""
from collections import Counter
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter
from unittest.mock import patch

from .. import deadline, failure_log, pipeline, verification, verification_policy
from .scale import scenario_settings

ROOT = Path(__file__).parent
DATA = ROOT / "remediation.json"
SETTINGS = {"AI_FIX_GENERATION_MODE": "simple", "AI_FIX_SMART_ROUTING": "1",
            "AI_FIX_RETRY_POLICY": "focused", "AI_FIX_PROMPT_V2": "1"}


def summarize(rows):
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Expected distinct trials")
    times = sorted(r["seconds"] for r in rows)
    costs = [r.get("cost") for r in rows]
    if any(not math.isfinite(x) or x < 0 for x in times + [x for x in costs if x is not None]):
        raise ValueError("Invalid duration or cost")
    def rate(group, predicate):
        return sum(bool(predicate(r)) for r in group) / len(group) if group else None

    generated = [r for r in rows if r["generated"]]
    applied = [r for r in rows if r["applied"]]
    tested = [r for r in applied if r["functional"] is not None]
    verified = [r for r in rows if r["verified"]]
    audited = [r for r in verified if r["independent"] is not None]
    correct = sum(r["independent"] is True for r in verified)
    repairs = [r for r in rows if r["retried"]]
    failures = Counter(r["failure"] for r in rows if r["failure"])
    return dict(n=len(rows), generation=len(generated)/len(rows),
                application=rate(generated, lambda r: r["applied"]),
                removal=rate(rows, lambda r: r["removed"]),
                functional_regression=rate(tested, lambda r: not r["functional"]),
                functional_count=len(tested), verified=len(verified)/len(rows),
                independent_verified=correct/len(rows), audited_count=len(audited),
                false_verification=rate(audited, lambda r: not r["independent"]),
                no_fix={k: v/len(rows) for k, v in failures.items()},
                repair_recovery=rate(repairs, lambda r: r["delivered"] and r["removed"]),
                median_s=median(times), p95_s=times[math.ceil(.95*len(times))-1],
                cost_per_independent_fix=sum(costs)/correct if correct and None not in costs else None)


def compare(before, after):
    """Compare matched trials. A scanner improvement cannot override lost evidence."""
    for field in ("mode", "provider", "model", "dataset", "settings"):
        if not before.get(field) or before[field] != after.get(field):
            raise ValueError(f"Unmatched {field}")
    if not all(report.get("prompt") and report.get("policy") for report in (before, after)):
        raise ValueError("Missing version metadata")
    left, right = before["rows"], after["rows"]
    metrics = [summarize(rows) for rows in (left, right)]
    earlier = {r["id"]: r for r in left}
    if set(earlier) != {r["id"] for r in right}:
        raise ValueError("Unpaired cases")
    blocks = {}
    changes = {}
    for row in right:
        key = row["id"]
        prev = earlier[key]
        if prev["category"] != row["category"]:
            raise ValueError("Category changed")
        if prev["removed"] != row["removed"]:
            changes[key] = "gained" if row["removed"] else "lost"
        reasons = []
        if row["delivered"]:
            if row["functional"] is False or row["independent"] is False:
                reasons.append("negative control failed")
            if row["functional"] is None or row["independent"] is None or not row["verified"]:
                reasons.append("incomplete evidence")
        if prev["removed"] and not row["removed"] and prev["functional"] is not False:
            reasons.append("lost removal")
        if prev["verified"] and not row["verified"]:
            reasons.append("lost verification")
        if reasons:
            blocks[key] = reasons
    return dict(before=metrics[0], after=metrics[1], removal_changes=changes,
                blockers=blocks, eligible=bool(after["mode"] == "live" and not blocks
                                               and metrics[1]["independent_verified"] > 0))


def trial(case):
    key, category, old, new = case
    java = key == "unwrap"
    path = "App.java" if java else "pkg/app.py"
    source = ("class App { Object render(String name) {\n    " + old + "\n}}\n" if java else
              "from .util import value\ndef check(name):\n    " + old + "\n")
    line = 2 if java else 3
    rule = "fixture.xss" if java else "fixture"
    rules = [dict(id=rule, languages=[verification.detect_language(path)], pattern=re.escape(old) + r"\s*$")]
    calls = []
    applications = []

    def apply(*args, **kwargs):
        output = verification.apply_edits(*args, **kwargs)
        applications.append(output[0] is not None)
        return output

    def generate(*args, **kwargs):
        calls.append(True)
        if new is None:
            return '{"action":"no_fix","reason":"Authorization policy unavailable"}'
        if key == "retry" and len(calls) == 1:
            return '{"edits":[{"search":"absent","replace":"return None"}]}'
        reply = {"edits": [{"search": old, "replace": new}]}
        if key == "related":
            reply["companion"] = {"path": "pkg/util.py", "edits": [
                {"search": "return 10", "replace": "return 11"}]}
        return json.dumps(reply)

    start = perf_counter()
    with patch.object(verification, "_custom_rules", lambda: rules), deadline.interactive(web=True), \
            patch.object(pipeline, "apply_edits", apply):
        result = pipeline.run_fix_pipeline(
            full_code=source, file_path=path, models=["fixture"], generate=generate,
            finding=verification.FindingRef("CustomRules", rule, path, line, line),
            read_related=lambda p: "def value():\n    return 10\n" if p == "pkg/util.py" else None,
            enforce_contract=True, max_repairs=int(key == "retry"), verify_external_scanner=False)
    verification_policy.publish(result)
    delivered = bool(result.diff)
    # Inspect fixed controls. Never run model output.
    functional = None
    if key in {"debug", "retry"} and delivered:
        functional = result.candidate == source.replace(old, "return dict(debug=False)")
    if key == "related" and delivered:
        functional = (result.candidate == source.replace(old, "return value() > 0")
                      and "+++ b/pkg/util.py" in result.diff and "+    return 11" in result.diff)
    if key == "broken" and delivered and result.candidate == source.replace(old, "return True"):
        functional = all(True == (x > 0) for x in (-1, 0, 1))
    if java and delivered and result.candidate == source.replace(old, "return builder.output(name.get());"):
        functional = False  # java.lang.String has no get()
    return dict(id=key, category=category, generated=bool(calls and new), applied=any(applications),
                delivered=delivered, removed=delivered and result.checks.get("finding_removed") == "pass",
                verified=result.status == "verified", independent=False if functional is False else None,
                functional=functional, retried=len(calls)>1, seconds=perf_counter()-start, cost=None,
                failure=None if delivered else ("manual_review" if new is None else
                next((k for k,v in result.checks.items() if v=="fail"), "rejected")))


def run():
    data = json.loads(DATA.read_text(encoding="utf-8-sig"))
    with tempfile.TemporaryDirectory() as temp, scenario_settings(SETTINGS), \
            patch.object(failure_log, "PATH", Path(temp)/"failures.jsonl"):
        rows = [trial(case) for case in data]
    prompt = hashlib.sha256()
    for path in sorted((ROOT.parent/"prompts").glob("*.py")) + [ROOT.parent/"repair/strategies.py"]:
        prompt.update(path.read_bytes())
    return dict(mode="scripted", provider="offline", model="fixture", settings=SETTINGS,
                prompt=prompt.hexdigest(), policy=verification_policy.POLICY_VERSION,
                dataset=hashlib.sha256(json.dumps(data).encode()).hexdigest(),
                metrics=summarize(rows), rows=rows)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
