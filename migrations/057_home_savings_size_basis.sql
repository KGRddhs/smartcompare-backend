-- Migration 057 (PCT-F2 SAVINGS-SIZE-TRUTH): the savings aggregate counts a like-for-like size only.
--
-- WHAT IT DOES: re-creates public.home_savings_aggregate(p_user_id uuid) of migration 036 with
-- 036's body plus the three rules the Python readers (app/api/home_routes.py and
-- app/api/profile_routes.py) apply to a stored comparison:
--   B1      a row whose metadata.result_status is present and is not 'supported_result' is
--           skipped from the sum and the count (an unstamped row counts as before);
--   INC-P2  a row whose metadata.pair_price_sizes.mode is present and is not 'same_size' is
--           skipped from the sum and the count (the F4 skip);
--   PCT-F2  a row whose metadata.price_size_basis.mode is 'per_ml' (two prices for two
--           different bottle sizes) is counted as a decision and adds 0 BHD.
-- Then 036's REVOKE and GRANT, unchanged. The head (argument, RETURNS TABLE, LANGUAGE sql,
-- STABLE, SECURITY DEFINER, search_path) and the cross-tenant guard are 036's.
--
-- MERGING THIS CHANGES NOTHING IN PRODUCTION: the file is written, not applied, and nothing
-- calls the function while ENABLE_HOME_SAVINGS_AGGREGATE is unset (036 is not applied either).
-- APPLY: at an owner sitting, after 036 (or alone: CREATE OR REPLACE creates the function),
-- then the idempotent 037 again. Re-running this file gives the same end state. Before any
-- sitting it and its rollback are run on a real PostgreSQL with invented rows, and the
-- function's two numbers are compared with the Python readers over the same rows. After the
-- apply, check the function's definition and its ACL as 036 and 037 describe.
-- ROLLBACK: migrations/rollback/057_home_savings_size_basis.sql (it puts back 036's function;
-- after a 057-only apply, rollback/036_home_savings_aggregate.sql then restores the state before 057).

BEGIN;

CREATE OR REPLACE FUNCTION public.home_savings_aggregate(p_user_id uuid)
RETURNS TABLE (savings_bhd numeric, decisions_count integer)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  WITH candidate AS (
    SELECT
      (c.full_response ->> 'winner_index')::int AS widx,
      c.full_response -> 'products' AS products,
      c.full_response -> 'metadata' AS md
    FROM comparisons c
    WHERE c.user_id = p_user_id
      -- cross-tenant guard (036's): a JWT caller reads only its own rows; the
      -- service-role admin client is let through explicitly.
      AND (
        auth.uid() = p_user_id
        OR coalesce(auth.role(), '') = 'service_role'
      )
      AND c.schema_version = 2
      AND jsonb_typeof(c.full_response) = 'object'
      AND jsonb_typeof(c.full_response -> 'products') = 'array'
      AND jsonb_array_length(c.full_response -> 'products') >= 2
      AND (c.full_response ->> 'winner_index') IN ('0', '1')
  ),
  kept AS (
    -- B1, then the INC-P2 F4 skip. COALESCE keeps a row with no metadata, or with
    -- metadata that is not an object, exactly as the Python readers keep it.
    SELECT widx, products, md
    FROM candidate
    WHERE NOT COALESCE(
        jsonb_typeof(md) = 'object'
        AND (md -> 'result_status') IS NOT NULL
        AND (md ->> 'result_status') IS DISTINCT FROM 'supported_result',
        false
      )
      AND NOT COALESCE(
        jsonb_typeof(md -> 'pair_price_sizes') = 'object'
        AND (md -> 'pair_price_sizes' -> 'mode') IS NOT NULL
        AND (md -> 'pair_price_sizes' ->> 'mode') IS DISTINCT FROM 'same_size',
        false
      )
  ),
  priced AS (
    SELECT
      (products -> widx -> 'price' ->> 'amount')::numeric        AS winner_amt,
      (products -> (1 - widx) -> 'price' ->> 'amount')::numeric  AS loser_amt,
      COALESCE(md -> 'price_size_basis' ->> 'mode' = 'per_ml', false) AS per_ml
    FROM kept
    WHERE products -> widx -> 'price' ->> 'currency' = 'BHD'
      AND products -> (1 - widx) -> 'price' ->> 'currency' = 'BHD'
      -- numeric-castable amounts only (036's rule); everything else is skipped.
      AND (products -> widx -> 'price' ->> 'amount')
            ~ '^-?[0-9]+(\.[0-9]+)?$'
      AND (products -> (1 - widx) -> 'price' ->> 'amount')
            ~ '^-?[0-9]+(\.[0-9]+)?$'
  )
  SELECT
    -- PCT-F2: a per_ml row is counted below and adds 0 here.
    ROUND(COALESCE(SUM(CASE WHEN per_ml THEN 0
                            ELSE GREATEST(loser_amt - winner_amt, 0) END), 0), 2)::numeric
      AS savings_bhd,
    COUNT(*)::integer AS decisions_count
  FROM priced;
$$;

-- Locked down exactly as 036 (the API's two roles only; anon named beside PUBLIC because
-- Supabase's default privileges grant it EXECUTE explicitly).
REVOKE ALL ON FUNCTION public.home_savings_aggregate(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.home_savings_aggregate(uuid)
  TO authenticated, service_role;

COMMIT;
