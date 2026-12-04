## What

Adds one switch, `ENABLE_ANTHROPIC_PROBE_OUTCOME` (default off, read per call). With the switch off, nothing changes.

After a pause, the anthropic breaker admits one test call. Its admission step has a time limit for its cache calls. When the limit runs out, the call goes out anyway. With the switch on, the outcome of that call is recorded like any test call's: a success closes the breaker, a failure opens it again.

The change is one line in `app/services/llm_router.py`.

## Tests

- `tests/test_inc_brk_1_admission_outcome.py`: 16 pass. Three rows fail on main's code and pass with the switch on.
- The router's own tests and the neighbours pass (816 tests with the new file).
- Four changed versions of the line each fail at least one test.

## Limits

- A first cache read that takes over 0.5 seconds by itself is not covered.
- The first call after a pause records its result, as any test call does. That is two more cache calls, about a third of a second. If the caller has a tight time limit, the answer can arrive too late.
- If one cache call takes more than about a quarter of a second, a cancelled call can let one more test call through than today.

## Rollout

- The merge deploys the web service only: none of the changed files is in a job's watch patterns.
- The switch stays off. It is set on web on the owner's typed sentence. Rollback: unset it (read per call).

🤖 Generated with [Claude Code](https://claude.com/claude-code)
