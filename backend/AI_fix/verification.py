"""Deterministic verification for AI-generated security patches.

This module contains **no model calls**. It decides whether a candidate patch
is acceptable by running cheap, local checks, in order:

  1. syntax           - the patched file still parses (ast / tree-sitter)
  2. finding_removed  - the selected occurrence was removed
  3. no_new_findings  - the patch did not introduce findings of its own

Only completed mandatory passes authorize a verified fix.
"""
from __future__ import annotations

import ast
import json
import logging
import os
import re
import subprocess
import tomllib
from threading import Lock
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import deadline, telemetry, finding_identity, semgrep_evidence
from .java_syntax import java_parser
from .verification_policy import Check, PASS, FAIL, ERROR, TIMEOUT, SKIPPED, NOT_APPLICABLE, complete

logger = logging.getLogger(__name__)



# ============================================================================
# Language detection
# ============================================================================

_EXT_LANG = {
    ".java": "java",
    ".html": "html",
    ".htm": "html",
    ".properties": "properties",
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
}


def detect_language(file_path: str) -> str:
    """Map a file path to a coarse language name used by the scanners."""
    _, ext = os.path.splitext((file_path or "").lower())
    return _EXT_LANG.get(ext, "")


# ============================================================================
# Data types
# ============================================================================

@dataclass
class FindingRef:
    """The minimal description of a finding needed to verify a patch."""
    scanner: str = ""
    rule_id: str = ""
    file_path: str = ""
    start_line: int = 0
    end_line: int = 0

    @classmethod
    def coerce(cls, value) -> "FindingRef":
        """Accept a FindingRef, a dict, or a pydantic model."""
        if isinstance(value, FindingRef):
            return value
        if isinstance(value, dict):
            loc = value.get("location") or {}
            return cls(
                scanner=value.get("scanner") or value.get("scanner_name") or "",
                rule_id=value.get("rule_id") or "",
                file_path=value.get("file_path") or loc.get("file") or "",
                start_line=int(value.get("start_line") or loc.get("start_line") or 0),
                end_line=int(value.get("end_line") or loc.get("end_line") or 0),
            )
        # pydantic model / object with attributes
        scanner = getattr(value, "scanner", None) or getattr(value, "scanner_name", "") or ""
        rule_id = getattr(value, "rule_id", "") or ""
        loc = getattr(value, "location", None)
        file_path = getattr(value, "file_path", "") or (getattr(loc, "file", "") if loc else "")
        start_line = int(getattr(value, "start_line", 0) or (getattr(loc, "start_line", 0) if loc else 0) or 0)
        end_line = int(getattr(value, "end_line", 0) or (getattr(loc, "end_line", 0) if loc else 0) or 0)
        return cls(scanner=scanner, rule_id=rule_id, file_path=file_path,
                   start_line=start_line, end_line=end_line)


@dataclass
class VerifyResult:
    ok: bool
    checks: Dict[str, str] = field(default_factory=dict)     # name -> status
    details: Dict[str, str] = field(default_factory=dict)    # name -> human detail
    error: Optional[str] = None
    patched_text: Optional[str] = None

    def to_check_dict(self) -> Dict[str, object]:
        return {
            "ok": self.ok,
            "checks": self.checks,
            "details": self.details,
            "error": self.error,
        }


# ============================================================================
# 1. Syntax
# ============================================================================

def _new_ts_parser(ext: str):
    """Build a tree-sitter parser for a concrete file extension."""
    try:
        from tree_sitter import Language, Parser
    except Exception:
        return None

    try:
        if ext == ".java":
            return java_parser()
        if ext in (".js", ".jsx", ".mjs", ".cjs"):
            import tree_sitter_javascript as m
            capsule = m.language()
        elif ext in (".html", ".htm"):
            import tree_sitter_html as m
            capsule = m.language()
        elif ext == ".tsx":
            import tree_sitter_typescript as m
            capsule = m.language_tsx()
        elif ext == ".ts":
            import tree_sitter_typescript as m
            capsule = m.language_typescript()
        else:
            return None
    except Exception:
        return None

    try:
        language = Language(capsule)
        return Parser(language)
    except Exception:
        try:
            parser = Parser()
            parser.language = language
            return parser
        except Exception:
            return None


def _first_error_node(node):
    if node.type == "ERROR" or getattr(node, "is_missing", False):
        return node
    for child in node.children:
        if getattr(child, "has_error", False) or getattr(child, "is_missing", False):
            found = _first_error_node(child)
            if found is not None:
                return found
    return None


def check_syntax(content: str, file_path: str) -> Check:
    """Ensure the patched file still parses."""
    ext = os.path.splitext((file_path or "").lower())[1]

    if ext in (".json", ".toml"):
        try:
            (json.loads if ext == ".json" else tomllib.loads)(content)
            return Check("syntax", PASS, f"{ext} parsed OK")
        except (ValueError, RecursionError):
            return Check("syntax", FAIL, "Malformed configuration")
    if ext == ".properties" or os.path.basename(file_path or "") == "requirements.txt":
        properties = ext == ".properties"
        pattern = r"[^:=\s]+\s*[:=].*" if properties else r"[\w.-]+==\d+(?:\.\d+)*"
        for line in content.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not re.fullmatch(pattern, line.strip()) or line.endswith("\\"):
                return Check("syntax", SKIPPED, "File uses syntax outside the supported literal format")
        return Check("syntax", PASS, "Simple literal entries checked")

    if ext in (".py", ".pyw"):
        try:
            # Compilation catches illegal control flow that ast.parse alone accepts.
            # The resulting code object is never executed.
            compile(content, "<candidate>", "exec", dont_inherit=True)
            return Check("syntax", PASS, "Python compiled without execution")
        except SyntaxError as e:
            return Check("syntax", FAIL, f"SyntaxError line {e.lineno}")
        except Exception as e:  # pragma: no cover - defensive
            return Check("syntax", ERROR, "Python parser unavailable")

    if ext in (".html", ".htm", ".java", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"):
        parser = _new_ts_parser(ext)
        if parser is None:
            return Check("syntax", SKIPPED, "no tree-sitter grammar available")
        try:
            tree = parser.parse(content.encode("utf-8", errors="replace"))
            if tree.root_node.has_error:
                node = _first_error_node(tree.root_node)
                line = (node.start_point[0] + 1) if node is not None else "?"
                return Check("syntax", FAIL, f"parse error near line {line}")
            return Check("syntax", PASS, f"{ext} parsed OK")
        except Exception as e:  # pragma: no cover - defensive
            return Check("syntax", ERROR, "Parser failed")

    return Check("syntax", NOT_APPLICABLE, "No syntax adapter for this language")


# ============================================================================
# 2. In-memory custom-rule scanning (offline, always available)
# ============================================================================

_CUSTOM_RULES: Optional[List[Dict]] = None


def _custom_rules() -> List[Dict]:
    global _CUSTOM_RULES
    if _CUSTOM_RULES is None:
        try:
            from backend.scanning_repos.scanner_custom import CustomRuleScanner
            _CUSTOM_RULES = CustomRuleScanner("").rules
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("custom rules unavailable: %s", e)
            _CUSTOM_RULES = []
    return _CUSTOM_RULES


def scan_custom(content: str, file_path: str) -> List[Dict]:
    """Run the offline custom rules against in-memory content."""
    lang = detect_language(file_path)
    if not lang:
        return []
    lines = content.split("\n")
    findings: List[Dict] = []
    for rule in _custom_rules():
        if lang not in rule.get("languages", []):
            continue
        pattern = re.compile(rule["pattern"], re.IGNORECASE)
        for line_no, line in enumerate(lines, 1):
            for match in pattern.finditer(line):
                findings.append({
                    "rule_id": rule["id"],
                    "line": line_no,
                    "column": match.start() + 1,
                    "severity": rule.get("severity", ""),
                    "message": rule.get("message", ""),
                })
    return findings


def _is_custom_scanner(scanner: str) -> bool:
    return (scanner or "").strip().lower() in ("customrules", "custom", "custom_rules")


# ============================================================================
# 3. Best-effort semgrep re-scan
# ============================================================================

_SEMGREP_AVAILABLE: Optional[bool] = None


def _semgrep_available() -> bool:
    """Is the semgrep executable present? Probed once per process.

    A version subprocess adds several seconds before the real verification
    scan starts. The scan itself remains the source of truth if the executable
    is present but unusable.
    """
    global _SEMGREP_AVAILABLE
    if _SEMGREP_AVAILABLE is None:
        from backend.scanning_repos.semgrep_cli import semgrep_executable
        _SEMGREP_AVAILABLE = semgrep_executable() is not None
    return _SEMGREP_AVAILABLE


# Verification only asks "does THIS rule still fire?". Never fall back to a
# language master here: that turns a targeted verification into another full
# scan and can trigger registry/network rule loading.
_RULE_LOCKS = tuple(Lock() for _ in range(32))


def _single_rule_yaml(rule_id: str, file_path: str) -> Optional[str]:
    """Return a Semgrep config containing only ``rule_id``.

    The rule is extracted once from the local master and cached as YAML. A
    missing rule is intentionally returned as ``None``; callers must skip the
    Semgrep gate rather than run the language master as a fallback.
    """
    key = (rule_id, detect_language(file_path))
    # Original and patched scans need the same rule. Parse the large master
    # once on a cold hit without serializing the actual scanner processes.
    lock = _RULE_LOCKS[hash(key) % len(_RULE_LOCKS)]
    if not lock.acquire(timeout=deadline.remaining(45)):
        raise deadline.Expired()
    try:
        deadline.remaining()
        return _load_rule_yaml(rule_id, file_path)
    finally:
        lock.release()


@lru_cache(maxsize=1)
def _master_rules(master, mtime_ns, size):
    """Keep only the most recent local scanner catalog, never project code."""
    import yaml
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    doc = yaml.load(master.read_text(encoding="utf-8", errors="replace"), Loader=loader)
    return (doc or {}).get("rules") or []


@lru_cache(maxsize=256)
def _rule_text(master, mtime_ns, size, rule_id):
    import yaml
    for rule in _master_rules(master, mtime_ns, size):
        if isinstance(rule, dict) and rule.get("id") == rule_id:
            return yaml.safe_dump({"rules": [rule]}, sort_keys=False, allow_unicode=True, width=1000)


def _load_rule_yaml(rule_id, file_path):
    text: Optional[str] = None
    try:
        from backend.scanning_repos.scanner_semgrep import (
            LANGUAGE_RULES, UNIVERSAL_RULES, _detect_languages_from_paths,
        )
        languages = _detect_languages_from_paths({file_path or ""})
        masters = [LANGUAGE_RULES.get(lang) for lang in languages]
        for master in [*masters, UNIVERSAL_RULES]:
            if not master or not master.exists():
                continue
            stat = master.stat()
            text = _rule_text(master, stat.st_mtime_ns, stat.st_size, rule_id)
            if text:
                break
    except Exception as e:  # pragma: no cover - defensive
        logger.debug("Single-rule extraction failed (%s)", type(e).__name__)
        raise

    return text


def semgrep_findings(content: str, file_path: str, repo_path: Optional[str] = None,
                     rule_id: Optional[str] = None) -> Optional[List[Dict]]:
    """None means unavailable. Execution and evidence errors propagate to the gate."""
    if not rule_id or not _semgrep_available():
        return None
    config = _single_rule_yaml(rule_id, file_path)
    if not config:
        return None
    return semgrep_evidence.run_scan(content, file_path, rule_id, config)


# The first semgrep_findings() call in a process costs ~13s more than the ones
# after it: scanner + scanning-config imports, language detection, temp-file
# plumbing and the first subprocess. A throwaway scan at startup keeps that
# one-off cost out of the first user-facing AI fix.
_WARM_RULE_ID = (
    "java.lang.security.audit.active-debug-code-printstacktrace"
    ".active-debug-code-printstacktrace"
)


def warm_scan_path() -> None:
    """Prime the single-file re-scan path with one throwaway scan.

    Skipped when the sample rule is not present locally, so we never trigger a
    registry/network config fetch at startup.
    """
    try:
        if _single_rule_yaml(_WARM_RULE_ID, "Warmup.java"):
            semgrep_findings("class Warmup {}\n", "Warmup.java",
                             rule_id=_WARM_RULE_ID)
    except Exception as e:  # pragma: no cover - never block startup
        logger.debug("Semgrep warm-up skipped (%s)", type(e).__name__)


# ============================================================================
# Individual checks
# ============================================================================

def _compare(original, patched, path, before, after, selected=None, *, unmatched_lines=None):
    language = detect_language(path)
    parser = None if language == "python" else _new_ts_parser(os.path.splitext(path)[1].lower())
    return finding_identity.compare(original, patched, path, language, parser, before, after, selected,
                                    unmatched_lines=unmatched_lines)


_candidate_scans = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai-candidate-scan")


def check_finding_removed(patched, file_path, finding, allow_external_scanner=True, *, original=None, baseline=None):
    name = "finding_removed"
    rule = finding.rule_id
    if not rule or original is None:
        return Check(name, SKIPPED, "Missing rule or baseline")
    if _is_custom_scanner(finding.scanner):
        if not any(r["id"] == rule and detect_language(file_path) in r["languages"]
                   for r in _custom_rules()):
            return Check(name, SKIPPED, "Selected custom rule unavailable")

        def run(text):
            return [h for h in scan_custom(text, file_path) if h["rule_id"] == rule]
    elif finding.scanner.strip().lower() == "semgrep":
        if not allow_external_scanner:
            return Check(name, SKIPPED, "External Semgrep verification disabled")

        def run(text):
            return semgrep_findings(text, file_path, rule_id=rule)
    else:
        return Check(name, NOT_APPLICABLE, "No verification adapter for this scanner")

    key = (file_path, rule, finding.scanner, original)
    before = baseline.get(key) if baseline is not None else None
    budget = deadline.current()
    concurrent = (before is None and budget and budget.background
                  and finding.scanner.strip().lower() == "semgrep")
    pending = None
    if concurrent:
        # Separate temporary roots preserve identical scanner paths. A dedicated
        # pool avoids waiting on another task in the verification worker pool.
        from contextvars import copy_context
        def candidate_scan():
            deadline.remaining()
            return run(patched)
        pending = _candidate_scans.submit(copy_context().run, candidate_scan)
    if before is None:
        try:
            with semgrep_evidence.original_scan():
                before = run(original)
        finally:
            if not before and pending is not None:
                pending.cancel()
        if before and baseline is not None:
            baseline[key] = before
    if before is None:
        return Check(name, SKIPPED, "Semgrep or selected rule unavailable")
    if not before:
        return Check(name, ERROR, "Selected occurrence absent from baseline")
    deadline.remaining()
    after = pending.result(timeout=deadline.remaining()) if pending is not None else run(patched)
    if after is None:
        return Check(name, SKIPPED, "Patched scan unavailable")
    unmatched_lines = []
    removed = _compare(original, patched, file_path, before, after, finding, unmatched_lines=unmatched_lines)
    if removed is None:
        return Check(name, ERROR, "Cannot identify a unique baseline occurrence")
    if not removed:
        lines = ", ".join(map(str, unmatched_lines))
        return Check(name, FAIL, f"Selected rule still matches at candidate line(s) {lines}.")
    return Check(name, PASS, f"Selected occurrence removed. Rule matches {len(before)} before, {len(after)} after.")


def check_no_new_findings(original, patched, file_path, finding):
    name = "no_new_findings"
    if not any(detect_language(file_path) in r["languages"] for r in _custom_rules()):
        return Check(name, SKIPPED, "No applicable custom rules loaded")
    before = scan_custom(original, file_path)
    after = scan_custom(patched, file_path)
    if not _compare(original, patched, file_path, before, after):
        return Check(name, FAIL, "New or relocated custom-rule occurrence")
    return Check(name, PASS, "No new custom-rule occurrences")


def _guard(name, function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except (TimeoutError, subprocess.TimeoutExpired):
        return Check(name, TIMEOUT, "Check timed out")
    except Exception:
        return Check(name, ERROR, "Check failed or evidence was incomplete")


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def _common_indent(lines: List[str]) -> str:
    """Longest leading-whitespace prefix shared by every non-blank line."""
    indents = [_indent_of(ln) for ln in lines if ln.strip()]
    if not indents:
        return ""
    prefix = indents[0]
    for ind in indents[1:]:
        while prefix and not ind.startswith(prefix):
            prefix = prefix[:-1]
    return prefix


def _reindent(replace_lines: List[str], model_indent: str, file_indent: str) -> List[str]:
    """Shift a model's replacement block onto the file's own indentation."""
    out = []
    for ln in replace_lines:
        if not ln.strip():
            out.append("")
        elif ln.startswith(model_indent):
            out.append(file_indent + ln[len(model_indent):])
        else:
            out.append(file_indent + ln.lstrip())
    return out


def _matches(text, lines, offsets, search, replacement):
    """Yield original offsets, replacement, and inclusive source lines."""
    from bisect import bisect_right

    pos = text.find(search)
    if pos >= 0:
        while pos >= 0:
            end = pos + len(search)
            yield pos, end, replacement, bisect_right(offsets, pos), bisect_right(offsets, end - 1)
            pos = text.find(search, pos + 1)
        return

    wanted = search.removesuffix("\n").split("\n")
    n = len(wanted)
    for trim in (str.rstrip, str.strip):
        targets = list(map(trim, wanted))
        found = False
        for i in range(len(lines) - n + 1):
            if trim(lines[i]) != targets[0] or list(map(trim, lines[i:i+n])) != targets:
                continue
            found = True
            new = replacement.removesuffix("\n").split("\n") if replacement else []
            if trim is str.strip:
                new = _reindent(new, _common_indent(new), _common_indent(lines[i:i+n]))
            end = offsets[i+n-1] + len(lines[i+n-1])
            if not new and end < len(text):
                end += 1
            yield offsets[i], end, "\n".join(new), i+1, i+n
        if found:
            return


def apply_edits(original: str, edits: List[Dict], file_path: str = "") -> Tuple[Optional[str], Optional[str]]:
    """Resolve all edits against one snapshot. Apply only disjoint, unique matches."""
    from .context.builder import _units
    from .prompts.schemas import normalize

    if not isinstance(edits, list) or not edits:
        return None, "no edits provided"
    text = _normalize_newlines(original)
    lines = text.split("\n")
    offsets = [0]
    for line in lines[:-1]:
        offsets.append(offsets[-1] + len(line) + 1)
    methods = None
    changes = []
    for i, item in enumerate(edits, 1):
        edit = normalize(item)
        if not edit:
            return None, f"edit {i}: invalid 'search' or 'replace' or location"
        method = edit.get("method")
        if method and methods is None:
            methods = [u for u in _units(text, file_path) if u.kind == "method"]
        match = None
        for a, b, new, first, last in _matches(text, lines, offsets, _normalize_newlines(edit["search"]),
                                              _normalize_newlines(edit["replace"])):
            if edit.get("anchor", first) != first:
                continue
            if method and not any(method in u.names and u.start <= first <= last <= u.end for u in methods):
                continue
            if match:
                return None, f"edit {i}: multiple matches for 'search' — must be unique"
            match = a, b, new
        if not match:
            return None, f"edit {i}: 'search' text not found at requested location"
        changes.append(match)

    cursor = 0
    parts = []
    for a, b, new in sorted(changes):
        if a < cursor:
            return None, "overlapping edits"
        parts.extend((text[cursor:a], new))
        cursor = b
    patched = "".join(parts) + text[cursor:]
    if patched == text:
        return None, "edits produced no change"
    return patched, None


# ============================================================================
# Orchestration
# ============================================================================

def verify_patch(
    original: str,
    patched: str,
    file_path: str,
    finding,
    repo_path: Optional[str] = None,
    allow_external_scanner: bool = True,
    baseline: Optional[dict] = None,
    enforce_contract: bool = False,
) -> VerifyResult:
    """Run verification gates against an already-applied patch.

    Syntax and the optional function contract gate run first. The custom-rule
    and targeted Semgrep gates are independent and run concurrently. This
    preserves the cheap-first behavior while avoiding unnecessary wall-clock
    time when both checks are enabled. ``allow_external_scanner=False`` is
    used by the database-backed AI-fix path: the persisted finding remains the
    source of truth and no Semgrep subprocess is launched for a one-file patch.
    """
    ref = FindingRef.coerce(finding)
    if not ref.file_path:
        ref.file_path = file_path

    syntax = telemetry.timed("syntax", _guard, "syntax", deadline.bounded, check_syntax, patched, file_path)
    checks = [syntax]
    if syntax.ok and enforce_contract:
        from .validation import contracts
        contract = _guard("source_contract", deadline.bounded, contracts.check,
                          original, patched, file_path, ref.start_line)
        if contract is not None:
            checks.append(contract)
    if syntax.ok and not any(c.status == FAIL for c in checks):
        # The two rescans do not share mutable state. Run them together after
        # syntax has passed; a failed cheap gate can therefore never launch
        # the expensive Semgrep subprocess.
        tasks = {
            "finding_removed": lambda: check_finding_removed(
                patched, file_path, ref, allow_external_scanner, original=original,
                **({"baseline": baseline} if baseline is not None else {}),
            ),
            "no_new_findings": lambda: check_no_new_findings(original, patched, file_path, ref),
        }
        with telemetry.stage("security"):
            if deadline.current():
                futures = {name: deadline.submit(_guard, name, fn) for name, fn in tasks.items()}
                try:
                    wait(list(futures.values()), timeout=deadline.remaining())
                except deadline.Expired:
                    pass
                for name, future in futures.items():
                    if future.done():
                        checks.append(_guard(name, future.result))
                    else:
                        future.cancel()
                        checks.append(Check(name, TIMEOUT, "Verification budget exhausted"))
            else:
                with ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai-verify") as pool:
                    futures = [pool.submit(_guard, name, fn) for name, fn in tasks.items()]
                    checks.extend(future.result() for future in futures)

    statuses = {c.name: c.status for c in checks}
    details = {c.name: c.detail for c in checks}
    ok = complete(statuses) and statuses.get("source_contract", PASS) == PASS
    error = None
    if not ok:
        first = next(c for c in checks if not c.ok)
        error = f"{first.name}: {first.detail}"

    return VerifyResult(ok=ok, checks=statuses, details=details,
                        error=error, patched_text=patched)
