# Semgrep optimization rules

> Historical reference. See the [current project guide](README.md) for setup, runtime behavior and validation.

Preserve these performance and coverage rules when changing the Semgrep
scanner:

- Keep `.svg` files in Semgrep targets because they can contain XSS.
- Exclude generated, lockfile, map, snapshot, declaration, binary, and asset
  files using the scanner's `SKIP_FILES` and `SKIP_SUFFIXES` filters.
- Do not silently drop legitimate source files solely because they exceed
  `SEMGREP_MAX_TARGET_BYTES`; let Semgrep enforce `--max-target-bytes`.
- Use relative repository target paths and run Semgrep with the repository as
  its working directory.
- Keep Windows command lines below the 28,000-character guard by splitting
  target shards before invoking `subprocess.run`.
- Use the configured shard thresholds and `SEMGREP_MAX_WORKERS` to avoid
  recompiling rule packs unnecessarily for small and medium repositories while
  still scaling to large repositories.
- Load `master-devops.yaml` only when DevOps/IaC files or directories are
  present.
- Keep `SEMGREP_RULE_TIMEOUT` and `SEMGREP_JOBS_PER_WORKER` configurable via
  environment variables. Automatic Windows jobs should remain conservative
  for shards containing fewer than 50 files.

Current defaults:

```text
SEMGREP_SHARD_MIN_FILES=350
SEMGREP_SHARD_MIN_BYTES=8388608
SEMGREP_MAX_TARGET_BYTES=250000
SEMGREP_RULE_TIMEOUT=5
SEMGREP_JOBS_PER_WORKER=0
```
