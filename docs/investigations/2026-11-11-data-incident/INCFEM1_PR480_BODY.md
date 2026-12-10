## What

A search that states the women's side ("... for Women") today refuses every shop listing whose title does not itself say women. The rule exists because some perfume lines are sold as a men's and a women's bottle under one name, and a listing of such a line that names no side can be the men's bottle. For a line that has no men's bottle the same rule refuses the right listing, so many women's searches end with no confirmed price.

This pull request lets such a search take two kinds of listings. It is dark: behind a new switch, `ENABLE_LISTING_MATCH_WOMEN_LINES`, default off, read per call. With the switch off nothing changes.

- F1, any line: a listing whose title says "for Her" or "Ladies" right after the line's words (only concentration words may stand between) and holds no men word. Only when a word of the listing's brand field is in the search.
- F2, the 36 lines of a new table: a listing whose title does not state the men's side alone. Only when one of the line's words is a word the identity check reads for that listing.
- Neither lift accepts anything by itself: it stands the women's refusal down, and the identity check and every other check still run.
- Never: a search that holds a men word; a listing that states the men's side alone; a line of any of the four in-code twin tables, named in the search or in the listing's brand field, whatever their switches; any category but fragrances.

## Change

- `app/services/price_service.py`:
  - `VariantDescriptor.fold_words`: the same words as `fold_tokens`, in their order. The memo key does not change.
  - The table `_WOMEN_SIDE_LINES` (36 entries: house words, line words, the line's side), the switch reader `listing_match_women_lines_enabled`, four helpers and `_vd_women_side_lifted`.
  - One changed statement in `_descriptor_axis_mismatch`: the women's refusal stands down when the lift says so. The lift reads the switch first; with the switch off it reads nothing else. Any fault in it is a refusal.
- `CLAUDE.md`: one sub-bullet after the INC-X10 entry.

## The table

Product knowledge: for each line, no bottle sold for men carries its name. Each entry can be vetoed one by one before the switch is set; a vetoed entry leaves by a data-only change.

| # | House | Line | Side |
|---|---|---|---|
| 1 | Lancome | La Vie Est Belle | women |
| 2 | Lancome | Idole | women |
| 3 | Lancome | Tresor | women |
| 4 | Yves Saint Laurent | Black Opium | women |
| 5 | Yves Saint Laurent | Mon Paris | women |
| 6 | Chanel | Coco Mademoiselle | women |
| 7 | Chanel | Chance | women |
| 8 | Chanel | Gabrielle | women |
| 9 | Dior | Miss Dior | women |
| 10 | Dior | J'adore (read as "adore") | women |
| 11 | Dior | J'adore (read as one word) | women |
| 12 | Dior | Poison | women |
| 13 | Carolina Herrera | Good Girl | women |
| 14 | Viktor & Rolf | Flowerbomb | women |
| 15 | Giorgio Armani | My Way | women |
| 16 | Paco Rabanne | Olympea | women |
| 17 | Paco Rabanne | Lady Million | women |
| 18 | Gucci | Flora | women |
| 19 | Gucci | Bloom | women |
| 20 | Marc Jacobs | Daisy | women |
| 21 | Ariana Grande | Cloud | women |
| 22 | Versace | Bright Crystal | women |
| 23 | Prada | Paradoxe | women |
| 24 | Givenchy | L'Interdit (read as "Interdit") | women |
| 25 | Jo Malone | English Pear | unisex |
| 26 | Jo Malone | Wood Sage | unisex |
| 27 | Maison Francis Kurkdjian | Baccarat Rouge | unisex |
| 28 | Tom Ford | Oud Wood | unisex |
| 29 | Tom Ford | Tobacco Vanille | unisex |
| 30 | Tom Ford | Lost Cherry | unisex |
| 31 | Lattafa | Khamrah | unisex |
| 32 | Guerlain | Musc Noble | unisex |
| 33 | Le Labo | Santal | unisex |
| 34 | Byredo | Gypsy Water | unisex |
| 35 | Creed | Silver Mountain Water | unisex |
| 36 | Givenchy | L'Interdit (read as one word) | women |

The list as first approved had a 37th line, whose name has two letters. The identity check never reads a two-letter word, so that entry let other listings of its house through for a women's search; it was taken out. The F2 guard above now refuses any such entry in code, and a test requires every entry to keep a word the identity check reads.

## Measured

On the stored listing titles of 17 Nov and the labelled pairs, with main's matcher (price_service.py is the same at 8dc7f4f3, 798835a1 and 97043196), with the switch off and on, in 12 mixes of the matcher's other switches:
- Switch off: the built code and main give the same verdict on 114,140 checks.
- Women's searches built from the stored titles: name groups that lose every listing 914 -> 874; refused titles 921 -> 878.
- Labelled pairs: right listings refused 344 -> 304 of 18,027. Wrong-labelled listings accepted 60 -> 64: the 4 new ones are also accepted by the same search without a side word, so their label is about something other than the side.
- Lines sold as a men's and a women's bottle (the 18 rows of the four twin tables, 204 stored and 360 invented checks): newly accepted 0, wrong side 0. Men's searches: 0 of 18,108 verdicts change.
- Cost per selection check: about 8 us with the switch off; on, about 54 us for a lifted pair (the guard reads the entry's words through the identity tokenizer) and about 15 us for a line in no entry.

## Tests

- `tests/test_inc_fem1_women_lines.py`, 237 tests:
  - 71 fail at main and pass now: the switch reader, `fold_words`, F1 and F2 standing the refusal down, the EXACT, strict-axis and cache-write paths, and the table's own rules. These rules are its shape, no line of the four twin tables, none of a list of 16 lines sold under one name to men and women, and a word the identity check reads in every entry.
  - 166 pins keep everything else as main has it. They cover every row with the switch off under 12 switch mixes against main's recorded verdicts, and a recorder showing that the switch off reads nothing else. They also cover twin lines whatever their switches, men's and side-free searches, other categories, a fault as a refusal, the backstop path and the descriptor memo key.
  - Each fix round added its failing rows first: 29 for the adversary's findings and 9 for its closing points.
- 22 changed versions of the lift (24 runs) each fail at least one test.
- A wider set of 157 test files ran in one process: the matcher's and the descriptor's tests, every test that reads `price_service.py` or `CLAUDE.md`, and the app-wide scanners. 13,514 passed. The same 10 tests fail as on main: line-ending checks of files this change does not touch, on the build machine only.
- The client suites that read repository files behave as on main. One suite's 4 tests fail on the build machine's package state, as before this change.

## Review

One adversary attacked the built change. On the first build it found one blocking defect (the two-letter entry above), one major one (the twin check missed a twin line named only in the brand field or with a short house spelling) and four minor ones. All were taken in a fix round, each with its own failing rows first. Its closing check on that round was SOUND, with four minor points; a last round takes them (the F2 guard, the table rule through the same helper, the text).

## Limits

- Coverage is the table's: 874 of the 914 name groups above still lose every listing for a women's search; most of the rest are lines of small houses that need product knowledge first.
- The twin lines keep refusing their side-less listings, and also their women's bottles titled "for Her", for a women's search. A twin line whose house is spelled short in both the search and the brand field escapes the twin check; then only a title stating women right after the line ("for Her", "Ladies") can be taken.
- A wrong entry would let that line's men's bottle through for a women's search; the titles cannot show it. Product knowledge, a check of the stored titles before each window and the owner's veto are the guard.
- F1 reads "for Her" by position: it takes 5 of the 10 stored "For Her" titles; the other 5 put the words elsewhere. F1 acts only when a word of the listing's brand field is in the search, so a right "for Her" listing keeps today's refusal when its brand field shares no word with the search (no brand field, a house written with "-" or "&" or run together, initials, another script, an apostrophe written another way).
- F2 reads the search's words: a search that names a flanker of a table line also takes that flanker's side-less listings. A men's flanker launched later without a side word would pass until the table is checked again. F2 does not act when the listing's brand field names the line itself.
- A women's line whose men's flanker shares its name gets no entry.
- A price accepted while the switch is on is written to the price cache and to the database's price history. After the switch is set to false those prices can still serve for up to 7 days.
- Fragrances only.

## Rollout

- The merge deploys the web service only: no job watches any changed file. Dark at the merge.
- The switch is set on web in its own window, with the owner at his phone. The proof uses few names, none with a cached empty result. The first proof is a line sold to men and women under one name, which must still show no men's listing. Then a table line typed with "for women" that showed no confirmed price.
- Rollback: the switch set to false. The prices accepted while it was on can serve for up to 7 days (above).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

