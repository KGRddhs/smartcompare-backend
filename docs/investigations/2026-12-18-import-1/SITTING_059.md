# Migration 059 (outside product records, the staging store): the owner's sitting

This page is public. It holds names, steps and expected answers only: no address of any
database, no key, no stored row and no count of the store is written here. It speaks to
you, the owner of the project.

Nothing is applied by the merge. The pull request only adds files, and no code reads or
writes the new tables. You apply it; nobody else does. You apply it once, by hand, at this
one sitting, in your own browser sign-in.

Files you paste (each whole, from the main branch, never typed by hand):
- docs/investigations/2026-12-18-import-1/APPLY_059_CHECK.sql (the check: read only)
- migrations/059_import1_staging.sql (the up file)
- migrations/rollback/059_import1_staging.sql (the rollback, only for the undo below)

LOCAL_RUN_059.md (the run on a throwaway local PostgreSQL that comes first) is read by the
operator before the sitting; it is never pasted.

How you take a file: open it on the main branch of the repository, open its plain-text
(raw) view, select all, and copy. Paste it into a new, empty query of the SQL editor.

## Who does what

- You apply the up file in the SQL editor of the project's dashboard, signed in as the
  project's owner. Nobody else applies it, and nobody runs it a second time.
- You paste the check yourself, before and after the apply; the operator reads your screen
  with you. The operator compares what you pasted with the file on main, and writes the
  record afterwards. The operator may also run the check, read only, as the role that owns
  the tables; your screen stays the record.
- While you do it, nothing else may write: no job that writes kb_* tables runs, and the
  import job (a later change) does not exist yet. Never between 03:30 and 06:15 local time,
  as the operator names it for your sitting.

## Before the sitting (the operator)

- The pull request is merged; nothing is applied by the merge, so the project's database is
  as it was until OWNER STEP 4.
- Every line of the Results of LOCAL_RUN_059.md reads PASS (a line it marks NOT RUN says
  why). There the operator runs the check on the throwaway local PostgreSQL only; on the
  project's database you paste it yourself.
- The hour is outside 03:30 to 06:15 local time, as the operator names it for your sitting,
  and no job that writes kb_* tables runs.
- The operator computes from main the sha256 of the up file and of the rollback (LF line
  ends, one final newline) and keeps them in its private notes.

## The steps

1. THE OPERATOR tells you that the hour is right, that no job writes, and that the two
   sha256 values are ready. Nothing is pasted before that.
2. OWNER STEP 1: the check, BEFORE. Sign in to the dashboard and open a new query in the SQL
   editor. Paste the whole of docs/investigations/2026-12-18-import-1/APPLY_059_CHECK.sql
   and press Run once. You must see a grid of four columns (section, object, fact, value)
   and no line that starts with ERROR. The operator reads it with you: K01 true; K02 true
   twice; K03 present false five times; K05 present false six times and count 0; K09 14;
   K11 0; K13 0; K16 readable true for your own role; every other row as the check's header
   gives it for BEFORE. Any other value of these facts, or any row against the check's
   header: STOP, change nothing, apply nothing, and tell the operator the line you saw (if
   K16 reads readable false, the up file would refuse with its guard line).
3. OWNER STEP 2: open a new, empty query. Paste the whole of
   migrations/059_import1_staging.sql (the file of the main branch, all of it, from its
   first line "-- Migration 059" to its last line "COMMIT;"). Do not run it yet.
4. OWNER STEP 3: send the operator the editor text. The operator compares its sha256 with
   the one it computed; if they differ, STOP: clear the query and paste again.
5. OWNER STEP 4: press Run once. What you must see: no line that starts with ERROR. The
   file returns no rows; the check of OWNER STEP 5 decides whether it was applied. The
   whole file is one transaction: an error anywhere means nothing at all was applied. Send
   the operator what the editor answered, word for word.
6. OWNER STEP 5: the check, AFTER. Open a new, empty query, paste the check again (a
   fresh copy from main) and press Run once. The operator reads it with you: K03 present
   true, row_security true and policies 0 for the five tables; K04 rows 0; K05 present
   true for the six functions and count 6, security_definer true for five and false for
   kb_import_staging_size, search_path_set true, row_security_off true for kb_import_prune
   and false for the other five, body_names_execute false,
   body_unqualified 0; K06 exactly the service_role rows listed in the check's header,
   other_grantees 0, service_role_differences 0; K07 and K08 as the header says; K09 14;
   K10 above 0 for each table; K11 0; K12 held_now false; K13 0; K14 no row; K15 0; K16
   readable true; every other row as the check's header gives it for AFTER. Any other value
   of these facts, or any row against the check's header: STOP, change nothing, and tell the
   operator the line.
7. If the outcome of OWNER STEP 4 is unknown (the page closed, the network fell): you paste
   the check yourself as in OWNER STEP 1, in a new query, and the operator reads it with
   you. K03 present true five times means the one transaction committed whole: go on with
   OWNER STEP 5. K03 present false five times means nothing was applied: OWNER STEPS 2 to
   5 run again on the operator's word (a fresh paste, compared again). Never a second run
   over a present table: the guard refuses it and changes nothing.
8. When OWNER STEP 5 reads as the header says, you close the query tabs; nothing is left
   to run, and nobody else runs anything against these tables until the import job exists.
9. The operator writes the dated record APPLY_059_RECORD.md (no address, no key, no row).

## What a refusal looks like, and what you do then

Any line that starts with ERROR after OWNER STEP 4 is a refusal, and nothing was applied.
Then you STOP: change nothing, run nothing else, do not edit the file, and tell the
operator the line you saw, word for word. The lines the file itself can give (a part in
angle brackets is filled in by the server):
- 059 guard: PostgreSQL 15 or later is needed
- 059 guard: public.kb_products or public.kb_offers is missing (045 first)
- 059 guard: the sitting role would read kb_offers through its row security (an empty read)
- 059 guard: already present: <names> (059 is applied once; read the check file)
- 059 assert: <table> is missing or has row level security off
- 059 assert: <table> holds a policy
- 059 assert: <table> holds a foreign key
- 059 assert: a role other than the owner and service_role holds a privilege on <names>
- 059 assert: service_role holds a table privilege other than SELECT: <names>
- 059 assert: service_role holds SELECT on <count> of the five tables
- 059 assert: service_role column grants differ from this file in <count> place(s)
- 059 assert: function <names> is missing, doubled, or its security, search_path, grant or body differs
- 059 assert: <count> kb_import_ functions, not 6
- canceling statement due to lock timeout (another writer held a table for five seconds:
  the operator may ask you to run OWNER STEP 4 once more; never on your own)

The rollback, pasted only for the undo below, refuses with one of these lines and changes
nothing:
- 059 rollback: <count> open host closing(s); save and clear them first (SITTING_059.md)
- 059 rollback: <count> closing row(s) and <count> throttle span row(s) stand; save them, then
  delete them as the owning role (SITTING_059.md)
- 059 rollback: <count> imported offer row(s) stand; the import job takes them down first
  (SITTING_059.md)
- query would be affected by row-level security policy for table "kb_offers" (the server's own
  line, when the role that runs the rollback reads kb_offers through its row security): a STOP;
  nothing was dropped; the rollback is run as the role that owns the tables (if you ran it as
  that role, tell the operator: row security is forced on kb_offers).

## Undo

Only on a ruled rollback, and only in this order. The rollback locks the closings, the
throttle spans and the staged records and refuses, changing nothing, while a closing is
open, while any closing row or throttle span row stands (open or cleared), or while an offer
row with the import's own stamp stands; its three lines are listed above. The first
refusal's words "save and clear them first" are met by the way through: save, then delete
as the owning role.

Before the first import all three tables are empty and the rollback applies as it is: the
check, pasted by you, reads K04 rows 0 for each of the five tables, K11 0 and K15 0, and K16
readable true; go on with (6).

Once rows stand, the way through, in this order:
- (0) The import service is off; no import apply runs until (8) says so (the take-down run of (2) is
  the one run of the job before then).
- (1) The operator saves EVERY closing (open and cleared, with its times and ruling word) and
  EVERY throttle span privately: never in the repository, a log, a message or a public page.
  The save is read as the owning role or as service_role: both may read these tables past
  their row security; never as another role, which sees no row and would save nothing.
  Before the save, the check, pasted by you, reads K04 for kb_import_host_closings and
  kb_import_throttles; the save holds as many rows of each as K04 shows.
- (2) The job's take-down run, with the stop key as its host and a ruling word not used
  before, takes every source out; the check, pasted by you, reads K15 0. K15 0 means that no
  offer row that still carries the import's own stamp stands; a row our own readers observed
  again carries their time and stays as theirs. The operator saves the closing the take-down
  added, as in (1). Seven days have passed since the last import apply (the second belt).
- (3) The check, pasted by you: K04 for the two tables reads as many rows as the operator
  saved.
- (4) Then you delete the saved rows yourself, as the owning role (the role you apply the
  files as, which owns these tables): open a new, empty query, paste the block below whole,
  and press Run once. It deletes the throttle spans, then the closings, and nothing else.

      DELETE FROM public.kb_import_throttles;
      DELETE FROM public.kb_import_host_closings;

- (5) The check, pasted by you: K04 rows 0 for kb_import_host_closings and
  kb_import_throttles, K11 0 and K15 0, and K16 readable true (K15's 0 counts only what the
  reading role may see; the rollback itself stops with an error line when its role reads the
  offers table through row security). Any other value: STOP, and tell the operator the line.
- (6) OWNER STEPS 2 to 4 with migrations/rollback/059_import1_staging.sql in place of the up
  file: from its first line "-- Rollback of migration 059 (IMPORT-1 STAGING)." to its last
  line "COMMIT;"; the operator computes its sha256 before the sitting and compares it as in
  OWNER STEP 3. If it answers with one of the rollback lines above (the three of the file, or the
  server's line on row security), it changed nothing:
  STOP and tell the operator the line.
- (7) The check, pasted by you: K03 present false five times; K05 present false six times
  and count 0; K09 14.
- (8) After any later re-apply, the job's re-close run inserts every saved closing and span
  again, and the job's clear clears again only the ones that were cleared when they were
  saved, BEFORE any import apply; the import service stays off until it has. The closings
  that were open when they were saved, the undo's stop closing among them, come back OPEN,
  so nothing is imported until the operator clears the stop key by its own word.

## What this sitting does not prove

- The CHECK constraints, the functions and the retention are proven only by
  LOCAL_RUN_059.md (a throwaway local PostgreSQL, invented rows); production runs
  PostgreSQL 17, and that page records the version it ran on.
- The bytes per row are the design's arithmetic until K10 reads them on real rows.
- Your own writes as the owner are bound by this page, not by a grant: the owner holds every
  right on these tables, DELETE and TRUNCATE among them, and passes their row security. K14
  shows the count of clears per ruling word: a word used again shows only as a changed
  count, and a row the owner deletes does not show at all.
- The lease guards the clear and the prune; the import job's other writes rely on the job
  taking it.
- The functions name every table with its schema; the built-in functions they call are
  found through their search path public. Whether a role other than the owner may create
  objects in schema public is not read by the check.
- The prune reads kb_offers as its owner, and the guard tests that read once, at the apply.
  If, after a later change of the owner of kb_offers or FORCE ROW LEVEL SECURITY on it, row
  security would filter that read, the prune stops with the server's error line and prunes
  nothing until the operator has put it right.
- The rollback does not test that the import service is off; step (0) of the undo says so.
