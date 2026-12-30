# Phase 10 provider optimization

## Decision

Prioritize Groq GPT-OSS and Apinex DeepSeek for further matched evaluation. Keep the deployment order unchanged. Groq led on exact edits and elapsed time. DeepSeek alone passed the Python behavior probe. A single trial per control does not establish a reliable winner by vulnerability type. The older 83.3% rate-limit observation was about the primary role across retries, not a measured failure probability for a specific model.

## Live controls

The December 29 trial used 13 synthetic requests. No repository content or expected solutions were sent. All four routes received the same ordered controls until a transport failure. Each response budget was 1,024 tokens at temperature zero. The client used a 35-second timeout and no retries. Provider-specific JSON and reasoning options differ. Timings include failed HTTP requests. No provider reported complete cost evidence. [Recorded outcomes](phase10-live.json)

| Route | Java timeout | JS cache | TS attempts | Python boundary | Applied | Total time |
|---|---|---|---|---|---:|---:|
| Groq GPT-OSS 120B | Match | Match | Match | Invalid | 3/4 | 3.10 s |
| Apinex DeepSeek V4.1 Flash | Different | Unmatched | Match | Pass | 3/4 | 16.54 s |
| Inferway Qwen | Invalid | Match | Match | Invalid | 2/4 | 28.96 s |
| OpenRouter Particle | HTTP 429 | Unattempted | Unattempted | Unattempted | 0/1 | 1.33 s |

Different means an applicable edit differed from the reference. It could be equivalent. Unmatched means the edit could not be applied. Invalid means the structured edit did not validate. Python uses the existing restricted AST behavior probe. Generated code was never executed. The earlier Phase 7 trial recorded three passing DeepSeek controls and one Particle match in two attempts. This time DeepSeek passed two and Particle was unavailable immediately. The change between trials is a reason to repeat the comparison.

## Root causes and changes

The previous provider trial used different control sets across routes. The explicit --compare mode in evaluation/provider_trial.py now gives the selected routes the same tasks, requires allowlisted destinations, keeps credentials endpoint-specific and preserves Inferway guest access. Groq requires explicit selection and the configured model. The trial cannot approve a routing decision.

provider_health.py previously treated access and billing rejections as successful endpoint responses. Repeated 401, 402, 403, 404 and 410 responses now pause the affected model using the existing threshold and cooldown. Sibling models stay eligible. A late cooldown response can extend the wait without releasing another in-flight recovery probe. This per-process protection does not resolve upstream capacity limits or guarantee recovery. No API contract, secret, provider order or scanner gate changed.

The existing router already scopes reviewed comparisons to language and CWE. It requires at least 30 matching, independently reviewed cases per pair and current version evidence before preferring an alternate primary. These four small controls cannot meet that standard. A routing change would require separate evidence including failed cases, observed behavior, false approvals, latency and available costs. No WebGoat retest was performed in this trial.

## Validation

Seven new tests in tests/test_phase10.py failed before implementation and passed in the complete suite. The test file is included through .gitignore. A sandboxed subset stalled and was stopped. The subsequent loopback-enabled offline suite passed 774 tests with 899 warnings, excluding the standalone live chat probe. Frontend API tests passed 14/14. The 2,100-case scripted scale benchmark retained 1,860 public unverified candidates, 240 no-fix outcomes, 60 expected behavior mismatches and zero unexpected failures.

[Before](phase10-before.json) and [after](phase10-after.json) both recorded 11 applied edits, nine delivered marker removals and zero independently verified public fixes on 12 scripted cases. Median times were 7.74 and 10.02 ms. P95 was 112.06 and 118.64 ms. One run per build is insufficient for a latency conclusion.

Reproduce offline with python -B -m pytest -q backend/AI_fix/tests/test_phase10.py and python -B -m backend.AI_fix.evaluation.remediation. The following separate command consumes live provider quotas and can incur charges.

    python -B -m backend.AI_fix.evaluation.provider_trial --compare --live --provider APINEX --provider PARTICLE --provider GROQ --provider INFERWAY

