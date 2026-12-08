-- Rollback for migration 056_ck0a_safe_ground.sql (CK0a SAFE GROUND)
--
-- DESTRUCTIVE in form: it drops the three CK0a tables and puts the eight 045
-- foreign keys back to ON DELETE CASCADE.
-- It REFUSES to run (the DO block below raises and nothing changes) while any
-- of the three tables holds a row, so it never deletes data. Run it only on a
-- ruled rollback, after the data is exported and emptied. After it, deleting
-- a product, variant or merchant again deletes the rows under it. Then run
-- the check docs/investigations/2026-12-08-ck0a/APPLY_056_CHECK.sql and expect
-- the BEFORE values.

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $refuse$
DECLARE
  held boolean;
BEGIN
  IF to_regclass('public.kb_product_redirects') IS NOT NULL THEN
    EXECUTE 'SELECT EXISTS (SELECT 1 FROM public.kb_product_redirects)' INTO held;
    IF held THEN
      RAISE EXCEPTION '056 rollback refused: kb_product_redirects holds rows';
    END IF;
  END IF;
  IF to_regclass('public.kb_merge_log') IS NOT NULL THEN
    EXECUTE 'SELECT EXISTS (SELECT 1 FROM public.kb_merge_log)' INTO held;
    IF held THEN
      RAISE EXCEPTION '056 rollback refused: kb_merge_log holds rows';
    END IF;
  END IF;
  IF to_regclass('public.kb_before_values') IS NOT NULL THEN
    EXECUTE 'SELECT EXISTS (SELECT 1 FROM public.kb_before_values)' INTO held;
    IF held THEN
      RAISE EXCEPTION '056 rollback refused: kb_before_values holds rows';
    END IF;
  END IF;
END
$refuse$;

DROP TABLE IF EXISTS public.kb_product_redirects;
DROP TABLE IF EXISTS public.kb_before_values;
DROP TABLE IF EXISTS public.kb_merge_log;

ALTER TABLE public.kb_variants DROP CONSTRAINT IF EXISTS kb_variants_product_id_fkey;
ALTER TABLE public.kb_variants
  ADD CONSTRAINT kb_variants_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_variants VALIDATE CONSTRAINT kb_variants_product_id_fkey;

ALTER TABLE public.kb_offers DROP CONSTRAINT IF EXISTS kb_offers_variant_id_fkey;
ALTER TABLE public.kb_offers
  ADD CONSTRAINT kb_offers_variant_id_fkey FOREIGN KEY (variant_id)
  REFERENCES public.kb_variants (id) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_offers VALIDATE CONSTRAINT kb_offers_variant_id_fkey;

ALTER TABLE public.kb_offers DROP CONSTRAINT IF EXISTS kb_offers_merchant_id_fkey;
ALTER TABLE public.kb_offers
  ADD CONSTRAINT kb_offers_merchant_id_fkey FOREIGN KEY (merchant_id)
  REFERENCES public.kb_merchants (host) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_offers VALIDATE CONSTRAINT kb_offers_merchant_id_fkey;

ALTER TABLE public.kb_images DROP CONSTRAINT IF EXISTS kb_images_product_id_fkey;
ALTER TABLE public.kb_images
  ADD CONSTRAINT kb_images_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_images VALIDATE CONSTRAINT kb_images_product_id_fkey;

ALTER TABLE public.kb_images DROP CONSTRAINT IF EXISTS kb_images_variant_id_fkey;
ALTER TABLE public.kb_images
  ADD CONSTRAINT kb_images_variant_id_fkey FOREIGN KEY (variant_id)
  REFERENCES public.kb_variants (id) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_images VALIDATE CONSTRAINT kb_images_variant_id_fkey;

ALTER TABLE public.kb_specs DROP CONSTRAINT IF EXISTS kb_specs_product_id_fkey;
ALTER TABLE public.kb_specs
  ADD CONSTRAINT kb_specs_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_specs VALIDATE CONSTRAINT kb_specs_product_id_fkey;

ALTER TABLE public.kb_reviews DROP CONSTRAINT IF EXISTS kb_reviews_product_id_fkey;
ALTER TABLE public.kb_reviews
  ADD CONSTRAINT kb_reviews_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_reviews VALIDATE CONSTRAINT kb_reviews_product_id_fkey;

ALTER TABLE public.kb_feedback DROP CONSTRAINT IF EXISTS kb_feedback_product_id_fkey;
ALTER TABLE public.kb_feedback
  ADD CONSTRAINT kb_feedback_product_id_fkey FOREIGN KEY (product_id)
  REFERENCES public.kb_products (id) ON DELETE CASCADE NOT VALID;
ALTER TABLE public.kb_feedback VALIDATE CONSTRAINT kb_feedback_product_id_fkey;

DO $assert$
DECLARE
  n_all integer;
  n_cascade integer;
BEGIN
  SELECT count(*), count(*) FILTER (WHERE c.confdeltype = 'c' AND c.convalidated)
    INTO n_all, n_cascade
    FROM pg_catalog.pg_constraint AS c
    JOIN pg_catalog.pg_class AS p ON p.oid = c.confrelid
    JOIN pg_catalog.pg_namespace AS n ON n.oid = p.relnamespace
   WHERE c.contype = 'f'
     AND n.nspname = 'public'
     AND left(p.relname, 3) = 'kb_';
  IF n_all <> 8 OR n_cascade <> 8 THEN
    RAISE EXCEPTION '056 rollback assert: % keys into kb_* tables, % validated cascades; 8 and 8 expected',
      n_all, n_cascade;
  END IF;
  IF to_regclass('public.kb_merge_log') IS NOT NULL
     OR to_regclass('public.kb_product_redirects') IS NOT NULL
     OR to_regclass('public.kb_before_values') IS NOT NULL THEN
    RAISE EXCEPTION '056 rollback assert: a CK0a table is still there';
  END IF;
END
$assert$;

COMMIT;
