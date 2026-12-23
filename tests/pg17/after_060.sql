-- Every function that the texts bring is called once or twice, by the names of its arguments and with the roles that may
-- call it; the two app roles are turned away from the import's. Invented rows only; at the end none is left.
SET ROLE service_role;
DO $import$
DECLARE
  run CONSTANT text := 'run-aaaa1111';
  seen CONSTANT timestamptz := now() - interval '1 day';
  offer_id CONSTANT uuid := gen_random_uuid();
  element jsonb;
  answer jsonb;
  n bigint;
BEGIN
  IF public.kb_import_lease_take(p_holder => run, p_seconds => 900) IS DISTINCT FROM true
    OR public.kb_import_lease_renew(p_holder => run, p_seconds => 900) IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'pg17: the lease was not given';
  END IF;
  element := jsonb_build_object(
    'w3', true,
    'record', jsonb_build_object(
      'observed_at', seen, 'judged_at', now(), 'line_no', 1, 'record_version', 1, 'stricter', false,
      'record_sha256', repeat('a', 64), 'sighting', repeat('b', 64), 'file_sha256', repeat('c', 64),
      'host', 'testhouse.example.test', 'merchant_id', 'testhouse.example.test', 'category', 'fragrances',
      'method', 'feed', 'collector_name', 'invented', 'run_id', run, 'refusal', NULL,
      'state', 'accepted', 'reason', 'level_a', 'level', 'A', 'confidence', 'high', 'write_state', 'written',
      'product_id', 'fragrances|testhouse|velvet|edp', 'variant_id', 'fragrances|testhouse|velvet|edp|100',
      'group_holds', NULL, 'group_at', NULL, 'judge_version', 'j1',
      'offer_stamp', seen, 'offer_id_a', offer_id, 'offer_id_b', NULL),
    'offers', jsonb_build_array(jsonb_build_object(
      'variant_id', 'fragrances|testhouse|velvet|edp|100', 'merchant_id', 'testhouse.example.test', 'market', 'BH',
      'amount', '12.500', 'observed_currency', 'BHD', 'evidence_rung', 'expected_missing', 'size_ml', 100,
      'list_vs_sale', 'unknown', 'in_stock', true, 'captured_at', seen,
      'canonical_url', 'https://testhouse.example.test/velvet')));

  -- a good record is written with its offer; the same record again is known and writes nothing
  answer := public.import1_write_records(p_holder => run, p_rows => jsonb_build_array(element));
  IF answer -> 'outcomes' IS DISTINCT FROM '["offer"]' OR answer -> 'records' IS DISTINCT FROM '1' OR answer -> 'offers_inserted' IS DISTINCT FROM '1' THEN
    RAISE EXCEPTION 'pg17: the first call answered %', answer;
  END IF;
  SELECT count(*) INTO n
  FROM public.kb_import_records AS r INNER JOIN public.kb_offers AS o ON o.id = r.offer_id_a AND o.last_seen = r.offer_stamp
  WHERE r.record_sha256 = repeat('a', 64) AND r.offers_written = 1 AND o.id = offer_id AND o.amount = 12.5;
  IF n <> 1 THEN
    RAISE EXCEPTION 'pg17: the staged row does not name the offer row';
  END IF;
  answer := public.import1_write_records(p_holder => run, p_rows => jsonb_build_array(element));
  IF answer -> 'outcomes' IS DISTINCT FROM '["known"]' OR answer -> 'records' IS DISTINCT FROM '0' OR answer -> 'offers_inserted' IS DISTINCT FROM '0' THEN
    RAISE EXCEPTION 'pg17: the second call answered %', answer;
  END IF;

  -- one closed host is cleared; a body whose record is not held is pruned, and nothing else
  INSERT INTO public.kb_import_host_closings (line_no, host, host_form, opened_sha256, opened_by, file_sha256, first_answer)
  VALUES (1, 'closed.example.test', 'source', repeat('d', 64), 'record', repeat('c', 64), '403');
  IF public.kb_import_clear_host(p_holder => run, p_host => 'closed.example.test', p_ruling => 'ruling-1',
    p_seen_before => now(), p_expect => 1, p_subdomains => false) IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION 'pg17: the closed host was not cleared';
  END IF;
  INSERT INTO public.kb_import_bodies (record_version, record_sha256, record) VALUES (1, repeat('a', 64), '{"version": 1}');
  answer := public.kb_import_prune(p_holder => run, p_unwritten_days => 7, p_body_hours => 72, p_limit => 100);
  IF answer IS DISTINCT FROM '{"unwritten": 0, "older_offer": 0, "gone_offer": 0, "bodies": 1}' THEN
    RAISE EXCEPTION 'pg17: the prune answered %', answer;
  END IF;
  answer := public.kb_import_staging_size();
  IF answer - 'bytes' IS DISTINCT FROM '{"records": 1, "held": 0, "bodies": 0, "closings_open": 0}' THEN
    RAISE EXCEPTION 'pg17: the size answered %', answer;
  END IF;
  IF public.kb_import_lease_give(p_holder => run) IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'pg17: the lease was not taken back';
  END IF;
END
$import$;
RESET ROLE;

DO $savings$
DECLARE
  me CONSTANT uuid := gen_random_uuid();
  caller record;
  answer record;
BEGIN
  INSERT INTO public.comparisons (user_id, schema_version, full_response)
  SELECT me, 2, jsonb_build_object('winner_index', 0, 'metadata', v.metadata, 'products', jsonb_build_array(
    jsonb_build_object('price', jsonb_build_object('currency', 'BHD', 'amount', v.won)),
    jsonb_build_object('price', jsonb_build_object('currency', 'BHD', 'amount', v.lost))))
  FROM (VALUES
    ('{}'::jsonb, 10, 14.5),                                                                      -- counts, saves 4.5
    ('{"result_status": "supported_result", "pair_price_sizes": {"mode": "same_size"}}', 20, 21), -- counts, saves 1
    ('{"price_size_basis": {"mode": "per_ml"}}', 10, 30),                                         -- counts, saves nothing
    ('{"result_status": "another"}', 10, 40),                                                     -- does not count
    ('{"pair_price_sizes": {"mode": "another"}}', 10, 50)) AS v (metadata, won, lost);            -- does not count
  FOR caller IN SELECT * FROM (VALUES
    ('the service role', 'service_role', NULL::uuid, 5.5, 3),
    ('the owner of the rows', 'authenticated', me, 5.5, 3),
    ('another user', 'authenticated', gen_random_uuid(), 0, 0)) AS v (who, claimed, sub, savings, decisions)
  LOOP
    PERFORM set_config('request.jwt.claim.role', caller.claimed, true),
      set_config('request.jwt.claim.sub', coalesce(caller.sub::text, ''), true),
      set_config('request.jwt.claims', jsonb_build_object('role', caller.claimed, 'sub', caller.sub)::text, true);
    EXECUTE format('SET LOCAL ROLE %I', caller.claimed);
    SELECT s.savings_bhd, s.decisions_count INTO answer FROM public.home_savings_aggregate(p_user_id => me) AS s;
    RESET ROLE;
    IF answer.savings_bhd IS DISTINCT FROM caller.savings OR answer.decisions_count IS DISTINCT FROM caller.decisions THEN
      RAISE EXCEPTION 'pg17: % reads %', caller.who, answer;
    END IF;
  END LOOP;
END
$savings$;

DO $closed$
DECLARE
  who text;
  held text;
BEGIN
  FOREACH who IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    SELECT string_agg(c.relname::text, ', ') INTO held
    FROM pg_catalog.pg_class AS c
    WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'v') AND c.relname LIKE 'kb\_%'
      AND (has_table_privilege(who, c.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN')
        OR has_any_column_privilege(who, c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'));
    IF held IS NOT NULL THEN
      RAISE EXCEPTION 'pg17: % holds a right on %', who, held;
    END IF;
    SELECT string_agg(p.proname::text, ', ') INTO held
    FROM pg_catalog.pg_proc AS p
    WHERE p.pronamespace = 'public'::regnamespace AND p.proname ~ '^(kb_import_|import1_)' AND has_function_privilege(who, p.oid, 'EXECUTE');
    IF held IS NOT NULL THEN
      RAISE EXCEPTION 'pg17: % may call %', who, held;
    END IF;
    EXECUTE format('SET LOCAL ROLE %I', who);
    BEGIN
      PERFORM public.import1_write_records(p_holder => 'run-aaaa1111', p_rows => '[]');
      RAISE EXCEPTION 'pg17: % was let in', who;
    EXCEPTION WHEN insufficient_privilege THEN
      IF SQLERRM <> 'permission denied for function import1_write_records' THEN
        RAISE;
      END IF;
    END;
    RESET ROLE;
  END LOOP;
END
$closed$;

DELETE FROM public.kb_offers WHERE merchant_id = 'testhouse.example.test';
DELETE FROM public.kb_import_records;
DELETE FROM public.kb_import_host_closings;
DELETE FROM public.kb_import_lease;
DELETE FROM public.comparisons;
