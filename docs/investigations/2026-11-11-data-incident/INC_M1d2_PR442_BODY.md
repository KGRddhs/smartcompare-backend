`ENABLE_MATCH_BASE_GUARDS` stays unset on web, so merging changes nothing for users. Its window still needs the real-title evidence round; this PR's adversary is the second sound adversary ruling ORCH-M1D-C asks for.

## What
INC-M1d2 narrows INC-M1d's two base matcher guards (G1, G3) behind the same switch. With the switch on, they now refuse only a SUBSET of what INC-M1d refused, and never a pair the switch-off code accepts.
- **G3** moves into `_selection_match`. It no longer refuses:
  - Le-named houses beside a spelled-out Eau de Parfum (a le-parfum word-order test);
  - a fixed list of cologne-native lines (`_M1D2_COLOGNE_NATIVE`), including the folded spelling of "Eau d'Orange Verte".
- **G1** reads the house's own brand-field spellings:
  - unicode hyphens and dots as spaces;
  - "St" as Saint;
  - one typo in two-word forms;
  - a one-word brand when the title names the house.
- `app/services/price_service.py`, one CLAUDE.md row, and a new test file `tests/test_inc_m1d2_guard_narrowing.py`. Ruling ORCH-M1D2-A and B.

## Tests and measures
- **RED at base:** 96 failed (AssertionError only), 81 passed, 10 xfailed.
- **Rows-first proof at 86ec11b2:** only the ASCII-apostrophe row failed.
- **At the head:** the new file, INC-M1d's and INC-M1b's files give 876 passed and 21 xfailed (the stated limits, strict). The 41 matcher suite files are identical with the switch unset and on.
- **Source readers:** they pass, except one test that fails on main too in this Windows checkout (CRLF fixtures).
- **Stored real-title sets (67,612 pairs):**
  - switch off is bit-identical to main;
  - with the switch on, nothing main accepts is refused;
  - INC-M1d's right pairs it lost drop from 4 to 1.
- **The adversary's shape sets with the switch on:** Le-named refusals 66 to 0, cologne-native 52 to 0, G1 spellings 45 to 6 (the 6 are store names).

## Review
- **One adversary on the WHOLE guard set** (INC-M1d plus INC-M1d2), switch on, both lenses: NOT_READY with one major. "Eau d'Orange Verte" with an ASCII apostrophe folded past the list.
- **Fix round, rows first:** the folded spelling joins the list.
- **Delta re-read: SOUND.**
  - 22 spellings now named;
  - 0 accepts gained;
  - 0 refusals beyond INC-M1d;
  - switch-off identity holds.

## Stated limits
- **m1:** the one-word brand path folds the whole title with no length cap. A pathological 24,000-space title costs seconds with the switch on.
- **m2, m3:** some right pairs stay refused:
  - short typos ("Yves Sant Laurent", "Christian Doir");
  - partial brands ("Yves Saint");
  - a store-name brand field;
  - a house name containing "Parfum".
- **m4:** 12 mutants of the guard code survive the committed tests; most loosen bounds that keep wrong pairs refused.
- **m5:** CLAUDE.md wording follows the above.
- Store-name vendors ("Paris Gallery") and "Emporio" stay stated. D2 and L-1 belong to INC-M1c.
- A hermetic count is not the production proof.

## Deploy
A merge deploys `web` only: no job's watch patterns name `price_service.py`, `CLAUDE.md` or the new test file.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
