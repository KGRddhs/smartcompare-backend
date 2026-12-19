-- IMPORT-1 STAGING CHECK (migrations/059_import1_staging.sql). Read only: every part is a
-- SELECT over the catalog, plus row counts; it changes nothing and may be run at any time.
-- It prints no row content: names, true or false, and counts only, and K14's ruling words.
-- ONE statement, so one Run shows one grid: section, object, fact, value.
-- Run it BEFORE the apply, AFTER it, whenever the outcome of a Run is unknown, and before
-- any rollback. It reads the grants of every grantee itself (aclexplode of the table, the
-- column and the function ACLs, with acldefault where an ACL is empty), never only the
-- grants of two named roles.
-- The rollback refuses while a closing row, a throttle span row or an imported offer row
-- stands, so before any rollback: K04 reads 0 rows for kb_import_host_closings and kb_import_throttles, K11 0 and K15 0, and K16 readable true.
-- After the apply only a role that may read the five new tables can run this check: the
-- role that owns them, service_role, or a superuser. Any other role stops with permission
-- denied on the first of them. A role that may read them but not past their row security
-- reads every count as 0: K16 readable must be true.
--
-- Each section with its ONE expected answer BEFORE the apply and its ONE expected answer
-- AFTER it. STOP means: apply nothing, change nothing, and tell the operator the line seen.
--   K01 server: version_at_least_150000. BEFORE true. AFTER true. STOP on false.
--       Below version 15 the check itself stops with an ERROR line (it calls regexp_count, a
--       function of version 15 and later), and that ERROR line is the STOP.
--   K02 core: kb_products present, kb_offers present. BEFORE true and true. AFTER true and
--       true. STOP on false.
--   K03 objects: present (any relation of that name: the up file's guard tests the same), for
--       each of the five tables; row_security and policies for each present table. BEFORE present false five times and no other K03 row (STOP on any
--       true: the up file would refuse). AFTER present true five times; row_security true
--       and policies 0 for each.
--   K04 rows: the row count of each present table. BEFORE no row (no table yet). AFTER 0 for
--       each. Counts only.
--   K05 functions: present for each of the six, and the count of kb_import_ functions.
--       BEFORE present false six times and the count 0, and no other K05 row; STOP otherwise
--       (the guard of the up file would refuse). AFTER present true six times and the count
--       6; security_definer true for five and false for kb_import_staging_size;
--       search_path_set true; row_security_off true for kb_import_prune and false for the
--       other five; body_names_execute false (no SQL built from an argument);
--       body_unqualified 0 (every relation named inside a body is written with public.).
--   K06 grantees (every grantee): one row per object, grantee and privilege, the owner
--       left out, and two summary rows. BEFORE no object row; other_grantees 0 and
--       service_role_differences 67 (the column grants the up file will give, against none:
--       no table yet, not a STOP). AFTER exactly: service_role SELECT on each of the five
--       tables; service_role INSERT on the 29 granted columns of kb_import_records and
--       UPDATE on its 15; INSERT on the 3 of kb_import_bodies, the 10 of
--       kb_import_host_closings and the 10 of kb_import_throttles; service_role EXECUTE on
--       each of the six functions; no row of any other grantee; other_grantees 0 (STOP
--       otherwise) and service_role_differences 0 (the column grants against the list of
--       the up file, both ways).
--   K07 constraints: kind_p, kind_c, kind_f and kind_u for each present table, and each
--       of the 26 named constraints present. BEFORE no kind row; the 26 names present
--       false. AFTER kind_p 1 for each; kind_c 36 for kb_import_records, 4 for
--       kb_import_bodies, 12 for kb_import_host_closings, 9 for kb_import_throttles and 3
--       for kb_import_lease; kind_f 0 for each; kind_u 1 for kb_import_host_closings and
--       kb_import_throttles and 0 for the other three; the 26 names present true. (A NOT
--       NULL constraint of a server that catalogues them is not counted here.)
--   K08 indexes: present and partial. BEFORE present false seven times and partial false
--       five times. AFTER the five records indexes present true; partial true for
--       idx_kb_import_records_held, idx_kb_import_records_written,
--       idx_kb_import_records_merchant and idx_kb_import_records_down, false for
--       idx_kb_import_records_created; idx_kb_import_records_sighting and
--       idx_kb_import_records_host present false.
--   K09 kb_foreign_keys: foreign keys into public kb_* tables. BEFORE 14. AFTER 14 (where
--       migration 056 is applied). STOP if it moved.
--   K10 bytes: the total bytes of each present table. BEFORE no row. AFTER above 0 for each
--       table (each has at least its primary key's index). Read only.
--   K11 open_closings: rows of kb_import_host_closings with no cleared time (0 when the
--       table is absent). BEFORE 0. AFTER 0. Also 0 before any rollback (the rollback
--       refuses otherwise).
--   K12 lease: held_now (false when the table is absent). BEFORE false. AFTER false.
--   K13 predictor: grantees of public.kb_products other than its owner and service_role.
--       BEFORE 0. AFTER 0. STOP otherwise (a grantee here hints at a default privilege that
--       the assert would refuse on the new tables).
--   K14 cleared_by_ruling: one row per ruling word with the count of closings it cleared.
--       BEFORE no row. AFTER no row. Later, the operator matches every word to a ruling of
--       its own.
--   K15 import_offers_standing: kb_offers rows that still carry the import's own stamp: whose
--       id is an offer id of kb_import_records and whose last_seen equals that row's stamp (0
--       when the table is absent). A row our own readers observed again carries their time
--       and is not counted. BEFORE 0. AFTER 0. Also 0 before any rollback (the rollback
--       refuses otherwise). Counts only.
--   K16 offers_readable, for the role that runs this check: bypassrls, member_of_owner,
--       force_row_security, readable. BEFORE readable true for the role that will apply
--       the file; STOP otherwise (the guard of the up file would refuse). AFTER readable
--       true for the same role.

WITH tabs AS (
  SELECT v.tab
  FROM (
    VALUES
    ('kb_import_records'), ('kb_import_bodies'), ('kb_import_host_closings'),
    ('kb_import_throttles'), ('kb_import_lease')
  ) AS v (tab)
),

sr AS (
  SELECT r.oid
  FROM pg_catalog.pg_roles AS r
  WHERE r.rolname = 'service_role'
),

imp_rel AS (
  SELECT
    c.oid,
    c.relname::text AS relname,
    c.relrowsecurity,
    c.relowner,
    c.relacl
  FROM pg_catalog.pg_class AS c
  INNER JOIN pg_catalog.pg_namespace AS n ON c.relnamespace = n.oid
  WHERE n.nspname = 'public'
    AND c.relkind = 'r'
    AND c.relname::text IN (SELECT t.tab FROM tabs AS t)
),

imp_fn AS (
  SELECT
    p.oid,
    p.proname::text AS proname,
    p.prosecdef,
    p.proconfig,
    p.prosrc,
    p.proowner,
    p.proacl
  FROM pg_catalog.pg_proc AS p
  INNER JOIN pg_catalog.pg_namespace AS n ON p.pronamespace = n.oid
  WHERE n.nspname = 'public'
    AND left(p.proname::text, 10) = 'kb_import_'
),

acl AS (
  SELECT
    ir.relname AS object,
    x.grantee,
    x.privilege_type AS privilege,
    ir.relowner AS own_oid
  FROM imp_rel AS ir
  CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(ir.relacl, pg_catalog.acldefault('r', ir.relowner))) AS x
  UNION ALL
  SELECT
    ir.relname || '.' || a.attname::text,
    x.grantee,
    x.privilege_type,
    ir.relowner
  FROM imp_rel AS ir
  INNER JOIN pg_catalog.pg_attribute AS a ON ir.oid = a.attrelid
  CROSS JOIN LATERAL pg_catalog.aclexplode(a.attacl) AS x
  WHERE a.attnum > 0 AND NOT a.attisdropped
  UNION ALL
  SELECT
    f.proname,
    x.grantee,
    x.privilege_type,
    f.proowner
  FROM imp_fn AS f
  CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(f.proacl, pg_catalog.acldefault('f', f.proowner))) AS x
),

want AS (
  SELECT
    w.rel,
    unnest(w.cols) AS col,
    w.priv
  FROM (
    VALUES
    ('kb_import_records', 'INSERT', ARRAY[
      'observed_at', 'judged_at', 'line_no', 'record_version', 'offers_written', 'stricter', 'record_sha256',
      'sighting', 'file_sha256', 'host', 'merchant_id', 'category', 'method', 'collector_name', 'run_id',
      'refusal', 'state', 'reason', 'level', 'confidence', 'write_state', 'product_id', 'variant_id',
      'group_holds', 'group_at', 'judge_version', 'offer_stamp', 'offer_id_a', 'offer_id_b']),
    ('kb_import_records', 'UPDATE', ARRAY[
      'judged_at', 'offers_written', 'stricter', 'merchant_id', 'state', 'reason', 'level', 'confidence',
      'write_state', 'product_id', 'variant_id', 'group_holds', 'group_at', 'withdrawn_at', 'judge_version']),
    ('kb_import_bodies', 'INSERT', ARRAY['record_version', 'record_sha256', 'record']),
    ('kb_import_host_closings', 'INSERT', ARRAY[
      'opened_at', 'line_no', 'host', 'host_form', 'opened_sha256', 'opened_by', 'file_sha256',
      'first_answer', 'collector_name', 'run_id']),
    ('kb_import_throttles', 'INSERT', ARRAY[
      'marked_at', 'last_marked_at', 'line_no', 'host', 'collector_name', 'run_id', 'marked_sha256',
      'marked_by', 'file_sha256', 'first_answer'])
  ) AS w (rel, priv, cols)
),

got AS (
  SELECT
    ir.relname AS rel,
    a.attname::text AS col,
    x.privilege_type AS priv
  FROM imp_rel AS ir
  INNER JOIN pg_catalog.pg_attribute AS a ON ir.oid = a.attrelid
  CROSS JOIN LATERAL pg_catalog.aclexplode(a.attacl) AS x
  WHERE a.attnum > 0
    AND NOT a.attisdropped
    AND x.grantee = (SELECT s.oid FROM sr AS s)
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
    'K02 core',
    v.tab,
    'present',
    (to_regclass('public.' || v.tab) IS NOT NULL)::text
  FROM (VALUES ('kb_products'), ('kb_offers')) AS v (tab)
  UNION ALL
  -- K03
  SELECT
    'K03 objects',
    t.tab,
    'present',
    (to_regclass('public.' || t.tab) IS NOT NULL)::text
  FROM tabs AS t
  UNION ALL
  SELECT
    'K03 objects',
    ir.relname,
    'row_security',
    ir.relrowsecurity::text
  FROM imp_rel AS ir
  UNION ALL
  SELECT
    'K03 objects',
    ir.relname,
    'policies',
    (SELECT count(*) FROM pg_catalog.pg_policy AS po WHERE po.polrelid = ir.oid)::text
  FROM imp_rel AS ir
  UNION ALL
  -- K04
  SELECT
    'K04 rows',
    ir.relname,
    'rows',
    (xpath('/row/n/text()', query_to_xml(
      format('SELECT count(*) AS n FROM public.%I', ir.relname), false, true, ''
    )))[1]::text
  FROM imp_rel AS ir
  UNION ALL
  -- K05
  SELECT
    'K05 functions',
    fv.fname,
    'present',
    (EXISTS (SELECT 1 FROM imp_fn AS f WHERE f.proname = fv.fname))::text
  FROM (
    VALUES
    ('kb_import_lease_take'), ('kb_import_lease_renew'), ('kb_import_lease_give'),
    ('kb_import_clear_host'), ('kb_import_prune'), ('kb_import_staging_size')
  ) AS fv (fname)
  UNION ALL
  SELECT
    'K05 functions',
    'kb_import_',
    'count',
    (SELECT count(*) FROM imp_fn AS f)::text
  UNION ALL
  SELECT
    'K05 functions',
    f.proname,
    fx.fact,
    fx.value
  FROM imp_fn AS f
  CROSS JOIN LATERAL (
    VALUES
    ('security_definer', f.prosecdef::text),
    ('search_path_set', (('search_path=public' = ANY(coalesce(f.proconfig, ARRAY[]::text[]))))::text),
    ('row_security_off', (('row_security=off' = ANY(coalesce(f.proconfig, ARRAY[]::text[]))))::text),
    ('body_names_execute', (position('execute' IN lower(f.prosrc)) > 0)::text),
    (
      'body_unqualified',
      regexp_count(f.prosrc, '\m(from|join|update|into)\s+(?!\s|public[.]|[pv]_|set\M)', 1, 'i')::text
    )
  ) AS fx (fact, value)
  UNION ALL
  -- K06
  SELECT
    'K06 grantees',
    a.object,
    CASE WHEN a.grantee = 0::oid THEN 'PUBLIC' ELSE pg_catalog.pg_get_userbyid(a.grantee)::text END,
    a.privilege
  FROM acl AS a
  WHERE a.grantee <> a.own_oid
  UNION ALL
  SELECT
    'K06 grantees',
    'all',
    'other_grantees',
    (
      SELECT count(*) FROM acl AS a
      WHERE a.grantee <> a.own_oid AND a.grantee IS DISTINCT FROM (SELECT s.oid FROM sr AS s)
    )::text
  UNION ALL
  SELECT
    'K06 grantees',
    'all',
    'service_role_differences',
    (
      SELECT count(*) FROM (
        (SELECT * FROM want EXCEPT SELECT * FROM got)
        UNION ALL
        (SELECT * FROM got EXCEPT SELECT * FROM want)
      ) AS d
    )::text
  UNION ALL
  -- K07
  SELECT
    'K07 constraints',
    ir.relname,
    'kind_' || k.kind,
    (
      SELECT count(*) FROM pg_catalog.pg_constraint AS con
      WHERE con.conrelid = ir.oid AND con.contype::text = k.kind
    )::text
  FROM imp_rel AS ir
  CROSS JOIN (VALUES ('p'), ('c'), ('f'), ('u')) AS k (kind)
  UNION ALL
  SELECT
    'K07 constraints',
    nm.conname,
    'present',
    (EXISTS (
      SELECT 1 FROM pg_catalog.pg_constraint AS con
      INNER JOIN imp_rel AS ir ON con.conrelid = ir.oid
      WHERE con.conname = nm.conname
    ))::text
  FROM (
    VALUES
    ('kb_import_records_pkey'), ('kb_import_records_state_reason'),
    ('kb_import_records_level_only_accepted'), ('kb_import_records_level_matches'),
    ('kb_import_records_confidence_only_accepted'), ('kb_import_records_stricter_reason'),
    ('kb_import_records_refusal_never_accepted'), ('kb_import_records_write_only_accepted'),
    ('kb_import_records_ids_only_stored'), ('kb_import_records_withdrawn_time'),
    ('kb_import_records_offer_ids'), ('kb_import_records_id_prefix'),
    ('kb_import_records_variant_extends_product'), ('kb_import_records_group_only_unwritten'),
    ('kb_import_records_group_time'), ('kb_import_bodies_pkey'),
    ('kb_import_bodies_version_in_record'), ('kb_import_host_closings_pkey'),
    ('kb_import_host_closings_one_per_file'), ('kb_import_host_closings_cleared_together'),
    ('kb_import_host_closings_cleared_after'), ('kb_import_throttles_pkey'),
    ('kb_import_throttles_one_per_span'), ('kb_import_throttles_marks_ordered'),
    ('kb_import_lease_pkey'), ('kb_import_lease_span')
  ) AS nm (conname)
  UNION ALL
  -- K08
  SELECT
    'K08 indexes',
    ix.idx,
    'present',
    (EXISTS (
      SELECT 1 FROM pg_catalog.pg_class AS ic
      INNER JOIN pg_catalog.pg_namespace AS n ON ic.relnamespace = n.oid
      WHERE n.nspname = 'public' AND ic.relname = ix.idx
    ))::text
  FROM (
    VALUES
    ('idx_kb_import_records_held'), ('idx_kb_import_records_written'),
    ('idx_kb_import_records_merchant'), ('idx_kb_import_records_down'),
    ('idx_kb_import_records_created'), ('idx_kb_import_records_sighting'),
    ('idx_kb_import_records_host')
  ) AS ix (idx)
  UNION ALL
  SELECT
    'K08 indexes',
    ix.idx,
    'partial',
    (EXISTS (
      SELECT 1 FROM pg_catalog.pg_index AS i
      INNER JOIN pg_catalog.pg_class AS ic ON i.indexrelid = ic.oid
      INNER JOIN imp_rel AS ir ON i.indrelid = ir.oid
      WHERE ic.relname = ix.idx AND i.indpred IS NOT NULL
    ))::text
  FROM (
    VALUES
    ('idx_kb_import_records_held'), ('idx_kb_import_records_written'),
    ('idx_kb_import_records_merchant'), ('idx_kb_import_records_down'),
    ('idx_kb_import_records_created')
  ) AS ix (idx)
  UNION ALL
  -- K09
  SELECT
    'K09 kb_foreign_keys',
    'all',
    'count',
    (
      SELECT count(*) FROM pg_catalog.pg_constraint AS con
      INNER JOIN pg_catalog.pg_class AS pr ON con.confrelid = pr.oid
      INNER JOIN pg_catalog.pg_namespace AS n ON pr.relnamespace = n.oid
      WHERE con.contype = 'f' AND n.nspname = 'public' AND left(pr.relname::text, 3) = 'kb_'
    )::text
  UNION ALL
  -- K10
  SELECT
    'K10 bytes',
    ir.relname,
    'bytes',
    pg_catalog.pg_total_relation_size(ir.oid)::text
  FROM imp_rel AS ir
  UNION ALL
  -- K11
  SELECT
    'K11 open_closings',
    'kb_import_host_closings',
    'open_closings',
    CASE
      WHEN to_regclass('public.kb_import_host_closings') IS NULL THEN '0'
      ELSE (xpath('/row/n/text()', query_to_xml(
        'SELECT count(*) AS n FROM public.kb_import_host_closings AS c WHERE c.cleared_at IS NULL',
        false, true, ''
      )))[1]::text
    END
  UNION ALL
  -- K12
  SELECT
    'K12 lease',
    'kb_import_lease',
    'held_now',
    CASE
      WHEN to_regclass('public.kb_import_lease') IS NULL THEN 'false'
      ELSE (xpath('/row/n/text()', query_to_xml(
        'SELECT (count(*) > 0) AS n FROM public.kb_import_lease AS l WHERE l.expires_at > now()',
        false, true, ''
      )))[1]::text
    END
  UNION ALL
  -- K13
  SELECT
    'K13 predictor',
    'kb_products',
    'other_grantees',
    (
      SELECT count(*) FROM pg_catalog.pg_class AS c
      CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(c.relacl, pg_catalog.acldefault('r', c.relowner))) AS x
      WHERE c.oid = to_regclass('public.kb_products')
        AND x.grantee <> c.relowner
        AND x.grantee IS DISTINCT FROM (SELECT s.oid FROM sr AS s)
    )::text
  UNION ALL
  -- K14
  SELECT
    'K14 cleared_by_ruling',
    (xpath('/row/w/text()', rw.r))[1]::text,
    'cleared',
    (xpath('/row/n/text()', rw.r))[1]::text
  FROM unnest(
    CASE
      WHEN to_regclass('public.kb_import_host_closings') IS NULL THEN ARRAY[]::xml[]
      ELSE xpath('/table/row', query_to_xml(
        'SELECT c.clear_ruling AS w, count(*) AS n FROM public.kb_import_host_closings AS c'
        || ' WHERE c.clear_ruling IS NOT NULL GROUP BY c.clear_ruling',
        false, false, ''
      ))
    END
  ) AS rw (r)
  UNION ALL
  -- K15
  SELECT
    'K15 import_offers_standing',
    'kb_offers',
    'import_offers_standing',
    CASE
      WHEN to_regclass('public.kb_import_records') IS NULL OR to_regclass('public.kb_offers') IS NULL THEN '0'
      ELSE (xpath('/row/n/text()', query_to_xml(
        'SELECT count(*) AS n FROM (SELECT o.id FROM public.kb_import_records AS r'
        || ' JOIN public.kb_offers AS o ON o.id = r.offer_id_a AND o.last_seen = r.offer_stamp'
        || ' WHERE r.offer_id_a IS NOT NULL UNION SELECT o.id FROM public.kb_import_records AS r'
        || ' JOIN public.kb_offers AS o ON o.id = r.offer_id_b AND o.last_seen = r.offer_stamp'
        || ' WHERE r.offer_id_b IS NOT NULL) AS own',
        false, true, ''
      )))[1]::text
    END
  UNION ALL
  -- K16
  SELECT
    'K16 offers_readable',
    current_user::text,
    ox.fact,
    ox.value
  FROM pg_catalog.pg_class AS c
  CROSS JOIN LATERAL (
    SELECT
      coalesce((SELECT r.rolbypassrls FROM pg_catalog.pg_roles AS r WHERE r.rolname = current_user), false) AS bypass,
      pg_catalog.pg_has_role(current_user, c.relowner, 'USAGE') AS is_member,
      c.relforcerowsecurity AS forced
  ) AS rs
  CROSS JOIN LATERAL (
    VALUES
    ('bypassrls', rs.bypass::text),
    ('member_of_owner', rs.is_member::text),
    ('force_row_security', rs.forced::text),
    ('readable', (rs.bypass OR (rs.is_member AND NOT rs.forced))::text)
  ) AS ox (fact, value)
  WHERE c.oid = to_regclass('public.kb_offers')
)

SELECT
  g.section,
  g.object,
  g.fact,
  g.value
FROM grid AS g
ORDER BY g.section, g.object, g.fact, g.value;
