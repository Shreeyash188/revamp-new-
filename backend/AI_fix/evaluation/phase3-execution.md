# Phase 3 execution verification

## Status

The code and offline checks are complete. Live sandbox acceptance is pending.
This host reported `disabled`, `docker_missing` and `registry_missing_or_invalid`.
No runtime, external repository or provider was installed or invoked for the
live check. No production configuration was changed.

The supplied manual log contained 14 result lines. Eight candidates skipped
project execution and remained unverified. Two of those also had a source
contract review flag. Six requests returned no patch. Twelve primary calls
were rate limited. These observations precede the Phase 3 changes.

## Behavior

The existing web comparison now requires a configured sandbox runtime on top
of Docker isolation. It validates source identity, runs applicable type and
build checks, compares the completed focused tests, and supports additional
reviewed regression cases for the patched version. The runner recognizes
Node's built-in test command alongside pytest, Jest and Vitest. Java keeps
its existing offline path. The trusted local CLI remains separate.

Missing evidence and a failing original keep candidates unverified. Confirmed
integrity failures and new failures with a passing baseline withhold the edit.
The UI labels failed checks as rejected using the compatible no_fix response.
Timing, completed test counts and abbreviated suite digests appear in project
check details on successful runs. The policy version changed to execution-v10
to invalidate previous cached decisions and stale completed jobs.

## Regression comparison

| Offline measure | Phase 2 | Phase 3 |
|---|---:|---:|
| Build fingerprint | 2161a6db3a104ec8 | e6e159bf35e0d9c9 |
| Backend passed | 630 | 649 |
| Frontend passed | 11 | 11 |
| Saved edit replay | 5/5 | 5/5 |
| Scripted cases | 2,100 | 2,100 |
| Source verified | 1,620 | 1,620 |
| Public unverified | 1,860 | 1,860 |
| Public verified | 0 | 0 |
| No fix | 240 | 240 |
| Deliberate behavior mismatches | 60 | 60 |
| Unexpected failures | 0 | 0 |
| Median / P95 scripted ms | 9.16 / 20.62 | 6.11 / 14.66 |

Same scale suite hash as Phase 2. Use the commands in phase1-generation.md.
The scale suite omits project execution, so it measures neither runtime
verification accuracy nor production latency. Backend tests finished in
68.69 seconds with 890 warnings. Focused TypeScript checks and an in-memory
Vite build passed. The build warned about stale browser compatibility data.

The trusted fixtures ran real Python, JS and TS tests. A separate Node fixture
exercised the worker program on disposable copies, including a positive edit,
behavior loss, regression-only failure and source mismatch. Docker behavior
was simulated. Host isolation, daemon configuration and actual image contents
were not validated. An operator must provision the runtime and pinned images,
then exercise the baseline and a known-good and known-bad edit through the
web flow before live acceptance. See ../validation/worker/README.md.

Multi-file execution remains unsupported. Repository tests are untrusted
and their coverage and integrity require independent review. No automatic
commit, merge or dependency installation was added. Phase 4 has not started.
