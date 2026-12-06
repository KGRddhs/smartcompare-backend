## What

Versace Dylan Blue is sold as an EDT for men and an EDP for women. The line-gender guard (INC-X10, `ENABLE_LISTING_MATCH_GUARD`) treats the whole line as a men's line, so a comparison that asks for "Versace Dylan Blue EDP" refused its own right listings.

This pull request makes that one row of the guard's table apply to the EDT only.

## Change

- `app/services/price_service.py`: `_vd_gender_line_flip` skips the Dylan Blue row when the query states a concentration other than EDT (`_GENDER_FLIP_EDT_ONLY`). Six lines.
- `CLAUDE.md`: one sentence in the INC-X10 entry.
- No new switch. With the guard off, nothing changes.

## Tests

- `tests/test_inc_x10_r1_dylan_blue_edt.py`: 11 rows fail at main and pass now (selection, the display check, the cache read and the cache write); 17 pins keep the rest of the guard as it was.
- The existing INC-X10 file passes unchanged. Four changed versions of the fix each fail at least one test.

## Limits

- A query without a concentration ("Versace Dylan Blue") keeps the men's side, as before.
- The cache read builds its query from brand and name only, so a price stored with the concentration in the variant field is looked up again. No wrong price comes from it.
- A cheaper listing for men that a shop labels EDP is still taken for an EDP query, as before.
- No other line of the table is decided by the concentration.

## Rollout

- The merge deploys the web service only: none of the changed files is in a job's watch patterns.
- The guard is on in production, so the change is visible as soon as the deployment is live. It merges only after the owner has been told.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

