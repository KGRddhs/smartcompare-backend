## What

A saved price is checked again when it is read from the cache: its title must match the request. That check read the brand and the name only, while selection, the cache write and the display check read the brand, the name and the variant. So a right saved price was refused at every read when the variant held a word the check reads (a concentration, a gender word, a model word such as "Pro Max"), and a saved price whose title contradicts the variant was served and then hidden at the display.

This pull request lets the cache read judge the whole request. It is dark: two new switches, both default off. With both off nothing changes.

## Change

- `app/services/structured_comparison_service.py`:
  - `_cache_price_identity_ok` gets three keyword-only parameters (`variant`, `site`, `cache_key`). Its three callers pass them: the L1 read and the L2 read of `_get_price`, and the tier-3 guard `_persist_tier3_estimate`.
  - `ENABLE_CACHE_READ_WHOLE_REQUEST` (default off). On: the text judged is brand, name and variant, built with the helper selection and the cache write use (`_shopping_cache_key_or`). A variant that is missing, empty, not a string or already inside the name gives the text used before.
  - `ENABLE_CACHE_READ_TEXT_DIFF_LOG` (default off; log only, it changes no verdict). On: when the two texts differ the other text's verdict is computed too, and when the two verdicts differ ONE line `[PRICE] cache_read_text_diff` is written: which text ruled, the caller (l1, l2, tier3), a 12-character hash of the cache key, the category, both verdicts and their reasons, the two texts and the saved title, each cut at 512 characters. Names only: no amount, no address, no user value.
  - The verdict that does not rule leaves no trace: it is computed with the twin-guard refusal record unbound and then restored, it raises no counter and writes no `cache_read_rejected` line, and a fault inside it never changes the read.
  - With the verdict switch on, the existing `cache_read_rejected` line names the text that ruled, cut at 512 characters; with it off that line is unchanged.
  - Both switches off: one check per read, and the same verdict, counter, line and record as before.
- `CLAUDE.md`: one entry for the unit.

## Tests

- `tests/test_inc_x1_cache_read_text.py` (new): 138 rows fail at main and pass now, and 143 pins pass at main and now; seven rows were added after the adversary's read (288 in all). They cover eight real request and title pairs (perfume and electronics) in ten switch mixes, the four mixes of the two new switches, the off spellings, malformed variants and names, the one line and each of its fields, the no-trace rule with the twin guards on, the three callers (an AST pin, and through `_get_price` and the tier-3 guard), and the early returns.
- The five existing test files that call the function pass unchanged; seven neighbour files pass.
- Twenty-one changed versions of the fix each fail at least one test.
- A wider set of 274 test files: 15,219 tests pass; 11 fail on the build machine only and fail the same way without this change (nine checks of Windows line ends in files this unit does not touch, and two tests of `tests/test_page_scraping.py`).
- One adversary read the built code: sound, with limits (no blocking or major point). With both switches off the built code and main agree on 263,448 reads (the verdict, the counter, every log record, the refusal record); with the log switch on the verdict that does not rule leaves no trace in six switch mixes; with the verdict switch on, no price the write gate accepts is refused at the read.

## Limits

- With the verdict switch off, which is the state at the merge, the read is as before: the defect stays until that switch is set.
- On the camera path the display name has no variant, so with the verdict switch on the read is stricter than the display check there, and equal to the write gate.
- At the L2 read a row without a title is served whatever the text, as before; the change matters there only with title persistence on.
- The log line is written only when the two verdicts differ.
- With the verdict switch on, the read can serve an entry that the read refused before and that selection would also refuse: only an entry that was not stored through the write gate under that text (an old row, a row of the second cache layer, two requests sharing one key). The display check judges the same whole text, so the read only comes level with the display. Before the flip, each "refused before, served with the whole text" title of the log read is checked, not assumed right.
- A saved title that is not a string would be printed uncut in the new line; no input reaches that print today (the check fails earlier, on main too).

## Rollout

- The merge deploys the web service only: none of the changed files is in a job's watch patterns.
- Dark at the merge: both switches unset. The log switch comes first, in its own step, with a names-only read of its lines over some days; then the verdict switch. Rules for that window: off at the first refusal of a saved price whose title is right for the whole request; the verdict switch is on before `ENABLE_PRODUCT_RESOLVER` is ever set.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

