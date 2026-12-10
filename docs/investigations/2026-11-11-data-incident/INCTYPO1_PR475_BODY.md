## INC-TYPO1: a product name typed one letter off is corrected to the one stored product it names (dark)

A user who types a stored product's name one letter off (one insertion, deletion, substitution or swap of a letter) today gets the misspelled name searched and often "No confirmed price yet". With the new switch on, the explicit-pair compare corrects that one word to the one stored product's word before the INC-R1 resolver hook, so the Step-1 dicts, the live search and the stored-price step all see the stored spelling.

### The switch
- `ENABLE_TYPO_CORRECTION`, web only, default OFF, read per call (the house idiom: true, 1, yes, on).
- Switch off: the hook's first statement is false and nothing else runs: no memo task, no read, no log line. The module's import submits nothing either.
- Rollback: unset the switch. Nothing is cached by this step, so no cache needs clearing.

### The rule (version 3)
It runs once per side, on the sanitised Step-1 name. Any failed step leaves the side exactly as typed.
1. Exactly one unknown typed word, Latin script, 6 or more letters, no digit. It stands once, as a plain word: a word glued to another letter, typed twice, or in a side that holds `|`, a closing double angle quote or `::` is left alone.
2. That word is one letter step from exactly ONE stored word. Every stored word one step away counts, of any length or form.
3. The stored word names products of one house group. Houses are LISTED houses only: the app's three house lists and the price service's alias groups. A typed house that is only an alias member does not skip the one-house-group check.
4. Evidence: the text names a typed listed house, or a typed concentration AND size that the product states. A typed concentration or size must agree with the product.
5. It never edits a house, a digit, a size or a concentration.
6. A stored row with a mis-decoded letter, an HTML entity or a backslash escape is never a target. Stored brands and names are read with those three separators as spaces, so every stored word stays known.
7. The display word is written in the typed word's case pattern. Nothing else in the text changes.

### The names memo (per process): it corrects only when CONFIRMED CURRENT
- A full refresh first reads the products MARKER: the table's row count and its newest change time, in one request, with no names. It then makes two paged reads (500 rows a page, at most 200 pages a table) of the stored-price step's own product and variant tables, named by its constants, through the service-role client.
- Everything runs on the module's own one-thread executor, one job at a time, and the same worker builds the index.
- Within 15 minutes of its last confirmation, the memo is used.
- After that, ONE marker read runs on that worker. The compare awaits it on the event loop for at most 400 ms and never cancels it, so the loop stays free.
  - Unchanged in time: the memo is confirmed and used.
  - Changed, failed or late: no correction for that compare, and the full refresh runs at once.
- While a job runs, a compare gets no correction and does not wait.
- A memo built more than 26 hours ago is never used. An equal snapshot of the rows renews the memo without a rebuild.
- With the switch on, the first load is submitted at import.
- The database side of the marker read, measured through the database tool over 6,297 products: 114 ms cold, 1.9 ms warm.
- One INFO line per compare with the switch on. It holds the outcomes, the stored word, the memo's size and age, the time taken, and the marker's word and milliseconds. It never holds the typed text.

### Files
- `app/services/typo_correction.py` (new).
- `app/services/structured_comparison_service.py`: one import and two awaited hook statements, at the sync entry and at its stream twin, after the Step-1 dicts and before the INC-R1 hook.
- `CLAUDE.md`: one block before "## Tests".
- `tests/test_inc_typo1_rule.py` and `tests/test_inc_typo1_seam.py` (new).
- No migration, no data file, no client change.

### Measured (the stored names, counts only)
The measurement used one-letter misspellings of every Latin-script stored identity (2,343), 1,607,367 evaluations per typed form, version 3 against version 1:

| typed form | corrected | left alone | wrong |
|---|---|---|---|
| name only | 10,377 (v1 243,426) | 1,596,990 | 0 (v1 33) |
| name, concentration and size | 413,535 (v1 685,537) | 1,193,832 | 0 (v1 69) |
| house, name, concentration and size | 516,185 (v1 1,102,973) | 1,091,182 | 0 (v1 28) |
| house and name | 226,818 | 1,380,549 | 0 |

- Invented near-names: 193 rows of 25 kinds over an invented catalogue. 88 corrected right, 105 left alone, 0 wrong.
- The reported misspellings that started this unit are corrected under version 3 (private record).

### Tests
- RED `9dc2ce74`: 317 failing rows, every one an AssertionError (the module absent, the source rows), and 9 pins passing on main 2a956d5e.
- GREEN `c820a207`: 326 passed (both unit files), 19 s. Ruff clean on the changed files.
- Mutants: 12 of 12 caught. Each was applied alone to the committed module and failed every row listed for it; the module bytes were restored and sha-checked after each.
- Comm set, ONE process in alphabetical order, 141 files: the readers of the comparison service's source, the getenv recorders, the app-wide source scanners, the readers of CLAUDE.md, the stored-price step's files and the kb schema pin. Result: 10,587 passed, 10 skipped, 35 xfailed, 16 failed. The same 16 fail without this change on the lane's machine (local checks of file bytes, fixtures and line ends), so none is caused by it.
- Client fences that read repository files by path: 51 suites, 50 passed. The one failing suite (4 tests on the client's lock and module state) fails the same way without this change.
- FIX1, after the adversary (RED2 rows first): RED2 `2b232128` failed 43 rows on the GREEN code, every one an AssertionError; FIX1 `522ef44b` passed 359. Mutants 12 of 12. The comm set (141 files, one process) gave 10,620 passed; its 16 failures are the same 16, and they fail alone on main 2a956d5e. Fences 50 of 51, the same old suite.
- FIX2, after the re-check (RED3 rows first): RED3 `bc9cde67` failed 23 rows on the FIX1 code, every one an AssertionError; FIX2 `c920ee4a` passed 386. Mutants 12 of 12. The app-wide scanners, the readers of CLAUDE.md and the kb schema pin (81 files, one process) gave 6,330 passed; their 10 failures are among the same old ones and fail alone on main 2a956d5e.
- Rebased onto main 1d04fb41 (a data and test change outside this area): the unit files are byte-equal and pass, 386 of 386.

### Adversary
One adversary (Opus 5.5) attacked the change by building wrong corrections on invented rows, in three passes.
- On GREEN: BLOCKING. It found two rule defects that the measurement could not show, both latent or rare on the store:
  - A stored name holding a separator before its words lost those words in the shared name fold, so that product typed exactly was corrected to another house's product.
  - A typed word glued to a letter the fold keeps was corrected on its Latin part only.
  - Also, an alias-only house word skipped the one-house check, and a product stored after the memo was built could be corrected away. That second finding made the memo confirmation above.
- On FIX1: BLOCKING on one leftover. The fold NFKD-folds before it cuts, so fullwidth and compatibility separators cut too. It also raised four minors:
  - the waiter waited for the whole refresh;
  - there was no back-off after a failed refresh;
  - the marker missed size changes;
  - a decomposed accent after the word moved onto the corrected letter.
- On FIX2: SOUND.
  - Every Unicode character was checked against the fold's own steps: the module replaces exactly the 8 characters the fold can cut at.
  - 147,575 random strings over awkward characters, every rule row, the waiter and job race, cancellation, the switch-off path and the public text all held.

### Rollout
- Merging deploys WEB ONLY: railway.json (web) has no watch patterns. The nine job services watch only their own scripts and modules, and none matches the area.
- The change ships DARK (the switch unset). The switch goes on only in a window, on the owner's word at his phone.

### Limits (stated)
- A name typed alone, with no listed house and no concentration and size, is corrected only when the name itself holds a listed house.
- A typed brand that is not a listed house is no evidence.
- A real product the store lacks, one letter from a stored product, is corrected when the typed facts agree. The 9 Dec measurement found 1 to 3 of 2,343 identities, all to the same house; the rule itself does not forbid another house.
- Not corrected:
  - two or more unknown words;
  - a word under 6 letters;
  - a digit or a house word;
  - Arabic script.
- Not covered: the single-text route, the camera route, Arabic script.
- Several near names: nothing is guessed.
- A product stored within 15 minutes of the memo's last confirmation is unknown until the next confirmation: until then it is a product the store lacks (above). A compare before the first load ends corrects nothing.
- The change time is the start time of the writing transaction. Rows updated inside a long transaction that began before a marker read can therefore keep the newest time unchanged; inserts and deletes still change the count.
- While the products table keeps changing (a long write), each confirmation finds a change and corrections pause until a refresh completes.
- No back-off after a failed refresh: during an outage each compare that finds no job running starts one marker read, which it waits on for at most 400 ms.
- One product stored under two spellings: a misspelling may land on the other spelling.
- No "showing results for" line.
- A misspelling whose target word is shared with a marked row is not corrected.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

