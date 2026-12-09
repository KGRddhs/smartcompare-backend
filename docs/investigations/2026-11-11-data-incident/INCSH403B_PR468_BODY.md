## What

With `ENABLE_HOST_STOP_AFTER_REFUSAL` on, the host stop (INC-SH403, pull request 463) reads the shared cache key of a host before every live request to it, also for every host that is not stopped, and twice per request on the product-feed path. The request waits for that read. This pull request lets a process remember, for 60 seconds, a host it found not stopped.

## Change

- `app/services/host_stop.py`: a constant `CLEAR_SECONDS = 60` and a process memory of hosts found not stopped, under the module's lock, holding at most 4,096 hosts (cleared whole when a new host arrives at the cap; the memory of stops is never touched by it).
  - `admit` reads, in one lock hold, the memory of stops first (a stop this process holds always wins) and then this memory: a host known not stopped is let through with no key read.
  - After a key read that finds no live stop, or a read that fails (the existing fail-open case), the host is marked not stopped until 60 seconds after the check began, and only if the process has not seen a refusal of that host in the meantime.
  - A stop this process writes, or finds in the key, drops the host's mark.
  - With the switch off nothing of this runs.
- `CLAUDE.md`: one entry for the unit.

## Tests

- `tests/test_inc_sh403b_clear_memory.py` (new): 18 tests. 12 rows failed at main on assertions and pass now, among them white-box rows on the memory itself (a stop beside a live mark, and no mark after a stop is written, found, or seen during a read); 6 pins pass at main and now.
- `tests/test_inc_sh403_host_stop.py`: three rows move by design: each moves its fake clock past the 60 seconds, where a second check must read the key again (`test_red_c_no_503_retry_toward_a_stopped_host`, `test_red_a_cache_read_fails_open`, `test_f2_d_m2_key_not_finite_fails_open`).
- The unit's four test files: 412 tests pass. Thirteen changed versions of the change each fail at least one test.
- A wider set of 88 test files: 7,485 tests pass; 13 fail and 2 error on the build machine only, in files this unit does not touch (checks of Windows line ends, a tokenizer download that the test guard blocks, and two tests of `tests/test_page_scraping.py` that fail the same way without this change).
- One adversary read the built code: sound, with limits (below). With the switch off, the built code and main agree in every spelling it tried (the same answers, no key read, no memory entry, no log line). It found no path where a mark lets a request through to a host this process saw refuse, no nested hold of the lock, and no dictionary touched outside it.

## Limits

- A stop written by another process is seen here at most 60 seconds late while the cache answers; while the cache is down, not at all, as before. In that window this process can be refused by each request it sends before its own first refusal, which then stops it at once.
- Requests that start while a read of the same host is in flight still read.
- The 60 seconds count from the start of the check that read the key, so a slow read leaves fewer of them.
- A backward step of the system clock can lengthen a mark by the step.

## Rollout

- The change acts only with `ENABLE_HOST_STOP_AFTER_REFUSAL` on, which is unset on web: the merge changes nothing a user sees.
- The merge deploys the web service only: no job's watch patterns hold a changed file.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

