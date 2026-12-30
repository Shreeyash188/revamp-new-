# Phase 4 repository context

The supplied manual log contained seven completed requests. Four delivered
unverified patches with project execution disabled. Three returned no patch.
The primary provider was rate limited six times. These observations preceded
the changes. No live model or external repository was used in this evaluation.

## What changed

The builder previously took the first two related paths in declaration order.
It missed directory entry points, helpers called by imported functions and
callers outside the selected file. Repeated fixes parsed the same files again.

The route now passes an authorized revision scope through the pipeline. The
context builder ranks referenced declarations using the finding's CWE, resolves
package entry points, includes up to two short helper definitions one level
deeper and considers a matching caller from previously indexed files. Python
test lookup includes mirrored test directories. Nearby declarations, test
examples and dependency versions still use the existing redaction and prompt
budget mechanisms. Caller references cannot be used for companion edits.

The process-local index retains immutable symbol and call metadata, paths and
content digests. It stores no file bodies, credentials or rendered prompts.
Entries require matching user, repository owner, repository, commit and path.
Fresh reads must match the indexed content before caller lines are included.
The limit is 128 files, with five-minute expiry on access, size and complexity
limits, and no indexing for missing or non-commit revisions. Set
`AI_FIX_CONTEXT_INDEX=0` to disable reuse and indexed caller lookup. Opt-in
telemetry includes an index hit count. No new services or dependencies were added.

## Measured comparison

| Measure | Phase 3 | Phase 4 |
|---|---:|---:|
| AI Fix build | e6e159bf35e0d9c9 | 74d228b3d2fb832a |
| Backend tests passed | 649 | 662 |
| Frontend tests passed | 11 | 11 |
| Saved edit replay | 5/5 | 5/5 |
| Focused retrieval controls | 2/6 | 6/6 |
| Total optional reads on six cases | 7 | 9 |
| Unrelated control declarations included | 0 | 0 |
| Scripted benchmark cases | 2,100 | 2,100 |
| Source verified | 1,620 | 1,620 |
| Public unverified | 1,860 | 1,860 |
| Public verified | 0 | 0 |
| No fix | 240 | 240 |
| Intentional behavior mismatches | 60 | 60 |
| Unexpected failures | 0 | 0 |
| Median / P95 scripted ms | 6.11 / 14.66 | 8.46 / 19.15 |

Run `python -B -m backend.AI_fix.evaluation.context_replay` for the targeted
controls. Before implementation, the same inputs ran without the new index
and CWE keyword arguments. Direct Python and TypeScript imports worked on
both builds. Python package exports, a TypeScript directory import, a third
authorization import and a nested helper were recovered after the change.
All six stayed within two initial reads and the existing estimated token
limits. A repeated same-process run required zero new declaration parses
after 12 cold parses but retained all nine source reads for authorization.

The full backend run passed in 64.56 seconds with 899 warnings. Use the
commands in phase1-generation.md for regression reproduction. The frozen
suite hash was unchanged. Scripted timing was slower in this run, which
overlapped the backend suite. It cannot establish hosted latency or real
patch accuracy. The retrieval controls are development fixtures.

## Limits

The index learns incrementally from authorized source reads. It cannot
discover every caller on a cold request. Import aliases and direct calls
are static hints, and dynamic dispatch or shadowing can defeat resolution.
The initial context window remains three seconds. Optional retry expansion
retains its own two-second window. Phase 3 live sandbox validation is still
pending. No verification requirement changed. Phase 5 has not started.

## Phase 4 manual retest and recovery

Two saved job lookups returned 404. Both fresh jobs in the reviewed log
window encountered a primary HTTP 429. One backup failed syntax checking
and one produced an unverified patch. This sample cannot establish the
overall delivery rate.

Focused background jobs with smart routing can now use one additional
backup call after a primary outage and a rejected backup response. The
correction uses the rejection details and original source. It consumes
quota, has a 20-second generation cap and requires time for verification.
The client clears completed no-fix jobs from session storage. Expired
jobs require an explicit retry.

Four simulated 429 cases previously stopped at the rejected backup.
All four recovered with a valid scripted correction. Repeated invalid
output stayed withheld. Synchronous requests and disabled repairs kept
their limits. The backend passed 669 tests with 899 warnings and the
frontend passed 12 tests. All six retrieval controls and five saved edits
passed. The 2,100 scripted cases had zero unexpected outcomes, including
the expected 60 behavior mismatches and 240 no-fix results. The remaining
1,860 public results were unverified. Live recovery still needs confirmation.

## December 28 consistency retest

Seven completed jobs used the backup. The primary was rate limited five
times, timed out once and deferred once. Five patches reached review.
Four of those exhausted the 30-second scan window. Project tests were
disabled for all five. The log does not establish whether repeated jobs
used identical source and findings.

Two paths ended without a patch. A backup declined a pinned edit after
a primary outage. Another backup returned an invalid abstention after
the primary deferred. Focused background jobs can now use the existing
third call in either case. The first path permits adjacent visible lines
and the second requests a well-formed response. Full-edit deferrals
remain terminal on the backup. No provider prose is forwarded.

Background Semgrep checks now have up to 45 seconds for two scans or
25 seconds with an existing baseline. The overall deadline still applies.
For manual review, repeat the same finding at the same commit and compare
attempt outcomes, patch content, finding removal and project test status.
