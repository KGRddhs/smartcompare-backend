-- CK0a CHECK (migrations/056_ck0a_safe_ground.sql). Read-only: catalog facts,
-- and row counts and row fingerprints of the public kb_* tables.
-- Run it ONCE BEFORE the apply, once more right after the snapshot export,
-- ONCE AFTER the apply (and after a rollback, and whenever the outcome of a
-- Run is unknown). ONE statement, so one Run shows one grid with the columns
-- section, object, fact, value. It never reads a row of any table outside
-- kb_*, and it prints no row content: names, booleans, counts and digests.
--
-- Sections (BEFORE / AFTER / STOP; any STOP before the apply: send the grid
-- back, apply nothing):
--   K01 kb_foreign_keys: every foreign key into a public kb_* table, with its
--       delete rule (c = cascade, r = restrict), update rule (a = no action),
--       whether it is deferrable and whether it is validated. BEFORE 8 rows
--       (the eight names of the up file), all delete_rule=c update_rule=a
--       deferrable=false validated=true; STOP on any other row, name or
--       value. AFTER 14 rows, all delete_rule=r update_rule=a, validated.
--   K02 ck0a_tables: kb_merge_log, kb_product_redirects, kb_before_values with
--       row security and policy count. BEFORE no row (STOP if any exists).
--       AFTER 3 rows, row_security=true, policies=0.
--   K03 ck0a_privileges: per new table, the line app_roles_refused (the
--       pattern of the 055 check: any of the seven table privileges held by
--       anon or by authenticated). AFTER anon=false authenticated=false on
--       all three, which with K02 shows both app roles refused. And the line
--       service_role_held: AFTER INSERT,SELECT on kb_merge_log and
--       kb_before_values, DELETE,INSERT,SELECT,UPDATE on kb_product_redirects.
--   K04 kb_row_counts: count(*) per kb_* table. Compared with the snapshot
--       files (kb_feedback is counted here, its rows are not exported: see
--       the sitting page). AFTER: equal to the grid taken right after the
--       export for every table that existed before (the sitting page says
--       how the relay reads tables a live writer may grow); 0 for the new three.
--   K05 kb_row_fingerprints: md5 over the sorted row texts per kb_* table.
--       AFTER equal to that grid for every table that existed before (same
--       rule). The values go to the private notes only.
--   K06 redirect_chains: redirects whose target is itself redirected. AFTER 0.
--   K07 server_version_num: STOP unless it is 150000 or more.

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

grid AS (
  -- K01
  SELECT
    'K01 kb_foreign_keys' AS section,
    con.conname::text AS object,
    'child=' || ch.relname || ' parent=' || kr.relname AS fact,
    'delete_rule=' || con.confdeltype::text || ' update_rule=' || con.confupdtype::text
    || ' deferrable=' || con.condeferrable::text || ' validated=' || con.convalidated::text AS value
  FROM pg_catalog.pg_constraint AS con
  INNER JOIN kb_rel AS kr ON con.confrelid = kr.oid
  INNER JOIN pg_catalog.pg_class AS ch ON con.conrelid = ch.oid
  WHERE con.contype = 'f'
  UNION ALL
  -- K02
  SELECT
    'K02 ck0a_tables',
    kr.relname::text,
    'row_security=' || kr.relrowsecurity::text,
    'policies=' || (
      SELECT count(*) FROM pg_catalog.pg_policies AS p
      WHERE p.schemaname = 'public' AND p.tablename = kr.relname
    )::text
  FROM kb_rel AS kr
  WHERE kr.relname IN ('kb_merge_log', 'kb_product_redirects', 'kb_before_values')
  UNION ALL
  -- K03 (both app roles refused)
  SELECT
    'K03 ck0a_privileges',
    kr.relname::text,
    'app_roles_refused',
    'anon=' || pg_catalog.has_table_privilege('anon', kr.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')::text
    || ' authenticated='
    || pg_catalog.has_table_privilege('authenticated', kr.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')::text
  FROM kb_rel AS kr
  WHERE kr.relname IN ('kb_merge_log', 'kb_product_redirects', 'kb_before_values')
  UNION ALL
  -- K03 (what service_role holds)
  SELECT
    'K03 ck0a_privileges',
    kr.relname::text,
    'service_role_held',
    coalesce((
      SELECT string_agg(pv.priv, ',' ORDER BY pv.priv)
      FROM (
        VALUES ('DELETE'), ('INSERT'), ('REFERENCES'), ('SELECT'), ('TRIGGER'), ('TRUNCATE'), ('UPDATE')
      ) AS pv (priv)
      WHERE pg_catalog.has_table_privilege('service_role', kr.oid, pv.priv)
    ), 'none')
  FROM kb_rel AS kr
  WHERE kr.relname IN ('kb_merge_log', 'kb_product_redirects', 'kb_before_values')
  UNION ALL
  -- K04
  SELECT
    'K04 kb_row_counts',
    kr.relname::text,
    'count',
    (xpath('/row/n/text()', query_to_xml(
      format('SELECT count(*) AS n FROM public.%I', kr.relname), false, true, ''
    )))[1]::text
  FROM kb_rel AS kr
  UNION ALL
  -- K05
  SELECT
    'K05 kb_row_fingerprints',
    kr.relname::text,
    'md5',
    (xpath('/row/f/text()', query_to_xml(
      format(
        'SELECT md5(coalesce(string_agg(x.j, %L ORDER BY x.j), %L)) AS f '
        'FROM (SELECT to_jsonb(t)::text AS j FROM public.%I AS t) AS x',
        chr(10), '', kr.relname
      ), false, true, ''
    )))[1]::text
  FROM kb_rel AS kr
  UNION ALL
  -- K06
  SELECT
    'K06 redirect_chains',
    kr.relname::text,
    'chains',
    (xpath('/row/n/text()', query_to_xml(
      'SELECT count(*) AS n FROM public.kb_product_redirects AS a '
      'INNER JOIN public.kb_product_redirects AS b ON a.to_product_id = b.from_product_id',
      false, true, ''
    )))[1]::text
  FROM kb_rel AS kr
  WHERE kr.relname = 'kb_product_redirects'
  UNION ALL
  -- K07
  SELECT
    'K07 server_version_num',
    'server',
    'version_num',
    current_setting('server_version_num')
)

SELECT
  section,
  object,
  fact,
  value
FROM grid
ORDER BY section, object, fact;
