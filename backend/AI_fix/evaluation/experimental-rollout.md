# AI Fix experimental rollout

## Phase 3B · Isolated project evidence

The [worker guide](../validation/worker/README.md) covers provisioning a clean
snapshot per commit. Missing prerequisites leave generated patches unverified.
Never run a repository's build in the web server process. A passing baseline
and the same passing focused tests on the edited snapshot are mandatory.

## Phases 4–6 · Planning, generation and independent review

Both roles default to off. An operator can set AI_FIX_PLANNER and AI_FIX_REVIEWER
independently. Each accepts a single profile from the table. The existing
generator stays in control of edits, including retries. Explicitly enabling
a role shares sanitized source with another provider. Before activation, verify
repository permission, upstream data handling, actual account pricing and quota.
The application cannot independently confirm provider billing.

| Profile | Expected base variable | Pinned model |
|---|---|---|
| numes | NUMES_BASE_URL | deepseek/deepseek-v4.1-flash:free |
| sandbase | SANDBASE_BASE_URL | deepseek/deepseek-v4.1-flash:free |
| tokenrouter | TOKENROUTER_BASE_URL | deepseek/deepseek-v4.1-flash-1214-free |
| nvidia | NVIDIA_BASE_URL | z-ai/glm-5.3-flash |

The corresponding provider key must be unique and its exact expected HTTPS
endpoint must already be in AI_FIX_ALLOWED_BASE_URLS. The five-provider
readiness command checks local configuration only. No profile changes the
allowlist. Restart the backend when environment settings change.

Framework, cross-file and selected complex cases can request one plan. It
contains cause, strategy, behavior to preserve and a test suggestion. Invalid
or oversized advice falls back to direct generation. The plan is not sent to
the backup provider. A requested reviewer must use a model family different
from the patch generator. Unknown families, unavailable reviewers, incomplete
reviews and flagged edits require manual review. An approval cannot override
a missing or failed deterministic check. Plans and raw review text are not
published in the dashboard.

## Phases 7–8 · Evaluation and routing

Run `python -B -m backend.AI_fix.evaluation.comparison` from the repository
root. Three arms replay identical scripted edits across 35 scenarios and 20
variants. See [saved results](comparison-results.json). This exercises selection,
fallback, withholding and publication. Counts measure software behavior.
They cannot estimate model accuracy or establish production readiness.

Adaptive ordering stays off unless AI_FIX_ROUTING=1 and AI_FIX_REVIEWED_REPORT
points to operator-approved evidence. A report must match provider, suite and
current software versions. Optional issues[language][cwe] rows specialize the
existing languages[language] scores. Compare the same paired cases, at least
30 per model. Use measured correct counts, false_approvals and seconds_per_correct.
Eligible alternatives must have zero false approvals and cannot reduce the
number correct. Correctness wins ties in sample size, then lower latency.
Scripted reports cannot select production models.

## Phases 9–10 · Inspection and controls

The review panel shows model roles and incomplete checks. Background jobs
report planning and review stages. Requests with roles enabled share a maximum
of four model calls, including transport retries. Existing per-user limits and
the request deadline still apply. Each auxiliary stage gets at most 12 seconds.
Remove both role variables and restart to return to the previous workflow.

Before releasing to production, run the container integration against a
provisioned commit, compare real independent model responses on approved
fixtures and measure end-to-end timeouts under concurrent load.

## Phase 11 · Local behavior checks

See [local verification](../validation/LOCAL.md) for the static checks and the
explicitly trusted project test runner.

## Phase 12 · Local correctness benchmark

Run `python -B -m backend.AI_fix.evaluation.phase12` for the current three-suite
benchmark. See [Phase 12 results and manual checks](phase12.md) for the
regression criteria and limitations.

### Historical baseline

Run `python -B -m backend.AI_fix.evaluation.behavior` from the repository root.
Use the backend Python environment with the parsing dependencies, a JDK with
source-file execution and Node with TypeScript stripping. The command runs
only fixed arithmetic examples in temporary directories. It never reads
repository candidates, asks a provider for edits or changes model routing.

Each language runs the same three baseline functions and 15 candidate versions.
Historical outputs must match the baseline. Candidate outputs are compared
with hand-written expectations including negative inputs, exact limits and
over-limit values. The JSON lists the inputs, expected output and actual
output of each mismatch. A missing runtime, incomplete parser check, execution
error or baseline mismatch makes the report incomplete and the command exits
nonzero. A complete report can still contain missed errors.

In the [saved run](behavior-results.json), Python, Java, JavaScript and
TypeScript each had 3 correct and 12 incorrect candidates. The source contract
flagged 6 incorrect candidates per language and no correct ones. The 6 misses
were two boundary errors, a lost lower bound, unchanged behavior and two arithmetic errors.
These counts describe one static check on repeated synthetic examples.
They do not measure model accuracy, security coverage or final API approval.

## Phase 13 · Behavior feedback and repair

See [current Phase 13 behavior repair checks](phase13.md) for the retry and
delivery tests and the comparison with the Phase 12 baseline.

### Historical baseline

Run the Phase 12 command above to reproduce the [Phase 13 results](phase13-results.json).
On the same 15 synthetic variants repeated across four languages, the source
contract flagged 40 of 48 incorrect edits, up from 24. All 12 correct edits
passed this check. The eight misses were two distinct boundary cases repeated
in each language. Correctness at equality needs a specification or tests.
These fixtures guided the implementation, so the counts show regression
coverage on known examples. They cannot estimate accuracy on new projects.

The added signals cover an arithmetic operator change on matching operands,
a lost comparison bound and identical input/output source. An unchanged edit
can already be stopped earlier by the pipeline. The check is conservative.
An intentional change to a calculation can also request review.

When source review is the outstanding concern and the mandatory scanner and
syntax checks have passed, the generator can receive protected feedback for
a different edit. This uses the configured providers, retry limits and time
budget. Setting max_repairs to zero disables the feedback retry. For parallel
generation, the existing final repair slot can use the feedback if both
initial attempts leave no passing candidate. A failed retry does not turn
the retained review candidate into a verified patch. Runtime verification
still requires independent project test evidence.

## Phase 14 · Repository assertions

See [Phase 14 coverage and manual checks](phase14.md) for additional supported
assertions and the paired boundary examples.

When structural context identifies a function, AI Fix uses remaining pinned
context reads to look for conventionally named tests. It checks a limited
subset of direct integer assertions against simple guards and return expressions.
Supported examples include Python assert equality, Java assertEquals and
JavaScript or TypeScript expect with toBe or toEqual. The backend parses the
source and never runs these tests. A contradiction requests review and can
trigger the existing repair attempt. Missing tests, unsupported operations
and ambiguous functions supply no additional evidence. A matching example
does not prove correctness or satisfy the project test requirement.

The [saved benchmark](phase14-results.json) adds one synthetic equality example
per family with inputs (7, 7) outside the runtime matrix. Compare the original
caught field with with_assertions. The examples target known misses and are
not evidence of performance on independent repositories.

## Phase 15 · Paired model measurements

Keep the routing opt-in, approved report, version, suite and configured model
requirements above. To use individual observations, set the report mode to
`paired`. Replace each aggregate score in languages, issues or backups with
a cases object keyed by unique trial ID. Keep the model field on backup rows.
Each entry has a positive elapsed time in seconds and one reviewed outcome
of correct, failed or false_approval. For example, a single observation is
`{"outcome":"correct","seconds":4.2}`. Use the same 30 or more IDs for each
model. Count partial patches and timeouts as failed and incorrectly verified
patches as false_approval. Incorrect approvals disqualify a challenger.
Elapsed time includes unsuccessful attempts. Accuracy ranks first and total
time divided by correct results breaks ties. Use operator-reviewed data only.
No report installs endpoints, activates a provider or changes the default pool.

## Phase 16 · Companion and dependency checks

A companion edit must preserve its declaration and pass the enclosing callable
check when applicable. Direct references from the affected primary method
must survive. This check compares names and does not resolve every alias or
overload. Review both files together and run the project's tests separately.

Requirements edits reject duplicate normalized package names. Package edits
reject ambiguous dependency groups. The result highlights major upgrades
and compares direct npm versions when a sibling package-lock.json is readable.
The backend does not resolve transitive dependencies or rewrite lockfiles.
Both strategies continue to require manual review.
