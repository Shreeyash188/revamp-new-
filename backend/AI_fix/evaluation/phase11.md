# Phase 11 manual checks

Keep the backend running. Use an existing scan and a reviewed example for AI Fix. The browser's network controls affect localhost traffic as well as internet requests. They do not simulate the backend's connection to GitHub or a model provider.

1. With the network available, start one scan. Double-clicking while eligibility is pending should start at most one scan. If the submission response is lost, check Scan History before trying again.
2. After polling begins, switch the browser offline. After six consecutive failed reads, polling should pause. Restore connectivity and resume the same scan. Confirm that there is no second scan POST.
3. Interrupt the results download. On reconnect the app should request the same result. A completed scan with an empty findings list is valid.
4. Open AI Fix and wait for a job ID. Briefly disconnect, then reconnect. Confirm the job ID stays the same. After six consecutive failures, retry in the same tab with session storage enabled. An expired job requires explicit regeneration.
5. Inspect the patch and verification details. Missing project tests should leave the verdict unverified. Review changes to authorization, data writes, return values and error paths before applying.

Each AI Fix poll times out after 10 seconds. Scan status and download requests time out after 15 and 60 seconds respectively. These limits apply per request. A healthy long-running job can continue. A backend outage, expired credentials, lost job state or an unavailable provider can still prevent completion.

## Optional limit review

When AI Fix displays a supported diff, open **Fix details** and look for **Check boundary values**. Enter the intended inclusive minimum or maximum from the project's requirements. For example, a comparison rejecting totals greater than or equal to 10 implies an integer maximum of 9. If the required maximum is 10, the review shows 10 as a counterexample. Check other guards and run project tests before drawing a conclusion.

The browser recognizes up to four changed single-line integer comparisons in a single-file diff with a return of -1. It supports simple names and sums or differences of two names. Each comparison is considered independently. Complex expressions and unsupported formats may have no suggestions. Values stay in the current review and have no effect on generation, verification, delivery or feedback.

An integration test generates diffs from the four-language fixtures. With the intended limits supplied explicitly, the browser identifies 20 conflicts and 16 matching repairs. The automatic benchmark remains at 44 of 64.

## Synthetic behavior results

The offline evaluation repeats each case family in Python, Java, JavaScript and TypeScript. Counts include those repetitions. They measure detection of seeded regressions, not the percentage of useful patches delivered.

| Set | Incorrect edits | Flagged by structural checks | Flagged with literal assertions | Correct edits flagged |
|---|---:|---:|---:|---:|
| Original | 48 | 40 | 48 | 0 of 12 |
| Harder set before revisions | 64 | 24 | 28 | 0 of 16 |
| Same harder set after revisions | 64 | 44 | 44 | 0 of 16 |

The single-assertion benchmark remains unchanged. The new checks catch 16 previously missed edits involving altered arithmetic, omitted operands and weakened guards. The 20 remaining misses are four inclusive or exclusive endpoint mistakes and one incorrect credit limit repeated in four languages. The lone example at (7, 7) cannot distinguish those edits from the intended behavior. This set has now been inspected during development and should be treated as a regression suite.

The separate `test_supplemental_boundary_evidence` test supplies explicit expected outputs on different inputs, including values on both sides of each limit. With these additional examples, the assertion checker detects 64 of 64 incorrect edits and flags none of the 16 correct edits. These tests are written for the known examples. They do not establish coverage on an unfamiliar repository. The checker only uses available repository evidence and never infers an intended business limit from the patch.

For manual review, test the exact cutoff and values one and two steps to either side. An incorrect calculation can coincidentally produce the expected error code one step beyond a limit. For trusted local examples see [local verification](../validation/LOCAL.md). The web runner requires a separately configured isolated environment.
