# Phase 6 repair comparison

The offline test_policy_comparison runs the same deterministic generators
through each policy with three configured models and two allowed repairs
per model. It uses the local Python verifier and checks the expected
replacement. No providers, customer repositories or live scanners are used.

| Outcome | Legacy calls | Focused calls | Extended calls |
| --- | ---: | ---: | ---: |
| Initial success | 1 | 1 | 1 |
| Success after feedback | 2 | 2 | 2 |
| Second model succeeds | 4 | 3 | 4 |
| Only third model returns valid JSON | 7 | 4 | 7 |
| Repeated syntax failure | 9 | 3 | 9 |
| Total | 23 | 13 | 23 |
| Correct fixes | 4 | 4 | 4 |
| Calls per correct fix | 5.75 | 3.25 | 5.75 |

These scripted cases exercise scheduling. They cannot establish live
accuracy, cost savings or a production rate. The interactive endpoint
still allows at most two attempts across providers. A longer run can use
an alternative after a failed repair and continue through remaining
distinct models if all output was malformed. Use extended for workloads
where additional repairs yield correct results.

Compare the retry_policy field in opt-in telemetry with independently
reviewed outcomes before drawing conclusions about real usage. Count
all attempts, including failures. Use AI_FIX_RETRY_POLICY=legacy to roll
back scheduling independently. Every mode retains deterministic rejection
reuse and rechecks transient verification evidence once within the same
verification budget. Unresolved outages never trigger new generation.
