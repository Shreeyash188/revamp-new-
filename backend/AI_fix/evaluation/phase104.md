# Phase 10.4 verification report

The previous manual run delivered 17 of 20 patches. This phase addresses three failure patterns from those logs. The real findings have not been replayed, and no application repository patch was applied.

## Repair changes

- For session writes, preserve authentication behavior and avoid editing masked lines. Require an existing trusted source for identity. Avoid caching credentials or wrapping the original input in an invented helper.
- For SQL sorting, map supported keys to hardcoded identifiers or constant statements. Do not pass the original input through the switch. Preserve parameter binding and reject unsupported keys.
- For uploads, use a single trusted destination throughout file operations and logging. Prefer server-generated names only where compatible. Defer if the original contract cannot be maintained.
- Accept a redundant apply label on one complete, unambiguous exact edit. Continue checking the original search text, privacy, syntax, behavior and scanner evidence.

## Measured scanner time

Each row times two sequential CLI runs on a synthetic Java fixture, first the original and then a hand-written correction. Both modes produced identical rule, line, end line and column evidence and no remaining match on the corrections. The test does not measure total job time, model latency or repository builds.

| Fixture | Standard (s) | Native (s) |
| --- | ---: | ---: |
| Session | 15.498 | 2.768 |
| Sort | 13.783 | 1.966 |
| Upload | 18.289 | 1.758 |
| Total | 47.570 | 6.492 |

The reduction was 86.4% in this run. Windows Java checks use the installed Semgrep CLI's experimental native mode by default. Automatic mode falls back to the standard CLI for unsupported report formats. Set AI_FIX_SEMGREP_MODE=standard to force standard execution. Other languages keep their standard execution path.

The in-memory baseline cache holds up to 128 positive original reports for 180 seconds. Keys digest source, path, rule configuration, scanner metadata and mode. Empty reports, scanner failures and patched results never populate the cache. AI_FIX_BASELINE_CACHE=0 disables cross-request reuse. The backend logs the scan role, mode, time and baseline hits.

In a separate run through verify_patch, the corrected session, sort and upload examples passed the four source checks in 4.59, 1.39 and 1.33 seconds. Moving the original code without fixing it failed the selected rule check on all three cases. Hand-written references compiled and passed JDK 17 assertions. No model-generated code was executed.

## Provider checks

Each provider received three synthetic High cases individually. Checked outcomes are provisional because project tests did not run. The Apinex first pass omitted production JSON and thinking settings and produced two parse failures and one transport timeout. The table uses the separate corrected Apinex run.

| Provider | Session | Sort | Upload |
| --- | --- | --- | --- |
| Kitani Qwen4 35B | Source checks passed | Source checks passed | Rule removed, behavior review required |
| Apinex DeepSeek V4.1 Flash | Source checks passed | Parse failed | Source checks passed |
| FreeModel GPT-6 Luna | Source checks passed | Requested context | Rule removed, behavior review required |

The full offline suite passed 844 tests with 899 warnings on the final run. One endpoint equivalence test failed on the initial run and passed both in isolation and on the full rerun. Its transient cause remains unconfirmed.

## Manual review

Use fresh generations on the same commit and the three previously rejected findings. Verify behavior for authentication, valid and invalid sort keys, file contents and destination handling. Compare total job and scanner time separately. Keep project-test status distinct from source checks. For a controlled delivery comparison, repeat the original 20 findings once each.

Reproduce the offline tests and scanner measurements from the repository root.

```powershell
python -B -m pytest -p no:cacheprovider -q backend/AI_fix/tests backend/AI_fix/provider_fallback_tests.py --ignore=backend/AI_fix/tests/test_chat_path.py
python -X utf8 -B -m backend.AI_fix.evaluation.phase104 standard
python -X utf8 -B -m backend.AI_fix.evaluation.phase104 native
```
