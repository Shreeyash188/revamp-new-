# Phase 14 repository assertions

## What changed

Some valid tests were invisible to the assertion checker, especially Python
test classes, reversed expected/actual arguments, direct Java assertions and
simple if/else functions. A disabled test could also trigger an unnecessary
repair. The following modules now handle these cases.

- `context/project.py` derives safe local test paths. Plain Java sources gain
  a sibling lookup such as FeeTest.java. Standard Java module paths keep the
  existing test conventions.
- `pipeline.py` uses that lookup for optional checks on the authorized commit.
  It keeps the existing shared context budget of two reads and up to three
  seconds of spare time. Looking for a plain Java test can use an otherwise
  unused read. The result is reused across repair attempts.
- `validation/expectations.py` reads simple integer examples in Python test
  classes and unittest assertEqual calls, Java assert and assertEquals, and
  JavaScript or TypeScript strict equality assertions. It supports comparisons
  in both directions and simple if/else returns. It ignores common disabled
  tests, shadowed Python targets and ambiguous or unsupported expressions.
- `tests/test_phase14.py` covers positive, negative and pipeline cases. The
  root .gitignore allows the new test file.

The checker parses bounded inputs without executing tests, importing project
code or sending new test files to providers. Feedback uses the existing
protected repair path. An eligible patch with conflicting evidence requires
review. A match never supplies the separate project-test verdict. If tests
are missing, unsupported or time out, no new evidence is inferred.

## Reproduce

From the repository root run

```powershell
python -B -m pytest -q backend/AI_fix/tests/test_phase14.py
python -B -m backend.AI_fix.evaluation.phase12
```

The [unchanged benchmark](phase12-results.json) reproduced all 200 cases.
Detection stayed at 48/48, 44/64 and 20/36 on its three sets. A separate
test supplies the exact expectations for the nine previously missed
boundary patterns in each of four languages. All 36 incorrect variants
conflicted and all 36 paired checks on intended repairs matched. The paired
checks reuse some correct implementations. These known examples do not
measure accuracy on unfamiliar repositories or live delivery rates.

## Manual review

Open a saved finding on a commit with a supported test and request a fresh
AI Fix. Inspect the source contract, attempt history and project-test
verdict. If the first candidate contradicts a supported example, an available
repair slot may correct it. An unresolved contradiction stays marked for
review. A passing first edit needs no behavior retry. Compare delivery on
the same 18 findings against the last 16/18 run. The report does not imply
a new live result.

No model, scanning configuration or database migration changed. The previous
phase remains available by reverting only the Phase 14 changes to the three
runtime modules.
