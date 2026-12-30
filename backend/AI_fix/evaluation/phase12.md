# Phase 12 local correctness benchmark

From the repository root run

```powershell
python -B -m backend.AI_fix.evaluation.phase12
```

Add `--save` to replace [the detailed local report](phase12-results.json).
The command uses the backend Python environment, a JDK with source-file
execution, and Node with TypeScript stripping. It runs only built-in examples
in temporary directories. It needs no Wi-Fi, provider keys, Docker or checkout.
No unreviewed patch is executed. TypeScript execution here does not type-check
a project.

## What changed

Previously the larger input grid affected diagnostic counts only. A candidate
that passed the short examples could still be counted as correct after a grid
failure. The scorer now counts either kind of disagreement once per candidate
and records the first grid counterexample. A separate set covers inventory,
postage and signed offsets with two valid implementations per family.

The original set uses explicit examples. The harder and fresh sets also exercise
all 256 pairs of integers from -3 to 12 per edit. Expected values are supplied
independently of the proposed code. Structural checks and an additional literal
assertion are compared with the observed behavior. These checks do not receive
the grid answers.

## Results

| Set | Candidates | Incorrect | Detected before | Detected now | Correct edits flagged |
|---|---:|---:|---:|---:|---:|
| Original | 60 | 48 | 48 | 48 | 0 of 12 |
| Harder | 80 | 64 | 44 | 44 | 0 of 16 |
| Fresh | 60 | 36 | New | 20 | 0 of 24 |

Each variant is repeated in Python, Java, JavaScript and TypeScript. The fresh
set contains three grid-only failures per language. The automatic checks still
miss five harder and four fresh variants per language. The benchmark measures
these misses. It does not repair them or change provider selection, scan
coverage, job deadlines, patch availability or verification verdicts.

## Manual review

1. Confirm `complete` and `passed` are true and `problems` is empty.
2. Open `suites.fresh.languages.python.cases` and locate `postage/cap`.
   Its short examples pass. The first grid failure is at (8, 0), where
   the required value is 2 and the edited function returns -1.
3. Compare the same entry in Java, JavaScript and TypeScript. Inspect
   `missed_cases` for runtime errors that the automatic checks missed.

A nonzero exit indicates missing runtimes, incomplete evidence, unexpected
classifications, differences in recorded runtime failures, false alarms or
detection below the per-language regression thresholds. The fresh thresholds
record this run as a baseline for future changes. A passing run can contain
known misses. The report always leaves production approval false.

The benchmark is independent of the web application. No restart or database
migration is required. The original single-suite command remains available
through `python -B -m backend.AI_fix.evaluation.behavior`.
