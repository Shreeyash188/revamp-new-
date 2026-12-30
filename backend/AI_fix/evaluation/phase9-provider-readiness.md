# Phase 9 provider evidence and production readiness

## Decision

Apinex DeepSeek V4.1 Flash is the strongest candidate for a controlled primary trial in the current pair. The strongest evidence is availability and delivered patch volume. Independent project-level correctness remains unknown. Preserve the configured OpenRouter Particle primary and reviewed Apinex fallback until a matched trial meets the existing promotion requirements. No external provider requests, credential changes or routing changes were made for this review.

## Evidence by phase

| Phase | Observed provider evidence | Interpretation |
|---|---|---|
| 0 | Mocked endpoints and synthetic edits in the original baseline | No live ranking |
| 1 | Offline generation checks and diagnostic response replay | No provider comparison |
| 2 | Inferway Qwen and SandBase DeepSeek both completed four stages and passed the direct and planned Python controls. Total HTTP time was 16.82 s versus 88.55 s. Numes hit 429 after direct generation. TokenRouter and NVIDIA GLM timed out. NVIDIA OSS returned 410 and OpenRouter GLM returned 429. | Inferway was faster on this small completed trial. No project execution. |
| 3 | The retest described before Phase 4 produced four unverified patches from seven requests. The primary hit six rate limits. | No reliable endpoint attribution |
| 4 | Seven jobs used the backup. Five patches reached review and four timed out during scanning. | Backup carried delivery. Scanner delay is separate from model failure. |
| 5 | All six primary requests hit 429. Four patches were delivered and three hit the scanner deadline. | Backup availability helped. No project evidence. |
| 6 | Nine unverified patches from 15 jobs. Six of eight primary attempts hit rate limits. | No independently verified winner |
| 7 | Particle responded to 1/2 attempted controls. Apinex responded to 4/4. Three Apinex edits matched references or passed behavior checks. Its Java edit differed. | Apinex had wider coverage. Particle was faster on the first Java case, 2.39 s versus 11.92 s. |
| 8 | Chrome run two recorded 30 DeepSeek removal passes and two Particle passes plus one Particle timeout. The remaining 19 rows lacked a patch model. The latest policy retest confirmed 14/52 before authentication expired. | 30 of 32 removal passes were attributed to DeepSeek. This is a share of successes, not a per-attempt success rate. The partial retest has no complete model breakdown. |
| 9 | Matched offline replay only. The new trace separates provider, role, delivered model fingerprint, scanner removal and final verification. | No fresh live ranking |

Sources include [Phase 2 trials](provider-trial-results.json), the [Phase 3 report](phase3-execution.md), [Phase 4 report](phase4-repository-context.md), [Phase 6 retest](phase6-targeted-repair.md), [Phase 7 results](phase7-provider-routing.md), [Chrome run two](webgoat-chrome-comparison.csv) and [the partial retest](webgoat-chrome-v13.csv). Retest observations are assigned to the phase tested, even when documented in the following phase. The WebGoat runs span the Phase 7 to 8 evaluation period.

A separate older six-case benchmark recorded legacy verified labels for Groq GPT-OSS 4/6, Gemini Flash Lite 3/6, Apinex DeepSeek 2/6, FreeModel Haiku 2/6, Kitani Qwen 2/6 and OpenRouter GLM 0/6. These six identical case labels do not establish equal runtime settings or current verification quality. Do not mix them into the later ranking.

## Availability and root cause

The local December 28 log through 21:43:44 contains 216 attempt-outcome records. Counting each recorded attempt separately gives 70 rate limits in 84 primary attempts (83.3%) and 11 in 318 backup attempts (3.5%). Five local repairs were separate. Retries, cooldowns and task mix affect both denominators. The primary and backup labels can follow different endpoints when routing changes. Old records lack reliable per-attempt provider IDs. No opt-in ai_fix_metrics entries were present in that log.

## Changes and operational contract

- routes.py records the final public decision after project validation and publication. Existing HTTP routes, response bodies, scanner gates, credentials and provider order are unchanged.
- telemetry.py adds a delivery array to the existing opt-in request report. The allowlisted provider label comes from the actual route. Local repairs are distinct. Model names are fingerprinted for delivered patches. Cache hits retain their own status. HTTP calls, logical attempts and selected patches are different counts.
- evaluation/provider_evidence.py groups by execution policy, provider and role. It ignores unrelated lines and reports malformed, unattributed and duplicate records separately. It never echoes raw lines. The test suite is tests/test_phase9_provider_evidence.py, included through .gitignore.
- pipeline.py shares the two identical background verification retry contexts. The first verification stage, timeout limits, synchronous retry and overall job deadline remain unchanged. No modules were removed.

For a controlled observation window, set AI_FIX_TELEMETRY=1 and enable INFO for backend.AI_fix.telemetry. Restart the backend for environment changes. Restrict log access and retention. Analyze only the selected deployment window from the repository root.

    python -B -m backend.AI_fix.evaluation.provider_evidence app.log

Each selected delivery can contribute one removal pass and one final verified result. An unverified patch may pass removal. Do not infer the final result from the source-check outcome alone. The summary is diagnostic and cannot enable routing. No source, messages, credentials, raw URLs, repository names or user IDs are added by the new delivery fields. Provider names and stable model fingerprints remain operational metadata. The reporter streams one line at a time and retains request IDs for deduplication. Use rotated, access-controlled input logs to bound memory. Runtime tracing adds no network calls or retries.

Rollback by restoring AI_FIX_TELEMETRY=0 and restarting. Leave AI_FIX_ROUTING disabled to retain configured ordering. To roll back the refactor, redeploy the previous build with its matching UI and backend. Keep the existing verification and project isolation policies. There is no schema migration. Rebuild reviewed routing evidence after a build fingerprint change.

## Regression evidence

| Check | Before | After |
|---|---:|---:|
| Matched scripted cases | 12 | 12 |
| Generated and applied to copy | 11 | 11 |
| Delivered with marker removed | 9 | 9 |
| Publicly verified | 0 | 0 |
| Median elapsed | 6.18 ms | 5.73 ms |
| Nearest-rank p95 | 32.80 ms | 19.65 ms |
| Scale cases | 2,100 | 2,100 |
| Scale public unverified | 1,860 | 1,860 |
| Scale no fix | 240 | 240 |
| Expected behavior mismatches | 60 | 60 |
| Unexpected failures | 0 | 0 |

See [before](phase9-before.json) and [after](phase9-after.json). No paired removal outcome changed. Small timing samples cannot establish a speedup. The scale suite digest matched scale-results.json. The offline backend suite passed 767 tests with 899 warnings, including five new provider-evidence tests. The live chat probe was excluded. The frontend API suite passed 14 tests. Graphify was refreshed.

## Remaining release conditions

The new results do not authorize a production rollout. Isolated WebGoat project tests remain unavailable. For provider selection, use at least 30 identical independently reviewed cases per route under the existing paired routing policy, including failures, elapsed time and known costs. Preserve provider approvals and never send repository content to a new endpoint for benchmarking without authorization. The current model comparison remains observational.

