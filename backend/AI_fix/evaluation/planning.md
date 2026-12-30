# AI Fix planning experiment, phase 1

Run from the repository root with the backend dependencies installed.

```powershell
python -B -m backend.AI_fix.providers.readiness
python -B -m backend.AI_fix.evaluation.planning
python -B -m pytest -q backend/AI_fix/tests/test_planning_trial.py
```

The first command reads the five prospective provider configurations locally.
Configured means a key is present, the endpoint matches and the allowlist permits it.
Authentication, free quota and model access remain untested. No command enables a provider.

The second command replays the same synthetic patch responses in both arms.
The baseline goes directly to generation. The experiment uses the existing context
tiers to request a short structured plan for framework or cross-file changes.
It passes the plan as untrusted user data. Invalid, unavailable or oversized
plans leave the original generation prompt intact. This trial permits one
planning call and one patch call, with no paid or live transport.

Compare source_status, published, matches_fixture and behavior separately.
The exact and partial controls use a narrow AST check for a positive-number
predicate at -1, 0 and 1. Unsupported shapes and other cases remain unknown.
The check never executes generated code. The partial control should pass source
checks and fail the behavior check. No fixture supplies project-test evidence.

These runs test routing and scoring. They cannot rank models or prove a quality
gain. Before connecting real models, confirm free access and data handling,
then compare independent responses on identical inputs with project tests.
