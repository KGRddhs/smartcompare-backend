# CK2b-P2 store key (migration 058)

It changes the database only when the owner applies it in a sitting; merging these files changes nothing in production.

Files:
- migrations/058_ck2b_store_key.sql: the table kb_product_keys: one row per product id
  and key version; no foreign key; row level security on with no policy; service_role
  only; no row written. Its assert refuses to commit when anon or authenticated holds a
  privilege on the table.
- migrations/rollback/058_ck2b_store_key.sql: drops the table; run it before any
  rollback of 045.
- APPLY_058_CHECK.sql: one read-only statement, sections K01 to K09, run before and
  after.
- SITTING_058.md: the five owner steps and the undo.
- LOCAL_RUN_058.md: the page for the run on a throwaway local server with invented
  rows, and its record (made by the relay's helper before the merge).
- APPLY_058_RECORD.md: written after the sitting only.

Tests: tests/test_ck2b_p2_store.py: text and AST scans of repository files; no database, no network.

This folder is public: it holds names, steps and results only. No host, no address of
any database, no key, no stored row, no name of a person and no count of the live store
is written here.
