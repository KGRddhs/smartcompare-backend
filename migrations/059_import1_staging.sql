-- Migration 059 (IMPORT-1 STAGING): outside product records, their verdicts, refusals and retention.
--
-- WHAT IT DOES (no row is written, moved or deleted by this file):
--   S1  public.kb_import_records: one slim row per outside product record,
--       keyed by the sha256 of its canonical form: where it came from, the
--       judge's verdict (replaced in place when a held record is judged
--       again), the write state (written, builder_refused, withdrawn,
--       replaced), the store ids and our merchant row's host, the ids of the
--       offer rows the record inserted and the stamp it wrote on them (set
--       at insert, never updated), the group words, and the record's own
--       refusal kind. The reason, the group words and the id prefix are
--       checked by their FORMAT; their lists live in code. The store keeps
--       the fixed couplings only: accepted with a level word, skipped with
--       own_reader, the refused words with refused.
--   S2  public.kb_import_bodies: the record itself, kept only while its row is
--       held or group-held and for a bounded number of hours.
--   S3  public.kb_import_host_closings: one row per host and file whose
--       refusal closed that host for every collector, or per host and ruling
--       word of the operator's take-down, with the time it opened (NULL: no
--       lower end); open until kb_import_clear_host sets cleared_at with the
--       ruling word. Never deleted while the tables stand; the rollback
--       refuses while a row stands: a cleared closing still refuses the
--       records observed inside it.
--   S4  public.kb_import_throttles: one throttle span per host, collector,
--       run and file: marks less than a day apart share one row. Never
--       deleted while the tables stand; the rollback refuses while a row
--       stands: a record of any age is judged against every span.
--   S5  public.kb_import_lease: the one-run exclusion, one row with an expiry.
--   F1  kb_import_lease_take, kb_import_lease_renew, kb_import_lease_give.
--   F2  kb_import_clear_host: the operator's clear, under the lease; it clears
--       only the set the operator ruled on (host, time seen, count) or raises.
--   F3  kb_import_prune: the retention rule, under the lease; the only delete
--       of these tables by a role other than the owner; an offer row stays
--       while kb_offers holds one of its
--       own rows (its id with its stamp).
--   F4  kb_import_staging_size: rows, held rows, bodies, open closings, bytes.
--   No foreign key (the kb_gaps pattern), so the 056 counts of foreign keys
--   into kb_* tables stay as they are.
--
-- Service role only (the 045 pattern): row level security on with no policy;
-- REVOKE ALL from PUBLIC, anon, authenticated and service_role on every table
-- and function; then service_role gets SELECT on the tables, INSERT and UPDATE
-- on the listed columns only, and EXECUTE on the functions. No DELETE and no
-- TRUNCATE for any role but the owner (who deletes saved closings and spans
-- only on the rollback's way through): rows leave otherwise only through
-- kb_import_prune. F1 to F3
-- are SECURITY DEFINER with search_path public, every name qualified, no SQL
-- built from an argument. kb_import_prune reads kb_offers as its owner: the
-- guard refuses a sitting role that would read it through its row security,
-- and the prune runs with row security off, so a later read of kb_offers that
-- row security would filter stops with the server's error and deletes nothing.
-- No user or device column. The import job deletes from kb_offers only rows
-- it inserted itself, by their id and its stamp.
--
-- ORDER FOR THE IMPORT JOB: take the lease; prune; read the closings and the
-- marks; commit every closing and throttle row of the run BEFORE any ceiling
-- test and BEFORE its first store write; withdraw for every standing refusal
-- and delete the offer rows of every withdrawn or replaced row by id and
-- stamp; take its own rows down where a house row of the pair stands; judge
-- the whole object and take one stamp per shop; renew the lease before each
-- chunk and send no write past the lease's deadline; skip a record staging
-- already holds; commit a record's row with its offer ids and stamp BEFORE
-- the offer insert that carries them; withdraw and delete again; prune; give
-- the lease back. Dry runs take no lease.
--
-- MERGING THIS CHANGES NOTHING IN PRODUCTION: the file is written, not
-- applied, and no code reads or writes the new objects.
-- APPLY: by the owner in his own browser sign-in, in ONE sitting with the
-- operator; before it, this file and its rollback are run on a throwaway local
-- PostgreSQL with invented rows (LOCAL_RUN_059.md says the version). Needs 045 only.
-- Never between 03:30 and 06:15 local time, never while a job that writes
-- kb_* tables runs. APPLIED ONCE: the guard refuses when any table or
-- kb_import_ function of this file already exists, whatever its definition;
-- an unknown outcome is read with the check file, never by a second run.
-- CHECK (before and after): docs/investigations/2026-12-18-import-1/APPLY_059_CHECK.sql
-- SITTING: docs/investigations/2026-12-18-import-1/SITTING_059.md
-- ROLLBACK: migrations/rollback/059_import1_staging.sql

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $guard$
DECLARE
  present text;
BEGIN
  IF current_setting('server_version_num')::int < 150000 THEN
    RAISE EXCEPTION '059 guard: PostgreSQL 15 or later is needed';
  END IF;
  IF to_regclass('public.kb_products') IS NULL OR to_regclass('public.kb_offers') IS NULL THEN
    RAISE EXCEPTION '059 guard: public.kb_products or public.kb_offers is missing (045 first)';
  END IF;
  IF NOT coalesce(
       (SELECT r.rolbypassrls FROM pg_catalog.pg_roles AS r WHERE r.rolname = current_user)
       OR (SELECT pg_catalog.pg_has_role(current_user, c.relowner, 'USAGE') AND NOT c.relforcerowsecurity
             FROM pg_catalog.pg_class AS c WHERE c.oid = 'public.kb_offers'::regclass),
       false) THEN
    RAISE EXCEPTION '059 guard: the sitting role would read kb_offers through its row security (an empty read)';
  END IF;
  SELECT string_agg(o.obj, ', ')
    INTO present
    FROM unnest(ARRAY[
      'public.kb_import_records', 'public.kb_import_bodies', 'public.kb_import_host_closings',
      'public.kb_import_throttles', 'public.kb_import_lease'
    ]) AS o (obj)
   WHERE to_regclass(o.obj) IS NOT NULL;
  IF present IS NULL THEN
    SELECT string_agg(p.proname::text, ', ')
      INTO present
      FROM pg_catalog.pg_proc AS p
      JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public' AND left(p.proname::text, 10) = 'kb_import_';
  END IF;
  IF present IS NOT NULL THEN
    RAISE EXCEPTION '059 guard: already present: % (059 is applied once; read the check file)', present;
  END IF;
END
$guard$;

CREATE TABLE public.kb_import_records (
    observed_at timestamptz NOT NULL,
    judged_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    group_at timestamptz,
    withdrawn_at timestamptz,
    offer_stamp timestamptz,
    line_no integer NOT NULL CHECK (line_no BETWEEN 1 AND 3000000),
    record_version smallint NOT NULL CHECK (record_version BETWEEN 1 AND 2),
    offers_written smallint CHECK (offers_written IS NULL OR offers_written BETWEEN 0 AND 2),
    stricter boolean NOT NULL DEFAULT false,
    offer_id_a uuid,
    offer_id_b uuid,
    record_sha256 text NOT NULL CHECK (record_sha256 ~ '^[a-f0-9]{64}$'),
    sighting text NOT NULL CHECK (sighting ~ '^[a-f0-9]{64}$'),
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[a-f0-9]{64}$'),
    host text NOT NULL CHECK (char_length(host) BETWEEN 1 AND 253),
    merchant_id text CHECK (
        merchant_id IS NULL OR (
            char_length(merchant_id) BETWEEN 3 AND 253
            AND merchant_id ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?([.][a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'
        )
    ),
    category text NOT NULL CHECK (category ~ '^[a-z][a-z_]{0,31}$'),
    method text CHECK (method IS NULL OR method ~ '^[a-z][a-z_]{0,31}$'),
    collector_name text CHECK (collector_name IS NULL OR char_length(collector_name) BETWEEN 1 AND 64),
    run_id text CHECK (run_id IS NULL OR char_length(run_id) BETWEEN 1 AND 64),
    refusal text CHECK (refusal IS NULL OR refusal IN ('closing', 'throttle')),
    state text NOT NULL CHECK (state IN ('refused', 'held', 'skipped', 'accepted')),
    reason text NOT NULL CHECK (reason ~ '^[a-z][a-z_]{0,31}$'),
    level text CHECK (level IS NULL OR level IN ('A', 'B', 'C')),
    confidence text CHECK (confidence IS NULL OR confidence IN ('high', 'medium', 'low')),
    write_state text CHECK (write_state IS NULL OR write_state IN ('written', 'builder_refused', 'withdrawn', 'replaced')),
    product_id text CHECK (
        product_id IS NULL OR (char_length(product_id) BETWEEN 3 AND 512 AND octet_length(product_id) <= 1024)
    ),
    variant_id text CHECK (variant_id IS NULL OR octet_length(variant_id) <= 1536),
    group_holds text CHECK (group_holds IS NULL OR group_holds ~ '^[a-z][a-z_]{0,31}( [a-z][a-z_]{0,31}){0,7}$'),
    judge_version text NOT NULL CHECK (judge_version ~ '^j[0-9]{1,3}$'),
    CONSTRAINT kb_import_records_pkey PRIMARY KEY (record_sha256),
    CONSTRAINT kb_import_records_state_reason CHECK (
        (state = 'accepted') = (reason IN ('level_a', 'level_b', 'level_c'))
        AND (state = 'skipped') = (reason = 'own_reader')
        AND (state = 'refused') = (reason IN ('past_refusal', 'disguised', 'host_closed', 'robots_disallow', 'terms_forbid'))
    ),
    CONSTRAINT kb_import_records_level_only_accepted CHECK ((state = 'accepted') = (level IS NOT NULL)),
    CONSTRAINT kb_import_records_level_matches CHECK (level IS NULL OR reason = 'level_' || lower(level)),
    CONSTRAINT kb_import_records_confidence_only_accepted CHECK ((state = 'accepted') = (confidence IS NOT NULL)),
    CONSTRAINT kb_import_records_stricter_reason CHECK (NOT stricter OR reason IN ('robots_disallow', 'terms_forbid')),
    CONSTRAINT kb_import_records_refusal_never_accepted CHECK (refusal IS NULL OR state <> 'accepted'),
    CONSTRAINT kb_import_records_write_only_accepted CHECK (write_state IS NULL OR state = 'accepted'),
    CONSTRAINT kb_import_records_ids_only_stored CHECK (
        coalesce(write_state IN ('written', 'withdrawn', 'replaced'), false) = (product_id IS NOT NULL)
        AND (product_id IS NULL) = (variant_id IS NULL)
        AND (product_id IS NULL) = (offers_written IS NULL)
        AND (product_id IS NULL OR merchant_id IS NOT NULL)
    ),
    CONSTRAINT kb_import_records_withdrawn_time CHECK (
        coalesce(write_state IN ('withdrawn', 'replaced'), false) = (withdrawn_at IS NOT NULL)
    ),
    CONSTRAINT kb_import_records_offer_ids CHECK (
        (offer_id_a IS NULL) = (coalesce(offers_written, 0) = 0)
        AND (offer_id_b IS NULL) = (coalesce(offers_written, 0) < 2)
        AND (offer_stamp IS NULL) = (offer_id_a IS NULL)
        AND (offer_id_b IS NULL OR offer_id_b <> offer_id_a)
    ),
    CONSTRAINT kb_import_records_id_prefix CHECK (
        product_id IS NULL OR split_part(product_id, '|', 1) ~ '^[a-z][a-z_]{0,31}$'
    ),
    CONSTRAINT kb_import_records_variant_extends_product CHECK (
        variant_id IS NULL OR (
            product_id IS NOT NULL
            AND left(variant_id, char_length(product_id) + 1) = product_id || '|'
            AND char_length(variant_id) BETWEEN char_length(product_id) + 2 AND char_length(product_id) + 257
        )
    ),
    CONSTRAINT kb_import_records_group_only_unwritten CHECK (
        group_holds IS NULL OR (state = 'accepted' AND write_state IS NULL)
    ),
    CONSTRAINT kb_import_records_group_time CHECK ((group_holds IS NULL) = (group_at IS NULL))
);

CREATE INDEX idx_kb_import_records_held
    ON public.kb_import_records (reason, record_sha256) WHERE state = 'held';
CREATE INDEX idx_kb_import_records_written
    ON public.kb_import_records (variant_id, merchant_id, observed_at DESC) WHERE offers_written > 0;
CREATE INDEX idx_kb_import_records_merchant
    ON public.kb_import_records (merchant_id, observed_at DESC) WHERE write_state = 'written';
CREATE INDEX idx_kb_import_records_down
    ON public.kb_import_records (record_sha256) WHERE write_state IN ('withdrawn', 'replaced') AND offers_written > 0;
CREATE INDEX idx_kb_import_records_created
    ON public.kb_import_records (created_at);

CREATE TABLE public.kb_import_bodies (
    created_at timestamptz NOT NULL DEFAULT now(),
    record_version smallint NOT NULL CHECK (record_version BETWEEN 1 AND 2),
    record_sha256 text NOT NULL CHECK (record_sha256 ~ '^[a-f0-9]{64}$'),
    record jsonb NOT NULL CHECK (jsonb_typeof(record) = 'object'),
    CONSTRAINT kb_import_bodies_pkey PRIMARY KEY (record_sha256),
    CONSTRAINT kb_import_bodies_version_in_record CHECK (
        coalesce(
            jsonb_typeof(record -> 'version') = 'number' AND (record ->> 'version') = record_version::text,
            false
        )
    )
);

CREATE TABLE public.kb_import_host_closings (
    opened_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    cleared_at timestamptz,
    line_no integer NOT NULL CHECK (line_no BETWEEN 1 AND 3000000),
    host text NOT NULL CHECK (
        char_length(host) BETWEEN 3 AND 253
        AND host ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?([.][a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'
    ),
    host_form text NOT NULL CHECK (host_form IN ('source', 'row', 'stop')),
    opened_sha256 text NOT NULL CHECK (opened_sha256 ~ '^[a-f0-9]{64}$'),
    opened_by text NOT NULL CHECK (opened_by IN ('record', 'refusal_line', 'bad_line', 'overflow', 'takedown')),
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[a-f0-9]{64}$'),
    first_answer text NOT NULL CHECK (first_answer ~ '^([1-5][0-9][0-9]|[a-z][a-z_]{0,31})$'),
    collector_name text CHECK (collector_name IS NULL OR char_length(collector_name) BETWEEN 1 AND 64),
    run_id text CHECK (run_id IS NULL OR char_length(run_id) BETWEEN 1 AND 64),
    clear_ruling text CHECK (clear_ruling IS NULL OR clear_ruling ~ '^[a-z0-9][a-z0-9_-]{0,31}$'),
    CONSTRAINT kb_import_host_closings_pkey PRIMARY KEY (host, opened_sha256),
    CONSTRAINT kb_import_host_closings_one_per_file UNIQUE (host, file_sha256),
    CONSTRAINT kb_import_host_closings_cleared_together CHECK ((cleared_at IS NULL) = (clear_ruling IS NULL)),
    CONSTRAINT kb_import_host_closings_cleared_after CHECK (cleared_at IS NULL OR cleared_at >= created_at)
);

CREATE TABLE public.kb_import_throttles (
    marked_at timestamptz NOT NULL,
    last_marked_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    line_no integer NOT NULL CHECK (line_no BETWEEN 1 AND 3000000),
    host text NOT NULL CHECK (
        char_length(host) BETWEEN 3 AND 253
        AND host ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?([.][a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'
    ),
    collector_name text CHECK (collector_name IS NULL OR char_length(collector_name) BETWEEN 1 AND 64),
    run_id text CHECK (run_id IS NULL OR char_length(run_id) BETWEEN 1 AND 64),
    marked_sha256 text NOT NULL CHECK (marked_sha256 ~ '^[a-f0-9]{64}$'),
    marked_by text NOT NULL CHECK (marked_by IN ('record', 'refusal_line')),
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[a-f0-9]{64}$'),
    first_answer text NOT NULL CHECK (first_answer ~ '^[1-5][0-9][0-9]$'),
    CONSTRAINT kb_import_throttles_pkey PRIMARY KEY (host, marked_sha256),
    CONSTRAINT kb_import_throttles_one_per_span UNIQUE NULLS NOT DISTINCT (host, collector_name, run_id, file_sha256, marked_at),
    CONSTRAINT kb_import_throttles_marks_ordered CHECK (last_marked_at >= marked_at)
);

CREATE TABLE public.kb_import_lease (
    taken_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    lease text NOT NULL CHECK (lease = 'import'),
    holder text NOT NULL CHECK (holder ~ '^[a-z0-9][a-z0-9-]{7,63}$'),
    CONSTRAINT kb_import_lease_pkey PRIMARY KEY (lease),
    CONSTRAINT kb_import_lease_span CHECK (expires_at >= taken_at AND expires_at <= taken_at + interval '24 hours')
);

CREATE FUNCTION public.kb_import_lease_take(p_holder text, p_seconds integer)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_holder text;
BEGIN
  IF p_holder IS NULL OR p_holder !~ '^[a-z0-9][a-z0-9-]{7,63}$'
     OR p_seconds IS NULL OR p_seconds < 60 OR p_seconds > 3600 THEN
    RAISE EXCEPTION 'kb_import_lease_take: bounds out of range';
  END IF;
  INSERT INTO public.kb_import_lease AS l (lease, holder, taken_at, expires_at)
  VALUES ('import', p_holder, now(), now() + make_interval(secs => p_seconds))
  ON CONFLICT (lease) DO UPDATE
     SET holder = excluded.holder, taken_at = excluded.taken_at, expires_at = excluded.expires_at
   WHERE l.expires_at <= now()
  RETURNING l.holder INTO v_holder;
  RETURN v_holder IS NOT DISTINCT FROM p_holder;
END
$$;

CREATE FUNCTION public.kb_import_lease_renew(p_holder text, p_seconds integer)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_count integer;
BEGIN
  IF p_holder IS NULL OR p_holder !~ '^[a-z0-9][a-z0-9-]{7,63}$'
     OR p_seconds IS NULL OR p_seconds < 60 OR p_seconds > 3600 THEN
    RAISE EXCEPTION 'kb_import_lease_renew: bounds out of range';
  END IF;
  UPDATE public.kb_import_lease AS l
     SET expires_at = now() + make_interval(secs => p_seconds)
   WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > now();
  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count = 1;
END
$$;

CREATE FUNCTION public.kb_import_lease_give(p_holder text)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_count integer;
BEGIN
  UPDATE public.kb_import_lease AS l
     SET expires_at = now()
   WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > now();
  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count = 1;
END
$$;

CREATE FUNCTION public.kb_import_clear_host(
    p_holder text, p_host text, p_ruling text, p_seen_before timestamptz, p_expect integer, p_subdomains boolean
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_count integer;
BEGIN
  IF p_host IS NULL OR char_length(p_host) < 3 OR char_length(p_host) > 253
     OR p_host !~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?([.][a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'
     OR p_ruling IS NULL OR p_ruling !~ '^[a-z0-9][a-z0-9_-]{0,31}$'
     OR p_seen_before IS NULL OR p_seen_before > now()
     OR p_expect IS NULL OR p_expect < 1 OR p_expect > 10000 OR p_subdomains IS NULL THEN
    RAISE EXCEPTION 'kb_import_clear_host: bounds out of range';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM public.kb_import_lease AS l
     WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > now()
  ) THEN
    RAISE EXCEPTION 'kb_import_clear_host: the import lease is not held';
  END IF;
  PERFORM 1
     FROM public.kb_import_host_closings AS c
    WHERE c.cleared_at IS NULL AND c.created_at <= p_seen_before
      AND (c.host = p_host OR (p_subdomains AND right(c.host, char_length(p_host) + 1) = '.' || p_host))
      FOR UPDATE;
  GET DIAGNOSTICS v_count = ROW_COUNT;
  IF v_count <> p_expect THEN
    RAISE EXCEPTION 'kb_import_clear_host: % open closing(s) match, the ruling names %', v_count, p_expect;
  END IF;
  UPDATE public.kb_import_host_closings AS c
     SET cleared_at = now(), clear_ruling = p_ruling
   WHERE c.cleared_at IS NULL AND c.created_at <= p_seen_before
     AND (c.host = p_host OR (p_subdomains AND right(c.host, char_length(p_host) + 1) = '.' || p_host));
  GET DIAGNOSTICS v_count = ROW_COUNT;
  IF v_count <> p_expect THEN
    RAISE EXCEPTION 'kb_import_clear_host: % open closing(s) match, the ruling names %', v_count, p_expect;
  END IF;
  RETURN v_count;
END
$$;

CREATE FUNCTION public.kb_import_prune(p_holder text, p_unwritten_days integer, p_body_hours integer, p_limit integer)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
SET row_security = off
AS $$
DECLARE
  v_unwritten integer;
  v_older integer;
  v_gone integer;
  v_bodies integer;
BEGIN
  IF p_unwritten_days IS NULL OR p_unwritten_days < 1 OR p_unwritten_days > 30
     OR p_body_hours IS NULL OR p_body_hours < 1 OR p_body_hours > 720
     OR p_limit IS NULL OR p_limit < 1 OR p_limit > 50000 THEN
    RAISE EXCEPTION 'kb_import_prune: bounds out of range';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM public.kb_import_lease AS l
     WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > now()
  ) THEN
    RAISE EXCEPTION 'kb_import_prune: the import lease is not held';
  END IF;
  -- R1: a row with no offer is kept p_unwritten_days after it was stored.
  DELETE FROM public.kb_import_records AS d
   WHERE d.record_sha256 IN (
     SELECT r.record_sha256 FROM public.kb_import_records AS r
      WHERE r.created_at < now() - make_interval(days => p_unwritten_days)
        AND coalesce(r.offers_written, 0) = 0
      ORDER BY r.created_at
      LIMIT p_limit
   );
  GET DIAGNOSTICS v_unwritten = ROW_COUNT;
  -- R2: an older offer row of a (variant_id, merchant_id) pair goes once a newer
  --     one exists, it was stored 12 hours ago or more, and kb_offers holds none
  --     of its own rows (an id it names with the stamp it holds).
  DELETE FROM public.kb_import_records AS d
   WHERE d.record_sha256 IN (
     SELECT r.record_sha256 FROM public.kb_import_records AS r
      WHERE r.offers_written > 0
        AND r.created_at < now() - interval '12 hours'
        AND EXISTS (
          SELECT 1 FROM public.kb_import_records AS n
           WHERE n.offers_written > 0
             AND n.variant_id = r.variant_id
             AND n.merchant_id = r.merchant_id
             AND (n.observed_at, n.record_sha256) > (r.observed_at, r.record_sha256)
        )
        AND NOT EXISTS (
          SELECT 1 FROM public.kb_offers AS o
           WHERE o.id IN (r.offer_id_a, r.offer_id_b)
             AND o.last_seen = r.offer_stamp
        )
      LIMIT p_limit
   );
  GET DIAGNOSTICS v_older = ROW_COUNT;
  -- R3: an offer row goes, p_unwritten_days after it was stored, when kb_offers
  --     holds none of its own rows (an id it names with the stamp it holds).
  DELETE FROM public.kb_import_records AS d
   WHERE d.record_sha256 IN (
     SELECT r.record_sha256 FROM public.kb_import_records AS r
      WHERE r.offers_written > 0
        AND r.created_at < now() - make_interval(days => p_unwritten_days)
        AND NOT EXISTS (
          SELECT 1 FROM public.kb_offers AS o
           WHERE o.id IN (r.offer_id_a, r.offer_id_b)
             AND o.last_seen = r.offer_stamp
        )
      LIMIT p_limit
   );
  GET DIAGNOSTICS v_gone = ROW_COUNT;
  -- R4: a body stays only while its row is held or group-held, and p_body_hours at most.
  DELETE FROM public.kb_import_bodies AS d
   WHERE d.record_sha256 IN (
     SELECT b.record_sha256 FROM public.kb_import_bodies AS b
      WHERE b.created_at < now() - make_interval(hours => p_body_hours)
         OR NOT EXISTS (
           SELECT 1 FROM public.kb_import_records AS r
            WHERE r.record_sha256 = b.record_sha256
              AND (r.state = 'held' OR r.group_holds IS NOT NULL)
         )
      LIMIT p_limit
   );
  GET DIAGNOSTICS v_bodies = ROW_COUNT;
  -- Closings and throttle spans are never deleted.
  RETURN jsonb_build_object(
    'unwritten', v_unwritten, 'older_offer', v_older, 'gone_offer', v_gone, 'bodies', v_bodies
  );
END
$$;

CREATE FUNCTION public.kb_import_staging_size()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
  SELECT jsonb_build_object(
    'records', (SELECT count(*) FROM public.kb_import_records),
    'held', (SELECT count(*) FROM public.kb_import_records AS r WHERE r.state = 'held'),
    'bodies', (SELECT count(*) FROM public.kb_import_bodies),
    'closings_open', (SELECT count(*) FROM public.kb_import_host_closings AS c WHERE c.cleared_at IS NULL),
    'bytes', pg_total_relation_size('public.kb_import_records') + pg_total_relation_size('public.kb_import_bodies')
      + pg_total_relation_size('public.kb_import_host_closings') + pg_total_relation_size('public.kb_import_throttles')
      + pg_total_relation_size('public.kb_import_lease')
  )
$$;

ALTER TABLE public.kb_import_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kb_import_bodies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kb_import_host_closings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kb_import_throttles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kb_import_lease ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.kb_import_records FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON TABLE public.kb_import_bodies FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON TABLE public.kb_import_host_closings FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON TABLE public.kb_import_throttles FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON TABLE public.kb_import_lease FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.kb_import_lease_take(text, integer) FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.kb_import_lease_renew(text, integer) FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.kb_import_lease_give(text) FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.kb_import_clear_host(text, text, text, timestamptz, integer, boolean)
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.kb_import_prune(text, integer, integer, integer) FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.kb_import_staging_size() FROM PUBLIC, anon, authenticated, service_role;

GRANT SELECT ON TABLE public.kb_import_records TO service_role;
GRANT SELECT ON TABLE public.kb_import_bodies TO service_role;
GRANT SELECT ON TABLE public.kb_import_host_closings TO service_role;
GRANT SELECT ON TABLE public.kb_import_throttles TO service_role;
GRANT SELECT ON TABLE public.kb_import_lease TO service_role;
GRANT INSERT (
    observed_at, judged_at, line_no, record_version, offers_written, stricter, record_sha256, sighting,
    file_sha256, host, merchant_id, category, method, collector_name, run_id, refusal, state, reason,
    level, confidence, write_state, product_id, variant_id, group_holds, group_at, judge_version,
    offer_stamp, offer_id_a, offer_id_b
) ON TABLE public.kb_import_records TO service_role;
GRANT UPDATE (
    judged_at, offers_written, stricter, merchant_id, state, reason, level, confidence, write_state,
    product_id, variant_id, group_holds, group_at, withdrawn_at, judge_version
) ON TABLE public.kb_import_records TO service_role;
GRANT INSERT (record_version, record_sha256, record) ON TABLE public.kb_import_bodies TO service_role;
GRANT INSERT (
    opened_at, line_no, host, host_form, opened_sha256, opened_by, file_sha256, first_answer,
    collector_name, run_id
) ON TABLE public.kb_import_host_closings TO service_role;
GRANT INSERT (
    marked_at, last_marked_at, line_no, host, collector_name, run_id, marked_sha256, marked_by,
    file_sha256, first_answer
) ON TABLE public.kb_import_throttles TO service_role;
GRANT EXECUTE ON FUNCTION public.kb_import_lease_take(text, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.kb_import_lease_renew(text, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.kb_import_lease_give(text) TO service_role;
GRANT EXECUTE ON FUNCTION public.kb_import_clear_host(text, text, text, timestamptz, integer, boolean) TO service_role;
GRANT EXECUTE ON FUNCTION public.kb_import_prune(text, integer, integer, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.kb_import_staging_size() TO service_role;

COMMENT ON TABLE public.kb_import_records IS
'IMPORT-1: one slim row per outside product record, keyed by its sha256; verdict columns may be judged again; offer ids set once. Service role only.';
COMMENT ON TABLE public.kb_import_bodies IS
'IMPORT-1: the record of a held or group-held row, kept for a bounded time by kb_import_prune. Service role only.';
COMMENT ON TABLE public.kb_import_host_closings IS
'IMPORT-1: a host closed for every collector by a refusal or a take-down; open until kb_import_clear_host. '
'Never deleted while the tables stand; the rollback refuses while a row stands. Service role only.';
COMMENT ON TABLE public.kb_import_throttles IS
'IMPORT-1: a throttle span of one collector and run at a host. Never deleted while the tables stand; the rollback refuses while a row stands. Service role only.';
COMMENT ON TABLE public.kb_import_lease IS
'IMPORT-1: the one-run exclusion of the import job, one row with an expiry. Service role only.';

DO $assert$
DECLARE
  t text;
  sr oid := 'service_role'::regrole::oid;
  bad text;
  n bigint;
BEGIN
  FOREACH t IN ARRAY ARRAY[
      'kb_import_records', 'kb_import_bodies', 'kb_import_host_closings', 'kb_import_throttles', 'kb_import_lease'
  ] LOOP
    IF NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_class AS pc
        JOIN pg_catalog.pg_namespace AS ns ON ns.oid = pc.relnamespace
       WHERE ns.nspname = 'public' AND pc.relname = t AND pc.relrowsecurity
    ) THEN
      RAISE EXCEPTION '059 assert: % is missing or has row level security off', t;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_policy AS po WHERE po.polrelid = ('public.' || t)::regclass) THEN
      RAISE EXCEPTION '059 assert: % holds a policy', t;
    END IF;
    IF EXISTS (
      SELECT 1 FROM pg_catalog.pg_constraint AS k
       WHERE k.contype = 'f' AND k.conrelid = ('public.' || t)::regclass
    ) THEN
      RAISE EXCEPTION '059 assert: % holds a foreign key', t;
    END IF;
  END LOOP;
  SELECT string_agg(DISTINCT g.what, ', ')
    INTO bad
    FROM (
      SELECT pc.relname::text AS what
        FROM pg_catalog.pg_class AS pc
       CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(pc.relacl, pg_catalog.acldefault('r', pc.relowner))) AS x
       WHERE pc.relnamespace = 'public'::regnamespace AND left(pc.relname::text, 10) = 'kb_import_'
         AND pc.relkind = 'r' AND x.grantee NOT IN (pc.relowner, sr)
      UNION ALL
      SELECT pc.relname::text || '.' || a.attname::text
        FROM pg_catalog.pg_attribute AS a
        JOIN pg_catalog.pg_class AS pc ON pc.oid = a.attrelid
       CROSS JOIN LATERAL pg_catalog.aclexplode(a.attacl) AS x
       WHERE pc.relnamespace = 'public'::regnamespace AND left(pc.relname::text, 10) = 'kb_import_'
         AND pc.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped AND x.grantee NOT IN (pc.relowner, sr)
      UNION ALL
      SELECT p.proname::text
        FROM pg_catalog.pg_proc AS p
       CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(p.proacl, pg_catalog.acldefault('f', p.proowner))) AS x
       WHERE p.pronamespace = 'public'::regnamespace AND left(p.proname::text, 10) = 'kb_import_'
         AND x.grantee NOT IN (p.proowner, sr)
    ) AS g;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION '059 assert: a role other than the owner and service_role holds a privilege on %', bad;
  END IF;
  SELECT string_agg(pc.relname::text || ' ' || x.privilege_type, ', ')
    INTO bad
    FROM pg_catalog.pg_class AS pc
   CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(pc.relacl, pg_catalog.acldefault('r', pc.relowner))) AS x
   WHERE pc.relnamespace = 'public'::regnamespace AND left(pc.relname::text, 10) = 'kb_import_'
     AND pc.relkind = 'r' AND x.grantee = sr AND x.privilege_type <> 'SELECT';
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION '059 assert: service_role holds a table privilege other than SELECT: %', bad;
  END IF;
  SELECT count(*)
    INTO n
    FROM pg_catalog.pg_class AS pc
   CROSS JOIN LATERAL pg_catalog.aclexplode(pc.relacl) AS x
   WHERE pc.relnamespace = 'public'::regnamespace AND left(pc.relname::text, 10) = 'kb_import_'
     AND pc.relkind = 'r' AND x.grantee = sr AND x.privilege_type = 'SELECT';
  IF n <> 5 THEN
    RAISE EXCEPTION '059 assert: service_role holds SELECT on % of the five tables', n;
  END IF;
  WITH want AS (
    SELECT w.rel, unnest(w.cols) AS col, w.priv
      FROM (VALUES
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
    SELECT pc.relname::text AS rel, a.attname::text AS col, x.privilege_type AS priv
      FROM pg_catalog.pg_attribute AS a
      JOIN pg_catalog.pg_class AS pc ON pc.oid = a.attrelid
     CROSS JOIN LATERAL pg_catalog.aclexplode(a.attacl) AS x
     WHERE pc.relnamespace = 'public'::regnamespace AND left(pc.relname::text, 10) = 'kb_import_'
       AND pc.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped AND x.grantee = sr
  )
  SELECT count(*)
    INTO n
    FROM ((SELECT * FROM want EXCEPT SELECT * FROM got) UNION ALL (SELECT * FROM got EXCEPT SELECT * FROM want)) AS d;
  IF n <> 0 THEN
    RAISE EXCEPTION '059 assert: service_role column grants differ from this file in % place(s)', n;
  END IF;
  SELECT string_agg(f.fname, ', ')
    INTO bad
    FROM (VALUES
      ('kb_import_lease_take', true), ('kb_import_lease_renew', true), ('kb_import_lease_give', true),
      ('kb_import_clear_host', true), ('kb_import_prune', true), ('kb_import_staging_size', false)
    ) AS f (fname, definer)
   WHERE (
     SELECT count(*) FROM pg_catalog.pg_proc AS p
      WHERE p.pronamespace = 'public'::regnamespace AND p.proname = f.fname
        AND p.prosecdef = f.definer
        AND p.proconfig @> ARRAY['search_path=public']
        AND has_function_privilege('service_role', p.oid, 'EXECUTE')
        AND position('execute' in lower(p.prosrc)) = 0
   ) <> 1;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION '059 assert: function % is missing, doubled, or its security, search_path, grant or body differs', bad;
  END IF;
  SELECT count(*)
    INTO n
    FROM pg_catalog.pg_proc AS p
   WHERE p.pronamespace = 'public'::regnamespace AND left(p.proname::text, 10) = 'kb_import_';
  IF n <> 6 THEN
    RAISE EXCEPTION '059 assert: % kb_import_ functions, not 6', n;
  END IF;
END
$assert$;

COMMIT;
