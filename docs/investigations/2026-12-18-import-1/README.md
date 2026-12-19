# Outside product records: the staging store (migration 059)

This folder is public: names, steps and expected answers only; nothing here is applied by the merge.
- migrations/059_import1_staging.sql (the up file) and migrations/rollback/059_import1_staging.sql (the rollback): five tables and six functions, applied once, by hand, at one sitting.
- LOCAL_RUN_059.md: first, both files are run on a throwaway local PostgreSQL with invented rows; its Results table holds that run.
- APPLY_059_CHECK.sql: one read-only statement (K01 to K16), run before the apply, after it, and before any rollback.
- SITTING_059.md: then, the owner's sitting: the check, the up file, the check again, and the undo.
- APPLY_059_RECORD.md: written after the sitting only.
- Tests: tests/test_import1_store.py reads these files as text; it opens no database.

The person who applies the file pastes the check himself, before and after the apply; nothing is applied by the merge.
