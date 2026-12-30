"""Build focused hints from server-side evidence, never from model instructions."""
import re
from itertools import islice

from ..context.builder import _units
from ..verification import _matches, _normalize_newlines


def malformed(error):
    if error == "Invalid search, replacement or edit location":
        return ('Put search and replace together in the same object. Both must be JSON strings. '
                'Copy the shortest unique original text exactly, including indentation. '
                'Return {"edits":[{"search":"original","replace":"complete correction"}]} '
                'without identifiers, line prefixes or additional fields. Do not use replace_all. '
                'Use a separate unique search for each occurrence. Never split one edit across array items.')
    if error == "Invalid abstention":
        return ('The response mixed a patch and a defer action or used an unsupported action. '
                'Return {"edits":[{"search":"exact original text","replace":"corrected code"}]} '
                'without an action field, or exactly {"action":"defer","reason":"specific blocker"} if a safe repair is impossible.')
    return (error + '. Return exactly one JSON object with a nonempty edits array, e.g. '
            '{"edits":[{"search":"exact original text","replace":"corrected text"}]}. '
            'No prose or extra fields.')


def application_reason(error):
    if "not found" in error:
        return "target_not_found"
    if "multiple matches" in error or "overlapping" in error:
        return "conflict"
    return "no_change" if "no change" in error else "invalid_edit"


def application(error, edits, source, ref):
    message = "Your edit could not be applied: " + error
    match = re.match(r"edit (\d+):", error)
    if not match or ("unique" not in error and "not found" not in error):
        return message + ". Use disjoint searches in the original file."
    search = _normalize_newlines(edits[int(match[1])-1]["search"])
    source = _normalize_newlines(source)
    lines = source.split("\n")
    offsets = [0]
    for line in lines[:-1]:
        offsets.append(offsets[-1] + len(line) + 1)
    matches = _matches(source, lines, offsets, search, "")
    starts = list(dict.fromkeys(m[3] for m in islice(matches, 12)))
    return (f"{message}. Original start lines (sample): {starts}. Finding line: {ref.start_line}. "
            "Use the correct integer anchor and unique surrounding original lines.")


def verification(result, source, path, sanitizer, *, original_line=0, guidance=''):
    failures = "; ".join(f"{k}=fail ({result.details.get(k, '')})"
                         for k, v in result.checks.items() if v == "fail")
    reason = "Patch rejected by verification: " + failures
    if result.checks.get("finding_removed") == "fail" and original_line:
        reason += (f" Repair the original finding at line {original_line}. Do not repeat the rejected edit. "
                   "Check each branch reaching the affected statement and keep all existing checks. "
                   "The scanner locations above refer "
                   "to the rejected candidate. Follow the unsafe data flow and fix it at the affected operation "
                   "while preserving valid behavior. Return search text from the original source.")
        if guidance:
            reason += " Repair requirement: " + guidance
    missing = re.search(r"""(?:cannot find symbol.*?(?:method|class|variable)|missing symbol|unknown identifier|name|undefined)[:\s]+['"]?([A-Za-z_$][\w$]*)""",
                        failures, re.I | re.S)
    if missing:
        name = missing.group(1)
        declarations = [u for u in _units(source, path) if name in u.names]
        if declarations:
            lines = sanitizer.clean(source).split("\n")
            hint = "\n".join(f"{u.start} | {lines[u.start-1][:200]}" for u in declarations[:3])
            reason = "Relevant original declarations (read-only):\n" + hint + "\n" + reason
    return reason


def behavior_feedback(detail):
    """Keep repair instructions specific to the observed behavior risk."""
    guidance = []
    if "repository assertion" in detail:
        guidance.append("Respect the expected return value. Do not edit the tests or hard-code examples.")
    if any(term in detail for term in ("arithmetic", "operand order", "return calculation")):
        guidance.append("Keep the original return formula, operand order and units on valid inputs.")
    if any(term in detail for term in ("guard", "logical", "bound", "comparison", "condition")):
        guidance.append("Retain every existing rejection condition. Check equality and both adjacent values.")
    if any(term in detail for term in ("authorization", "decorator", "side effect", "assignment")):
        guidance.append("Preserve access checks, decorators and state changes in their original order.")
    if not guidance:
        guidance.append("Preserve existing calculations, valid boundary values and error paths.")
    return " ".join([detail, *guidance,
                     "Fix the finding with a different minimal edit against the original source."])


def project_failure(detail):
    # Only the worker's fixed outcome category may reach a provider.
    for label in ("Patch broke the module build", "Patch failed focused tests",
                  "Patch failed the project type check", "Patch failed a required regression test"):
        if detail == label or detail.startswith(label + " ("):
            return (label + ". The original passed. Preserve return values, types and error paths. "
                    "Correct the finding against the original source without changing tests.")
    return None


def transient(result):
    return any(status == "timeout" or
               (status == "error" and result.details.get(name) not in {
                   "Selected occurrence absent from baseline", "Cannot identify a unique baseline occurrence",
                   "Python parser unavailable"}) or
               (status == "skipped" and result.details.get(name) in {
                   "Patched scan unavailable", "Semgrep or selected rule unavailable"})
               for name, status in result.checks.items())


def blocked(result):
    """A scanner outage alongside a failed check cannot authorize regeneration."""
    return transient(result) or any(
        result.checks.get(name) == "skipped" and "unavailable" in detail.lower()
        for name, detail in result.details.items()
    )
