# Phase 3 context comparison

Run from the repository root with the following command.

    python -m pytest -q backend/AI_fix/tests/test_phase3.py

The four paired fixtures put a referenced constant more than 65 lines above
a finding and an unrelated declaration nearby. Each pair submits the same
scripted replacement under both selectors and checks the exact replacement,
diff equality, syntax and deterministic scanner verdict.

| Measurement | Previous selector | Structural selector |
| --- | ---: | ---: |
| Distant declarations present | 0/4 | 4/4 |
| Scripted expected edits verified | 4/4 | 4/4 |

These checks cover Java, Python, JavaScript and TypeScript. Additional tests
exercise commit-pinned reads, same-package interfaces, scoped configuration,
masked helpers, read limits, time reserves, truncation and rollback.

No live provider was used. The scripted results establish edit compatibility
only. Before treating the budget ceilings as final, compare actual generated
patches on reviewed, held-out cases with identical models, settings and
verification policy. Record correctness and abstentions by language and
truncation status. The Phase 0 holdout remains untouched.
