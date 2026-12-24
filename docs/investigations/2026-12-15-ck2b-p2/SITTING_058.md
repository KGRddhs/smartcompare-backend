# Migration 058 (CK2b-P2 store key): the owner's sitting

This page is public. It holds names, steps and expected values only: no host, no
address of any database, no key, no stored row and no count of the live store.

Files:
- migrations/058_ck2b_store_key.sql (the up file)
- migrations/rollback/058_ck2b_store_key.sql (the rollback)
- docs/investigations/2026-12-15-ck2b-p2/APPLY_058_CHECK.sql (the read-only check)
- docs/investigations/2026-12-15-ck2b-p2/SITTING_058.md (this page)
- docs/investigations/2026-12-15-ck2b-p2/LOCAL_RUN_058.md (the run on a local server)

Marks: "SOURCED" means taken from a repository file or a ruling; "UNVERIFIED (from
memory)" means PostgreSQL or editor behaviour that no repository file proves.

## Who does what

- The relay runs the check with its read-only tool and reads the answers.
- The owner applies the file in his own browser sign-in.
- The apply comes after migration 056's sitting.
- No row is written, moved or deleted by this file: no snapshot is taken.
- The file refuses to commit when anon or authenticated holds a privilege on the
  table: its assert tests both roles, and an error rolls the whole file back
  (SOURCED: the file).

## Before the sitting (the relay)

- The pull request is merged.
- Migration 056's sitting is done and its record APPLY_056_RECORD.md is on main.
- The run of LOCAL_RUN_058.md on PostgreSQL 15 or later was made before the merge, every line PASS.
  (A line it marks NOT RUN, on a database that already held the objects, is named in its Results.)
- The hour is outside 03:30 to 06:15 local time and no job that writes kb_* tables runs then.
  (SOURCED: the up file's header and the 056 sitting page.)
- The relay reads by name the switches whose code writes kb_* tables, as the 056
  sitting page lists them, re-read at that time.
- Nothing reads kb_product_keys yet, and only the hand-run key backfill writes it
  (scripts/kb_key_backfill.py, off by default): it is not run before the sitting is
  over (SOURCED: the repository).
- The relay names to the owner before the sitting the one statement the editor may
  treat as destructive: the REVOKE (for the undo, the DROP TABLE).
- The relay computes from main the sha256 of the up file and of the check file (LF line
  ends, one final newline) and keeps them in its private notes (never on this page).

## The steps

1. THE RELAY runs the check (BEFORE): K01 true, K02 true, K03 present false, K09 14.
   Any other value: STOP.
2. OWNER STEP 1: sign in.
3. OWNER STEP 2: paste the up file. (A new SQL editor query; the up file from main,
   whole.)
4. OWNER STEP 3: send the editor text. (The relay compares its sha256.)
5. OWNER STEP 4: Run once.
   If the editor asks to confirm a statement it treats as destructive (the one REVOKE; that it asks is UNVERIFIED (from memory)), he confirms once, as part of this same step.
6. OWNER STEP 5: send what the editor answered.
   An error means nothing is applied (one transaction: SOURCED, the file); the relay decides.
   A lock timeout may be retried once: the relay asks in chat for OWNER STEP 4 once more; any other error ends the sitting.
7. If the outcome is unknown, THE RELAY runs the check; if K03 present is false, OWNER
   STEP 4 once more on the relay's word (the file gives the same end state: SOURCED, its
   header and LOCAL_RUN_058 step U02); never a sixth step.
8. THE RELAY runs the check (AFTER): K03 present true, row_security true, policies 0,
   rows 0; K04 anon_holds_any false and authenticated_holds_any false; K05 holds_select,
   holds_insert, holds_update and holds_delete true, then holds_truncate,
   holds_references and holds_trigger false; K06 kind_p 1, kind_c 8, kind_f 0, kind_u 0
   and the four named constraints present true; K07 true twice; K08 true; K09 14.
9. The relay writes the dated apply record APPLY_058_RECORD.md (names and results only).

## Undo

Only on a ruled rollback: the same five owner steps with
migrations/rollback/058_ck2b_store_key.sql, with the same two lines:
- If the editor asks to confirm a statement it treats as destructive (the one DROP
  TABLE; that it asks is UNVERIFIED (from memory)), he confirms once, as part of the
  same step.
- An error means nothing is applied (one transaction: SOURCED, the file); a lock
  timeout may be retried once; any other error ends the sitting.

Then the relay runs the check: K03 present false, K09 14.

Run it BEFORE any rollback of 045 (the trigger needs the 045 function, which the rollback keeps).

Until the first backfill run that applies, the table holds no row; later it holds
derived rows only (rebuilt by re-applying 058 and re-running the backfill).

## What this sitting does not prove

- The checks and the primary key are proven only by LOCAL_RUN_058.md: no row is written
  at the sitting.
- The hosted server's version differs from the local run's (the 056 local-run page
  records 17.6 for production: SOURCED).
- The key's meaning. It stands in app/services/kb_store_key.py (key version k3).
