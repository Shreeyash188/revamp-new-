"""Focused test helpers. The main entry point is for the isolated image only."""
import hashlib
import io
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree


def discover(root, file):
    for directory in file.parents:
        if not directory.is_relative_to(root):
            break
        for config in ("pom.xml", "build.gradle", "build.gradle.kts"):
            if (directory / config).is_file():
                sources = directory / "src/main/java"
                if not file.is_relative_to(sources):
                    return None
                package = file.parent.relative_to(sources)
                tests = directory / "src/test/java" / package
                matches = (tests / (file.stem + suffix + ".java") for suffix in ("Test", "Tests", "IT"))
                test = next((p for p in matches if p.is_file() and p.resolve() == p), None)
                return directory, config, test
    return None


def discover_plan(root, file, *, native=False):
    """Select only exact sibling or mirrored tests in the isolated snapshot."""
    if not file.is_relative_to(root) or not file.is_file() or file.resolve() != file:
        return None
    relative = file.parent.relative_to(root)
    mirror = Path(*relative.parts[1:]) if relative.parts[:1] == ("src",) else relative
    folders = {file.parent, root / "tests" / mirror}
    if file.suffix == ".py":
        runner = "pytest"
        folders.add(file.parent / "tests")
        names = [f"test_{file.name}", f"{file.stem}_test.py"]
    elif file.suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
        runners = [r for r in ("jest", "vitest") if
                   (_node_entry(root, r) if native else root / "node_modules/.bin" / r).is_file()]
        package = root / "package.json"
        if package.is_file():
            scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
            # Recognize the built-in runner without invoking npm or a shell.
            if scripts.get("test") == "node --test":
                runners = ["node"]
        if len(runners) != 1:
            return None
        runner = runners[0]
        folders.add(file.parent / "__tests__")
        names = [f"{file.stem}.{kind}{file.suffix}" for kind in ("test", "spec")]
    else:
        return None
    tests = sorted(p.relative_to(root).as_posix() for folder in folders for name in names
                   if (p := folder / name) != file and p.is_file() and p.resolve() == p)
    return dict(runner=runner, tests=tests) if tests else None


def fingerprint(completed):
    if not completed:
        return 21
    digest = hashlib.sha256(json.dumps(sorted(completed)).encode()).hexdigest()
    # The worker protocol includes the count. The trusted local CLI keeps
    # its original digest-only interface.
    print(f"{digest}:{len(completed)}" if __name__ == "__main__" else digest)
    return 0


def _node_entry(root, runner):
    return root / "node_modules" / ("jest/bin/jest.js" if runner == "jest" else "vitest/vitest.mjs")


def _native_env():
    keep = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "HOME", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
            "JAVA_HOME", "GRADLE_USER_HOME", "MAVEN_HOME", "VIRTUAL_ENV"}
    return {key: value for key, value in os.environ.items() if key.upper() in keep}


def focused(root, file, plan, report=Path("/work/results"), *, native=False):
    # The plan is supplied by the pinned image, outside the project tree.
    runner = plan["runner"]
    tests = plan["tests"]
    if not tests or not isinstance(tests, list):
        return 21
    expected = set()
    for name in tests:
        if not isinstance(name, str):
            return 21
        path = (root / name).resolve()
        if (Path(name).is_absolute() or ".." in Path(name).parts or (root / name) != path
                or not path.is_relative_to(root) or not path.is_file() or path == file.resolve()
                or not re.fullmatch(r"[a-zA-Z0-9_./-]+", name) or name.startswith("-")):
            return 21
        expected.add(path)
    if len(expected) != len(tests):
        return 21
    if runner == "pytest" and file.suffix == ".py":
        # A passing test that never imports the edited module can mask a compile error.
        try:
            compile(file.read_bytes(), str(file), "exec", dont_inherit=True)
        except OSError:
            return 21
        except (SyntaxError, ValueError, OverflowError):
            return 10
        command = [sys.executable if native else "python3", "-m", "pytest", "-o", "junit_family=xunit1", "--junitxml=" + str(report), "--", *tests]
    elif runner == "node" and file.suffix in (".js", ".ts", ".mjs", ".cjs"):
        command = ["node", "--test", "--test-reporter=junit",
                   "--test-reporter-destination=" + str(report), "--", *tests]
    elif runner in ("jest", "vitest") and file.suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
        command = [str(root / "node_modules/.bin" / runner)]
        if native:
            command = ["node", str(_node_entry(root, runner))]
        command += (["--runInBand", "--runTestsByPath"] if runner == "jest"
                    else ["run", "--reporter=json"])
        command += (["--json"] if runner == "jest" else []) + ["--outputFile=" + str(report), *tests]
    else:
        return 21
    report.unlink(missing_ok=True)
    if runner == "pytest":
        # A same-size edit can share the timestamp of an embedded .pyc.
        # Point imports at an empty cache outside the copied source tree.
        with tempfile.TemporaryDirectory(dir=report.parent) as cache:
            env = dict(_native_env() if native else os.environ,
                       PYTHONPYCACHEPREFIX=cache, PYTHONDONTWRITEBYTECODE="1",
                       PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONPATH=str(root) + os.pathsep + str(root / "src"))
            code = subprocess.run(command, cwd=root, env=env, stdout=subprocess.DEVNULL,
                                  **({"timeout": 120} if native else {})).returncode
    else:
        code = subprocess.run(command, cwd=root, stdout=subprocess.DEVNULL,
                              **({"timeout": 120, "env": _native_env()} if native else {})).returncode
    if report.is_symlink() or not report.is_file() or report.stat().st_size > 2_000_000:
        return 20
    if runner in ("pytest", "node"):
        cases = list(ElementTree.parse(report).iter("testcase"))
        # xunit1 includes the collected file, even when class names collide.
        if {(root / c.get("file", "")).resolve() for c in cases} != expected:
            return 21
        if any(c.find("failure") is not None or c.find("error") is not None for c in cases):
            return 11
        if code or any(c.find("skipped") is not None for c in cases):
            return 21
        completed = []
        for case in cases:
            path = (root / case.attrib["file"]).resolve().relative_to(root)
            name = case.get("name", "")
            # Node also emits a file-only success for a module with zero tests.
            if not name or (runner == "node" and Path(name).name == path.name):
                return 21
            completed.append((path.as_posix(), case.attrib["classname"], name))
        return fingerprint(completed)
    result = json.loads(report.read_bytes())
    suites = result["testResults"]
    if {(root / suite.get("name", "")).resolve() for suite in suites} != expected:
        return 21
    if result["numFailedTests"] or result.get("numFailedTestSuites"):
        return 11
    if code or not result["success"] or len(suites) != len(tests):
        return 21
    completed = []
    for suite in suites:
        if not suite["assertionResults"] or suite["status"] != "passed":
            return 21
        for case in suite["assertionResults"]:
            if case["status"] != "passed":
                return 21
            completed.append(((root / suite["name"]).resolve().relative_to(root).as_posix(), case["fullName"]))
    return fingerprint(completed)


def checked_project(root, file, plan, edited, report=Path("/work/results")):
    """Only operator manifests may specify commands. Never run package scripts."""
    if not isinstance(plan, dict):
        return 21
    typecheck = plan.get("typecheck")
    if file.suffix in (".ts", ".tsx") and (root / "tsconfig.json").is_file() and typecheck is None:
        compiler = root / "node_modules/.bin/tsc"
        if not compiler.is_file():
            return 24
        typecheck = [str(compiler), "--noEmit", "--project", "tsconfig.json"]
    build = plan.get("build")
    package = root / "package.json"
    if file.suffix != ".py" and package.is_file() and build is None:
        scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
        if scripts.get("build"):
            return 25
    for command, failure in ((typecheck, 12), (build, 10)):
        if command is None:
            continue
        if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
            return 20
        if subprocess.run(command, cwd=root, stdout=subprocess.DEVNULL).returncode:
            return failure
    # Keep the original suite digest separate from optional patch-only tests.
    output = io.StringIO()
    with redirect_stdout(output):
        status = focused(root, file, plan, report)
    if status:
        return status
    if edited and "regression_tests" in plan:
        extra = plan["regression_tests"]
        if (not isinstance(extra, list) or not extra or not all(isinstance(p, str) for p in extra)
                or set(extra).intersection(plan["tests"])):
            return 26
        with redirect_stdout(io.StringIO()):
            status = focused(root, file, dict(plan, tests=extra), report)
        if status:
            return 13 if status == 11 else 26
    print(output.getvalue().strip())
    return 0


def main(workspace=Path("/work"), snapshot=Path("/snapshot"), plans=Path("/focused.json")):
    data = json.load(sys.stdin)
    root = workspace / "project"
    shutil.copytree(snapshot, root, symlinks=True)
    (workspace / "home").mkdir(exist_ok=True)
    relative = Path(data["path"])
    file = root / relative
    if relative.is_absolute() or ".." in relative.parts or file.resolve() != file or not file.is_file():
        return 23
    if hashlib.sha256(file.read_bytes()).hexdigest() != data["sha"]:
        return 23
    if data["candidate"] is not None:
        file.write_bytes(data["candidate"].encode())
    if file.suffix != ".java":
        # A provisioned manifest is authoritative, including intentional exclusions.
        plan = (json.loads(plans.read_bytes()).get(data["path"]) if plans.is_file()
                else discover_plan(root, file))
        return checked_project(root, file, plan, data["candidate"] is not None, workspace / "results")
    return java_focused(root, file)


def _standalone_java(root, file):
    """Trusted CLI only. Run a sibling assertion harness on a plain JDK project."""
    test = file.with_name(file.stem + "Test.java")
    if (file.parent != root or file.resolve() != file or not test.is_file() or test.resolve() != test
            or not re.fullmatch(r"[A-Za-z_]\w*", file.stem)):
        return 21
    content = test.read_text(encoding="utf-8")
    # Accept only direct assertions on the class under test. Examples in comments
    # and string literals are not evidence of a test.
    code = re.sub(r'''//[^\r\n]*|/\*.*?\*/|""".*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' ''',
                  " ", content, flags=re.DOTALL | re.VERBOSE)
    if (not re.search(r"\bassert\b[^;{}]*\b" + re.escape(file.stem) + r"\s*[.(]", code)
            or re.search(r"(?m)^\s*package\s", code)):
        return 21
    javac, java = shutil.which("javac"), shutil.which("java")
    if not javac or not java:
        return 20
    options = dict(cwd=root, env=_native_env(), timeout=120,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory() as output:
        args = [javac, "-proc:none", "-encoding", "UTF-8", "-classpath", output,
                "-d", output, str(file), str(test)]
        if subprocess.run(args, **options).returncode:
            return 10
        if not (Path(output) / (test.stem + ".class")).is_file():
            return 21
        if subprocess.run([java, "-ea", "-cp", output, test.stem], **options).returncode:
            return 11
    return fingerprint([(test.name, hashlib.sha256(content.encode()).hexdigest())])


def java_focused(root, file, *, native=False):
    info = discover(root, file)
    if not info:
        if native and not any((root / cfg).exists() for cfg in ("pom.xml", "build.gradle", "build.gradle.kts")):
            return _standalone_java(root, file)
        return 20
    module, config, test = info
    if not test:
        return 21
    test_class = ".".join(test.relative_to(module / "src/test/java").with_suffix("").parts)
    if not all(re.fullmatch(r"[A-Za-z_]\w*", part) for part in test_class.split(".")):
        return 21
    limits = {"timeout": 120, "env": _native_env()} if native else {}
    if subprocess.run(["java", "-version"], stdout=subprocess.DEVNULL, **limits).returncode:
        return 20
    if config == "pom.xml":
        base = ["mvn", "-B", "-o"]
        if not native:
            base.append("-Dmaven.repo.local=/work/home/.m2/repository")
        compile_args = ["clean", "test-compile"]
        test_args = ["-Dtest=" + test_class, "test"]
        reports = module / "target/surefire-reports"
    else:
        base = ["gradle", "--offline", "--no-daemon", "--max-workers=2", "--no-build-cache"]
        compile_args = ["clean", "testClasses"]
        test_args = ["test", "--tests", test_class, "--rerun-tasks"]
        reports = module / "build/test-results/test"
    if native:
        executable = shutil.which(base[0])
        if not executable:
            return 20
        base[0] = executable
    elif Path("/offline").is_dir():
        shutil.copytree("/offline", "/work/home", dirs_exist_ok=True)
    if subprocess.run(base + compile_args, cwd=module, stdout=subprocess.DEVNULL, **limits).returncode:
        return 10
    if reports.exists():
        shutil.rmtree(reports)
    if subprocess.run(base + test_args, cwd=module, stdout=subprocess.DEVNULL, **limits).returncode:
        return 11
    return report_tests(reports, test_class)


def report_tests(reports, test_class):
    completed = []
    for report in reports.glob("TEST-*.xml"):
        if report.stat().st_size > 2_000_000:
            return 21
        suite = ElementTree.parse(report)
        for case in suite.iter("testcase"):
            if case.find("failure") is not None or case.find("error") is not None:
                return 11
            if case.find("skipped") is not None:
                return 21
            if case.get("classname") == test_class:
                completed.append([case.get("classname"), case.get("name", "")])
    return fingerprint(completed)


if __name__ == "__main__":
    sys.exit(main())
