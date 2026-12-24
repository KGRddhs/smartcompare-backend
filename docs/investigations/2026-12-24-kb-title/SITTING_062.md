# Migration 062 (KB-TITLE): the owner's sitting

This page is public. It holds names, steps and expected values only: no host, no
address of any database, no key, no stored row and no count of the live store.

Files:
- migrations/062_kb_offers_shop_title.sql (the up file)
- migrations/rollback/062_kb_offers_shop_title.sql (the rollback)
- docs/investigations/2026-12-24-kb-title/APPLY_062_CHECK.sql (the read-only check)
- docs/investigations/2026-12-24-kb-title/SITTING_062.md (this page)
- docs/investigations/2026-12-24-kb-title/LOCAL_RUN_062.md (the run on a local server)

Marks: "SOURCED" means taken from a repository file or the local run; "UNVERIFIED (from
memory)" means PostgreSQL or editor behaviour that no repository file proves.

## Who does what

- The operator runs the check with its read-only tool and reads the answers.
- The owner applies the file, from the owner's own browser sign-in.
- The file needs migration 045 only. It may be applied before or after 056 to 060: the
  schema at the end is the same (SOURCED: LOCAL_RUN_062.md, step O07). Never between the
  snapshot and the AFTER check of 056: that check compares whole rows, and three new names
  change every one.
- No row is written, moved or deleted by this file: no snapshot is taken.
- An error of the database rolls the whole file back (SOURCED: one transaction, the file).

## Before the sitting (the operator)

- The pull request is merged.
- The run of LOCAL_RUN_062.md was made before the merge, every line PASS.
- The hour is outside 03:30 to 06:15 local time and no job that writes kb_* tables runs
  then. (SOURCED: the up file's header.)
- The web service writes prices too, at any hour, when ENABLE_KB_INGEST or
  ENABLE_OPERATOR_INGEST is on: the operator looks up in the record of the switches whether
  one of them is on, and writes it down before the sitting.
- ENABLE_KB_SHOP_TITLE is not set to "apply" on any service. Code that knows the name may
  not be merged yet; then there is nothing to read.
- The operator computes from main the sha256 of the up file, the rollback and the check
  file (LF line ends, one final newline) and compares them with LOCAL_RUN_062.md: the files
  that were run are the files that are applied.

## The steps

1. THE OPERATOR runs the check (BEFORE): K01 true; K02 columns 14; K03 false three times; K04
   false three times; K05 kind_c 10; K06 false twice; K07 true three times; K08 14; and every
   other answer as the check's header gives it for BEFORE. The number in K09 rows is above 0;
   it goes into the private notes, never into the record. Any other value, a missing line or
   an error: STOP.
2. OWNER STEP 1: sign in.
3. OWNER STEP 2: paste the up file. (A new SQL editor query; the up file from main, whole,
   from its raw view.)
4. OWNER STEP 3: send the editor text. (The operator compares its sha256, with CRLF read as
   LF and blank lines at the end as one newline. No match: clear, paste and send once more; a
   second time: STOP.)
5. OWNER STEP 4: click once into the text, so that no part of it stays selected, and Run once.
   The up file holds no statement that removes anything; that the editor asks for no
   confirmation is UNVERIFIED (from memory). If it asks, the owner
   confirms once.
6. OWNER STEP 5: send what the editor answered.
   A lock timeout (the words "canceling statement due to lock timeout": SOURCED, step G02 of
   the local run) may be retried once: the operator asks for OWNER STEP 4 once more. After
   any other error the owner runs nothing until step 7 is answered.
7. After every error, and when no answer came (a time-out of the page is no answer of the
   database), THE OPERATOR runs the check. K03 false three times: nothing was applied; a new
   Run only on the operator's word (a second run changes nothing: SOURCED, step U02). K03 true
   three times: the file was applied; go on with step 8. Anything else: nothing more is run.
   Never a sixth step.
8. THE OPERATOR runs the check (AFTER): K02 columns 17; K03 true three times; K04 true three
   times; K05 kind_c 13; K09 rows the number of step 1 and rows_with_a_text 0; every other
   answer as in step 1. A higher number of rows is right only when one of the two switches
   above is written down as on. Any other answer that differs: nothing more is run, and the
   undo only on a ruled rollback.
9. The operator writes the dated apply record APPLY_062_RECORD.md (names and results only, no
   number of rows).

## Undo

Only on a ruled rollback, while no job writes prices and with ENABLE_KB_SHOP_TITLE not on
"apply" on any service. When a function names one of the three columns by then (the import
function is meant to), its older form is put back first: a dropped column gives no warning,
and every call would stop.

THE OPERATOR runs the check just before it. Then the same five owner steps with
migrations/rollback/062_kb_offers_shop_title.sql.
- The editor may ask to confirm the DROP COLUMN statements; that it asks is UNVERIFIED
  (from memory). The owner confirms once, as part of the same step.
- A lock timeout may be retried once; after any other error, and when no answer came, step 7
  holds with the two answers the other way round.

Then THE OPERATOR runs the check again: K09 rows the number from just before the undo, and
every other answer as in step 1.

The rollback loses the texts. Once 062 is applied again, only prices that a shop still shows
are filled again. The texts of older prices and of pages that are gone are lost for good.

## What this sitting does not prove

- The length checks are proven only by LOCAL_RUN_062.md: no row is written at the sitting.
- The hosted server is 17.6 (SOURCED: the local-run page of migration 056); the local run
  was made on 18.1.
- That the web interface of the database sees the new columns at once: the file asks it to
  read the schema again. The change that writes the texts has to read one row's three columns
  first and to stay off when it is refused.
- The assert and the check look for the length checks by name, not by their limits, and for
  rights of anon and authenticated only, without the right MAINTAIN of version 17.
