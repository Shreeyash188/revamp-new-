# Phase 2 job orchestration

The old web flow waited for source retrieval before claiming a job. Concurrent
requests could repeat that work. The memory store could evict active jobs,
stages could move backwards and a project runner exception could discard a
source-checked patch. Cancelling an asyncio task alone did not signal the work
running inside nested executor threads.

The review UI now queues by default after server-side authorization. Only the
winning job fetches the commit-pinned source. The result cache still requires
the source digest. Progress records include retrieval, analysis, context,
generation, application, security, repair and project checks as applicable.
Cancellation propagates to nested deadlines and the Docker runner. In-flight
HTTP calls can still finish under their socket timeouts. Final states reject
late writes. The in-memory store keeps active jobs and returns HTTP 503 at
capacity. A missing or timed-out project check yields an unverified candidate.
Confirmed failures still withhold the patch.

## Offline comparison

| Measure | Phase 1 | Phase 2 |
|---|---:|---:|
| AI Fix build | 6ca88ec31f15c964 | 2161a6db3a104ec8 |
| Backend tests passed | 622 | 630 |
| Frontend tests passed | 9 | 11 |
| Saved edit replay | 5/5 | 5/5 |
| Scripted cases | 2,100 | 2,100 |
| Source verified | 1,620 | 1,620 |
| Public unverified | 1,860 | 1,860 |
| Public verified | 0 | 0 |
| No fix | 240 | 240 |
| Intentional behavior mismatches | 60 | 60 |
| Unexpected failures | 0 | 0 |
| Scripted median / P95 ms | 8.95 / 21.13 | 9.16 / 20.62 |

The scale suite digest is unchanged. Use the commands in phase1-generation.md
to reproduce the comparison. The pipeline benchmark does not measure hosted
generation, real project execution or queue latency. Job-specific tests also
exercise 140 scripted trials under progress tracking, duplicate joins before
retrieval, cancellation, stale jobs, capacity and missing execution evidence.
The final backend run took 65.36 seconds and emitted 890 warnings. The in-memory
Vite build passed, as did focused TypeScript checks for the three affected files.

## Manual checks

1. Restart the backend and frontend. Open AI Fix and check stage updates.
2. Reopen the same finding in that tab and confirm the job ID stays the same.
3. Cancel a running job and verify a new request requires an explicit retry.
4. Check that unavailable project tests never produce a verified verdict.

See ../README.md for budgets and rollback flags. No new service or migration
was introduced. The default store requires one process. Optional persistence
retains job records, but a restarted process cannot resume interrupted model
calls. Docker cancellation was checked with a simulated subprocess. No live
provider or PostgreSQL deployment was exercised. Phase 3 awaits manual review.
