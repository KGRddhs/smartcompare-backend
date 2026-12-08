# Migration 056 (CK0a safe ground): the owner's sitting

This page is public. It holds no row data, no private value, no address of the
database and no name of a person. The values a sitting produces (row counts,
fingerprints, file sums) go to the relay's private notes, never here.

Files of the unit:

- migrations/056_ck0a_safe_ground.sql (the up file)
- migrations/rollback/056_ck0a_safe_ground.sql (the rollback; refuses while the new tables hold rows)
- docs/investigations/2026-12-08-ck0a/APPLY_056_CHECK.sql (the read-only check, sections K01 to K07)

Marks: SOURCED means read in the repository or in the plan and rulings the
unit comes from; UNVERIFIED (from memory) means product knowledge about the
database service or the editor that no source here confirms.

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
  states the relay decides the hour. While the up file runs, those paths may
  wait on the locks for up to the 5 second lock timeout (SOURCED: the file;
  how long the locks are held is UNVERIFIED (from memory), expected about a
  second).
- The relay computes, from main, the sha256 of the up file and of the check
  file (LF line ends, one final newline).
- The relay names the folder for the snapshot on this computer: outside every
  copy of the repository and outside any shared or synced folder.

## The steps

1. The owner signs in to the database dashboard himself, in his own browser,
   and opens the production project (the relay names it in chat, never on this
   page). Nobody else types or sees his credentials.
2. He opens a new SQL editor query and pastes the check file, copied from the
   file at main on the repository site (raw view). He selects all the editor
   text, copies it and sends it to the relay; the relay checks it against the
   check file's sha256. He clicks once in the editor so that no text stays
   selected, presses Run, and sends the whole grid to the relay.
3. The relay reads the BEFORE values: K01 exactly the eight keys, all
   delete_rule=c update_rule=a deferrable=false validated=true; K02 no row;
   K07 at least 150000. Any other value is a STOP: the sitting ends and
   nothing is applied.
4. The snapshot (method below). The owner exports the ten shop and product
   tables, one CSV file each, into the folder the relay named; no rows of the
   tables tied to a person are exported. Then he runs the check once more and
   sends that grid: it is the export grid. The relay counts the data rows of
   each file with a CSV parser, computes each file's size and sha256, writes
   the sha256 list beside the files, and compares the counts with K04 of the
   export grid; any difference is a STOP. For the tables tied to a person the
   relay records only K04 and K05 of the export grid.
5. In a new query tab he pastes the up file, copied from the file at main on
   the repository site (raw view).
6. He selects all the editor text, copies it and sends it to the relay. The
   relay checks that text against the up file's sha256 (CRLF read as LF,
   trailing whitespace at the very end replaced by one newline). Match: go
   on. No match: he clears the tab and repeats steps 5 and 6 once; a second
   mismatch is a STOP. That the editor keeps pasted text byte for byte is
   UNVERIFIED (from memory); the file is ASCII with no tab and no trailing
   space (SOURCED: the file and its test).
7. He clicks once in the editor so that no text stays selected (the editor may
   run only a selection: UNVERIFIED (from memory)), so the whole text runs,
   and presses Run once. If the editor asks to confirm statements it treats as
   destructive (the eight DROP CONSTRAINT, the three REVOKE; that it asks is
   UNVERIFIED (from memory)), he confirms once; these are the statements the
   relay named before the sitting. Expected: success, no rows. An error means
   nothing is applied (one transaction: SOURCED, the file); he sends the error
   text and the relay decides. A lock timeout may be retried once on the
   relay's word (the file is idempotent: SOURCED, its guard); any other error
   ends the sitting.
8. If the outcome is unknown (the page or the connection dropped after Run),
   he does not run the file again. He runs the check, and the relay reads
   K01: 8 keys with rule c means not applied (the relay may allow one new
   Run); 14 keys with rule r, with K02 complete, means applied (go on to step
   9). Anything else is a STOP and the relay rules.
9. He runs the check file again (no text selected) and sends the grid.
10. The relay reads the AFTER values against the export grid of step 4: K01
    14 keys, all delete_rule=r update_rule=a, validated; K02 three tables,
    row_security=true, policies=0; K03 app_roles_refused shows anon=false
    authenticated=false on all three tables, service_role_held as the check
    file's header says; K04 and K05 equal for every old table, except that a
    count increase and a changed digest on a table a switch named above may
    write are read as that writer's work when the relay has recorded that
    switch on; 0 rows in the three new tables; K06 0. Any other difference:
    the relay rules. The rollback runs only on a ruled rollback.
11. The relay writes the dated apply record (names and results only: date,
    whether the editor text matched the file's sha256, before and after read
    as expected or not, the switch states, the number of snapshot files; no
    hash value, no count of rows) as
    docs/investigations/2026-12-08-ck0a/APPLY_056_RECORD.md, and the values in
    its private notes. The owner signs out when he wishes.

## The snapshot outside the database (relay ruling of 20:46Z, way 1)

Tables tied to a person, an account or a device: count and digest only, no rows
exported. The relay records their K04 count and K05 digest from the check grids
before and after; no file of their rows exists. Checked against the published
privacy policy (app/legal/privacy_policy.md sections 8 and 9: feedback is
deleted at once when an account is deleted) and against the table definitions
(SOURCED: migrations 045, 048, 052):

- kb_feedback: count and digest only, no rows exported. Each row holds a
  pseudonymous device key and the request id of a comparison run, and the
  account deletion deletes its rows.

The ten shop and product tables, exported as CSV, are not tied to a person
(their definitions carry no user, account, device or address column; 045 and
052 say so in their headers): kb_merchants (shops and their registry facts),
kb_products, kb_variants, kb_offers, kb_images, kb_specs, kb_reviews (shop
rating aggregates, not a person's review), kb_gaps (counts of demand per
product, no identity), kb_coverage_daily (daily metrics), kb_brands (brands
from a public source). A table in doubt would be treated as tied to a person.

How long the files are kept: in the folder the relay named, with the sha256
list beside them, until thirty days after the apply of CK6 (the catalogue
rewrite unit) is verified, and never longer than a year after this sitting;
then the owner deletes the folder.

Under the Free plan (the plan of the newest record in the repository, which
also says the project had no backups: SOURCED, a dated ledger of 11 Oct 2026
under docs/investigations, and the plan the unit comes from):

- In the SQL editor, one query per table, for example
  SELECT * FROM public.kb_offers ORDER BY id;
  then the result grid's download as CSV. That the grid offers a CSV download,
  and whether it caps the rows of one result, are UNVERIFIED (from memory).
- Fallback: the table editor's export to CSV per table: UNVERIFIED (from
  memory).
- Second fallback, the owner's choice only: a dump of the ten tables made by
  the owner on his own computer with a connection only he holds: UNVERIFIED
  (from memory); it needs client tools for PostgreSQL 15 or later (045 needs
  15: SOURCED, migrations/045_kb_core.sql lines 62 to 68).
- Whatever the method, the row counts of the files must equal K04 of the
  export grid (step 4).

Under the Pro plan:

- The same export of the ten tables and the same count check: the ruling wants
  a copy outside the database under either plan (SOURCED).
- Pro keeps daily backups for some days and offers point-in-time recovery as a
  paid extra; a platform restore replaces the whole project, user tables
  included: UNVERIFIED (from memory). So the owner also reads the dashboard's
  backups page and the relay notes the time of the newest backup.

Undo with the files: a restore procedure from these files is not written yet;
it belongs to the first rewrite unit (SOURCED: the unit's spec). Migration 056
itself deletes no row (SOURCED: the file and its tests).

## What this sitting does not prove

The plan's proof for this step reads: deleting a product, a variant or a
merchant that has offers fails; merge then undo restores every link (SOURCED:
the plan). In production the first half is shown by the catalog (K01: every
key into a kb_* table has rule r and is validated) and the apply's own assert;
no test delete is made, because it would write. The second half is proven by
the first unit that writes merges and undos, on its own rows.
