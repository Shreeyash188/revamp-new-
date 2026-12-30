"""Compare controlled fixture runs. The runner never receives the expected solution."""
from collections import defaultdict
import json
from pathlib import Path
from time import perf_counter

from .metrics import metrics
from ..cache.identity import digest
from ..verification import apply_edits, detect_language


def compare(cases, runners, reviewer=None):
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate fixture")
    groups = defaultdict(lambda: defaultdict(list))
    for case in cases:
        language = detect_language(case["file"]) or case["file"].split(".")[-1]
        for model, run in runners.items():
            started = perf_counter()
            answer = run(case["id"], case["source"], case["file"])
            elapsed = perf_counter() - started
            passed = answer["passed"]
            if reviewer and case.get("complex") and passed:
                passed = bool(reviewer(case["source"], answer["text"]))
            matches = answer["text"] == case["expected"]
            groups[language][model].append(dict(correct=passed and matches, false_approval=passed and not matches,
                                               seconds=elapsed, abstained=not passed, cost=answer.get("cost")))
    return {"suite": digest(cases), "languages": {lang: {name: metrics(rows) for name, rows in group.items()}
                                                  for lang, group in groups.items()}}


def replay():
    cases = json.loads(Path(__file__).with_name("heldout.json").read_text())
    edits = {c["id"]: c["edits"] for c in cases}

    def saved(key, source, path):
        text, error = apply_edits(source, edits[key], path)
        return {"text": text, "passed": not error}

    return compare(cases, {"saved_edits_only": saved})


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
