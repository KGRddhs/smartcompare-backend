# Migration 056 (CK0a safe ground): the owner's sitting

This page is public. It holds no row data, no private value, no address of the
database, no name of a person, no row count and no digest. The values a
sitting produces (row counts, fingerprints, file sums) go to the relay's
private notes, never here.

Files of the unit:

- migrations/056_ck0a_safe_ground.sql (the up file)
- migrations/rollback/056_ck0a_safe_ground.sql (the rollback; refuses while the new tables hold rows)
- docs/investigations/2026-12-08-ck0a/APPLY_056_CHECK.sql (the read-only check, sections K01 to K07)
- docs/investigations/2026-12-08-ck0a/LOCAL_RUN_056.md (the record of a real run of the three files on a throwaway local server)

Marks: SOURCED means read in the repository or in the plan and rulings the
unit comes from; UNVERIFIED (from memory) means product knowledge about the
database service or the editor that no source here confirms.

Who does what (SOURCED: the relay's ruling of 8 Dec). THE RELAY takes the
snapshot and runs the check, both with the relay's read-only tool: the check
before the snapshot, after the snapshot and after the apply. The owner's
steps are only five, marked as the owner's steps one to five below. His own export and
his own runs of the check stay on this page as the FALLBACK, for a day when
the relay's read-only tool cannot be used.

## Before the sitting (the relay)

- The pull request carrying the files is merged, and the relay has put the
  database plan decision and the sitting to the owner (SOURCED: the ruling).
- The hour is outside 03:30 to 06:15 local time and no job that writes kb_*
  tables runs then. The nightly reader and the robots job run inside that
  window (SOURCED: a standing rule of the plan the unit comes from); the other
  kb jobs' times are set in the hosting dashboard, not in the repository
  (SOURCED: the railway files hold no schedule).
- The relay reads, by name only and from its own records of production
  switches, the state of the switches whose live code reads or writes kb_*
  tables (SOURCED: the repository): ENABLE_KB_INGEST (writes kb_products,
  kb_variants, kb_offers, kb_images, kb_reviews, kb_gaps after a comparison),
  ENABLE_KB_FIRST_SERVE (reads the product card), ENABLE_MERCHANT_REGISTRY_DB
  (reads kb_merchants), ENABLE_LIVE_ROBOTS_REGISTRY and
  ENABLE_LIVE_ROBOTS_HEALTH_FLUSH (read and write kb_merchants). From those
  states the relay decides the hour. While the up file runs, those paths wait
  until the up file commits (the eight validations included; expected about a
  second: UNVERIFIED (from memory)); the 5 second lock timeout bounds only the
  up file's own wait for its locks (SOURCED: the file).
- The relay computes, from main, the sha256 of the up file and of the check
  file (LF line ends, one final newline).
- The relay names the folder for the snapshot files: outside every copy of
  the repository and outside any shared or synced folder.

## The steps

1. THE RELAY runs the check (the file at main, one statement) with the
   relay's read-only tool, before the snapshot, and reads the BEFORE values:
   K01 exactly the eight keys, all delete_rule=c update_rule=a
   deferrable=false validated=true; K02 no row; K07 at least 150000. Any
   other value is a STOP: the sitting ends and nothing is applied.
2. THE RELAY takes the snapshot with the relay's read-only tool (method
   below): the ten shop and product tables, one file of JSON lines per table
   in the folder it named, rows in the K05 order: for each table the
   statement SELECT to_jsonb(t)::text AS j FROM public.<table> AS t ORDER BY 1
   run on the same database, so that the database sorts the lines; the file
   is never sorted again outside the database. It proves each file by
   computing K05 again from the file; a file whose digest differs from K05 is
   taken again, and a second difference is a STOP. No rows of the tables tied
   to a person are taken.
3. THE RELAY runs the check once more, after the snapshot (the snapshot
   grid). K04 and K05 of each of the ten tables must equal the values its
   files gave in step 2; any difference is a STOP (a live writer moved a
   table between step 2 and step 3: the relay takes that table again or
   moves the hour). For the tables tied to a person the relay records only
   K04 and K05 of the snapshot grid. The relay writes the sha256 list of the
   files beside them.
4. OWNER STEP 1: sign in. The owner signs in to the database dashboard
   himself, in his own browser, and opens the production project (the relay
   names it in chat, never on this page). Nobody else types or sees his
   credentials.
5. OWNER STEP 2: paste the up file. In a new SQL editor query he pastes the
   up file, copied from the file at main on the repository site (raw view).
6. OWNER STEP 3: send the editor text. He selects all the editor text,
   copies it and sends it to the relay. The relay checks that text against
   the up file's sha256 (CRLF read as LF, trailing whitespace at the very end
   replaced by one newline). Match: go on. No match: the relay asks him to
   clear the tab and paste and send once more; a second mismatch is a STOP.
   That the editor keeps pasted text byte for byte is UNVERIFIED (from
   memory); the file is ASCII with no tab and no trailing space (SOURCED: the
   file and its test).
7. OWNER STEP 4: Run once. He clicks once in the editor so that no text stays
   selected (the editor may run only a selection: UNVERIFIED (from memory)),
   so the whole text runs, and presses Run once. If the editor asks to
   confirm statements it treats as destructive (the eight DROP CONSTRAINT,
   the three REVOKE; that it asks is UNVERIFIED (from memory)), he confirms
   once, as part of this same step; these are the statements the relay named
   before the sitting. A second Run (after a lock timeout, or after an
   unknown outcome) is OWNER STEP 4 once more on the relay's word in chat,
   never a sixth step.
8. OWNER STEP 5: send what the editor answered. He sends the editor's answer
   to the relay as it stands (expected: success, no rows). An error means
   nothing is applied (one transaction: SOURCED, the file); the relay
   decides. A lock timeout may be retried once: the relay asks in chat for
   OWNER STEP 4 once more (the file is idempotent: SOURCED, its guard); any
   other error ends the sitting.
9. If the outcome is unknown (the page or the connection dropped after Run),
   nothing is run again. THE RELAY runs the check with its read-only tool and
   reads K01: 8 keys with rule c means not applied (the relay may ask in chat
   for OWNER STEP 4 once more, never a sixth step); 14 keys with rule r, with K02 complete, means applied (go on to
   step 10). Anything else is a STOP and the relay rules.
10. THE RELAY runs the check after the apply, with its read-only tool.
11. The relay reads the AFTER values against the snapshot grid of step 3:
    K01 14 keys, all delete_rule=r update_rule=a, validated; K02 three
    tables, row_security=true, policies=0; K03 app_roles_refused shows
    anon=false authenticated=false on all three tables, service_role_held as
    the check file's header says; K04 and K05 equal for every old table,
    except that a count increase and a changed digest on a table a switch
    named above may write are read as that writer's work when the relay has
    recorded that switch on; 0 rows in the three new tables; K06 0. Any other
    difference: the relay rules. The rollback runs only on a ruled rollback.
12. The relay writes the dated apply record (names and results only: date,
    whether the editor text matched the file's sha256, before and after read
    as expected or not, the switch states, the number of snapshot files,
    whether the relay's read-only tool or the fallback was used; no hash
    value, no count of rows) as
    docs/investigations/2026-12-08-ck0a/APPLY_056_RECORD.md, and the values in
    its private notes. The owner signs out when he wishes.

## The snapshot outside the database (relay ruling of 20:46Z, way 1; the relay's ruling of 8 Dec)

Tables tied to a person, an account or a device: count and digest only, no rows
taken. The relay records their K04 count and K05 digest from the check grids
before and after; no file of their rows exists. Checked against the published
privacy policy (app/legal/privacy_policy.md sections 8 and 9: feedback is
deleted at once when an account is deleted) and against the table definitions
(SOURCED: migrations 045, 048, 052):

- kb_feedback: count and digest only, no rows exported. It is the one table tied to a person.
  Each row holds a pseudonymous device key and the request id of a comparison
  run, and the account deletion deletes its rows.

The ten shop and product tables are not tied to a person (their definitions
carry no user, account, device or address column; 045 and 052 say so in their
headers): kb_merchants (shops and their registry facts), kb_products,
kb_variants, kb_offers, kb_images, kb_specs, kb_reviews (shop rating
aggregates, not a person's review), kb_gaps (counts of demand per product, no
identity), kb_coverage_daily (daily metrics), kb_brands (brands from a public
source). A table in doubt would be treated as tied to a person.

How the relay takes them, with the relay's read-only tool (SOURCED: the
relay's ruling of 8 Dec): one file of JSON lines per table, each line the
row's to_jsonb text exactly as K05 builds it (to_jsonb(t)::text), the lines in
the K05 order, that is the order of that text as the same database sorts it
(the statement of step 2); the file is never sorted again outside the
database, because another sort order would change the digest. The proof is computing K05 again
from the file: the md5 of the file's lines joined by one line feed, with no
line feed after the last, must equal K05 of the same grid; for an empty table
the md5 of the empty text.

How long the files are kept: in the folder the relay named, with the sha256
list beside them, until thirty days after the apply of CK6 (the catalogue
rewrite unit) is verified, and never longer than a year after this sitting;
then the folder is deleted.

Under the Free plan (the plan of the newest record in the repository: SOURCED,
a dated ledger of 11 Oct 2026 under docs/investigations, and the plan the unit
comes from) and under the Pro plan the snapshot is the same: the ruling wants a copy outside the database
under either plan (SOURCED). Pro keeps daily backups for some days and offers
point-in-time recovery as a paid extra; a platform restore replaces the whole
project, user tables included: UNVERIFIED (from memory). Under Pro the relay
also notes the time of the newest backup from the owner's dashboard.

Undo with the files: a restore procedure from these files is not written yet;
it belongs to the first rewrite unit (SOURCED: the unit's spec). Migration 056
itself deletes no row (SOURCED: the file and its tests).

## FALLBACK: the owner's own export and check runs

Only for a day when the relay's read-only tool cannot be used; the relay says
so before the sitting. The owner then does these steps himself, in his own
sign-in (the owner's first step above), and the rest of the steps stay as written.

- F1. The check BEFORE: he opens a new SQL editor query and pastes the check
  file, copied from the file at main on the repository site (raw view). He
  selects all the editor text, copies it and sends it to the relay; the
  relay checks it against the check file's sha256. He clicks once in the
  editor so that no text stays selected, presses Run, and sends the whole
  grid. The relay reads it as in step 1.
- F2. The export: he exports the ten shop and product tables, one CSV file
  each, into the folder the relay named; no rows of the tables tied to a
  person are exported. Under the Free plan and the Pro plan alike: in the
  SQL editor one query per table, the same statement as in step 2,
  SELECT to_jsonb(t)::text AS j FROM public.<table> AS t ORDER BY 1
  (with the table's name in place of <table>; it needs no id column), then
  the result grid's download as CSV, one column j. The relay reads the
  column j of each file in its order and recomputes K05 from it exactly as
  in step 2; the file is never sorted again outside the database. That the
  grid offers a CSV download, whether it caps the rows of one result, and
  that the download keeps each text byte for byte are UNVERIFIED (from
  memory). Second way, the owner's choice only: a dump of the ten tables made
  by the owner on his own computer with a connection only he holds:
  UNVERIFIED (from memory); it needs client tools for PostgreSQL 15 or later
  (045 needs 15: SOURCED, migrations/045_kb_core.sql lines 62 to 68); with a
  dump the counts are checked as in F3, not K05.
- F3. The export grid: he runs the check once more and sends that grid. The
  relay counts the data rows of each CSV file with a CSV parser, computes
  each file's size and sha256, writes the sha256 list beside the files, and
  compares the counts with K04 and the digest recomputed from each file with
  K05 of the export grid; any difference is a STOP.
  For the tables tied to a person the relay records only K04 and K05 of the
  export grid. The export grid stands in for the snapshot grid of step 3.
- F4. The apply: the owner's steps two to five above, unchanged.
- F5. The check AFTER (and the check of step 9 when an outcome is unknown):
  he pastes the check file as in F1, runs it with no text selected and sends
  the grid; the relay reads it as in steps 9 and 11, against the export grid.

## What this sitting does not prove

The plan's proof for this step reads: deleting a product, a variant or a
merchant that has offers fails; merge then undo restores every link (SOURCED:
the plan). In production the first half is shown by the catalog (K01: every
key into a kb_* table has rule r and is validated) and the apply's own assert;
no test delete is made, because it would write. The local run's record shows
the refused deletes, and one merge row with its redirect and its undo, on
invented rows on a throwaway server (LOCAL_RUN_056.md); the second half in
production is proven by the first unit that writes merges and undos, on its
own rows.
