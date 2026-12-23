# Migrations 059 and 060 (outside product records): the owner's one sitting

This page is public. It holds names, steps and expected answers only: no address of any
database, no key, no stored row and no count of the store is written here. It speaks to
you, the owner of the project.

Nothing is applied by the merge. The pull request only adds files, and no code calls the new
function. You apply it; nobody else does. You apply each file once, by hand, in your own
browser sign-in. This page leads both files at one sitting: 059 first, then 060.

What 060 is: one function that writes a staged record of 059 together with its offer rows,
so that both stand or neither does. It makes no table, no column and no index, and it
writes no row when it is applied.

060 supersedes the write order named in 059's header. That header commits the staged row
before the offer insert, because it speaks of two requests. The function of 060 does both in
one transaction and inserts the offer rows first.

Files you paste (each whole, from the main branch, never typed by hand):
- those of 059, as SITTING_059.md names them
- docs/investigations/2026-12-22-import-1-write/APPLY_060_CHECK.sql (the check of 060: read only)
- migrations/060_import1_write_records.sql (the up file of 060)
- migrations/rollback/060_import1_write_records.sql (the rollback of 060, only for the undo below)

How you take a file: open it on the main branch of the repository, open its plain-text
(raw) view, select all, and copy. Paste it into a new, empty query of the SQL editor.

STOP on this page always means: change nothing, run nothing else, and tell the operator the
line you saw, word for word.

## Who does what

- You paste and run every file, signed in as the project's owner. Nobody else applies a file.
- The operator reads your screen with you, compares what you pasted with the file on main,
  and writes the record afterwards.
- While you do it, nothing else may write: no job that writes kb_* tables runs. Never in the
  hours that SITTING_059.md names.

## Before the sitting (the operator)

- Both pull requests are merged; neither merge applied anything.
- Every line of the Results of LOCAL_RUN_059.md and of LOCAL_RUN_060.md reads PASS (a line
  marked NOT RUN says why).
- The operator computes from main the sha256 of the four files: the up file and the rollback
  of 059, the up file and the rollback of 060 (LF line ends, one final newline). They stay in
  the operator's private notes.

## Part A: 059 first

The operator tells you that the hour is right, that no job writes and that the sha256 values
are ready. Nothing is pasted before that.

1. If 059 is not applied yet: go through SITTING_059.md, its steps 1 to 7, with
   docs/investigations/2026-12-18-import-1/APPLY_059_CHECK.sql before and after the apply.
   Every line reads as that page and the check's header say. Any other value: STOP, and
   060 is not applied at this sitting.
2. Step 8 of that page says that nothing is left to run. At this sitting, go on with Part B
   instead of closing the editor.
3. If 059 was applied on an earlier day: paste APPLY_059_CHECK.sql once and press Run once.
   It must read the answers its header gives for AFTER. Any other value: STOP.
4. In both cases, no import job runs before Part B is done.

## Part B: 060

1. OWNER STEP 1: the check, BEFORE. Open a new, empty query. Paste the whole of
   docs/investigations/2026-12-22-import-1-write/APPLY_060_CHECK.sql and press Run once. You
   must see a grid of four columns (section, object, fact, value) and no line that starts
   with ERROR. The operator reads it with you:
   - C01 version_at_least_150000 true
   - C02 present true four times (kb_offers, kb_import_records, kb_import_lease,
     kb_offers_observation)
   - C03 count 0, and no other C03 row
   - C04 other_grantees 0, and no other C04 row
   - C05 bypassrls true, offers_rights 3, records_select true, lease_select true,
     insert_columns 29, update_columns 2
   - C06 count 6

   Any other value: STOP, and apply nothing.
2. OWNER STEP 2: open a new, empty query. Paste the whole of
   migrations/060_import1_write_records.sql (the file of the main branch, all of it, from its
   first line, which starts "-- Migration 060", to its last line "COMMIT;"). Do not run it yet.
3. OWNER STEP 3: send the operator the editor text. The operator compares its sha256 with the
   one computed from main. If they differ, STOP: nothing was run; clear the query and paste
   again only when the operator says so.
4. OWNER STEP 4: press Run once. What you must see: no line that starts with ERROR. The file
   returns no rows; the check of the next step decides whether it was applied. The whole file
   is one transaction: an error anywhere means nothing at all was applied. Send the operator
   what the editor answered, word for word.
5. OWNER STEP 5: the check, AFTER. Open a new, empty query, paste
   docs/investigations/2026-12-22-import-1-write/APPLY_060_CHECK.sql again (a fresh copy from
   main) and press Run once. The operator reads it with you:
   - C01 version_at_least_150000 true
   - C02 present true four times
   - C03 count 1, arguments p_holder text, p_rows jsonb, security_definer false, volatile true,
     search_path_set true, row_security_off true, body_names_execute false, body_unqualified 0,
     body_sha256 4XE/k8uyPSSnlazJWIjA+t6c5xPb+v4L55QAt6O3aKw=
     (the function's text is the one of the main branch, letter for letter)
   - C04 one grantee row, service_role with the privilege EXECUTE, and other_grantees 0
   - C05 the same six values as before the apply
   - C06 count 6

   Any other value: STOP.

If the outcome of the run is unknown (the page closed, the network fell): paste the check
again in a new query and press Run once.
- C03 reads 1: the one transaction committed whole. Go on with OWNER STEP 5.
- C03 reads 0: the run may still be working. Wait one minute and paste the check once more.
  If C03 now reads 1, go on with OWNER STEP 5. If it still reads 0, nothing was applied: on
  the operator's word, OWNER STEPS 2 to 5 again (a fresh paste, compared again).

The check decides, never a second run on your own: over a present function the guard refuses
and changes nothing.

When the last check reads as above, close the query tabs. Nothing is left to run. The operator
writes the dated record APPLY_060_RECORD.md (no address, no key, no row).

## What a refusal looks like, and what you do then

Any line that starts with ERROR after you pressed Run on the up file is a refusal, and nothing
was applied. Then you STOP: change nothing, run nothing else, do not edit the file, and tell
the operator the line, word for word. The lines the file itself can give (a part in angle
brackets is filled in by the server):
- 060 guard: PostgreSQL 15 or later is needed
- 060 guard: public.kb_offers, public.kb_import_records or public.kb_import_lease is missing (045, then 059 first)
- 060 guard: the constraint kb_offers_observation is missing
- 060 guard: service_role does not bypass row security (every call would stop)
- 060 guard: already present: import1_write_records (060 is applied once; read the check file)
- 060 assert: <count> functions named import1_write_records, not 1
- 060 assert: the security, volatility, settings, grant or body of import1_write_records differs
- 060 assert: a role other than the owner and service_role holds EXECUTE: <names>

The server can add one line of its own:
- canceling statement due to lock timeout (something held a lock for five seconds: nothing was
  applied, and the operator may ask you to run the file once more; never on your own)

## Undo

Only when you have decided to roll back, and only in this order:

1. The import service is off and stays off, but for the one take-down run that the undo of 059
   names. Without the function the import cannot write a record. A call that is already
   running ends by itself.
2. Open a new, empty query and paste the whole of
   migrations/rollback/060_import1_write_records.sql, from its first line
   "-- Rollback of migration 060 (IMPORT-1 WRITE)." to its last line "COMMIT;". The operator
   compares its sha256 with the one computed from main. Then press Run once. It drops the one
   function and touches no row. The staged records and the offer rows that the function wrote
   stay.
   An ERROR line: nothing was dropped, STOP. Outcome unknown (the page closed, the network
   fell): the check of step 3 decides.
3. Paste the check APPLY_060_CHECK.sql: C03 count 0, and C04 with other_grantees 0 and no
   other row. Any other value: STOP.
4. Only then, and only if 059 is to go too: the undo of 059, as the part "Undo" of
   SITTING_059.md says. In the other order the function of 060 would be left standing without
   its tables: every call of it would stop with an error, and the rollback of 060 still
   removes it.

After an undo of 060 alone, 060 may be applied again at a new sitting, by Part B.

## What this sitting does not prove

- What the function does when it is called. The check reads its name, its settings, its rights
  and whether its text is the right one. Its behaviour is shown by LOCAL_RUN_060.md alone (a throwaway local PostgreSQL,
  invented rows), on the version that page names; production runs PostgreSQL 17.
- That a record sent as accepted was accepted. The function tests the words the caller sends
  and trusts them.
- What a call does with an empty amount. The function refuses that one element and writes
  nothing of it; the others of the call stand. Nothing at this sitting shows it.
- The last moment of a call. The function tests the import lease when a call starts and again
  when it ends. A lease that expires and is taken by another run between that second test and
  the commit is not seen: the rows of that call stand. The next call waits for that commit and
  then sees them, because only one call works at a time.
- Another writer that comes later. An offer row of our own readers that lands after the
  function's last look at the offers stands beside the import's row until the next import.
- That an older price never comes back. After a newer record that wrote no offer, an older
  record of the same size and shop that is sent later can still get its offer.
- One of our own readers that is late. While an offer of the import stands, a reader of ours
  that fetched the same offer before the import's time stamp and writes after it gets the
  server's check error (kb_offers_seen_order) on that one update. Keeping the import away
  from shops that our own readers read is the import judge's task; the function does not test
  it.
