## What

A test-only follow-up of INC-SH403b (#468, the 60-second "not stopped" memory of the host stop, behind `ENABLE_HOST_STOP_AFTER_REFUSAL`, which stays unset). The review of #468 found five faults its rows did not catch, and two rows that did not check their second admit. This pull request adds the rows and makes one docstring exact. No statement of the app changes.

## Change

- `tests/test_inc_sh403_host_stop.py`: the two rows that move the clock between admits (`test_red_a_cache_read_fails_open`, `test_f2_d_m2_key_not_finite_fails_open`) now also admit at +30 s and expect a single key read, so a missing clear mark fails them. They also check that the admit after 60 s read the shared key again (two reads in all).
- `tests/test_inc_sh403b_clear_memory.py`: five rows, one per fault that survived:
  - U1: at the cap, a host the memory already holds is marked again in place; only a new host clears the memory.
  - U2: an expired deadline or a value that is not a finite number in the shared key marks the host clear like an empty key (one read a minute).
  - U3: a structural pin: every read or write of the three memories in `host_stop.py` (`_MEMORY`, `_CLEAR`, `_UNBOUND_SKIPS`) sits inside a `with _MEMORY_LOCK:` block.
  - U4: a read fault marks from admit's own clock, taken before the read.
  - U5: a mark counts only while `until - now <= CLEAR_SECONDS`, to the fraction of a second.
- `app/services/host_stop.py`: the `_stop_or_clear` docstring now says what a backward clock step does: it never leaves a mark more than `CLEAR_SECONDS` to run, and a smaller step lengthens it by the step. The module's code with docstrings removed is identical to main's.

## Tests

- The two SH403 test files: 130 passed.
- Each fault, applied alone to `host_stop.py`, fails at least one row:
  - U1 (the cap guard removed), U2 (mark only an empty key), U3 (the two lock blocks removed), U4 (the clock read again after a fault) and U5 (the bound widened by a second) each fail their own new row.
  - A mark that never expires fails 17 rows, and no mark at all fails 21. Both sets include the two strengthened rows.
  - `_log_skip` without its lock fails the lock pin.
- The 43 app-wide scanners in one process, on the first commit (the second changes two test files only): 4,507 passed. The same 10 tests fail as on main: line-ending checks of files this change does not touch, on the build machine only.
- The client suites that read repository files behave as on main. One suite's 4 tests fail on the build machine's package state.
- One short adversary found one narrow gap: the two strengthened rows did not catch a missing mark. The second commit fixes it. Stated limits:
  - The lock pin cannot see a bound method or live view handed out of the lock, a shadowed lock name, a second name bound to the same dict, or one hold split in two. None of these occurs in `host_stop.py`.
  - The U5 row resolves half a second.

## Rollout

- The merge deploys the web service only (no job watches these files) and changes nothing at run time. No switch.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

