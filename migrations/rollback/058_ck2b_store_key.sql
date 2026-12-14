-- Rollback for migration 058_ck2b_store_key.sql (CK2b-P2 STORE KEY)
--
-- Run no ENABLE_KB_KEY_ROWS=apply backfill while this runs (the backfill is
-- the only writer). Run this BEFORE any rollback of 045: the kb_product_keys
-- trigger depends on the 045 function public.kb_set_updated_at, which this
-- file keeps. The table's trigger, indexes and checks go with the table.
--
-- The table holds derived rows only: re-applying 058 and re-running the
-- backfill (ENABLE_KB_KEY_ROWS=apply) restores them.

BEGIN;

DROP TABLE IF EXISTS public.kb_product_keys;

COMMIT;
