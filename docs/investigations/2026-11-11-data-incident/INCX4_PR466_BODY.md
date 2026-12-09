## What

The product resolver (behind `ENABLE_PRODUCT_RESOLVER`, unset on web) can accept a model's line that leaves out the men's or women's word the shopper typed. The side is then gone from the product name and the search text, and the price path can take the other side's bottle. This pull request keeps the side the shopper typed.

## Change

- `app/services/product_resolver.py`, in `_accept` only, after an answer is accepted and its concentration fixed: the typed words outside the accepted line's window are read against the matcher's men's and women's word sets (plus male and his; lady, female and hers; the Arabic forms). When exactly one side is typed there and the line holds no side word of its own (a unisex word counts as one), the line becomes `<line> for Men` or `<line> for Women`. When both sides or unisex are typed, nothing is added. Invisible format characters are removed first, and a split "wo men" is read as one word. Any fault returns the line unchanged. The matcher's word sets are read lazily; the file stays ASCII, with no new import at its top.
- Nothing else changes: the qualifier words, the lexicon arm, whether an answer is accepted, the waiver of the line check for names with Arabic script, `apply_resolution`, the matcher.
- `CLAUDE.md`: one clause in the INC-R1 entry.

## The pin that moves

- `tests/test_inc_r1_resolver.py` case g12 pinned the loss itself (the model's line without the typed men's word); it now wants that line with " for Men".

## Tests

- `tests/test_inc_x4_resolver_side.py` (new): 286 tests. 108 rows, and g12, failed at main on assertions and pass now; 17 rows of the fix round failed on the first build and 11 rows of the last commit failed before it, and all pass now; the others are pins, among them a control row: with the resolver off, every answer, call and log line is as on main.
- The four neighbouring resolver test files pass unchanged: 738 tests on the five files.
- Thirty-three changed versions of the change each fail at least one test (fourteen of the first build, fourteen of the fix round, five of the last commit).
- A wider set of 209 test files (on the first build, before the fix round): 14,908 tests pass; 24 fail and 2 error on the build machine only, in files this unit does not touch (checks of Windows line ends, and a tokenizer download that the test guard blocks).
- One adversary read the built code. Its first read found a split word that gave the opposite side (fixed here) and the women's limit below. A re-read of the fix found it sound, with limits: two leftover spellings of the same kind (a visibly split "female", and an invisible character typed in place of a space) are fixed by a further commit of this pull request. With the resolver off, every public entry point, the lexicon, the pairs and the imports equal main.

## Limits

- With the resolver on, a typed women's word refuses titles that state no side, as the typed text does today with the resolver off. Measured on the stored titles: in the 1,639 name groups without a men's title, 921 of 1,130 accepted titles are refused, and every accepted title in 914 of those groups; on the labelled pairs, 344 of 18,027 right listings; the men's half refuses none.
- A fuzzy window can swallow the typed word; nothing is added then.
- A name with Arabic script still loses every other word the model's line leaves out (the waiver of the line check).
- A side word the model puts into its brand is not read.
- Rarer spellings of unisex, and a line that names the other side in a word outside the sets, are not read.
- A line the waiver already accepts that is not a product name carries the words too.
- A split women's word with generic, concentration or size words typed between its halves can be read as joined.
- The parser path and the camera path do not pass the resolver.

## Rollout

- The change acts only with `ENABLE_PRODUCT_RESOLVER` on, which is unset on web: the merge changes nothing a user sees.
- The merge deploys the web service only: no job's watch patterns hold a changed file.
- The resolver's own window later carries the women's limit above.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

