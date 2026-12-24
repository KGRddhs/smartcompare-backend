-- Migration 062 (KB-TITLE): the shop's own words beside each stored price.
--
-- WHAT IT DOES (no row is written, moved or deleted):
--   C1  public.kb_offers gains three text columns, empty (NULL) in every row
--       and without a default:
--         shop_title   the product title as the shop wrote it at the last
--                      reading, 1 to 512 characters
--         shop_option  the title of the option that this price belongs to,
--                      where a page sells several, 1 to 256 characters
--         shop_brand   the brand text that the shop gave, before any house
--                      table, 1 to 128 characters
--       A text is stored whole or not at all: the checks count its characters
--       and nothing here cuts one. An empty field says only that no text is
--       stored, never that the shop has none.
--
-- RIGHTS: the columns carry none of their own; the table keeps the rights that
-- 045 gave it (service_role only, row level security on, no policy). The
-- assert refuses to commit when anon or authenticated could read or write one.
--
-- WHO SEES THEM: the view kb_offers_latest names its columns and stays as it
-- is. The function kb_product_card gives back whole rows, so its answer gains
-- the three names; service_role alone may call it.
--
-- MERGING THIS CHANGES NOTHING IN PRODUCTION: the file is written, not
-- applied, and no code reads or writes the new columns.
-- APPLY: by the owner, from the owner's own browser sign-in, in one sitting
-- with the operator; before it, the file and its rollback run on a real
-- PostgreSQL with invented rows. It needs 045 only.
-- Never between 03:30 and 06:15 local time, never while a job that writes
-- kb_* tables runs: the file holds the table's lock for a moment, and stops
-- after five seconds when it does not get it. While it waits for the lock, new
-- reads of the table wait behind it.
-- Re-running the file gives the same end state.
-- CHECK (before and after): docs/investigations/2026-12-24-kb-title/APPLY_062_CHECK.sql
-- SITTING: docs/investigations/2026-12-24-kb-title/SITTING_062.md
-- ROLLBACK: migrations/rollback/062_kb_offers_shop_title.sql

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $guard$
BEGIN
  IF current_setting('server_version_num')::int < 150000 THEN
    RAISE EXCEPTION '062 guard: PostgreSQL 15 or later is needed';
  END IF;
  IF to_regclass('public.kb_offers') IS NULL THEN
    RAISE EXCEPTION '062 guard: public.kb_offers is missing (045 first)';
  END IF;
END
$guard$;

ALTER TABLE public.kb_offers
ADD COLUMN IF NOT EXISTS shop_title text
CONSTRAINT kb_offers_shop_title_len CHECK (
    shop_title IS NULL OR char_length(shop_title) BETWEEN 1 AND 512
),
ADD COLUMN IF NOT EXISTS shop_option text
CONSTRAINT kb_offers_shop_option_len CHECK (
    shop_option IS NULL OR char_length(shop_option) BETWEEN 1 AND 256
),
ADD COLUMN IF NOT EXISTS shop_brand text
CONSTRAINT kb_offers_shop_brand_len CHECK (
    shop_brand IS NULL OR char_length(shop_brand) BETWEEN 1 AND 128
);

COMMENT ON COLUMN public.kb_offers.shop_title IS
'KB-TITLE: the product title as the shop wrote it at the last reading, cleaned. NULL: no text stored (not read yet, none given, or too long). Service role only.';
COMMENT ON COLUMN public.kb_offers.shop_option IS
'KB-TITLE: the title of this price''s option at the last reading, cleaned. NULL: no text stored (not read yet, none given, or too long). Service role only.';
COMMENT ON COLUMN public.kb_offers.shop_brand IS
'KB-TITLE: the brand text of the shop at the last reading, before any house table. NULL: no text stored (not read yet, none given, or too long). Service role only.';

DO $assert$
DECLARE
  c_texts CONSTANT text[] := ARRAY['shop_title', 'shop_option', 'shop_brand'];
BEGIN
  IF (
    SELECT count(*) FROM pg_catalog.pg_attribute AS a
     WHERE a.attrelid = 'public.kb_offers'::regclass AND a.attname::text = ANY (c_texts)
       AND a.atttypid = 'text'::regtype AND NOT a.attnotnull AND NOT a.atthasdef AND NOT a.attisdropped
  ) <> 3 THEN
    RAISE EXCEPTION '062 assert: the three columns are not there as empty text columns';
  END IF;
  IF (
    SELECT count(*) FROM pg_catalog.pg_constraint AS c
     WHERE c.conrelid = 'public.kb_offers'::regclass AND c.contype = 'c' AND c.convalidated
       AND c.conname::text IN (
         'kb_offers_shop_title_len', 'kb_offers_shop_option_len', 'kb_offers_shop_brand_len'
       )
  ) <> 3 THEN
    RAISE EXCEPTION '062 assert: a length check is missing';
  END IF;
  IF EXISTS (
    SELECT 1 FROM unnest(ARRAY['anon', 'authenticated']) AS r (rol) CROSS JOIN unnest(c_texts) AS t (col)
     WHERE has_column_privilege(r.rol, 'public.kb_offers', t.col, 'SELECT, INSERT, UPDATE, REFERENCES')
  ) THEN
    RAISE EXCEPTION '062 assert: an app role holds a privilege on a new column';
  END IF;
END
$assert$;

NOTIFY pgrst, 'reload schema';

COMMIT;
