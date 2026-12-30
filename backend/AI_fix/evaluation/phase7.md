# Interactive budget trial

Reproduce with `python -m pytest -q backend/AI_fix/tests/test_phase7.py`.
The virtual clock advances only during simulated provider waits. All successful
cases return the same deterministic edit against a synthetic local rule. A
two-call scenario returns invalid JSON first. The baseline uses one model,
one repair and the previous 120-second transport limit.

| Simulated provider seconds | Previous | Strict 35 s | Shared 70 s with 45 s maximum |
| --- | --- | --- | --- |
| 12 | 12 verified | 12 verified | 12 verified |
| 34 | 34 verified | 34 verified | 34 verified |
| 40 | 40 verified | 35 timeout | 40 verified |
| 8 then 18 | 26 verified | 26 verified | 26 verified |
| 10 then 38 | 48 verified | 45 timeout | 48 verified |
| 120 | 120 timeout | 35 timeout | 45 timeout |
| 180 | 120 timeout | 35 timeout | 45 timeout |
| Total seconds | 400 | 222 | 250 |
| Verified fixtures | 5 | 3 | 5 |

Borrowing up to 10 seconds recovered the two slow successes in this sample.
The tuned policy saved 75 seconds per simulated stall. Calls longer than 45
seconds, or pairs exceeding 70 seconds, can still lose useful results. These
fixtures measure timeout behavior only. They cannot establish real provider
performance, patch correctness or production coverage. Keep the held-out cases
separate for the later quality evaluation.
