# Phase 10.3 manual validation

The previous log window contained 10 completed generation requests and six returned patches. Five passed source checks, one required further review, and project tests were skipped for all six. Six HTTP 401 responses occurred before generation. Count these separately from generation failures.

## Changes to exercise

- Reopen an active job. A temporary missing response should reconnect to the same ID. After two additional missing responses, or for an expired saved result, explicit generation is required. Storage remains process-local unless persistence is configured.
- When the session expires, the client tries one cookie renewal for an authentication failure. A missing GitHub session or failed renewal prompts sign-in. Another account cannot retrieve the job.
- Reopen or regenerate the same finding. Concurrent submissions should share an enqueue request. Completing a new job records the server retention interval for that tab.
- In Java repairs, prefer standard path APIs unless the file imports FilenameUtils. The dependency guard still reviews new external imports. A failed backup import may receive a final correction inside the job budget.
- When the finding remains, the fallback receives the original line range and checks alternate branches. Missing replacement text is still rejected. A single alphabetic edit label may be discarded only for one exact, unique search.
- The final focused Apinex correction now has a 20-second generation window. The full request includes other generation and verification stages.

## Synthetic comparison

Each route received six single-edit Java examples, three High and three Critical, with no fallback. Model names are provider identifiers. A match requires a published diff, fixture rule removal and exact agreement with the reference. No project builds or actual repository findings were sent to providers.

| Provider | Model | Matches | Median seconds |
| --- | --- | ---: | ---: |
| Kitani | qwen/qwen4-35b-a3b | 6/6 | 1.11 |
| Apinex | free/deepseek-v4.1-flash | 5/6 | 3.20 |
| FreeModel | gpt-6-luna | 6/6 | 1.31 |
| FreeModel | glm-5.3-flash | 6/6 | 2.34 |

Apinex returned HTTP 429 for the final case. These small independent requests do not measure multi-step fallback performance. The default routes are unchanged.

## Manual acceptance

Use the same High and Critical findings and commit as the previous round. Use fresh generations. Record the number requested, completed, delivered, applied and verified separately. Keep unrelated retries and polling responses out of the denominator. The delivery target is 85% with no acceptance of unsafe patches. Compare the actual diff, project build, behavior and scanner result for each delivered patch.

Automated checks from the repository root

```powershell
python -B -m pytest -p no:cacheprovider -q backend/AI_fix/tests backend/AI_fix/provider_fallback_tests.py --ignore=backend/AI_fix/tests/test_chat_path.py
node --test frontend/aiFixApi.test.mjs
npm.cmd --prefix frontend run check -- --noEmit
```

The optional live comparison uses the configured provider credentials and overwrites phase103-results.json.

```powershell
python -B -m backend.AI_fix.evaluation.phase103_trial --live
```
