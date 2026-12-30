# ReVAMP architecture

[Setup](../README.md) · [Operations](Operations.md) · [API entry point](../main.py)

## One request from sign-in to review

~~~mermaid
flowchart TD
    UI[React client on port 3000] --> API[FastAPI on port 8000]
    API --> Auth[Authentication and GitHub OAuth]
    Auth --> GH[GitHub]
    API --> Scan[Scan routes]
    Scan --> Worker[Background scan]
    Worker --> Checkout[Revision checkout and cache]
    Checkout --> GH
    Checkout --> Tools[Scanner selection and local rules]
    Tools --> Store[(Results and history)]
    UI -->|Read scan by ID| Scan
    Scan --> Store
    API --> Fix[AI Fix job]
    Fix -->|Resolve saved finding| Store
    Fix -->|Read authorized source| GH
    Fix --> Candidate[Provider and optional fallback]
    Candidate --> Checks[Apply candidate locally and check]
    Checks -->|Repair if budget remains| Candidate
    Checks --> Review[Patch for review or no fix]
    Review --> UI
~~~

## Who owns what

| Area | Entry points | Responsibility |
| --- | --- | --- |
| Browser | [Client source](../frontend/client/src), [scan networking](../frontend/client/src/lib/scanNetwork.ts) | Submit work once, track IDs, fetch results and present changes. |
| Application | [main.py](../main.py), [request logging](../backend/request_logging.py) | Startup, CORS, router registration, service health and request timing. |
| Identity | [Authentication](../backend/auth/authentication.py), [repository access](../backend/user_repositories) | User identity and GitHub access. A local login alone does not grant repository access. |
| Scanning | [Routes](../backend/scanning_repos/routes.py), [worker](../backend/scanning_repos/background_tasks.py), [incremental engine](../backend/scanning_repos/incremental_scanning.py) | Eligibility, revision checkout, scan lifecycle and reuse of earlier work. |
| Analysis | [Scanner core](../backend/scanning_repos/scanner_core.py), [Semgrep](../backend/scanning_repos/scanner_semgrep.py) | Select applicable checks, run tools and collect results. Tool coverage depends on the files and installed dependencies. |
| Storage | [Database configuration](../backend/database/config.py), [scan storage](../backend/scanning_repos/storage.py) | Database availability, scan records and result retrieval. |
| AI Fix | [Routes](../backend/AI_fix/routes.py), [job service](../backend/AI_fix/job_service.py), [pipeline](../backend/AI_fix/pipeline.py) | Resolve the finding, prepare bounded context, request an edit, verify it and return a verdict. |

## API lifecycle

Use the signed-in UI for normal requests. The running service publishes the current schemas at [/docs](http://localhost:8000/docs).

| Operation | Method and path |
| --- | --- |
| Check eligibility | POST /api/scanning/repos/{owner}/{repo}/check-eligibility |
| Submit one scan | POST /api/scanning/repos/{owner}/{repo}/scan |
| Read progress | GET /api/scanning/scans/{scan_id}/status |
| Download results | GET /api/scanning/scans/{scan_id} |
| Recover a scan | GET /api/scanning/scans/history |
| Request a patch | POST /api/ai/fix-vulnerability-async |
| Read a job | GET /api/ai/fix-jobs/{job_id} |
| Record a decision | POST /api/ai/fix-feedback |

Scan IDs identify analysis runs. AI job IDs track individual patch requests. A completed HTTP request may only acknowledge a job. Read the final status and checks before interpreting success. Optional database-backed jobs require the [job table](../backend/AI_fix/job_schema.sql) before enabling AI_FIX_JOB_PERSIST=1. Avoid restarting the server during active work.

## What the verifier can establish

1. The pipeline uses a saved finding and authorized source revision. It limits context and provider calls. An unavailable source or exhausted budget can prevent delivery.
2. A candidate must apply to the expected source. Syntax, the source contract, the original finding and new findings have separate verdicts. The configured verification mode determines whether an external scanner runs.
3. [Assertion extraction](../backend/AI_fix/validation/expectations.py) reads supported examples from nearby tests without executing the repository. The checker can use simple integer expectations in Python, Java, JavaScript and TypeScript. Missing, ambiguous or disabled tests provide limited evidence.
4. A supported contradiction may guide a bounded repair. Inspect remaining review flags. A job can finish with no patch.
5. Runtime behavior remains unknown when project tests are skipped. Use a trusted, isolated environment for runtime checks. Never run arbitrary repository tests on the API host.

## Evidence by milestone

| Scope | Reference |
| --- | --- |
| Network recovery and boundary examples | [Phase 11](../backend/AI_fix/evaluation/phase11.md) |
| Repeatable local behavior measurements | [Phase 12](../backend/AI_fix/evaluation/phase12.md) |
| Behavior feedback and handling malformed edits | [Phase 13](../backend/AI_fix/evaluation/phase13.md), [13.1](../backend/AI_fix/evaluation/phase131.md) |
| Repository assertions and their limits | [Phase 14](../backend/AI_fix/evaluation/phase14.md) |

Offline examples measure known cases. Live patch delivery, removal of a scanner finding and correct application behavior are three different measurements.
