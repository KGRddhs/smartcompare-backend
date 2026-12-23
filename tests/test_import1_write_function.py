"""Outside product records, the write function: the rows of migration 060 read as text.

The change adds migrations/060_import1_write_records.sql (one function that writes a
staged record with its offer rows under the import lease), its rollback
migrations/rollback/060_import1_write_records.sql and the docs folder
docs/investigations/2026-12-22-import-1-write/ (README.md, the read-only check
APPLY_060_CHECK.sql, the sitting page SITTING_060.md and the local-run page
LOCAL_RUN_060.md). Nothing is applied by the merge: the owner of the project applies the
file by hand at one sitting, after migration 059.

Nothing here touches a database: every row is a text or AST scan of repository files. No
network, no import of app/ or scripts/. A row whose file is missing fails on an
AssertionError from _require or _repo_bytes (never an import error). Rows named *_w* are
the rows of the new text; rows named *_c* are CONTROL rows that hold before and after.
The SQL readers follow tests/test_import1_store.py (not imported). Pure ASCII, LF.
"""

from __future__ import annotations

import ast
import base64
import fnmatch
import hashlib
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIG = ROOT / "migrations"
RB = MIG / "rollback"
FN = "import1_write_records"
NUM = "060"
NAME = NUM + "_import1_write_records.sql"
UP = MIG / NAME
DOWN = RB / NAME
UP_REL = "migrations/" + NAME
DOWN_REL = "migrations/rollback/" + NAME
DOCS_REL = "docs/investigations/2026-12-22-import-1-write"
DOCS = ROOT / DOCS_REL
CHECK_NAME = "APPLY_060_CHECK.sql"
SITTING_NAME = "SITTING_060.md"
LOCAL_RUN_NAME = "LOCAL_RUN_060.md"
RECORD_NAME = "APPLY_060_RECORD.md"
CHECK = DOCS / CHECK_NAME
SITTING = DOCS / SITTING_NAME
LOCAL_RUN = DOCS / LOCAL_RUN_NAME
README = DOCS / "README.md"
STAGING = "059_import1_staging.sql"
UP_059 = MIG / STAGING
DOWN_059 = RB / STAGING
TEST_REL = "tests/test_import1_write_function.py"
RETIRE_REL = "tests/test_s81_s22b_self_critique_retire.py"

#: The area of the change, as repository paths.
AREA = (
    UP_REL,
    DOWN_REL,
    DOCS_REL + "/README.md",
    DOCS_REL + "/" + CHECK_NAME,
    DOCS_REL + "/" + SITTING_NAME,
    DOCS_REL + "/" + LOCAL_RUN_NAME,
    DOCS_REL + "/" + RECORD_NAME,
    TEST_REL,
    RETIRE_REL,
    ".github/black-clean-paths.txt",
)

#: The statements of the up file, in order: how each one starts.
STATEMENT_HEADS = (
    "BEGIN",
    "SET LOCAL lock_timeout = '5s'",
    "DO $$",
    "CREATE FUNCTION public.import1_write_records(",
    "REVOKE ",
    "GRANT ",
    "COMMENT ON FUNCTION ",
    "DO $$",
    "COMMIT",
)

#: The header's sentences and paths (comment marks dropped, white space compacted).
HEADER_NEEDLES = (
    "MERGING THIS CHANGES NOTHING IN PRODUCTION: the file is written, not applied",
    "and no code calls the function.",
    "in ONE sitting with the operator, AFTER 059 (the guard refuses without it)",
    "LOCAL RUN: " + DOCS_REL + "/" + LOCAL_RUN_NAME,
    "CHECK (before and after): " + DOCS_REL + "/" + CHECK_NAME,
    "SITTING: " + DOCS_REL + "/" + SITTING_NAME,
    "ROLLBACK: " + DOWN_REL + " (BEFORE 059's rollback)",
)
SUPERSEDES = """
This supersedes the sentence of 059's header that commits the staged row BEFORE the
offer insert
"""

#: The guard's five refusals, each with its condition, in the order of the file.
GUARD_PARTS = (
    """
    IF current_setting('server_version_num')::int < 150000 THEN
      RAISE EXCEPTION '060 guard: PostgreSQL 15 or later is needed';
    END IF;
    """,
    """
    IF to_regclass('public.kb_offers') IS NULL
      OR to_regclass('public.kb_import_records') IS NULL
      OR to_regclass('public.kb_import_lease') IS NULL THEN
      RAISE EXCEPTION '060 guard: public.kb_offers, public.kb_import_records or
      public.kb_import_lease is missing (045, then 059 first)';
    END IF;
    """,
    """
    IF NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_constraint AS k
      WHERE k.conrelid = 'public.kb_offers'::regclass
      AND k.conname = 'kb_offers_observation' AND k.contype = 'u'
    ) THEN
      RAISE EXCEPTION '060 guard: the constraint kb_offers_observation is missing';
    END IF;
    """,
    """
    IF NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_roles AS r
      WHERE r.rolname = 'service_role' AND r.rolbypassrls
    ) THEN
      RAISE EXCEPTION '060 guard: service_role does not bypass row security
      (every call would stop)';
    END IF;
    """,
    """
    IF EXISTS (
      SELECT 1 FROM pg_catalog.pg_proc AS p
      WHERE p.pronamespace = 'public'::regnamespace
      AND p.proname = 'import1_write_records'
    ) THEN
      RAISE EXCEPTION '060 guard: already present: import1_write_records
      (060 is applied once; read the check file)';
    END IF;
    """,
)

HEAD = """
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER
SET search_path = public SET row_security = off
"""

#: Straight after the first lease test: the isolation level the later reads need.
READ_COMMITTED = """
IF current_setting('transaction_isolation') <> 'read committed' THEN
  RAISE EXCEPTION 'import1_write_records: the call needs read committed';
END IF;
"""

#: Then one lock until the commit, before the shape of p_rows is tested.
ONE_AT_A_TIME = """
END IF;
PERFORM pg_catalog.pg_advisory_xact_lock(1060060);
v_ok := coalesce(jsonb_typeof(p_rows) = 'array', false);
"""

#: Step 0's test of the shape of p_rows, whole.
SHAPE = """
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
  RAISE EXCEPTION 'import1_write_records: p_rows is not an array of 1 to 100
  elements of record, offers and w3';
END IF;
"""

#: Step 1's content test, whole: from the count of the offers to the refusal.
CONTENT = """
v_sent := jsonb_array_length(v_item -> 'offers');
v_w3 := (v_item ->> 'w3')::boolean;
v_ok := v_sent <= 2
  AND ((v_item -> 'record') - c_record_keys) = '{}'::jsonb
  AND (SELECT count(*) FROM pg_catalog.jsonb_object_keys(v_item -> 'record'))
  = cardinality(c_record_keys);
IF v_ok THEN
  v_rec := jsonb_populate_record(NULL::kb_import_records, v_item -> 'record');
  v_ok := (v_rec.offer_id_a IS NOT NULL) = (v_sent > 0)
    AND (v_rec.offer_id_b IS NOT NULL) = (v_sent = 2)
    AND (v_rec.offer_stamp IS NOT NULL) = (v_sent > 0)
    AND coalesce(v_rec.offer_id_a <> v_rec.offer_id_b, true)
    AND (v_w3 OR v_sent = 0)
    AND (NOT v_w3 OR coalesce(v_rec.state = 'accepted'
    AND v_rec.write_state = 'written', false))
    AND coalesce(isfinite(v_rec.observed_at)
    AND v_rec.observed_at <= now() + interval '1 day', true)
    AND coalesce(isfinite(v_rec.offer_stamp)
    AND v_rec.offer_stamp <= now() + interval '1 hour', true);
END IF;
FOR v_j IN 0 .. v_sent - 1 LOOP
  EXIT WHEN NOT v_ok;
  v_ok := jsonb_typeof(v_item -> 'offers' -> v_j) = 'object';
  IF v_ok THEN
    v_ok := ((v_item -> 'offers' -> v_j) - c_offer_keys) = '{}'::jsonb
      AND (SELECT count(*) FROM
      pg_catalog.jsonb_object_keys(v_item -> 'offers' -> v_j))
      = cardinality(c_offer_keys);
  END IF;
  IF v_ok THEN
    v_offer := jsonb_populate_record(NULL::kb_offers, v_item -> 'offers' -> v_j);
    v_ok := coalesce(
    v_offer.variant_id = v_rec.variant_id
    AND v_offer.merchant_id = v_rec.merchant_id
    AND v_offer.evidence_rung = 'expected_missing'
    AND v_offer.amount <> 'NaN'::numeric
    AND (v_item -> 'offers' -> v_j ->> 'amount')::numeric = v_offer.amount, false);
  END IF;
END LOOP;
IF NOT v_ok THEN
  RAISE EXCEPTION 'import1_write_records: an element is refused'
  USING ERRCODE = 'KB601';
END IF;
"""

#: The offer columns the function sets itself: column -> the exact value text.
OFFER_VALUES = {
    "id": "v_id",
    "first_seen": "v_rec.offer_stamp",
    "last_seen": "v_rec.offer_stamp",
}

WRITTEN = "CASE WHEN v_rec.write_state = 'written' THEN cardinality(v_kept) END"

#: The staged columns whose value is not the record's own: column -> the exact text.
RECORD_VALUES = {
    "offers_written": WRITTEN,
    "offer_stamp": "CASE WHEN cardinality(v_kept) > 0 THEN v_rec.offer_stamp END",
    "offer_id_a": "v_kept[1]",
    "offer_id_b": "v_kept[2]",
}

#: The order inside one element; each text stands exactly once.
ORDER = (
    "v_word := 'known'; ELSE IF v_w3 THEN",
    "v_word := 'pair_newer'; ELSE FOR v_old IN",
    "END IF; END IF; IF v_word IS NULL AND v_sent > 0 THEN IF EXISTS",
    "v_word := 'pair_stands'; ELSE FOR v_j IN 0 .. v_sent - 1 LOOP",
    "INSERT INTO kb_offers (",
    "v_word := 'pair_raced'; ELSE v_word := 'offer'; END IF; END IF; END IF;",
    "v_word := coalesce(v_word, 'no_offer');",
    "INSERT INTO kb_import_records (",
)

#: Step 3's parts, in order: the newer row, the replace, the delete, the two counts.
W3_PARTS = (
    """
    IF EXISTS (
      SELECT 1 FROM kb_import_records AS r
      WHERE r.variant_id = v_rec.variant_id AND r.merchant_id = v_rec.merchant_id
      AND r.offers_written > 0
      AND (r.observed_at, r.record_sha256)
      >= (v_rec.observed_at, v_rec.record_sha256)
    ) THEN
      v_word := 'pair_newer';
    ELSE
    """,
    """
    FOR v_old IN
      UPDATE kb_import_records AS r
      SET write_state = 'replaced', withdrawn_at = now()
      WHERE r.variant_id = v_rec.variant_id AND r.merchant_id = v_rec.merchant_id
      AND r.write_state = 'written' AND r.offers_written > 0
      AND (r.observed_at, r.record_sha256)
      < (v_rec.observed_at, v_rec.record_sha256)
      RETURNING r.offer_id_a, r.offer_id_b, r.offer_stamp
    LOOP
      v_replaced := v_replaced + 1;
    """,
    """
    FOREACH v_id IN ARRAY
    array_remove(ARRAY[v_old.offer_id_a, v_old.offer_id_b], NULL) LOOP
      DELETE FROM kb_offers AS o
      WHERE o.id = v_id AND o.last_seen = v_old.offer_stamp
      AND o.evidence_rung = 'expected_missing';
      IF FOUND THEN
        v_deleted := v_deleted + 1;
    """,
    """
    ELSIF EXISTS (SELECT 1 FROM kb_offers AS o WHERE o.id = v_id) THEN
      v_left := v_left + 1;
    ELSE
      v_absent := v_absent + 1;
    END IF;
    """,
)

#: The main loop's opening: the word, the kept ids and the five counts start anew.
ELEMENT_START = """
FOR v_i IN 0 .. v_count - 1 LOOP
  v_item := p_rows -> v_i;
  v_word := NULL;
  v_kept := '{}';
  v_replaced := 0;
  v_deleted := 0;
  v_left := 0;
  v_absent := 0;
  v_missed := 0;
  BEGIN
"""
AFTER_BLOCK = """
END;
v_words := v_words || v_word;
IF v_word NOT IN ('known', 'refused') THEN
"""

HANDLERS = """
EXCEPTION
WHEN SQLSTATE 'KB601' THEN v_word := 'refused';
WHEN SQLSTATE 'KB602' THEN v_word := 'known';
END;
"""

RECORDS = (
    "v_count - cardinality(array_positions(v_words, 'known'))"
    " - cardinality(array_positions(v_words, 'refused'))"
)

#: The answer: key -> its expression, in the order of the file.
ANSWER = {
    "records": RECORDS,
    "known": "cardinality(array_positions(v_words, 'known'))",
    "pair_newer": "cardinality(array_positions(v_words, 'pair_newer'))",
    "pair_stands": "cardinality(array_positions(v_words, 'pair_stands'))",
    "pair_raced": "cardinality(array_positions(v_words, 'pair_raced'))",
    "replaced": "v_all_replaced",
    "offers_inserted": "v_all_inserted",
    "offers_not_inserted": "v_all_missed",
    "offers_deleted": "v_all_deleted",
    "offers_left": "v_all_left",
    "offers_absent": "v_all_absent",
}

#: The call's six totals: total -> the element's own count.
TOTALS = {
    "v_all_replaced": "v_replaced",
    "v_all_deleted": "v_deleted",
    "v_all_left": "v_left",
    "v_all_absent": "v_absent",
    "v_all_missed": "v_missed",
    "v_all_inserted": "cardinality(v_kept)",
}

#: The seven words of one element.
WORDS = (
    "known",
    "pair_newer",
    "pair_stands",
    "pair_raced",
    "offer",
    "no_offer",
    "refused",
)

#: Every relation the body reads or writes.
RELATIONS = (
    "pg_catalog.jsonb_object_keys",
    "public.kb_import_lease",
    "public.kb_import_records",
    "public.kb_offers",
)

#: A relation after from, join, update or into without its schema, comments included
#: (the check's body_unqualified pattern as Python reads it).
BODY_UNQUALIFIED = re.compile(
    r"\b(from|join|update|into)\s+(?!\s|public[.]|pg_catalog[.]|[pv]_|set\b)", re.I
)

SIGNATURE = "public.import1_write_records(text, jsonb)"
RIGHTS = [
    "REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated, service_role"
    % SIGNATURE,
    "GRANT EXECUTE ON FUNCTION %s TO service_role" % SIGNATURE,
]

#: The assert block's three tests, each with its raise, in order.
ASSERT_PARTS = (
    """
    SELECT count(*) INTO n FROM pg_catalog.pg_proc AS p
    WHERE p.pronamespace = 'public'::regnamespace
    AND p.proname = 'import1_write_records';
    IF n <> 1 THEN
      RAISE EXCEPTION
      '060 assert: % functions named import1_write_records, not 1', n;
    END IF;
    """,
    """
    SELECT count(*) INTO n FROM pg_catalog.pg_proc AS p
    WHERE p.oid = 'public.import1_write_records(text, jsonb)'::regprocedure
    AND NOT p.prosecdef
    AND p.provolatile = 'v'
    AND p.proconfig @> ARRAY['search_path=public', 'row_security=off']
    AND has_function_privilege('service_role', p.oid, 'EXECUTE')
    AND position('execute' in lower(p.prosrc)) = 0;
    IF n <> 1 THEN
      RAISE EXCEPTION '060 assert: the security, volatility, settings, grant or body
      of import1_write_records differs';
    END IF;
    """,
    """
    SELECT string_agg(DISTINCT CASE WHEN x.grantee = 0 THEN 'PUBLIC'
    ELSE pg_catalog.pg_get_userbyid(x.grantee)::text END, ', ')
    INTO bad FROM pg_catalog.pg_proc AS p
    CROSS JOIN LATERAL pg_catalog.aclexplode(
    coalesce(p.proacl, pg_catalog.acldefault('f', p.proowner))) AS x
    WHERE p.oid = 'public.import1_write_records(text, jsonb)'::regprocedure
    AND x.grantee NOT IN (p.proowner, 'service_role'::regrole::oid);
    IF bad IS NOT NULL THEN
      RAISE EXCEPTION '060 assert: a role other than the owner and service_role holds
      EXECUTE: %', bad;
    END IF;
    """,
)

DOWN_STATEMENTS = [
    "BEGIN",
    "SET LOCAL lock_timeout = '5s'",
    "DROP FUNCTION IF EXISTS public.import1_write_records(text, jsonb)",
    "COMMIT",
]

#: The sha256 of the function's body as the server keeps it, in base64.
BODY_SHA256 = "4XE/k8uyPSSnlazJWIjA+t6c5xPb+v4L55QAt6O3aKw="

#: The check file's expected answers, as its header gives them.
CHECK_ANSWERS = (
    "C01 server: version_at_least_150000 true, before and after.",
    """
    C02 needs: kb_offers, kb_import_records, kb_import_lease and kb_offers_observation
    present true, before and after.
    """,
    """
    C03 function: count BEFORE 0 and no other C03 row; AFTER 1, arguments p_holder text,
    p_rows jsonb, security_definer false, volatile true, search_path_set true,
    row_security_off true, body_names_execute false, body_unqualified 0,
    """,
    "body_sha256 %s." % BODY_SHA256,
    """
    C04 grantees: BEFORE no grantee row and other_grantees 0. AFTER one row,
    service_role EXECUTE, and other_grantees 0.
    """,
    """
    C05 service_role: bypassrls true, offers_rights 3, records_select true, lease_select
    true, insert_columns 29, update_columns 2, before and after.
    """,
    "C06 functions of 059: count 6, before and after.",
)

#: Parts of the check's one statement (comments dropped).
CHECK_PARTS = (
    "WHERE n.nspname = 'public' AND p.proname = 'import1_write_records'",
    """
    CROSS JOIN LATERAL pg_catalog.aclexplode(
    coalesce(f.proacl, pg_catalog.acldefault('f', f.proowner))) AS x
    WHERE x.grantee <> f.proowner
    """,
    """
    'C04 grantees', 'all', 'other_grantees', (SELECT count(*) FROM acl AS a
    WHERE a.grantee IS DISTINCT FROM (SELECT r.oid FROM pg_catalog.pg_roles AS r
    WHERE r.rolname = 'service_role'))::text
    """,
    r"""
    ('arguments', pg_catalog.pg_get_function_identity_arguments(f.oid)),
    ('security_definer', f.prosecdef::text), ('volatile', (f.vol = 'v')::text),
    ('search_path_set', ('search_path=public' =
    ANY(coalesce(f.proconfig, ARRAY[]::text[])))::text),
    ('row_security_off', ('row_security=off' =
    ANY(coalesce(f.proconfig, ARRAY[]::text[])))::text),
    ('body_names_execute', (position('execute' IN lower(f.prosrc)) > 0)::text),
    ('body_sha256', encode(sha256(convert_to(
    replace(f.prosrc, chr(13), ''), 'UTF8')), 'base64')),
    ('body_unqualified', regexp_count(f.prosrc,
    '\m(from|join|update|into)\s+(?!\s|public[.]|pg_catalog[.]|[pv]_|set\M)',
    1, 'i')::text)
    ) AS fx (fact, value)
    """,
    """
    ('bypassrls', r.rolbypassrls::text),
    ('offers_rights', (SELECT count(*)
    FROM (VALUES ('SELECT'), ('INSERT'), ('DELETE')) AS w (word)
    WHERE has_table_privilege(
    r.oid, to_regclass('public.kb_offers')::oid, w.word))::text),
    ('records_select', coalesce(has_table_privilege(
    r.oid, to_regclass('public.kb_import_records')::oid, 'SELECT'), false)::text),
    ('lease_select', coalesce(has_table_privilege(
    r.oid, to_regclass('public.kb_import_lease')::oid, 'SELECT'), false)::text),
    ('insert_columns', (SELECT count(*) FROM pg_catalog.pg_attribute AS t
    WHERE t.attrelid = to_regclass('public.kb_import_records')
    AND t.attnum > 0 AND NOT t.attisdropped
    AND has_column_privilege(r.oid, t.attrelid, t.attnum, 'INSERT'))::text),
    ('update_columns', (SELECT count(*) FROM pg_catalog.pg_attribute AS t
    WHERE t.attrelid = to_regclass('public.kb_import_records')
    AND t.attname IN ('write_state', 'withdrawn_at')
    AND has_column_privilege(r.oid, t.attrelid, t.attnum, 'UPDATE'))::text)
    ) AS sx (fact, value)
    """,
    """
    SELECT 'C06 functions of 059', 'kb_import_', 'count', (SELECT count(*)
    FROM pg_catalog.pg_proc AS p WHERE p.pronamespace = 'public'::regnamespace
    AND left(p.proname::text, 10) = 'kb_import_')::text
    """,
)
CHECK_FACTS = (
    "version_at_least_150000",
    "present",
    "count",
    "arguments",
    "security_definer",
    "volatile",
    "search_path_set",
    "row_security_off",
    "body_names_execute",
    "body_sha256",
    "body_unqualified",
    "privilege",
    "other_grantees",
    "bypassrls",
    "offers_rights",
    "records_select",
    "lease_select",
    "insert_columns",
    "update_columns",
)
WRITE_WORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|CREATE|DROP|GRANT|REVOKE|COPY|CALL|DO"
    r"|LOCK|SET)\b",
    re.I,
)

SITTING_HEADS = (
    "## Part A: 059 first",
    "## Part B: 060",
    "## What a refusal looks like, and what you do then",
    "## Undo",
    "## What this sitting does not prove",
)
SITTING_NEEDLES = (
    "Nothing is applied by the merge.",
    "060 supersedes the write order named in 059's header",
    "never a second run",
    "change nothing",
)
#: What each OWNER STEP of the page must say (white space compacted).
OWNER_STEPS = (
    (CHECK_NAME, "BEFORE", "C01", "C02", "C03 count 0", "C04", "C05", "C06"),
    (UP_REL, '"-- Migration 060"', '"COMMIT;"', "Do not run it yet"),
    ("sha256", "STOP"),
    ("press Run once", "no line that starts with ERROR", "no rows"),
    (
        CHECK_NAME,
        "AFTER",
        "C01",
        "C02",
        "C03 count 1",
        "body_sha256 " + BODY_SHA256,
        "C04",
        "C05",
        "C06",
    ),
)
LOCK_LINE = "canceling statement due to lock timeout"

#: The local-run page: each head and the step IDs that stand under it.
RUN_STEPS = {
    "What is run, where": "",
    "Setup and guards": "L01 L02 G01 L03 G02 G03 K01 U01 K02 K02a K03 G04",
    "Rights, lease and shape": "P01 S01 S02",
    "Row security": "P02 P03 P04 P05",
    "Written": (
        "W01 W02 W03 W04 W05 W06 W07 W08 W09 W10 W11 W12 W13 W14 W15 W16 W16a W17"
        " W18 W19 W20 W21 W22 W23"
    ),
    "Refused elements": (
        "F01 F02 F03 F04 F05 F06 F07 F08 F09 F10 F11 F12 F13 F14 F15 F16 F17"
    ),
    "Calls that stop whole": "E01 E02 E03 E04 E05",
    "Two connections": "R01 R02 R03 R04 R05 R06 R07 R08 R09 R10 R11 R12 R13 R14",
    "Plans": "X01 X02",
    "Down and up": "D01 D02 D03 D04 K04 H01",
    "Mutants": "M01 M02 M03 M04 M05 M06 M07 M07b M08 M09 M10 M11 M12 M13",
    "What was NOT run": "",
    "Results": "",
}

README_NEEDLES = (
    UP_REL,
    DOWN_REL,
    CHECK_NAME,
    SITTING_NAME,
    LOCAL_RUN_NAME,
    RECORD_NAME,
    TEST_REL,
    "nothing here is applied by the merge",
)

#: the words the papers may not hold
PROCESS_WORDS = re.compile(
    r"\blane\b|\bside [AB]\b|\bbridge\b|\bsession\b|\brelay\b|\borchestrator\b"
    r"|\breview(?:s|er|ers)?\b|\bgates?\b|\brounds?\b|\bdeltas?\b|\bfix 3b\b"
    r"|\bspecs?\b|\bhelpers?\b|\blens(?:es)?\b",
    re.I,
)

#: A host under a real top-level name (the papers use names under example.test only).
REAL_HOST = re.compile(
    r"\b(?:[a-z0-9-]+\.)+(?:com|net|org|io|co|bh|sa|ae|kw|qa|om|shop|store|me|uk|app"
    r"|dev|ai|info|biz)\b",
    re.I,
)

#: Step 2's test, straight after step 1's refusal, and what it answers.
KNOWN_TEST = """
USING ERRCODE = 'KB601';
END IF;
IF EXISTS (
SELECT 1 FROM kb_import_records AS r WHERE r.record_sha256 = v_rec.record_sha256)
THEN v_word := 'known'; ELSE
"""

#: Step 4's read: any offer row of the pair, whoever wrote it.
STANDING_READ = """
IF EXISTS (
SELECT 1 FROM kb_offers AS o
WHERE o.variant_id = v_rec.variant_id AND o.merchant_id = v_rec.merchant_id )
THEN v_word := 'pair_stands'; ELSE
"""

#: Step 5's loop: each offer is read anew; the first takes id a, the second id b.
OFFER_ID = """
FOR v_j IN 0 .. v_sent - 1 LOOP
v_offer := jsonb_populate_record(NULL::kb_offers, v_item -> 'offers' -> v_j);
v_id := CASE WHEN v_j = 0 THEN v_rec.offer_id_a ELSE v_rec.offer_id_b END;
INSERT INTO kb_offers (
"""

#: Step 5's count of what went in.
OFFER_KEPT = """
DO NOTHING;
IF FOUND THEN v_kept := v_kept || v_id;
ELSE v_missed := v_missed + 1; END IF;
END LOOP;
"""

#: Step 6 whole: another writer's row of the pair takes ours out again.
CHECK_AFTER = """
IF cardinality(v_kept) = 0 OR EXISTS (
SELECT 1 FROM kb_offers AS o
WHERE o.variant_id = v_rec.variant_id AND o.merchant_id = v_rec.merchant_id
AND o.id <> ALL (v_kept)
) THEN
DELETE FROM kb_offers AS o WHERE o.id = ANY (v_kept);
v_kept := '{}';
v_word := 'pair_raced';
ELSE
v_word := 'offer';
END IF;
"""

#: After the staged insert: a row that another call staged meanwhile undoes the element.
STAGED_MEANWHILE = """
ON CONFLICT (record_sha256) DO NOTHING;
IF NOT FOUND THEN
RAISE EXCEPTION 'import1_write_records: staged meanwhile' USING ERRCODE = 'KB602';
END IF;
"""

#: 059's two files, line ends folded: base64 of the sha256.
UP_059_DIGEST = "83yHpZx+pZAXWHs15S3BITbHCXg3WRMCrDbnNdr7Qc4="
DOWN_059_DIGEST = "Y0lHwU6CzUxioO5AeCfClNbPVIa37dlPRz81Hzi2XaY="

#: In a later step only this file may name the function, on one constant line.
C04_ALLOWED_FILE = "scripts/cron_kb_import.py"

#: The one railway*.json of the root without a watch list: every merge may rebuild it.
NO_WATCH_LIST = ("railway.json",)


# ---------------------------------------------------------------------------
# reading the files (the forms of tests/test_import1_store.py)
# ---------------------------------------------------------------------------


def _require(path: Path) -> str:
    assert path.exists(), "missing %s" % path.relative_to(ROOT).as_posix()
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _repo_bytes(path: Path) -> bytes:
    """A repository file's bytes; CRLF folded to LF only on a Windows checkout."""
    assert path.exists(), "missing %s" % path.relative_to(ROOT).as_posix()
    data = path.read_bytes()
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _b64sha(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _strip_literals(sql: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def _tight(text: str) -> str:
    """Compacted, with no space just inside parentheses."""
    return re.sub(r"\s+\)", ")", re.sub(r"\(\s+", "(", _compact(text)))


def _flat(sql: str) -> str:
    """Comments and the public. prefix dropped (one row alone holds every prefix)."""
    return _tight(_strip_comments(sql)).replace("public.", "")


def _code(sql: str) -> str:
    """SQL outside every dollar-quoted body and comment."""
    bodies = re.compile(r"\$(\w*)\$.*?\$\1\$", re.S)
    return bodies.sub("$$", _strip_comments(sql))


def _stmts(sql: str) -> list:
    return [_compact(s) for s in _code(sql).split(";") if s.strip()]


def _dollar_body(sql: str, tag: str) -> str:
    pattern = r"\$%s\$(.*?)\$%s\$" % (tag, tag)
    m = re.search(pattern, _strip_comments(sql), re.S)
    assert m, "no $%s$ block" % tag
    return m.group(1)


def _header(sql: str) -> str:
    """The comment lines before BEGIN, their marks dropped, white space compacted."""
    head = sql.split("\nBEGIN;", 1)[0]
    return _compact(re.sub(r"(?m)^\s*--", " ", head))


def _function(raw: str) -> tuple:
    """(arguments, the text up to the body, the body as the server keeps it)."""
    pattern = (
        r"CREATE (?:OR REPLACE )?FUNCTION public\.import1_write_records"
        r"\s*\(([^)]*)\)(.*?)\bAS \$\$(.*?)\$\$;"
    )
    found = re.findall(pattern, raw, re.S)
    assert len(found) == 1, "import1_write_records stands %d times" % len(found)
    args, head, body = found[0]
    return _compact(args), _compact(_strip_comments(head)), body


def _body() -> str:
    """The function's body, flat."""
    return _flat(_function(_require(UP))[2])


def _balanced(text: str, start: int) -> str:
    """The text from the first "(" at or after start to its matching ")"."""
    first = text.index("(", start)
    depth = 0
    for at in range(first, len(text)):
        if text[at] == "(":
            depth += 1
        elif text[at] == ")":
            depth -= 1
            if depth == 0:
                return text[first : at + 1]
    raise AssertionError("unbalanced brackets")


def _items(bracketed: str) -> list:
    """The items of a bracketed list, split at its top-level commas."""
    items, depth, cur = [], 0, ""
    for ch in bracketed[1:-1]:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            items.append(cur.strip())
            cur = ""
        else:
            cur += ch
    items.append(cur.strip())
    return items


def _once_in_order(text: str, parts, what: str) -> list:
    """Each part stands exactly once in the text, one after the other."""
    places = []
    for part in parts:
        assert text.count(part) == 1, (what, text.count(part), part[:90])
        places.append(text.index(part))
    assert places == sorted(places), "%s: out of order" % what
    return places


def _insert(body: str, table: str) -> tuple:
    """(columns, values, the text after them up to the semicolon) of the one INSERT."""
    head = "INSERT INTO %s (" % table
    assert body.count(head) == 1, (table, body.count(head))
    start = body.index(head)
    cols = _balanced(body, start)
    rest = body[body.index(cols, start) + len(cols) :]
    assert rest.startswith(" VALUES ("), rest[:40]
    values = _balanced(rest, 0)
    tail = rest[rest.index(values) + len(values) :].split(";", 1)[0]
    return _items(cols), _items(values), tail.strip()


def _key_list(body: str, name: str) -> list:
    m = re.search(r"\b%s CONSTANT text\[\] := ARRAY\[(.*?)\];" % name, body, re.S)
    assert m, "no list %s" % name
    return re.findall(r"'(\w+)'", m.group(1))


def _granted_insert_columns() -> list:
    """The columns of kb_import_records that 059 lets service_role insert."""
    pattern = r"GRANT INSERT \((.*)\) ON TABLE public\.kb_import_records TO (\w+)"
    found = [re.fullmatch(pattern, s) for s in _stmts(_require(UP_059))]
    found = [m for m in found if m]
    assert [m.group(2) for m in found] == ["service_role"], "one column grant"
    return [c.strip() for c in found[0].group(1).split(",")]


def _module_literal(path: Path, name: str):
    tree = ast.parse(_require(path))
    for node in tree.body:
        targets = []
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        elif isinstance(node, ast.Assign):
            targets = node.targets
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return ast.literal_eval(node.value)
    raise AssertionError("%s not found in %s" % (name, path.name))


def _offer_columns() -> list:
    columns = _module_literal(ROOT / "app/services/kb_service.py", "KB_COLUMNS")
    return list(columns["kb_offers"])


def _lease_test_of_prune() -> str:
    """The lease test of 059's prune, with this function's name in its raise."""
    raw = _strip_comments(_require(UP_059))
    assert raw.count("CREATE FUNCTION public.kb_import_prune(") == 1
    prune = raw.split("CREATE FUNCTION public.kb_import_prune(", 1)[1]
    tests = _lease_tests(_tight(prune.split("$$;", 1)[0]))
    assert len(tests) == 1, "one lease test in the prune"
    return tests[0].replace("'kb_import_prune: ", "'import1_write_records: ")


def _lease_tests(text: str) -> list:
    pattern = r"IF NOT EXISTS \(SELECT 1 FROM public\.kb_import_lease AS l.*?END IF;"
    return re.findall(pattern, text)


def _relations_named(body: str) -> list:
    """Every relation a function body names in a statement."""
    code = _strip_literals(_strip_comments(body))
    names = re.findall(r"\bINSERT\s+INTO\s+([\w.]+)", code)
    names += re.findall(r"\bUPDATE\s+([\w.]+)", code)
    names += re.findall(r"\bFROM\s+([\w.]+)", code)
    names += re.findall(r"\bJOIN\s+([\w.]+)", code)
    return names


def _raises(raw: str) -> list:
    """The text of every "060 guard:" and "060 assert:" raise of the up file."""
    found = re.findall(r"RAISE EXCEPTION '(060 [^']*)'", _strip_comments(raw))
    assert len(found) == 8, found
    return found


def _section(raw: str, head: str) -> str:
    pattern = r"^%s[ \t]*\n(.*?)(?=^## |\Z)" % re.escape(head)
    found = re.findall(pattern, raw, re.M | re.S)
    assert len(found) == 1, "%s stands %d times" % (head, len(found))
    return found[0]


# ---------------------------------------------------------------------------
# the up file
# ---------------------------------------------------------------------------


def test_import1_w01_one_function_and_nothing_else():
    raw = _require(UP)
    _require(DOWN)
    assert sorted(p.name for p in MIG.glob(NUM + "_*")) == [NAME]
    assert sorted(p.name for p in RB.glob(NUM + "_*")) == [NAME]
    code = _code(raw)
    assert len(re.findall(r"\bCREATE\b", code, re.I)) == 1, "one CREATE"
    assert "OR REPLACE" not in _compact(code).upper()
    assert not re.search(r"\b(TABLE|ALTER|INDEX|DROP|TRIGGER|POLICY)\b", code, re.I)
    stmts = _stmts(raw)
    assert len(stmts) == len(STATEMENT_HEADS), [s[:60] for s in stmts]
    for stmt, head in zip(stmts, STATEMENT_HEADS):
        assert stmt.startswith(head), stmt[:60]


def test_import1_w02_header_says_what_the_file_is():
    header = _header(_require(UP))
    for needle in HEADER_NEEDLES:
        assert needle in header, needle
    assert header.count(_compact(SUPERSEDES)) == 1, "059's order is superseded"


def test_import1_w03_guard_refuses_in_five_cases():
    raw = _require(UP)
    guard = _tight(_dollar_body(raw, "guard"))
    _once_in_order(guard, [_tight(p) for p in GUARD_PARTS], "guard")
    parts = " ".join(_tight(p) for p in GUARD_PARTS)
    assert guard == "BEGIN %s END" % parts, "the guard holds nothing else"
    assert guard.count("RAISE EXCEPTION") == 5
    assert raw.index("$guard$;") < raw.index("FUNCTION public.import1_write_records(")


def test_import1_w04_invoker_with_two_settings():
    args, head, _raw_body = _function(_require(UP))
    assert args == "p_holder text, p_rows jsonb", args
    assert head == _compact(HEAD), head


def test_import1_w05_lease_before_everything():
    body = _tight(_strip_comments(_function(_require(UP))[2]))
    tests = _lease_tests(body)
    assert tests, "no lease test"
    assert tests[0] == _lease_test_of_prune(), tests[0]
    first = body.index(tests[0])
    assert body[:first].endswith(" BEGIN "), "the first statement of the body"
    assert first < body.index("jsonb_typeof(p_rows)")
    for word in ("INSERT INTO ", "UPDATE ", "DELETE FROM "):
        assert first < body.index(word), word


def test_import1_w06_shape_of_the_call():
    body = _body()
    assert _key_list(body, "c_element_keys") == ["record", "offers", "w3"]
    assert body.count(_flat(SHAPE)) == 1, "the shape test"
    assert body.count("p_rows is not an array") == 1
    at = body.index(_flat(SHAPE))
    for word in ("INSERT INTO ", "UPDATE ", "DELETE FROM "):
        assert at < body.index(word), word


def test_import1_w07_content_before_known():
    body = _body()
    assert body.count(_flat(CONTENT)) == 1, "the content test"
    assert body.index(_flat(CONTENT)) < body.index("v_word := 'known'")
    assert body.count("ERRCODE = 'KB601'") == 1


def test_import1_w08_key_lists_follow_their_sources():
    body = _body()
    records = _key_list(body, "c_record_keys")
    granted = _granted_insert_columns()
    assert len(granted) == 29 and granted.count("offers_written") == 1, granted
    assert len(records) == 28, len(records)
    assert set(records) == set(granted) - {"offers_written"}
    offers = _key_list(body, "c_offer_keys")
    assert len(offers) == 11, len(offers)
    assert set(offers) == set(_offer_columns()) - set(OFFER_VALUES)


def test_import1_w09_each_value_under_its_own_column():
    body = _body()
    cols, values, tail = _insert(body, "kb_offers")
    assert sorted(cols) == sorted(_offer_columns()), cols
    assert values == [OFFER_VALUES.get(c, "v_offer." + c) for c in cols], values
    assert tail == "ON CONFLICT ON CONSTRAINT kb_offers_observation DO NOTHING", tail
    cols, values, tail = _insert(body, "kb_import_records")
    assert sorted(cols) == sorted(_granted_insert_columns()), cols
    assert values == [RECORD_VALUES.get(c, "v_rec." + c) for c in cols], values


def test_import1_w10_offers_before_the_staged_row():
    _once_in_order(_body(), ORDER, "the order inside an element")


def test_import1_w11_replaces_only_its_own_older_rows():
    body = _body()
    _once_in_order(body, [_flat(p) for p in W3_PARTS], "step 3")
    assert len(re.findall(r"\bUPDATE ", body)) == 1, "one UPDATE"
    assert len(re.findall(r"\bDELETE FROM ", body)) == 2, "two DELETEs"


def test_import1_w12_counts_of_an_undone_element_are_dropped():
    body = _body()
    marks = _once_in_order(body, [_flat(ELEMENT_START), _flat(AFTER_BLOCK)], "counts")
    start = marks[1] + len(_flat(AFTER_BLOCK))
    end = body.index("END IF; END LOOP;", start)
    totals = [(m.group(1), m.start()) for m in re.finditer(r"(v_all_\w+) :=", body)]
    assert sorted(name for name, _at in totals) == sorted(TOTALS), totals
    for name, at in totals:
        assert start <= at < end, "%s is raised elsewhere" % name
    for name in TOTALS:
        assert body.count("%s integer := 0;" % name) == 1, name


def test_import1_w13_two_caught_states_and_no_other():
    body = _body()
    assert body.count(_flat(HANDLERS)) == 1, "the two handlers"
    assert len(re.findall(r"\bEXCEPTION WHEN\b", body)) == 1, "one handler block"
    assert not re.search(r"\bOTHERS\b", body, re.I)


def test_import1_w14_answer_keys_and_words():
    raw = _require(UP)
    body = _body()
    assert body.count("RETURN ") == 1, "one answer"
    items = _items(_balanced(body, body.index("RETURN jsonb_build_object(")))
    keys = [k.strip("'") for k in items[0::2]]
    assert keys == list(ANSWER) + ["outcomes"], keys
    assert items[-1] == "to_jsonb(v_words)", items[-1]
    used = re.findall(r"v_word := (?:coalesce\(v_word, )?'(\w+)'", body)
    assert set(used) == set(WORDS), sorted(set(used) ^ set(WORDS))
    assert "in the order given: %s." % ", ".join(WORDS) in _header(raw)


def test_import1_w15_every_relation_with_its_schema():
    body = _function(_require(UP))[2]
    assert set(_relations_named(body)) == set(RELATIONS), _relations_named(body)
    assert BODY_UNQUALIFIED.findall(body) == [], "a relation without its schema"
    bare = re.compile(r"(?<![\w.])kb_(?:offers|import_\w+)\b")
    assert bare.findall(_strip_literals(_strip_comments(body))) == [], "a bare table"
    assert "execute" not in body.lower()
    assert "format(" not in body.lower()
    assert BODY_UNQUALIFIED.findall("-- rows from kb_offers") == ["from"]


def test_import1_w16_service_role_alone_may_call():
    rights = [s for s in _stmts(_require(UP)) if re.match(r"(GRANT|REVOKE)\b", s)]
    assert rights == RIGHTS, rights


def test_import1_w17_assert_block_after_the_grants():
    raw = _require(UP)
    block = _tight(_dollar_body(raw, "assert"))
    _once_in_order(block, [_tight(p) for p in ASSERT_PARTS], "assert")
    parts = " ".join(_tight(p) for p in ASSERT_PARTS)
    whole = "DECLARE n bigint; bad text; BEGIN %s END" % parts
    assert block == whole, "the block holds nothing else"
    assert block.count("RAISE EXCEPTION") == 3
    code = _strip_comments(raw)
    assert code.rindex("GRANT ") < code.index("DO $assert$")
    assert _compact(code.rsplit("$assert$", 1)[1]) == "; COMMIT;"


# ---------------------------------------------------------------------------
# the rollback and the bytes
# ---------------------------------------------------------------------------


def test_import1_w18_rollback_drops_the_function_alone():
    raw = _require(DOWN)
    assert _stmts(raw) == DOWN_STATEMENTS, _stmts(raw)
    assert "this file runs BEFORE the rollback of 059" in _header(raw)


def test_import1_w19_paste_safe_bytes():
    for path in [UP, DOWN, CHECK]:
        raw = _repo_bytes(path)
        name = path.name
        assert all(b < 128 for b in raw), name
        assert b"\r" not in raw and b"\t" not in raw, name
        assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), name
        lines = raw.split(b"\n")[:-1]
        assert not [ln for ln in lines if ln.endswith(b" ")], name
        assert max(len(ln) for ln in lines) <= 180, name
        text = raw.decode("ascii")
        assert not re.search(r"\d{8}", text), name
        assert not re.search(r"[0-9a-f]{16,}", text, re.I), name
        assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text), name
        assert "```" not in text, name
        assert not PROCESS_WORDS.search(text), name


# ---------------------------------------------------------------------------
# the papers
# ---------------------------------------------------------------------------


def test_import1_w20_check_is_one_read_only_statement():
    raw = _require(CHECK)
    code = _strip_literals(_strip_comments(raw))
    assert len([s for s in code.split(";") if s.strip()]) == 1, "one statement"
    assert code.strip().startswith("WITH ")
    assert WRITE_WORDS.findall(code) == []
    for word in ["md5", "string_agg", "to_jsonb", "digest"]:
        assert word not in raw.lower(), word
    header = _compact(re.sub(r"(?m)^\s*--", " ", raw.split("\nWITH ", 1)[0]))
    _once_in_order(header, [_compact(a) for a in CHECK_ANSWERS], "the answers")
    sql = _tight(_strip_comments(raw))
    for n in range(1, 7):
        assert "'C%02d " % n in sql, "C%02d" % n
    for fact in CHECK_FACTS:
        assert "'%s'" % fact in sql, fact
    for part in CHECK_PARTS:
        assert sql.count(_tight(part)) == 1, _tight(part)[:60]
    stored = _function(_require(UP))[2].encode("utf-8")
    assert _b64sha(stored) == BODY_SHA256, "the value is the one of the up file's body"


def test_import1_w21_sitting_page():
    raises = _raises(_require(UP))
    raw = _require(SITTING)
    page = _compact(raw)
    _once_in_order("\n" + raw, ["\n%s\n" % h for h in SITTING_HEADS], "the parts")
    for needle in SITTING_NEEDLES:
        assert needle in page, needle
    part_a = _compact(_section(raw, SITTING_HEADS[0]))
    assert "SITTING_059.md" in part_a and "APPLY_059_CHECK.sql" in part_a
    assert "no import job runs before Part B is done" in part_a
    part_b = _compact(_section(raw, SITTING_HEADS[1]))
    labels = re.findall(r"OWNER STEP \d:", page)
    assert labels == ["OWNER STEP %d:" % n for n in range(1, 6)], labels
    assert re.findall(r"OWNER STEP \d:", part_b) == labels, "all five in Part B"
    steps = re.split(r"OWNER STEP \d:", part_b)[1:]
    for n, (step, needles) in enumerate(zip(steps, OWNER_STEPS), 1):
        for needle in needles:
            assert needle in step, (n, needle)
    refusals = _section(raw, SITTING_HEADS[2])
    lines = [_compact(s) for s in re.split(r"(?m)^- ", refusals)[1:]]
    for text in raises:
        want = re.escape(text).replace("%", r"<[^<>]+>")
        hits = [ln for ln in lines if re.match(want + r"(?!\w)", ln)]
        assert len(hits) == 1, text
    assert LOCK_LINE in refusals and "STOP" in refusals
    undo = _compact(_section(raw, SITTING_HEADS[3]))
    order = ["import service", DOWN_REL, "C03 count 0", "SITTING_059.md"]
    places = [undo.find(word) for word in order]
    assert -1 not in places and places == sorted(places), places
    assert LOCAL_RUN_NAME in _section(raw, SITTING_HEADS[4])


def test_import1_w22_local_run_page():
    raw = _require(LOCAL_RUN)
    heads = re.findall(r"(?m)^## (.*?)[ \t]*$", raw)
    assert heads == list(RUN_STEPS), heads
    step = re.compile(r"(?m)^- ([A-Z]\d+[a-z]?) (.*)$")
    ids = [rid for rid, _text in step.findall(raw)]
    assert len(ids) == len(set(ids)), "a step ID twice"
    for head, wanted in RUN_STEPS.items():
        here = dict(step.findall(_section(raw, "## " + head)))
        for rid in wanted.split():
            assert rid in here, (head, rid)
        for rid, text in here.items():
            assert "EXPECTED" in text, rid
    results = _section(raw, "## Results")
    table = re.findall(r"(?m)^\| *([A-Z]\d+[a-z]?) *\| *(.*?) *\|", results)
    assert sorted(rid for rid, _word in table) == sorted(ids), "the same IDs"
    for rid, word in table:
        assert re.fullmatch(r"PASS|NOT RUN( YET)?: \S.*", word), (rid, word)
    version = r"(?m)^Server version: (PostgreSQL \d+|NOT RUN)"
    named = re.findall(version, results)
    assert len(named) == 1, "one server version line"
    if any(word == "PASS" for _rid, word in table):
        assert named[0] != "NOT RUN", "a run names its server's version"


def test_import1_w23_public_form_of_the_papers():
    for path in [CHECK, SITTING, README, LOCAL_RUN]:
        _require(path)
    allowed = {CHECK_NAME, SITTING_NAME, "README.md", LOCAL_RUN_NAME, RECORD_NAME}
    names = {p.name for p in DOCS.iterdir()}
    assert names <= allowed, sorted(names - allowed)
    for path in sorted(DOCS.iterdir()):
        raw = _repo_bytes(path)
        name = path.name
        assert all(b < 128 for b in raw), name
        assert b"\r" not in raw, name
        assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), name
        text = raw.decode("ascii")
        assert "@" not in text and "://" not in text, name
        assert not re.search(r"\b[a-z0-9]{20}\.[a-z]+\.co\b|pooler", text, re.I), name
        assert not REAL_HOST.search(text), name
        assert not re.search(r"local_[0-9a-f]{6}", text), name
        # S01 to S09 are step IDs of the local-run page.
        assert not re.search(r"\bS(?!0\d\b)[0-9]{2,3}(-[0-9A-Za-z]+)?\b", text), name
        assert not PROCESS_WORDS.search(text), (name, PROCESS_WORDS.findall(text))
        assert not re.search(r"[0-9a-f]{16,}", text, re.I), name
        assert not re.search(r"\d{8}", text), name
        assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text), name
        assert "035 -> 036" not in text, name
    readme = _require(README)
    for needle in README_NEEDLES:
        assert needle in readme, needle
    assert len([ln for ln in readme.split("\n") if ln.strip()]) <= 10


def test_import1_w24_listings_move_by_the_pair():
    _require(UP)
    _require(DOWN)
    listing = sorted(os.listdir(MIG))
    rb_listing = sorted(os.listdir(RB))
    assert NAME in listing and NAME in rb_listing
    retire = ROOT / RETIRE_REL
    digest = _b64sha("\n".join(listing).encode("utf-8"))
    rb_digest = _b64sha("\n".join(rb_listing).encode("utf-8"))
    assert _module_literal(retire, "MIG_LISTING_DIGEST") == digest
    assert _module_literal(retire, "MIG_RB_LISTING_DIGEST") == rb_digest


# ---------------------------------------------------------------------------
# what a wrong text could change without a sound
# ---------------------------------------------------------------------------


def test_import1_w25_fixed_text_of_the_quiet_parts():
    body = _body()
    parts = [KNOWN_TEST, STANDING_READ, OFFER_ID, OFFER_KEPT, CHECK_AFTER]
    parts.append(STAGED_MEANWHILE)
    for part in parts:
        assert body.count(_flat(part)) == 1, _flat(part)[:80]


def test_import1_w26_each_count_is_its_own():
    body = _body()
    items = _items(_balanced(body, body.index("RETURN jsonb_build_object(")))
    answer = dict(zip([k.strip("'") for k in items[0::2]], items[1::2]))
    for key, value in ANSWER.items():
        assert answer.get(key) == value, (key, answer.get(key))
    for total, count in TOTALS.items():
        line = "%s := %s + %s;" % (total, total, count)
        assert body.count(line) == 1, line


def test_import1_w27_lease_again_at_the_end():
    body = _tight(_strip_comments(_function(_require(UP))[2]))
    tests = _lease_tests(body)
    assert len(tests) == 2, "two lease tests"
    want = _lease_test_of_prune().replace("now()", "clock_timestamp()")
    assert tests[1] == want, tests[1]
    after = body.rindex("END LOOP;") + len("END LOOP;")
    assert body[after:].strip().startswith(want + " RETURN "), "between loop and answer"


def test_import1_w28_one_call_at_a_time():
    body = _body()
    assert body.count("pg_advisory") == 1, "one lock"
    assert body.count(_flat(ONE_AT_A_TIME)) == 1, "the lock before the shape test"


def test_import1_w29_read_committed_only():
    body = _tight(_strip_comments(_function(_require(UP))[2]))
    tests = _lease_tests(body)
    assert tests, "no lease test"
    want = "%s %s " % (tests[0], _tight(READ_COMMITTED))
    assert body.count(want) == 1, "straight after the first lease test"
    assert body.count("transaction_isolation") == 1


# ---------------------------------------------------------------------------
# CONTROL rows: they hold before the change and after it
# ---------------------------------------------------------------------------


def test_import1_c01_the_pair_of_059_is_unchanged():
    for path, want in [(UP_059, UP_059_DIGEST), (DOWN_059, DOWN_059_DIGEST)]:
        _require(path)
        folded = path.read_bytes().replace(b"\r\n", b"\n")
        assert _b64sha(folded) == want, path.relative_to(ROOT).as_posix()


def test_import1_c02_the_name_is_outside_the_prefix_of_059():
    name = "import1_write_records"
    raw = _require(UP_059)
    for tag in ["guard", "assert"]:
        block = _compact(_dollar_body(raw, tag))
        assert "left(p.proname::text, 10) = 'kb_import_'" in block, tag
    assert len("kb_import_") == 10
    assert name == FN and not name.startswith("kb_import_"), name


def test_import1_c03_no_job_watches_the_area():
    files = sorted(ROOT.glob("railway*.json"))
    assert files, "no railway*.json"
    hits = []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        watched = (data.get("build") or {}).get("watchPatterns") or []
        assert watched or path.name in NO_WATCH_LIST, "%s: no watch list" % path.name
        for pattern in watched:
            rule = pattern.lstrip("/")
            seen = [rel for rel in AREA if fnmatch.fnmatch(rel, rule)]
            hits += [(path.name, pattern, rel) for rel in seen]
    assert hits == [], hits


def test_import1_c04_no_code_names_the_function():
    read, hits = 0, []
    for top in ["app", "scripts"]:
        for path in sorted((ROOT / top).rglob("*.py")):
            read += 1
            text = path.read_text(encoding="utf-8", errors="replace")
            lines = [ln for ln in text.splitlines() if FN in ln]
            if not lines:
                continue
            rel = path.relative_to(ROOT).as_posix()
            constant = re.fullmatch(r'[A-Z][A-Z0-9_]* = "%s"' % FN, lines[0])
            if rel == C04_ALLOWED_FILE and len(lines) == 1 and constant:
                continue
            hits.append(rel)
    assert read > 0, "no .py file read under app/ or scripts/"
    assert hits == [], hits
