## What

Some perfume lines are sold as a men's and a women's bottle under one name: Calvin Klein Eternity, Euphoria and Obsession, Carolina Herrera 212 VIP, Guess Marciano and Seductive, Paco Rabanne Black XS. A comparison that names such a perfume and nothing more ("Calvin Klein Obsession") could take a listing of the other gender when it was the cheaper one.

This pull request adds a rule to the selection gate: for those seven lines, a search that names the perfume and nothing more does not take a listing that states the other gender than the line's plain bottle.

It is dark: behind a new switch, `ENABLE_LISTING_MATCH_PLAIN_LINES`, default off. With the switch off nothing changes.

## Change

- `app/services/price_service.py`: a table `_GENDER_FLIP_PLAIN_LINES` (seven rows: house words, line words, the plain bottle's side), a switch reader, a function `_plain_line_twin_refused`, and one new statement at the end of `_selection_match`. No existing statement is changed.
- The rule is asked only on a pair the matcher has accepted, so it can only refuse. It acts only when all of this holds:
  - its own switch and `ENABLE_LISTING_MATCH_GUARD` are on, `ENABLE_PRODUCT_RESOLVER` is off, and the category is fragrances;
  - the search text is at most 512 characters and holds only plain letters, digits, spaces and a few marks;
  - the words of the search are the line, at least one house word, and nothing else but house words and four padding words (by, perfume, fragrance, spray);
  - the listing states exactly one side, and it is not the plain one.
- So a search with a gender word, a concentration, a size, a flanker word, or anything the rule does not know keeps today's verdict.
- The display check, the cache read, the exact-match gate and the axis check are not touched.
- `CLAUDE.md`: the INC-X10 entry names the new switch, the table and the rule, and its two limits that now reach the new lines.

## Tests

- `tests/test_inc_x10_r2_plain_lines.py`: 75 rows fail at main and pass now (selection with and without a brand field, other house spellings, the padding words and marks the rule allows, the cache write, `select_best`, five more switch mixes, the category given as "other" or in capitals); 77 pins keep everything else as it was (the right listing, a search with a concentration, a size, a gender word, a flanker, an unknown word or character, the display check, the cache read, each switch off, the resolver on).
- The two existing INC-X10 files pass unchanged.
- Six matcher test files and a wider set of 276 test files pass with the change (two checks of that set fail on the build machine only, on Windows line ends of files this change does not touch).
- Fifteen changed versions of the rule each fail at least one test.
- With the new switch off, the built code and main give the same verdict on 67,612 labelled pairs in seven switch mixes.

## Limits

- The matcher reads the product text the app builds from brand, name and variant. On the typed path that is the user's text; on the parser and the camera paths it is a model's reading, and a reading that leaves out "for Men" would be taken as a plain search. This is the reason for the switch.
- A search that states a concentration both bottles are sold in ("Calvin Klein Eternity EDP") keeps today's verdict.
- The rule is asked in the selection gate only. A price saved before the switch is set is served until it expires.
- For three of the lines our stored listings of the plain bottle are refused today for another reason, so those shops will give no price for the plain search instead of the other gender's price.
- A listing of the right bottle whose only gender word is a pronoun of the other side in marketing text ("gift for him") is refused, as it is for the four lines of the existing guard.
- The plain side of each line is product knowledge (the brand's first bottle) and can be vetoed per row.

## Rollout

- The merge deploys the web service only: none of the changed files is in a job's watch patterns.
- Dark at the merge. The switch is set in its own window. Rules for that window: off at the first right price refused; not while `ENABLE_PRODUCT_RESOLVER` is on (the rule does nothing then).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

