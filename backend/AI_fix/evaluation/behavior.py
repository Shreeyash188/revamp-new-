"""Measure source-contract decisions against outputs of built-in synthetic functions only."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from ..validation import contracts, expectations
from ..validation.functional import _native_env


# Each row specifies an input pair, the historical output and the intended output.
# Keep the oracle independent of the expressions compiled below.
CASES = {
    "limit": (
        [(-2, 5, -1, -1), (-1, 5, -1, -1), (0, 5, 0, 0), (4, 5, 4, 4), (5, 5, 5, 5), (6, 5, 6, -1)],
        ("x < 0", "x"),
        {"repair": ("x < 0 or x > y", "x"), "boundary": ("x < 0 or x >= y", "x"),
         "lost_lower_bound": ("x > y", "x"), "unchanged": ("x < 0", "x"),
         "stub": ("", "-1")}),
    "quantity": (
        [(-1, 3, -1, -1), (0, 3, 0, -1), (1, 3, 3, 3), (4, 2, 8, 8)],
        ("x < 0", "x * y"),
        {"repair": ("x <= 0", "x * y"), "lost_price": ("x <= 0", "x"),
         "wrong_math": ("x <= 0", "x + y"), "lost_guard": ("", "x * y"),
         "reversed": ("x >= 0", "x * y")}),
    "balance": (
        [(5, -1, 6, -1), (5, 0, 5, 5), (5, 2, 3, 3), (5, 5, 0, 0), (5, 6, -1, -1), (5, 7, -1, -1)],
        ("y > x", "x - y"),
        {"repair": ("y < 0 or y > x", "x - y"), "wrong_sign": ("y < 0 or y > x", "x + y"),
         "lost_guard": ("", "x - y"), "reversed": ("y <= x", "x - y"),
         "boundary": ("y < 0 or y >= x", "x - y")}),
}
FILES = {"python": "probe.py", "java": "Probe.java", "javascript": "probe.cjs", "typescript": "probe.ts"}

# Fixed separately from the original matrix. Do not train the checks on misses here.
HOLDOUT = {
    "distance": (
        [(-3, 5, 8, -1), (0, 8, 8, 8), (3, 8, 5, 5), (4, 4, 0, 0), (8, 2, -1, -1)],
        ("x > y", "y - x"),
        {"repair": ("x < 0 or x > y", "y - x"), "endpoint": ("x <= 0 or x > y", "y - x"),
         "reordered": ("x < 0 or x > y", "x - y"), "shift": ("x < 0 or x > y", "y - x + 1"),
         "lost_guard": ("x < 0", "y - x")}),
    "credits": (
        [(0, 2, 2, 2), (2, 3, 5, 5), (8, 2, 10, 10), (9, 2, 11, -1), (3, -2, -1, -1)],
        ("y < 0", "x + y"),
        {"repair": ("y < 0 or x + y > 10", "x + y"), "endpoint": ("y < 0 or x + y >= 10", "x + y"),
         "sign": ("y < 0 or x + y > 10", "x - y"), "missing": ("y < 0 or x + y > 10", "x"),
         "threshold": ("y < 0 or x + y > 12", "x + y")}),
    "threshold": (
        [(3, 0, 3, -1), (4, 1, 5, 5), (2, 6, 8, 8), (0, 0, 0, -1), (-1, 4, -1, -1)],
        ("x < 0", "x + y"),
        {"repair": ("x < 0 or y < 1", "x + y"), "endpoint": ("x < 0 or y <= 1", "x + y"),
         "constant": ("", "0"), "negated": ("x >= 0 or y < 1", "x + y"),
         "connective": ("x < 0 and y < 1", "x + y")}),
    "booking": (
        [(1, 2, 2, 2), (2, 0, 0, 0), (2, 3, 6, 6), (3, 3, 9, -1), (0, 4, -1, -1)],
        ("x < 1", "x * y"),
        {"repair": ("x < 1 or x > 2", "x * y"), "endpoint": ("x < 1 or x >= 2", "x * y"),
         "extra": ("x < 1 or x > 2", "x * y + y"), "price": ("x < 1 or x > 2", "x * x"),
         "unchanged": ("x < 1", "x * y")}),
}


# New examples use two equivalent correct edits per family. Include a sentinel
# collision and errors observable only outside the short sample lists.
FRESH = {
    "stock": (
        [(0, 0, 0, 0), (6, 6, 0, 0), (6, 7, -1, -1), (2, -1, 3, -1), (6, 2, 4, 4)],
        ("y > x", "x - y"),
        {"repair": ("y > x or y < 0", "x - y"), "alternate": ("y < 0 or y > x", "x - y"),
         "equality": ("y >= x or y < 0", "x - y"), "negative": ("y > x", "x - y"),
         "gap": ("y > x + 2 or y < 0", "x - y")}),
    "postage": (
        [(0, 3, -1, -1), (1, 0, 2, 2), (3, 5, 17, 17), (9, 4, 38, -1), (2, -1, -1, -1)],
        ("x < 1 or y < 0", "x * y + 2"),
        {"repair": ("x < 1 or y < 0 or x > 8", "x * y + 2"),
         "alternate": ("x > 8 or x < 1 or y < 0", "x * y + 2"),
         "fee": ("x < 1 or y < 0 or x > 8", "x * y"),
         "cap": ("x < 1 or y < 0 or x >= 8", "x * y + 2"),
         "minimum": ("x < 1 or y <= 0 or x > 8", "x * y + 2")}),
    "offset": (
        [(-3, 8, 5, -1), (-2, 8, 6, 6), (0, 0, 0, 0), (3, 5, -1, -1)],
        ("x > 2", "x + y"),
        {"repair": ("x > 2 or x < -2", "x + y"), "alternate": ("x < -2 or x > 2", "x + y"),
         "upper": ("x >= 2 or x < -2", "x + y"), "lower": ("x > 2 or x <= -2", "x + y"),
         "sign": ("x > 2 or x < -2", "y - x")}),
}


def _function(language, name, spec):
    guard, value = spec
    if language == "python":
        condition = f"    if {guard}: return -1\n" if guard else ""
        return f"def {name}(x, y):\n{condition}    return {value}\n"
    if language == "java":
        header = f"static int {name}(int x, int y)"
    elif language == "typescript":
        header = f"function {name}(x: number, y: number)"
    else:
        header = f"function {name}(x, y)"
    predicate = guard.replace(" or ", " || ").replace(" and ", " && ")
    condition = f"if ({predicate}) return -1;" if guard else ""
    return f"{header} {{ {condition} return {value}; }}\n"


def _grid_expected(family, x, y):
    if family == "stock":
        return x - y if 0 <= y <= x else -1
    if family == "postage":
        return 2 + y * x if x in range(1, 9) and y >= 0 else -1
    if family == "offset":
        return y + x if abs(x) <= 2 else -1
    if family == "distance":
        return y - x if 0 <= x <= y else -1
    if family == "credits":
        return x + y if y >= 0 and x + y <= 10 else -1
    if family == "threshold":
        return x + y if x >= 0 and y >= 1 else -1
    if family == "booking":
        return x * y if x in (1, 2) else -1
    raise ValueError("Unknown family")


def _program(language, functions, calls, grid):
    if language == "python":
        tail = "".join(f"\nfor x in range(-3,13):\n    for y in range(-3,13): print({name}(x,y))"
                       for name in grid)
    else:
        var, printer = ("int", "System.out.println") if language == "java" else ("let", "console.log")
        tail = "".join(f"\nfor ({var} x=-3;x<13;x++) for ({var} y=-3;y<13;y++) {printer}({name}(x,y));"
                       for name in grid)
    if language == "java":
        body = "\n".join(f"System.out.println({call});" for call in calls)
        return "class Probe {\n" + functions + "public static void main(String[] args){\n" + body + tail + "\n}}\n"
    printer = "print" if language == "python" else "console.log"
    return functions + "\n".join(f"{printer}({call});" for call in calls) + tail


def _execute(language, command, holdout=False):
    functions, calls, rows = [], [], []
    grid = []
    fixtures = FRESH if holdout == "fresh" else HOLDOUT if holdout else CASES
    for family, (samples, old, variants) in fixtures.items():
        for variant, spec in {"baseline": old, **variants}.items():
            name = f"probe{len(functions)}"
            if holdout and variant != "baseline":
                grid.append(name)
            functions.append(_function(language, name, spec))
            calls.extend(f"{name}({x}, {y})" for x, y, _, _ in samples)
            rows.append((family, variant, samples, old, spec))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / FILES[language]
        path.write_text(_program(language, "".join(functions), calls, grid), encoding="utf-8")
        output = subprocess.run([*command, str(path)], cwd=folder, env=_native_env(),
                                capture_output=True, timeout=30, check=True, text=True)
    actual = [int(line) for line in output.stdout.splitlines()]
    if len(actual) != len(calls) + 256 * len(grid):
        raise ValueError("Unexpected output count")
    return rows, iter(actual)


def _assertion(language, family):
    # A separate equality example using inputs outside the runtime matrix.
    output = {"limit": 7, "quantity": 49, "balance": 0, "distance": 0,
              "credits": -1, "threshold": 14, "booking": -1,
              "stock": 0, "postage": 51, "offset": -1}[family]
    if language == "python":
        return f"def test_equal():\n    assert probe(7, 7) == {output}"
    if language == "java":
        return f"class ProbeTest {{ void testEqual() {{assertEquals({output}, probe(7,7));}} }}"
    return f"test('equal', () => {{expect(probe(7,7)).toBe({output});}});"


def _score(language, command, holdout=False):
    rows, outputs = _execute(language, command, holdout)
    results = []
    failures = 0
    for family, variant, samples, old, spec in rows:
        values = [next(outputs) for _ in samples]
        if variant == "baseline":
            failures += sum(v != s[2] for v, s in zip(values, samples))
            continue

        def source(pair):
            code = _function(language, "probe", pair)
            return "class Probe {\n" + code + "}" if language == "java" else code

        check = contracts.check(source(old), source(spec), FILES[language], 2 if language == "java" else 1)
        if not check or check.status not in {"pass", "review_required", "fail"}:
            return {"status": "incomplete_contract"}
        errors = [dict(inputs=s[:2], expected=s[3], actual=v) for v, s in zip(values, samples) if v != s[3]]
        conflict = expectations.conflicts(source(spec), FILES[language], "probe", _assertion(language, family))
        results.append(dict(case=f"{family}/{variant}", contract=check.status,
                            assertion_conflict=conflict, errors=errors))
    if failures:
        return dict(status="invalid_baseline", baseline_failures=failures)
    grid = None
    if holdout:
        for result in results:
            family = result["case"].split("/")[0]
            result["grid_errors"] = 0
            for x in range(-3, 13):
                for y in range(-3, 13):
                    actual, expected = next(outputs), _grid_expected(family, x, y)
                    if actual != expected:
                        result["grid_errors"] += 1
                        if "grid_witness" not in result:
                            result["grid_witness"] = dict(inputs=[x, y], expected=expected, actual=actual)
        grid = dict(candidate_outputs=len(results)*256,
                    incorrect_outputs=sum(r["grid_errors"] for r in results),
                    incorrect_candidates=sum(r["grid_errors"] > 0 for r in results))
    for result in results:
        result["incorrect"] = bool(result["errors"] or result.get("grid_errors"))
    wrong = [r for r in results if r["incorrect"]]
    missed = sum(r["contract"] == "pass" for r in wrong)
    flagged = [r for r in results if r["contract"] != "pass" or r["assertion_conflict"]]
    caught = sum(r["incorrect"] for r in flagged)
    return dict(status="complete", baseline_failures=0, correct=len(results)-len(wrong), incorrect=len(wrong),
                grid=grid,
                with_assertions=dict(caught=caught, flagged_correct=len(flagged)-caught),
                missed=missed, caught=len(wrong)-missed,
                flagged_correct=sum(not r["incorrect"] and r["contract"] != "pass" for r in results),
                cases=results)


def run(*, holdout=False):
    runtimes = {"python": [sys.executable, "-I", "-S"], "java": [shutil.which("java")],
                "javascript": [shutil.which("node")], "typescript": [shutil.which("node"), "--experimental-strip-types"]}
    languages = {}
    for language, command in runtimes.items():
        if not command[0]:
            languages[language] = {"status": "unavailable"}
            continue
        try:
            languages[language] = _score(language, command, holdout)
        except (OSError, subprocess.SubprocessError, ValueError, StopIteration) as exc:
            languages[language] = dict(status="execution_error", reason=type(exc).__name__)
    mode = "synthetic_fresh" if holdout == "fresh" else "synthetic_holdout" if holdout else "synthetic_behavior"
    return dict(mode=mode, approved=False, languages=languages,
                complete=all(r["status"] == "complete" for r in languages.values()))


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    raise SystemExit(int(not report["complete"]))
