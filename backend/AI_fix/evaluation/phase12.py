"""Offline correctness regression report. No repository code, network or provider calls."""
import argparse
import json
from pathlib import Path

from . import behavior

# Minimum structural and combined detections per language. Fresh fixtures are
# measured separately. Do not mix their counts into the Phase 11 comparison.
SUITES = {
    "original": (False, behavior.CASES, 15, 3, 10, 12),
    "holdout": (True, behavior.HOLDOUT, 20, 4, 11, 11),
    "fresh": ("fresh", behavior.FRESH, 15, 6, 4, 5),
}


def problems(name, row):
    if row.get("status") != "complete":
        return [row.get("status", "missing runtime result")]
    mode, fixtures, count, correct, structural, combined = SUITES[name]
    cases = row["cases"]
    expected = {f"{family}/{variant}" for family, (_, _, variants) in fixtures.items()
                for variant in variants}
    issues = []
    if len(cases) != count or {case["case"] for case in cases} != expected:
        issues.append("incomplete or duplicated cases")
    if row["baseline_failures"] or row["correct"] != correct or row["incorrect"] != count - correct:
        issues.append("unexpected baseline or runtime counts")
    for case in cases:
        intended_correct = case["case"].split("/")[1] in {"repair", "alternate"}
        if intended_correct == case["incorrect"]:
            issues.append("unexpected runtime result for " + case["case"])
    if mode and (not row["grid"] or row["grid"]["candidate_outputs"] != count * 256):
        issues.append("incomplete grid")
    if row["flagged_correct"] or row["with_assertions"]["flagged_correct"]:
        issues.append("correct edit flagged")
    if row["caught"] < structural or row["with_assertions"]["caught"] < combined:
        issues.append("detection below regression floor")
    return issues


def runtime_evidence(row):
    """Compare actual runtime mistakes across languages independently of parser decisions."""
    return {case["case"]: (case["errors"], case.get("grid_errors"), case.get("grid_witness"))
            for case in row["cases"]}


def run():
    reports, failures, summary = {}, [], {}
    for name, (mode, *_) in SUITES.items():
        report = reports[name] = behavior.run(holdout=mode)
        totals = dict(candidates=0, correct=0, incorrect=0, structural=0, combined=0,
                      flagged_correct=0, grid_only=0, missed=0)
        reference = None
        for language in behavior.FILES:
            row = report["languages"].get(language, {})
            failures.extend(f"{name}/{language}: {issue}" for issue in problems(name, row))
            if row.get("status") != "complete":
                continue
            observed = runtime_evidence(row)
            if reference is None:
                reference = observed
            elif observed != reference:
                failures.append(f"{name}/{language}: runtime mismatch across languages")
            row["missed_cases"] = [c["case"] for c in row["cases"] if c["incorrect"]
                                   and c["contract"] == "pass" and not c["assertion_conflict"]]
            totals["candidates"] += len(row["cases"])
            totals["correct"] += row["correct"]
            totals["incorrect"] += row["incorrect"]
            totals["structural"] += row["caught"]
            totals["combined"] += row["with_assertions"]["caught"]
            totals["flagged_correct"] += row["with_assertions"]["flagged_correct"]
            totals["grid_only"] += sum(c["incorrect"] and not c["errors"] for c in row["cases"])
            totals["missed"] += len(row["missed_cases"])
        summary[name] = totals
    complete = all(r["complete"] and set(r["languages"]) == set(behavior.FILES) for r in reports.values())
    return dict(mode="offline_synthetic", approved=False, complete=complete, passed=complete and not failures,
                problems=failures, summary=summary, suites=reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true", help="Write phase12-results.json beside this module")
    args = parser.parse_args()
    report = run()
    if args.save:
        path = Path(__file__).with_name("phase12-results.json")
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "suites"}, indent=2))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())

