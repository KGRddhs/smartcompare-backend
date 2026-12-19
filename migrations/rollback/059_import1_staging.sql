-- Rollback of migration 059 (IMPORT-1 STAGING).
--
-- Who must not run while this runs: the import job. Stop its service first;
-- its lease then ends by its expiry. Before any rollback the job's take-down
-- run takes every source out (the stop key as its host), so that no imported
-- offer row stands in kb_offers (the check's K15 reads 0); then wait until
-- seven days after the last import apply. The rows are lost:
-- re-applying 059 gives empty tables, and records come back only by
-- importing their files again.
-- OPEN CLOSINGS: this file locks the closings, RAISES and changes nothing
-- while any host closing is open. Before any rollback the operator's helper
-- saves every closing and every throttle span privately (never in the
-- repository, a log or a message), and the job's clear run clears the open
-- ones under the operator's ruling word; after a re-apply the job inserts every
-- saved closing and span again, and clears again the ones that were cleared,
-- before any import apply (SITTING_059.md, Undo).
-- Nothing else depends on these objects (no foreign key, no view, no trigger).

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $guard$
DECLARE
  open_count bigint;
BEGIN
  IF to_regclass('public.kb_import_host_closings') IS NOT NULL THEN
    LOCK TABLE public.kb_import_host_closings IN SHARE MODE;
    SELECT count(*) INTO open_count FROM public.kb_import_host_closings AS c WHERE c.cleared_at IS NULL;
    IF open_count > 0 THEN
      RAISE EXCEPTION '059 rollback: % open host closing(s); save and clear them first (SITTING_059.md)', open_count;
    END IF;
  END IF;
END
$guard$;

DROP FUNCTION IF EXISTS public.kb_import_staging_size();
DROP FUNCTION IF EXISTS public.kb_import_prune(text, integer, integer, integer);
DROP FUNCTION IF EXISTS public.kb_import_clear_host(text, text, text, timestamptz, integer, boolean);
DROP FUNCTION IF EXISTS public.kb_import_lease_give(text);
DROP FUNCTION IF EXISTS public.kb_import_lease_renew(text, integer);
DROP FUNCTION IF EXISTS public.kb_import_lease_take(text, integer);

DROP TABLE IF EXISTS public.kb_import_lease;
DROP TABLE IF EXISTS public.kb_import_throttles;
DROP TABLE IF EXISTS public.kb_import_host_closings;
DROP TABLE IF EXISTS public.kb_import_bodies;
DROP TABLE IF EXISTS public.kb_import_records;

COMMIT;
