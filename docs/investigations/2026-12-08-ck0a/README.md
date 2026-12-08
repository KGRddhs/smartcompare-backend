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
  sections K01 to K07, run before the apply, after the snapshot export and
  after the apply.
- SITTING_056.md (this folder): the owner's numbered steps, what the relay
  checks, which tables are exported (the ten shop and product tables) and
  which are kept as a count and a digest only (the tables tied to a person),
  how long the export files are kept, and the method under the Free and the
  Pro plan.
- APPLY_056_RECORD.md (this folder, after the sitting only): the dated apply
  record, names and results only.

Tests: tests/test_ck0a_safe_ground.py: text, AST and git ls-files scans of
repository files; no database, no network.

This folder is public: no row data, no private value, no address of the
database and no name of a person. Snapshot files and their sums stay outside
the repository.
