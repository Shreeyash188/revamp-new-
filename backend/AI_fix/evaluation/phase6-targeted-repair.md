# Phase 6 failure-aware repair

## Phase 5 retest and prerequisites

Six background requests in the December 28 log all encountered primary
HTTP 429. Three fallback responses hit the output limit. Two requests
ended without a patch, including one response containing separate search
and replace objects. Three of the four delivered candidates exhausted the
45-second scan window. None had isolated runtime evidence.

Repeated rate limits now trigger minimum cooldowns of 30, 120 and 240
seconds with single-probe recovery. Longer provider delays still win.
An approved backup correcting an incomplete response can use up to 45
seconds instead of 20 within the overall deadline and verification reserve.
Only a complete JSON pair with one exact, unique original search can be
joined. Normal schema, application and verification checks still apply.

Original and candidate Semgrep processes can run concurrently in separate
temporary directories on background jobs after cheap gates. Two extra
worker slots bound candidate concurrency. Both use the same local rule.
Cold loads share a lock and the most recent parsed rule catalog is reused.
This trades memory and concurrent CPU for shorter wall time. Neither
source files nor scan verdicts are stored in the shared catalog.

The initial concurrent runs timed out under test load. Without other tests
the Jinja and Flask controls took 34.5 and 36.9 seconds. Sharing a cold
load alone still produced one timeout. With the catalog cache the final
run took 25.8 and 10.2 seconds. Both installed Semgrep rules showed one
match before and zero after. These are individual synthetic observations.
The first backend regression passed 699 tests and the final pre-phase
verification, hybrid and routing checks passed 80 tests.

## Targeted recovery

The existing pipeline already resolves searches on the original snapshot,
expands context for missing evidence, filters duplicates and rechecks
transient scanner failures. Two gaps remained. A syntax error required
resending the entire set of edits. Project evidence arrived after the
pipeline released its repair history and quota.

* After a syntax failure in two to six exact edits, the same provider and
  model can revise one replacement by its one-based index. Original searches
  and anchors remain fixed. The complete candidate goes back through
  application, guardrails, syntax, scanner and applicable project checks.
* Eligible first source-verified candidates with a pinned image and time
  remaining run the project gate before releasing the repair budget.
  A passing baseline and a confirmed build, type, focused test or regression
  failure permit a correction. Only a fixed failure category enters the
  prompt. Raw worker output and test names stay out. Identical failed
  candidates are withheld. Other outcomes use the existing publication
  policy and do not spend a generation attempt.
* Coordinated generation, extra roles, local fixes and short deadlines keep
  their existing project validation path. Public API, project test
  requirement, provider allowlist, token ceilings and attempt limits remain.

## Evaluation

| Measure | Phase 5 | Phase 6 |
|---|---:|---:|
| Two-edit syntax control recovered by a single replacement | 0/1 | 1/1 |
| Backend tests passed | 695 | 712 |
| Frontend tests | 12/12 | 12/12 |
| Saved edit replay | 5/5 | 5/5 |
| Context retrieval controls | 6/6 | 6/6 |
| Scripted cases | 2,100 | 2,100 |
| Source verified | 1,620 | 1,620 |
| Public unverified | 1,860 | 1,860 |
| Public verified | 0 | 0 |
| No fix | 240 | 240 |
| Intentional behavior mismatches | 60 | 60 |
| Unexpected failures | 0 | 0 |

The final backend run took 70.83 seconds with 899 warnings and zero failures.
The frontend had zero failures. A scripted project regression recovered on
the second distinct edit. An identical retry was withheld without rerunning
project tests. Five controls covering pass, skipped, timeout, error and
snapshot mismatch each consumed one project evaluation and one model call.

The scripted suite digest remained d8bb2664e393867cdfc97df19437231887dea7345e234ca4a7be2fc363871134.
Use phase1-generation.md for reproduction and run the context replay in
phase4-repository-context.md. New scenarios use simulated providers and
project outcomes. No live model or customer project was tested. Docker
and a configured pinned test image were unavailable. Real provider
capacity and scanner timing under concurrent load remain uncertain.

Implementation files are deadline.py, provider_health.py, verification.py,
pipeline.py, routes.py, repair/classifier.py and repair/strategies.py.
Controls are in tests/test_hybrid.py, tests/test_smart_routing.py and
tests/test_phase6.py. The knowledge graph was refreshed. For the next
manual gate, repeat the same findings at the same commit and compare
attempt history, selected edit and verification evidence. Phase 7 is pending.
