-- Migration 056 (CK0a SAFE GROUND): the first unit of the catalogue chain.
--
-- WHAT IT DOES (no row is written, moved or deleted):
--   S1  the eight foreign keys of 045 that point at a kb_* table change from
--       ON DELETE CASCADE to ON DELETE RESTRICT: each is dropped and re-added
--       under its old name NOT VALID, then validated. After this, deleting a
--       product, variant or merchant that still has rows under it fails
--       instead of deleting those rows. No code deletes such a parent row.
--   S2  public.kb_merge_log: one row per merge or undo of two products.
--       Append only (service_role may SELECT and INSERT).
--   S3  public.kb_product_redirects: one row per merged-away product, naming
--       the product that stands for it and the merge row. A merge is a
--       redirect only: the losing product, its variants and offers stay where
--       they are; undo deletes one redirect row and logs one undo row. One
--       hop only: a redirect target is never itself redirected (a writer
--       rule of the units that merge; the check counts chains).
--   S4  public.kb_before_values: the old value of each field a later data
--       rewrite changes, one row per (run, table, row, column). Append only.
--       Never for kb_feedback (its pseudonymous device keys keep their own
--       deletion paths).
--
-- Service role only (the 045 pattern): row level security on with no policy,
-- so the anon and authenticated roles are refused; REVOKE ALL from PUBLIC,
-- anon, authenticated and service_role, then GRANT to service_role. No user,
-- device or address column (the 043 fence sees none).
--
-- The guard refuses to start unless each of the eight keys is as 045 left it
-- (column, parent, ON UPDATE NO ACTION, not deferrable, delete rule cascade
-- or already restrict), and refuses a half state (a new table present while a
-- key is still a cascade). It does not compare the columns of a new table
-- that already exists: the check's K02 BEFORE (no such table) is the STOP.
--
-- MERGING THIS CHANGES NOTHING IN PRODUCTION: the file is written, not
-- applied, and no code reads or writes the new tables.
-- APPLY: by the owner in his own browser sign-in, in one sitting with the
-- relay: the check BEFORE, the snapshot of the kb_* tables outside the
-- database, the paste and the sha256 check of the editor text, one Run of the
-- whole text, the check AFTER. Never between 03:30 and 06:15 local time,
-- never while a job that writes kb_* tables runs. Re-running the file gives
-- the same end state.
-- CHECK (before and after): docs/investigations/2026-12-08-ck0a/APPLY_056_CHECK.sql
-- SITTING: docs/investigations/2026-12-08-ck0a/SITTING_056.md
-- ROLLBACK: migrations/rollback/056_ck0a_safe_ground.sql

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $guard$
DECLARE
  missing text;
BEGIN
  IF current_setting('server_version_num')::int < 150000 THEN
    RAISE EXCEPTION '056 guard: PostgreSQL 15 or later is needed';
  END IF;
  SELECT string_agg(o.obj, ', ')
    INTO missing
    FROM unnest(ARRAY[
      'public.kb_merchants', 'public.kb_products', 'public.kb_variants',
      'public.kb_offers', 'public.kb_images', 'public.kb_specs',
      'public.kb_reviews', 'public.kb_feedback'
    ]) AS o (obj)
   WHERE to_regclass(o.obj) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION '056 guard: missing relation(s): %', missing;
  END IF;
  SELECT string_agg(e.conname, ', ')
    INTO missing
    FROM (VALUES
      ('kb_variants_product_id_fkey', 'kb_variants', 'product_id', 'kb_products'),
      ('kb_offers_variant_id_fkey', 'kb_offers', 'variant_id', 'kb_variants'),
      ('kb_offers_merchant_id_fkey', 'kb_offers', 'merchant_id', 'kb_merchants'),
      ('kb_images_product_id_fkey', 'kb_images', 'product_id', 'kb_products'),
      ('kb_images_variant_id_fkey', 'kb_images', 'variant_id', 'kb_variants'),
      ('kb_specs_product_id_fkey', 'kb_specs', 'product_id', 'kb_products'),
      ('kb_reviews_product_id_fkey', 'kb_reviews', 'product_id', 'kb_products'),
      ('kb_feedback_product_id_fkey', 'kb_feedback', 'product_id', 'kb_products')
    ) AS e (conname, child, col, parent)
   WHERE NOT EXISTS (
     SELECT 1
       FROM pg_catalog.pg_constraint AS c
       JOIN pg_catalog.pg_attribute AS a
         ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
      WHERE c.conname = e.conname
        AND c.contype = 'f'
        AND c.conrelid = ('public.' || e.child)::regclass
        AND c.confrelid = ('public.' || e.parent)::regclass
        AND array_length(c.conkey, 1) = 1
        AND a.attname = e.col
        AND c.confdeltype IN ('c', 'r')
        AND c.confupdtype = 'a'
        AND NOT c.condeferrable
   );
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION '056 guard: foreign key(s) not as 045 left them: %', missing;
  END IF;
  IF (
    to_regclass('public.kb_merge_log') IS NOT NULL
    OR to_regclass('public.kb_product_redirects') IS NOT NULL
    OR to_regclass('public.kb_before_values') IS NOT NULL
  ) AND EXISTS (
    SELECT 1
      FROM pg_catalog.pg_constraint AS c
     WHERE c.contype = 'f'
       AND c.confdeltype = 'c'
       AND c.conname IN (
         'kb_variants_product_id_fkey', 'kb_offers_variant_id_fkey',
         'kb_offers_merchant_id_fkey', 'kb_images_product_id_fkey',
         'kb_images_variant_id_fkey', 'kb_specs_product_id_fkey',
         'kb_reviews_product_id_fkey', 'kb_feedback_product_id_fkey'
       )
  ) THEN
    RAISE EXCEPTION '056 guard: a CK0a table exists while a 045 key is still a cascade (half state)';
  END IF;
  IF EXISTS (
    SELECT 1
      FROM pg_catalog.pg_constraint AS c
      JOIN pg_catalog.pg_class AS p ON p.oid = c.confrelid
      JOIN pg_catalog.pg_namespace AS n ON n.oid = p.relnamespace
     WHERE c.contype = 'f'
       AND n.nspname = 'public'
       AND left(p.relname, 3) = 'kb_'
       AND c.conname NOT IN (
         'kb_variants_product_id_fkey', 'kb_offers_variant_id_fkey',
         'kb_offers_merchant_id_fkey', 'kb_images_product_id_fkey',
         'kb_images_variant_id_fkey', 'kb_specs_product_id_fkey',
         'kb_reviews_product_id_fkey', 'kb_feedback_product_id_fkey',
         'kb_merge_log_winner_fkey', 'kb_merge_log_loser_fkey',
         'kb_merge_log_undoes_fkey', 'kb_product_redirects_from_fkey',
         'kb_product_redirects_to_fkey', 'kb_product_redirects_merge_fkey'
       )
  ) THEN
    RAISE EXCEPTION '056 guard: a foreign key into a kb_* table that this file does not know';
  END IF;
END
$guard$;

-- S1: every cascade to restrict (045 lines 152, 170, 171, 204, 205, 230, 254, 304).
ALTER TABLE public.kb_variants DROP CONSTRAINT kb_variants_product_id_fkey;
ALTER TABLE public.kb_variants
  ADD CONSTRAINT kb_variants_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_variants VALIDATE CONSTRAINT kb_variants_product_id_fkey;

ALTER TABLE public.kb_offers DROP CONSTRAINT kb_offers_variant_id_fkey;
ALTER TABLE public.kb_offers
  ADD CONSTRAINT kb_offers_variant_id_fkey FOREIGN KEY (variant_id)
  REFERENCES public.kb_variants (id) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_offers VALIDATE CONSTRAINT kb_offers_variant_id_fkey;

ALTER TABLE public.kb_offers DROP CONSTRAINT kb_offers_merchant_id_fkey;
ALTER TABLE public.kb_offers
  ADD CONSTRAINT kb_offers_merchant_id_fkey FOREIGN KEY (merchant_id)
  REFERENCES public.kb_merchants (host) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_offers VALIDATE CONSTRAINT kb_offers_merchant_id_fkey;

ALTER TABLE public.kb_images DROP CONSTRAINT kb_images_product_id_fkey;
ALTER TABLE public.kb_images
  ADD CONSTRAINT kb_images_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_images VALIDATE CONSTRAINT kb_images_product_id_fkey;

ALTER TABLE public.kb_images DROP CONSTRAINT kb_images_variant_id_fkey;
ALTER TABLE public.kb_images
  ADD CONSTRAINT kb_images_variant_id_fkey FOREIGN KEY (variant_id)
  REFERENCES public.kb_variants (id) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_images VALIDATE CONSTRAINT kb_images_variant_id_fkey;

ALTER TABLE public.kb_specs DROP CONSTRAINT kb_specs_product_id_fkey;
ALTER TABLE public.kb_specs
  ADD CONSTRAINT kb_specs_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_specs VALIDATE CONSTRAINT kb_specs_product_id_fkey;

ALTER TABLE public.kb_reviews DROP CONSTRAINT kb_reviews_product_id_fkey;
ALTER TABLE public.kb_reviews
  ADD CONSTRAINT kb_reviews_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_reviews VALIDATE CONSTRAINT kb_reviews_product_id_fkey;

ALTER TABLE public.kb_feedback DROP CONSTRAINT kb_feedback_product_id_fkey;
ALTER TABLE public.kb_feedback
  ADD CONSTRAINT kb_feedback_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE RESTRICT NOT VALID;
ALTER TABLE public.kb_feedback VALIDATE CONSTRAINT kb_feedback_product_id_fkey;

-- S2: the merge log.
CREATE TABLE IF NOT EXISTS public.kb_merge_log (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind text NOT NULL CHECK (kind IN ('merge', 'undo')),
    winner_product_id text NOT NULL,
    loser_product_id text NOT NULL,
    merge_rule text NOT NULL CHECK (merge_rule ~ '^[a-z][a-z0-9_]{0,63}$'),
    undoes uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT kb_merge_log_winner_fkey FOREIGN KEY (winner_product_id)
        REFERENCES public.kb_products (id) ON DELETE RESTRICT,
    CONSTRAINT kb_merge_log_loser_fkey FOREIGN KEY (loser_product_id)
        REFERENCES public.kb_products (id) ON DELETE RESTRICT,
    CONSTRAINT kb_merge_log_undoes_fkey FOREIGN KEY (undoes)
        REFERENCES public.kb_merge_log (id) ON DELETE RESTRICT,
    CONSTRAINT kb_merge_log_two_products CHECK (winner_product_id <> loser_product_id),
    CONSTRAINT kb_merge_log_undo_names_merge CHECK ((kind = 'undo') = (undoes IS NOT NULL)),
    CONSTRAINT kb_merge_log_undo_once UNIQUE (undoes),
    CONSTRAINT kb_merge_log_id_pair UNIQUE (id, winner_product_id, loser_product_id)
);

CREATE INDEX IF NOT EXISTS idx_kb_merge_log_winner ON public.kb_merge_log (winner_product_id);
CREATE INDEX IF NOT EXISTS idx_kb_merge_log_loser ON public.kb_merge_log (loser_product_id);

-- S3: the product redirects (one hop; the redirect names its merge row and its pair).
CREATE TABLE IF NOT EXISTS public.kb_product_redirects (
    from_product_id text PRIMARY KEY,
    to_product_id text NOT NULL,
    merge_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT kb_product_redirects_from_fkey FOREIGN KEY (from_product_id)
        REFERENCES public.kb_products (id) ON DELETE RESTRICT,
    CONSTRAINT kb_product_redirects_to_fkey FOREIGN KEY (to_product_id)
        REFERENCES public.kb_products (id) ON DELETE RESTRICT,
    CONSTRAINT kb_product_redirects_merge_fkey FOREIGN KEY (merge_id, to_product_id, from_product_id)
        REFERENCES public.kb_merge_log (id, winner_product_id, loser_product_id) ON DELETE RESTRICT,
    CONSTRAINT kb_product_redirects_not_self CHECK (from_product_id <> to_product_id),
    CONSTRAINT kb_product_redirects_one_merge UNIQUE (merge_id)
);

CREATE INDEX IF NOT EXISTS idx_kb_product_redirects_to ON public.kb_product_redirects (to_product_id);

-- S4: the before-values of a data rewrite (old_value is jsonb; SQL NULL is stored as 'null').
CREATE TABLE IF NOT EXISTS public.kb_before_values (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_label text NOT NULL CHECK (run_label ~ '^[a-z0-9][a-z0-9_.:-]{0,63}$'),
    table_name text NOT NULL CHECK (table_name ~ '^kb_[a-z][a-z0-9_]{0,59}$' AND table_name <> 'kb_feedback'),
    row_key text NOT NULL CHECK (char_length(row_key) BETWEEN 1 AND 600),
    column_name text NOT NULL CHECK (column_name ~ '^[a-z][a-z0-9_]{0,62}$'),
    old_value jsonb NOT NULL,
    captured_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT kb_before_values_one_field UNIQUE (run_label, table_name, row_key, column_name)
);

ALTER TABLE public.kb_merge_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kb_product_redirects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kb_before_values ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.kb_merge_log FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON TABLE public.kb_product_redirects FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON TABLE public.kb_before_values FROM PUBLIC, anon, authenticated, service_role;

GRANT SELECT, INSERT ON TABLE public.kb_merge_log TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.kb_product_redirects TO service_role;
GRANT SELECT, INSERT ON TABLE public.kb_before_values TO service_role;

COMMENT ON TABLE public.kb_merge_log IS
'CK0a: one row per merge or undo of two kb_products rows. Append only. No user data. Service role only.';
COMMENT ON TABLE public.kb_product_redirects IS
'CK0a: a merged-away product points at the product that stands for it. Undo deletes the row. Service role only.';
COMMENT ON TABLE public.kb_before_values IS
'CK0a: old field values kept before a data rewrite (never kb_feedback). Append only. Service role only.';

DO $assert$
DECLARE
  n_fk integer;
BEGIN
  SELECT count(*)
    INTO n_fk
    FROM pg_catalog.pg_constraint AS c
    JOIN pg_catalog.pg_class AS p ON p.oid = c.confrelid
    JOIN pg_catalog.pg_namespace AS n ON n.oid = p.relnamespace
   WHERE c.contype = 'f'
     AND n.nspname = 'public'
     AND left(p.relname, 3) = 'kb_';
  IF n_fk <> 14 THEN
    RAISE EXCEPTION '056 assert: % foreign keys point at kb_* tables, 14 expected', n_fk;
  END IF;
  IF EXISTS (
    SELECT 1
      FROM pg_catalog.pg_constraint AS c
      JOIN pg_catalog.pg_class AS p ON p.oid = c.confrelid
      JOIN pg_catalog.pg_namespace AS n ON n.oid = p.relnamespace
     WHERE c.contype = 'f'
       AND n.nspname = 'public'
       AND left(p.relname, 3) = 'kb_'
       AND (c.confdeltype <> 'r' OR NOT c.convalidated)
  ) THEN
    RAISE EXCEPTION '056 assert: a foreign key into a kb_* table is not a validated RESTRICT';
  END IF;
  IF EXISTS (
    SELECT 1
      FROM pg_catalog.pg_class AS c
     WHERE c.oid IN (
       'public.kb_merge_log'::regclass,
       'public.kb_product_redirects'::regclass,
       'public.kb_before_values'::regclass
     )
       AND NOT c.relrowsecurity
  ) THEN
    RAISE EXCEPTION '056 assert: a CK0a table has row level security off';
  END IF;
  IF EXISTS (
    SELECT 1
      FROM pg_catalog.pg_policies AS p
     WHERE p.schemaname = 'public'
       AND p.tablename IN ('kb_merge_log', 'kb_product_redirects', 'kb_before_values')
  ) THEN
    RAISE EXCEPTION '056 assert: a CK0a table has a policy';
  END IF;
  IF EXISTS (
    SELECT 1
      FROM unnest(ARRAY[
        'public.kb_merge_log', 'public.kb_product_redirects', 'public.kb_before_values'
      ]) AS t (tbl)
     CROSS JOIN unnest(ARRAY['anon', 'authenticated']) AS r (rol)
     WHERE has_table_privilege(r.rol, t.tbl, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
  ) THEN
    RAISE EXCEPTION '056 assert: an app role holds a privilege on a CK0a table';
  END IF;
END
$assert$;

COMMIT;
