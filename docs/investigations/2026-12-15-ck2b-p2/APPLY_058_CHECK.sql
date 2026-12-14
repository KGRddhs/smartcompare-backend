-- CK2b-P2 CHECK (migrations/058_ck2b_store_key.sql). Read-only: catalog facts
-- and one row count. It prints no row content: names, true or false values
-- and counts only. ONE statement, so one Run shows one grid with the columns
-- section, object, fact, value.
-- Run it ONCE BEFORE the apply and ONCE AFTER (and after a rollback, and
-- whenever the outcome of a Run is unknown).
--
-- Sections (BEFORE / AFTER / STOP; any STOP before the apply: send the grid
-- back, apply nothing):
--   K01 server: version_at_least_150000. BEFORE true; STOP on false.
--   K02 ck0a_applied: kb_product_redirects present. BEFORE true; STOP on false.
--   K03 key_table: present. BEFORE false (STOP on true: a table of that name
--       exists and the file would not compare its columns). AFTER true, and
--       row_security true, policies 0, rows 0.
--   K04 app_roles: anon_holds_any and authenticated_holds_any (any of the
--       seven table privileges). AFTER false and false.
--   K05 service_role: holds_select, holds_insert, holds_update, holds_delete,
--       holds_truncate, holds_references, holds_trigger. AFTER true, true,
--       true, true, false, false, false.
--   K06 constraints: kind_p 1, kind_c 8, kind_f 0, kind_u 0, and the four
--       named constraints present true.
--   K07 indexes: both partial indexes present_and_partial true.
--   K08 trigger: kb_product_keys_set_updated_at present true.
--   K09 kb_foreign_keys: foreign keys into public kb_* tables. BEFORE and
--       AFTER 14 (migration 056's count; 058 adds none). STOP on another value.

WITH kb_rel AS (
  SELECT
    c.oid,
    c.relname,
    c.relrowsecurity
  FROM pg_catalog.pg_class AS c
  INNER JOIN pg_catalog.pg_namespace AS n ON c.relnamespace = n.oid
  WHERE n.nspname = 'public'
    AND c.relkind = 'r'
    AND left(c.relname, 3) = 'kb_'
),

key_rel AS (
  SELECT
    kr.oid,
    kr.relname,
    kr.relrowsecurity
  FROM kb_rel AS kr
  WHERE kr.relname = 'kb_product_keys'
),

grid AS (
  -- K01
  SELECT
    'K01 server' AS section,
    'server' AS object,
    'version_at_least_150000' AS fact,
    (current_setting('server_version_num')::int >= 150000)::text AS value
  UNION ALL
  -- K02
  SELECT
    'K02 ck0a_applied',
    'kb_product_redirects',
    'present',
    (to_regclass('public.kb_product_redirects') IS NOT NULL)::text
  UNION ALL
  -- K03
  SELECT
    'K03 key_table',
    'kb_product_keys',
    'present',
    (EXISTS (SELECT 1 FROM key_rel))::text
  UNION ALL
  SELECT 'K03 key_table', kr.relname::text, 'row_security', kr.relrowsecurity::text
  FROM key_rel AS kr
  UNION ALL
  SELECT
    'K03 key_table',
    kr.relname::text,
    'policies',
    (
      SELECT count(*) FROM pg_catalog.pg_policies AS p
      WHERE p.schemaname = 'public' AND p.tablename = kr.relname
    )::text
  FROM key_rel AS kr
  UNION ALL
  SELECT
    'K03 key_table',
    kr.relname::text,
    'rows',
    (xpath('/row/n/text()', query_to_xml(
      format('SELECT count(*) AS n FROM public.%I', kr.relname), false, true, ''
    )))[1]::text
  FROM key_rel AS kr
  UNION ALL
  -- K04
  SELECT
    'K04 app_roles',
    kr.relname::text,
    ar.rname || '_holds_any',
    pg_catalog.has_table_privilege(ar.rname, kr.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')::text
  FROM key_rel AS kr
  CROSS JOIN (VALUES ('anon'), ('authenticated')) AS ar (rname)
  UNION ALL
  -- K05
  SELECT
    'K05 service_role',
    kr.relname::text,
    'holds_' || lower(pv.priv),
    pg_catalog.has_table_privilege('service_role', kr.oid, pv.priv)::text
  FROM key_rel AS kr
  CROSS JOIN (
    VALUES ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')
  ) AS pv (priv)
  UNION ALL
  -- K06
  SELECT
    'K06 constraints',
    kr.relname::text,
    'kind_' || k.kind,
    (
      SELECT count(*) FROM pg_catalog.pg_constraint AS con
      WHERE con.conrelid = kr.oid AND con.contype::text = k.kind
    )::text
  FROM key_rel AS kr
  CROSS JOIN (VALUES ('p'), ('c'), ('f'), ('u')) AS k (kind)
  UNION ALL
  SELECT
    'K06 constraints',
    nm.conname,
    'present',
    (EXISTS (
      SELECT 1 FROM pg_catalog.pg_constraint AS con
      WHERE con.conrelid = kr.oid AND con.conname = nm.conname
    ))::text
  FROM key_rel AS kr
  CROSS JOIN (
    VALUES ('kb_product_keys_pkey'), ('kb_product_keys_keyed'),
    ('kb_product_keys_prefix_only_keyed'), ('kb_product_keys_prefix_of_key')
  ) AS nm (conname)
  UNION ALL
  -- K07
  SELECT
    'K07 indexes',
    nm.idx,
    'present_and_partial',
    (EXISTS (
      SELECT 1 FROM pg_catalog.pg_index AS i
      INNER JOIN pg_catalog.pg_class AS ic ON i.indexrelid = ic.oid
      WHERE i.indrelid = kr.oid AND ic.relname = nm.idx
        AND i.indpred IS NOT NULL AND NOT i.indisunique
    ))::text
  FROM key_rel AS kr
  CROSS JOIN (VALUES ('idx_kb_product_keys_store_key'), ('idx_kb_product_keys_prefix')) AS nm (idx)
  UNION ALL
  -- K08
  SELECT
    'K08 trigger',
    'kb_product_keys_set_updated_at',
    'present',
    (EXISTS (
      SELECT 1 FROM pg_catalog.pg_trigger AS tg
      WHERE tg.tgrelid = kr.oid AND tg.tgname = 'kb_product_keys_set_updated_at' AND NOT tg.tgisinternal
    ))::text
  FROM key_rel AS kr
  UNION ALL
  -- K09
  SELECT
    'K09 kb_foreign_keys',
    'all',
    'count',
    (
      SELECT count(*) FROM pg_catalog.pg_constraint AS con
      INNER JOIN kb_rel AS kr ON con.confrelid = kr.oid
      WHERE con.contype = 'f'
    )::text
)

SELECT
  section,
  object,
  fact,
  value
FROM grid
ORDER BY section, object, fact;
