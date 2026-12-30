# Phase 10.2 patch reliability

## Offline comparison

Run from the repository root with the backend dependencies installed.

```powershell
python -B -m pytest -p no:cacheprovider -q backend/AI_fix/tests/test_phase102.py backend/AI_fix/tests/test_phase9_provider_evidence.py
```

The delivery check replays the same six synthetic Java cases from priority_trial.py, three High and three Critical. Each case uses a known reference edit with three JSON representations. The check requires a published diff, a passing fixture rule recheck and an exact reference match. These are scripted responses, with no provider calls or project builds.

| Response representation | Before | After |
| --- | ---: | ---: |
| Standard edit | 6/6 | 6/6 |
| Redundant action equal to edit | 0/6 | 6/6 |
| Sequential edit identifier | 0/6 | 6/6 |

Across the December 29 local log sample from 13:10 through 13:39, two of six rejected parse responses now have a valid structure. Six of seven dependency rejections showed only approved additions in the recorded import edits. One proposed an external library. These attempt counts overlap across requests. No source replay, compilation or project test was performed on those real proposals.

## Manual comparison

1. Keep the same repository commit, scanner configuration, provider pair and ordered set of High and Critical findings for both runs. Record the finding ID, rule, file and line. Use a fresh generation for each finding and flag cached responses separately.
2. Keep the source unchanged during the comparison. Record whether a diff arrived, which checks ran, whether the change applies cleanly and whether behavior is preserved. Keep unverified results separate from verified fixes.
3. Review the AI fix attempt outcomes lines in app.log for provider and rejection category. Each result counts once for delivery regardless of retry count. If detailed telemetry was already enabled, aggregate the relevant log window with the command below. The aggregate counts provider attempts separately from request totals.
4. Compare delivered diffs divided by distinct requested findings against the 85% target. For 20 findings this requires at least 17 deliveries. Review any unsafe or incomplete result even if the target is met. Hold the next phase pending manual review.

```powershell
python -B -m backend.AI_fix.evaluation.provider_evidence app.log
```

The earlier 15/17 and 7/15 windows used unmatched requests. Neither window establishes a controlled baseline.
