# Phase 2 provider comparison

This is an isolated experiment. The production router, destination allowlist
and key configuration stay unchanged. The CLI accepts no repository paths,
custom URLs, source strings or user prompts. It uses fixed synthetic examples.

Run the offline tests from the repository root.

```powershell
python -B -m pytest -q backend/AI_fix/tests/test_provider_trial.py
python -B -m backend.AI_fix.evaluation.provider_trial
```

The second command lists the routes without calling them. For authorized live
tests, recheck current prices and account terms first. Use the explicit
`--live --provider NUMES` options to test just one provider. Costs and free
tiers can change. The fixed model IDs do not enforce billing at the provider.

## Method

Each route gets one simple JavaScript edit, a direct Python edit, a structured
plan, then the same Python edit with that plan. The same model fills both roles.
Each stage has a 35-second HTTP timeout and a 1,024-token output limit.
No automatic retries or paid model substitutions. Stop on transport errors,
invalid response envelopes, or an unusable plan. Timings measure HTTP calls
in seconds. A missing stage was never attempted.

The runner replays each returned edit through the local Phase 1 pipeline.
The JavaScript result is scored against expected source. The Python fixture
also checks negative, zero and positive inputs using the restricted AST probe.
No model output is executed. Project tests are unavailable for these fixtures,
so published candidates remain unverified. The JSON report records requested
models, timings and verdicts only. It does not establish upstream model identity.

## First run

See [the aggregate results](provider-trial-results.json). The trial made 16
generation requests across seven routes. Two completed all stages. Both
Inferway Qwen and SandBase DeepSeek passed the direct and planned Python
controls. The planner made no difference to correctness on this example.
Numes also passed direct generation before rate limiting. TokenRouter timed
out on Python. NVIDIA GLM timed out on JavaScript. NVIDIA GPT-OSS returned
HTTP 410 and OpenRouter GLM returned HTTP 429. These are availability results.

ZRO accepted model discovery, but the free allowance could not be isolated
from paid usage. Other account-dependent plans were excluded. Keep the live
application unchanged until repeated, independent cases demonstrate value.
