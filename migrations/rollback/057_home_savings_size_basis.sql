-- Rollback for migration 057_home_savings_size_basis.sql (PCT-F2 SAVINGS-SIZE-TRUTH)
--
-- Puts public.home_savings_aggregate(p_user_id uuid) back to migration 036's exact definition
-- (the CREATE statement below is 036's text, byte for byte) and 036's REVOKE and GRANT. It
-- deletes no row and changes no table. After a 036-then-057 apply this is the state before 057;
-- after a 057-only apply it leaves 036's function, which nothing calls while
-- ENABLE_HOME_SAVINGS_AGGREGATE is unset. Re-running it gives the same end state. Unset
-- ENABLE_HOME_SAVINGS_AGGREGATE before or with this rollback if it was ever set.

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
      c.full_response -> 'products' AS products
    FROM comparisons c
    WHERE c.user_id = p_user_id
      -- cross-tenant guard: see the SECURITY DEFINER note above.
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
  priced AS (
    SELECT
      (products -> widx -> 'price' ->> 'amount')::numeric        AS winner_amt,
      (products -> (1 - widx) -> 'price' ->> 'amount')::numeric  AS loser_amt
    FROM candidate
    WHERE products -> widx -> 'price' ->> 'currency' = 'BHD'
      AND products -> (1 - widx) -> 'price' ->> 'currency' = 'BHD'
      -- numeric-castable amounts only (JSON numbers, or numeric strings the
      -- Python float() cast also accepted); everything else is skipped.
      AND (products -> widx -> 'price' ->> 'amount')
            ~ '^-?[0-9]+(\.[0-9]+)?$'
      AND (products -> (1 - widx) -> 'price' ->> 'amount')
            ~ '^-?[0-9]+(\.[0-9]+)?$'
  )
  SELECT
    ROUND(COALESCE(SUM(GREATEST(loser_amt - winner_amt, 0)), 0), 2)::numeric
      AS savings_bhd,
    COUNT(*)::integer AS decisions_count
  FROM priced;
$$;

-- Locked down to the roles the API uses (service-role admin client and the
-- RLS-scoped authenticated user client).
REVOKE ALL ON FUNCTION public.home_savings_aggregate(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.home_savings_aggregate(uuid)
  TO authenticated, service_role;

COMMIT;
