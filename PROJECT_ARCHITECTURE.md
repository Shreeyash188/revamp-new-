# ReVAMP / SecureScan — Project Architecture

> Historical reference. See the [current project guide](README.md) for setup, runtime behavior and validation.

This document explains **only the `ReV_newv1/ReVAMP_curr` project**, from a beginner view to the detailed runtime design.

## 1. What the project does

ReVAMP (Repository Vulnerability Assessment & Monitoring Platform) is a web application that:

1. Authenticates a user with email verification or GitHub OAuth.
2. Reads the user's GitHub repositories and branches.
3. Downloads or inspects repository source code.
4. Runs security scanners such as Semgrep, Bandit, CodeQL, ESLint, and custom checks.
5. Stores scan history and vulnerability findings.
6. Shows dashboards, findings, repository status, trends, and scan history in a React UI.
7. Optionally sends a finding to an AI-fix pipeline that proposes and verifies a code fix.

At a high level:

```text
Browser (React/Vite)
        │ HTTP/JSON + JWT
        ▼
FastAPI application (main.py)
        ├── Authentication
        ├── GitHub repositories
        ├── Repository scanning
        └── AI-assisted fixes
        │
        ├── PostgreSQL via SQLAlchemy async + asyncpg
        ├── GitHub API
        ├── Local scanner processes (Semgrep, Bandit, etc.)
        └── Optional JSON fallback when PostgreSQL is unavailable
```

## 2. Repository layout

```text
ReVAMP_curr/
├── main.py                         FastAPI entry point and application lifecycle
├── run.py                          Convenience launcher
├── requirements.txt                Python backend dependencies
├── .env                            Local configuration and secrets (do not commit)
├── backend/
│   ├── auth/                       Login, verification, JWT, OAuth, sessions
│   ├── database/                   DB engine, ORM models, persistence services
│   ├── user_repositories/          GitHub repository and file APIs
│   ├── scanning_repos/             Scan routes, scanners, orchestration, results
│   └── AI_fix/                     AI fix generation, jobs, verification, guardrails
├── frontend/
│   ├── client/src/                 React application
│   ├── package.json                Frontend scripts and dependencies
│   └── vite.config.ts               Vite development/build configuration
├── graphify-out/                   Generated code knowledge graph
├── scripts/                        Utility and smoke-test scripts
├── scanning.log                    Scanner log output
├── app.log                         Backend application log output
└── design.md                       UI design system and visual rules
```

The actual application root is `ReVAMP_curr`; `ReV_newv1` is the containing workspace.

## 3. Starting the system

### Backend startup

`main.py` creates the FastAPI app and exposes Swagger at `/docs` and ReDoc at `/redoc`.
The lifespan function runs before requests are accepted:

```text
Process starts
  → load .env
  → configure logging
  → import routers
  → initialize PostgreSQL
  → verify database tables
  → initialize/clean authentication store
  → start accepting HTTP requests
```

The backend is normally run with Uvicorn, for example:

```powershell
python -m uvicorn main:app --reload --port 8000
```

### Frontend startup

The frontend is a Vite React app in `frontend`. Its scripts are:

```powershell
cd frontend
npm run dev       # development server on port 3000
npm run check     # TypeScript check
npm run build     # production bundle
```

The browser calls the backend API through the query client in `frontend/client/src/lib/queryClient.ts` and authentication helpers in `frontend/client/src/lib/auth.ts`.

## 4. Backend composition

`main.py` mounts these routers:

| Area | Source | Responsibility |
|---|---|---|
| Auth | `backend/auth/authentication.py` | Login, email verification, JWT, refresh, logout, current user, GitHub OAuth |
| GitHub | `backend/user_repositories/github_repos.py` | Repository list, repository details, branches, profile, file content |
| Scanning | `backend/scanning_repos/routes.py` | Eligibility, start scan, status, history, summaries, dashboard data |
| AI Fix | `backend/AI_fix/routes.py` | Generate fixes, asynchronous fix jobs, feedback, health |

FastAPI middleware also handles CORS. The frontend normally runs on port 3000 and the API on port 8000.

## 5. Authentication flow

### Email verification flow

```text
Frontend submits email
  → POST /auth/initiate
  → backend creates a verification/session state
  → email service sends a verification code
  → frontend submits code
  → POST /auth/verify
  → backend returns access token + refresh token
  → frontend stores auth state and sends Bearer token on API calls
```

### GitHub OAuth flow

```text
Browser → GET /auth/github/login
  → GitHub authorization page
  → GET /auth/github/callback
  → exchange code for GitHub token
  → create/update local user
  → issue application tokens
  → redirect to frontend
```

Important auth endpoints:

```text
GET  /auth/health
POST /auth/initiate
POST /auth/verify
GET  /auth/github/login
GET  /auth/github/callback
POST /auth/refresh
POST /auth/logout
GET  /auth/me
GET  /auth/session
GET  /auth/status
```

The frontend protects application pages with `ProtectedRoute`, `AuthProvider`, and `useAuth`.

## 6. Database and persistence

### Primary database

`backend/database/config.py` reads `DATABASE_URL` and creates an async SQLAlchemy engine using the `postgresql+asyncpg` driver. The startup health test executes `SELECT 1`.

```text
DATABASE_URL
  → create_async_engine()
  → async connection
  → SELECT 1
  → async_sessionmaker
  → DatabaseService / ScanService
```

`backend/database/models.py` contains core ORM entities such as users, sessions, repositories, vulnerabilities, refresh tokens, audit logs, and rate-limit records. `scan_models.py` contains scan-specific models.

`backend/database/service.py` provides user/auth database operations. `scan_service.py` provides scan and finding persistence/query operations.

### Fallback storage

If PostgreSQL is missing or times out:

```text
PostgreSQL connection fails
  → db_available = False
  → authentication DB sync disabled
  → backend uses memory_store
  → background thread persists it to backend/database/db_memory.json
```

This fallback keeps local development usable, but database-backed features and durable relational history are not equivalent to PostgreSQL. The JSON file is a development fallback, not the production database.

### Startup table verification

When the database connects, `main.py` checks for these core tables:

```text
users, scan_history, repositories, vulnerabilities
```

Missing tables produce a warning; startup does not automatically recreate them.

## 7. Repository and GitHub flow

```text
Authenticated browser
  → GET /github/repos (or equivalent mounted GitHub route)
  → GitHub client uses OAuth access token
  → GitHub returns repositories/branches/files
  → backend normalizes response
  → repository metadata is saved through database services
  → frontend renders repository cards and scan controls
```

The GitHub router includes endpoints for:

```text
GET /github/repos
GET /github/repos/from-database
GET /github/repos/{owner}/{repo}
GET /github/repos/{owner}/{repo}/branches
GET /github/repos/{owner}/{repo}/file-content
GET /github/user
GET /github/profile
```

The exact prefix is defined where the router is included in `main.py`; the route paths above are the router-level paths.

## 8. Scan flow: simple view

```text
1. User selects a GitHub repository in the UI.
2. UI checks whether the repository can be scanned.
3. UI starts a scan.
4. Backend creates a scan record and returns a scan ID.
5. Background work downloads/prepares source code.
6. Scanner engines inspect files.
7. Findings are normalized into a common vulnerability shape.
8. Results and summary are stored.
9. UI polls scan status and then loads findings/summary.
```

Main scan endpoints:

```text
POST /scanning/repos/{owner}/{repo}/check-eligibility
POST /scanning/repos/{owner}/{repo}/scan
GET  /scanning/scans/history
GET  /scanning/scans/{scan_id}
GET  /scanning/scans/{scan_id}/status
GET  /scanning/scans/{scan_id}/summary
DELETE /scanning/scans/{scan_id}
GET  /scanning/dashboard/stats
GET  /scanning/dashboard/trends
GET  /scanning/dashboard/recent-scans
GET  /scanning/dashboard/vulnerable-files
```

## 9. Scan flow: detailed internals

The scanning package is split by responsibility:

| Module | Role |
|---|---|
| `routes.py` | HTTP API and authorization boundary |
| `scanner_core.py` | Common scan orchestration/core abstractions |
| `scanner_semgrep.py` | Semgrep execution and result parsing |
| `scanner_bandit.py` | Python security scanning |
| `scanner_codeql.py` | CodeQL integration |
| `scanner_eslint.py` | JavaScript/TypeScript lint/security checks |
| `scanner_custom.py` | Project-specific checks |
| `incremental_scanning.py` | Scan only changed or eligible files |
| `commit_tracker.py` | Tracks commit SHAs and scan baselines |
| `background_tasks.py` | Runs longer scan work outside request handling |
| `scan_policy.py` | Determines scan rules and behavior |
| `storage.py` | Scan artifact/result storage helpers |
| `scan_statistics_updater.py` | Updates aggregate dashboard statistics |
| `config.py` | Scanner availability, limits, language and job configuration |
| `models.py` | Request/response data models |
| `utils.py` | Shared scanner utilities |

Typical execution:

```text
Scan request
  → validate user/repository/branch
  → check scan policy and commit state
  → create scan_history record
  → select files/languages
  → choose scanner configurations
  → execute scanner subprocesses in parallel jobs
  → parse raw output
  → normalize rule ID, severity, file, line, message, evidence
  → deduplicate/merge findings
  → persist scan + vulnerabilities
  → update repository commit tracking/statistics
  → expose status and results to UI
```

Incremental scanning uses the previous commit SHA and changed-file information so a repository does not always need a full scan. The logs in the question show this path: Semgrep was available, one Java file was selected, one master rule configuration was used, and no findings were returned.

## 10. AI fix flow

The AI fix feature is deliberately separated from normal scanning:

```text
User opens a finding
  → frontend requests a fix
  → AI Fix route authenticates and authorizes the finding
  → route loads the authoritative finding from the database
  → pipeline builds a constrained prompt/context
  → configured model provider generates a patch/fix suggestion
  → guardrails validate output and scope
  → verification runs tests/scanners or checks the proposed result
  → response returns fix, validation status, and explanation
```

Relevant modules:

```text
routes.py       HTTP endpoints and finding authorization
pipeline.py     AI request and response pipeline
jobs.py         asynchronous fix jobs
verification.py validation of proposed fixes
guardrails.py   safety/scope restrictions
rulebook.py     security-rule-specific guidance
ratelimit.py    AI request limits
API_key_rotation.py provider key rotation
```

Endpoints include synchronous and asynchronous fix requests, job status, feedback, health, and API status.

## 11. Frontend architecture

The frontend is React 18 + TypeScript + Vite, with Tailwind/shadcn-style UI primitives and TanStack Query.

```text
main.tsx
  → App.tsx
  → AuthProvider / ThemeProvider
  → route/page selection
  → layout + sidebar
  → page-specific queries and components
  → API requests via queryClient/auth helpers
```

Main pages:

| Page | Purpose |
|---|---|
| `Home.tsx` | Landing/home experience |
| `dashboard.tsx` | Security overview, metrics, trends, recent activity |
| `repositories.tsx` | Connected repositories and scan controls |
| `code-scanner.tsx` | Scan workflow and scan progress |
| `vulnerabilities.tsx` | Findings list and filtering |
| `scan-history.tsx` | Previous scan records and timelines |
| `security-reports.tsx` | Security report presentation |
| `settings.tsx` | User/application settings |
| `documentation.tsx` | Product documentation |
| `not-found.tsx` | Unknown route fallback |

Reusable domain components include `ScanPipeline`, `ScanFindings`, `vulnerability-list`, `AIFixReview`, `repository-scan-status`, security overview cards, charts, and the application sidebar. `components/ui/*` contains generic UI primitives.

Common client-side data flow:

```text
Page mounts
  → TanStack Query calls API
  → auth helper adds Bearer token
  → loading state shown
  → JSON response cached by query key
  → page/components render data
  → mutation invalidates related queries
```

## 12. End-to-end user journey

```text
Landing page
  → sign in / GitHub OAuth
  → dashboard loads user and summary data
  → repositories page loads GitHub repositories
  → user selects repo and branch
  → eligibility check
  → scan starts
  → scan status is polled
  → findings are displayed by severity
  → user opens a vulnerability
  → optional AI fix is requested
  → fix is verified/reviewed
  → scan history and dashboard statistics update
```

## 13. Configuration and external dependencies

The `.env` file controls local runtime behavior. Important categories are:

```text
DATABASE_URL       PostgreSQL connection string
GITHUB_*           OAuth/application configuration
JWT_*              token signing and expiry
FRONTEND_URL       browser redirect/CORS-related URL
GROQ_*             AI provider configuration
SEMGREP_*          Semgrep configuration
SMTP_*             verification email configuration
DEBUG/LOG_LEVEL    runtime diagnostics
```

Never commit real credentials from `.env`. Rotate any credentials that have been exposed in logs, screenshots, or source history.

External/runtime services:

```text
PostgreSQL        relational persistence
GitHub API        repositories, branches, files, OAuth
Semgrep            multi-language static analysis
Bandit            Python security analysis
CodeQL            deeper code analysis when configured
ESLint            JavaScript/TypeScript checks
SMTP provider     email verification
AI provider       optional fix generation
```

## 14. Failure and fallback behavior

| Failure | Current behavior |
|---|---|
| PostgreSQL unavailable | Logs error and falls back to persistent JSON memory store |
| Auth database sync unavailable | Auth store keeps memory/local persistence and disables DB sync |
| Missing scanner executable | Scanner availability check reports unavailable; scan behavior depends on policy |
| Missing database tables | Startup logs warning; schema/migrations must be applied separately |
| GitHub API failure | Repository operation returns an API error to the frontend |
| AI provider failure | AI route/job returns failure; normal scanning remains separate |
| Expired token/session | Auth middleware/route rejects request; frontend must refresh or sign in |

## 15. Security boundaries

1. The browser is not trusted; protected API routes validate JWT/session context.
2. Repository ownership/access is checked before repository actions.
3. AI fix routes authorize the requested vulnerability against stored database data rather than trusting client-supplied finding details.
4. Secrets belong in environment configuration, not frontend source.
5. Scan results must be treated as untrusted source-code content.
6. Scanner and AI output should be validated before being displayed or applied.
7. CORS and redirect URLs must be restricted for non-development deployment.

## 16. Practical debugging map

```text
Database connection issue
  → .env DATABASE_URL
  → PostgreSQL service/port 5432
  → backend/database/config.py
  → startup logs in app.log

Login issue
  → frontend AuthProvider/useAuth
  → backend/auth/authentication.py
  → SMTP or GitHub OAuth settings
  → JWT/refresh token behavior

Repository issue
  → frontend repositories page
  → backend/user_repositories/github_repos.py
  → GitHub token/scopes/API response

Scan issue
  → scanning_repos/routes.py
  → scanning_repos/config.py
  → scanner-specific module
  → scanning.log
  → commit/incremental-selection logic

Finding display issue
  → scan response/model normalization
  → frontend/lib/findings.ts
  → vulnerability-list or ScanFindings

AI fix issue
  → AI_fix/routes.py
  → pipeline.py / jobs.py
  → provider configuration
  → verification.py and guardrails.py
```

## 17. Current architectural notes

- The application is a modular monolith: one FastAPI process owns authentication, GitHub integration, scanning routes, and AI-fix routes.
- Long-running scan/fix work is handled with background-task/job patterns rather than a separate worker service.
- PostgreSQL is the intended source of truth; JSON persistence is a local fallback.
- The frontend is a separate Vite application and communicates with the backend through HTTP APIs.
- `design.md` says the UI currently ships dark-only even though light-theme tokens are documented.
- There are several test files, especially under `backend/AI_fix/tests`; scanner behavior and policy also have dedicated test modules.
- `graphify-out/` is generated architecture/navigation metadata, not an application runtime dependency.

## 18. One-sentence summary

**ReVAMP is a React/Vite frontend over a FastAPI modular monolith that authenticates users, integrates with GitHub, incrementally runs multiple security scanners, persists normalized findings in PostgreSQL, and optionally uses a guarded AI pipeline to propose and verify fixes.**

---

# Detailed Architecture: Repository Scanning and AI Fix

This section is the implementation-level reference for the two most important flows.

## A. Repository scanning architecture

### A.1 Components and ownership

```text
HTTP request
  │
  ▼
scanning_repos/routes.py
  │  validates user, repository, branch, scan policy
  ▼
scanning_repos/background_tasks.py
  │  owns scan lifecycle, clone cache, locks, status transitions
  ├── utils.py                  clone, language detection, severity helpers
  ├── commit_tracker.py         current/last scanned commit SHAs
  ├── incremental_scanning.py   GitHub Compare/local git diff + merge
  ├── scan_policy.py            full/incremental strategy decisions
  ├── scanner_core.py           scanner selection + parallel execution
  │    ├── scanner_semgrep.py   Semgrep local master rules
  │    ├── scanner_bandit.py    Python analysis
  │    └── scanner_eslint.py    JavaScript/TypeScript analysis
  ├── storage.py                persistence/status/result writes
  └── scan_statistics_updater.py dashboard aggregates
```

The database layer is used through `backend/database/scan_service.py` and the scan storage helpers. The scan worker keeps process-local state for active work, but completed results are intended to live in PostgreSQL.

### A.2 Scan request sequence

```text
Client
  │ POST /scanning/repos/{owner}/{repo}/scan
  ▼
Route authorization
  │ user identity + GitHub repository access + branch/commit validation
  ▼
Create scan record: QUEUED/RUNNING
  │ return scan_id or schedule background work
  ▼
Acquire per-repository lock
  │ prevents two scans of the same repository racing
  ▼
Resolve current commit SHA
  │ compare with repository.last_scan_commit_sha
  ▼
Choose strategy
  ├── same SHA     → ZERO WORK; reuse previous completed result
  ├── no base SHA  → full scan (first scan)
  ├── changed SHA  → incremental diff when reliable
  └── diff failure/too large → local diff or full scan fallback
  ▼
Clone/refresh cached working copy
  ▼
Detect languages and select scanner engines
  ▼
Run scanners in parallel
  ▼
Normalize, deduplicate, and merge findings
  ▼
Persist results and update commit tracking/statistics
  ▼
Mark scan COMPLETED or FAILED
```

### A.3 Clone and repository cache

`background_tasks.py` stores a deterministic cached clone under `REPO_CACHE_DIR`, using a sanitized `owner__repo` path. It avoids cloning the repository from scratch on every scan.

```text
Cached clone exists?
  ├── yes → refresh tokenized remote URL
  │       → bounded fetch/deepen history
  │       → fetch base SHA when needed
  │       → checkout exact head SHA
  └── no  → shallow clone into cache path
```

The cache is bounded by configured repository size limits. Corrupt, oversized, or unusable clones are discarded and recreated. Credential-bearing clone URLs are redacted before logging.

### A.4 Incremental decision algorithm

`incremental_scanning.py` returns a `DiffResult`:

```text
base_sha or head_sha missing
  → is_incremental=false, reason=first scan

base_sha == head_sha
  → is_unchanged=true
  → zero work; do not clone, detect languages, invoke scanners, or write a new result

different SHAs
  → GitHub Compare API
      ├── succeeds and file count is trusted
      │     → filter to supported source extensions
      │     → scan changed/added/renamed paths
      └── fails or diff is too large
            → try local git diff in cached clone
            → if unavailable, full scan for correctness
```

Deleted files are not scanned; their old findings are removed during merge. Renames include old and new paths so stale findings are evicted. Previous findings are loaded from the database, not only memory, so merging survives process restarts.

### A.5 Scanner selection

`VulnerabilityScanner` always initializes Semgrep. It adds:

```text
Semgrep  → all supported languages, local master rules, secrets/OWASP patterns
Bandit   → only when Python is detected
ESLint   → only when JavaScript or TypeScript is detected
```

For a full scan, each selected scanner receives the repository path. For incremental scans, each scanner receives only relevant changed files:

```text
Semgrep → all changed source files
Bandit  → .py/.pyw files
ESLint  → .js/.jsx/.mjs/.cjs/.ts/.tsx/.mts/.cts files
```

All selected scanners run concurrently in a `ThreadPoolExecutor`; total scanner time is approximately the slowest engine rather than the sum of all engines. A scanner failure is captured as an error while other scanner results can still be returned.

### A.6 Semgrep internals

`scanner_semgrep.py` uses local rules in `backend/scanning_repos/semgrep_rules/` by default. It maps languages to master rule files and skips generated, vendor, dependency, binary, and cache paths.

```text
Detect file languages
  → load universal + language master rules
  → optionally load registry rules when SEMGREP_USE_REGISTRY_RULES is enabled
  → split/shard large workloads when configured
  → execute Semgrep CLI subprocesses
  → parse JSON output
  → normalize severity, rule ID, message, and location
```

The incremental optimization loads only the rule masters needed for the changed file languages. For example, a Java-only change should not load Python/JavaScript rule sets.

### A.7 Result normalization and deduplication

Each engine returns raw findings. `scanner_core.py` converts them into a common finding shape containing, at minimum:

```text
scanner, rule_id, severity, message, vulnerability_type,
location.file, location.start_line, location.end_line,
code snippet/evidence, metadata/CWE where available
```

Findings are fingerprinted using location and message/rule data. Duplicate reports from multiple engines are collapsed, with severity/scanner priority rules applied. Incremental results replace findings for changed files and retain cached findings for unchanged files.

### A.8 Scan state and persistence

```text
QUEUED → RUNNING → COMPLETED
                    └── findings + summary + commit SHA persisted
        └──────────→ FAILED
```

The database stores scan history, repositories, vulnerabilities, and aggregate statistics. The frontend does not infer completion from the initial POST; it reads `/scans/{scan_id}/status`, then loads the summary/findings endpoints.

### A.9 Why a scan can report zero findings

Zero findings means the selected scanner found no matching rule in the selected target files; it does not necessarily mean every file in the repository was scanned. Check these values together:

```text
full vs incremental mode
files selected/changed
detected languages
loaded rule masters
scanner availability
scanner errors/timeouts
commit SHA and cache/merge status
```

The supplied log specifically shows an incremental Java scan of one file, one language master, four jobs, and zero raw findings.

## B. AI fix architecture

### B.1 Trust boundary

The AI model is **not trusted**. The client-supplied vulnerability is only a lookup hint. The server loads the authoritative finding from the database, loads source code, scrubs secrets from model context, validates the model JSON, applies edits in memory, and accepts the fix only after deterministic verification.

```text
Browser input ──untrusted──► API
                              │ authenticate
                              │ authorize against DB finding
                              ▼
                         source + finding
                              │ secret scrub
                              ▼
                         AI model output
                              │ parse + schema validation
                              ▼
                         candidate patch
                              │ guardrails + syntax + re-scan
                              ▼
                    verified response or rejected attempt
```

### B.2 AI fix components

```text
AI_fix/routes.py
  ├── authentication and finding authorization
  ├── source loading (local clone, then GitHub API fallback)
  ├── provider/model callable construction
  └── sync/async HTTP endpoints

AI_fix/pipeline.py
  ├── context selection
  ├── secret scrubbing
  ├── prompt/schema construction
  ├── model response parsing
  ├── edit application
   └── retry/repair and primary/fallback model loop

AI_fix/guardrails.py
  ├── exact edit/diff validation
  ├── scope and size restrictions
  └── unsafe patch rejection

AI_fix/verification.py
  ├── language detection
  ├── syntax parsing
  ├── custom-rule re-scan
  └── best-effort Semgrep re-scan

AI_fix/jobs.py
  └── bounded, process-local async job state and deduplication

AI_fix/rulebook.py / ratelimit.py / API_key_rotation.py
  └── secure fix guidance, quotas, and provider key rotation
```

### B.3 Synchronous fix sequence

```text
POST /ai/fix-vulnerability
  │
  ├─ 1. Authenticate request; reject anonymous user
  ├─ 2. Authorize repository/finding ownership
  ├─ 3. Load authoritative rule, location, severity, message, CWE
  ├─ 4. Load vulnerable file from cached clone or GitHub API
   ├─ 5. Select provider and the configured primary/fallback fix models
  ├─ 6. Build focused context around the finding
  ├─ 7. Scrub API keys, tokens, passwords, and private keys
  ├─ 8. Generate strict JSON edit proposal
  ├─ 9. Parse and validate exact search/replace edits
  ├─10. Apply edit in memory; never write directly to the repository
  ├─11. Run guardrails and produce a diff
  ├─12. Run syntax verification
  ├─13. Re-scan patched content for original and new findings
   ├─14. Retry/repair within AI_FIX_MAX_REPAIRS if rejected
   └─15. Return verified/no_fix result with checks, diff, confidence, attempts
```

### B.4 Context construction

`pipeline.py` does not automatically send an entire repository to the model. It selects:

```text
Python → smallest enclosing function/class plus a small surrounding margin
Other supported files → finding line ± CONTEXT_FALLBACK_LINES
Small files → may include the complete file within the configured character limit
```

The prompt contains the file path, language, finding type/severity, scanner message, CWE/fix template, and numbered code. Code is wrapped as untrusted data, and the model is required to return only:

```json
{
  "analysis": "root cause",
  "explanation": "security reasoning",
  "edits": [{"search": "exact existing lines", "replace": "fixed lines"}],
  "confidence": "high|medium|low"
}
```

### B.5 Guardrails and patch application

The model proposes text edits, not an arbitrary shell command or repository commit. Guardrails require exact existing search text and constrain the patch. The candidate is applied to a string in memory. A patch that only deletes the vulnerable code, changes unrelated scope, or cannot be applied exactly is rejected.

The API returns the proposed original/fixed code and diff for human review. This implementation does not automatically commit or push changes to GitHub.

### B.6 Verification gates

`verification.py` has no model calls. It uses deterministic checks:

```text
Gate 1: syntax
  Python → ast.parse
  JS/TS → tree-sitter when grammar is installed

Gate 2: finding_removed
  original scanner/rule must no longer report the target finding

Gate 3: no_new_findings
  patched content must not introduce new custom-rule/Semgrep findings
```

Each check is `pass`, `fail`, or `skipped`. A skipped optional checker is not the same as a passed checker; the returned `checks` and `check_details` show the exact evidence. The normal AI-fix request skips the external Semgrep subprocess for speed; it can be enabled explicitly with `AI_FIX_VERIFY_EXTERNAL_SCANNER=1`.

### B.7 Retry and model rotation

```text
Generate with model A
  → rejected by JSON/guardrails/verification?
      ├── yes → feed rejection reason back into next attempt
      └── no  → return verified
```

The pipeline supports a primary/fallback model pool, call limiting, and API-key rotation. The active fix models are `glm-5.3-flash` and `deepseek-v4.1`; limits such as `AI_FIX_MAX_REPAIRS`, token limits, and temperature are configuration-driven.

### B.8 Asynchronous AI fix jobs

`POST /ai/fix-vulnerability-async` follows the same authorization and source-loading checks, then creates a deduplicated process-local job:

```text
Request
  → identity includes user, repository, finding location, and source SHA-256
  → dedup key generated
  → existing owned job reused, or new job queued
  → asyncio task runs worker off the event loop
  → stages: queued → generating → done/failed
  → GET /ai/fix-jobs/{job_id} returns owner-only status/result
```

Jobs are bounded by age/count and are lost on process restart because the current implementation does not persist them. They are not a distributed queue and should not be treated as durable production job infrastructure.

### B.9 Human feedback loop

`POST /ai/fix-feedback` records whether a developer accepted/rejected a proposed fix, together with status, confidence, model, attempt count, and a short note. It writes JSONL evaluation records for offline quality analysis; it does not silently change source code or retrain the model.

## C. Combined scan-to-fix lifecycle

```text
Repository scan
  → normalized vulnerability persisted
  → frontend displays finding
  → user requests AI fix
  → AI route re-authorizes the persisted finding
  → source at current repository state is loaded
  → model proposes minimal edit
  → guardrails and deterministic re-scan verify it
  → verified diff is returned for review
  → user accepts/rejects and feedback is recorded
```

The most important consistency rule is that the AI fix must operate on the same repository/file state represented by the finding. The async job includes a source content hash for deduplication; a production-grade extension should also persist the scan commit SHA and reject or refresh fixes when the source has changed since the finding was generated.
