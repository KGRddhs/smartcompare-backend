-- Rollback of migration 059 (IMPORT-1 STAGING).
--
-- Who must not run while this runs: the import job. Stop its service first;
-- its lease then ends by its expiry. The rows are lost: re-applying 059 gives
-- empty tables, and records come back only by importing their files again.
-- THE GUARD locks the closings and the throttle spans, then RAISES and changes
-- nothing in three cases, tested in this order:
--   1. while any host closing is open;
--   2. while any closing row or throttle span row stands, open or cleared (a
--      cleared closing still refuses the records observed inside it);
--   3. while an offer row with the import's own stamp stands in kb_offers: a
--      row whose id is an offer id of kb_import_records and whose last_seen
--      equals that row's stamp (the rows the check's K15 counts). The count
--      is taken from the staged records that hold an offer id, each joined to
--      kb_offers by its key, so it is bounded by the records that wrote an offer.
-- Before the third count it also locks kb_import_records in SHARE mode: no
-- staged record, and so no new offer id, is written between that count and
-- the drops. It does not hold an offer row written later for an id that is
-- already staged, and the offers table itself is never locked (other writers
-- use it). A prune running at that moment makes a wait cycle with the drops;
-- the server ends it by stopping one side, and nothing is half done.
-- Before the first import all three are empty and this file applies as it
-- is. Once rows stand, the way through, in order: the operator's helper saves
-- every closing and every throttle span privately (never in the repository, a
-- log or a message); the job's take-down run takes every source out (the stop
-- key as its host), the check's K15 reads 0, and the helper saves the closing
-- the take-down added; seven days pass after the last import apply; the owner
-- deletes the saved rows as the owning role (the throttles, then the
-- closings), and the check reads 0 rows for both; then this file. After a
-- re-apply the job inserts every saved closing and span again, and clears
-- again the ones that were cleared, before any import apply (SITTING_059.md,
-- Undo).
-- Nothing else depends on these objects (no foreign key, no view, no trigger).

BEGIN;

SET LOCAL lock_timeout = '5s';
-- A read that row security would filter stops with an error; it never answers 0.
SET LOCAL row_security = off;

DO $guard$
DECLARE
  open_count bigint;
  closing_count bigint := 0;
  span_count bigint := 0;
  offer_count bigint := 0;
BEGIN
  IF to_regclass('public.kb_import_host_closings') IS NOT NULL THEN
    LOCK TABLE public.kb_import_host_closings IN SHARE MODE;
    SELECT count(*) INTO open_count FROM public.kb_import_host_closings AS c WHERE c.cleared_at IS NULL;
    IF open_count > 0 THEN
      RAISE EXCEPTION '059 rollback: % open host closing(s); save and clear them first (SITTING_059.md)', open_count;
    END IF;
    SELECT count(*) INTO closing_count FROM public.kb_import_host_closings AS c;
  END IF;
  IF to_regclass('public.kb_import_throttles') IS NOT NULL THEN
    LOCK TABLE public.kb_import_throttles IN SHARE MODE;
    SELECT count(*) INTO span_count FROM public.kb_import_throttles AS s;
  END IF;
  IF closing_count > 0 OR span_count > 0 THEN
    RAISE EXCEPTION '059 rollback: % closing row(s) and % throttle span row(s) stand; save them, then delete them as the owning role (SITTING_059.md)',
      closing_count, span_count;
  END IF;
  IF to_regclass('public.kb_import_records') IS NOT NULL AND to_regclass('public.kb_offers') IS NOT NULL THEN
    LOCK TABLE public.kb_import_records IN SHARE MODE;
    SELECT count(*) INTO offer_count FROM (
      SELECT o.id FROM public.kb_import_records AS r
        JOIN public.kb_offers AS o ON o.id = r.offer_id_a AND o.last_seen = r.offer_stamp
       WHERE r.offer_id_a IS NOT NULL
      UNION
      SELECT o.id FROM public.kb_import_records AS r
        JOIN public.kb_offers AS o ON o.id = r.offer_id_b AND o.last_seen = r.offer_stamp
       WHERE r.offer_id_b IS NOT NULL
    ) AS own;
    IF offer_count > 0 THEN
      RAISE EXCEPTION '059 rollback: % imported offer row(s) stand; the import job takes them down first (SITTING_059.md)',
        offer_count;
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
