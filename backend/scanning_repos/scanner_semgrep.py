"""
Semgrep Scanner — Local rules, zero network calls.
Per-file language detection for incremental scans.

 scan()                → full repo scan (size-balanced parallel batches)
scan_files(paths)     → incremental scan — detects language per changed file,
                        loads ONLY those masters → massive rule reduction
"""
from __future__ import annotations

import json
import multiprocessing
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .config import (
    logger, SEMGREP_TIMEOUT, SEMGREP_APP_TOKEN, LANGUAGE_EXTENSIONS,
    SEMGREP_TIMEOUT_PER_FILE_MS, SEMGREP_TIMEOUT_MAX,
    SEMGREP_MAX_TARGET_BYTES, SEMGREP_SHARD_MIN_FILES,
    SEMGREP_SHARD_MIN_BYTES, SEMGREP_MAX_WORKERS,
    SEMGREP_RULE_TIMEOUT, SEMGREP_JOBS_PER_WORKER,
)
from .utils import normalize_severity, extract_vulnerability_type
from .semgrep_cli import semgrep_executable

RULES_DIR = Path(__file__).parent / "semgrep_rules"

# The executable lookup is cached for the process lifetime instead of spawning
# a Semgrep process before every scan.
_SEMGREP_AVAILABLE_CACHE: Optional[bool] = None

# Always loaded — every scan regardless of language
UNIVERSAL_RULES = RULES_DIR / "master-universal.yaml"
DEVOPS_RULES    = RULES_DIR / "master-devops.yaml"

# Language → master file
LANGUAGE_RULES: Dict[str, Path] = {
    "python":     RULES_DIR / "master-python.yaml",
    "javascript": RULES_DIR / "master-javascript.yaml",
    "typescript": RULES_DIR / "master-javascript.yaml",
    "java":       RULES_DIR / "master-java.yaml",
    "go":         RULES_DIR / "master-golang.yaml",
    "ruby":       RULES_DIR / "master-ruby.yaml",
    "php":        RULES_DIR / "master-php.yaml",
    "rust":       RULES_DIR / "master-systems.yaml",
    "c":          RULES_DIR / "master-systems.yaml",
    "cpp":        RULES_DIR / "master-systems.yaml",
}

# Registry rulesets per language (stronger than local masters)
REGISTRY_RULES: Dict[str, List[str]] = {
    "python":     ["p/python"],
    "javascript": ["p/javascript"],
    "typescript": ["p/typescript"],
    "java":       ["p/java"],
    "go":         ["p/golang"],
    "ruby":       ["p/ruby"],
    "php":        ["p/php"],
    "rust":       ["p/rust"],
    "c":          ["p/c"],
    "cpp":        ["p/cpp"],
}


def _registry_rules_enabled() -> bool:
    """Whether to add Semgrep registry configs to normal repository scans.

    Local master files are the reproducible and faster default.  Registry
    configs can still be enabled explicitly when their additional coverage is
    required, but they may require network access and add substantial startup
    time.
    """
    return os.getenv("SEMGREP_USE_REGISTRY_RULES", "0").strip().lower() in {
        "1", "true", "yes", "on"
    }

SKIP_DIRS = [
    "node_modules", "vendor", ".git", "test", "tests",
    "__pycache__", "venv", ".venv", "dist", "build",
    "target", "migrations", "static", "media",
    "i18n", "locales", "translations", "coverage", "cypress",
    "docs", "examples", "fixtures", "__snapshots__",
]

SKIP_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock",
    "pipfile.lock", "poetry.lock", "cargo.lock", "gemfile.lock",
    "packages.lock.json",
}

SKIP_SUFFIXES = (
    ".min.js", ".min.css", ".bundle.js", ".chunk.js", ".map", ".snap",
    ".d.ts", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp",
    ".woff", ".woff2", ".ttf", ".eot", ".otf", ".pdf", ".zip",
    ".tar", ".gz", ".7z", ".mp4", ".mp3", ".wav", ".exe", ".dll",
    ".so", ".dylib", ".pyc", ".class", ".jar",
    ".json", ".scss", ".sass", ".less", ".css", ".txt", ".md",
    ".csv", ".sql",
)

WINDOWS_COMMAND_LENGTH_LIMIT = 28000

SEMGREP_SEVERITY_MAP = {
    "ERROR":   "HIGH",
    "WARNING": "MEDIUM",
    "INFO":    "LOW",
    "NOTE":    "LOW",
}


def _detect_languages_from_paths(relative_paths: Set[str]) -> Set[str]:
    """
    Detect languages from a set of file paths using their extensions.
    Used for incremental scans to load only relevant master files.

    e.g. {"src/auth.py", "api/routes.py"} → {"python"}
         {"app.py", "index.js"}            → {"python", "javascript"}
    """
    langs: Set[str] = set()
    for path in relative_paths:
        _, ext = os.path.splitext(path.lower())
        lang = LANGUAGE_EXTENSIONS.get(ext)
        if lang and lang in LANGUAGE_RULES:
            langs.add(lang)
    return langs


class SemgrepScanner:

    def __init__(self, repo_path: str, languages: Optional[Set[str]] = None):
        self.repo_path = repo_path
        self.languages = languages or set()
        self.name = "Semgrep"
        self.token = SEMGREP_APP_TOKEN
        self.last_scan_metrics: Dict[str, int] = {}

    def is_available(self) -> bool:
        global _SEMGREP_AVAILABLE_CACHE
        if _SEMGREP_AVAILABLE_CACHE is not None:
            return _SEMGREP_AVAILABLE_CACHE
        started = time.perf_counter()
        ok = semgrep_executable() is not None
        if not ok:
            logger.error("Semgrep unavailable. Run python setup_semgrep.py.")
        _SEMGREP_AVAILABLE_CACHE = ok
        logger.info(
            "Semgrep availability check: available=%s elapsed=%.3fs",
            ok,
            time.perf_counter() - started,
        )
        return ok

    # ------------------------------------------------------------------
    # Config arg builders
    # ------------------------------------------------------------------

    def _get_config_args_for_languages(
        self,
        languages: Set[str],
        include_devops: Optional[bool] = None,
    ) -> List[str]:
        """
        Build --config args for a given set of languages.
        Always includes universal. DevOps/IaC rules are loaded only when the
        repository contains a DevOps/IaC file or directory.
        Adds per-language master files for the provided language set.
        """
        configs: List[str] = []
        loaded: List[str] = []

        masters = [UNIVERSAL_RULES]
        if include_devops is None:
            include_devops = self._repo_contains_devops_files()
        if include_devops:
            masters.append(DEVOPS_RULES)

        for master in masters:
            if master.exists():
                configs += ["--config", str(master)]
                loaded.append(master.stem)
            else:
                logger.warning(
                    f"Semgrep: missing {master.name} — "
                    "run download_rules.py + build_masters.py"
                )

        # Load language-specific rules. Registry rules are optional because
        # they can trigger network resolution and are much slower than the
        # checked-in local masters.
        use_registry = _registry_rules_enabled()
        seen_registry: Set[str] = set()
        seen_files: Set[str] = set()

        for lang in languages:
            if use_registry:
                # Add registry rules (stronger than local masters).
                for registry_config in REGISTRY_RULES.get(lang, []):
                    if registry_config not in seen_registry:
                        seen_registry.add(registry_config)
                        configs += ["--config", registry_config]
                        loaded.append(registry_config)

            # Add local master as supplement
            rule_file = LANGUAGE_RULES.get(lang)
            if rule_file and rule_file.exists():
                fstr = str(rule_file)
                if fstr not in seen_files:
                    seen_files.add(fstr)
                    configs += ["--config", fstr]
                    loaded.append(rule_file.stem)
            elif rule_file:
                logger.debug(f"Semgrep: no master for language '{lang}' — skipping")

        logger.info(
            "Semgrep: %d masters loaded (registry=%s): %s",
            len(loaded),
            use_registry,
            loaded,
        )
        return configs

    @staticmethod
    def _is_devops_path(relative_path: str) -> bool:
        """Return whether a relative repository path is DevOps/IaC-specific."""
        parts = tuple(part.lower() for part in Path(relative_path).parts)
        if not parts:
            return False

        filename = parts[-1]
        parent_parts = parts[:-1]
        devops_names = {
            "dockerfile", "jenkinsfile", "vagrantfile", ".gitlab-ci.yml",
        }
        devops_suffixes = (".tf", ".tfvars", ".hcl")
        devops_dirs = {"k8s", "kubernetes", "helm", "terraform"}
        in_github_workflows = any(
            parent_parts[index:index + 2] == (".github", "workflows")
            for index in range(len(parent_parts) - 1)
        )

        return (
            filename in devops_names
            or filename.startswith("docker-compose")
            or filename.endswith(devops_suffixes)
            or in_github_workflows
            or any(directory in devops_dirs for directory in parent_parts)
        )

    def _get_config_args_for_targets(self, targets: Sequence[str]) -> List[str]:
        """Build rule configs from the languages and DevOps paths in targets."""
        relative_paths = {
            os.path.relpath(os.path.abspath(path), os.path.abspath(self.repo_path))
            for path in targets
        }
        languages = _detect_languages_from_paths(relative_paths)
        include_devops = any(
            self._is_devops_path(relative_path)
            for relative_path in relative_paths
        )
        return self._get_config_args_for_languages(
            languages,
            include_devops=include_devops,
        )

    def _repo_contains_devops_files(self) -> bool:
        """Return whether the repository contains files targeted by DevOps rules."""
        try:
            for root, dirs, files in os.walk(self.repo_path):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for filename in files:
                    relative_path = os.path.relpath(
                        os.path.join(root, filename), self.repo_path
                    )
                    if self._is_devops_path(relative_path):
                        return True
        except (OSError, ValueError):
            logger.debug("Semgrep: DevOps file detection failed", exc_info=True)
        return False

    def _get_config_args(self) -> List[str]:
        """Config args for full repo scan — uses repo-level language detection."""
        return self._get_config_args_for_languages(self.languages)

    # ------------------------------------------------------------------
    # Full scan
    # ------------------------------------------------------------------

    def scan(self) -> Tuple[List[Dict], str]:
        """Full repository scan using repo-level language detection."""
        if not self.is_available():
            return [], "Semgrep CLI not installed"

        # Enumerate once and use file sizes to build balanced batches.  A
        # single directory target makes Semgrep do all work in one process;
        # size-balanced batches let several Semgrep processes use the PC's
        # available CPU in parallel without one worker receiving all of the
        # large files.
        target_files = self._collect_target_files(self.repo_path)
        target_paths = [path for path, _ in target_files]
        config_args = (
            self._get_config_args_for_targets(target_paths)
            if target_paths
            else self._get_config_args()
        )
        if not config_args:
            return [], "No rule files found — run download_rules.py + build_masters.py"

        findings_json, error = self._run_full_scan_parallel(
            config_args=config_args,
            target_files=target_files,
        )
        if error and not findings_json:
            return [], error

        vulns = self._parse_findings(findings_json)
        logger.info(f"Semgrep full scan: {len(vulns)} issues found")
        return vulns, error

    # ------------------------------------------------------------------
    # Incremental scan — per-file language detection
    # ------------------------------------------------------------------

    def scan_files(self, relative_paths: Set[str],
                   config_args: Optional[List[str]] = None) -> Tuple[List[Dict], str]:
        """
        Scan only the given changed files.

        Key optimization over full scan:
          1. Only passes changed files as targets (not the whole repo)
          2. Detects languages from the changed files' extensions
          3. Loads ONLY the master files for those languages

        ``config_args`` overrides rule selection entirely — used by the AI-fix
        verifier, which re-runs a single rule rather than the whole ruleset.

        Example: 2 Python files changed out of 1000 total
          Full scan:        4000+ rules × 1000 files
          Incremental:      ~2000 python rules × 2 files  ← 1000x less work
        """
        if not relative_paths:
            return [], ""

        if not self.is_available():
            return [], "Semgrep CLI not installed"

        # Detect languages from the changed files specifically
        file_languages = _detect_languages_from_paths(relative_paths)

        if not file_languages:
            # Changed files have no language-specific rules (e.g. only .md, .txt)
            # Still run universal rules (secrets detection etc.) on them
            logger.info(
                "Semgrep incremental: no language-specific rules for changed files "
                "— running universal rules only"
            )

        include_devops = any(
            self._is_devops_path(relative_path)
            for relative_path in relative_paths
        )
        config_args = config_args or self._get_config_args_for_languages(
            file_languages,
            include_devops=include_devops,
        )
        if not config_args:
            return [], "No rule files found"

        # Resolve to absolute paths; drop files that no longer exist (deletions)
        abs_targets: List[str] = []
        for rel in relative_paths:
            abs_path = os.path.join(self.repo_path, rel.replace("/", os.sep))
            if os.path.exists(abs_path):
                abs_targets.append(abs_path)
            else:
                logger.debug(f"Semgrep incremental: skipping deleted file {rel}")

        if not abs_targets:
            logger.info("Semgrep incremental: all changed files deleted — nothing to scan")
            return [], ""

        logger.info(
            f"Semgrep incremental: {len(abs_targets)} files, "
            f"languages={file_languages}, "
            f"masters={len(config_args)//2}"
        )

        findings_json, error = self._run_scan(
            config_args=config_args, targets=abs_targets,
            estimated_file_count=len(abs_targets),
        )
        if error and not findings_json:
            return [], error

        vulns = self._parse_findings(findings_json)
        logger.info(f"Semgrep incremental: {len(vulns)} issues found in {len(abs_targets)} files")
        return vulns, error

    # ------------------------------------------------------------------
    # CLI execution
    # ------------------------------------------------------------------

    def _collect_target_files(self, repo_path: str) -> List[Tuple[str, int]]:
        """Return Semgrep candidate files and their sizes.

        The old full scan passed the repository directory to Semgrep and had
        no visibility into how work was distributed.  This walk is also used
        to make the distribution deterministic and to report the real input
        size.  It intentionally keeps files larger than
        ``SEMGREP_MAX_TARGET_BYTES``: Semgrep will apply the same per-target
        limit as before, so large files are not silently dropped by our
        scheduler.
        """
        targets: List[Tuple[str, int]] = []
        skip_set = set(SKIP_DIRS)
        try:
            for root, dirs, files in os.walk(repo_path):
                dirs[:] = [d for d in dirs if d not in skip_set]
                for filename in files:
                    path = os.path.join(root, filename)
                    try:
                        if not os.path.isfile(path):
                            continue
                        lowered = filename.lower()
                        if (
                            lowered in SKIP_FILES
                            or lowered.endswith(SKIP_SUFFIXES)
                        ):
                            continue
                        targets.append((path, os.path.getsize(path)))
                    except OSError:
                        logger.debug("Semgrep: unable to stat %s", path)
        except OSError as exc:
            logger.warning(
                "Semgrep: target enumeration failed (%s); falling back to "
                "the repository directory target",
                exc,
            )
            return []

        targets.sort(key=lambda item: item[0].lower())
        return targets

    def _parallel_worker_count(self, file_count: int, total_bytes: int) -> int:
        """Choose a conservative number of Semgrep processes for this PC."""
        cpu_count = max(1, multiprocessing.cpu_count())
        configured_max = max(1, SEMGREP_MAX_WORKERS)
        if (
            file_count < SEMGREP_SHARD_MIN_FILES
            or total_bytes < SEMGREP_SHARD_MIN_BYTES
        ):
            return 1
        return min(cpu_count, configured_max, file_count)

    def _build_size_balanced_shards(
        self,
        target_files: Sequence[Tuple[str, int]],
        worker_count: int,
    ) -> List[List[str]]:
        """Distribute large files first, always assigning the next file to
        the least-loaded worker.

        Weight is capped at Semgrep's target-byte limit.  A generated file
        that Semgrep will skip should not monopolize a worker's weight, while
        still remaining in the target list so Semgrep retains its existing
        behavior and diagnostics.
        """
        if not target_files:
            return []
        worker_count = max(1, min(worker_count, len(target_files)))
        shards: List[List[str]] = [[] for _ in range(worker_count)]
        loads = [0] * worker_count

        for path, size in sorted(target_files, key=lambda item: item[1], reverse=True):
            index = min(range(worker_count), key=loads.__getitem__)
            shards[index].append(path)
            loads[index] += min(max(0, size), SEMGREP_MAX_TARGET_BYTES)

        return [shard for shard in shards if shard]

    def _split_windows_command_length(
        self,
        shards: List[List[str]],
        config_args: List[str],
    ) -> List[List[str]]:
        """Split explicit target batches before Windows CreateProcess rejects them."""
        if os.name != "nt":
            return shards

        fixed_parts = [
            semgrep_executable() or "semgrep", "scan", *config_args, "--json", "--quiet",
            "--no-rewrite-rule-ids", "--disable-version-check", "--timeout",
            str(SEMGREP_RULE_TIMEOUT), "--timeout-threshold", "3",
            "--max-memory", "1024", "--max-target-bytes",
            str(SEMGREP_MAX_TARGET_BYTES), "--jobs", "4", "--metrics", "off",
            "--optimizations", "all",
        ]
        for directory in SKIP_DIRS:
            fixed_parts.extend(("--exclude", directory))
        fixed_length = sum(len(part) + 1 for part in fixed_parts) + 128
        safe_shards: List[List[str]] = []
        for shard in shards:
            current: List[str] = []
            current_length = fixed_length
            for path in shard:
                relative = os.path.relpath(path, self.repo_path)
                path_length = len(relative) + 1
                if current and current_length + path_length > WINDOWS_COMMAND_LENGTH_LIMIT:
                    safe_shards.append(current)
                    current = []
                    current_length = fixed_length
                current.append(path)
                current_length += path_length
            if current:
                safe_shards.append(current)
        return safe_shards

    def _run_full_scan_parallel(
        self,
        config_args: List[str],
        target_files: Sequence[Tuple[str, int]],
    ) -> Tuple[Optional[Dict], str]:
        """Run a full scan using size-balanced Semgrep subprocesses.

        The total Semgrep ``--jobs`` budget is capped at the local CPU count.
        For example, an 8-core PC normally uses four processes with two
        Semgrep jobs each; a 4-core PC uses four processes with one job each.
        Small repositories remain a single process to avoid parallel startup
        overhead and to preserve the previous fast path.
        """
        if not target_files:
            # A failed enumeration should not turn into a false clean scan.
            # Keep the previous directory-target behavior as a safe fallback.
            estimated_files = self._estimate_target_file_count(self.repo_path)
            self.last_scan_metrics = {
                "files": estimated_files,
                "bytes": 0,
                "weighted_bytes": 0,
                "workers": 1,
                "jobs_per_worker": min(multiprocessing.cpu_count(), 4),
                "total_jobs": min(multiprocessing.cpu_count(), 4),
                "oversized_files": 0,
            }
            return self._run_scan(
                config_args=config_args,
                targets=[self.repo_path],
                estimated_file_count=estimated_files,
            )

        total_bytes = sum(size for _, size in target_files)
        worker_count = self._parallel_worker_count(len(target_files), total_bytes)
        shards = self._build_size_balanced_shards(target_files, worker_count)
        shards = self._split_windows_command_length(shards, config_args)
        cpu_count = max(1, multiprocessing.cpu_count())
        # Keep each process bounded as well as the aggregate.  Four jobs per
        # process is enough for Semgrep and avoids creating an excessive
        # number of workers on a high-core workstation.
        if os.name == "nt" and len(shards) > 1:
            jobs_per_worker = 1
        elif SEMGREP_JOBS_PER_WORKER > 0:
            jobs_per_worker = SEMGREP_JOBS_PER_WORKER
        else:
            jobs_per_worker = min(4, max(1, cpu_count // len(shards)))
            if os.name == "nt" and max(len(shard) for shard in shards) < 50:
                jobs_per_worker = min(jobs_per_worker, 2)
        total_weight = sum(
            min(max(0, size), SEMGREP_MAX_TARGET_BYTES)
            for _, size in target_files
        )
        oversized = sum(
            1 for _, size in target_files if size > SEMGREP_MAX_TARGET_BYTES
        )
        self.last_scan_metrics = {
            "files": len(target_files),
            "bytes": total_bytes,
            "weighted_bytes": total_weight,
            "workers": len(shards),
            "jobs_per_worker": jobs_per_worker,
            "total_jobs": len(shards) * jobs_per_worker,
            "oversized_files": oversized,
        }

        logger.info(
            "Semgrep scan plan: files=%d bytes=%d largest=%dB workers=%d "
            "jobs/worker=%d total_jobs=%d weighted_bytes=%d oversized=%d",
            len(target_files),
            total_bytes,
            max(size for _, size in target_files),
            len(shards),
            jobs_per_worker,
            len(shards) * jobs_per_worker,
            total_weight,
            oversized,
        )

        if len(shards) == 1:
            shard_config_args = self._get_config_args_for_targets(shards[0]) or config_args
            return self._run_scan(
                config_args=shard_config_args,
                targets=shards[0],
                estimated_file_count=len(shards[0]),
                jobs=jobs_per_worker,
            )

        outputs: List[Optional[Dict]] = [None] * len(shards)
        errors: List[str] = []
        shard_config_args = [
            self._get_config_args_for_targets(shard) or config_args
            for shard in shards
        ]
        with ThreadPoolExecutor(max_workers=len(shards)) as executor:
            futures = {
                executor.submit(
                    self._run_scan,
                    shard_config_args[index],
                    shard,
                    len(shard),
                    jobs_per_worker,
                ): index
                for index, shard in enumerate(shards)
            }
            for future in as_completed(futures):
                index = futures[future]
                try:
                    output, error = future.result()
                except Exception as exc:
                    output, error = None, f"Semgrep shard {index + 1} failed: {exc}"
                outputs[index] = output
                if error:
                    errors.append(f"shard {index + 1}: {error}")

        combined_results: List[Dict] = []
        successful_shards = 0
        for output in outputs:
            if output:
                successful_shards += 1
                combined_results.extend(output.get("results", []))

        logger.info(
            "Semgrep parallel scan complete: successful_shards=%d/%d "
            "raw_findings=%d",
            successful_shards,
            len(shards),
            len(combined_results),
        )

        if not combined_results and successful_shards == 0:
            return None, "; ".join(errors) or "Semgrep produced no output"
        return {"results": combined_results}, "; ".join(errors)

    def _estimate_target_file_count(self, repo_path: str, cap: int = 5000) -> int:
        """
        Cheap estimate of how many files Semgrep will actually walk, used
        to scale the overall subprocess timeout. Stops counting at `cap`
        since we only need a rough scale factor, not an exact count —
        walking a huge repo fully just to size a timeout would be wasteful.
        Excludes the same directories Semgrep itself is told to --exclude,
        so the estimate isn't inflated by node_modules/vendor/etc.
        """
        count = 0
        skip_set = set(SKIP_DIRS)
        try:
            for root, dirs, files in os.walk(repo_path):
                dirs[:] = [d for d in dirs if d not in skip_set]
                count += len(files)
                if count >= cap:
                    return cap
        except Exception as e:
            logger.debug(f"Semgrep: file count estimation failed ({e}) — using default timeout")
            return 0
        return count

    def _compute_timeout(self, estimated_file_count: int) -> int:
        """
        Scale the overall Semgrep subprocess timeout with target size,
        instead of always using the fixed SEMGREP_TIMEOUT floor.

        Fixed 300s was observed timing out on a ~600-file, 4-master
        (java+javascript+devops+universal) full scan — and the timeout
        was being silently reported as a clean "no issues found" pass
        (see scanner_core.py fix). Scaling this doesn't fix that class of
        repo forever (an even bigger repo will still eventually time out),
        but it removes the most common, easily-hit case, and the ceiling
        (SEMGREP_TIMEOUT_MAX) still bounds worst-case wall-clock time.
        """
        if estimated_file_count <= 0:
            return SEMGREP_TIMEOUT
        scaled = SEMGREP_TIMEOUT + int(estimated_file_count * SEMGREP_TIMEOUT_PER_FILE_MS / 1000)
        return min(max(scaled, SEMGREP_TIMEOUT), SEMGREP_TIMEOUT_MAX)

    def _run_scan(
        self,
        config_args: List[str],
        targets: List[str],
        estimated_file_count: int = 0,
        jobs: Optional[int] = None,
    ) -> Tuple[Optional[Dict], str]:
        jobs = jobs or min(multiprocessing.cpu_count(), 4)
        jobs = max(1, jobs)

        effective_timeout = self._compute_timeout(estimated_file_count)
        if effective_timeout != SEMGREP_TIMEOUT:
            logger.info(
                f"Semgrep: scaled timeout to {effective_timeout}s "
                f"(~{estimated_file_count} files, floor={SEMGREP_TIMEOUT}s, "
                f"ceiling={SEMGREP_TIMEOUT_MAX}s)"
            )

        env = os.environ.copy()
        if self.token:
            env["SEMGREP_APP_TOKEN"] = self.token
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["SEMGREP_SEND_METRICS"] = "off"
        # The update check costs ~5s of network round-trips per invocation.
        env["SEMGREP_ENABLE_VERSION_CHECK"] = "0"

        exclude_args: List[str] = []
        for d in SKIP_DIRS:
            exclude_args += ["--exclude", d]

        executable = semgrep_executable()
        if not executable:
            return None, "Semgrep CLI not found"
        # Semgrep also launches pysemgrep by name on Windows.
        env["PATH"] = os.path.dirname(executable) + os.pathsep + env.get("PATH", "")
        cmd = [
            executable, "scan",
            *config_args,
            "--json",
            "--quiet",
            "--no-rewrite-rule-ids",
            # The update check adds ~5s of network round-trips to every scan
            # (measured 15.5s -> 10.2s on a single-file re-scan).
            "--disable-version-check",
            # Per-rule-per-file timeout, configurable for the repository size
            # and runtime/coverage tradeoff.
            "--timeout", str(SEMGREP_RULE_TIMEOUT),
            "--timeout-threshold", "3",
            "--max-memory", "1024",
            "--max-target-bytes", str(SEMGREP_MAX_TARGET_BYTES),
            "--jobs", str(jobs),
            "--metrics", "off",
            "--optimizations", "all",
            *exclude_args,
            *targets,
        ]

        logger.info(
            f"Semgrep CLI: {len(config_args)//2} masters, "
            f"{len(targets)} target(s), {jobs} jobs"
        )

        try:
            started = time.perf_counter()
            if targets:
                repo_absolute = os.path.abspath(self.repo_path)
                explicit_targets = []
                for target in targets:
                    target_absolute = os.path.abspath(target)
                    try:
                        inside_repo = (
                            os.path.commonpath([target_absolute, repo_absolute])
                            == repo_absolute
                        )
                    except ValueError:
                        inside_repo = False
                    explicit_targets.append(
                        os.path.relpath(target, self.repo_path)
                        if os.path.isabs(target) and inside_repo
                        else target
                    )
                cmd[-len(targets):] = explicit_targets
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=effective_timeout,
                env=env,
                cwd=self.repo_path,
            )
            subprocess_elapsed = time.perf_counter() - started

            if result.stderr:
                logger.debug(f"Semgrep stderr: {result.stderr[:300]}")

            if result.returncode >= 2 and not result.stdout:
                return None, f"Semgrep error (exit {result.returncode}): {result.stderr[:300]}"

            if not result.stdout or not result.stdout.strip():
                return None, "Semgrep produced no output"

            parse_started = time.perf_counter()
            try:
                output = json.loads(result.stdout)
                parse_elapsed = time.perf_counter() - parse_started
                logger.info(
                    "Semgrep timing: cli=%.3fs parse=%.3fs total=%.3fs "
                    "configs=%d targets=%d jobs=%s",
                    subprocess_elapsed,
                    parse_elapsed,
                    time.perf_counter() - started,
                    len(config_args) // 2,
                    len(targets),
                    cmd[cmd.index("--jobs") + 1],
                )
                logger.info(f"Semgrep raw findings: {len(output.get('results', []))}")
                return output, ""
            except json.JSONDecodeError:
                for line in result.stdout.splitlines():
                    line = line.strip()
                    if line.startswith("{"):
                        try:
                            return json.loads(line), ""
                        except Exception:
                            continue
                return None, f"Invalid JSON output: {result.stdout[:200]}"

        except subprocess.TimeoutExpired:
            return None, f"Semgrep timed out after {effective_timeout}s (~{estimated_file_count} files)"
        except FileNotFoundError:
            return None, "Semgrep CLI not found"
        except Exception as e:
            return None, f"Semgrep error: {e}"

    # ------------------------------------------------------------------
    # Parse findings
    # ------------------------------------------------------------------

    def _parse_findings(self, output: Optional[Dict]) -> List[Dict]:
        if not output:
            return []

        vulnerabilities = []
        skipped = 0

        for finding in output.get("results", []):
            try:
                extra    = finding.get("extra", {}) or {}
                metadata = extra.get("metadata", {}) or {}
                rule_id  = finding.get("check_id", "unknown")
                message  = extra.get("message", "")

                raw_sev    = extra.get("severity", "WARNING")
                normalized = SEMGREP_SEVERITY_MAP.get(raw_sev.upper(), raw_sev)

                cwe_raw = metadata.get("cwe", [])
                if isinstance(cwe_raw, str):
                    cwe_raw = [cwe_raw]
                cwe_list = [
                    c if c.upper().startswith("CWE-") else f"CWE-{c}"
                    for c in cwe_raw
                ]

                severity = normalize_severity(normalized, rule_id, cwe_list)

                if severity == "INFO" and not cwe_list:
                    skipped += 1
                    continue

                owasp_raw = metadata.get("owasp", [])
                if isinstance(owasp_raw, str):
                    owasp_raw = [owasp_raw]

                file_path = finding.get("path", "")
                if os.path.isabs(file_path) and file_path.startswith(self.repo_path):
                    file_path = os.path.relpath(file_path, self.repo_path)
                file_path = file_path.replace("\\", "/")

                start = finding.get("start", {}) or {}
                end   = finding.get("end",   {}) or {}

                vulnerabilities.append({
                    "scanner":            "Semgrep",
                    "rule_id":            rule_id,
                    "severity":           severity,
                    "message":            message,
                    "vulnerability_type": extract_vulnerability_type(rule_id, message),
                    "location": {
                        "file":       file_path,
                        "start_line": start.get("line", 0),
                        "end_line":   end.get("line", 0),
                        "start_col":  start.get("col"),
                        "end_col":    end.get("col"),
                    },
                    "cwe":          cwe_list if cwe_list else None,
                    "owasp":        owasp_raw,
                    "confidence":   metadata.get("confidence", "MEDIUM"),
                    "code_snippet": extra.get("lines", "")[:200] or None,
                })

            except Exception as e:
                logger.warning(f"Failed to parse semgrep finding: {e}")

        if skipped:
            logger.info(f"Semgrep: skipped {skipped} pure INFO findings")

        return vulnerabilities
