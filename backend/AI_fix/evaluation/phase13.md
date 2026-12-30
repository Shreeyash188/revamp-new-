# Phase 13 behavior feedback and repair

## What changed

The previous feedback gave the same advice for most behavior changes. An optional
repair rejected by the call limiter could also hide an earlier review candidate.

For a supported integer assertion conflict, the checker now tests whether changing
one strict or inclusive comparison at equality would explain the mismatch. It
offers a hint only if exactly one comparison works and the change agrees with
the other supported examples checked. This local calculation uses parsed trees.
It does not execute repository code or insert the change into the user's patch.
The hint contains fixed text and an operator. It omits test inputs, expected
values and test source. Ambiguous examples still trigger review.

Other feedback distinguishes calculations, conditions and state changes.
The existing model order, retry budget, verification gates and deadlines stay
in force. A denied optional repair may return an earlier review candidate
only with passing syntax, finding-removal and new-finding checks and no failed
checks. The candidate stays unverified. A denied initial call still stops
generation. No additional repository requests or model slots were added.

## Paired offline replay

Each row uses the same scripted first reply with zero and one allowed repair.
Run `python -B -m pytest -q backend/AI_fix/tests/test_phase13.py` from the root
for the regression checks.

| Scenario | Repair disabled | Repair enabled | Calls when enabled |
|---|---|---|---:|
| First edit passes | Pass | Pass | 1 |
| Second reply corrects equality | Review | Pass | 2 |
| Empty retry | Review | Review | 2 |
| Duplicate retry | Review | Review | 2 |
| Retry quota exhausted | Review | Review | 1 |

Pass here describes the source contract. A patch was available in all five cases
under each setting. All ten results remained unverified without project tests.
The scripted example demonstrates selection and retention, not model accuracy.

The [Phase 12 benchmark](phase12.md) reproduced the saved results for all 200
candidates. Detection stayed at 48/48, 44/64 and 20/36. No correct fixture was
flagged. The 36 missed edits still require more evidence. The benchmark does
not measure delivery on live providers.

## Manual check

Use the same saved findings and commit as the previous 18/20 run. For each
fresh request, record whether a diff is available, how many calls were used,
and whether source review or project tests are outstanding. In Fix details,
compare the repair history and the final verdict. A clean first edit should
not trigger a behavior retry. Check the actual result at the intended limit
and immediately to either side. A cached result does not exercise a fresh
repair. Compare all 20 requests before drawing conclusions about delivery.

Setting the existing max_repairs argument to zero disables optional behavior
repairs for a caller. No database or provider configuration migration is needed.
