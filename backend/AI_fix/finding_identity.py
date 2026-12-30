"""Match only unchanged occurrences across a patch. No source leaves this module."""
import ast
from collections import Counter
from difflib import SequenceMatcher
from hashlib import sha256


def _scopes(text, language, parser):
    if language == "python":
        root = ast.parse(text)
        return [(n.lineno, n.end_lineno, n.name) for n in ast.walk(root)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if parser is None:
        raise ValueError("missing parser")
    stack = [parser.parse(text.encode()).root_node]
    scopes = []
    while stack:
        node = stack.pop()
        if node.type in {"method_declaration", "constructor_declaration", "class_declaration",
                          "function_declaration", "method_definition", "arrow_function"}:
            name = node.child_by_field_name("name")
            if name is None and node.parent is not None:
                name = node.parent.child_by_field_name("name")
            scopes.append((node.start_point[0] + 1, node.end_point[0] + 1,
                           name.text if name else node.type))
        stack.extend(reversed(node.named_children))
    return scopes


def _identities(text, path, language, parser, hits):
    if not hits:
        return []
    lines = text.split("\n")
    scopes = _scopes(text, language, parser)
    identities = []
    for hit in hits:
        line = hit["line"]
        end = hit.get("end_line", line)
        if not 1 <= line <= end <= len(lines):
            raise ValueError("invalid occurrence")
        method = tuple(name for first, last, name in scopes if first <= line <= last)
        fragment = "\n".join(lines[line - 1:end]).strip()
        identities.append((hit["rule_id"], path, method, sha256(fragment.encode()).digest(),
                           line, end, hit.get("column", 1)))
    return identities


def compare(original, patched, path, language, parser, before, after, selected=None, *, unmatched_lines=None):
    """Return None for an ambiguous baseline, False for moved or new occurrences."""
    old = _identities(original, path, language, parser, before)
    new = _identities(patched, path, language, parser, after)
    if selected:
        if selected.file_path != path or selected.start_line < 1:
            return None
        matches = [item for item in old if item[0] == selected.rule_id
                   and item[4] == selected.start_line
                   and (not selected.end_line or item[5] == selected.end_line)]
        if len(matches) != 1:
            return None
        old.remove(matches[0])

    # Only unchanged lines may inherit a baseline identity. Insertions above
    # an occurrence shift its line without turning it into a new finding.
    left, right = original.split("\n"), patched.split("\n")
    limit = min(len(left), len(right))
    first = 0
    while first < limit and left[first] == right[first]:
        first += 1
    last = 0
    while last < limit - first and left[-1-last] == right[-1-last]:
        last += 1
    # Pin common ends before matching a changed region. Otherwise a longest
    # match can assign an adjacent identical line to the selected occurrence.
    mapping = {i: i for i in range(1, first + 1)}
    mapping.update((len(left) - i, len(right) - i) for i in range(last))
    if len(left) == len(right):
        mapping.update((i + 1, i + 1) for i in range(first, len(left) - last)
                       if left[i] == right[i])
    else:
        diff = SequenceMatcher(None, left[first:len(left)-last], right[first:len(right)-last])
        for a, b, size in diff.get_matching_blocks():
            mapping.update((first + a + i + 1, first + b + i + 1) for i in range(size))
    if selected and len(left) > len(right):
        target = matches[0]
        # A deletion from a run of identical statements has no unique mapping.
        if any(item[:4] == target[:4] and abs(item[4] - target[4]) == 1
               for item in old) and any(item[:4] == target[:4] for item in new):
            return None
    allowed = Counter()
    for rule, file, method, digest, start, end, column in old:
        if start in mapping and mapping.get(end) == mapping[start] + end - start:
            allowed[rule, file, method, digest, mapping[start], mapping[end], column] += 1
    unmatched = Counter(new) - allowed
    if unmatched_lines is not None:
        unmatched_lines.extend(sorted({item[4] for item in unmatched})[:5])
    return not unmatched
