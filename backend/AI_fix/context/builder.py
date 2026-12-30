"""Select a single editable region and a bounded set of read-only references."""
import ast
import os
from itertools import islice
from hashlib import sha256
from dataclasses import replace

from .. import deadline, privacy
from ..verification import detect_language
from . import budget, java_adapter, project, python_adapter, tree_adapter
from .models import CodeContext

MAX_READS = 2


def _units(text, path):
    try:
        if detect_language(path) == "python":
            return python_adapter.declarations(text, path)
        return tree_adapter.declarations(text, path)
    except (SyntaxError, ValueError, RecursionError, ImportError, RuntimeError):
        return []


def _legacy(text, language, start, end, count):
    if language == "python":
        try:
            nodes = [n for n in ast.walk(ast.parse(text))
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                     and n.lineno <= start <= n.end_lineno]
            if nodes:
                node = min(nodes, key=lambda n: n.end_lineno - n.lineno)
                return max(1, node.lineno - 5), min(count, node.end_lineno + 5)
        except (SyntaxError, ValueError, RecursionError):
            pass
    return max(1, start - 40), min(count, end + 40)


def _dependencies(units, target):
    selected = {target}
    refs = set(target.refs)
    for unit in units:
        if target.owner and unit.kind == "class" and unit.owner == target.owner:
            selected.add(unit)
            refs.update(unit.refs)
    # Resolve direct helpers, then the fields and imports their signatures use.
    for depth in range(3):
        needed = [u for u in units if u not in selected and u.names & refs
                  and u.owner in ("", target.owner) and u.kind in {"method", "field", "import"}
                  and (not depth or u.kind != "method")]
        if not needed:
            break
        for unit in needed:
            selected.add(unit)
            refs.update(unit.refs)
    return sorted(selected, key=lambda u: u.start), refs


def _related(path, units, selected, lines):
    requests = {}
    members = {pair for u in selected for pair in u.members}
    for unit in selected:
        if unit.remote and unit.remote != path:
            symbols = ({attr for name, attr in members if name in unit.names}
                       if unit.symbol == "*" else {unit.symbol})
            if symbols:
                requests.setdefault(unit.remote, set()).update(symbols)
        if path.endswith(".java") and unit.kind in {"field", "method"}:
            for source, key in java_adapter.properties("\n".join(lines[unit.start-1:unit.end]), path):
                requests.setdefault(source, set()).add(key)
    if path.endswith(".java"):
        for source, symbol in java_adapter.sibling_types(units, selected, path, lines):
            requests.setdefault(source, set()).add(symbol)
    return requests


def _reference_lines(text, path, symbols, refs, index=None):
    if path.endswith(".properties"):
        for number, line in enumerate(text.split("\n"), 1):
            key, sep, value = line.partition("=")
            if sep and key.strip() in symbols and not value.endswith("\\"):
                yield number
        return
    include, exclude = set(), set()
    units = index.units(path, text, _units) if index else _units(text, path)
    if "default" in symbols:
        symbols = symbols.union(*(u.names for u in units if u.default_export))
    wanted_units = {
        unit for unit in units if unit.kind not in {"statement", "import"} and (
            (unit.names & symbols and (not unit.owner or unit.kind == "class" or path.endswith(".java")))
            or (unit.owner in symbols and unit.names & refs)
            or (unit.default_export and "default" in symbols)
        )
    }
    # Follow at most two short, unambiguous helpers at one extra call depth.
    calls = {(u.owner, name) for u in wanted_units for name, _ in u.calls}
    definitions = {}
    for unit in units:
        if unit.kind == "method":
            for name in unit.names:
                if (unit.owner, name) in calls:
                    definitions.setdefault((unit.owner, name), []).append(unit)
    short = (matches[0] for matches in definitions.values()
             if len(matches) == 1 and matches[0].end - matches[0].start < 24)
    wanted_units.update(islice(short, 2))
    # Keep constants and imports required by the helper without recursively
    # following more files or including unrelated methods.
    required = {(owner, name) for u in wanted_units for name in u.refs for owner in ("", u.owner)}
    for unit in units:
        wanted = unit in wanted_units or (unit.kind in {"field", "import"}
                  and any((unit.owner, name) in required for name in unit.names))
        (include if wanted else exclude).update(range(unit.start, unit.end + 1))
    # Omit shared lines when an unrelated declaration occupies the same line.
    yield from include - exclude


def build_context(full_code, file_path, finding, include_full_file_chars=12000, *,
                  sanitizer=None, read_related=None, include_imports=False, cwe="", index=None):
    sanitizer = sanitizer or privacy.Sanitizer()
    with privacy.protect():
        safe = sanitizer.clean(full_code).split("\n")
    lines = full_code.split("\n")
    language = detect_language(file_path) or "unknown"
    start = finding.start_line or 1
    end = max(start, finding.end_line or start)
    if not 1 <= start <= end <= len(lines):
        raise budget.ContextTooLarge()
    legacy = os.getenv(f"AI_FIX_CONTEXT_{language.upper()}", "").lower() == "legacy"
    units = []
    if not legacy and language != "unknown":
        units = index.units(file_path, full_code, _units) if index else _units(full_code, file_path)
    target = min((u for u in units if u.start <= start and end <= u.end),
                 key=lambda u: (u.end - u.start, u.kind != "method"), default=None)
    requests = {}
    manifests = {}
    refs = set()
    extras = set()
    if target:
        first, last = target.start, target.end
        selected, refs = _dependencies(units, target)
        for unit in selected:
            if unit != target:
                extras.update(range(unit.start, unit.end + 1))
        # Imports reveal the available APIs and let the model reuse the
        # project's existing dependencies, including unused alternatives.
        if include_imports:
            for unit in units:
                if unit.kind == "import":
                    extras.update(range(unit.start, unit.end + 1))
        if read_related:
            requests = _related(file_path, units, selected, lines)
            if deadline.current() and deadline.current().web:
                manifests = project.manifests(file_path, language, selected)
        mode = "structural"
    else:
        first, last = _legacy(full_code, language, start, end, len(lines))
        mode = "legacy" if legacy else "fallback"

    rows = []
    for number in sorted(extras | set(range(first, last + 1))):
        marked = start <= number <= end
        if marked:
            priority = 0
        elif number in {first, last}:
            priority = 1
        elif first <= number <= last:
            priority = 2 + min(abs(start-number), abs(end-number))
        else:
            priority = len(lines) + 3
        marker = ">>" if marked else "  "
        rows.append((priority, "", number, f"{marker} {number:5d} | {safe[number-1]}"))

    if target and target.kind == "method" and len(target.names) == 1:
        # A caller's use of the return value is evidence for the public contract.
        callers = {line for unit in units if unit not in selected and unit.owner == target.owner
                   for name, line in unit.calls if name in target.names and not first <= line <= last}
        for number in sorted(callers)[:3]:
            if number not in extras:
                rows.append((len(lines) + 5, "", number, f"[Read-only caller] {number:5d} | {safe[number-1]}"))

    tier = "method" if target and target.kind == "method" else "local"
    if target and (len(extras) > 8 or budget.estimate("\n".join(r[3] for r in rows)) > 3300):
        tier = "framework"
    callers_by_path = {}
    if (index and read_related and target and target.kind == "method"
            and not target.owner and len(target.names) == 1):
        for path, digest, numbers in index.callers(file_path, next(iter(target.names))):
            if path not in requests:
                callers_by_path[path] = digest, numbers
                break
    if requests or manifests or callers_by_path:
        # A cached relationship never authorizes a read. Fetch using the
        # current request's GitHub session and validate the content again.
        try:
            with deadline.stage(3, deadline.context_reserve()):
                queue = project.ranked(requests, cwe)
                queue.extend((path, set()) for path in callers_by_path)
                queue.extend(manifests.items())
                seen = set()
                while queue and len(seen) < MAX_READS:
                    path, symbols = queue.pop(0)
                    if not project.safe_path(path) or path == file_path or path in seen:
                        continue
                    seen.add(path)
                    text = deadline.bounded(read_related, path)
                    if text is None and index and path in requests:
                        directory = project.directory_candidate(path, selected)
                        if directory and directory not in callers_by_path:
                            queue.append((directory, symbols))
                    if not isinstance(text, str) or not text or len(text) > 204800:
                        continue
                    if path in manifests:
                        facts = project.dependency_facts(path, text, symbols)
                        if facts:
                            rows.append((len(lines) + 6, path, 0, "Declared dependencies: " + ", ".join(facts)))
                            if tier != "cross_file":
                                tier = "framework"
                            break
                        continue
                    text = text.replace("\r\n", "\n").replace("\r", "\n")
                    if path in callers_by_path:
                        digest, numbers = callers_by_path[path]
                        if sha256(text.encode()).digest() != digest:
                            continue
                    else:
                        numbers = sorted(set(_reference_lines(text, path, symbols, refs, index)))
                    if not numbers:
                        continue
                    with privacy.protect():
                        masked = sanitizer.clean(text).split("\n")
                    caller = path in callers_by_path
                    for number in numbers:
                        prefix = "[Read-only caller]" if caller else "  "
                        rows.append((len(lines) + (5 if caller else 4), path, number,
                                     f"{prefix} {number:5d} | {masked[number-1]}"))
                    tier = "cross_file"
        except (deadline.Expired, OSError):
            pass  # Optional references must never take the generation reserve.
    ctx = CodeContext(file_path, language, first, last, "",
                      len(full_code) <= include_full_file_chars and len(rows) >= len(lines)
                      and all(not row[1] for row in rows), mode=mode, tier=tier, rows=rows,
                      caller_paths=frozenset(callers_by_path), index_hits=index.hits if index else 0,
                      method=next(iter(target.names)) if target and target.kind == "method"
                      and len(target.names) == 1 else "")
    return budget.fit(ctx, overhead=0)


def expand_examples(ctx, read_related, sanitizer, reserve):
    """Look up usage examples once. No part of a provider reply becomes a path."""
    if not read_related or ctx.mode != "structural" or not ctx.method:
        return ctx
    try:
        with deadline.stage(2, reserve):
            for path in islice(project.test_paths(ctx.file_path, ctx.language), MAX_READS):
                if path == ctx.file_path or not project.safe_path(path):
                    continue
                text = deadline.bounded(read_related, path)
                if not isinstance(text, str) or not text or len(text) > 204800:
                    continue
                text = text.replace("\r\n", "\n").replace("\r", "\n")
                examples = (tree_adapter.example_units(text, path)
                            if ctx.language in {"javascript", "typescript"} else _units(text, path))
                excluded = set()
                blocks = []
                for unit in examples:
                    if (ctx.method not in unit.refs or unit.kind != "method"
                            or (ctx.language == "python" and not any(n.startswith("test_") for n in unit.names))):
                        excluded.update(range(unit.start, unit.end + 1))
                        continue
                    if unit.end - unit.start <= 20 and len(blocks) < 3:
                        blocks.append(range(unit.start, unit.end + 1))
                if not blocks:
                    continue
                with privacy.protect():
                    safe = sanitizer.clean(text).split("\n")
                priority = max(row[0] for row in ctx.rows) + 1
                # Keep setup and assertion together through every prompt refit.
                rows = [(priority, path, block.start, "\n".join(
                    f"   {n:5d} | {safe[n-1]}" for n in block))
                    for block in blocks if excluded.isdisjoint(block)]
                if not rows:
                    continue
                expanded = budget.fit(replace(ctx, rows=ctx.rows + rows, tier="cross_file",
                                              full_code_included=False), overhead=0)
                if expanded.related_files > ctx.related_files:
                    return expanded
    except (deadline.Expired, privacy.ProtectionError, OSError):
        pass
    return ctx
