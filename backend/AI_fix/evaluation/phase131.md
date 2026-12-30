# Phase 13.1 patch delivery

Scope is limited to the three failed patterns in the 18-job run. The job numbers
below refer to completion order in that log. The inputs used in automated tests
are synthetic. No live job was rerun or applied.

| Job | Evidence | Change |
|---|---|---|
| 7 | Protected placeholder, then two edits that failed verification | Retry guidance asks for a distinct correction across the affected branches. A rejected edit remains blocked. |
| 13 | Unsupported replace_all flag followed by two malformed responses | An explicit repeated Java call can become a bounded list of anchored edits. Invalid or incomplete objects still fail. |
| 16 | A display marker copied into the second search, then a deferral | Retry application locally only when the marker and complete block match the visible original lines. A deferral remains terminal. |

Repeated calls must match complete Java invocation nodes on distinct, visible,
unmasked lines within the same method or constructor containing the finding.
The limit is eight occurrences. Strings, comments, other methods and ambiguous
matches prevent expansion. The normal overlap, source protection, syntax,
behavior and scanner checks still apply. The model order, timeouts, call limits
and scan workflow are unchanged.

## Replay and manual comparison

Run the focused checks from the project root.

```powershell
python -B -m pytest -q backend/AI_fix/tests/test_phase131.py
```

With a scripted placeholder followed by a failed verification, the third
attempt delivered a corrected example and withheld a still-failing example.
The Phase 12 benchmark matched the saved 200-case report, including its
known misses. These results do not estimate the live patch delivery rate.

For a matched manual comparison, use the same 18 saved findings and commit,
with fresh AI Fix requests. Record the final patch, check statuses and
attempts for every job. The previous run delivered 15/18. Reaching at least
90% on 18 findings requires 17/18. Keep unverified patches separate from
confirmed project-test passes. No phase beyond 13.1 is included.
