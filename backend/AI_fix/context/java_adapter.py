"""Resolve explicit Java imports relative to the target's declared package."""
import re
from pathlib import PurePosixPath


def source_root(root, path):
    for node in root.named_children:
        if node.type != "package_declaration":
            continue
        match = re.fullmatch(r"package\s+([\w.]+)\s*;", node.text.decode())
        if match:
            parts = match[1].split(".")
            parent = PurePosixPath(path).parent
            if list(parent.parts[-len(parts):]) == parts:
                return parent.parents[len(parts) - 1]
    return None


def imported(text, base, path):
    match = re.fullmatch(r"import\s+(static\s+)?([\w.]+)\s*;", text)
    if not match:
        return None
    parts = match[2].split(".")
    name = parts[-1]
    if match[1]:
        parts.pop()
    remote = ""
    if base is not None and parts[0] not in {"java", "javax", "jakarta", "jdk"}:
        # Avoid guessing repository paths for third-party framework imports.
        package = PurePosixPath(path).parent.relative_to(base).parts
        prefix = package[:2]
        if tuple(parts[:len(prefix)]) == prefix:
            remote = str(base.joinpath(*parts).with_suffix(".java"))
    return name, remote


def properties(text, path):
    """Only resolve explicitly referenced Spring property keys in this module."""
    prefix, sep, _ = path.partition("src/main/java/")
    if sep:
        for key in re.findall(r'@Value\(\s*"\$\{([\w.-]+)(?::[^}]*)?\}"\s*\)', text):
            yield prefix + "src/main/resources/application.properties", key


def sibling_types(units, selected, path, lines):
    """Resolve fields and method parameters used as receivers in the selected code."""
    declared = {name for u in units if u.kind in {"class", "import"} for name in u.names}
    for unit in selected:
        if unit.kind == "field":
            names = unit.names
            declaration = "\n".join(lines[unit.start - 1:unit.end])
        elif unit.kind == "method":
            names = {name for name, _ in unit.members}
            declaration = "\n".join(lines[unit.start - 1:unit.end]).partition("{")[0]
        else:
            continue
        for field in sorted(names):
            match = re.search(r"\b([A-Z]\w*)\s+" + re.escape(field) + r"\b", declaration)
            if not match:
                continue
            symbol = match[1]
            if symbol not in declared and symbol not in {
                "String", "Object", "Integer", "Boolean", "Long", "Double", "Float",
                "Character", "Byte", "Short", "Class", "Number", "StringBuilder",
            }:
                yield str(PurePosixPath(path).with_name(symbol + ".java")), symbol
