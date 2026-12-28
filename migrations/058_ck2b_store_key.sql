-- Migration 058 (CK2b-P2 STORE KEY): the store key beside today's ids.
--
-- WHAT IT DOES (no row is written, moved or deleted):
--   S1  public.kb_product_keys: one row per (product id, key version): the
--       parser's outcome for that product's stored brand and name and, when
--       keyed, its store key and its prefix (category, house, core). Today's
--       ids stay the ids; the key is a lookup. Several products may hold one
--       key (a join group): the key is NOT unique. No foreign key (the kb_gaps
--       pattern), so the 056 counts of foreign keys into kb_* tables stay as
--       they are.
--
-- Service role only (the 045 pattern): row level security on with no policy;
-- REVOKE ALL from PUBLIC, anon, authenticated and service_role, then GRANT
-- SELECT, INSERT, UPDATE, DELETE to service_role. No user, device or address
-- column.
--
-- MERGING THIS CHANGES NOTHING IN PRODUCTION: the file is written, not
-- applied, and the only code that names the new table is the hand-run key
-- backfill (scripts/kb_key_backfill.py), off by default.
-- APPLY: by the owner in his own browser sign-in, in one sitting with the
-- relay, after migration 056's sitting; before it, the relay's helper runs
-- this file and its rollback on a real PostgreSQL with invented rows. Never
-- between 03:30 and 06:15 local time, never while a job that writes kb_*
-- tables runs. Re-running the file gives the same end state.
-- CHECK (before and after): docs/investigations/2026-12-15-ck2b-p2/APPLY_058_CHECK.sql
-- SITTING: docs/investigations/2026-12-15-ck2b-p2/SITTING_058.md
-- ROLLBACK: migrations/rollback/058_ck2b_store_key.sql

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $guard$
BEGIN
  IF current_setting('server_version_num')::int < 150000 THEN
    RAISE EXCEPTION '058 guard: PostgreSQL 15 or later is needed';
  END IF;
  IF to_regclass('public.kb_products') IS NULL THEN
    RAISE EXCEPTION '058 guard: public.kb_products is missing (045 first)';
  END IF;
  IF to_regclass('public.kb_product_redirects') IS NULL THEN
    RAISE EXCEPTION '058 guard: migration 056 is not applied';
  END IF;
END
$guard$;

CREATE TABLE IF NOT EXISTS public.kb_product_keys (
    product_id text NOT NULL CHECK (
        char_length(product_id) BETWEEN 14 AND 512 AND left(product_id, 11) = 'fragrances|'
    ),
    key_version text NOT NULL CHECK (key_version ~ '^k[0-9]{1,3}$'),
    outcome text NOT NULL CHECK (outcome IN (
        'keyed', 'copy_waits', 'too_long', 'not_text', 'placeholder', 'non_latin_title',
        'no_house', 'no_core', 'fault'
    )),
    store_key text CHECK (
        store_key IS NULL OR (char_length(store_key) BETWEEN 14 AND 512 AND left(store_key, 11) = 'fragrances|')
    ),
    key_prefix text CHECK (
        key_prefix IS NULL OR (char_length(key_prefix) BETWEEN 14 AND 512 AND left(key_prefix, 11) = 'fragrances|')
    ),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT kb_product_keys_pkey PRIMARY KEY (product_id, key_version),
    CONSTRAINT kb_product_keys_keyed CHECK ((outcome = 'keyed') = (store_key IS NOT NULL)),
    CONSTRAINT kb_product_keys_prefix_only_keyed CHECK ((outcome = 'keyed') = (key_prefix IS NOT NULL)),
    CONSTRAINT kb_product_keys_prefix_of_key CHECK (
        store_key IS NULL OR (
            key_prefix IS NOT NULL AND left(store_key, char_length(key_prefix) + 1) = key_prefix || '|'
        )
    )
);

CREATE INDEX IF NOT EXISTS idx_kb_product_keys_store_key
    ON public.kb_product_keys (key_version, store_key) WHERE store_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_kb_product_keys_prefix
    ON public.kb_product_keys (key_version, key_prefix) WHERE key_prefix IS NOT NULL;

CREATE OR REPLACE TRIGGER kb_product_keys_set_updated_at
BEFORE UPDATE ON public.kb_product_keys
FOR EACH ROW EXECUTE FUNCTION public.kb_set_updated_at();

ALTER TABLE public.kb_product_keys ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.kb_product_keys FROM PUBLIC, anon, authenticated, service_role;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.kb_product_keys TO service_role;

COMMENT ON TABLE public.kb_product_keys IS
'CK2b-P2: the store key of each kb_products row, one row per key version, a lookup beside the id. Derived rows only. Service role only.';

DO $assert$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_class AS c
      JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND c.relname = 'kb_product_keys' AND c.relrowsecurity
  ) THEN
    RAISE EXCEPTION '058 assert: kb_product_keys is missing or has row level security off';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.pg_constraint AS c
     WHERE c.contype = 'f' AND c.conrelid = 'public.kb_product_keys'::regclass
  ) THEN
    RAISE EXCEPTION '058 assert: kb_product_keys holds a foreign key';
  END IF;
  IF EXISTS (
    SELECT 1 FROM unnest(ARRAY['anon', 'authenticated']) AS r (rol)
     WHERE has_table_privilege(r.rol, 'public.kb_product_keys', 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
  ) THEN
    RAISE EXCEPTION '058 assert: an app role holds a privilege on kb_product_keys';
  END IF;
END
$assert$;

COMMIT;
