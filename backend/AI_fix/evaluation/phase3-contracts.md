# Experimental architecture, phase 3

The interactive AI Fix routes enable `enforce_contract` for generated patches
and local repair candidates. Earlier offline replays retain their original
settings so their source-check baselines remain reproducible.

After syntax validation, the backend compares the enclosing callable at the
reported line with the proposed source. It uses Python AST or the existing
Java, JavaScript and TypeScript parsers. It rejects a missing or changed
signature and a dynamic body reduced to an obvious constant or empty stub.
A failed check returns through the existing bounded repair policy before
external scanning. Names, overloads and ownership matter when matching.

The check covers a single enclosing callable. Top-level changes may have no
applicable contract. Ambiguous matches require review. This heuristic can
reject intentional API changes and cannot detect every incorrect condition,
removed side effect or change in business logic.

The public verdict still requires passing project tests against the original
and patched versions in a pre-provisioned isolated environment pinned to the
same commit. Without this evidence the candidate stays unverified. The route
and review details now explain skipped tests. No repository code runs on the
backend host. Policy version behavior-v5 separates older cached verdicts.

Run the focused regressions from the repository root.

```powershell
python -B -m pytest -q backend/AI_fix/tests/test_delivery.py -k "contract or skip_explains or overload"
```
