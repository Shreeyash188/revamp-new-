# Phase 5 hybrid remediation

The local path previously handled only explicit Jinja autoescape=False
and always described its result as an HTML escaping change. The two new
controls both reached the model. A model edit to a plain-text template
could also pass source checks without a format-specific review flag.

## Routing

The registry in `repair/local.py` requires Python, Semgrep, matching
path and exact rule ID. Each transformation edits one anchored line.

| Finding | Required evidence | Change |
|---|---|---|
| Existing Jinja disabled escaping | Literal false on the selected line, direct import and HTML DictLoader | Enable escaping |
| Jinja missing escaping | Exact call range, only a loader argument, literal HTML template names and bodies | Insert autoescape=True |
| Flask debug enabled | Direct Flask(__name__) assignment, stable binding, guarded startup, only debug=True | Set debug=False |

Uncertain inputs use the context-aware generator. Model proposals for
these rules require manual review of template usage or startup behavior.
Other rules retain their existing routing, including deeper analysis for
complex findings when enabled. The local path retains guardrails, syntax,
source contracts when enabled, original and patched scans and new-finding
checks. Failed edits are withheld. Public verification still requires
project execution. The background local scan can use up to 45 seconds
while reserving time for model fallback. AI_FIX_LOCAL_REPAIRS=0 disables
local generation.

## Before and after

| Measure | Phase 4 retest | Phase 5 |
|---|---:|---:|
| Simulated provider calls on two eligible controls | 4 | 0 |
| Local candidates on those controls | 0 | 2 |
| Plain-text control flagged for review | 0 | 1 |
| Backend tests passed | 674 | 695 |
| Frontend tests passed | 12 | 12 |
| Context retrieval controls | 6/6 | 6/6 |
| Saved edit replay | 5/5 | 5/5 |
| Scripted cases | 2,100 | 2,100 |
| Source verified | 1,620 | 1,620 |
| Public unverified | 1,860 | 1,860 |
| Public verified | 0 | 0 |
| No fix | 240 | 240 |
| Expected behavior mismatches | 60 | 60 |
| Unexpected failures | 0 | 0 |

The two development controls use a scripted deferral and simulated
scanner evidence to isolate routing. They exercise real Jinja rendering
and a mock Flask entry point without opening a server. The unchanged
scripted suite has digest d8bb2664e393867cdfc97df19437231887dea7345e234ca4a7be2fc363871134.
Run the commands in phase1-generation.md and the context replay in
phase4-repository-context.md. The targeted tests are in tests/test_hybrid.py.

All 21 new tests passed. The full backend run had 899 warnings and zero
failures in 124.77 seconds. The frontend had zero failures. Separately,
the first sandboxed Semgrep run returned incomplete evidence. Running
the installed scanner outside the sandbox on the authored fixtures
confirmed one match before and zero after for each new rule. Both syntax
and new-finding checks passed. These direct scans do not measure whether
the scanner will finish within a background job's time limit.

Changes are confined to repair/local.py, pipeline.py, tests/test_hybrid.py,
the test inclusion in the root .gitignore and this report, plus the
generated knowledge graph. Provider settings, public API and UI are unchanged.

## Limitations

Direct imports and static bindings do not prove runtime module identity.
Dynamic configuration, aliases and mixed template formats need review.
Confirm the intended output and startup configuration on the actual
project. No hosted provider, live application or repository test suite
was used to estimate production success. Phase 6 remains pending.
