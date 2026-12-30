# AI Fix release checks

## What the current evidence means

The synchronous route remains the default. Every language requires project evidence
for a verified API response. Without a qualifying worker, candidates require
manual review. An original build failure cannot establish a new
regression. A patched compile or focused test failure after a passing baseline
withholds the diff. A changed set of executed test names requires review.
Passing focused tests cannot establish complete behavioural equivalence.

The [saved edit replay](replay.json) has one case each for Java, Python,
JavaScript, TypeScript and Go. It measures local edit application only.
Costs are unknown. No provider ranking or production accuracy estimate
can be inferred from this replay.

## Patch delivery

The API includes an optional `attempt_history` in dispatch order. Each entry
reports the local, primary or backup role, a fixed outcome and message, check
states and whether the edit was selected. Provider prose, repair prompts and
rejected diffs are excluded. The attempts count only covers model requests.

Within one request, prefer candidates passing all source checks, then more
passing mandatory checks, then finding removal and finally the primary provider.
A confirmed failure excludes that edit. If project tests reject the selected
edit, test a distinct eligible alternative against the same source under the
remaining deadline. Missing evidence still requires human review. Only the
selected patch goes to the client. The log records outcome codes for diagnosis.

## Independent rollout controls

All switches below default to off. Set a switch to 0 to disable its feature.

### Sequential provider routing

Independent fallback stays off until the operator explicitly reviews the
destinations. Set `AI_FIX_FALLBACK_REVIEWED=1` and name only those reviewed
providers in `AI_FIX_FALLBACK_PROVIDER`. This accepts a single name or an
ordered comma-separated list from `groq`, `kitani`, `apinex` and `openrouter`.
Each must have its own credentials and an allowed endpoint. A list chooses
one backup per request. It does not broadcast the repository to every entry.

With an eligible backup, web requests default to smart sequential routing.
The first generation window is capped at 25 seconds to leave time for another
provider and verification. A rejected edit, malformed reply, deferral or
transport failure can use the second slot on the backup. A valid diff with
incomplete scanner evidence remains available for review. A scanner timeout
alone does not send source elsewhere. Project testing and reviewer approval
are unchanged. Set `AI_FIX_SMART_ROUTING=0` to restore same-provider retries.

The router skips cooling endpoints and respects the 90-second web deadline.
It requires more than ten seconds for generation after reserving verification
and response overhead. A backup receives failure categories or an inventory
of existing imports, never a rejected replacement from the primary in this mode.
The repair history identifies the provider and reason for the handoff.

### Provider coordination

Generation is sequential by default. AI_FIX_COORDINATED=1 allows a single Gemini
primary with an approved Groq or Kitani fallback. Configure AI_FIX_FALLBACK_PROVIDER,
AI_FIX_FALLBACK_REVIEWED=1, credentials and the endpoint allowlist first.
AI_FIX_PARALLEL_GENERATION=0 disables concurrent calls on difficult findings.
Human approval remains required even when all checks pass.

### Project checks

AI_FIX_BUILD=1 requires AI_FIX_BUILD_REGISTRY pointing to an operator-owned
JSON mapping from owner/repository@fullCommitSHA to a preloaded, immutable
Linux image reference pinned by sha256 digest. Use a dedicated isolated
Docker worker with no host secrets or application credentials. No application
directory, Docker socket or network is mounted inside the build container.
The image must contain only the authorized commit under /snapshot, no Git
credentials, no declared volumes, Python 3.10+, GNU timeout, for Java the matching
JDK and the appropriate Maven or Gradle installation. Pre-provision reviewed
offline dependencies under /offline/.m2/repository or /offline/.gradle.
Do not build images from repository-provided Dockerfiles. No registry pulls
are performed. Only an exact target file digest match proceeds.

For Python and JavaScript, install locked dependencies in the pinned image
(Python environment or /snapshot/node_modules). Supply an operator-reviewed
/focused.json outside /snapshot. Map each eligible source path to focused
behavior tests and include a build command when the project requires one.

```json
{
  "app/customer.py": {"runner":"pytest","tests":["tests/test_customer.py"]},
  "src/customer.ts": {"runner":"vitest","tests":["tests/customer.test.ts"],"build":["npm","run","build"]},
  "src/search.js": {"runner":"jest","tests":["tests/search.test.js"]}
}
```

Use a fixed dataset and assert exact IDs for known names, apostrophes,
unknown names and records outside the caller's scope. Missing plans, changed
test identities and timeouts cannot produce a verified verdict. Every configured
test file must appear in the report. Pytest uses xunit1 for file attribution
and reads bytecode from a fresh cache. Jest and Vitest must report the exact
configured suite paths. Keep test paths relative to the snapshot root.

The worker copies the snapshot to disposable memory storage as an
unprivileged user, runs offline compilation and selects matching Java
Test, Tests or IT classes under src/test/java in the same package as the
source under src/main/java. Reports must contain the fully qualified class.
Multi-module builds requiring
a reactor, unavailable dependencies, custom layouts and test reports that
cannot be confirmed can leave verification incomplete. Build output stays
inside the worker. The worker returns a digest of executed test names.
An isolated build still runs untrusted project scripts. Review image
provenance, worker containment and test integrity before enabling.
Do not enable project execution on the application host without isolation.

### Model evaluation

Run python -m backend.AI_fix.evaluation.benchmark for the saved edit replay.
For controlled comparisons use benchmark.compare with the same independent
reviewed cases and a runner per approved model returning text, passed and
optional cost. The runner must apply the mandatory verification policy.
An optional reviewer can veto a passing complex candidate. Use the same
model versions, configuration and conditions. Re-evaluate after changes.
Track outages and incorrect approvals separately from developer feedback.
Feedback containing a fix ID uses an owner-scoped receipt for the candidate,
language, supplied framework metadata, model, attempts and checks. Receipts
expire after 30 minutes or eviction. Jobs restore receipts on retrieval.
Restrict access to the evaluation JSONL and apply the deployment retention policy.

AI_FIX_ROUTING=1 requires AI_FIX_REVIEWED_REPORT pointing to a trusted,
read-only paired report. Add approved=true, approved_models, provider
matching the exact configured base URL and versions matching telemetry.versions
for the current scanner mode. The minimum sample of 30 cases per language
is a conservative implementation choice, not a statistical guarantee.
Only a faster approved alternative with at least as many correct fixes and
zero false approvals can move ahead. The saved-edit replay is ineligible.

For comparison across approved backup endpoints, the same reviewed report
may include `backups[language][CWE][provider]`. Use `*` for a language-wide
comparison when the CWE has no separate data. Each provider row must identify
the configured `model`, the paired case count `n`, `correct`, `false_approvals`
and `seconds_per_correct`. Use the same cases across providers, including
malformed responses and timeouts in the denominator. With at least 30 paired
observations and zero false approvals, prefer more correct fixes and use
lower time per correct fix as a tie breaker. Absent matching reviewed evidence,
the configured order applies. A report cannot authorize a destination.

### Reuse

AI_FIX_CACHE=1 enables up to 64 verified responses for five minutes per
process. Each request authorizes the finding and retrieves the pinned source
before lookup. Related source reads are memoized only within one request.
The commit pins related files. Context and baseline data are never persisted
in the verified cache. Bump AI_FIX_POLICY_VERSION when external policy or
rule inputs change and restart after code changes. Use regenerate=1 to
bypass reuse. Concurrent synchronous calls serialize per key within one
event loop. A cache outage falls back to ordinary generation.

### Jobs and review UI

Background jobs are enabled by default. Set AI_FIX_ASYNC_JOBS=0 on the backend
or VITE_AI_FIX_JOBS=0 in the frontend build to return to synchronous requests.
The default store is process-local. For multiple workers or retained
completed results, review and apply ../job_schema.sql to the existing
PostgreSQL database and enable AI_FIX_JOB_PERSIST=1. Limit access to the
application role. Persisted job responses contain source excerpts. Protect
backups and storage. Expired jobs are inaccessible after the retention
window and pruned on new submissions. Schedule database cleanup during
idle periods. No migration was applied by the offline suite.

Closing a review stops polling. Returning in the same tab resumes polling
by job ID. A lost poll retries the same job. An ambiguous submission failure
requires an explicit retry. A disabled queue falls back to synchronous mode.
Cancellation blocks publication and further attempts. An in-flight remote
call may still finish. Worker interruption leaves a stale job failed after
the request limit plus 30 seconds. Recovery never silently resubmits a job.

## Release gate

Run the AI Fix pytest suite, node --test frontend/aiFixApi.test.mjs and the
frontend production build. Before broad rollout check real sign-in, scan
history and dashboard totals, project access revocation, PostgreSQL worker
restart, isolated baseline and patched builds, cold and warm latency, paired
live model correctness, provider costs and false approvals. The offline
suite uses simulated providers, a SQL adapter and mocked container results.
Keep features disabled where operational evidence is unavailable.

## Phases 17 and 18 · Local release decision

**Hold production rollout.** Keep project tests and human review mandatory.
The earlier synthetic matrix had matching examples designed for its known
misses. It overestimated how often the structural checks and one repository
example catch incorrect behavior on fresh cases.

Run both commands in a separate process from the project root. The comparison
uses fixed responses and scanner fixtures. The readiness command runs built-in
examples using Python, Java, JavaScript and TypeScript, summarizes existing
local audit logs and exercises concurrent requests. Neither command sends
model requests or executes project code from scanned repositories.

```powershell
python -B -m backend.AI_fix.evaluation.comparison
python -B -m backend.AI_fix.evaluation.readiness
```

### Phase 17 findings

- The [scripted comparison](phase17-comparison.json) covered 35 scenarios,
  20 variants and 3 role configurations. All 2,100 matched the expected
  routing, withholding and publication decisions.
- The [offline report](phase17-18-results.json) summarizes 129 historical
  attempts across 15 model names. Only 27 rows included repository, revision
  and source digest together. Legacy statuses were 53 verified, 2 unverified
  and 74 no fix. These rows lack project-test outcomes and independent
  correctness labels. Do not use these numbers to rank providers.
- The fresh benchmark used 20 variants across four calculation families,
  repeated in four languages. The checks caught 20 of 64 incorrect variants
  without assertions and 24 with a single example per family. None of 16
  correct variants was flagged. The 40 misses include boundary mistakes,
  operand order, omitted calculations and changed Boolean logic. These
  counts describe detection by the checks, not model success rates.
- Sweeping each integer input from -3 to 12 produced 20,480 candidate
  outputs, of which 5,132 disagreed with the reference calculations. These
  are repeated observations of 80 variants, not independent patch samples.

### Phase 18 findings

Optional repository test reads now wait until a candidate clears the initial
checks and reuse the evidence across retries. Failed generation made zero
optional test reads in the mixed workload. Each configuration used 100
malformed replies and 100 valid edits. No output crossed requests and no
candidate was published as verified without project tests.

| Workers | Requests | Median ms | p95 ms | Unexpected results |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 200 | 5.78 | 9.43 | 0 |
| 4 | 200 | 7.58 | 54.04 | 0 |
| 8 | 200 | 18.07 | 120.69 | 0 |

These timings cover local pipeline execution with simulated generation and
in-memory reads. They exclude HTTP, live model latency and real repository
builds. The eight-worker run had worse tail latency without a throughput
gain over four workers. No service concurrency setting was changed.

The command's exit code indicates execution and workload consistency only.
The saved report explicitly withholds approval. Production readiness needs
independent labeled patches and the operational checks above.
