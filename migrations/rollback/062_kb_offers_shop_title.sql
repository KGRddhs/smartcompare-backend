-- Rollback for migration 062_kb_offers_shop_title.sql (KB-TITLE)
--
-- It drops the three columns with their checks and the texts in them. Every
-- other column and every row stays. After 062 is applied again, only prices
-- that a shop still shows are filled again: the texts of older prices and of
-- pages that are gone are lost for good.
--
-- Run it while no job writes prices, and with ENABLE_KB_SHOP_TITLE not on
-- "apply" on any service (once code reads that name): the columns that such a
-- service would send are gone after it. The same holds for every function that
-- names one of the three columns by then: its older form is put back first.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE IF EXISTS public.kb_offers
DROP COLUMN IF EXISTS shop_title,
DROP COLUMN IF EXISTS shop_option,
DROP COLUMN IF EXISTS shop_brand;

NOTIFY pgrst, 'reload schema';

COMMIT;
