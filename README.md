# ReVAMP

ReVAMP helps a signed-in developer review a GitHub repository at a specific revision. It records scan results, shows the affected code, and can propose a patch for a selected finding. Some screens and API responses use the earlier name SecureScan.

**Current scope through Phase 14.** A proposed patch still needs human review. Check [how to read a result](docs/Operations.md#reading-ai-fix-results) before accepting one.

| Goal | Start here |
| --- | --- |
| Run a local demo | [Setup](#local-setup) and [demo checklist](docs/Operations.md#demo-checklist) |
| Understand the components | [Architecture and data flow](docs/Architecture.md) |
| Diagnose a stalled scan or missing patch | [Operations guide](docs/Operations.md) |
| Reproduce offline checks | [Tests and maintenance](docs/Operations.md#offline-regression-checks) |
| Compare older experiments | [Evaluation notes](backend/AI_fix/evaluation/README.md) |

## Local setup

These PowerShell commands assume the repository root, Python 3.12, Git, Node.js 24 and npm. For a working demo, use a configured PostgreSQL database with the project tables, a GitHub OAuth app, and a provider account for AI Fix. Preserve existing local settings. The steps below use a separate Python environment for Semgrep.

### 1. Install dependencies

~~~powershell
python -m venv .venv/api
.\.venv\api\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python setup_semgrep.py
npm.cmd ci --prefix frontend
~~~

The API dependencies include the [verification parsers](backend/AI_fix/requirements-verification.in). The [Semgrep installer](setup_semgrep.py) uses its own [pinned packages](backend/scanning_repos/requirements-semgrep.in). Use the existing master rule files in backend/scanning_repos/semgrep_rules. Rebuilding rules is a separate maintenance operation.

### 2. Configure the local environment

Use a private .env file at the project root. Keep it out of Git and screenshots. Supply your own values for the settings below. Never copy credentials from a report or someone else's installation.

| Settings | Purpose |
| --- | --- |
| HOST_URL, FRONTEND_URL | Use http://localhost:8000 and http://localhost:3000 respectively for this guide. |
| GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET | Register http://localhost:8000/auth/github/callback as the OAuth callback. |
| JWT_SECRET_KEY, SECRET_KEY | Use separate strong, stable random values to keep sessions consistent across restarts. |
| DATABASE_URL | Use the async PostgreSQL connection format postgresql+asyncpg://USER:PASSWORD@HOST:5432/DB. Confirm that the expected tables exist. |
| SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS | Configure mail delivery when using email verification. |
| AI_FIX_PROVIDER, KITANI_API_KEY | The kitani-qwen profile uses the Kitani key. Keep any working provider configuration you already have. |
| AI_FIX_FALLBACK_PROVIDER, AI_FIX_FALLBACK_REVIEWED, APINEX_API_KEY | Optional. Enable a fallback such as apinex only after approving that provider to receive the relevant source context. |

A successful database connection alone does not confirm the schema. Check the startup table report and [database models](backend/database/scan_models.py). In-memory fallback has limited persistence. The [AI job schema](backend/AI_fix/job_schema.sql) covers optional job persistence only.

### 3. Run two terminals

In the first VS Code terminal, activate the API environment if needed and run one server from the root.

~~~powershell
.\.venv\api\Scripts\Activate.ps1
python -m uvicorn main:app --reload --port 8000
~~~

In the second terminal, start the UI from the repository root.

~~~powershell
npm.cmd run dev --prefix frontend
~~~

Open [ReVAMP](http://localhost:3000), [API health](http://localhost:8000/health) and [API documentation](http://localhost:8000/docs). Keep the API terminal open to see request logs. Stop each development server with Ctrl+C in its own terminal.

## Before a demonstration

Install dependencies and check sign-in on a reliable connection. Use a repository you have permission to scan and share with the configured provider. Keep a completed scan available in history. GitHub and live AI requests require connectivity, even when both local servers are healthy.

Older reports and PDFs capture earlier experiments. Use the linked guides above for current behavior and limitations.
