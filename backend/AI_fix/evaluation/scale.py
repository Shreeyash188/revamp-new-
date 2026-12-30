"""Offline pipeline stress matrix. Scripted replies, local fixture rules, no model traffic."""
import argparse
import ast
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from .. import deadline, failure_log, pipeline, verification, verification_policy
from ..repair.local import JINJA_AUTOESCAPE

# Only include languages with both a local syntax adapter and custom scanner.
CORPUS = {row["id"]: row for row in json.loads(
    Path(__file__).with_name("regression.json").read_text(encoding="utf-8"))
    if row["id"].endswith("-exact") and verification.detect_language(row["file"])}
SCENARIOS = ("exact", "method", "unified_diff", "fallback", "timeout", "retry",
             "multi_file", "multi_retry", "wrong_path", "syntax", "stale", "partial", "setting",
             "dependency", "downgrade", "deterministic", "js", "ts", "java", *CORPUS)
RULES = [{"id": "sample", "languages": ["python", "javascript", "typescript", "java"],
          "pattern": r"return False|return false"}]


def regression_case(row, i):
    path = f"module{i}/" + row["file"]
    language = verification.detect_language(path)
    comment = "#" if language == "python" else "//"
    prefix = "".join(f"{comment} row {j}\n" for j in range(i % 41))
    suffix = ""
    if language == "java":
        prefix += f"class Sample{i} {{\n    void configure() {{\n        "
        suffix = "    }\n}\n"
    newline = "\r\n" if i % 2 else "\n"

    def wrap(text):
        return (prefix + text + suffix).replace("\n", newline)

    return (path, wrap(row["source"]), prefix.count("\n") + 1, {"edits": row["edits"]},
            "verified", "exact", wrap(row["expected"]))


def fixture(name, i):
    if name in CORPUS:
        return regression_case(CORPUS[name], i)
    path = f"pkg{i}/app.py"
    prefix = "from .util import value\n" + "".join(f"# row {j}\n" for j in range(i % 41))
    method = f"def enabled{i}():"
    old, new = "return False and value()", "return value() > 0"
    source = prefix + method + "\n    " + old + "\n"
    line = len(source.splitlines())
    strategy, status = "exact", "verified"
    if name in ("js", "ts", "java"):
        path = f"pkg{i}/App.{name}"
        old, new = "return false;", "return true;"
        header = "class App { boolean enabled()" if name == "java" else "function enabled()"
        source = header + " {\n    return false;\n}" + ("}" if name == "java" else "") + "\n"
        line = 2
    reply = {"edits": [{"search": old, "replace": new}]}
    if name in ("method", "retry"):
        strategy = "method"
        reply = {"method": {"name": f"enabled{i}", "replace": method + "\n    " + new}}
    elif name == "unified_diff":
        strategy = name
        reply = {"diff": f"--- a/{path}\n+++ b/{path}\n@@ -{line-1},2 +{line-1},2 @@\n {method}\n-    {old}\n+    {new}\n"}
    elif name in ("multi_file", "multi_retry", "wrong_path"):
        strategy, status = "multi_file", "unverified"
        reply["companion"] = {"path": "../util.py" if name == "wrong_path" else f"pkg{i}/util.py",
                              "edits": [{"search": "return 10", "replace": "return 11"}]}
    elif name == "syntax":
        reply["edits"][0]["replace"] = "return ("
    elif name == "partial":
        # Parses and removes the marker but returns True even for non-positive values.
        reply["edits"][0]["replace"] = "return True"
    elif name == "stale":
        reply["source_fingerprint"] = "stale"
    elif name == "setting":
        path, line, old, new = f"pkg{i}/config.json", 2, "true", "false"
        source = '{\n  "debug": true,\n  "port": %d\n}\n' % (8000+i)
        reply = {"setting": {"key": "debug", "value": False}}
        strategy, status = name, "unverified"
    elif name in ("dependency", "downgrade"):
        path, line, old, new = f"pkg{i}/requirements.txt", 1, f"1.{i}.0", f"1.{i}.1"
        source = f"lib=={old}\n"
        reply = {"dependency": {"name": "lib", "version": new if name == "dependency" else "0.1.0"}}
        strategy, status = "dependency", "unverified"
    elif name == "deterministic":
        source = ('import jinja2\nenv = jinja2.Environment(loader=jinja2.DictLoader('
                  '{"page%d.html": "Hi"}), autoescape=False)\n' % i)
        line, old, new, strategy = 2, "autoescape=False", "autoescape=True", name
    if name in ("syntax", "stale", "wrong_path", "downgrade"):
        status, strategy = "no_fix", None
    if i % 2:
        source = source.replace("\n", "\r\n")
    return path, source, line, reply, status, strategy, source.replace(old, new)


def errors(result, status, expected, strategy):
    failures = []
    if result.status != status:
        failures.append("status")
    if status == "no_fix":
        if result.diff or result.candidate:
            failures.append("unexpected_patch")
    else:
        if result.candidate != expected:
            failures.append("candidate")
        if not result.diff or result.patch_strategy != strategy or "fail" in result.checks.values():
            failures.append("delivery")
        if status == "verified" and any(result.checks.get(k) != "pass"
                                        for k in ("syntax", "finding_removed", "no_new_findings")):
            failures.append("checks")
    return failures


def trial(name, i, case, *, flow=None):
    path, source, line, reply, status, strategy, expected = case
    calls = []
    context_seen = []
    backup = name in ("fallback", "timeout") or (name in CORPUS and i % 4 >= 2)
    local = name == "deterministic"

    def generate(model, messages, *args, **kwargs):
        calls.append(model)
        context_seen.append("return 10" in messages[-1]["content"])
        if len(calls) == 1:
            if name == "fallback" or (backup and name in CORPUS):
                return "invalid JSON"
            if name == "timeout":
                raise pipeline.ProviderTimeoutError("fixture")
            if name == "multi_retry":
                return '{"action":"multi_file","reason":"related declaration must change"}'
            if name == "retry":
                return '{"edits":[{"search":"absent","replace":"return True"}]}'
        return json.dumps(reply)

    scanner, rule = ("Semgrep", JINJA_AUTOESCAPE) if local else ("CustomRules", "sample")
    rules = RULES
    if name in CORPUS:
        rules = [dict(id=rule, languages=[verification.detect_language(path)],
                      pattern=re.escape(CORPUS[name]["source"].strip()))]
    primary = "main" if flow is None else "qwen-fixture"
    alternate = "other" if flow is None else "gemini-fixture"
    with patch.object(verification, "_custom_rules", lambda: rules), deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code=source, file_path=path, models=[primary], generate=generate,
            roles=flow, enforce_contract=flow is not None,
            finding=verification.FindingRef(scanner, rule, path, line, line),
            read_related=lambda p: "def value():\n    return 10\n" if p == f"pkg{i}/util.py" else None,
            max_repairs=int(backup or name in ("retry", "multi_retry")), verify_external_scanner=local,
            fallback_provider=(alternate, generate) if backup else None, recover_model_timeout=True)
    if flow is not None and name == "partial":
        status = "no_fix"
    if local and flow is not None and flow.reviewer:
        # A deterministic edit has no generator family or planner context.
        status = "unverified"
    # The partial control deliberately delivers the scripted edit. Score behavior independently.
    delivered = source.replace("return False and value()", "return True") if name == "partial" else expected
    reasons = errors(result, status, delivered, strategy)
    if flow is not None and name == "partial" and result.checks.get("source_contract") != "fail":
        reasons.append("missing_contract_failure")
    provisional = result.status
    mismatch = False
    if name == "partial" and result.diff:
        # Only inspect the fixed synthetic return expression. Never execute model output.
        expression = ast.parse(result.candidate).body[-1].body[0].value
        if isinstance(expression, ast.Constant):
            mismatch = any(expression.value != (value > 0) for value in (-1, 0, 1))
    wanted = [] if local else [primary]
    if backup:
        wanted.append(alternate)
    elif name in ("retry", "multi_retry"):
        wanted.append(primary)
    if calls != wanted:
        reasons.append("routing")
    if name in ("multi_file", "multi_retry", "wrong_path", "fallback") and not all(context_seen):
        reasons.append("context")
    if strategy == "multi_file" and (f"+++ b/pkg{i}/util.py" not in result.diff or "+    return 11" not in result.diff):
        reasons.append("companion")
    verification_policy.publish(result)
    if result.status != ("no_fix" if status == "no_fix" else "unverified"):
        reasons.append("publication")
    return provisional, result.status, calls.count(alternate), mismatch, reasons


@contextmanager
def scenario_settings(settings):
    # Replacing all of os.environ drops empty Git config values on Windows.
    previous = {name: os.getenv(name) for name in settings}
    try:
        os.environ.update(settings)
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def run(variants=60):
    if not 1 <= variants <= 1000:
        raise ValueError("variants must be between 1 and 1000")
    digest = hashlib.sha256()
    groups, failures = {}, []
    settings = {"AI_FIX_GENERATION_MODE": "simple", "AI_FIX_SMART_ROUTING": "1",
                "AI_FIX_RETRY_POLICY": "focused", "AI_FIX_PROMPT_V2": "1"}

    def scan(text, *args, **kwargs):
        return [{"line": 2, "rule_id": JINJA_AUTOESCAPE}] if "autoescape=False" in text else []

    with TemporaryDirectory() as temp, \
            patch.object(failure_log, "PATH", Path(temp) / "failures.jsonl"), \
            scenario_settings(settings), \
            patch.object(verification, "semgrep_findings", scan):
        for name in SCENARIOS:
            counts, times = Counter(), []
            for i in range(variants):
                case = fixture(name, i)
                digest.update(json.dumps([name, case], sort_keys=True).encode())
                start = perf_counter()
                status, public, backups, mismatch, reasons = trial(name, i, case)
                times.append(perf_counter() - start)
                counts[status] += 1
                counts["public_" + public] += 1
                counts["backup_calls"] += backups
                counts["behavior_mismatches"] += mismatch
                if reasons:
                    failures.append([name, i, reasons])
            groups[name] = dict(counts, p95_ms=round(sorted(times)[(95*variants-1)//100]*1000, 2))
    totals = sum((Counter({k: v for k, v in group.items() if k != "p95_ms"})
                  for group in groups.values()), Counter())
    return dict(mode="offline-scripted", suite=digest.hexdigest(), n=variants*len(SCENARIOS),
                totals=dict(totals), regression_patterns=len(CORPUS), variants=variants,
                by_scenario=groups, failures=failures)


if __name__ == "__main__":
    import logging
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variants", type=int, default=60)
    report = run(parser.parse_args().variants)
    print(json.dumps(report, indent=2))
    raise SystemExit(int(bool(report["failures"])))
