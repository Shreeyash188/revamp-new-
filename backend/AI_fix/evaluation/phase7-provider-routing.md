# Phase 7 provider routing

## Phase 6 retest and corrections

The December 28 retest had 15 completed jobs, nine unverified patches
and six omissions. Two searches missed the source, two edits left the
finding present and two jobs exhausted retries after invalid output or
syntax. The primary returned six rate limits on eight attempts.

The backup previously needed to reproduce source text after a narrow
edit was declined. Background repairs can now submit a span of up to
12 original lines containing the finding. The server requires the full
range to be visible and unmasked, copies its text and runs normal checks.
The new prompt requests one JSON object with unique keys. Duplicate keys,
quoted prose and incomplete edits remain invalid. A handoff says when
the scanner still matches the operation without forwarding rejected code.
Background backup corrections can use up to 45 seconds within the existing
request and attempt limits. Longer generation can increase latency.

Five focused checks failed before implementation and passed afterward.
The three scripted span cases recovered after deferral, malformed output
and an ineffective edit. These fixtures reproduce failure categories.
The six original jobs were not replayed. All 717 backend tests passed
before the Phase 7 implementation.

## Live provider benchmark

Run from the root with the approved profiles configured. This sends at
most four fixed synthetic prompts per provider and consumes provider quota.

```powershell
python -B -m backend.AI_fix.evaluation.provider_trial --live --provider PARTICLE --provider APINEX
```

The network sandbox could not reach either service. The authorized live
run used each configured endpoint and its own credential. Temperature was
zero and the output limit was 1,024 tokens. No user source or expected
answer was sent. The first three cases check exact output against fixed
references. The fourth uses a restricted AST and integer boundary probe.
Generated code is never executed. A different edit may be equivalent.

| Synthetic control | Particle 1 free | DeepSeek V4.1 Flash via Apinex |
|---|---|---|
| Java session timeout | Reference match, 2.39 s | Different edit, 11.92 s |
| JavaScript cache policy | HTTP 429, 0.58 s | Reference match, 2.70 s |
| TypeScript attempt limit | Stopped after 429 | Reference match, 2.62 s |
| Python boundary | Stopped after 429 | Behavior probe passed, 2.92 s |
| Responses / attempted | 1/2 | 4/4 |
| Applicable / attempted | 1/2 | 4/4 |
| Seconds per passing control, including failures | 2.97 | 6.72 |
| Cost per passing control | Unknown | Unknown |

Neither run returned complete cost data. The samples differ in coverage.
These controls do not establish independently verified repository fixes,
production availability or superiority. There was no prior paired trial
for this model pair. No provider or role default changed.

## Reviewed routing

Existing policy ranks models within a provider and among fallback options.
The new decision compares the healthy single-model primary and an already
approved, available fallback. It runs only with smart routing and
`AI_FIX_ROUTING=1`, outside coordinated generation and key rotation.
The live trial is explicitly unapproved and cannot activate routing.

The operator-reviewed JSON at `AI_FIX_REVIEWED_REPORT` must have mode
`paired`, approved and independent set to true, a suite identifier and
matching telemetry versions. Under `routes[language][cwe][base_url]`,
provide the configured model and a cases object keyed by at least 30
identical case IDs. Each case records outcome (correct, failed or
false_approval), positive seconds, boolean responded and applicable, and
optional nonnegative cost in a common currency. Only independently checked
outcomes belong here. The operator is responsible for evidence provenance.

The alternate must have zero false approvals, at least one correct case,
and no drop in correct, applicable or answered cases. Known cost per
correct fix cannot increase or become unknown. Ties favor lower complete
cost, then lower elapsed time per correct fix. Otherwise the configured
order remains. No report can introduce an endpoint or credential.

## Regression comparison

| Measure | Phase 6 | Phase 7 |
|---|---:|---:|
| Backend tests passed | 712 | 720 |
| Frontend tests passed | 12 | 12 |
| Saved edit replay | 5/5 | 5/5 |
| Retrieval controls | 6/6 | 6/6 |
| Scripted cases | 2,100 | 2,100 |
| Source verified | 1,620 | 1,620 |
| Public unverified | 1,860 | 1,860 |
| Public verified | 0 | 0 |
| No fix | 240 | 240 |
| Expected behavior mismatches | 60 | 60 |
| Unexpected failures | 0 | 0 |

The final backend run took 69.65 seconds with 899 warnings and no failures.
The frontend had no failures. The scripted suite digest was unchanged.
Use phase1-generation.md for reproduction and the Phase 4 context replay.

## Files and next check

Changes are in pipeline.py, deadline.py, repair/strategies.py,
providers/routing.py, routes.py, evaluation/provider_trial.py,
tests/test_provider_trial.py and tests/test_smart_routing.py, plus this
report and the generated graph. Public API and verification gates remain.
Docker is unavailable and isolated project execution remains disabled.
Repeat the same findings on the same commit, recording patch application,
finding removal and project evidence. Phase 8 remains pending.
