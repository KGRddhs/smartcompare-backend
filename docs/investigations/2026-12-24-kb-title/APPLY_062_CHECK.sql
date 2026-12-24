-- KB-TITLE CHECK (migrations/062_kb_offers_shop_title.sql). Read-only: catalog
-- facts and two row counts. It prints no row content: names, true or false
-- values and counts only. ONE statement, so one Run shows one grid with the
-- columns section, object, fact, value.
-- Run it ONCE BEFORE the apply and ONCE AFTER (and after a rollback, and
-- whenever the outcome of a Run is unknown).
--
-- Sections (BEFORE / AFTER). An answer that differs from its BEFORE value is a
-- STOP, and so are a missing line and an error: send the grid back, apply
-- nothing. An answer that differs from its AFTER value: run nothing more,
-- send the grid back.
--   K01 server: version_at_least_150000. BEFORE and AFTER true.
--   K02 price_table: present true, row_security true, policies 0 and columns
--       14. STOP on another value. AFTER the same, with columns 17.
--   K03 new_columns: as_meant (a text column that may be empty, without a
--       default) for each of the three names. BEFORE false three times: "true"
--       and "other" both say that a column of that name exists. AFTER true
--       three times.
--   K04 length_checks: present_and_valid for each of the three names. BEFORE
--       false three times, AFTER true three times.
--   K05 constraints of the table: kind_p 1, kind_u 1, kind_f 2 and kind_c 10.
--       AFTER the same, with kind_c 13.
--   K06 app_roles: anon_holds_any and authenticated_holds_any (a privilege on
--       the table or on one of its columns). BEFORE and AFTER false and false.
--   K07 service_role: holds_select, holds_insert and holds_update, on every
--       column of the table. BEFORE and AFTER true three times.
--   K08 latest_view: columns 14, BEFORE and AFTER.
--   K09 rows: rows is above 0 (0 is a STOP: a reader that row level security
--       holds back counts none and gets no error); AFTER the same number as
--       BEFORE. rows_with_a_text 0, BEFORE and AFTER (later, once a service
--       fills them, not 0).

WITH price_rel AS (
  SELECT
    c.oid,
    c.relrowsecurity
  FROM pg_catalog.pg_class AS c
  WHERE c.oid = to_regclass('public.kb_offers')
),

price_col AS (
  SELECT
    a.attnum,
    a.attname::text AS col,
    (a.atttypid = 'text'::regtype AND NOT a.attnotnull AND NOT a.atthasdef) AS as_meant
  FROM pg_catalog.pg_attribute AS a
  INNER JOIN price_rel AS pr ON a.attrelid = pr.oid
  WHERE a.attnum > 0 AND NOT a.attisdropped
),

price_con AS (
  SELECT
    k.conname::text AS con,
    k.contype::text AS kind,
    k.convalidated
  FROM pg_catalog.pg_constraint AS k
  INNER JOIN price_rel AS pr ON k.conrelid = pr.oid
),

row_counts AS (
  SELECT
    count(*) AS all_rows,
    count(*) FILTER (
      WHERE coalesce(
        to_jsonb(o) ->> 'shop_title', to_jsonb(o) ->> 'shop_option', to_jsonb(o) ->> 'shop_brand'
      ) IS NOT NULL
    ) AS text_rows
  FROM public.kb_offers AS o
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
    'K02 price_table',
    'kb_offers',
    'present',
    (EXISTS (SELECT 1 FROM price_rel))::text
  UNION ALL
  SELECT 'K02 price_table', 'kb_offers', 'row_security', pr.relrowsecurity::text
  FROM price_rel AS pr
  UNION ALL
  SELECT
    'K02 price_table',
    'kb_offers',
    'policies',
    (SELECT count(*) FROM pg_catalog.pg_policies AS p WHERE p.schemaname = 'public' AND p.tablename = 'kb_offers')::text
  UNION ALL
  SELECT 'K02 price_table', 'kb_offers', 'columns', (SELECT count(*) FROM price_col)::text
  UNION ALL
  -- K03
  SELECT
    'K03 new_columns',
    w.col,
    'as_meant',
    CASE WHEN c.col IS NULL THEN 'false' WHEN c.as_meant THEN 'true' ELSE 'other' END
  FROM (VALUES ('shop_title'), ('shop_option'), ('shop_brand')) AS w (col)
  LEFT JOIN price_col AS c ON w.col = c.col
  UNION ALL
  -- K04
  SELECT
    'K04 length_checks',
    w.con,
    'present_and_valid',
    (EXISTS (SELECT 1 FROM price_con AS k WHERE k.con = w.con AND k.kind = 'c' AND k.convalidated))::text
  FROM (
    VALUES ('kb_offers_shop_title_len'), ('kb_offers_shop_option_len'), ('kb_offers_shop_brand_len')
  ) AS w (con)
  UNION ALL
  -- K05
  SELECT
    'K05 constraints',
    'kb_offers',
    'kind_' || w.kind,
    (SELECT count(*) FROM price_con AS k WHERE k.kind = w.kind)::text
  FROM (VALUES ('p'), ('u'), ('f'), ('c')) AS w (kind)
  UNION ALL
  -- K06
  SELECT
    'K06 app_roles',
    'kb_offers',
    w.rol || '_holds_any',
    (
      has_table_privilege(w.rol, pr.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
      OR has_any_column_privilege(w.rol, pr.oid, 'SELECT, INSERT, UPDATE, REFERENCES')
    )::text
  FROM price_rel AS pr
  CROSS JOIN (VALUES ('anon'), ('authenticated')) AS w (rol)
  UNION ALL
  -- K07
  SELECT
    'K07 service_role',
    'kb_offers',
    'holds_' || lower(w.priv),
    (SELECT bool_and(has_column_privilege('service_role', pr.oid, c.attnum, w.priv)) FROM price_col AS c)::text
  FROM price_rel AS pr
  CROSS JOIN (VALUES ('SELECT'), ('INSERT'), ('UPDATE')) AS w (priv)
  UNION ALL
  -- K08
  SELECT
    'K08 latest_view',
    'kb_offers_latest',
    'columns',
    (
      SELECT count(*) FROM pg_catalog.pg_attribute AS a
      WHERE a.attrelid = to_regclass('public.kb_offers_latest') AND a.attnum > 0 AND NOT a.attisdropped
    )::text
  UNION ALL
  -- K09
  SELECT 'K09 rows', 'kb_offers', 'rows', r.all_rows::text
  FROM row_counts AS r
  UNION ALL
  SELECT 'K09 rows', 'kb_offers', 'rows_with_a_text', r.text_rows::text
  FROM row_counts AS r
)

SELECT
  g.section,
  g.object,
  g.fact,
  g.value
FROM grid AS g
ORDER BY g.section ASC, g.object ASC, g.fact ASC;
