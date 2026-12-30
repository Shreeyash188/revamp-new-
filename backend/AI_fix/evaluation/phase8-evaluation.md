# Phase 8 remediation evaluation

The new policy remains under evaluation. No promotion or automatic patch application is authorized by these results.

## Matched offline replay

Both runs use the frozen remediation.json matrix, the same offline fixture provider and model, and identical routing settings. The files phase8-before.json and phase8-after.json include the dataset and prompt fingerprints, execution policies, timings and per-case outcomes. The fixture rule checks an exact marker. Its disappearance only measures the scripted check. These snippets do not establish production accuracy.

| Measure | execution-v12 | execution-v13 |
| --- | ---: | ---: |
| Generated edit per case | 11/12 | 11/12 |
| Successfully applied to source copy per generated edit | 11/11 | 11/11 |
| Delivered with marker removed | 10/12 | 9/12 |
| Regression among delivered edits with an explicit fixture check | 1/4 | 0/3 |
| Publicly verified | 0/12 | 0/12 |
| Independently confirmed public fixes | 0/12 | 0/12 |
| False verification among audited public fixes | unavailable | unavailable |
| No fix due to source contract | 1/12 | 1/12 |
| No fix on manual review control | 1/12 | 1/12 |
| Other rejection | 0/12 | 1/12 |
| Removal recovered on retry | 1/1 | 1/1 |
| Median elapsed time | 6.6 ms | 18.2 ms |
| Nearest-rank p95 | 35.0 ms | 87.3 ms |
| Cost per independent fix | unavailable | unavailable |

The only lost delivery was the deliberately incorrect Java markup removal control. The original source has a String parameter. The proposed bare output called get() on it. The revised guard rejects the proposal. The existing constant-return regression remained blocked. The manual authorization case has no supplied policy. No runtime tests ran on generated edits. Functional checks here are narrowly scoped fixture expectations. The sample is too small to infer timing trends.

## Independent behavior holdout

phase8-holdout.json records execution of fixed synthetic programs in Python, Java, JavaScript and TypeScript. Each runtime checked 20 variants over 256 input pairs. Across the four runtimes, the source contract flagged 20 of 64 intentionally incorrect variants and missed 44. Including the supplied assertion checks caught 24 of 64. No correct control was flagged. These are contract misses, separate from end-to-end false verifications. Do not waive isolated project tests.

## Hosted evaluation

webgoat-chrome-v13.csv separates the fresh signed-in Chrome retest from the three earlier runs. Pending and unconfirmed rows are excluded from all outcome counts. The saved 52-finding scan includes multiple rules at a single location. Preserve row, severity and rule identity. UI evidence does not establish a fixed provider configuration, independent security review, project behavior or cost. Keep hosted observations separate from controlled comparisons.

## Reproduction

Run from the repository root in an isolated process.

    python -B -m backend.AI_fix.evaluation.remediation
    python -B -m pytest -q backend/AI_fix/tests/test_phase8_remediation.py
    python -B -c "from backend.AI_fix.evaluation.behavior import run; import json; print(json.dumps(run(holdout=True)))"

Pass the original and new reports to remediation.compare. It rejects mismatched datasets, providers, models, modes, settings or case sets. Any delivered candidate lacking required evidence blocks eligibility. Preserve each report before changing a policy. Record actual hosted metadata and independent review outcomes separately. Missing cost, timing, verification or behavior evidence must remain unknown.

