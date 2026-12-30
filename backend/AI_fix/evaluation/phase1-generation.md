# Phase 1 generation reliability

The comparison uses the working tree at base commit 63938d7. The AI Fix build
fingerprint changed from `1d499cab115e46f3` to `6ca88ec31f15c964`.
The scale suite stayed at
`d8bb2664e393867cdfc97df19437231887dea7345e234ca4a7be2fc363871134`.

| Offline measure | Phase 0 | Phase 1 |
|---|---:|---:|
| Backend tests passed | 594 | 622 |
| Frontend tests passed | 9 | 9 |
| Saved edits matching expected output | 5/5 | 5/5 |
| Scripted cases | 2,100 | 2,100 |
| Source checks verified | 1,620 | 1,620 |
| Public unverified | 1,860 | 1,860 |
| Public verified | 0 | 0 |
| No fix | 240 | 240 |
| Backup calls | 600 | 600 |
| Intentional behavior mismatches | 60 | 60 |
| Unexpected scenario failures | 0 | 0 |
| Median scripted trial, ms | 10.26 | 8.95 |
| P95 scripted trial, ms | 23.05 | 21.13 |

Timings use consecutive start and end readings of the scale runner's
performance clock, pooled across trials. One run per build cannot establish
a speed improvement. The suite uses correlated variants, scripted responses
and fixture scanners. It deliberately omits project tests.

## What changed

Repeated model timeouts and HTTP 408 responses now pause the affected model
through the existing breaker. Endpoint outages and rate limits retain their
own scope. A local request expiry does not penalize the provider. A recovery
probe can restore a model. Only configured, eligible destinations participate.

The parser accepts a leading BOM, uppercase JSON fences and a single trailing
separator at a decoder error position. It never completes a truncated response
or selects between multiple objects. Search matching, anchors, fingerprint
checks, patch guardrails and verification remain mandatory where applicable.
GitHub reads reject invalid UTF-8 and conflicting path or blob metadata.

An overlapping synchronous request can share work only after authorization
and source retrieval, with identical scope and regeneration intent on one
event loop. A completed partial result is never cached. Background jobs keep
their existing ownership and deduplication rules.

The public response schema is unchanged. Read attempt_history in order.
The existing outcome distinguishes timeout, unavailable, rate_limit, parse,
apply, verification and deadline. An apply failure can include reason
target_not_found, conflict, invalid_edit or no_change. A final repeated
candidate rejection can carry repair=exhausted. Check individual verification
statuses for syntax, scanner and project-test evidence.

## Replay and limitations

The first 21 local diagnostic records had the same newline-joined SHA-256
before and after testing, `f7898dfd73d6a91f7398b62f6089a219102b28905c3a4490ee8120b4f3097ee2`.
Replaying JSON extraction and raw diff recognition on their saved responses
recognized 13 envelopes on each build. Eight remained unreadable. One of
the 13 had previously failed schema validation. The log lacks original
snapshots, so these results establish neither patch applicability nor
real-world recovery. No provider response bodies are reproduced here.

Using the same valid edit with four formatting variants (object trailing
comma, array trailing comma, BOM, uppercase JSON fence), recovery changed
from 0/4 to 4/4. Both builds rejected all four negative controls (two objects,
duplicate key plus trailing comma, truncation, appended prose). Additional
negative tests exercise duplicate fields, nonfinite values, ambiguous matches
and verification rejection. The original diagnostic log stayed at 21 rows.

## Reproduction from the repository root

```powershell
$env:PYTHONUTF8 = '1'
python -B -m pytest -p no:cacheprovider -q backend/AI_fix/tests backend/AI_fix/provider_fallback_tests.py
node --test frontend/aiFixApi.test.mjs
python -B -m backend.AI_fix.evaluation.benchmark
python -B -m backend.AI_fix.evaluation.scale --variants 60
```

The final backend run passed 622 tests with 698 warnings in 60.72 seconds.
No live model or external repository was evaluated. For real finding review,
record the scanned commit, rule, attempt outcomes, elapsed time, evidence
and independently observed behavior. Keep raw source and credentials private.
Missing required project evidence must still yield an unverified candidate.
Phase 2 remains pending manual review.
