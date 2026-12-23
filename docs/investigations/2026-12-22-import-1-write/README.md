# Outside product records: the write function (migration 060)

This folder is public: names, steps and expected answers only; nothing here is applied by the merge.
- migrations/060_import1_write_records.sql (the up file) and migrations/rollback/060_import1_write_records.sql (the rollback): one function that writes a staged record of 059 with its offer rows, applied once, by hand, after 059.
- LOCAL_RUN_060.md: first, both files are run on a throwaway local PostgreSQL with invented rows; its Results table holds that run.
- APPLY_060_CHECK.sql: one read-only statement (C01 to C06), run before the apply, after it, and after any rollback.
- SITTING_060.md: then, the owner's one sitting for 059 and 060: the checks, the up files and the undo.
- APPLY_060_RECORD.md: written after the sitting only.
- Tests: tests/test_import1_write_function.py reads these files as text; it opens no database.
