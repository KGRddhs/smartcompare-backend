The switch must stay off until its own window with the owner, which comes before the `ENABLE_PRICE_NOT_LOST` window. With the switch off, nothing changes.

## What
- Every Gulf ask buys only the gl=us Serper shopping leg. On that leg, a shopping item whose price string carries no currency we can read is never converted: for example `158.00`, `From 158`, or an ISO code outside the effective rate table. Yet it ships stamped with the ask currency (`converted_usd`), which puts an unconverted foreign amount on screen as a Bahrain figure.
  - `ENABLE_SHOPPING_STRICT_CURRENCY` and `ENABLE_SHOPPING_CURRENCY_TRUTH` do not stop it: an empty residue never pends.
- New switch `ENABLE_SHOPPING_BARE_NUMBER_REFUSAL` (`app/services/price_service.py::shopping_bare_number_refusal_enabled`; house idiom; default OFF; read per call and FIRST at every site).
  - With it on, ONE shared predicate (`shopping_bare_number_refused(price_str, shopping_region)`) refuses such an item at both doors:
    - `extract_price_from_shopping`: after every filter, just before `candidates.append`, so only a row that would have become a candidate is refused. The house miss note records rule `bare_number`.
    - The M13-10 stash `_seed_shortcircuit_candidates`: silent.
  - Refusal only: nothing is converted and nothing new is admitted. A readable sign is untouched: the target glyph, `BHD 12.500`, `$`, `US$`, or an ISO code the rate table resolves. A foreign glyph stays the strict switch's case.
- After a refusal in the request, the Tier-3 terminal writes NO negative-cache sentinel. `_get_price` keeps a request-scoped list that the Tier-1 and broader-search calls pass as `bare_refusals`. The original `if _tier3_persisted:` block is unchanged, wrapped in `if not _pc2_no_sentinel:`. So a product whose US-leg list holds only bare numbers reruns its search on every request, as it does today.
  - Without a refusal the sentinel is written exactly as today (same key, value and TTL). With the switch off the block is unchanged.

## Tests
New file `tests/test_pc2_bare_number_refusal.py`, 108 nodes at the head.
- RED, shown failing at the base (AssertionError only): R1 to R10 (11 nodes, at 44863e06 on main).
- Rows first:
  - R11 failed at 6fa78671 before the terminal step: a refusal in the broader search alone also stops the sentinel.
  - R12 and R12b failed at 7023bc7e before the check moved: an off-title bare row is no refusal and keeps today's sentinel.
- PINS:
  - switch-off identity in every OFF spelling;
  - readable currencies unchanged at both doors;
  - the GCC-leg limit;
  - real production rows (the 14 Jun US-leg trace already in `tests/test_marketplace_reseller_authority.py`; `tests/fixtures` holds no recorded Serper shopping response);
  - the note never reaches a result;
  - a 64-mix walk;
  - the sentinel as today without a refusal (P9, P12), the next request reruns (P11), and the clobber-guard log runs without a refusal and not after one (P13);
  - a guard-dropped candidate keeps today's 24-hour sentinel (P14).
- The neighbour and source-reading set (147 files, one process, at the head) passed except two tests that fail locally on main too, from the Windows line endings of this checkout: `tests/test_s81_s07_meas_harness.py::test_r35_fixtures` and `tests/test_s81_s10_fragrance_gate.py::test_r06_production_lexicon_content`.
  - On the way, two AST structural pins (the clobber guard's Tier-3 gate and the S4b call shape) caught a folded condition; the wrapper above restores their exact shape.

## Review
- One adversary: SOUND_WITH_LIMITS.
  - Switch off equals main in 279,552 of 279,552 door outputs over a 256-mix walk, in both readings of today's production switches.
  - No wrong price, no new accept, no new exception, cache key or response key.
  - It checked the catching arms of every caller in three mixes: production today, the PC2 window, and with `ENABLE_PRICE_NOT_LOST` on.
- Its minors are handled: the check moved after every filter (m1); rows kill the two live mutants (m3); the text is corrected (m4); m2 is stated below.
- A delta re-read of the moved lines: SOUND. The switch-off walk again 279,552 of 279,552 against main; the new rows kill the named mutants.

## Stated limits
- A bare number on a GCC primary leg (never bought by default) still ships as `local_bhd`. That is a later unit's case.
- The W4-7 listing-count replay passes no region, so it still counts a bare row. It feeds the confidence pill under `ENABLE_CONFIDENCE_SINGLE_COMPUTATION`.
- The stash half runs only after a genuine Tier-1 win, which a US-leg list cannot produce. It is unreachable from a US-leg list today and is kept for parity with the front door.
- A refusal of every row can fire the existing `[PRICE_FILTER_TRACE] zero candidates` INFO line, as the strict switch's pends do.
- The window's `rejected=bare_number` count is an upper bound: a row seen by Tier-1 and by the broader search counts twice.
- One narrow exception to "as today": a bare row that the Tier-1 plausibility guard would drop gets a 24-hour sentinel today and none with the switch on.
- Cost:
  - only rows stamped `converted_usd` can be lost, never a genuine row;
  - no stored table keeps the raw Serper price string, so the lost-row count comes from the window's miss ledger;
  - a database proxy read is owed before that window.

## Production
`ENABLE_SHOPPING_BARE_NUMBER_REFUSAL` is not set on web, so merging changes nothing for users. No migration and no owner step to merge.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
