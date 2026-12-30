# AI Fix Phase 0

Run the offline suite from the repository root.

    python -m pytest -q backend/AI_fix/tests backend/AI_fix/provider_fallback_tests.py

Local live-provider probes are excluded from pytest collection. The endpoint replay uses mocked authentication, database results, source reads and provider HTTP responses. External Semgrep verification is disabled for replay. The suite checks contract equivalence, retry attribution, parallel request isolation and privacy of the metrics record.

## Synchronous API

POST /api/ai/fix-vulnerability uses the request and response schemas frozen in contract.json. Authentication and commit-pinned source access use the existing session. The database finding determines the source location. A verified patch returns HTTP 200 with success true. Exhausted attempts, including provider unavailability, return HTTP 200 with success false and status no_fix. The error can appear in vulnerability_analysis and changes_made. Treat both as sensitive.

Failures use a JSON detail string except for FastAPI validation errors, which use a detail array.

| HTTP | Current conditions |
| --- | --- |
| 400 | Invalid source path |
| 401 | Anonymous user or missing GitHub session |
| 403 | GitHub denied access |
| 404 | No matching owned finding or file missing at the scanned commit |
| 409 | Ambiguous match or missing, invalid or inconsistent commit |
| 413 | File exceeds configured size |
| 415 | Non-file, unsupported encoding or binary content |
| 422 | Request failed schema validation |
| 429 | Local call budget exhausted |
| 500 | Missing provider or model configuration, or unhandled pipeline failure |
| 502 | GitHub read or decoding failure |
| 503 | Database unavailable |

## Reproducibility

baseline.json records the local environment on 2026-12-21. The base commit alone cannot identify the dirty checkout. The build fingerprint covers main.py and the AI Fix package, with separate custom, template and external rule fingerprints. Model identifiers are ordered. A matching identifier does not guarantee that a remote provider serves identical weights.

Enable AI_FIX_TELEMETRY=1 and INFO logging to collect one ai_fix_metrics JSON record per handler invocation. Set it to 0 to disable. Framework validation errors occur before handler entry. The request ID and attempt number identify each attempt. A null failure means verification passed. Nested calls record actual HTTP attempts including token-field retries and model switches. A null HTTP code indicates no response.

All durations are milliseconds. Authorization excludes database time. Initial context appears at request level and prompt preparation under each attempt. Model time includes generation and provider waits. Generation includes transport. Verify includes syntax and parallel security checks. Avoid summing inclusive measurements. Missing steps were not reached. Only use the metrics record for reporting. Ordinary application logs and feedback records have separate privacy properties.

## Evaluation scope

regression.json contains 18 synthetic edit pairs with five conditions each. Exact and CRLF cases check the expected normalized text and indentation. Duplicate matches must be rejected, absent files must yield 404, and an empty edit response on already corrected input must yield no_fix. These are mechanical regression checks. They do not establish patch correctness or measure whether a live model chooses to abstain.

The five heldout.json cases use different edits and are reserved for later comparison. Routine tests check separation only. Independent fixture review, live timing and project-level validation remain outstanding.

## Offline scale benchmark

From the repository root in PowerShell, run the benchmark in a separate process.
It temporarily substitutes fixture scanner rules and scripted generators.

    $env:PYTHONUTF8 = '1'
    python -m backend.AI_fix.evaluation.scale --variants 60 > backend/AI_fix/evaluation/scale-results.json

The default matrix covers 35 scenarios with 60 variants each. Variants change
paths, line endings, source layout or values. They are correlated repetitions.
Sixteen scenarios use existing regression patterns with supported language
adapters. Half of those requests start with a malformed provider response.
Go and Ruby remain in the mechanical regression suite.

The report gives source-check verdicts and public verdicts separately.
The benchmark does not run project tests, so any publicly verified result is
a failure. The partial control intentionally substitutes a constant return.
Its behavior is compared against a positive-value check for three inputs.
Behavior mismatches are reported independently of pipeline contract failures.
The CLI exits nonzero for unexpected routing, content, status or delivery.
The suite hash identifies the generated inputs and expectations. Timings
include local orchestration only. This report is unsuitable for provider
ranking or estimates of real-world repair accuracy.
