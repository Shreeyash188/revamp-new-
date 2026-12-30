# ReVAMP project handoff

> Historical reference. See the [current project guide](../README.md) for setup, runtime behavior and validation.

**Repository Vulnerability Assessment & Monitoring Platform**  
Engineering guide and independent review brief · Local working tree based on `63938d7`

ReVAMP lets a signed-in developer select a GitHub repository, scan a specific revision, review findings and request a proposed source change. The backend also uses the name SecureScan. The most important open question is whether AI Fix can consistently deliver useful, correct changes across repositories.

**Current assessment.** Treat AI Fix as experimental and require human review. Some requests return no edit at all. Other edits appear plausible but change behavior. The most recent three reported failures occurred before verification. Separately, the offline verifier missed 40 of 64 deliberately incorrect variants even with extra assertions. Improving either problem alone leaves the other unresolved.

### How to use this guide

| Section | What it covers |
| --- | --- |
| 01–02 | System boundaries, frontend and user journeys |
| 03–04 | Local setup, configuration, identity and stored data |
| 05–06 | Scan lifecycle, scanner coverage and HTTP routes |
| 07–09 | AI Fix request, routing, patch generation and verification |
| 10–11 | Incident reconstruction, benchmarks and evidence limits |
| 12–13 | Reproduction, troubleshooting and independent review brief |

### Scope and provenance

This describes the working directory, including local changes and files outside the base commit. Checking out the commit alone may give a different system. The older `PROJECT_ARCHITECTURE.md` references a previous workspace. Prefer the active router registrations and implementation for runtime questions.

The guide distinguishes code inspection, saved evaluation reports and previously observed runs. It contains no credentials or private source samples. It does not certify a clean installation, current provider availability, free quota or production readiness. No application changes are part of this handoff.

## 01  System architecture

The browser talks to one FastAPI application. GitHub supplies identity, repository metadata and source. PostgreSQL connects a user’s scan history to the finding AI Fix is allowed to process. Scanners run locally. A configured model provider may receive selected source context.

```text
React dashboard  ->  FastAPI main.py  ->  auth and GitHub routes
                            |
                      scan request  ->  background task
                            |           checkout at commit
                            |           local scanner processes
                            v                  |
                       PostgreSQL  <-----------+
                            |
                      saved finding  ->  AI Fix
                                         | pinned GitHub source
                                         | local edit or hosted model
                                         | apply and verify
                                         v
                                 reviewable diff or no_fix
```

### Code ownership by directory

| Entry point | Responsibility |
| --- | --- |
| `main.py` | Load environment, configure CORS and logging, mount routers, run startup checks. |
| `backend/auth` | Email verification, GitHub OAuth, sessions and token lifecycle. |
| `backend/user_repositories` | GitHub repository, branch, profile and file access. |
| `backend/database` | Async connections, ORM models, user and scan services. |
| `backend/scanning_repos` | Scan policy, checkout, tools, normalization and storage. |
| `backend/AI_fix` | Finding authorization, model calls, edits, checks, jobs and evaluations. |
| `frontend/client/src` | Routes, authenticated screens, API clients and review UI. |
| `scripts` | Benchmark and development utilities. Inspect before running. Some contact hosted services. |

Startup checks the database, initializes the auth store and checks core tables. An optional router can fail to load independently. A successful startup message alone does not establish that GitHub access, scanners or AI Fix work. Inspect the running API schema and a request log for the relevant route.

## 02  Frontend and user journeys

The frontend is a React 18 and TypeScript application built with Vite. Start at `frontend/client/src/main.tsx` and `App.tsx`. The app combines React Router, React Query, authentication state, theme and tooltip providers. Protected pages depend on a working session.

| Browser location | User action and implementation |
| --- | --- |
| `/` and `/verify` | Start sign-in or verify an email code. See `Home.tsx` and `lib/auth.ts`. |
| `/demo` and `/demo/shader` | Demonstration views, separate from the authenticated workflow. |
| `/dashboard` | Review totals, trends and recent activity in `dashboard.tsx`. |
| `/repositories` | Select a repository and branch, check eligibility and request a scan in `repositories.tsx`. |
| `/history` | Reopen a saved scan in `scan-history.tsx`. |
| `/vulnerabilities` | Explore findings and start AI Fix in `vulnerabilities.tsx`. |
| `/docs` and `/settings` | Product guidance and settings. The API has its own docs on port 8000. |

### Follow one finding through the UI

1. Confirm the selected repository, branch and scan ID. A cached scan can be valid if its commit still matches.
2. Check the finding’s path, line range, scanner and rule. Inspect `lib/findings.ts` and `lib/severity.ts` if grouping or severity differs from the saved result.
3. Follow the request through `lib/aiFixApi.ts`. Inspect the response body even when HTTP returns 200. Compare it with `components/AIFixReview.tsx` before diagnosing a rendering failure.
4. Review the diff, evidence and attempt history. Feedback records a user judgment. It does not establish that the edited project passes tests.

**Common integration trap.** The AI Fix client uses `http://localhost:8000` with credentials. Other calls may use `VITE_API_URL`. Changing that variable alone can leave AI Fix pointing at a different server. Check the actual request origin, cookies and backend logs together.

## 03  Local development

Use two PowerShell terminals at the repository root. The observed environment used Python 3.12 and Node 24. Install Git, npm and PostgreSQL. These are working setup notes, not a clean-machine installation test. Package installation requires access to the relevant registries.

### Backend and scanner tools

```powershell
python -m venv .venv\api
.\.venv\api\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r backend/AI_fix/requirements-verification.in
python -m pip install bandit pytest pytest-asyncio
python -m venv .venv\semgrep
$sg = ".\.venv\semgrep\Scripts\python.exe"
& $sg -m pip install -r backend/scanning_repos/requirements-semgrep.in
```

Configure the private root `.env` as described in section 04. Prepare the development database and confirm the tables exist. The application uses FastAPI, Uvicorn, Pydantic, SQLAlchemy async sessions and asyncpg. The verification dependencies include tree-sitter parsers.

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

The explicit bind keeps development local. Running `python main.py` directly can listen on all interfaces. Check `http://localhost:8000/health` and `/openapi.json`. Confirm the AI routes are present. Verify Bandit is on PATH and ESLint is available to the backend through npx. Provision ESLint before offline use because npx can download missing packages.

### Frontend

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open `http://localhost:3000`. Vite expects this port to be free. Use the same hostname across browser, OAuth callback and cookie settings. No Docker setup is required for this workflow. GitHub access, email delivery and hosted inference still depend on external services.

## 04  Configuration, identity and persistence

`main.py` loads environment variables before router imports. Restart the backend after changes. Keep actual values outside this document and source control.

| Purpose | Settings and checks |
| --- | --- |
| Database | `DATABASE_URL` should point to a dedicated PostgreSQL database using the asyncpg driver. Check connectivity and schema separately. |
| Identity | Set distinct private `JWT_SECRET_KEY` and `SECRET_KEY` values. Align `HOST_URL`, `FRONTEND_URL`, `DASHBOARD_URL` and `CORS_ORIGINS` with the local origins. |
| GitHub | Configure `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`. Register `http://localhost:8000/auth/github/callback` for this setup. |
| Email | Check `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS` and `FROM_EMAIL` for code delivery. |
| Local auth storage | Review `ENABLE_PERSISTENCE` and `PERSISTENCE_FILE` before relying on file fallback. Treat persisted session data as sensitive. |

### Two separate access checks

Email verification or GitHub OAuth establishes application identity. Access, refresh and session state let the backend identify the caller. GitHub authorization determines what repositories and files that caller can read. A valid app session alone may be insufficient for private repositories.

### Database map

`backend/database/models.py` defines users, sessions, OAuth states, refresh tokens, rate limits, blacklisted tokens and audit records. `scan_models.py` connects repositories to scan history by `repository_id` and findings to scans by `scan_id`. Scan statistics support dashboard summaries. Follow writes in `service.py` and `scan_service.py`.

If PostgreSQL is unavailable, some flows can use memory or local persistence. AI Fix still needs a database-backed ownership check. A visible result can therefore fail authorization later. Verify the saved scan, finding and commit before investigating the provider.

The optional persistent job store has its own schema in `backend/AI_fix/job_schema.sql`. Review it against the development database before enabling persistence. Startup checks only part of the schema.

## 05  Scan lifecycle and coverage

### From branch to saved findings

1. `routes.py` under `backend/scanning_repos` receives the repository and branch. `commit_tracker.py` resolves the revision. `scan_policy.py` decides whether to reuse results.
2. The first scan, a changed commit or an explicit `force=true` requests a full scan. A completed result at the same commit is reusable even if its finding list is empty. A cached clone only saves checkout work.
3. `background_tasks.py` tracks queued, cloning, analyzing and scanning stages. It checks the 40-character commit identifier and checkout. The coordinator runs off the async event loop with its internal result cache disabled.
4. `scanner_core.py` combines applicable tools. A reported scanner error can fail the scan. Distinguish a failed tool from a successful run with zero findings.
5. Findings are deduplicated using file, start line, message prefix and type. Locations become file path, start and end lines, column and snippet. `storage.py` handles results. Compare process-local progress with the persisted record if history is missing.

### Active tools

| Tool | Scope and maintenance |
| --- | --- |
| Semgrep | `scanner_semgrep.py` selects universal and DevOps bundles plus applicable language bundles for Python, JS/TS, Java, Go, Ruby, PHP and systems languages. |
| Bandit | `scanner_bandit.py` handles Python. Confirm the executable is visible to the API process. |
| ESLint | `scanner_eslint.py` handles JS/TS. Check the Node environment used by the backend. |

The nine `master-*.yaml` files in `semgrep_rules` are rule bundles. `build_masters.py` maintains them. CodeQL and incremental scanning modules exist outside the normal full-scan path. Custom rules also support AI Fix verification.

**Performance controls.** Defaults include a 500 MB repository limit, 120 s clone and 60 s fetch timeouts. Semgrep uses a 1,800 s base timeout, 3,600 s ceiling and 100,000-byte target limit. Sharding thresholds are 350 files and 8 MiB with two workers by default on Windows. Check exclusions and tool errors before interpreting coverage. See `SCAN_BEHAVIOR.md` and `SCAN_PERFORMANCE.md`.

## 06  HTTP route reference

Append each path to the indicated prefix. Use the running backend’s `/docs` or `/openapi.json` for exact schemas and query defaults. Authentication and feature switches still apply even when a route appears in the schema.

### Service and authentication

| Prefix | Method | Paths |
| --- | --- | --- |
| Root | GET | `/`, `/health`, `/api/status`, `/v1/models` |
| Root | GET | `/debug/routes`, `/debug/database-status` where enabled |
| `/auth` | GET | `/`, `/health`, `/github/login`, `/github/callback`, `/me`, `/session`, `/status` |
| `/auth` | POST | `/initiate`, `/verify`, `/refresh`, `/logout` |

### GitHub under /api/github

`backend/user_repositories/github_repos.py` handles GET requests for `/repos`, `/repos/from-database`, `/user` and `/profile`. Use `/repos/{owner}/{repo}` for repository details and append `/branches` or `/file-content` for branch and file access.

### Scanning under /api/scanning

| Method | Path |
| --- | --- |
| POST | `/repos/{owner}/{repo}/check-eligibility` |
| POST | `/repos/{owner}/{repo}/scan?branch=main&force=false` |
| GET | `/scans/history`, `/scans/{scan_id}` |
| GET | `/scans/{scan_id}/status`, `/scans/{scan_id}/summary` |
| DELETE | `/scans/{scan_id}` |
| GET | `/dashboard/stats`, `/dashboard/trends`, `/dashboard/recent-scans`, `/dashboard/vulnerable-files` |

### AI Fix under /api/ai

| Method | Path |
| --- | --- |
| POST | `/fix-vulnerability`, `/fix-feedback` |
| POST | `/fix-vulnerability-async` when enabled |
| GET or DELETE | `/fix-jobs/{job_id}` for status or cancellation |
| GET | `/health`, `/api-status` |

Use read-only health and status routes for connectivity checks. A fix request can disclose context to a provider and consume quota.

## 07  AI Fix request and response

The normal entry point is `POST /api/ai/fix-vulnerability`. The following synthetic payload illustrates the shape. Its identifiers do not correspond to saved data.

```json
{
  "scan_id": "example-scan",
  "finding_id": "00000000-0000-4000-8000-000000000001",
  "repo_owner": "example",
  "repo_name": "demo",
  "file_path": "app/display.py",
  "vulnerability": {
    "scanner": "semgrep",
    "rule_id": "example.display",
    "severity": "HIGH",
    "message": "Review display handling",
    "vulnerability_type": "display",
    "location": {
      "file": "app/display.py", "start_line": 8, "end_line": 8
    }
  }
}
```

### What the server trusts

`backend/AI_fix/routes.py` prepares the request, checks the authenticated user against the saved scan and resolves the finding. Prefer a stable `finding_id`. Without it, matching by attributes can be ambiguous. The route loads source from GitHub at the scan commit. A pasted snippet cannot replace that source or authorize a different file.

| Result | First diagnostic check |
| --- | --- |
| 401 or 404 | Session, ownership and existence of scan, finding and file. |
| 409 | Ambiguous finding or missing commit identity. |
| 413 or 415 | File size limit, normally 200 KiB, or unsupported binary content. |
| 502 or 503 | Upstream GitHub access or missing database capability. |
| 200 | Inspect `status`, `diff`, `attempt_history` and verification evidence. |

The response retains legacy fields such as `success` and `fix_explanation`. For diagnosis use `model_used`, `checks`, `check_details` and `verification_evidence`. Preserve the order of attempts. A successful HTTP exchange can legitimately carry `no_fix`.

## 08  Model routing and edit generation

### Local configuration at inspection

| Role | Provider and model | Credential variable |
| --- | --- | --- |
| Primary | OpenRouter · `particle-ai/particle-1:free` | `OPENROUTER_API_KEY` |
| Backup | APINEX · `free/deepseek-v4.1-flash` | `APINEX_API_KEY` |

`AI_FIX_PROVIDER=openrouter-particle` takes precedence over the generic model list. The fallback is enabled by `AI_FIX_FALLBACK_REVIEWED=1` and `AI_FIX_FALLBACK_PROVIDER=apinex`. Check `AI_FIX_ALLOWED_BASE_URLS` before any destination change. Qwen, Gemini, Groq and NVIDIA NIM are outside this active pair. Keep NIM excluded per the project owner.

### Follow the candidate through backend/AI_fix

1. `pipeline.py` can try a narrow deterministic edit such as a supported Jinja autoescape case. `context/builder.py` collects relevant source and nearby evidence with a bounded lookup budget. `rulebook.py` supplies rule guidance. `privacy.py` sanitizes selected content before model dispatch.
2. `prompts/builder.py` defines structured output. Standard edits must identify exact, non-overlapping source spans in the same snapshot. Other paths handle method changes, diffs, configuration, dependencies or related edits when supported.
3. The web request has an approximately 90-second overall budget. Recent attempts allowed roughly 25 seconds for the primary and up to 40 for the backup, subject to time remaining. Setup and verification also consume time. `AI_FIX_MAX_REPAIRS=1` permits one repair. The 8,192-token setting is a ceiling.
4. The latest retry path can ask the backup for just a `replacement` value. The server anchors the edit to a visible, unmasked source span of at most 12 lines and 2,400 characters. It excludes unsupported data cases. The resulting edit still faces the normal checks.

Planner and independent reviewer roles are available in `roles.py`. Adaptive selection lives in `providers/routing.py`. These features are off in this snapshot. Provider labels do not establish free quota or permission to transmit private code.

## 09  Verification and delivery

`backend/AI_fix/verification_policy.py` defines the public policy `behavior-v9`. It separates evidence that an edit applies from evidence that the project still works.

| Public status | Meaning for the person reviewing the result |
| --- | --- |
| `verified` | Mandatory syntax, finding removal, no new findings and project tests all passed. Inspect the scope of the tests. |
| `unverified` | An edit is available but evidence is incomplete. Read the diff and run relevant checks before accepting it. |
| `no_fix` | No deliverable edit survived. Check attempt outcomes before assuming a verifier rejected it. |

### How evidence is produced

`guardrails.py` and validation modules check source changes, including suspicious stubs and altered contracts. Syntax and local rule checks evaluate the candidate. External scanner verification is enabled locally through `AI_FIX_VERIFY_EXTERNAL_SCANNER=1`. A targeted check cannot establish that the whole application is safe.

Limited behavior checks can reason about simple integer expectations in Python, JavaScript, TypeScript and Java. Many changes fall outside that coverage. A confirmed mandatory failure withholds the edit. Missing evidence prevents a verified label. A confidence score cannot substitute for project tests.

### Local tests and optional features

The web build worker is disabled. Expect reviewable candidates to remain unverified without qualifying project evidence. The standalone runner in `validation/local.py` compares a trusted baseline and candidate in copies of the project. It checks test identities and supports selected pytest, Jest, Vitest, Maven and Gradle workflows. It runs project code without a sandbox and does not update the web verdict.

- The optional cache scopes identity to user, finding, source, model and versions. Only verified responses qualify. `regenerate=1` bypasses reuse.
- Optional jobs require `AI_FIX_ASYNC_JOBS` and `VITE_AI_FIX_JOBS`. Poll the returned status URL. In-memory jobs disappear on restart unless persistence is configured.
- Feedback links a decision to a fix, repository, path and rule. Protect `ai_fix_evaluations.jsonl` as potentially sensitive.

## 10  Why patches went missing

The owner reported five patches for six critical findings in an early trial, then partial logical fixes and later runs with few or no patches. Those trials did not keep cases, quotas and settings constant. Their timing alone cannot establish that phases 17 and 18 caused a regression.

### Latest reported three-request sequence

| Request | Primary Particle | Backup DeepSeek | Delivery |
| --- | --- | --- | --- |
| A | Timeout at 25 s | Timeout at 38.1 s | No candidate |
| B | Timeout at 25 s | Expected JSON, parse failure at 4.7 s | No candidate |
| C | Rate limit at 1.2 s | Invalid edit location or search/replace format at 25.9 s | No candidate |

**All three stopped before verification.** The attempts supplied no applicable candidate to check. Loosening project-test requirements would not recover these three edits. The evidence supports investigating provider availability and edit formatting first. It cannot establish how often verification rejects well-formed edits elsewhere.

### Earlier observations

Qwen guest returned zero patches in five requests, including four 55-second timeouts. One NVIDIA run returned zero in three. A later NVIDIA trial delivered one unverified patch in six requests. These are small operational samples under different conditions. They cannot rank the underlying models by reasoning quality.

### What changed afterward

The latest implementation requests JSON objects, disables DeepSeek thinking for this route and allows the short server-anchored replacement described in section 08. Prior synthetic checks reported an unverified Python candidate after a real primary rate limit, plus Java and JavaScript candidates after simulated primary failures. Five malformed mocked responses were withheld.

**Still unknown.** The latest change has no demonstrated recovery rate on the original failed cases. The synthetic checks exercised delivery. They did not show that the changes preserved the behavior of real repositories. Treat these observations as historical incident notes, separate from the saved offline reports.

## 11  What the benchmarks establish

The saved reports in `backend/AI_fix/evaluation` measure different things. The strongest evidence against assuming correctness comes from the fresh behavior holdout in `phase17-18-results.json`. The report explicitly records `approved=false` and `production_ready=false`.

| Evidence | Observed outcome | Interpretation |
| --- | --- | --- |
| `phase14-results.json` | Extra assertions caught 48 of 48 incorrect variants in the earlier set. | Strong result on familiar examples. |
| Fresh behavior holdout | Base checks caught 20 of 64 incorrect variants. Extra assertions caught 24 of 64. Neither flagged the 16 correct variants. | Detection rose from 31.25% to 37.5%. Forty incorrect variants escaped the stronger check. |
| Holdout output grid | 5,132 incorrect outputs among 20,480 evaluated outputs. | Many inputs per candidate. This is a different denominator from patch counts. |
| `phase17-comparison.json` | 2,100 scripted cases across direct, planner and review modes. Each returned 600 unverified and 100 no-fix outcomes. | Consistent scripted handling. No measured model quality advantage. |
| Simulated load | 600 requests across three worker settings, no reported delivery mismatches. | Exercises local request handling. Hosted latency and quota remain unknown. |

### Historical provider results

The report aggregates 129 attempts from 12 files, 15 model names and nine case labels. Only 27 rows were pinned across three repositories. It counts 53 legacy verified labels, two unverified results and 74 no-fix results. The accuracy field is null. Older labels cannot be assumed equivalent to today’s project-test requirement.

### What would support a release decision

Measure the fraction of all eligible requests that deliver independently confirmed correct patches. Also report delivery alone and correctness among reviewed patches. Keep unknown outcomes visible. A model that returns more diffs can still produce fewer correct fixes. Record case counts by language, repository and finding type before drawing comparisons.

## 12  Reproduction and troubleshooting

### Local regression checks

Run at the root with the API environment active. These commands target local tests and the frontend build. Keep provider benchmark scripts out of the offline run.

```powershell
$tests = @(
  "backend/AI_fix/tests"
  "backend/AI_fix/provider_fallback_tests.py"
  "backend/scanning_repos/scan_policy_tests.py"
  "backend/scanning_repos/scan_integrity_tests.py"
  "backend/scanning_repos/scanner_semgrep_tests.py"
)
python -B -m pytest -q --disable-warnings --tb=short @tests
node --test frontend/aiFixApi.test.mjs
npm --prefix frontend run check
npm --prefix frontend run build
```

Previously reported checks included 600 passing backend tests with warnings, eight passing frontend API tests and successful type checking and build. These are historical results. This documentation pass did not rerun them. They cannot establish live provider quality.

### Triage by the first missing event

| Observation | Next check |
| --- | --- |
| Only startup logs | Check the browser Network panel for the URL, method and preflight. Compare port and process with `backend/request_logging.py` output. |
| Scan appears stuck | Match scan ID to last stage. Separate checkout time, tool runtime and database writes. Check tool exit errors and timeouts. |
| Scan visible but fix blocked | Check persisted owner, commit, file, finding identity and GitHub permissions. |
| No patch and no checks | Inspect the ordered outcomes for rate limits, timeouts, parse errors and edits that did not match the source. |
| Candidate withheld | Find the first failing mandatory check and distinguish it from skipped or timed-out evidence. |
| API diff missing from UI | Compare the response status and diff with the client mapper and review component. |
| Plausible but wrong diff | Reproduce the original expected behavior on a trusted baseline. Check the same cases after independent edit review. |

For local project comparison, read `backend/AI_fix/validation/LOCAL.md` first. For evaluation methodology, start at `backend/AI_fix/evaluation/README.md` and `release.md`. Preserve original reports before regenerating any outputs.

## 13  Independent review brief

### Prompt to give another model

> Review ReVAMP as a local-first repository scanning and assisted repair application. Focus on the gap between receiving a patch and receiving a correct patch. Use the incident evidence in section 10 and the holdout results in section 11. Identify which conclusions are supported, which are hypotheses and what data is missing.
>
> Trace one request from the browser through authorization, commit-pinned source loading, provider deadlines, edit application, verification and rendering. Explain where a useful candidate could be lost. Explain separately how a logically wrong patch could survive. Propose the smallest falsifiable experiment for each problem and name the files involved.
>
> Keep the analysis read-only. Work offline by default, with no Docker, paid calls or NVIDIA NIM. Only confirmed free routes with synthetic examples are eligible for live comparisons. Keep real repository content local. Preserve ownership checks and the distinction between unverified and verified. Do not rank providers using scripted results.

### Suggested evidence for the next comparison

1. Freeze a set of previously reported cases locally. Record anonymous case ID, language, rule family, source revision fingerprint, expected behavior and independent acceptance criteria. Reserve unseen cases.
2. Replay already saved responses offline against the same source. Count missing responses, malformed output, failed application, rejected edits, delivered candidates and unknowns separately. A missing provider response cannot demonstrate a parser failure.
3. Compare one change at a time against the same cases and deadline. Record elapsed time, outcomes per attempt and final UI state. Review candidate quality without showing the provider name.
4. Report correct deliveries over all eligible cases and remaining uncertainty. A change earns broader testing only if it improves useful delivery without weakening checks.

### Sharing boundary

Start with this guide alone. If needed, share reviewed, sanitized excerpts of the client, route, pipeline, policy and aggregate evaluation reports. Exclude environment files, cookies, credentials, raw logs, auth stores, database dumps, private source, provider transcripts, feedback records and graph exports. Redaction in the application cannot guarantee that every local artifact is safe to upload.
