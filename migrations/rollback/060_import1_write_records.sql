-- Rollback of migration 060 (IMPORT-1 WRITE).
--
-- It drops the one function and touches no row: staged records and offer rows that the
-- function wrote stay; the import job's take-down run, a later change, takes the offer rows
-- out (SITTING_059.md, Undo). Stop the import service first: without the function the import
-- cannot write a record. A call already running ends by itself.
-- THE ORDER: this file runs BEFORE the rollback of 059, which knows nothing of the function
-- and would leave it standing without its tables.
-- It may be run again: a function that is not there is no error.

BEGIN;

SET LOCAL lock_timeout = '5s';

DROP FUNCTION IF EXISTS public.import1_write_records(text, jsonb);

COMMIT;
