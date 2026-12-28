-- Schema public as the texts can change it, one line a fact: kind, object, name, value.
-- Left out: extensions and what belongs to them, types, comments, the order of columns, default rights, grant options,
-- identity and generated columns' marks, the validity of indexes, other schemas.
WITH own AS (
    SELECT c.oid, c.relname::text AS name, c.relkind, c.relrowsecurity, c.relforcerowsecurity, c.reloptions, c.relacl, c.relowner
    FROM pg_catalog.pg_class AS c
    WHERE c.relnamespace = 'public'::regnamespace
      AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_depend AS d WHERE d.objid = c.oid AND d.classid = 'pg_class'::regclass AND d.deptype = 'e')
),

fn AS (
    SELECT p.oid, p.oid::regprocedure::text AS name, p.prolang, p.prosrc, p.prosecdef, p.proisstrict, p.provolatile, p.proparallel,
        p.proconfig, p.proacl, p.proowner
    FROM pg_catalog.pg_proc AS p
    WHERE p.pronamespace = 'public'::regnamespace
      AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_depend AS d WHERE d.objid = p.oid AND d.classid = 'pg_proc'::regclass AND d.deptype = 'e')
),

rights AS (
    SELECT o.name, x.grantee, x.privilege_type
    FROM own AS o
    CROSS JOIN LATERAL aclexplode(coalesce(o.relacl, acldefault((CASE o.relkind WHEN 'S' THEN 's' ELSE 'r' END)::"char", o.relowner))) AS x
    WHERE o.relkind IN ('r', 'v', 'S')
    UNION ALL
    SELECT f.name, x.grantee, x.privilege_type
    FROM fn AS f CROSS JOIN LATERAL aclexplode(coalesce(f.proacl, acldefault('f', f.proowner))) AS x
),

facts AS (
    SELECT 'relation' AS kind, o.name AS object, 'kind, row security, forced, options, owner' AS name,
        concat_ws(' ', o.relkind, o.relrowsecurity, o.relforcerowsecurity, o.reloptions, pg_get_userbyid(o.relowner)) AS value
    FROM own AS o
    UNION ALL
    SELECT 'right', r.name, CASE WHEN r.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(r.grantee)::text END, r.privilege_type
    FROM rights AS r
    UNION ALL
    SELECT 'column', o.name, a.attname::text,
        concat_ws(' ', format_type(a.atttypid, a.atttypmod), a.attnotnull, pg_get_expr(d.adbin, d.adrelid), a.attacl)
    FROM own AS o
    INNER JOIN pg_catalog.pg_attribute AS a ON a.attrelid = o.oid AND a.attnum > 0 AND NOT a.attisdropped
    LEFT JOIN pg_catalog.pg_attrdef AS d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
    WHERE o.relkind IN ('r', 'v')
    UNION ALL
    SELECT 'constraint', o.name, k.conname::text, concat_ws(' ', k.convalidated, pg_get_constraintdef(k.oid))
    FROM own AS o INNER JOIN pg_catalog.pg_constraint AS k ON k.conrelid = o.oid
    UNION ALL
    SELECT 'index', o.name, 'definition', pg_get_indexdef(o.oid)
    FROM own AS o WHERE o.relkind = 'i'
    UNION ALL
    SELECT 'view', o.name, 'definition', pg_get_viewdef(o.oid)
    FROM own AS o WHERE o.relkind = 'v'
    UNION ALL
    SELECT 'trigger', o.name, t.tgname::text, concat_ws(' ', t.tgenabled, pg_get_triggerdef(t.oid))
    FROM own AS o INNER JOIN pg_catalog.pg_trigger AS t ON t.tgrelid = o.oid AND NOT t.tgisinternal
    UNION ALL
    SELECT 'policy', o.name, y.polname::text,
        concat_ws(' ', y.polcmd, y.polroles::regrole [], pg_get_expr(y.polqual, y.polrelid), pg_get_expr(y.polwithcheck, y.polrelid))
    FROM own AS o INNER JOIN pg_catalog.pg_policy AS y ON y.polrelid = o.oid
    UNION ALL
    SELECT 'function', f.name, v.name, v.value
    FROM fn AS f
    CROSS JOIN LATERAL (VALUES
        ('arguments', pg_get_function_arguments(f.oid)),
        ('returns', pg_get_function_result(f.oid)),
        ('language, definer, strict, volatility, parallel, settings, owner', concat_ws(' ',
            (SELECT l.lanname FROM pg_catalog.pg_language AS l WHERE l.oid = f.prolang),
            f.prosecdef, f.proisstrict, f.provolatile, f.proparallel, f.proconfig, pg_get_userbyid(f.proowner))),
        ('md5 of the body', md5(f.prosrc))
    ) AS v (name, value)
)

SELECT x.kind, x.object, x.name, regexp_replace(x.value, '\s+', ' ', 'g') AS value
FROM facts AS x;
