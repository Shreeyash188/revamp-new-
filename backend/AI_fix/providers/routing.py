"""Opt-in, operator-reviewed comparisons only. Never add a model to the configured pool."""
import json
import math
import os
from pathlib import Path

from .. import deadline, telemetry


def smart():
    return os.getenv("AI_FIX_SMART_ROUTING", "1") != "0"


def configured_names():
    names = os.getenv("AI_FIX_FALLBACK_PROVIDER", "").lower().split(",")
    return list(dict.fromkeys(name.strip() for name in names if name.strip()))


def _scores(report, rows, first):
    """Derive performance from identical reviewed cases, including time spent on failures."""
    if report.get("mode") != "paired":
        return rows
    reference = rows[first]["cases"]
    if not isinstance(reference, dict) or len(reference) < 30:
        return {}
    ranked = {}
    for name, row in rows.items():
        cases = row["cases"]
        if not isinstance(cases, dict) or cases.keys() != reference.keys():
            continue
        correct = unsafe = elapsed = 0
        for case in cases.values():
            outcome, seconds = case["outcome"], case["seconds"]
            if (outcome not in ("correct", "failed", "false_approval")
                    or type(seconds) not in (int, float) or not 0 < seconds <= deadline.WEB_REQUEST_LIMIT):
                raise ValueError("Invalid paired measurement")
            correct += outcome == "correct"
            unsafe += outcome == "false_approval"
            elapsed += seconds
        ranked[name] = dict(model=row.get("model"), n=len(cases), correct=correct,
                            false_approvals=unsafe, seconds_per_correct=elapsed / correct if correct else math.inf)
    return ranked


def prefer_backup(primary, model, alternate, other, language, cwe, external):
    """Compare two already authorized and healthy endpoints for this task."""
    if not smart() or os.getenv("AI_FIX_ROUTING") != "1" or not language or not cwe:
        return False
    try:
        report = json.loads(Path(os.environ["AI_FIX_REVIEWED_REPORT"]).read_text(encoding="utf8"))
        if (report.get("mode") != "paired" or report["approved"] is not True
                or report["independent"] is not True or not report["suite"]
                or report["versions"] != telemetry.versions(external)):
            return False
        rows = report["routes"][language][cwe]
        pair = {primary: rows[primary], alternate: rows[alternate]}
        scores = _scores(report, pair, primary)
        ranks = []
        for endpoint, expected in ((primary, model), (alternate, other)):
            score = scores[endpoint]
            if score["model"] != expected:
                return False
            responses = applied = 0
            costs = []
            for case in pair[endpoint]["cases"].values():
                received, used = case["responded"], case["applicable"]
                if (type(received) is not bool or type(used) is not bool or used and not received
                        or case["outcome"] == "correct" and not used):
                    return False
                responses += received
                applied += used
                cost = case.get("cost")
                if cost is not None:
                    if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
                        return False
                    costs.append(cost)
            correct = score["correct"]
            expense = sum(costs) / correct if correct and len(costs) == score["n"] else None
            ranks.append((correct, applied, responses, expense, score["seconds_per_correct"]))
        a, b = ranks
        if (scores[alternate]["false_approvals"] or not b[0]
                or any(b[i] < a[i] for i in range(3))):
            return False
        if a[3] is not None and (b[3] is None or b[3] > a[3]):
            return False
        if b[:3] != a[:3] or scores[primary]["false_approvals"]:
            return True
        if a[3] is not None and b[3] < a[3]:
            return True
        return b[4] < a[4]
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        return False


def choose_backup(options, language, cwe, external):
    """Choose only among approved, available generators. Reports cannot add endpoints."""
    first = next(iter(options))
    if not smart() or len(options) < 2 or os.getenv("AI_FIX_ROUTING") != "1":
        return first
    try:
        report = json.loads(Path(os.environ["AI_FIX_REVIEWED_REPORT"]).read_text(encoding="utf8"))
        if (report.get("mode") == "scripted" or report["approved"] is not True or not report["suite"]
                or report["versions"] != telemetry.versions(external)):
            return first
        by_issue = report["backups"][language]
        scores = _scores(report, by_issue.get(cwe, by_issue.get("*")), first)
        n = scores[first]["n"]
        if type(n) is not int or n < 30:
            return first
        ranked = {}
        for name, (generator, _) in options.items():
            row = scores.get(name)
            if not row or row.get("model") != generator[0] or row.get("n") != n:
                continue
            correct, seconds = row["correct"], row["seconds_per_correct"]
            if (row["false_approvals"] == 0 and type(correct) is int and 0 < correct <= n
                    and type(seconds) in (float, int) and 0 < seconds < math.inf):
                ranked[name] = (-correct, seconds)
        if first in ranked:
            return min(ranked, key=ranked.get)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return first


def room_for_backup(needs_baseline):
    # Keep a usable generation window as well as both scans when required.
    scans = 2 if needs_baseline else 1
    return deadline.remaining() > deadline.OVERHEAD + deadline.VERIFY * scans + 10


def retry_hint(entry, original_line=None, end_line=None):
    """Share check categories, never rejected replacements or provider prose."""
    failed = [key for key in ("syntax", "finding_removed", "no_new_findings", "source_contract")
              if entry["checks"].get(key) == "fail"]
    if failed:
        hint = "A previous edit failed " + ", ".join(failed) + ". Use a different correction."
        if "finding_removed" in failed:
            hint += (" The scanner still matches the selected operation. Recheck the marked input "
                     "and its use together. Preserve valid behavior and do not suppress the rule.")
            if type(original_line) is int and original_line > 0:
                target = (f"lines {original_line} through {end_line}"
                          if type(end_line) is int and end_line > original_line else f"line {original_line}")
                hint += (f" Start at original {target}. Trace every branch reaching that operation. "
                         "Use the checked value at the operation itself, including alternate paths. "
                         "Copy searches from the original source. Defer if the required context is absent.")
        if "source_contract" in failed:
            hint += " Preserve return values, types, and existing error handling."
        return hint
    return {
        "placeholder": "Leave masked values untouched. Return complete code without placeholders.",
        "dependency": "Use existing imports only. Do not add a new library.",
        "parse": ("Return one complete JSON object using an allowed patch format. For edits, keep search "
                  "and replace together as strings in each object. Omit replace_all and line prefixes."),
        "multi_file": "Use edits and one companion only if a displayed declaration permits it. Otherwise defer.",
        "incomplete_response": "Return a compact, complete JSON edit.",
        "apply": ("Copy a unique search string exactly from the original source. Remove display prefixes "
                  "and line numbers. Resolve every edit against the same original file."),
        "guardrails": "Keep the change minimal, within the affected method, and preserve behavior.",
        "defer": "Check for a safe single-file correction. Defer if more files are required.",
        "need_context": "Use the available repository evidence. Defer if the contract is still unclear.",
    }.get(entry["outcome"])


def order(models, language, base, external, cwe=""):
    if os.getenv("AI_FIX_ROUTING") != "1" or len(models) < 2:
        return models
    try:
        report = json.loads(Path(os.environ["AI_FIX_REVIEWED_REPORT"]).read_text(encoding="utf8"))
        if (report.get("mode") == "scripted" or report["approved"] is not True
                or report["provider"] != base or not report["suite"]
                or report["versions"] != telemetry.versions(external)):
            return models
        scores = report.get("issues", {}).get(language, {}).get(cwe)
        if scores is None:
            scores = report["languages"][language]
        scores = _scores(report, scores, models[0])
        first = scores[models[0]]
        n = first["n"]
        if (type(n) is not int or n < 30 or type(first["correct"]) is not int
                or not 0 <= first["correct"] <= n or not isinstance(report["approved_models"], list)):
            return models
        eligible = {}
        for name in models:
            if name not in report["approved_models"] or name not in scores:
                continue
            row = scores[name]
            correct, seconds = row["correct"], row["seconds_per_correct"]
            if (type(row["n"]) is int and row["n"] == n and type(correct) is int
                    and 0 < correct <= n and correct >= first["correct"]
                    and type(row["false_approvals"]) is int and row["false_approvals"] == 0
                    and type(seconds) in (int, float) and 0 < seconds <= deadline.WEB_REQUEST_LIMIT):
                eligible[name] = (-correct, seconds)
        if eligible and models[0] in report["approved_models"]:
            best = min(eligible, key=eligible.get)
            return [best] + [m for m in models if m != best]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return models
