"""Derive optional, read-only context from source paths and literal manifest entries."""
import json
from pathlib import PurePosixPath
import re
import sys
import tomllib


def safe_path(path):
    p = PurePosixPath(path)
    return bool(p.name and not p.is_absolute() and ".." not in p.parts
                and re.fullmatch(r"[\w@./ -]+", path)
                and not any(part.startswith(".") or part == "node_modules" for part in p.parts))


def module_root(path):
    parent = PurePosixPath(path).parent
    for folder in (parent, *parent.parents):
        if folder.name == "src":
            return folder.parent
    return parent


def ranked(requests, cwe):
    """Prefer security-relevant imports among declarations actually used."""
    groups = {
        "auth|permission|access|policy|session|role|principal": {"CWE-287", "CWE-306", "CWE-639", "CWE-862", "CWE-863", "CWE-284"},
        "path|file|storage|root|directory|resolve": {"CWE-22", "CWE-23", "CWE-36", "CWE-73"},
        "query|database|sql|repository|cursor": {"CWE-89"},
        "escape|sanitiz|render|template|html": {"CWE-79"},
        "command|process|shell|exec": {"CWE-78", "CWE-77"},
    }
    pattern = next((p for p, codes in groups.items() if cwe in codes), None)
    if not pattern:
        return list(requests.items())
    return sorted(requests.items(), key=lambda item: not re.search(
        pattern, " ".join((PurePosixPath(item[0]).stem, *item[1])), re.I))


def directory_candidate(path, selected):
    p = PurePosixPath(path)
    if p.suffix == ".py" and p.stem != "__init__":
        return str(p.with_suffix("") / "__init__.py")
    if any(u.remote == path and u.directory_import for u in selected):
        return str(p.with_suffix("") / ("index" + p.suffix))


def manifests(path, language, selected):
    if language not in {"python", "javascript", "typescript"}:
        return {}
    packages = {u.package for u in selected if u.package}
    if language == "python":
        packages.difference_update(sys.stdlib_module_names)
    else:
        packages.difference_update({"path", "fs", "crypto", "http", "https", "url", "os", "util", "stream"})
    if not packages:
        return {}
    names = ("requirements.txt", "pyproject.toml") if language == "python" else ("package.json",)
    return {str(module_root(path) / name): packages for name in names}


def dependency_facts(path, text, packages):
    """Never include scripts, credentials, URLs, custom indexes or raw manifest text."""
    if not isinstance(text, str) or len(text) > 204800:
        return []
    try:
        if path.endswith("package.json"):
            versions = json.loads(text).get("dependencies", {})
            if not isinstance(versions, dict):
                return []
        else:
            lines = (tomllib.loads(text).get("project", {}).get("dependencies", [])
                     if path.endswith(".toml") else text.splitlines())
            if not isinstance(lines, list):
                return []
            versions = {}
            for line in lines:
                match = re.fullmatch(r"\s*([\w.-]+)\s*([<>=!~].*)", line)
                if match:
                    versions[match[1].lower().replace("-", "_")] = match[2].strip()
        return [f"{name} {versions[name]}" for name in sorted(packages)
                if isinstance(versions.get(name), str)
                and re.fullmatch(r"[~^<>=!0-9., ]{1,48}", versions[name])
                and re.search(r"\d", versions[name])][:12]
    except (ValueError, AttributeError, TypeError, RecursionError):
        return []


def assertion_paths(path, language):
    """Local assertion reads only. Never extend provider context from these paths."""
    if not safe_path(path):
        return
    source = PurePosixPath(path)
    if language == "java" and "src/main/java/" not in path and source.suffix == ".java":
        if not source.stem.endswith(("Test", "Tests")):
            yield str(source.with_name(source.stem + "Test.java"))
        return
    for candidate in dict.fromkeys(test_paths(path, language)):
        if candidate != path and safe_path(candidate):
            yield candidate


def test_paths(path, language):
    source = PurePosixPath(path)
    if language == "python":
        name = f"test_{source.stem}.py"
        root = module_root(path)
        if source.is_relative_to(root / "src") and source.parent != root / "src":
            yield str(root / "tests" / source.parent.relative_to(root / "src") / name)
        yield str(root / "tests" / name)
        yield str(source.with_name(name))
    elif language in {"javascript", "typescript"}:
        for suffix in ("test", "spec"):
            yield str(source.with_name(f"{source.stem}.{suffix}{source.suffix}"))
    elif language == "java" and "src/main/java/" in path:
        test = PurePosixPath(path.replace("src/main/java/", "src/test/java/", 1))
        for suffix in ("Test", "Tests"):
            yield str(test.with_name(f"{test.stem}{suffix}.java"))
