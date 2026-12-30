# Isolated verification worker

## Prerequisites

Use a dedicated Linux worker environment with a restricted Docker daemon and a
reviewed gVisor (`runsc`) or Kata (`kata`, `kata-runtime`) runtime. The runtime
must actually be installed and registered with Docker under the selected name.
The backend defaults to `runsc` and never falls back to the default runtime.
Keep the daemon isolated from production workloads. Restrict its permissions
and access separately. No host paths, daemon sockets or backend credentials
belong in the worker. Use an audited toolchain with no embedded credentials,
volumes, startup hooks, package downloads or privileged helpers.

The trusted local CLI is for reviewed projects only and cannot replace this worker.
The web application never builds images or installs dependencies from incoming
repositories. Use a separate provisioning process for the following steps.

Use a separate clean build context for each approved repository commit. Never
use the backend checkout or a developer home directory as the build context.
Copy the Dockerfile and a prepared snapshot/ into that context. Omit credentials,
.git, cached build results and environment files. The snapshot must match the
scanned commit byte for byte for the selected source. A changed hash stops the run.

Use a trusted local Linux toolchain image pinned by digest. It needs Python
3.11+, /usr/bin/timeout and the appropriate offline dependencies. Python needs
pytest. Java needs Java and Maven or Gradle with dependencies under /offline
in the layout of the build user's home. Node projects need the local Jest or
Vitest binary under snapshot/node_modules/.bin, or a supported Node version
for projects using the exact test script `node --test`. Keep dependencies and sources
readable by UID 65534. All builds and tests run with networking disabled.

From the prepared context, with TOOLCHAIN set to the local digest, use PowerShell.

```powershell
docker build --pull=false --network=none --build-arg "TOOLCHAIN=$env:TOOLCHAIN" -t revamp-check .
docker image inspect --format '{{.Id}}' revamp-check
```

An operator-owned JSON registry outside the repository maps each exact
owner/repository@commit to the local image ID printed by inspect. Example shape

```json
{"owner/repository@<40 hexadecimal characters>":"sha256:<64 hexadecimal characters>"}
```

Set AI_FIX_BUILD_REGISTRY to that registry's absolute path and AI_FIX_BUILD=1
only after provisioning. Do not enable with placeholders. Protect the registry
against writes by repositories and the web process. Duplicate registrations
invalidate the registry. An optional trusted
/focused.json in the toolchain controls Python and JavaScript test selection.
Its presence disables discovery for all unmapped files. Example

```json
{"src/item.py":{"runner":"pytest","tests":["tests/test_item.py"]}}
```

Without a manifest, the worker looks for matching sibling or mirrored test
files. Missing, skipped or changed coverage cannot establish a verified patch.
The original and edited versions run in distinct containers. A failing original
never establishes that the generated edit caused a regression.

## Reviewed test plans

For Python and Node, a trusted manifest may provide explicit offline command
arrays. Type checking and building run on both snapshots. The same ordinary
tests must pass on both. Additional regression tests run only after the
patched version passes those tests. Keep regression files distinct from the
ordinary suite. Include reviewed tests in the provisioned snapshot, separate
from the candidate edit. Example for a TypeScript module using Vitest

```json
{
  "src/calc.ts": {
    "runner": "vitest",
    "tests": ["src/calc.test.ts"],
    "typecheck": ["node_modules/.bin/tsc", "--noEmit", "--project", "tsconfig.json"],
    "build": ["node_modules/.bin/tsc", "--project", "tsconfig.json"],
    "regression_tests": ["tests/calc.regression.test.ts"]
  }
}
```

Only list steps and files that apply to the pinned project. A root tsconfig.json
requires an available compiler or a reviewed typecheck command for TypeScript.
A declared Node build requires a reviewed build command. Repository npm scripts
are never run automatically. Review the build and test setup independently.
Matching test identities cannot establish that the tests cover every behavior
or that a malicious repository produced trustworthy reports.

## Check readiness

Run these commands from the ReVAMP root in the backend environment. Set the
environment variables in that process first. The CLI does not load .env.

```powershell
python -B -m backend.AI_fix.validation.build
python -B -m backend.AI_fix.validation.build --baseline owner/repository $env:SCANNED_COMMIT src/calc.ts C:\review\calc.ts
```

The first command reports configuration only, also available under
`project_verification` at `GET /api/ai/health`. The second starts the actual
isolated baseline, comparing the original file bytes to the supplied local
reference. It prints only the completed count and test identity digest on
success. A successful baseline alone cannot authorize a patch.
Worker codes 10–13 cover build, test, type and regression failures.
Codes 20–27 cover incomplete evidence, missing tools, mismatched source or
unavailable isolation. Code 124 indicates a timeout. Set `AI_FIX_BUILD=0`
and restart the backend to disable execution without enabling host execution.
