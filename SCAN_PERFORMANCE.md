# Scan performance and CPU scheduling

> Historical reference. See the [current project guide](README.md) for setup, runtime behavior and validation.

Full Semgrep scans now create a size-aware execution plan instead of sending
the entire repository to one Semgrep process.

## What changed

1. The scanner walks the repository once, excluding the existing scanner skip
   directories, and records each candidate file's byte size.
2. Large files are assigned first to the least-loaded batch. This avoids one
   thread receiving the slowest files while other threads are idle.
3. Large repositories run several Semgrep subprocesses concurrently through a
   Python thread pool. Small repositories stay on the single-process path so
   process startup does not make them slower.
4. Semgrep `--jobs` is divided across the subprocesses. On an 8-core machine,
   the default plan is normally four processes with two Semgrep jobs each
   (eight CPU jobs total). On a 4-core machine it is normally four processes
   with one job each.
5. The log records the plan, including file count, total bytes, largest file,
   workers, jobs per worker, and files over the per-target byte limit.
6. Full-scan history now stores the actual Semgrep target file count instead of
   always storing the route's `max_files` value.

## Configuration

These environment variables are optional. The defaults are conservative:

| Variable | Default | Purpose |
| --- | ---: | --- |
| `SEMGREP_MAX_WORKERS` | `4` | Maximum parallel Semgrep processes |
| `SEMGREP_SHARD_MIN_FILES` | `80` | Minimum files before sharding |
| `SEMGREP_SHARD_MIN_BYTES` | `2097152` | Minimum repository bytes before sharding |
| `SEMGREP_MAX_TARGET_BYTES` | `500000` | Per-file Semgrep byte limit |

The scheduler never requests more Semgrep jobs than the available CPU count.
Increasing `SEMGREP_MAX_WORKERS` can increase RAM use because every process
loads the configured rules. Start with the default and change one setting at a
time while watching Task Manager CPU, memory, disk, and the `scanning.log`
plan/timing entries.

## Verify on the real repository

Run the scanner using the same repository and commit for both measurements.
Do not print or commit the existing `.env` file or any token.

```powershell
python -c "import time; from backend.scanning_repos.utils import detect_languages; from backend.scanning_repos.scanner_core import VulnerabilityScanner; p=r'C:\path\to\local\repo'; langs=detect_languages(p,max_files=10000); t=time.perf_counter(); findings,error=VulnerabilityScanner(p,langs).scan(use_cache=False); print({'elapsed_s':round(time.perf_counter()-t,2),'findings':len(findings),'error':error,'languages':sorted(langs)})"
```

Compare the wall-clock time, finding count, and errors. A valid speed result
must keep the finding count and error state comparable. The intended target is
approximately 5–10 minutes for a repository whose current 30-minute time is
CPU-bound and large enough to use the parallel plan. Clone/network time,
database writes, slow rules, and disk speed can prevent that target; the log
will show whether Semgrep or another stage is the bottleneck.

The built-in scheduler tests can be run offline:

```powershell
python -m unittest backend.scanning_repos.scanner_semgrep_tests -v
```
