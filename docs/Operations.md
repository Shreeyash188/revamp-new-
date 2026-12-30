# ReVAMP operations

[Setup](../README.md) · [Architecture](Architecture.md) · [AI job configuration](../backend/AI_fix/README.md)

## Demo checklist

1. Confirm the API responds at /health. Check database availability and the startup log. Confirm that GitHub sign-in opens the intended account.
2. Select an authorized repository. Note the branch and revision. Submit one scan, then track the same scan ID until it reaches a final state.
3. Open Scan History and confirm that the result can be reopened. A completed result with zero findings is valid. Check scanner coverage before drawing conclusions.
4. Choose a saved finding. Request AI Fix once and wait for the job ID. Compare the proposed diff with the original code and the verification details.
5. For a boundary change, check values at the cutoff and one and two steps either side. Check return values, authorization, error handling and writes. Run relevant project tests in an isolated environment before merging.
6. Record the revision, finding, provider attempts, final verdict and tests actually run. Redact secrets and private code before sharing evidence.

## Reading AI Fix results

| Log or UI field | How to interpret it |
| --- | --- |
| status=done | Processing ended. Read the result to see whether a patch exists. |
| patch=True | A candidate was returned. This does not establish that it was applied. |
| status=no_fix | No acceptable candidate was delivered. Inspect attempt outcomes and failed checks. |
| finding_removed=fail | Verification still detected the original issue. Keep the finding open. |
| source_contract=review_required | Inspect changed behavior, especially inputs, outputs and side effects. |
| no_new_findings=pass | The checks that ran detected no new findings within their scope. |
| status=unverified or project_tests=skipped | Runtime correctness is unconfirmed. Read the skip reason. |

### Recorded example from December 30, 2026

The supplied log excerpt contained 18 explicit AI Fix results. Twelve returned a patch on the first attempt and three after fallback. Three ended with no patch because the finding remained. That is **15/18 delivered (83.3%)**. All 15 had project tests skipped and one required source-contract review. An earlier job completion had no matching result in the excerpt and was excluded. These figures describe one sample and cannot establish a general success rate.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Lost scan submission response | Check history before submitting again. Repeating a POST can create duplicate work. |
| Polling pauses on poor Wi-Fi | After six consecutive failed reads, reconnect and resume the same ID. Keep the tab open for AI Fix recovery. Regenerate only if the job expired. |
| GitHub fetch timeout | Check connectivity, authorization and access to the saved revision. A healthy localhost server cannot guarantee upstream availability. |
| Empty or incomplete results | Compare scan ID, final state and downloaded result. Retry the read. Check the scanner log for missing rules or failed tools. |
| Provider fallback warning | Check the last result and attempt outcomes. A fallback can still deliver a patch. Avoid sharing raw provider responses. |
| No requests in the VS Code terminal | Check port ownership below. Uvicorn reload normally uses a supervisor and worker. Two Python processes alone do not prove duplicate servers. |

~~~powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalAddress,OwningProcess
Get-Content .\app.log -Tail 30 -Wait
~~~

Compare the listening PID with the startup log. Stop only a confirmed stale instance after active work finishes. Ctrl+C stops the log viewer in its terminal. Keep logs private.

## Offline regression checks

Run from the root with the API environment active. Local checkout fixtures require permission to run Git subprocesses and clone a file URL. Use a fresh temporary directory. Pytest clears its base directory, so never point it at existing data.

~~~powershell
python -m pip install pytest pytest-asyncio
$tempPath = ".local/pytest-" + [guid]::NewGuid().ToString("N")
New-Item -ItemType Directory -Force .local | Out-Null
python -B -m pytest -q --basetemp=$tempPath backend/AI_fix/tests backend/AI_fix/provider_fallback_tests.py backend/scanning_repos/scan_integrity_tests.py backend/scanning_repos/scan_policy_tests.py backend/scanning_repos/scanner_semgrep_tests.py
Push-Location frontend
node --test aiFixApi.test.mjs boundaryReview.test.mjs scanNetwork.test.mjs
npm.cmd run check
Pop-Location
~~~

The AI Fix suite excludes local live-provider probes. These checks do not submit a real scan or apply a live patch. For the separate offline correctness benchmark see [its prerequisites](../backend/AI_fix/evaluation/phase12.md).

## Repository maintenance

- Keep credentials, authentication state, logs, scan caches and local benchmark captures private. The readiness evaluator discovers some audit files by their root filenames.
- Preserve the source package backend/AI_fix/cache. Only Python bytecode and pytest caches are disposable.
- For an installed Graphify CLI, run the commands below from the root after source changes. The update indexes code locally. Markdown edits alone may not change the graph.
- Inspect graphify-out/GRAPH_REPORT.md, graphify-out/graph.json and graphify-out/graph.html locally. Review generated content for sensitive information before sharing.

~~~powershell
$env:PYTHONUTF8 = "1"
$env:GRAPHIFY_VIZ_NODE_LIMIT = "6500"
graphify update .
graphify query "How does the AI Fix pipeline verify a candidate?"
~~~
