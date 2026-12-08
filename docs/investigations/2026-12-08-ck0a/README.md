# CK0a safe ground (migration 056)

The first unit of the catalogue chain. It changes the database only when the
owner applies it in a sitting; merging these files changes nothing in
production.

Files:

- migrations/056_ck0a_safe_ground.sql: the eight foreign keys into the kb_*
  tables move from ON DELETE CASCADE to ON DELETE RESTRICT (NOT VALID, then
  VALIDATE), and three new tables join: kb_merge_log, kb_product_redirects
  (one-hop redirects; a merge moves no row) and kb_before_values. Row level
  security is on with no policy, so the anon and authenticated roles are
  refused; only service_role is granted. No row is written or deleted.
- migrations/rollback/056_ck0a_safe_ground.sql: the rollback. It refuses while
  any new table holds a row, and runs only on a ruled rollback.
- APPLY_056_CHECK.sql (this folder): the read-only check, one statement,
  sections K01 to K07, run before the snapshot, after the snapshot and
  after the apply.
- SITTING_056.md (this folder): the numbered steps of the sitting. The relay
  takes the snapshot (the ten shop and product tables, one file of JSON lines
  per table) and runs the check with its read-only tool; the owner's steps
  are five (sign in, paste the up file, send the editor text, Run once, send
  what the editor answered). It also says which tables are kept as a count
  and a digest only (the tables tied to a person), how long the snapshot
  files are kept, the Free and the Pro plan, and the fallback (the owner's
  own export and check runs) for a day when the relay's tool cannot be used.
- LOCAL_RUN_056.md (this folder): the record of a real run of the up file,
  the rollback and the check on a throwaway local server with invented rows
  (the guard's four refusals, two mutants of the up file that prove the
  REVOKE lines and the assert matter, the refused deletes, the role tests,
  the rollback): what was run, the results, what was not run.
- APPLY_056_RECORD.md (this folder, after the sitting only): the dated apply
  record, names and results only.

Tests: tests/test_ck0a_safe_ground.py: text, AST and git ls-files scans of
repository files; no database, no network. The database run of
LOCAL_RUN_056.md was made by a program outside the tests; the record is its
clean run.

This folder is public: no row data, no private value, no address of the
database and no name of a person. Snapshot files and their sums stay outside
the repository.
