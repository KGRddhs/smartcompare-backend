-- Migration 060 (IMPORT-1 WRITE): one function that writes a staged record with its offer rows.
--
-- WHAT IT DOES (no row is written, moved or deleted by this file):
--   public.import1_write_records(p_holder, p_rows): writes 1 to 100 staged records of
--   migration 059 and the offer rows of each, under the import lease, in ONE
--   transaction. An offer row and the staged row that names it by id and stamp stand
--   or fall together.
-- No table, no column, no index, no table privilege. 059's guard, its function count and
-- its rollback stay as they are: the name does not start with kb_import_.
--
-- ONE ELEMENT OF p_rows is an object of exactly three keys:
--   record  the 28 columns service_role may insert into kb_import_records without
--           offers_written, every key present, null where empty; stricter is true or false,
--           never null;
--   offers  0 to 2 objects of exactly 11 columns of kb_offers: no id, no first_seen, no
--           last_seen (this function sets the three); only size_ml and in_stock may be null;
--   w3      true only for an accepted record that is written and is the newest of its size
--           and shop in its file.
-- THE ANSWER is an object of eleven counts and "outcomes": one word for each element, in
-- the order given: known, pair_newer, pair_stands, pair_raced, offer, no_offer, refused,
-- refused_stamp, refused_capture, refused_offers.
-- offers_inserted counts the offer rows this call inserted and did not take back in the
-- same element.
--
-- THE ORDER IS 060's: inside the call the offer rows are inserted BEFORE the staged row, so
-- the staged row claims only ids that were inserted. This supersedes the sentence of 059's
-- header that commits the staged row BEFORE the offer insert: that order is for two
-- requests, and here both are one transaction.
--
-- WHAT STOPS THE WHOLE CALL (nothing of it is written): the lease is not held when the call
-- starts or when it ends, the call does not run at READ COMMITTED, p_rows has another
-- shape, or the server refuses a statement (a value that does not read, a CHECK, a missing
-- size or shop, a right, a deadlock, a timeout).
-- WHAT REFUSES ONE ELEMENT (it writes nothing; the others stand). The word refused: a key
-- too many or too few
-- in the record or in an offer, offers that are not the record's own, a w3 that does not fit
-- the record, an amount that is NaN or that the column would not keep as it was sent (three
-- decimals), an observed_at or offer_stamp that is not finite, an observed_at more than a
-- day ahead, an offer_stamp more than an hour ahead. When nothing of that is wrong, the
-- first of these three words that fits:
--   refused_stamp    an offer_stamp later than the record's observed_at;
--   refused_capture  an offer whose captured_at is not the record's observed_at;
--   refused_offers   two offers that are not one sale price below one list price in one
--                    market and one currency.
-- A NULL IN AN OFFER: in variant_id, merchant_id, evidence_rung, amount or captured_at it
-- refuses the element, and so does one in market, observed_currency or list_vs_sale when the
-- record brings two offers. In the only offer of a record a null in one of these three, and
-- in any offer a null canonical_url, stops the call when the offer is written.
-- A NULL IN A RECORD: a null size, shop, id, stamp or observed_at that its offers need, and
-- a null state or write_state with w3 true, refuse the element; any other null in a column
-- that 059 keeps NOT NULL stops the call when the row is written.
-- TIMES: the caller sends every time with Z or a numeric offset. The function does not test it.
-- Why: a time that ends in zone letters can read as another moment on PostgreSQL 17 than on 18.
--
-- ONE CALL AT A TIME: a call that holds the lease takes a lock of its own and keeps it until
-- its commit. A second call waits there and then sees the first one's rows.
--
-- LIMITS: after a newer record that wrote no offer, an older record of the same size and
-- shop that is sent later can still get its offer. The prune of 059 widens this: it deletes
-- a staged row that names no standing offer once the row was stored the number of days ago
-- that the import job gives it (two, as planned), and then nothing remembers the newer
-- record. So files are applied oldest first. And while an offer of the import stands,
-- one of our own readers that fetched the same offer before its time stamp and writes after
-- it gets the server's error kb_offers_seen_order on that one update. Keeping the import
-- away from shops that our own readers read is the import judge's task; the function does
-- not test it.
--
-- Service role only. SECURITY INVOKER: the function holds no right of its own and uses the
-- rights 045 and 059 gave service_role. Row security is off for its reads: a read that row
-- security would filter stops with the server's error and never answers "no row".
--
-- MERGING THIS CHANGES NOTHING IN PRODUCTION: the file is written, not applied, and no code
-- calls the function.
-- APPLY: by the owner in his own browser sign-in, in ONE sitting with the operator, AFTER
-- 059 (the guard refuses without it). APPLIED ONCE: the guard refuses when the function
-- exists; an unknown outcome is read with the check file, never by a second run.
-- LOCAL RUN: docs/investigations/2026-12-22-import-1-write/LOCAL_RUN_060.md
-- CHECK (before and after): docs/investigations/2026-12-22-import-1-write/APPLY_060_CHECK.sql
-- SITTING: docs/investigations/2026-12-22-import-1-write/SITTING_060.md
-- ROLLBACK: migrations/rollback/060_import1_write_records.sql (BEFORE 059's rollback)

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $guard$
BEGIN
  IF current_setting('server_version_num')::int < 150000 THEN
    RAISE EXCEPTION '060 guard: PostgreSQL 15 or later is needed';
  END IF;
  IF to_regclass('public.kb_offers') IS NULL OR to_regclass('public.kb_import_records') IS NULL
     OR to_regclass('public.kb_import_lease') IS NULL THEN
    RAISE EXCEPTION '060 guard: public.kb_offers, public.kb_import_records or public.kb_import_lease is missing (045, then 059 first)';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_constraint AS k
     WHERE k.conrelid = 'public.kb_offers'::regclass AND k.conname = 'kb_offers_observation' AND k.contype = 'u'
  ) THEN
    RAISE EXCEPTION '060 guard: the constraint kb_offers_observation is missing';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_roles AS r WHERE r.rolname = 'service_role' AND r.rolbypassrls
  ) THEN
    RAISE EXCEPTION '060 guard: service_role does not bypass row security (every call would stop)';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.pg_proc AS p
     WHERE p.pronamespace = 'public'::regnamespace AND p.proname = 'import1_write_records'
  ) THEN
    RAISE EXCEPTION '060 guard: already present: import1_write_records (060 is applied once; read the check file)';
  END IF;
END
$guard$;

CREATE FUNCTION public.import1_write_records(p_holder text, p_rows jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
SET row_security = off
AS $$
DECLARE
  c_element_keys CONSTANT text[] := ARRAY['record', 'offers', 'w3'];
  c_record_keys CONSTANT text[] := ARRAY[
    'observed_at', 'judged_at', 'line_no', 'record_version', 'stricter', 'record_sha256', 'sighting',
    'file_sha256', 'host', 'merchant_id', 'category', 'method', 'collector_name', 'run_id', 'refusal',
    'state', 'reason', 'level', 'confidence', 'write_state', 'product_id', 'variant_id', 'group_holds',
    'group_at', 'judge_version', 'offer_stamp', 'offer_id_a', 'offer_id_b'
  ];
  c_offer_keys CONSTANT text[] := ARRAY[
    'variant_id', 'merchant_id', 'market', 'amount', 'observed_currency', 'evidence_rung', 'size_ml',
    'list_vs_sale', 'in_stock', 'captured_at', 'canonical_url'
  ];
  v_ok boolean;
  v_count integer := 0;
  v_item jsonb;
  v_rec public.kb_import_records;
  v_offer public.kb_offers;
  v_first public.kb_offers;
  v_old record;
  v_sent integer;
  v_w3 boolean;
  v_id uuid;
  v_kept uuid[];
  v_word text;
  v_why text;
  v_words text[] := '{}';
  -- one element's counts, set to 0 for each element
  v_replaced integer;
  v_deleted integer;
  v_left integer;
  v_absent integer;
  v_missed integer;
  -- the call's counts, added only for an element whose staged row was written
  v_all_replaced integer := 0;
  v_all_deleted integer := 0;
  v_all_left integer := 0;
  v_all_absent integer := 0;
  v_all_missed integer := 0;
  v_all_inserted integer := 0;
BEGIN
  -- 0. The lease, then the shape of p_rows: nothing is written before both hold.
  IF NOT EXISTS (
    SELECT 1 FROM public.kb_import_lease AS l
     WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > now()
  ) THEN
    RAISE EXCEPTION 'import1_write_records: the import lease is not held';
  END IF;
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'import1_write_records: the call needs read committed';
  END IF;
  -- One call at a time, until the commit: a second call waits here and then sees the first one's rows.
  PERFORM pg_catalog.pg_advisory_xact_lock(1060060);
  v_ok := coalesce(jsonb_typeof(p_rows) = 'array', false);
  IF v_ok THEN
    v_count := jsonb_array_length(p_rows);
    v_ok := v_count BETWEEN 1 AND 100;
  END IF;
  IF v_ok THEN
    FOR v_i IN 0 .. v_count - 1 LOOP
      v_item := p_rows -> v_i;
      v_ok := jsonb_typeof(v_item) = 'object';
      IF v_ok THEN
        v_ok := (v_item - c_element_keys) = '{}'::jsonb
          AND coalesce(jsonb_typeof(v_item -> 'record') = 'object', false)
          AND coalesce(jsonb_typeof(v_item -> 'offers') = 'array', false)
          AND coalesce(jsonb_typeof(v_item -> 'w3') = 'boolean', false);
      END IF;
      EXIT WHEN NOT v_ok;
    END LOOP;
  END IF;
  IF NOT v_ok THEN
    RAISE EXCEPTION 'import1_write_records: p_rows is not an array of 1 to 100 elements of record, offers and w3';
  END IF;

  FOR v_i IN 0 .. v_count - 1 LOOP
    v_item := p_rows -> v_i;
    v_word := NULL;
    v_why := NULL;
    v_kept := '{}';
    v_replaced := 0;
    v_deleted := 0;
    v_left := 0;
    v_absent := 0;
    v_missed := 0;
    BEGIN
      -- 1. CONTENT: the offers are the record's own, by size, shop, id, stamp and rung.
      v_sent := jsonb_array_length(v_item -> 'offers');
      v_w3 := (v_item ->> 'w3')::boolean;
      v_ok := v_sent <= 2
        AND ((v_item -> 'record') - c_record_keys) = '{}'::jsonb
        AND (SELECT count(*) FROM pg_catalog.jsonb_object_keys(v_item -> 'record')) = cardinality(c_record_keys);
      IF v_ok THEN
        v_rec := jsonb_populate_record(NULL::public.kb_import_records, v_item -> 'record');
        v_ok := (v_rec.offer_id_a IS NOT NULL) = (v_sent > 0)
          AND (v_rec.offer_id_b IS NOT NULL) = (v_sent = 2)
          AND (v_rec.offer_stamp IS NOT NULL) = (v_sent > 0)
          AND coalesce(v_rec.offer_id_a <> v_rec.offer_id_b, true)
          AND (v_w3 OR v_sent = 0)
          AND (NOT v_w3 OR coalesce(v_rec.state = 'accepted' AND v_rec.write_state = 'written', false))
          AND coalesce(isfinite(v_rec.observed_at) AND v_rec.observed_at <= now() + interval '1 day', true)
          AND coalesce(isfinite(v_rec.offer_stamp) AND v_rec.offer_stamp <= now() + interval '1 hour', true);
        IF v_rec.offer_stamp > v_rec.observed_at THEN
          v_why := 'refused_stamp';
        END IF;
      END IF;
      FOR v_j IN 0 .. v_sent - 1 LOOP
        EXIT WHEN NOT v_ok;
        v_ok := jsonb_typeof(v_item -> 'offers' -> v_j) = 'object';
        IF v_ok THEN
          v_ok := ((v_item -> 'offers' -> v_j) - c_offer_keys) = '{}'::jsonb
            AND (SELECT count(*) FROM pg_catalog.jsonb_object_keys(v_item -> 'offers' -> v_j)) = cardinality(c_offer_keys);
        END IF;
        IF v_ok THEN
          v_offer := jsonb_populate_record(NULL::public.kb_offers, v_item -> 'offers' -> v_j);
          v_ok := coalesce(
            v_offer.variant_id = v_rec.variant_id AND v_offer.merchant_id = v_rec.merchant_id
            AND v_offer.evidence_rung = 'expected_missing' AND v_offer.amount <> 'NaN'::numeric
            AND (v_item -> 'offers' -> v_j ->> 'amount')::numeric = v_offer.amount, false);
          IF (v_offer.captured_at = v_rec.observed_at) IS NOT TRUE THEN
            v_why := coalesce(v_why, 'refused_capture');
          END IF;
          IF v_j = 0 THEN
            v_first := v_offer;
          END IF;
        END IF;
      END LOOP;
      IF NOT v_ok THEN
        v_why := 'refused';
      ELSIF v_why IS NULL AND v_sent = 2 AND (
        v_first.market = v_offer.market AND v_first.observed_currency = v_offer.observed_currency
        AND ((v_first.list_vs_sale = 'sale' AND v_offer.list_vs_sale = 'list' AND v_first.amount < v_offer.amount)
          OR (v_first.list_vs_sale = 'list' AND v_offer.list_vs_sale = 'sale' AND v_offer.amount < v_first.amount))
      ) IS NOT TRUE THEN
        v_why := 'refused_offers';
      END IF;
      IF v_why IS NOT NULL THEN
        RAISE EXCEPTION 'import1_write_records: an element is refused' USING ERRCODE = 'KB601';
      END IF;

      -- 2. KNOWN: a record staging holds, in any state, writes nothing.
      IF EXISTS (SELECT 1 FROM public.kb_import_records AS r WHERE r.record_sha256 = v_rec.record_sha256) THEN
        v_word := 'known';
      ELSE
        -- 3. W3: a record of the pair at or after this one keeps its place; otherwise the
        --    pair's own older rows are replaced and their offer rows deleted, by id, stamp and rung.
        IF v_w3 THEN
          IF EXISTS (
            SELECT 1 FROM public.kb_import_records AS r
             WHERE r.variant_id = v_rec.variant_id AND r.merchant_id = v_rec.merchant_id AND r.offers_written > 0
               AND (r.observed_at, r.record_sha256) >= (v_rec.observed_at, v_rec.record_sha256)
          ) THEN
            v_word := 'pair_newer';
          ELSE
            FOR v_old IN
              UPDATE public.kb_import_records AS r
                 SET write_state = 'replaced', withdrawn_at = now()
               WHERE r.variant_id = v_rec.variant_id AND r.merchant_id = v_rec.merchant_id
                 AND r.write_state = 'written' AND r.offers_written > 0
                 AND (r.observed_at, r.record_sha256) < (v_rec.observed_at, v_rec.record_sha256)
              RETURNING r.offer_id_a, r.offer_id_b, r.offer_stamp
            LOOP
              v_replaced := v_replaced + 1;
              FOREACH v_id IN ARRAY array_remove(ARRAY[v_old.offer_id_a, v_old.offer_id_b], NULL) LOOP
                DELETE FROM public.kb_offers AS o
                 WHERE o.id = v_id AND o.last_seen = v_old.offer_stamp AND o.evidence_rung = 'expected_missing';
                IF FOUND THEN
                  v_deleted := v_deleted + 1;
                ELSIF EXISTS (SELECT 1 FROM public.kb_offers AS o WHERE o.id = v_id) THEN
                  v_left := v_left + 1;
                ELSE
                  v_absent := v_absent + 1;
                END IF;
              END LOOP;
            END LOOP;
          END IF;
        END IF;

        IF v_word IS NULL AND v_sent > 0 THEN
          -- 4. STANDS: any offer row of the pair stands, whoever wrote it.
          IF EXISTS (
            SELECT 1 FROM public.kb_offers AS o
             WHERE o.variant_id = v_rec.variant_id AND o.merchant_id = v_rec.merchant_id
          ) THEN
            v_word := 'pair_stands';
          ELSE
            -- 5. THE OFFERS FIRST: the id and the two seen times are the record's.
            FOR v_j IN 0 .. v_sent - 1 LOOP
              v_offer := jsonb_populate_record(NULL::public.kb_offers, v_item -> 'offers' -> v_j);
              v_id := CASE WHEN v_j = 0 THEN v_rec.offer_id_a ELSE v_rec.offer_id_b END;
              INSERT INTO public.kb_offers (
                id, variant_id, merchant_id, market, amount, observed_currency, evidence_rung, size_ml,
                list_vs_sale, in_stock, first_seen, last_seen, captured_at, canonical_url
              ) VALUES (
                v_id, v_offer.variant_id, v_offer.merchant_id, v_offer.market, v_offer.amount,
                v_offer.observed_currency, v_offer.evidence_rung, v_offer.size_ml, v_offer.list_vs_sale,
                v_offer.in_stock, v_rec.offer_stamp, v_rec.offer_stamp, v_offer.captured_at, v_offer.canonical_url
              ) ON CONFLICT ON CONSTRAINT kb_offers_observation DO NOTHING;
              IF FOUND THEN
                v_kept := v_kept || v_id;
              ELSE
                v_missed := v_missed + 1;
              END IF;
            END LOOP;
            -- 6. CHECK AFTER: another writer's row of the pair landed meanwhile: ours go.
            IF cardinality(v_kept) = 0 OR EXISTS (
              SELECT 1 FROM public.kb_offers AS o
               WHERE o.variant_id = v_rec.variant_id AND o.merchant_id = v_rec.merchant_id AND o.id <> ALL (v_kept)
            ) THEN
              DELETE FROM public.kb_offers AS o WHERE o.id = ANY (v_kept);
              v_kept := '{}';
              v_word := 'pair_raced';
            ELSE
              v_word := 'offer';
            END IF;
          END IF;
        END IF;
        v_word := coalesce(v_word, 'no_offer');

        -- 7. THE STAGED ROW: it names the ids that stand, and no other.
        INSERT INTO public.kb_import_records (
          observed_at, judged_at, line_no, record_version, offers_written, stricter, record_sha256, sighting,
          file_sha256, host, merchant_id, category, method, collector_name, run_id, refusal, state, reason,
          level, confidence, write_state, product_id, variant_id, group_holds, group_at, judge_version,
          offer_stamp, offer_id_a, offer_id_b
        ) VALUES (
          v_rec.observed_at, v_rec.judged_at, v_rec.line_no, v_rec.record_version,
          CASE WHEN v_rec.write_state = 'written' THEN cardinality(v_kept) END, v_rec.stricter,
          v_rec.record_sha256, v_rec.sighting, v_rec.file_sha256, v_rec.host, v_rec.merchant_id, v_rec.category,
          v_rec.method, v_rec.collector_name, v_rec.run_id, v_rec.refusal, v_rec.state, v_rec.reason,
          v_rec.level, v_rec.confidence, v_rec.write_state, v_rec.product_id, v_rec.variant_id,
          v_rec.group_holds, v_rec.group_at, v_rec.judge_version,
          CASE WHEN cardinality(v_kept) > 0 THEN v_rec.offer_stamp END, v_kept[1], v_kept[2]
        ) ON CONFLICT (record_sha256) DO NOTHING;
        IF NOT FOUND THEN
          RAISE EXCEPTION 'import1_write_records: staged meanwhile' USING ERRCODE = 'KB602';
        END IF;
      END IF;
    EXCEPTION
      -- The server has undone every write of this element, and of no other. Any other error stops the call.
      WHEN SQLSTATE 'KB601' THEN
        v_word := v_why;
      WHEN SQLSTATE 'KB602' THEN
        v_word := 'known';
    END;
    v_words := v_words || v_word;
    IF v_word NOT IN ('known', 'refused', 'refused_stamp', 'refused_capture', 'refused_offers') THEN
      v_all_replaced := v_all_replaced + v_replaced;
      v_all_deleted := v_all_deleted + v_deleted;
      v_all_left := v_all_left + v_left;
      v_all_absent := v_all_absent + v_absent;
      v_all_missed := v_all_missed + v_missed;
      v_all_inserted := v_all_inserted + cardinality(v_kept);
    END IF;
  END LOOP;

  -- 8. THE LEASE AGAIN, by the clock: a call that waited on a lock past its lease is undone whole.
  IF NOT EXISTS (
    SELECT 1 FROM public.kb_import_lease AS l
     WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > clock_timestamp()
  ) THEN
    RAISE EXCEPTION 'import1_write_records: the import lease is not held';
  END IF;

  -- THE ANSWER: eleven counts, and one word for each element in the order given.
  RETURN jsonb_build_object(
    'records', v_count - cardinality(array_positions(v_words, 'known'))
      - cardinality(array_positions(v_words, 'refused'))
      - cardinality(array_positions(v_words, 'refused_stamp'))
      - cardinality(array_positions(v_words, 'refused_capture'))
      - cardinality(array_positions(v_words, 'refused_offers')),
    'known', cardinality(array_positions(v_words, 'known')),
    'pair_newer', cardinality(array_positions(v_words, 'pair_newer')),
    'pair_stands', cardinality(array_positions(v_words, 'pair_stands')),
    'pair_raced', cardinality(array_positions(v_words, 'pair_raced')),
    'replaced', v_all_replaced,
    'offers_inserted', v_all_inserted,
    'offers_not_inserted', v_all_missed,
    'offers_deleted', v_all_deleted,
    'offers_left', v_all_left,
    'offers_absent', v_all_absent,
    'outcomes', to_jsonb(v_words)
  );
END
$$;

REVOKE ALL ON FUNCTION public.import1_write_records(text, jsonb) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.import1_write_records(text, jsonb) TO service_role;

COMMENT ON FUNCTION public.import1_write_records(text, jsonb) IS
'IMPORT-1: writes staged records with their offer rows in one transaction under the import lease. Service role only.';

DO $assert$
DECLARE
  n bigint;
  bad text;
BEGIN
  SELECT count(*)
    INTO n
    FROM pg_catalog.pg_proc AS p
   WHERE p.pronamespace = 'public'::regnamespace AND p.proname = 'import1_write_records';
  IF n <> 1 THEN
    RAISE EXCEPTION '060 assert: % functions named import1_write_records, not 1', n;
  END IF;
  SELECT count(*)
    INTO n
    FROM pg_catalog.pg_proc AS p
   WHERE p.oid = 'public.import1_write_records(text, jsonb)'::regprocedure
     AND NOT p.prosecdef
     AND p.provolatile = 'v'
     AND p.proconfig @> ARRAY['search_path=public', 'row_security=off']
     AND has_function_privilege('service_role', p.oid, 'EXECUTE')
     AND position('execute' in lower(p.prosrc)) = 0;
  IF n <> 1 THEN
    RAISE EXCEPTION '060 assert: the security, volatility, settings, grant or body of import1_write_records differs';
  END IF;
  SELECT string_agg(DISTINCT CASE WHEN x.grantee = 0 THEN 'PUBLIC' ELSE pg_catalog.pg_get_userbyid(x.grantee)::text END, ', ')
    INTO bad
    FROM pg_catalog.pg_proc AS p
   CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(p.proacl, pg_catalog.acldefault('f', p.proowner))) AS x
   WHERE p.oid = 'public.import1_write_records(text, jsonb)'::regprocedure
     AND x.grantee NOT IN (p.proowner, 'service_role'::regrole::oid);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION '060 assert: a role other than the owner and service_role holds EXECUTE: %', bad;
  END IF;
END
$assert$;

COMMIT;
