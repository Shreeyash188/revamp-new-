"""Run focused tests on explicitly trusted local projects and reviewed edits only."""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from xml.etree.ElementTree import ParseError

from . import evidence, functional


def _ignore(directory, names):
    ignored = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".gradle",
               ".npmrc", ".pypirc", ".aws", ".ssh"}
    for name in names:
        path = Path(directory) / name
        if (name.lower().startswith(".env") or path.is_symlink()
                or getattr(path, "is_junction", lambda: False)()
                or not (path.is_file() or path.is_dir())):
            ignored.add(name)
    return ignored


def _run(root, relative, report):
    target = root / relative
    output = io.StringIO()
    try:
        with redirect_stdout(output):
            if target.suffix == ".java":
                code = functional.java_focused(root, target, native=True)
            else:
                plan = functional.discover_plan(root, target, native=True)
                if not plan:
                    return 21
                code = functional.focused(root, target, plan, report, native=True)
    except subprocess.TimeoutExpired:
        return 124
    except (OSError, ValueError, KeyError, TypeError, ParseError):
        return 20
    digest = output.getvalue().strip()
    if code:
        return code
    return bytes.fromhex(digest) if re.fullmatch("[a-f0-9]{64}", digest) else 20


def verify(project, file, candidate, *, trusted=False):
    if trusted is not True:
        raise ValueError("Review and trust both the project and edit before executing tests.")
    root = Path(project).resolve(strict=True)
    edit = Path(candidate).resolve(strict=True)
    relative = Path(file)
    target = root / relative
    if (not root.is_dir() or root == root.parent or relative.anchor or ".." in relative.parts
            or ":" in str(relative) or target.resolve() != target or not target.is_file()
            or not edit.is_file() or edit.is_relative_to(root)):
        raise ValueError("Use a regular project-relative source and a candidate outside the project.")
    replacement = edit.read_bytes()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp).resolve()
        if work.is_relative_to(root):
            raise ValueError("Select a project below the temporary directory or outside it.")
        original, patched = work / "original", work / "patched"
        shutil.copytree(root, original, ignore=_ignore)
        if not (original / relative).is_file():
            raise ValueError("Source is excluded from local testing.")
        shutil.copytree(original, patched)
        (patched / relative).write_bytes(replacement)

        def run(edited):
            folder = patched if edited else original
            return _run(folder, relative, work / (folder.name + ".report"))

        return evidence.compare(run, lambda stage: None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--file", required=True)
    parser.add_argument("--candidate", required=True, help="Full reviewed file outside the project")
    parser.add_argument("--trust-project-and-edit", action="store_true", required=True,
                        help="Runs code with your host permissions, including environment and network access")
    args = parser.parse_args()
    try:
        status, detail = verify(args.project, args.file, args.candidate, trusted=args.trust_project_and_edit)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(status=status, detail=detail)))
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
