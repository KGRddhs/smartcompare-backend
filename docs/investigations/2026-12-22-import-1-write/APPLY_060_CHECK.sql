-- IMPORT-1 WRITE CHECK (migrations/060_import1_write_records.sql). Read only: one SELECT over the catalog. It may
-- be run at any time and prints names, true or false, counts and one sha256 only. Run it BEFORE the apply (after 059's own check
-- reads right), AFTER it, when an outcome is unknown, and after a rollback. STOP means: change nothing, tell the operator.
-- After a rollback of 060 alone: the BEFORE answers.
-- TWO STATES, one expected answer for each row in each of them:
-- WITHOUT 059 (its tables and functions do not exist): these seven values, and every other row as BEFORE below.
--   C02 kb_import_records present false, kb_import_lease present false;
--   C05 records_select false, lease_select false, insert_columns 0, update_columns 0;
--   C06 count 0.
--   In this state: do not apply 060.
-- WITH 059 (the only state in which 060 is applied):
--   C01 server: version_at_least_150000 true, before and after. (Below 15 the check itself stops with an ERROR line.)
--   C02 needs: kb_offers, kb_import_records, kb_import_lease and kb_offers_observation present true, before and after.
--   C03 function: count BEFORE 0 and no other C03 row; AFTER 1, arguments p_holder text, p_rows jsonb,
--       security_definer false, volatile true, search_path_set true, row_security_off true,
--       body_names_execute false, body_unqualified 0,
--       body_sha256 /QqwkmJpZaCs8bZWwdQpxlVudN63zPf1r4lPrptRbWM=.
--       (body_sha256 is of the function's text as the up file gives it, in base64: another value means another text.)
--   C04 grantees: BEFORE no grantee row and other_grantees 0. AFTER one row, service_role EXECUTE, and other_grantees 0.
--   C05 service_role: bypassrls true, offers_rights 3, records_select true, lease_select true, insert_columns 29,
--       update_columns 2, before and after.
--   C06 functions of 059: count 6, before and after.
WITH fn AS (
  SELECT p.oid, p.prosecdef, p.provolatile::text AS vol, p.proconfig, p.prosrc, p.proowner, p.proacl
  FROM pg_catalog.pg_proc AS p
  INNER JOIN pg_catalog.pg_namespace AS n ON p.pronamespace = n.oid
  WHERE n.nspname = 'public' AND p.proname = 'import1_write_records'
),

acl AS (
  SELECT x.grantee, x.privilege_type AS privilege
  FROM fn AS f
  CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(f.proacl, pg_catalog.acldefault('f', f.proowner))) AS x
  WHERE x.grantee <> f.proowner
),

grid AS (
  SELECT 'C01 server' AS section, 'server' AS object, 'version_at_least_150000' AS fact,
    (current_setting('server_version_num')::int >= 150000)::text AS value
  UNION ALL
  SELECT 'C02 needs', v.tab, 'present', (to_regclass('public.' || v.tab) IS NOT NULL)::text
  FROM (VALUES ('kb_offers'), ('kb_import_records'), ('kb_import_lease')) AS v (tab)
  UNION ALL
  SELECT 'C02 needs', 'kb_offers_observation', 'present', (EXISTS (
    SELECT 1 FROM pg_catalog.pg_constraint AS k
    WHERE k.conrelid = to_regclass('public.kb_offers') AND k.conname = 'kb_offers_observation' AND k.contype = 'u'
  ))::text
  UNION ALL
  SELECT 'C03 function', 'import1_write_records', 'count', (SELECT count(*) FROM fn AS f)::text
  UNION ALL
  SELECT 'C03 function', 'import1_write_records', fx.fact, fx.value
  FROM fn AS f
  CROSS JOIN LATERAL (VALUES
    ('arguments', pg_catalog.pg_get_function_identity_arguments(f.oid)),
    ('security_definer', f.prosecdef::text), ('volatile', (f.vol = 'v')::text),
    ('search_path_set', ('search_path=public' = ANY(coalesce(f.proconfig, ARRAY[]::text[])))::text),
    ('row_security_off', ('row_security=off' = ANY(coalesce(f.proconfig, ARRAY[]::text[])))::text),
    ('body_names_execute', (position('execute' IN lower(f.prosrc)) > 0)::text),
    ('body_sha256', encode(sha256(convert_to(replace(f.prosrc, chr(13), ''), 'UTF8')), 'base64')),
    ('body_unqualified', regexp_count(f.prosrc,
      '\m(from|join|update|into)\s+(?!\s|public[.]|pg_catalog[.]|[pv]_|set\M)', 1, 'i')::text)
  ) AS fx (fact, value)
  UNION ALL
  SELECT 'C04 grantees', CASE WHEN a.grantee = 0::oid THEN 'PUBLIC' ELSE pg_catalog.pg_get_userbyid(a.grantee)::text END,
    'privilege', a.privilege
  FROM acl AS a
  UNION ALL
  SELECT 'C04 grantees', 'all', 'other_grantees', (SELECT count(*) FROM acl AS a
    WHERE a.grantee IS DISTINCT FROM (SELECT r.oid FROM pg_catalog.pg_roles AS r WHERE r.rolname = 'service_role'))::text
  UNION ALL
  SELECT 'C05 service_role', 'service_role', sx.fact, sx.value
  FROM pg_catalog.pg_roles AS r
  CROSS JOIN LATERAL (VALUES
    ('bypassrls', r.rolbypassrls::text),
    ('offers_rights', (SELECT count(*) FROM (VALUES ('SELECT'), ('INSERT'), ('DELETE')) AS w (word)
      WHERE has_table_privilege(r.oid, to_regclass('public.kb_offers')::oid, w.word))::text),
    ('records_select', coalesce(has_table_privilege(r.oid, to_regclass('public.kb_import_records')::oid, 'SELECT'), false)::text),
    ('lease_select', coalesce(has_table_privilege(r.oid, to_regclass('public.kb_import_lease')::oid, 'SELECT'), false)::text),
    ('insert_columns', (SELECT count(*) FROM pg_catalog.pg_attribute AS t
      WHERE t.attrelid = to_regclass('public.kb_import_records') AND t.attnum > 0 AND NOT t.attisdropped
        AND has_column_privilege(r.oid, t.attrelid, t.attnum, 'INSERT'))::text),
    ('update_columns', (SELECT count(*) FROM pg_catalog.pg_attribute AS t
      WHERE t.attrelid = to_regclass('public.kb_import_records') AND t.attname IN ('write_state', 'withdrawn_at')
        AND has_column_privilege(r.oid, t.attrelid, t.attnum, 'UPDATE'))::text)
  ) AS sx (fact, value)
  WHERE r.rolname = 'service_role'
  UNION ALL
  SELECT 'C06 functions of 059', 'kb_import_', 'count', (SELECT count(*) FROM pg_catalog.pg_proc AS p
    WHERE p.pronamespace = 'public'::regnamespace AND left(p.proname::text, 10) = 'kb_import_')::text
)

SELECT g.section, g.object, g.fact, g.value FROM grid AS g ORDER BY g.section, g.object, g.fact, g.value;
