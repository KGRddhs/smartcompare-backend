# Migrations 059 and 060 (outside product records): the owner's one sitting

This page is public. It holds names, steps and expected answers only: no address of any
database, no key, no stored row and no count of the store is written here. It speaks to
you, the owner of the project.

Nothing is applied by the merge. The pull requests only change files of the repository, and no
code calls the new function. You apply it; nobody else does. You apply each file once, by hand, in your own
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

## Every paste and every Run

This holds for every file of this sitting: those of 059, the checks and the rollbacks too.
- Before you press Run, send the operator the editor text. The operator compares its sha256
  with the one computed from main (line ends read as LF, white space at the very end read as
  one newline). If they differ, STOP: nothing was run; clear the query and paste again only
  when the operator says so. A second difference ends the sitting.
- Click once in the query, so that no text stays selected, and only then press Run once: an
  editor may run only the part that is selected.
- The editor may ask you to confirm a statement that it treats as destructive. The operator
  names those statements to you before the sitting: in the up file of 060 the one REVOKE, and
  the DELETE and UPDATE lines inside the function, which do not run at the apply; in the
  rollback of 060 the one DROP FUNCTION; those of 059 from its own files. If the editor names
  no other statement, confirm once, as part of the same step. If it names another one, STOP:
  confirm nothing.

## Who does what

- You paste and run every file, signed in as the project's owner. Nobody else applies a file.
- You sign in yourself. Nobody else types or sees your sign-in details.
- The operator reads your screen with you, compares what you pasted with the file on main,
  and writes the record afterwards.
- While you do it, nothing else may write: no job that writes kb_* tables runs. Never in the
  hours that SITTING_059.md names.

## Before the sitting (the operator)

- The pull requests are merged: the one of 059, and the two that 060's text comes from (the one
  that added it, and the later one that changed the function and this page). No merge applied
  anything.
- Every line of the Results of LOCAL_RUN_059.md and of LOCAL_RUN_060.md reads PASS (a line
  marked NOT RUN says why).
- The operator computes, from a main that holds all of them, the sha256 of the six files: the check, the up file and the
  rollback of 059, the check, the up file and the rollback of 060 (LF line ends, one final
  newline). They stay in the operator's private notes.
- The name and the reference of the production project stand in the operator's private notes,
  written down before the sitting and not copied from your screen.
- The operator reads again, by name only, the state of the switches whose code reads or writes
  kb_* tables (SITTING_056.md lists them), and decides the hour from them. The states stay in
  the private notes.

## The order of the migrations (the operator)

The order is 056, then 059, then 060. 058 comes after 056 and is not needed here.
- 056 must be applied before 059 and 060. The files of 059 and 060 do not test it, so the
  operator does: its record APPLY_056_RECORD.md stands on the main branch. If the record is
  missing, STOP: no sitting of 059 and 060 begins.
- K09 of APPLY_059_CHECK.sql counts the foreign keys into the kb_* tables. It reads 8 before
  and after 059 where 056 is not applied, and 14 before and after 059 where it is. Neither
  number is a fault. If the number moves between the two runs of the check, STOP.
- An 8 at the first run says that 056 is not applied, whatever the record says. Such a database
  gets no sitting of 059 and 060: nothing is applied, and 056 comes first, at a sitting of its
  own.
- 058 refuses to apply without 056. 059 and 060 do not use it: it may be applied or not, and
  it is not applied at this sitting. Its own check, APPLY_058_CHECK.sql, shows which: K03
  present true when it is applied, false when it is not.
- 059 must be applied before 060. It is applied when APPLY_059_CHECK.sql reads K03 present
  true five times. The check of 060 sees two of its tables (C02) and its functions (C06), and
  the up file of 060 refuses without it.
- 060 is applied when APPLY_060_CHECK.sql reads C03 count 1 and the other AFTER answers of
  Part B.

## The right project, before anything is pasted

The operator names the production project to you in the chat: its name and its reference, from
the private notes. Sign in to the dashboard, open that project, and read its name and its
reference back to the operator from your screen, as the dashboard shows them.
- If what you read differs from what the operator named, STOP: nothing is run, neither 059 nor
  060, until the right project is open and has been named and read back in the same way.
- If both are the same, open every query of this sitting in this project and in no other.

No check of this sitting can show a wrong project: another database with the same tables gives
the same answers. The name and the reference are written on no public page.

## Part A: 059 first

The operator names the project in the chat and you read it back, as the part above says. If what
you read differs, STOP: neither 059 nor 060 is applied.

056 must be applied first. The first run of APPLY_059_CHECK.sql shows it: K09 count 14 says that
056 is applied, and you go on. K09 count 8 says that it is not: nothing is wrong with the
database, but this sitting ends here and nothing is applied. After the apply of 059 K09 reads the
same number as before it. If it moved, STOP.

The operator tells you that the hour is right, that no job writes and that the sha256 values
are ready. Nothing is pasted before that.

1. If 059 is not applied yet: go through SITTING_059.md, its steps 1 to 7, with
   docs/investigations/2026-12-18-import-1/APPLY_059_CHECK.sql before and after the apply.
   Every line reads as that page and the check's header say, K09 as said above. Any other value: STOP, and
   060 is not applied at this sitting.
2. Step 8 of that page says that nothing is left to run. At this sitting, go on with Part B
   instead of closing the editor.
3. If 059 was applied on an earlier day: paste the whole of APPLY_059_CHECK.sql into a new,
   empty query. Before you press Run, send the operator the editor text: the operator
   compares its sha256 with the one computed from main. If they differ, STOP: nothing was run.
   Else click once in the query, so that no text stays selected, and press Run once.
   It must read the answers its header gives for AFTER, K09 as said above. Any other value: STOP.
4. In both cases, no import job runs before Part B is done.

After a STOP that follows the apply of 059, K03 of APPLY_059_CHECK.sql says what stands. K03
present true five times: 059 stands whole, its tables are empty and no code uses them. It may stay
so: 060 is not applied at this sitting, no import job runs, and the operator puts the part "Undo"
of SITTING_059.md to you; you decide. K03 present false five times: nothing of 059 stands. The
operator writes the record of 059 in both cases.

## Part B: 060

The operator names the project in the chat again and you read it back. If what you read differs,
STOP: nothing of 060 is run.

The operator tells you again that the hour is right and that no job writes. Nothing of 060 is
pasted before that.

1. OWNER STEP 1: the check, BEFORE. Open a new, empty query. Paste the whole of
   docs/investigations/2026-12-22-import-1-write/APPLY_060_CHECK.sql.
   Before you press Run, send the operator the editor text: the operator
   compares its sha256 with the one computed from main. If they differ, STOP: nothing was run.
   Else click once in the query, so that no text stays selected, and press Run once. You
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
4. OWNER STEP 4: with no text selected in the query, press Run once. What you must see: no
   line that starts with ERROR. The file
   returns no rows; the check of the next step decides whether it was applied. The whole file
   is one transaction: an error anywhere means nothing at all was applied. Send the operator
   what the editor answered, word for word.
5. OWNER STEP 5: the check, AFTER. Open a new, empty query, paste
   docs/investigations/2026-12-22-import-1-write/APPLY_060_CHECK.sql again (a fresh copy from
   main). Before you press Run, send the operator the editor text: the operator
   compares its sha256 with the one computed from main. If they differ, STOP: nothing was run.
   Else click once in the query, so that no text stays selected, and press Run once.
   The operator reads it with you:
   - C01 version_at_least_150000 true
   - C02 present true four times
   - C03 count 1, arguments p_holder text, p_rows jsonb, security_definer false, volatile true,
     search_path_set true, row_security_off true, body_names_execute false, body_unqualified 0,
     body_sha256 /QqwkmJpZaCs8bZWwdQpxlVudN63zPf1r4lPrptRbWM=
     (the function's text is the one of the main branch, letter for letter)
   - C04 one grantee row, service_role with the privilege EXECUTE, and other_grantees 0
   - C05 the same six values as before the apply
   - C06 count 6

   Any other value: STOP. If C03 reads count 1, the function stands: no import job runs, and
   the operator puts the part Undo to you; you decide. If C03 reads count 0, the function is
   not there: the operator leads you through the lines on an unknown outcome, next.

If the outcome of the run is unknown (the page closed, the network fell): paste the check
again in a new query, and compare and run it as in OWNER STEP 1.
- C03 reads 1: the one transaction committed whole. Go on with OWNER STEP 5.
- C03 reads 0: the run may still be working. Wait one minute and paste the check once more.
  If C03 now reads 1, go on with OWNER STEP 5. If it still reads 0, nothing was applied: on
  the operator's word, OWNER STEPS 2 to 5 again (a fresh paste, compared again).
- C03 reads any other count, or the check gives an ERROR line: STOP.

The check decides, never a second run on your own: over a present function the guard refuses
and changes nothing.

After a STOP anywhere in Part B, 059 stays as Part A left it. When its own check read right,
it may stand alone until a new sitting. No import job runs before 060 is applied.

When the last check reads as above, close the query tabs. Nothing is left to run, and nobody
calls the function until the import job uses it.

The records: the operator writes the dated record APPLY_060_RECORD.md, and
APPLY_059_RECORD.md too when 059 was applied at this sitting, even if Part B ended in a STOP.
They hold names and results only: no address, no project name, no key, no sha256, no row and
no count of the store.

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

A second lock timeout, or any other ERROR line, ends the sitting.

## Undo

Only when you have decided to roll back, and only in this order:

Before step 1 the operator tells you again that the hour is right and that no job writes. Then
the operator names the project in the chat again and you read it back, as the part "The right
project, before anything is pasted" says. If what you read differs, STOP: nothing of the undo
is run.

Then the check, before anything is dropped. Paste the whole of APPLY_060_CHECK.sql into a new,
empty query. Before you press Run, send the operator the editor text: the operator
compares its sha256 with the one computed from main. If they differ, STOP: nothing was run.
Else click once in the query, so that no text stays selected, and press Run once.
C03 count 1 says that the function stands: go on with step 1. If C03 reads 0, there is nothing to
drop: go to step 4, and only if 059 is to go too. If C03 reads any other count, or an ERROR line
comes, STOP.

1. The import service is off and stays off, but for the one take-down run that the undo of 059
   names. Without the function the import cannot write a record. A call that is already
   running ends by itself.
2. Open a new, empty query and paste the whole of
   migrations/rollback/060_import1_write_records.sql, from its first line
   "-- Rollback of migration 060 (IMPORT-1 WRITE)." to its last line "COMMIT;". Do not run it
   yet: send the operator the editor text. The operator compares its sha256 with the one
   computed from main. If they differ, STOP: nothing of the undo is run; clear the query and
   paste again only when the operator says so. If they are the same, press Run once, with no
   text selected in the query. It drops the one
   function and touches no row. The staged records and the offer rows that the function wrote
   stay.
   An ERROR line: nothing was dropped. If the line is "canceling statement due to lock timeout",
   press Run once more, on the operator's word and one time only. If that line comes again, STOP.
   If it is any other ERROR line, STOP at once. Outcome unknown (the page closed, the network
   fell): the check of step 3 decides.
3. Paste the whole of the check APPLY_060_CHECK.sql into a new, empty query. Before you press Run, send the operator the editor text: the operator
   compares its sha256 with the one computed from main. If they differ, STOP: nothing was run.
   Else click once in the query, so that no text stays selected, and press Run once.
   You must see C03 count 0, and C04 with other_grantees 0 and no
   other row. Any other value: STOP.
4. Only then, and only if 059 is to go too: the undo of 059, as the part "Undo" of
   SITTING_059.md says. In the other order the function of 060 would be left standing without
   its tables: every call of it would stop with an error, and the rollback of 060 still
   removes it. Both go before any rollback of 045, which drops the offers table that the
   function writes to.

After an undo of 060 alone, 060 may be applied again at a new sitting: from the part "Before
the sitting" on, with step 3 of Part A, then Part B.

## What this sitting does not prove

- What the function does when it is called. The check reads its name, its settings, its rights
  and whether its text is the right one. Its behaviour is shown by LOCAL_RUN_060.md alone (a throwaway local PostgreSQL,
  invented rows), on the version that page names; production runs PostgreSQL 17.
- What the function does on PostgreSQL 17. That run was on 18.1, and neither the apply nor the check
  calls the function. So it was never called on PostgreSQL 17 before the first import write, unless
  a trial run on 17 comes first.
- That every time reads as the caller means it. The caller sends every time with Z or a numeric
  offset, because a time that ends in zone letters can read as another moment on PostgreSQL 17 than
  on 18. The function does not test it.
- What the two trial readings of production showed. Both checks were run there, read only, on
  PostgreSQL 17.6 before 059 was applied, and gave no error. They do not show: the parts of the
  checks that read the new tables (there was no such table yet); the tests of the functions'
  bodies (there was no such function yet); whether the apply itself succeeds; and what K16 of
  APPLY_059_CHECK.sql reads for another role than the one of that connection. The role that you
  use at the sitting needs its own run of the check.
- That a record sent as accepted was accepted. The function tests the words the caller sends
  and trusts them.
- What a call does with an empty amount. The function refuses that one element and writes
  nothing of it; the others of the call stand. Nothing at this sitting shows it.
- The last moment of a call. The function tests the import lease when a call starts and again
  when it ends. A lease that expires and is taken by another run between that second test and
  the commit is not seen: the rows of that call stand. The next call waits for that commit and
  then sees them, because only one call works at a time.
- A call that stays open. A call keeps its lock until its transaction commits or is undone.
  While that transaction stays open, every later call that holds the lease waits behind it, and
  the function sets no limit to that wait. A call whose lease ran out while it waited is
  undone whole.
- Another writer that comes later. An offer row of our own readers that commits after the
  function's last look at the offers of that size and shop stands beside the import's row. A
  later call does not always end that. The function takes the import's row out only when a call
  brings a newer accepted record of the same size and shop, sent as the newest of its file, and
  only while the row still carries the import's time stamp and evidence word. That call then
  adds no offer of its own, because the reader's row stands; it never deletes the reader's row.
  Otherwise the import's row stands until the next run of the import job: 059's header has that
  job take its own rows down where a row of our own readers stands. The job is a later change.
- That an offer's time stamp is right. The function makes two time tests against the record: the
  stamp is not later than the time the record was observed, and the offer's own capture time is
  exactly that observed time. An element that fails one of the two is refused with a word of its
  own, refused_stamp or refused_capture. The stamp must also be a real time and at most one hour
  ahead of the server's clock. It is not compared with the stamps of the offers that stand. A stamp that
  is far too old passes, and it becomes the first and the last seen time of the offer. The
  two time tests compare times inside one element, so times that are all wrong in the same way pass.
- That an older price never comes back. After a newer record that wrote no offer, an older
  record of the same size and shop that is sent later can still get its offer. The same holds
  after a newer record whose offer is gone, once its staged row is gone too: the prune of 059
  deletes a staged row that names no standing offer about two days after it was stored, as the
  import job is planned, and from then on nothing remembers the newer record. So files are
  applied oldest first, and an older file of a shop goes in after a newer one only when the
  operator has read a trial run of it that writes nothing.
- One of our own readers that is late. While an offer of the import stands, a reader of ours
  that fetched the same offer before the import's time stamp and writes after it gets the
  server's check error (kb_offers_seen_order) on that one update. Keeping the import away
  from shops that our own readers read is the import judge's task; the function does not test
  it.
