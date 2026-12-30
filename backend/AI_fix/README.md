# AI-fix background jobs

AI Fix uses background jobs by default. The existing `POST /api/ai/fix-vulnerability`
remains synchronous. Set `VITE_AI_FIX_JOBS=0` at frontend build time to use it
directly or `AI_FIX_ASYNC_JOBS=0` on the backend to disable the queue. Restart
the affected processes after changing configuration.

Submit to `POST /api/ai/fix-vulnerability-async` and poll the returned
`status_url`. Send DELETE to that URL to cancel. Every submission checks the
authenticated owner and completed scan. Active identical jobs share source
retrieval and generation. Closing the review stops polling and leaves work
running. Reopening the same finding in that tab resumes polling when browser
storage is available.

The default store is for a single server process. Jobs disappear on restart.
At `AI_FIX_JOB_MAX_COUNT`, completed records are evicted first. A full store
of active jobs rejects new work with HTTP 503. Completed records expire after
`AI_FIX_JOB_MAX_AGE_S`. For optional SQL persistence see evaluation/release.md.

### Job budgets

The background budget is 240 seconds from submission, including preparation.
Preparation allows 7 seconds and source loading 15. Generation can use up to
60 seconds on the primary, 45 on a same-provider repair and 90 on a backup.
Security checks retain their scanner-specific limits. Project checks have up
to 82 seconds within the remaining budget, reserving 8 seconds for publication.
These limits share the overall deadline. The synchronous limit remains 90 seconds.
Missing execution evidence prevents verification. A confirmed failing check
still withholds the patch.

## Optional Gemini and Groq pair

Only enable after reviewing both destinations for source disclosure and cost.
Provide separate `GEMINI_API_KEY` and `GROQ_API_KEY` credentials in the
backend environment. Never put credentials in frontend variables.

```dotenv
AI_FIX_PROVIDER=gemini
AI_FIX_FALLBACK_REVIEWED=1
AI_FIX_FALLBACK_PROVIDER=groq-gpt-oss-120b
AI_FIX_ALLOWED_BASE_URLS=https://generativelanguage.googleapis.com/v1beta/openai,https://api.groq.com/openai/v1
AI_FIX_GENERATION_MODE=simple
AI_FIX_SMART_ROUTING=1
AI_FIX_COORDINATED=0
```

The primary profile selects `gemini-3.1-flash-lite` and bypasses the generic
pool. The named backup pins `openai/gpt-oss-120b` even if `GROQ_MODEL` differs.
The existing `groq` option still follows `GROQ_MODEL`. The allowlist replaces
the default destinations. Gemini requires the accepted AIza or AQ. key format
and a dedicated key. A missing or cooling primary can route directly to an
eligible backup. A blocked, unreviewed, cooling or unconfigured backup is
unavailable. Neither account quota nor model availability is checked offline.

## Local failure diagnostics

Rejected responses go to `.local/ai-fix/failures.jsonl` under the project root.
The file contains sanitized model text, timing, finish reason when supplied,
model name and rejection details. A timeout without a response has no raw body.
Treat this file as sensitive because source code can appear in responses.
Keep it local and delete it when no longer needed. No automatic retention
limit is configured.

## Verification performance

The synchronous AI-fix endpoint authorizes the selected finding from the
database and reads the source from GitHub at the verified scan commit.
Its default verification is local (syntax, guardrails, and custom-rule checks)
and does not launch a new Semgrep subprocess for the one-file patch. To opt in
to the slower external Semgrep verification gate, set:

```text
AI_FIX_VERIFY_EXTERNAL_SCANNER=1
```

## Phase 7 interactive limits

The synchronous fix endpoint starts one monotonic 115-second budget before authentication.
Setup has 7 seconds. At most two generations share 70 seconds, with a maximum of
45 seconds for either call. Each verification gets 15 seconds. The remaining
8 seconds cover other work. The two generation slots include model changes and
repairs. A transport retry also spends local quota and uses the current slot's
remaining time. A setup or whole-request timeout returns HTTP 504. If verification
runs out of time, finished checks are preserved and outstanding checks report
timeout. An incomplete candidate never earns a verified badge.

Independent fallback is disabled by default. Do not enable it before reviewing
privacy, quality, price and reliability. A reviewed deployment requires both
`AI_FIX_FALLBACK_REVIEWED=1` and `AI_FIX_FALLBACK_PROVIDER=groq`, an approved
destination and a separate Groq credential. The same budgets apply. This setting
does not change a deployment using Groq as its primary.

Interactive requests stop on provider outages instead of cycling through every
model on the same service. Two consecutive availability failures pause the base
URL for 30 seconds. One recovery request can proceed after the pause. Provider
rate limits honor Retry-After and otherwise use a 2.5-second pause. State is
per server process. An invalid patch is independent of provider availability.
With Phase 0 telemetry enabled, logical_attempts, http_calls and cooldowns
count distinct events. HTTP attempts can outnumber model attempts.

Blocking network and scanner calls have their own timeouts. Python cannot forcibly
stop an already running worker. Late results are discarded, and expired work
cannot start another HTTP attempt or a second Semgrep scan.

## Phase 1 source protection

The default approved bases are the existing primary and Groq endpoints. To
override them, provide the complete comma-separated list of allowed bases.

    AI_FIX_ALLOWED_BASE_URLS=https://freemodel.in/v1,https://api.groq.com/openai/v1

AI_FIX_BASE_URL selects the primary within that list. An explicitly empty
allowlist blocks generation. Include any fallback separately. Remote bases
require HTTPS. A loopback HTTP base such as http://localhost:11434/v1 requires
explicit approval. Credentials, query strings, fragments and redirects are
disallowed. A blocked destination or failed sanitization terminates generation
with no_fix. The application does not send an unmasked retry.

The sanitizer masks recognized credential assignments, authorization values,
connection passwords, common token formats and PEM private keys. It masks
source before prompt context selection and checks the assembled messages,
including scanner descriptions and rejected replacements. Random placeholders
are stable for the request. Edits containing markers are rejected. The original
source stays local for matching and verification. Key rotation diagnostics
use opaque IDs that change when the manager restarts.

Pattern matching can miss unusual secrets or mask ordinary values. Approved
providers still receive surrounding code. Keep provider access disabled for
repositories whose source cannot be shared. The local feedback log is a
separate data store and may contain developer-entered text.

Run the Phase 0 and Phase 1 suites together from the repository root.

    python -m pytest -q backend/AI_fix/tests backend/AI_fix/provider_fallback_tests.py

## Phase 2 verification

Install the parser dependencies with `python -m pip install -r backend/AI_fix/requirements-verification.in`. The existing isolated Semgrep installation is also needed to verify Semgrep findings. Enable it with `AI_FIX_VERIFY_EXTERNAL_SCANNER=1`. If disabled, a Semgrep candidate can only receive partial verification.

A verified result requires a completed pass for syntax, removal of the selected occurrence, and absence of new custom-rule occurrences. Python uses AST. Java, JavaScript and TypeScript use tree-sitter. The Semgrep adapter checks the selected rule on the original and patched file, checks the rule and target in the CLI report, and rejects incomplete scanner evidence. This costs up to two targeted scans per candidate. It does not run a whole-project build or every Semgrep rule.

The original response fields remain. `verification_level` is verified, partial, failed or none. `verification_complete` means all required checks reached pass or fail. `verification_evidence` gives each check's required flag and status, with explanations in `check_details` and `verification_reasons`. A missing parser, scanner error, timeout, ambiguous baseline or unsupported check cannot earn a verified badge. Partial candidates retain their patch for human review, with `status=unverified` and `success=false`. A failed check rejects the patch and can trigger a repair.

The occurrence comparison uses the selected rule, file, enclosing scopes, source fingerprint and line mapping. It errs toward manual review for ambiguous deletions. Changing an unrelated flagged line can require review even if the developer considers that change harmless.

## Phase 3 source selection

Java, Python, JavaScript and TypeScript select the enclosing declaration and
referenced fields, imports and helpers. The target retains its original line
numbers and finding markers. Other languages and parse failures use a bounded
window. Set any of the following independently to restore the previous selection
strategy while retaining privacy checks and prompt budgets.

    AI_FIX_CONTEXT_JAVA=legacy
    AI_FIX_CONTEXT_PYTHON=legacy
    AI_FIX_CONTEXT_JAVASCRIPT=legacy
    AI_FIX_CONTEXT_TYPESCRIPT=legacy

Unset the corresponding variable to resume structural selection. Related files
provide read-only context. A review proposal may include one exact companion
edit to a displayed same-language declaration. The combined diff stays
unverified because the project test worker applies only single-file patches.
Configuration literals and pinned dependency upgrades also require review.
No repository files are written by patch generation. The route binds all fetches to
the same authorized owner, repository, commit and GitHub session as the target.
No shared source index is maintained. Up to two direct references and manifests
share three seconds of spare interactive time. Unavailable files are omitted.
The selector includes up to three nearby caller examples and follows explicit
relative imports, matching Python package paths, Java service types and literal
CommonJS imports. Only matching dependencies with numeric version constraints
are extracted from package.json, requirements.txt or pyproject.toml. The
nearest src directory identifies the module root, otherwise the source
directory is used. Dynamic imports and custom aliases may remain unresolved.

On a sequential web retry, a request for more context or a failed finding
removal check can trigger one additional search for matching usage examples.
At most two conventional test paths share two seconds of spare time. The
server derives paths from the scanned file, ignores paths in model replies
and masks examples before including them. These examples are reference text
only. They never count as a passing behavior test. Set
`AI_FIX_CONTEXT_EXPANSION=0` to disable these additional reads. The existing
attempt ceiling, verification reserve and single-file patch scope still apply.

Resolution is deliberately limited to local declarations, Java package and
import conventions, explicitly referenced Spring application.properties entries,
Python relative imports and sibling JavaScript or TypeScript imports. Reflection,
build aliases, dynamic imports and arbitrary dependency graphs are unresolved.

The estimated whole-prompt ceilings are 2,000 tokens for local edits, 4,000
for methods, 6,000 for larger structural context and 8,000 for cross-file
context. Estimates use three UTF-8 bytes per token plus message overhead.
Tokenizers vary by model. The builder rechecks the sanitized prompt including
retry feedback. It drops lower-priority lines first and declines generation
if the marked source itself cannot fit.

With AI_FIX_TELEMETRY enabled, each attempt records the selection mode, budget
tier, estimated input tokens, truncation flag and related-file count. Reports
omit paths, symbol names and source. See evaluation/phase3.md for test scope.

## Phase 4 framework guidance

AI Fix selects a local versioned guidance record after selecting source and
before generating a patch. It uses the stored CWE first, then rule keywords
when no usable classification exists. Version evidence comes from the
authorized finding's vulnerability_metadata fields language, framework,
framework_version and java_version. If needed, a remaining Phase 3 read can
retrieve the module's pom.xml at the same scanned commit. Build contents
stay local. No Maven command runs and no dependency is downloaded.

Unknown versions, unavailable evidence or a tighter prompt budget retain the
generic guidance. Set AI_FIX_FRAMEWORK_GUIDANCE=0 to disable specialized
selection and Maven discovery. The verification policy, model order and
request deadline are unchanged. Telemetry records only the selected guidance
key and edition, or null for generic guidance.

See [Phase 4 evaluation](evaluation/phase4.md) for compatibility, comparison
scope and the references used for the initial records.

## Phase 5 candidate edits

The [candidate trial](evaluation/phase5.md) adds optional location checks,
explicit review decisions, and output limits by context tier. Set
AI_FIX_PROMPT_V2=0 to restore the legacy prompt and AI_FIX_ADAPTIVE_OUTPUT=0
to restore the configured flat output cap. Both switches leave validation on.

## Phase 6 focused repairs

AI_FIX_RETRY_POLICY defaults to focused. Set it to extended for the longer
model cascade with focused diagnostics, or legacy for the previous retry
schedule and basic format and location hints. All modes keep verification,
source protection, provider boundaries, quotas and interactive limits.
See the [offline comparison](evaluation/phase6.md).

## Phases 8 through 11

See [release checks and rollout](evaluation/release.md) for isolated Java validation,
paired model evaluation, result reuse, job persistence and the optional review UI.
