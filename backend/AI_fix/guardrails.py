"""Guardrails applied to a candidate patch before it is verified.

These are cheap, deterministic rules that reject obviously bad or risky
patches (huge rewrites, edits far away from the finding, newly introduced
dangerous constructs, new dependencies) so the expensive verification and
repair loop only runs on plausible candidates.

Pure code — no model calls.
"""
from __future__ import annotations

import ast
import difflib
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .verification import FindingRef, _new_ts_parser

# Defaults (overridable via limits dict / config)
MAX_CHANGED_LINES = 40
MAX_LOCALITY_DISTANCE = 30     # lines away from the flagged region
MAX_SHRINK_RATIO = 0.5         # patched file must keep >= 50% of its size

# Dangerous constructs that must not appear newly in an added line.
_DANGEROUS_PATTERNS: List[Tuple[str, str]] = [
    ("eval()", r"\beval\s*\("),
    ("exec()", r"\bexec\s*\("),
    ("os.system()", r"\bos\.system\s*\("),
    ("subprocess call", r"\bsubprocess\.(run|call|Popen|check_output|check_call)\s*\("),
    ("shell=True", r"shell\s*=\s*True"),
    ("pickle load", r"\bpickle\.loads?\s*\("),
    ("unsafe yaml.load", r"\byaml\.load\s*\("),
]

_APPROVED = {
    ".py": {"math", "pathlib", "json", "re", "typing", "html", "urllib.parse", "datetime", "collections"},
    ".java": {"java.nio.file.Path", "java.nio.file.Paths", "java.nio.file.Files",
              "java.io.File", "java.io.IOException", "java.io.FileNotFoundException",
              "java.io.ObjectInputFilter", "java.io.ObjectStreamClass",
              "java.net.URI", "java.util.Base64",
              "java.sql.PreparedStatement", "java.util.List", "java.util.Objects", "java.util.Map"},
    ".go": {"time", "strings", "net/url"},
}
_JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
for _ext in _JS:
    _APPROVED[_ext] = {"node:path", "node:url", "node:util"}


@dataclass
class GuardrailResult:
    ok: bool
    problems: List[str] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)
    requires_review: bool = False


def _changed_hunks(original: str, patched: str) -> List[Tuple[int, int, int, int]]:
    """Return SequenceMatcher opcodes that represent real changes."""
    a = original.split("\n")
    b = patched.split("\n")
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    return [op for op in sm.get_opcodes() if op[0] != "equal"]


def _imports(text, ext):
    """Collect exact module names and standalone top-level import lines."""
    modules, standalone = set(), set()
    lines = text.split("\n")
    if ext == ".py":
        try:
            root = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            return modules, standalone  # Syntax is checked separately.
        for node in ast.walk(root):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules.add("." * node.level + (node.module or ""))
            elif isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name) and node.func.id in {"__import__", "import_module"}
                or isinstance(node.func, ast.Attribute) and node.func.attr == "import_module"
            ):
                arg = node.args[0] if node.args else None
                modules.add(arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else "?")
            else:
                continue
            if node in root.body and not node.col_offset and node.lineno == node.end_lineno:
                if len(lines[node.lineno-1].rstrip().encode()) == node.end_col_offset:
                    standalone.add(node.lineno)
    elif ext in _JS or ext == ".java":
        parser = _new_ts_parser(ext)
        if parser is None:
            # Without structural evidence never approve a distant import.
            modules.update(re.findall(r"(?m)^.*\b(?:import|require|export)\b.*$", text))
            return modules, standalone
        tree = parser.parse(text.encode())
        pending = [tree.root_node]
        while pending:
            node = pending.pop()
            pending.extend(node.named_children)
            if node.type == "import_declaration" and ext == ".java":
                name = re.sub(r"^import\s+|;$", "", node.text.decode())
                modules.add(name)
            elif node.type in ("import_statement", "export_statement"):
                source = node.child_by_field_name("source")
                if source is None:
                    continue
                modules.add(source.text.decode()[1:-1])
                if node.type == "export_statement":
                    continue
            elif node.type == "call_expression":
                fn = node.child_by_field_name("function")
                args = node.child_by_field_name("arguments")
                if fn and fn.text in (b"require", b"import") and args:
                    arg = args.named_children[0] if args.named_children else None
                    modules.add(arg.text.decode()[1:-1] if arg and arg.type == "string" else "?")
                continue
            else:
                continue
            row = node.start_point[0]
            if (not tree.root_node.has_error and node.parent == tree.root_node
                    and lines[row].strip() == node.text.decode()):
                standalone.add(row+1)
    elif ext == ".go":
        for block in re.findall(r'(?m)^\s*import\s+(\([^)]*\)|[^\n]+)', text):
            modules.update(re.findall(r'["`]([^"`]+)["`]', block))
    else:
        modules.update(re.findall(r"""(?m)^\s*(?:import|from|require(?:_relative)?)\s+['"]?([\w./@-]+)""", text))
    return modules, standalone


def _same_method(original, patched, path, ref, changes):
    from .context.builder import _units

    methods = [u for u in _units(original, path) if u.kind == "method"]
    before = [u for u in methods if u.start <= ref.start_line <= (ref.end_line or ref.start_line) <= u.end]
    if len(before) != 1:
        return False
    target = before[0]
    if sum((u.owner, u.names) == (target.owner, target.names) for u in methods) != 1:
        return False
    after = [u for u in _units(patched, path) if u.kind == "method"
             and (u.owner, u.names) == (target.owner, target.names)]
    if len(after) != 1:
        return False
    return all(target.start <= a+1 and b <= target.end and
               after[0].start <= c+1 and d <= after[0].end for _, a, b, c, d in changes)


def validate_patch(original: str, patched: str, file_path: str,
                   finding, limits: Optional[Dict] = None, *, allow_same_method=False) -> GuardrailResult:
    """Apply all guardrails. ``ok`` is True only when there are no problems."""
    limits = limits or {}
    max_changed = int(limits.get("max_changed_lines", MAX_CHANGED_LINES))
    max_locality = int(limits.get("max_locality_distance", MAX_LOCALITY_DISTANCE))
    max_shrink = float(limits.get("max_shrink_ratio", MAX_SHRINK_RATIO))

    ref = FindingRef.coerce(finding)
    problems: List[str] = []

    # Guardrails must be EOL-agnostic: Windows working copies use CRLF while the
    # model emits LF. Without normalising here every line would look changed.
    original = original.replace("\r\n", "\n").replace("\r", "\n")
    patched = patched.replace("\r\n", "\n").replace("\r", "\n")

    original_lines = original.split("\n")
    patched_lines = patched.split("\n")
    hunks = _changed_hunks(original, patched)

    added = sum(max(0, op[4] - op[3]) for op in hunks)
    removed = sum(max(0, op[2] - op[1]) for op in hunks)
    changed_lines = added + removed

    stats = {"added_lines": added, "removed_lines": removed, "changed_lines": changed_lines}

    if changed_lines == 0:
        problems.append("patch makes no changes")
    if changed_lines > max_changed:
        problems.append(f"patch changes {changed_lines} lines (limit {max_changed})")
    if removed > 0 and added == 0:
        problems.append("patch only deletes code")
    if len(original) > 0 and len(patched) < len(original) * max_shrink:
        problems.append(
            f"patch removes too much of the file "
            f"({len(patched)} vs {len(original)} chars)"
        )

    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".java" and re.search(r"xss|tainted-html", ref.rule_id or "", re.I):
        # Dropping markup around a reflected value or unwrapping it does not encode it.
        for _, a, b, c, d in hunks:
            old = "\n".join(original_lines[a:b])
            new = "\n".join(patched_lines[c:d])
            if not re.search(r"\.output\s*\([^;]*<\w", old):
                continue
            raw = re.findall(r"\.output\s*\(\s*([\w$]+)(?:\s*\.\s*get\s*\(\s*\))?\s*\)", new)
            if any(re.search(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])", old) for name in raw):
                problems.append("Preserve trusted markup and encode the original value for HTML text. "
                                "Bare output and get() are not HTML encoders.")
                break
    before, _ = _imports(original, ext)
    after, standalone = _imports(patched, ext)
    new_modules = after - (before - {"?"}) - _APPROVED.get(ext, set())
    if new_modules:
        problems.append("patch adds new imports requiring developer review")

    # Only isolated, parsed import insertions may sit outside the target window.
    def import_only(op):
        if op[0] != "insert" or new_modules:
            return False
        inserted = {i+1 for i in range(op[3], op[4]) if patched_lines[i].strip()}
        return bool(inserted) and inserted <= standalone

    changes = [op for op in hunks if not import_only(op)]
    if hunks and not changes:
        problems.append("patch only adds imports")
    if ref.start_line:
        end = ref.end_line or ref.start_line
        distance = max((max(ref.start_line - (a+1), max(a+1, b, a+d-c) - end)
                        for _, a, b, c, d in changes), default=0)
        if distance > max_locality and not (
            allow_same_method and "max_locality_distance" not in limits
            and _same_method(original, patched, file_path, ref, changes)
        ):
            problems.append("change outside the flagged region")
    else:
        distance = 0
    if (not problems and (distance > MAX_LOCALITY_DISTANCE or changed_lines > MAX_CHANGED_LINES)
            and not _same_method(original, patched, file_path, ref, changes)):
        problems.append("expanded limits require changes within the same verified method")

    # New dangerous constructs.
    original_joined = "\n".join(original_lines)
    for op in hunks:
        for line in patched_lines[op[3]:op[4]]:
            for label, pattern in _DANGEROUS_PATTERNS:
                if re.search(pattern, line) and not re.search(pattern, original_joined):
                    problems.append(f"patch introduces {label}")
                    break

    return GuardrailResult(ok=not problems, problems=problems, stats=stats,
                           requires_review=bool(new_modules))


def make_diff(original: str, patched: str, file_path: str) -> str:
    """Produce a unified diff for display."""
    # Keep actual content EOLs. Unified headers and missing-newline markers use LF.
    output = []
    for line in difflib.unified_diff(original.splitlines(True), patched.splitlines(True),
                                     fromfile=f"a/{file_path}", tofile=f"b/{file_path}"):
        output.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(output)
