"""Outside product records, the staging store: the rows of migration 059 read as text.

The unit adds migrations/059_import1_staging.sql (five tables for outside product records,
their bodies, host closings, throttle spans and a one-run lease, and six functions), its
rollback migrations/rollback/059_import1_staging.sql and the docs folder
docs/investigations/2026-12-18-import-1/ (README.md, the read-only check
APPLY_059_CHECK.sql, the sitting page SITTING_059.md and the local-run page
LOCAL_RUN_059.md). Nothing is applied by the merge: the owner of the project applies the
file by hand at one sitting.

Nothing here touches a database: every row is a text or AST scan of repository files. No
network, no import of app/ or scripts/. A row whose file is missing fails on an
AssertionError from _require or _repo_bytes (never an import error). Rows named *_s* are
the rows of the new text; rows named *_c* are CONTROL rows that hold before and after.
The SQL helpers follow tests/test_ck2b_p2_store.py (not imported). Pure ASCII, LF.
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
NUM = "059"
NAME = NUM + "_import1_staging.sql"
UP = MIG / NAME
DOWN = RB / NAME
DOCS_REL = "docs/investigations/2026-12-18-import-1"
DOCS = ROOT / DOCS_REL
CHECK_NAME = "APPLY_" + NUM + "_CHECK.sql"
SITTING_NAME = "SITTING_" + NUM + ".md"
RECORD_NAME = "APPLY_" + NUM + "_RECORD.md"
LOCAL_RUN_NAME = "LOCAL_RUN_" + NUM + ".md"
CHECK = DOCS / CHECK_NAME
SITTING = DOCS / SITTING_NAME
README = DOCS / "README.md"
LOCAL_RUN = DOCS / LOCAL_RUN_NAME
CHECK_REL = DOCS_REL + "/" + CHECK_NAME
SITTING_REL = DOCS_REL + "/" + SITTING_NAME
UP_REL = "migrations/" + NAME
DOWN_REL = "migrations/rollback/" + NAME
JUDGE_REL = "scripts/kb_import_judge.py"
RETIRE_REL = "tests/test_s81_s22b_self_critique_retire.py"

#: The unit's area, as repository paths.
AREA = (
    UP_REL,
    DOWN_REL,
    DOCS_REL + "/README.md",
    CHECK_REL,
    SITTING_REL,
    DOCS_REL + "/" + LOCAL_RUN_NAME,
    DOCS_REL + "/" + RECORD_NAME,
    "tests/test_import1_store.py",
    RETIRE_REL,
)

#: Numbers the unit may not take: reserved by pins (039, 051, 053) or used (054 to 058).
TAKEN_OR_RESERVED = ("039", "051", "053", "054", "055", "056", "057", "058")

TABLES = (
    "kb_import_records",
    "kb_import_bodies",
    "kb_import_host_closings",
    "kb_import_throttles",
    "kb_import_lease",
)

#: The six functions and their argument types, in the order of the file.
FUNCTIONS = (
    ("kb_import_lease_take", "text, integer"),
    ("kb_import_lease_renew", "text, integer"),
    ("kb_import_lease_give", "text"),
    ("kb_import_clear_host", "text, text, text, timestamptz, integer, boolean"),
    ("kb_import_prune", "text, integer, integer, integer"),
    ("kb_import_staging_size", ""),
)
INVOKER = ("kb_import_staging_size",)
UNDER_LEASE = ("kb_import_clear_host", "kb_import_prune")

#: The named constraints of the five tables.
NAMED = (
    "kb_import_records_pkey",
    "kb_import_records_state_reason",
    "kb_import_records_level_only_accepted",
    "kb_import_records_level_matches",
    "kb_import_records_confidence_only_accepted",
    "kb_import_records_stricter_reason",
    "kb_import_records_refusal_never_accepted",
    "kb_import_records_write_only_accepted",
    "kb_import_records_ids_only_stored",
    "kb_import_records_withdrawn_time",
    "kb_import_records_offer_ids",
    "kb_import_records_id_prefix",
    "kb_import_records_variant_extends_product",
    "kb_import_records_group_only_unwritten",
    "kb_import_records_group_time",
    "kb_import_bodies_pkey",
    "kb_import_bodies_version_in_record",
    "kb_import_host_closings_pkey",
    "kb_import_host_closings_one_per_file",
    "kb_import_host_closings_cleared_together",
    "kb_import_host_closings_cleared_after",
    "kb_import_throttles_pkey",
    "kb_import_throttles_one_per_span",
    "kb_import_throttles_marks_ordered",
    "kb_import_lease_pkey",
    "kb_import_lease_span",
)

#: The column grants to service_role, "PRIVILEGE table" -> columns.
COLUMN_GRANTS = {
    "INSERT kb_import_records": (
        "observed_at", "judged_at", "line_no", "record_version", "offers_written", "stricter",
        "record_sha256", "sighting", "file_sha256", "host", "merchant_id", "category", "method",
        "collector_name", "run_id", "refusal", "state", "reason", "level", "confidence",
        "write_state", "product_id", "variant_id", "group_holds", "group_at", "judge_version",
        "offer_stamp", "offer_id_a", "offer_id_b",
    ),
    "UPDATE kb_import_records": (
        "judged_at", "offers_written", "stricter", "merchant_id", "state", "reason", "level",
        "confidence", "write_state", "product_id", "variant_id", "group_holds", "group_at",
        "withdrawn_at", "judge_version",
    ),
    "INSERT kb_import_bodies": ("record_version", "record_sha256", "record"),
    "INSERT kb_import_host_closings": (
        "opened_at", "line_no", "host", "host_form", "opened_sha256", "opened_by", "file_sha256",
        "first_answer", "collector_name", "run_id",
    ),
    "INSERT kb_import_throttles": (
        "marked_at", "last_marked_at", "line_no", "host", "collector_name", "run_id",
        "marked_sha256", "marked_by", "file_sha256", "first_answer",
    ),
}

#: The columns no INSERT grant names (the store sets them, or only a later step does).
NOT_INSERT = {
    "kb_import_records": ("created_at", "withdrawn_at"),
    "kb_import_bodies": ("created_at",),
    "kb_import_host_closings": ("created_at", "cleared_at", "clear_ruling"),
    "kb_import_throttles": ("created_at",),
}

#: The records columns no UPDATE grant names.
NOT_UPDATE = (
    "observed_at", "created_at", "line_no", "record_version", "record_sha256", "sighting",
    "file_sha256", "host", "category", "method", "collector_name", "run_id", "refusal",
    "offer_stamp", "offer_id_a", "offer_id_b",
)

OFFER_COLUMNS = ("offer_stamp", "offer_id_a", "offer_id_b")

#: The five records indexes, compacted.
INDEXES = (
    "CREATE INDEX idx_kb_import_records_held ON public.kb_import_records (reason, record_sha256) "
    "WHERE state = 'held'",
    "CREATE INDEX idx_kb_import_records_written ON public.kb_import_records "
    "(variant_id, merchant_id, observed_at DESC) WHERE offers_written > 0",
    "CREATE INDEX idx_kb_import_records_merchant ON public.kb_import_records "
    "(merchant_id, observed_at DESC) WHERE write_state = 'written'",
    "CREATE INDEX idx_kb_import_records_down ON public.kb_import_records (record_sha256) "
    "WHERE write_state IN ('withdrawn', 'replaced') AND offers_written > 0",
    "CREATE INDEX idx_kb_import_records_created ON public.kb_import_records (created_at)",
)

#: Each text column that keys an index of the records table, and the CHECK that bounds it.
INDEX_TEXT_BOUNDS = {
    "reason": "reason ~ '^[a-z][a-z_]{0,31}$'",
    "record_sha256": "record_sha256 ~ '^[a-f0-9]{64}$'",
    "variant_id": "octet_length(variant_id) <= 1536",
    "merchant_id": "char_length(merchant_id) BETWEEN 3 AND 253",
}
INDEX_TIME_COLUMNS = ("observed_at", "created_at")

#: The rollback's statements, compacted, in order.
DOWN_STMTS = (
    "BEGIN",
    "SET LOCAL lock_timeout = '5s'",
    "SET LOCAL row_security = off",
    "DO $$",
    "DROP FUNCTION IF EXISTS public.kb_import_staging_size()",
    "DROP FUNCTION IF EXISTS public.kb_import_prune(text, integer, integer, integer)",
    "DROP FUNCTION IF EXISTS public.kb_import_clear_host(text, text, text, timestamptz, integer, boolean)",
    "DROP FUNCTION IF EXISTS public.kb_import_lease_give(text)",
    "DROP FUNCTION IF EXISTS public.kb_import_lease_renew(text, integer)",
    "DROP FUNCTION IF EXISTS public.kb_import_lease_take(text, integer)",
    "DROP TABLE IF EXISTS public.kb_import_lease",
    "DROP TABLE IF EXISTS public.kb_import_throttles",
    "DROP TABLE IF EXISTS public.kb_import_host_closings",
    "DROP TABLE IF EXISTS public.kb_import_bodies",
    "DROP TABLE IF EXISTS public.kb_import_records",
    "COMMIT",
)

#: The rollback guard's three refusals, in their order: an open closing; any closing or span row, open
#: or cleared; an offer row with the import's own stamp.
ROLLBACK_RAISES = (
    "'059 rollback: % open host closing(s); save and clear them first (SITTING_059.md)'",
    "'059 rollback: % closing row(s) and % throttle span row(s) stand; save them, then delete them as the "
    "owning role (SITTING_059.md)'",
    "'059 rollback: % imported offer row(s) stand; the import job takes them down first (SITTING_059.md)'",
)

#: The fixed text of the two later refusals up to their last percent sign (the sitting page quotes each).
ROLLBACK_FIXED = tuple(
    dict.fromkeys(p.strip() for r in ROLLBACK_RAISES[1:] for p in r.strip("'").split("%")[:-1] if p.strip())
)

#: The rollback guard's third count, compacted: the offer rows with the import's own stamp, read from the
#: staged records that hold an offer id, each joined to kb_offers by its key, once for each id column (the
#: check's K15 counts the same).
OWN_JOINS = tuple(
    "SELECT o.id FROM public.kb_import_records AS r JOIN public.kb_offers AS o ON o.id = r.offer_id_%s "
    "AND o.last_seen = r.offer_stamp WHERE r.offer_id_%s IS NOT NULL" % (c, c)
    for c in ("a", "b")
)
OWN_FROM_STAGED = OWN_JOINS[0] + " UNION " + OWN_JOINS[1]

#: The forms that would walk every offer row first (neither the third count nor K15 holds one).
OFFERS_WALKED_FIRST = (
    "FROM public.kb_offers AS o WHERE EXISTS",
    "IN (r.offer_id_a, r.offer_id_b)",
    "FROM public.kb_offers",
)

#: The prune's own setting: a read of kb_offers that row security would filter stops with the server's error.
ROW_SECURITY_OFF = "SET row_security = off"

#: The check's K05 fact for that setting, compacted, read the same way as search_path_set.
K05_ROW_SECURITY = (
    "('row_security_off', (('row_security=off' = ANY(coalesce(f.proconfig, ARRAY[]::text[]))))::text)"
)

#: The three lease functions' bodies, compacted with comments dropped: what makes one run exclude another.
LEASE_BOUNDS = (
    "IF p_holder IS NULL OR p_holder !~ '^[a-z0-9][a-z0-9-]{7,63}$' OR p_seconds IS NULL OR p_seconds < 60 "
    "OR p_seconds > 3600 THEN RAISE EXCEPTION '%s: bounds out of range'; END IF;"
)
LEASE_BODIES = {
    "kb_import_lease_take": (
        "DECLARE v_holder text; BEGIN " + LEASE_BOUNDS % "kb_import_lease_take"
        + " INSERT INTO public.kb_import_lease AS l (lease, holder, taken_at, expires_at)"
        " VALUES ('import', p_holder, now(), now() + make_interval(secs => p_seconds))"
        " ON CONFLICT (lease) DO UPDATE SET holder = excluded.holder, taken_at = excluded.taken_at,"
        " expires_at = excluded.expires_at WHERE l.expires_at <= now() RETURNING l.holder INTO v_holder;"
        " RETURN v_holder IS NOT DISTINCT FROM p_holder; END"
    ),
    "kb_import_lease_renew": (
        "DECLARE v_count integer; BEGIN " + LEASE_BOUNDS % "kb_import_lease_renew"
        + " UPDATE public.kb_import_lease AS l SET expires_at = now() + make_interval(secs => p_seconds)"
        " WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > now();"
        " GET DIAGNOSTICS v_count = ROW_COUNT; RETURN v_count = 1; END"
    ),
    "kb_import_lease_give": (
        "DECLARE v_count integer; BEGIN UPDATE public.kb_import_lease AS l SET expires_at = now()"
        " WHERE l.lease = 'import' AND l.holder = p_holder AND l.expires_at > now();"
        " GET DIAGNOSTICS v_count = ROW_COUNT; RETURN v_count = 1; END"
    ),
}

#: The raises of the assert block.
ASSERT_RAISES = (
    "'059 assert: % is missing or has row level security off'",
    "'059 assert: % holds a policy'",
    "'059 assert: % holds a foreign key'",
    "'059 assert: a role other than the owner and service_role holds a privilege on %'",
    "'059 assert: service_role holds a table privilege other than SELECT: %'",
    "'059 assert: service_role holds SELECT on % of the five tables'",
    "'059 assert: service_role column grants differ from this file in % place(s)'",
    "'059 assert: function % is missing, doubled, or its security, search_path, grant or body differs'",
    "'059 assert: % kb_import_ functions, not 6'",
)

#: Every fixed fragment of each assert raise: the text before, between and after its percent signs,
#: each stripped, none empty (the sitting page quotes each).
ASSERT_FIXED = tuple(
    dict.fromkeys(p.strip() for r in ASSERT_RAISES for p in r.strip("'").split("%") if p.strip())
)

#: The three ACL reads of the every-grantee test, compacted.
EVERY_GRANTEE = (
    "SELECT pc.relname::text AS what FROM pg_catalog.pg_class AS pc CROSS JOIN LATERAL "
    "pg_catalog.aclexplode(coalesce(pc.relacl, pg_catalog.acldefault('r', pc.relowner))) AS x",
    "SELECT pc.relname::text || '.' || a.attname::text FROM pg_catalog.pg_attribute AS a "
    "JOIN pg_catalog.pg_class AS pc ON pc.oid = a.attrelid CROSS JOIN LATERAL "
    "pg_catalog.aclexplode(a.attacl) AS x",
    "SELECT p.proname::text FROM pg_catalog.pg_proc AS p CROSS JOIN LATERAL "
    "pg_catalog.aclexplode(coalesce(p.proacl, pg_catalog.acldefault('f', p.proowner))) AS x",
)

#: The assert block's conditions, compacted: what each raise tests, not only its message.
ASSERT_CONDITIONS = (
    "FOREACH t IN ARRAY ARRAY[ 'kb_import_records', 'kb_import_bodies', 'kb_import_host_closings', "
    "'kb_import_throttles', 'kb_import_lease' ] LOOP",
    "WHERE ns.nspname = 'public' AND pc.relname = t AND pc.relrowsecurity ) THEN "
    "RAISE EXCEPTION '059 assert: % is missing or has row level security off', t;",
    "IF EXISTS (SELECT 1 FROM pg_catalog.pg_policy AS po WHERE po.polrelid = ('public.' || t)::regclass) THEN "
    "RAISE EXCEPTION '059 assert: % holds a policy', t;",
    "IF EXISTS ( SELECT 1 FROM pg_catalog.pg_constraint AS k WHERE k.contype = 'f' AND k.conrelid = "
    "('public.' || t)::regclass ) THEN RAISE EXCEPTION '059 assert: % holds a foreign key', t;",
    "IF n <> 5 THEN RAISE EXCEPTION '059 assert: service_role holds SELECT on % of the five tables', n;",
    "AND p.prosecdef = f.definer AND p.proconfig @> ARRAY['search_path=public'] "
    "AND has_function_privilege('service_role', p.oid, 'EXECUTE') "
    "AND position('execute' in lower(p.prosrc)) = 0 ) <> 1;",
    "IF n <> 6 THEN RAISE EXCEPTION '059 assert: % kb_import_ functions, not 6', n;",
)

GUARD_ROW_SECURITY = (
    "RAISE EXCEPTION '059 guard: the sitting role would read kb_offers through its row security "
    "(an empty read)'"
)

#: The prune's test that kb_offers holds none of the row's own offer rows (by id and stamp).
OWN_OFFERS_GONE = (
    "AND NOT EXISTS ( SELECT 1 FROM public.kb_offers AS o WHERE o.id IN (r.offer_id_a, r.offer_id_b) "
    "AND o.last_seen = r.offer_stamp )"
)

#: The prune's fourth delete: a body goes when it is older than p_body_hours OR its row is neither held
#: nor group-held.
R4_KEEP = (
    "b.created_at < now() - make_interval(hours => p_body_hours) OR NOT EXISTS ( SELECT 1 FROM "
    "public.kb_import_records AS r WHERE r.record_sha256 = b.record_sha256 AND (r.state = 'held' OR "
    "r.group_holds IS NOT NULL) )"
)

#: The check file's header (its comments before the WITH line) holds each of these.
CHECK_HEADER_NEEDLES = (
    "every grantee",
    "After the apply only a role that may read the five new tables can run this check",
    "service_role_differences 67",
    "before any rollback: K04 reads 0 rows for kb_import_host_closings and kb_import_throttles, "
    "K11 0 and K15 0",
    "row_security_off true for kb_import_prune and false for the other five",
)

#: The check file's rows and the names they print (found in its SQL with the comments dropped).
CHECK_NEEDLES = (
    "version_at_least_150000",
    "body_unqualified",
    "search_path_set",
    "row_security_off",
    "body_names_execute",
    "other_grantees",
    "service_role_differences",
    "open_closings",
    "held_now",
    "cleared_by_ruling",
    "import_offers_standing",
    "readable",
    "kb_foreign_keys",
    "idx_kb_import_records_held",
    "idx_kb_import_records_written",
    "idx_kb_import_records_merchant",
    "idx_kb_import_records_down",
    "idx_kb_import_records_created",
)

SITTING_NEEDLES = (
    "03:30",
    "06:15",
    CHECK_NAME,
    UP_REL,
    DOWN_REL,
    LOCAL_RUN_NAME,
    "## Undo",
    "## What this sitting does not prove",
    "nothing is applied by the merge",
    "K03",
    "K11",
    "K15",
    "K16",
    "059 guard: PostgreSQL 15 or later is needed",
    "059 guard: public.kb_products or public.kb_offers is missing (045 first)",
    "059 guard: the sitting role would read kb_offers through its row security (an empty read)",
    "059 guard: already present:",
    "059 assert:",
    "059 rollback:",
    "STOP",
    "change nothing",
    "nobody else",
    "Nothing is applied by the merge.",
    "You paste the check yourself, before and after the apply",
    "a fresh paste",
    "Before the first import",
    "you delete the saved rows yourself, as the owning role",
    "(0) The import service is off; no import apply runs until (8) says so (the take-down run of (2) is "
    "the one run of the job before then).",
    "K11 0 and K15 0, and K16 readable true",
    'query would be affected by row-level security policy for table "kb_offers"',
    "are met by the way through",
    "row_security_off true for kb_import_prune and false for the other five",
    "prunes nothing until the operator has put it right",
) + ASSERT_FIXED + ROLLBACK_FIXED

LOCAL_RUN_HEADS = (
    "## What is run, where",
    "## What must exist before U01",
    "## Setup",
    "## Up",
    "## Rows that must be TAKEN",
    "## Rows that must be REFUSED",
    "## Roles",
    "## Prune",
    "## Again, down, up",
    "## Mutants",
    "## What was NOT run",
    "## Results",
)

LOCAL_RUN_NEEDLES = (
    "invented",
    "example.test",
    "gen_random_uuid()",
    "stand-in",
    "production runs PostgreSQL 17",
    "cluster_super",
    "sitting_owner",
    "ember_owner",
    "ember_reader",
    "FORCE ROW LEVEL SECURITY",
    "23505",
    "23514",
    "23502",
    "42501",
    "PASS",
    "FAIL",
    "anon",
    "authenticated",
    "service_role",
    "body_unqualified",
    "ID | Result | SQLSTATE seen",
    "059 guard: public.kb_products or public.kb_offers is missing (045 first)",
    "059 guard: the sitting role would read kb_offers through its row security (an empty read)",
    "059 guard: already present: public.kb_import_lease",
    "059 rollback: 1 open host closing(s)",
    "kb_import_clear_host: 0 open closing(s) match, the ruling names",
    "the import lease is not held",
    "bounds out of range",
    "059 assert: a role other than the owner and service_role holds a privilege on",
    "059 assert: service_role holds a table privilege other than SELECT",
    "059 assert: kb_import_records holds a foreign key",
    "059 assert: service_role column grants differ from this file in 1 place(s)",
    "059 assert: function kb_import_prune is missing, doubled, or its security, search_path, grant or body differs",
    "nothing is installed",
    "Server version:",
    "taken twin",
)

#: Every step ID the local-run page must carry.
LOCAL_RUN_IDS = (
    ("L01", "G01", "L02", "L03", "L04", "K0", "G04", "U01", "K1", "L05", "G02", "G03", "U01b")
    + tuple("T%02d" % n for n in range(1, 33))
    + tuple("P%02d" % n for n in range(1, 30))
    + ("P18b", "P18c", "P18d", "P18e")
    + tuple("N%02d" % n for n in range(1, 12))
    + ("K2", "D00", "D01", "D02", "U03", "D03")
    + tuple("M%d" % n for n in range(1, 13))
    + ("L06", "L07", "K0r", "G04k", "G04c", "G04d", "K1r", "L05k", "G03a", "G03b")
    + ("P15b", "P16b", "P16c", "P16d", "P18a", "P22b", "P23b", "N06b", "N06c", "N10b")
    + ("K2r", "D00k", "D00c", "D01k", "K3", "K3r", "U03k", "D04", "M12k", "H01", "H01k", "U04", "U04k")
    + ("D05", "D06", "D07", "D08")
    + ("D05v", "D05a", "D06a", "D07a", "D08a", "D08k", "D09a", "D09", "D09k")
    + ("P30a", "P30", "P30k")
)

#: Every row the local-run page must see refused, in its own section.
REFUSED_IDS = (
    "R01", "R02", "R03", "R04", "R06", "R07", "R08", "R09", "R10", "R11", "R13", "R14", "R15", "R16",
    "R17", "R17b", "R17c", "R17d", "R18", "R19", "R20", "R21", "R22", "R23", "R23b", "R23c", "R23d",
    "R23e", "R24", "R24b", "R25", "R25b", "R26", "R26'", "R26a", "R26b", "R26c", "R27", "R28", "R29",
    "R30", "R31", "R32", "R33", "R34", "R35", "R36", "R37", "R37b", "R38", "R38b", "R39", "R39b",
    "R39c", "R39d", "R40", "R41", "R42", "R43", "R44", "R45", "R46", "R47", "R47b", "R47c", "R47d",
    "R47e", "R47f", "R47g", "R48", "R49",
)

#: (ID, the constraint name or SQLSTATE its line names).
REFUSED_NAMES = (
    ("R01", "kb_import_records_pkey"),
    ("R01", "23505"),
    ("R15", "kb_import_records_state_reason"),
    ("R17", "kb_import_records_state_reason"),
    ("R17b", "kb_import_records_state_reason"),
    ("R17c", "kb_import_records_state_reason"),
    ("R17d", "kb_import_records_state_reason"),
    ("R18", "kb_import_records_level_only_accepted"),
    ("R19", "kb_import_records_level_matches"),
    ("R20", "kb_import_records_confidence_only_accepted"),
    ("R21", "kb_import_records_stricter_reason"),
    ("R22", "kb_import_records_write_only_accepted"),
    ("R23", "kb_import_records_ids_only_stored"),
    ("R23b", "kb_import_records_ids_only_stored"),
    ("R23c", "kb_import_records_ids_only_stored"),
    ("R23d", "kb_import_records_ids_only_stored"),
    ("R23e", "kb_import_records_ids_only_stored"),
    ("R24", "kb_import_records_id_prefix"),
    ("R24b", "kb_import_records_id_prefix"),
    ("R25", "kb_import_records_variant_extends_product"),
    ("R25b", "kb_import_records_variant_extends_product"),
    ("R26", "kb_import_records_group_only_unwritten"),
    ("R26'", "kb_import_records_group_only_unwritten"),
    ("R27", "kb_import_records_group_time"),
    ("R30", "23502"),
    ("R31", "kb_import_host_closings_pkey"),
    ("R31", "23505"),
    ("R33", "kb_import_host_closings_cleared_after"),
    ("R36", "kb_import_records_refusal_never_accepted"),
    ("R37", "kb_import_records_withdrawn_time"),
    ("R37b", "kb_import_records_withdrawn_time"),
    ("R39", "kb_import_bodies_version_in_record"),
    ("R39b", "kb_import_bodies_version_in_record"),
    ("R39c", "kb_import_bodies_version_in_record"),
    ("R39d", "kb_import_bodies_version_in_record"),
    ("R40", "kb_import_host_closings_cleared_together"),
    ("R41", "kb_import_host_closings_one_per_file"),
    ("R41", "23505"),
    ("R43", "kb_import_throttles_marks_ordered"),
    ("R44", "kb_import_lease_span"),
    ("R45", "kb_import_throttles_one_per_span"),
    ("R45", "23505"),
    ("R47", "kb_import_records_offer_ids"),
    ("R47b", "kb_import_records_offer_ids"),
    ("R47c", "kb_import_records_offer_ids"),
    ("R47d", "kb_import_records_offer_ids"),
    ("R47e", "kb_import_records_offer_ids"),
    ("R47f", "kb_import_records_offer_ids"),
    ("R47g", "kb_import_records_offer_ids"),
    ("R48", "kb_import_records_withdrawn_time"),
)

README_NEEDLES = (
    UP_REL,
    DOWN_REL,
    CHECK_NAME,
    SITTING_NAME,
    LOCAL_RUN_NAME,
    RECORD_NAME,
    "tests/test_import1_store.py",
    "pastes the check",
)

#: the words the papers may not hold
PROCESS_WORDS = re.compile(
    r"\blane\b|\bside [AB]\b|\bbridge\b|\bsession\b|\brelay\b|\borchestrator\b|\breviewers?\b"
    r"|\bgates?\b|\brounds?\b|\bdeltas?\b|\bfix 3b\b|\bthe spec\b",
    re.I,
)

#: A host under a real top-level name (the papers use names under example.test only).
REAL_HOST = re.compile(
    r"\b(?:[a-z0-9-]+\.)+(?:com|net|org|io|co|bh|sa|ae|kw|qa|om|shop|store|me|uk|app|dev|ai|info|biz)\b",
    re.I,
)

#: The objects of 059, as a name may appear in code.
OBJECT_NAME = re.compile(
    r"\bkb_import_(?:records|bodies|host_closings|throttles|lease|lease_take|lease_renew|lease_give"
    r"|clear_host|prune|staging_size)\b"
)
#: In a later step only this file may name them, each on one constant line.
C01_ALLOWED_FILE = "scripts/cron_kb_import.py"

#: The check's body_unqualified pattern as Python reads it (\m and \M read as \b): a relation after from,
#: join, update or into not written with public. (in comments and literals too, as the server counts).
BODY_UNQUALIFIED = re.compile(r"\b(from|join|update|into)\s+(?!\s|public[.]|[pv]_|set\b)", re.I)


# ---------------------------------------------------------------------------
# helpers (the forms of tests/test_ck2b_p2_store.py)
# ---------------------------------------------------------------------------


def _require(path: Path) -> str:
    assert path.exists(), "missing %s" % path.relative_to(ROOT).as_posix()
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _repo_bytes(path: Path) -> bytes:
    """A repository file's bytes; CRLF folded to LF only on a Windows checkout."""
    assert path.exists(), "missing %s" % path.relative_to(ROOT).as_posix()
    data = path.read_bytes()
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _sql_without_comments(sql: str) -> str:
    """The SQL with every -- comment dropped to its line's end, outside quotes."""
    out, quote, i = [], "", 0
    while i < len(sql):
        ch = sql[i]
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        elif sql.startswith("--", i):
            end = sql.find("\n", i)
            i = len(sql) if end < 0 else end
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _strip_literals(sql: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def _code(sql: str) -> str:
    """SQL outside every dollar-quoted body and comment."""
    return re.sub(r"\$(\w*)\$.*?\$\1\$", "$$", _strip_comments(sql), flags=re.DOTALL)


def _stmts(sql: str) -> list:
    return [_compact(s) for s in _code(sql).split(";") if s.strip()]


def _dollar_body(sql: str, tag: str) -> str:
    m = re.search(r"\$%s\$(.*?)\$%s\$" % (tag, tag), _strip_comments(sql), re.DOTALL)
    assert m, "no $%s$ block" % tag
    return m.group(1)


def _create_table(raw: str, table: str) -> str:
    head = "CREATE TABLE public.%s (" % table
    found = [s for s in _stmts(raw) if s.startswith(head)]
    assert len(found) == 1, (table, len(found))
    return found[0]


def _balanced(text: str, start: int) -> str:
    """The text from the first "(" at or after start to its matching ")"."""
    i = text.index("(", start)
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    raise AssertionError("unbalanced brackets")


def _constraint(table_stmt: str, name: str) -> str:
    key = "CONSTRAINT %s " % name
    assert table_stmt.count(key) == 1, name
    return _balanced(table_stmt, table_stmt.index(key))


def _top_items(table_stmt: str) -> list:
    """The column and constraint items of a CREATE TABLE, split at top-level commas."""
    inner = _balanced(table_stmt, 0)[1:-1]
    items, depth, cur = [], 0, ""
    for ch in inner:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            items.append(cur.strip())
            cur = ""
        else:
            cur += ch
    items.append(cur.strip())
    return [i for i in items if i]


def _columns(table_stmt: str) -> list:
    return [i.split()[0] for i in _top_items(table_stmt) if not i.startswith("CONSTRAINT ")]


def _column_def(table_stmt: str, column: str) -> str:
    found = [i for i in _top_items(table_stmt) if i.split()[0] == column]
    assert len(found) == 1, column
    return found[0]


def _functions(raw: str) -> dict:
    """name -> (argument text, header between the arguments and AS, body), comments stripped."""
    out = {}
    pat = r"CREATE FUNCTION public\.(kb_import_\w+)\s*\(([^)]*)\)\s*(.*?)\bAS \$\$(.*?)\$\$;"
    for m in re.finditer(pat, _strip_comments(raw), re.DOTALL):
        assert m.group(1) not in out, "doubled %s" % m.group(1)
        out[m.group(1)] = (_compact(m.group(2)), _compact(m.group(3)), m.group(4))
    return out


def _grants(raw: str) -> list:
    return [s for s in _stmts(raw) if s.startswith("GRANT ")]


def _column_grants(raw: str) -> dict:
    out = {}
    for s in _grants(raw):
        m = re.match(r"^GRANT (INSERT|UPDATE) \((.*)\) ON TABLE public\.(kb_import_\w+) TO service_role$", s)
        if m:
            key = "%s %s" % (m.group(1), m.group(3))
            assert key not in out, "two grants for %s" % key
            out[key] = [c.strip() for c in m.group(2).split(",")]
    return out


def _assert_lists(raw: str) -> dict:
    body = _dollar_body(raw, "assert")
    out = {}
    for rel, priv, cols in re.findall(r"\('(kb_import_\w+)', '(INSERT|UPDATE)', ARRAY\[(.*?)\]\)", body, re.S):
        out["%s %s" % (priv, rel)] = re.findall(r"'(\w+)'", cols)
    return out


def _raw_bodies(raw: str) -> dict:
    """name -> the body of each function as the server keeps it (comments and literals in)."""
    out = {}
    pat = r"CREATE FUNCTION public\.(kb_import_\w+)\s*\([^)]*\)\s*.*?\bAS \$\$(.*?)\$\$;"
    for m in re.finditer(pat, raw, re.DOTALL):
        assert m.group(1) not in out, "doubled %s" % m.group(1)
        out[m.group(1)] = m.group(2)
    return out


def _want_lists(check: str) -> dict:
    """The check file's own list of column grants (its want block), "PRIVILEGE table" -> columns."""
    sql = _sql_without_comments(check)
    assert sql.count("want AS (") == 1 and sql.count("got AS (") == 1, "want and got once each"
    block = sql.split("want AS (", 1)[1].split("got AS (", 1)[0]
    out = {}
    for rel, priv, cols in re.findall(r"\('(kb_import_\w+)', '(INSERT|UPDATE)', ARRAY\[(.*?)\]\)", block, re.S):
        key = "%s %s" % (priv, rel)
        assert key not in out, "two lists for %s" % key
        out[key] = re.findall(r"'(\w+)'", cols)
    return out


def _module_literal(path: Path, name: str):
    assert path.exists(), "missing %s" % path.relative_to(ROOT).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return ast.literal_eval(node.value)
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("%s not found in %s" % (name, path.name))


def _relations_named(body: str) -> list:
    """Every relation a function body names in a statement: INSERT INTO, DELETE FROM, an UPDATE
    that starts a statement (not ON CONFLICT's DO UPDATE, not FOR UPDATE), FROM and JOIN."""
    code = _strip_literals(_strip_comments(body))
    names = []
    names += re.findall(r"\bINSERT\s+INTO\s+([\w.]+)", code)
    names += re.findall(r"\bDELETE\s+FROM\s+([\w.]+)", code)
    names += re.findall(r"(?<!\bDO )(?<!\bFOR )\bUPDATE\s+([\w.]+)", code)
    names += re.findall(r"(?<!\bDELETE )(?<!\bDISTINCT )\bFROM\s+([\w.]+)", code)
    names += re.findall(r"\bJOIN\s+([\w.]+)", code)
    return [n for n in names if n.upper() != "SET"]


#: Catalog columns of type "char" (the form of tests/test_ck2b_p2_store.py): a text joined to one
#: by || does not resolve since PostgreSQL 15 unless the column is cast to text.
CHAR_CATALOG_COLUMNS = (
    "confdeltype", "confupdtype", "confmatchtype", "contype",
    "relkind", "relpersistence", "relreplident",
    "attidentity", "attgenerated", "attalign", "attstorage", "attcompression",
    "typtype", "typcategory", "typalign", "typstorage", "typdelim",
    "prokind", "provolatile", "proparallel",
    "polcmd", "tgenabled", "deptype", "defaclobjtype", "ev_type", "ev_enabled",
    "oprkind", "aggkind", "castcontext", "castmethod", "amoppurpose",
    "collprovider", "datlocprovider", "evtenabled",
    "amtype", "partstrat", "privtype", "srsubstate", "subtwophasestate", "substream", "stxkind",
)
_CAST_AFTER = re.compile(r"\s*(?:\)\s*)*::\s*text\b", re.I)
_JOIN_AFTER = re.compile(r"\s*(?:\)\s*)*(?:,[^()]*\)\s*(?:\)\s*)*)?\|\|")
_JOIN_BEFORE = re.compile(r"\|\|\s*(?:\(\s*|(?:coalesce|nullif)\s*\(\s*)*$", re.I)


def _char_concat_faults(sql: str) -> list:
    nc = _strip_comments(sql)
    texts = [_strip_literals(nc)]
    texts += [m.replace("''", "'") for m in re.findall(r"'((?:[^']|'')*)'", nc)]
    faults = []
    for text in texts:
        for col in CHAR_CATALOG_COLUMNS:
            for m in re.finditer(r"(?<![\w.])(?:\w+\.)?%s\b" % col, text):
                after = text[m.end():]
                if _CAST_AFTER.match(after):
                    continue
                before = text[:m.start()]
                if _JOIN_AFTER.match(after) or _JOIN_BEFORE.search(before):
                    faults.append(m.group(0))
    return faults


def _section(raw: str, head: str) -> str:
    m = re.search(r"^%s[^\n]*\n(.*?)(?=^## |\Z)" % re.escape(head), raw, re.M | re.S)
    assert m, "no section %s" % head
    return m.group(1)


def _b64sha(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


# ---------------------------------------------------------------------------
# the up file and the rollback
# ---------------------------------------------------------------------------


def test_import1_s01_objects_created_once():
    raw = _require(UP)
    _require(DOWN)
    assert sorted(p.name for p in MIG.glob(NUM + "_*.sql")) == [NAME]
    assert sorted(p.name for p in RB.glob(NUM + "_*.sql")) == [NAME]
    assert re.fullmatch(r"[0-9]{3}", NUM) and NUM not in TAKEN_OR_RESERVED
    code = _code(raw)
    tables = re.findall(r"\bCREATE TABLE public\.(kb_import_\w+) \(", code)
    assert tables == list(TABLES), tables
    assert len(re.findall(r"\bCREATE\s+TABLE\b", code)) == 5
    names = re.findall(r"\bCREATE FUNCTION public\.(kb_import_\w+)\s*\(", code)
    assert names == [n for n, _ in FUNCTIONS], names
    assert len(re.findall(r"\bCREATE\s+FUNCTION\b", code)) == 6
    stripped = _strip_comments(raw)
    assert "OR REPLACE" not in stripped.upper()
    for m in re.finditer(r"IF\s+NOT\s+EXISTS", stripped):
        assert re.match(r"\s*\(", stripped[m.end():]), "a CREATE ... IF NOT EXISTS"
    named = re.findall(r"\bCONSTRAINT (\w+) ", code)
    assert named == list(NAMED), named
    guard = _compact(_dollar_body(raw, "guard"))
    for t in TABLES:
        assert "'public.%s'" % t in guard, t
    assert "left(p.proname::text, 10) = 'kb_import_'" in guard
    assert "RAISE EXCEPTION '059 guard: already present: % (059 is applied once; read the check file)'" in guard


def test_import1_s02_reason_by_format_couplings_follow_judge():
    raw = _require(UP)
    judge = ROOT / JUDGE_REL
    reasons = tuple(_module_literal(judge, "REASONS"))
    refused = tuple(_module_literal(judge, "_REFUSED"))
    levels = tuple(_module_literal(judge, "_LEVELS").values())
    held = [r for r in reasons if r not in refused and r not in levels and r != "own_reader"]
    assert len(held) == 11, held
    for word in held + ["axis_missing", "key_conflict"]:
        assert not re.search(r"\b%s\b" % word, raw), word
    low = raw.lower()
    assert "perfume" not in low and "fragrances" not in low
    t = _create_table(raw, "kb_import_records")
    assert "reason text NOT NULL CHECK (reason ~ '^[a-z][a-z_]{0,31}$')" in t
    assert "method text CHECK (method IS NULL OR method ~ '^[a-z][a-z_]{0,31}$')" in t
    c = _constraint(t, "kb_import_records_state_reason")
    m = re.search(r"\(state = 'accepted'\) = \(reason IN \(([^)]*)\)\)", c)
    assert m, "no accepted coupling"
    assert sorted(re.findall(r"'(\w+)'", m.group(1))) == sorted(levels)
    m = re.search(r"\(state = 'skipped'\) = \((.*?)\) AND \(state = 'refused'\)", c)
    assert m, "no skipped coupling"
    assert m.group(1) == "reason = 'own_reader'", m.group(1)
    m = re.search(r"\(state = 'refused'\) = \(reason IN \(([^)]*)\)\)", c)
    assert m, "no refused coupling"
    assert tuple(re.findall(r"'(\w+)'", m.group(1))) == refused


def test_import1_s03_group_words_bounded():
    raw = _require(UP)
    m = re.search(r"group_holds ~ '([^']+)'", _code(raw))
    assert m, "no group_holds pattern"
    rx = re.compile(m.group(1))
    word = "axis_missing"
    taken = [word, " ".join([word] * 8), "a" + "b" * 31, "axis_missing key_conflict"]
    refused = [" ".join([word] * 9), "axis_missing  key_conflict", "Axis", "a" + "b" * 32, "", "9axis"]
    assert [bool(rx.fullmatch(s)) for s in taken] == [True] * len(taken)
    assert [bool(rx.fullmatch(s)) for s in refused] == [False] * len(refused)


def test_import1_s04_refusal_never_accepted():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_records")
    assert "CONSTRAINT kb_import_records_refusal_never_accepted CHECK (refusal IS NULL OR state <> 'accepted')" in t
    assert "refusal text CHECK (refusal IS NULL OR refusal IN ('closing', 'throttle'))" in t


def test_import1_s05_column_grants_exact():
    raw = _require(UP)
    got = _column_grants(raw)
    assert sorted(got) == sorted(COLUMN_GRANTS), sorted(got)
    for key, cols in COLUMN_GRANTS.items():
        assert len(got[key]) == len(set(got[key])), key
        assert set(got[key]) == set(cols), (key, sorted(set(got[key]) ^ set(cols)))
    assert len(got["INSERT kb_import_records"]) == 29
    assert len(got["UPDATE kb_import_records"]) == 15
    for table, not_insert in NOT_INSERT.items():
        cols = _columns(_create_table(raw, table))
        insert = set(COLUMN_GRANTS["INSERT " + table])
        assert set(cols) == insert | set(not_insert), (table, sorted(set(cols) ^ (insert | set(not_insert))))
        assert not insert & set(not_insert), table
    records = _columns(_create_table(raw, "kb_import_records"))
    assert len(records) == 31
    update = set(COLUMN_GRANTS["UPDATE kb_import_records"])
    assert set(records) == update | set(NOT_UPDATE) and not update & set(NOT_UPDATE)
    lease = _create_table(raw, "kb_import_lease")
    assert _columns(lease) == ["taken_at", "expires_at", "lease", "holder"]
    want = _assert_lists(raw)
    assert sorted(want) == sorted(got), sorted(want)
    for key in got:
        assert sorted(want[key]) == sorted(got[key]), key
    check = _want_lists(_require(CHECK))
    assert sorted(check) == sorted(got), sorted(check)
    for key in got:
        assert sorted(check[key]) == sorted(got[key]), key


def test_import1_s06_grants_and_revokes_service_role_only():
    raw = _require(UP)
    st = _stmts(raw)
    grants = _grants(raw)
    for g in grants:
        assert g.endswith(" TO service_role"), g
        head = g.split(" ON ", 1)[0]
        assert not re.search(r"\b(DELETE|TRUNCATE|REFERENCES|TRIGGER|ALL)\b", head), g
    table_grants = ["GRANT SELECT ON TABLE public.%s TO service_role" % t for t in TABLES]
    fn_grants = ["GRANT EXECUTE ON FUNCTION public.%s(%s) TO service_role" % f for f in FUNCTIONS]
    column = [g for g in grants if re.match(r"^GRANT (INSERT|UPDATE) \(", g)]
    assert len(column) == len(COLUMN_GRANTS)
    assert sorted(grants) == sorted(table_grants + fn_grants + column), grants
    for t in TABLES:
        create = [i for i, s in enumerate(st) if s.startswith("CREATE TABLE public.%s (" % t)]
        revoke = "REVOKE ALL ON TABLE public.%s FROM PUBLIC, anon, authenticated, service_role" % t
        assert st.count(revoke) == 1, t
        assert create and st.index(revoke) > create[0], t
    for name, sig in FUNCTIONS:
        create = [i for i, s in enumerate(st) if s.startswith("CREATE FUNCTION public.%s(" % name)]
        revoke = "REVOKE ALL ON FUNCTION public.%s(%s) FROM PUBLIC, anon, authenticated, service_role" % (name, sig)
        assert st.count(revoke) == 1, name
        assert len(create) == 1 and st.index(revoke) > create[0], name
        grant = "GRANT EXECUTE ON FUNCTION public.%s(%s) TO service_role" % (name, sig)
        assert st.index(grant) > st.index(revoke), name
    assert len([s for s in st if s.startswith("REVOKE ")]) == 11
    for t in TABLES:
        assert st.count("ALTER TABLE public.%s ENABLE ROW LEVEL SECURITY" % t) == 1, t


def test_import1_s07_definer_functions_under_lease():
    raw = _require(UP)
    fns = _functions(raw)
    assert sorted(fns) == sorted(n for n, _ in FUNCTIONS), sorted(fns)
    for name, _sig in FUNCTIONS:
        head = fns[name][1]
        assert "SET search_path = public" in head, name
        if name in INVOKER:
            assert "SECURITY INVOKER" in head and "SECURITY DEFINER" not in head, name
        else:
            assert "SECURITY DEFINER" in head and "SECURITY INVOKER" not in head, name
    for name in UNDER_LEASE:
        body = _compact(fns[name][2])
        lease = (
            "IF NOT EXISTS ( SELECT 1 FROM public.kb_import_lease AS l WHERE l.lease = 'import' "
            "AND l.holder = p_holder AND l.expires_at > now() ) THEN "
            "RAISE EXCEPTION '%s: the import lease is not held'; END IF;" % name
        )
        bounds = "RAISE EXCEPTION '%s: bounds out of range';" % name
        assert lease in body, name
        assert bounds in body, name
        assert body.index(bounds) < body.index(lease), name
    for name, want in LEASE_BODIES.items():
        assert _compact(fns[name][2]) == want, name


def test_import1_s08_retention_by_own_offer_rows():
    raw = _require(UP)
    body = _compact(_functions(raw)["kb_import_prune"][2])
    fns = _functions(raw)
    assert _strip_comments(raw).count(ROW_SECURITY_OFF) == 1, "the row security setting once in the up file"
    assert raw.count("\nSET search_path = public\n%s\n" % ROW_SECURITY_OFF) == 1, "right after the search path"
    head = fns["kb_import_prune"][1]
    assert head.endswith("SET search_path = public " + ROW_SECURITY_OFF), head
    for name, _sig in FUNCTIONS:
        if name != "kb_import_prune":
            assert "row_security" not in fns[name][1] + fns[name][2], name
    parts = body.split("DELETE FROM ")[1:]
    assert len(parts) == 4, len(parts)
    r1, r2, r3, r4 = [p.split("GET DIAGNOSTICS", 1)[0] for p in parts]
    for part in (r1, r2, r3):
        assert part.startswith("public.kb_import_records AS d "), part[:40]
        assert "LIMIT p_limit" in part
    assert r4.startswith("public.kb_import_bodies AS d ") and "LIMIT p_limit" in r4
    days = "r.created_at < now() - make_interval(days => p_unwritten_days)"
    assert days in r1 and "coalesce(r.offers_written, 0) = 0" in r1
    for needle in (
        "r.offers_written > 0",
        "r.created_at < now() - interval '12 hours'",
        "n.offers_written > 0",
        "n.variant_id = r.variant_id",
        "n.merchant_id = r.merchant_id",
        "(n.observed_at, n.record_sha256) > (r.observed_at, r.record_sha256)",
        OWN_OFFERS_GONE,
    ):
        assert needle in r2, needle
    assert "r.offers_written > 0" in r3 and days in r3 and OWN_OFFERS_GONE in r3
    assert "variant_id" not in r3 and "merchant_id" not in r3
    assert "b.created_at < now() - make_interval(hours => p_body_hours)" in r4
    assert "(r.state = 'held' OR r.group_holds IS NOT NULL)" in r4
    assert R4_KEEP in r4
    code = _strip_comments(raw)
    assert not re.search(r"\bDELETE\s+FROM\s+(?:public\.)?kb_import_(?:host_closings|throttles)\b", code)
    assert not re.search(r"\bTRUNCATE\b", code, re.I)
    assert len(re.findall(r"\bDELETE\s+FROM\b", code)) == 4


def test_import1_s09_octet_bounds_and_five_indexes():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_records")
    for needle in (
        "char_length(product_id) BETWEEN 3 AND 512 AND octet_length(product_id) <= 1024",
        "variant_id text CHECK (variant_id IS NULL OR octet_length(variant_id) <= 1536)",
    ):
        assert needle in t, needle
    c = _constraint(t, "kb_import_records_id_prefix")
    assert c == "( product_id IS NULL OR split_part(product_id, '|', 1) ~ '^[a-z][a-z_]{0,31}$' )", c
    assert not re.search(r"\bCASE\b", _code(raw), re.I)
    found = [s for s in _stmts(raw) if re.match(r"CREATE (UNIQUE )?INDEX\b", s)]
    assert found == list(INDEXES), found
    code = _code(raw)
    assert "idx_kb_import_records_sighting" not in code and "idx_kb_import_records_host" not in code
    for stmt in found:
        cols = stmt.split(" (", 1)[1].split(")", 1)[0]
        for col in [c.split()[0] for c in cols.split(",")]:
            if col in INDEX_TIME_COLUMNS:
                continue
            assert INDEX_TEXT_BOUNDS[col] in t, col


def test_import1_s10_rollback_raises_over_open_closing():
    raw = _require(DOWN)
    assert _stmts(raw) == list(DOWN_STMTS), _stmts(raw)
    stmts = _stmts(raw)
    off = "SET LOCAL row_security = off"
    assert stmts.count(off) == 1, "row security off once"
    assert stmts.index(DOWN_STMTS[1]) < stmts.index(off) < stmts.index("DO $$"), "row security off first"
    body = _compact(_dollar_body(raw, "guard"))
    locks = (
        "LOCK TABLE public.kb_import_host_closings IN SHARE MODE;",
        "LOCK TABLE public.kb_import_throttles IN SHARE MODE;",
        "LOCK TABLE public.kb_import_records IN SHARE MODE;",
    )
    count = "WHERE c.cleared_at IS NULL"
    test = "IF open_count > 0 THEN"
    tests = ("IF closing_count > 0 OR span_count > 0 THEN", "IF offer_count > 0 THEN")
    branch = "IF to_regclass('public.kb_import_records') IS NOT NULL"
    third = "SELECT count(*) INTO offer_count FROM ( %s ) AS own;" % OWN_FROM_STAGED
    raises = tuple("RAISE EXCEPTION %s," % r for r in ROLLBACK_RAISES)
    for needle in locks + (count, test) + tests + (branch, third) + raises:
        assert body.count(needle) == 1, needle
    at = [body.index(r) for r in raises]
    assert at == sorted(at), "the three refusals out of order"
    assert body.index(locks[0]) < body.index(count) < body.index(test) < at[0]
    assert body.index(locks[1]) < at[1]
    assert at[0] < body.index(tests[0]) < at[1], "the second refusal's condition before its raise"
    assert at[1] < body.index(tests[1]) < at[2], "the third refusal's condition before its raise"
    assert body.index(locks[1]) < body.index(branch) < body.index(locks[2]) < body.index(third) < at[2], (
        "the records lock after the throttles lock, inside its branch, before the third count"
    )
    assert raises[0] + " open_count;" in body
    before = _strip_literals(body[:at[1]]).split(";")
    every = [s for s in before if "count(*)" in s and "FROM public.kb_import_host_closings" in s]
    every = [s for s in every if "cleared_at" not in s]
    spans = [s for s in before if "count(*)" in s and "FROM public.kb_import_throttles" in s]
    assert every and spans, "the second refusal counts every closing and every span"
    stamp = _strip_literals(body[:at[2]]).split(";")
    offers = [_compact(s) for s in stamp if "public.kb_offers" in s]
    assert offers == [third[:-1]], offers
    for form in OFFERS_WALKED_FIRST:
        assert form not in body, form
    code = _strip_literals(body).upper()
    assert "DROP " not in code and "DELETE " not in code and "TRUNCATE" not in code
    assert "CASCADE" not in _code(raw).upper()


def test_import1_s11_assert_every_grantee():
    raw = _require(UP)
    s = _strip_comments(raw)
    assert s.rindex("$assert$") > s.rindex("GRANT ")
    assert _compact(s.rsplit("$assert$", 1)[1]) == "; COMMIT;"
    body = _compact(_dollar_body(raw, "assert"))
    for needle in ASSERT_RAISES:
        assert ("RAISE EXCEPTION " + needle) in body, needle
    for needle in EVERY_GRANTEE:
        assert needle in body, needle[:60]
    assert "x.grantee NOT IN (pc.relowner, sr)" in body
    assert "x.grantee NOT IN (p.proowner, sr)" in body
    for needle in ASSERT_CONDITIONS:
        assert needle in body, needle[:60]


def test_import1_s12_paste_safe_bytes():
    for path in (UP, DOWN, CHECK):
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


def test_import1_s13_papers():
    for path in (CHECK, SITTING, README, LOCAL_RUN):
        _require(path)
    names = {p.name for p in DOCS.iterdir()}
    assert {CHECK_NAME, SITTING_NAME, "README.md", LOCAL_RUN_NAME} <= names, sorted(names)
    assert names <= {CHECK_NAME, SITTING_NAME, "README.md", LOCAL_RUN_NAME, RECORD_NAME}, sorted(names)
    for path in sorted(DOCS.iterdir()):
        raw = _repo_bytes(path)
        assert all(b < 128 for b in raw), path.name
        assert b"\r" not in raw, path.name
        assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), path.name
        text = raw.decode("ascii")
        assert "@" not in text and "://" not in text, path.name
        assert not re.search(r"\b[a-z0-9]{20}\.[a-z]+\.co\b|pooler|\.co\b", text, re.I), path.name
        assert not REAL_HOST.search(text), path.name
        assert not re.search(r"local_[0-9a-f]{6}", text), path.name
        assert not re.search(r"\bS[0-9]{2,3}(-[0-9A-Za-z]+)?\b", text), path.name
        assert not PROCESS_WORDS.search(text), (path.name, PROCESS_WORDS.search(text).group(0))
        assert not re.search(r"[0-9a-f]{16,}", text, re.I), path.name
        assert not re.search(r"\d{8}", text), path.name
        assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text), path.name
        assert "035 -> 036" not in text, path.name
    # The check: read only, one statement, every K row, every grantee.
    check = _require(CHECK)
    code = _strip_literals(_strip_comments(check))
    assert len([x for x in code.split(";") if x.strip()]) == 1, "one statement"
    assert code.strip().startswith("WITH")
    words = r"\b(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|CREATE|DROP|GRANT|REVOKE|COPY|CALL|DO|LOCK|SET)\b"
    assert re.findall(words, code, re.I) == []
    for word in ("md5", "string_agg", "to_jsonb", "digest"):
        assert not re.search(word, check, re.I), word
    sql_only = _sql_without_comments(check)
    for n in range(1, 17):
        assert "K%02d" % n in sql_only, "K%02d" % n
    header = check.split("\nWITH", 1)[0]
    header_text = _compact(re.sub(r"(?m)^\s*--", " ", header))
    for needle in CHECK_HEADER_NEEDLES:
        assert needle in header_text, needle
    for needle in CHECK_NEEDLES + NAMED + TABLES + tuple(n for n, _ in FUNCTIONS):
        assert needle in sql_only, needle
    flat = _compact(sql_only)
    assert flat.count(K05_ROW_SECURITY) == 1, "the K05 fact row_security_off once"
    assert "('security_definer'" in flat and "'K06 grantees'" in flat, "the K05 facts and K06"
    k05_at = flat.index(K05_ROW_SECURITY)
    assert flat.index("('security_definer'") < k05_at < flat.index("'K06 grantees'"), "among the K05 facts"
    assert "'K15 import_offers_standing'" in sql_only and "'K16 " in sql_only, "K15 and K16"
    k15 = sql_only[sql_only.index("'K15 import_offers_standing'"):sql_only.index("'K16 ")]
    k15 = _compact("".join(re.findall(r"'((?:[^']|'')*)'", k15)))
    assert "count(*)" in k15 and OWN_FROM_STAGED in k15, "K15 counts from the staged records"
    for form in OFFERS_WALKED_FIRST:
        assert form not in k15, form
    faults = {}
    for path in (CHECK, UP, DOWN):
        bad = _char_concat_faults(_require(path))
        if bad:
            faults[path.name] = bad
    assert faults == {}, faults
    assert _char_concat_faults("SELECT 'a=' || con.confdeltype") == ["con.confdeltype"]
    assert _char_concat_faults("SELECT 'a=' || con.confdeltype::text") == []
    # The sitting page: the owner's five steps in order.
    sitting = _require(SITTING)
    compact = _compact(sitting)
    pos = []
    for n in range(1, 6):
        label = "OWNER STEP %d:" % n
        assert label in compact, label
        pos.append(compact.index(label))
    assert pos == sorted(pos), "owner steps out of order"
    assert len(re.findall(r"OWNER STEP \d:", sitting)) == 5
    for n in range(1, 10):
        assert re.search(r"^%d\. " % n, sitting, re.M), "step %d" % n
    for needle in SITTING_NEEDLES:
        assert needle in compact, needle
    assert "would let the prune see no offer row" not in compact, "the prune's old limit"
    assert set(re.findall(r"\b\d{4,}\b", sitting)) <= {"150000", "2026"}
    # The local-run page: its heads, its step IDs and the rows it must see refused.
    run = _require(LOCAL_RUN)
    heads = re.findall(r"^## [^\n]*", run, re.M)
    pos = []
    for head in LOCAL_RUN_HEADS:
        assert head in heads, head
        pos.append(heads.index(head))
    assert pos == sorted(pos), "local-run heads out of order"
    assert heads[heads.index("## What is run, where") + 1] == "## What must exist before U01", heads
    for needle in LOCAL_RUN_NEEDLES + NAMED:
        assert needle in run, needle
    assert "Server version:" in _section(run, "## Results"), "Server version: outside the results"
    table = re.findall(r"(?m)^\|([^|\n]*)\|([^|\n]*)\|", _section(run, "## Results"))
    results = [(a.strip(), b.strip()) for a, b in table]
    results = [(a, b) for a, b in results if a != "ID" and not re.fullmatch(r"-+", a)]
    ids = [a for a, _ in results]
    assert ids and len(ids) == len(set(ids)), "an ID twice in the results"
    assert [a for a, b in results if b != "PASS" and not b.startswith("NOT RUN")] == [], "a result not PASS"
    steps = set(re.findall(r"(?m)^- ([A-Z]\d+[a-z]*'?)(?![\w'])", run))
    assert set(ids) == steps, sorted(set(ids) ^ steps)
    assert re.search(r"^- D00c\b[^\n]*\(service_role\)", run, re.M), "D00c names its role"
    for rid in LOCAL_RUN_IDS:
        assert re.search(r"(?<![\w'])%s(?![\w'])" % re.escape(rid), run), rid
    prune = _section(run, "## Prune")
    steps30 = {}
    for rid in ("P30a", "P30", "P30k"):
        found = re.findall(r"(?m)^- %s (.*)$" % rid, prune)
        assert len(found) == 1, rid
        steps30[rid] = found[0]
    assert "FORCE ROW LEVEL SECURITY" in steps30["P30a"] and "NO FORCE" not in steps30["P30a"], steps30["P30a"]
    refused = (
        "kb_import_prune",
        'query would be affected by row-level security policy for table "kb_offers"',
        "42501",
    )
    for needle in refused:
        assert needle in steps30["P30"], needle
    assert "NO FORCE ROW LEVEL SECURITY" in steps30["P30k"], steps30["P30k"]
    assert prune.index("- P30a ") < prune.index("- P30 ") < prune.index("- P30k "), "P30a, P30, P30k in order"
    assert run.count("## Rows that must be REFUSED") == 1, "the refused head once"
    section = _section(run, "## Rows that must be REFUSED")
    starts = []
    for line in section.split("\n"):
        first = re.match(r"^\W*(R\d\d[a-z]?'?)(?![\w'])", line)
        if first:
            starts.append(first.group(1))
    assert sorted(starts) == sorted(REFUSED_IDS), sorted(set(starts) ^ set(REFUSED_IDS))
    for rid, name in REFUSED_NAMES:
        pattern = r"^\W*%s(?![\w'])[^\n]*%s" % (re.escape(rid), re.escape(name))
        assert re.search(pattern, section, re.M), (rid, name)
    # The README: what the folder holds, in ten lines at most.
    readme = _require(README)
    for needle in README_NEEDLES:
        assert needle in readme, needle
    assert len([ln for ln in readme.split("\n") if ln.strip()]) <= 10


def test_import1_s14_listing_moves_by_the_pair_only():
    _require(UP)
    _require(DOWN)
    listing = sorted(os.listdir(MIG))
    rb_listing = sorted(os.listdir(RB))
    assert [n for n in listing if n.startswith(NUM)] == [NAME], [n for n in listing if n.startswith(NUM)]
    assert [n for n in rb_listing if n.startswith(NUM)] == [NAME]
    retire = ROOT / RETIRE_REL
    digest = _b64sha("\n".join(listing).encode("utf-8"))
    rb_digest = _b64sha("\n".join(rb_listing).encode("utf-8"))
    assert _module_literal(retire, "MIG_LISTING_DIGEST") == digest, "the listing digest"
    assert _module_literal(retire, "MIG_RB_LISTING_DIGEST") == rb_digest, "the rollback listing digest"


def test_import1_s15_written_index_and_stored_ids():
    raw = _require(UP)
    assert INDEXES[1] in _stmts(raw)
    t = _create_table(raw, "kb_import_records")
    c = _constraint(t, "kb_import_records_ids_only_stored")
    for needle in (
        "coalesce(write_state IN ('written', 'withdrawn', 'replaced'), false) = (product_id IS NOT NULL)",
        "(product_id IS NULL) = (variant_id IS NULL)",
        "(product_id IS NULL) = (offers_written IS NULL)",
        "(product_id IS NULL OR merchant_id IS NOT NULL)",
    ):
        assert needle in c, needle


def test_import1_s16_body_version_compared_as_text():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_bodies")
    c = _constraint(t, "kb_import_bodies_version_in_record")
    want = (
        "( coalesce( jsonb_typeof(record -> 'version') = 'number' AND (record ->> 'version') = "
        "record_version::text, false ) )"
    )
    assert c == want, c
    assert "record jsonb NOT NULL CHECK (jsonb_typeof(record) = 'object')" in t


def test_import1_s17_throttle_spans():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_throttles")
    assert "last_marked_at timestamptz NOT NULL" in t
    assert "CONSTRAINT kb_import_throttles_marks_ordered CHECK (last_marked_at >= marked_at)" in t
    assert (
        "CONSTRAINT kb_import_throttles_one_per_span UNIQUE NULLS NOT DISTINCT "
        "(host, collector_name, run_id, file_sha256, marked_at)"
    ) in t


def test_import1_s18_clear_compares_and_sets():
    raw = _require(UP)
    args, _head, body = _functions(raw)["kb_import_clear_host"]
    types = [a.split()[-1] for a in args.split(",")]
    assert types == ["text", "text", "text", "timestamptz", "integer", "boolean"], types
    body = _compact(body)
    lock, rest = body.split(" FOR UPDATE;", 1)
    lock = lock.rsplit("PERFORM 1", 1)[1]
    update = rest.split("UPDATE public.kb_import_host_closings AS c", 1)[1].split(";", 1)[0]
    subdomains = "(c.host = p_host OR (p_subdomains AND right(c.host, char_length(p_host) + 1) = '.' || p_host))"
    for part in (lock, update):
        assert "c.cleared_at IS NULL AND c.created_at <= p_seen_before" in part
        assert subdomains in part
    raise_ = (
        "IF v_count <> p_expect THEN RAISE EXCEPTION 'kb_import_clear_host: % open closing(s) match, "
        "the ruling names %', v_count, p_expect; END IF;"
    )
    assert raise_ in rest and rest.index(raise_) < rest.index("UPDATE public.kb_import_host_closings")
    assert "SET cleared_at = now(), clear_ruling = p_ruling" in update
    assert body.count(raise_) == 2, "the clear tests the count before and after its update"
    after = rest.split("UPDATE public.kb_import_host_closings AS c", 1)[1].split(";", 1)[1].strip()
    assert after == "GET DIAGNOSTICS v_count = ROW_COUNT; " + raise_ + " RETURN v_count; END", after


def test_import1_s19_closings_open_without_lower_end():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_host_closings")
    assert _column_def(t, "opened_at") == "opened_at timestamptz"
    form = re.search(r"host_form IN \(([^)]*)\)", t)
    by = re.search(r"opened_by IN \(([^)]*)\)", t)
    assert form and by
    assert "stop" in re.findall(r"'(\w+)'", form.group(1))
    words = re.findall(r"'(\w+)'", by.group(1))
    assert "bad_line" in words and "overflow" in words, words


def test_import1_s20_offer_ids_set_once():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_records")
    assert _column_def(t, "offer_stamp") == "offer_stamp timestamptz"
    assert _column_def(t, "offer_id_a") == "offer_id_a uuid"
    assert _column_def(t, "offer_id_b") == "offer_id_b uuid"
    c = _constraint(t, "kb_import_records_offer_ids")
    for needle in (
        "(offer_id_a IS NULL) = (coalesce(offers_written, 0) = 0)",
        "(offer_id_b IS NULL) = (coalesce(offers_written, 0) < 2)",
        "(offer_stamp IS NULL) = (offer_id_a IS NULL)",
        "(offer_id_b IS NULL OR offer_id_b <> offer_id_a)",
    ):
        assert needle in c, needle
    grants = _column_grants(raw)
    lists = _assert_lists(raw)
    for col in OFFER_COLUMNS:
        assert col in grants["INSERT kb_import_records"] and col in lists["INSERT kb_import_records"], col
        assert col not in grants["UPDATE kb_import_records"], col
        assert col not in lists["UPDATE kb_import_records"], col
    for table in TABLES:
        for col in _columns(_create_table(raw, table)):
            assert "digest" not in col, col


def test_import1_s21_bodies_name_qualified_relations():
    raw = _require(UP)
    fns = _functions(raw)
    for name, _sig in FUNCTIONS:
        body = fns[name][2]
        named = _relations_named(body)
        assert named, name
        for rel in named:
            assert rel.startswith(("public.", "pg_catalog.")), (name, rel)
        for rel in re.findall(r"pg_total_relation_size\('([^']*)'\)", body):
            assert rel.startswith("public."), (name, rel)
        assert not re.search(r"\bEXECUTE\b", _strip_comments(body), re.I), name
        assert "format(" not in body.lower(), name
    assert _relations_named("UPDATE kb_x SET a = 1; x FOR UPDATE; ON CONFLICT (k) DO UPDATE SET a = 1") == ["kb_x"]
    assert "position('execute' in lower(p.prosrc)) = 0" in _compact(_dollar_body(raw, "assert"))
    raw_bodies = _raw_bodies(raw)
    assert sorted(raw_bodies) == sorted(fns), sorted(raw_bodies)
    for name, body in raw_bodies.items():
        assert "execute" not in body.lower(), name
        assert BODY_UNQUALIFIED.findall(body) == [], (name, BODY_UNQUALIFIED.findall(body))
    assert BODY_UNQUALIFIED.findall("  -- rows from kb_offers\n") == ["from"]
    assert BODY_UNQUALIFIED.findall("FROM public.x FOR UPDATE; DO UPDATE\n SET a = 1 INTO v_a") == []


def test_import1_s22_takedown_write_states():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_records")
    assert (
        "write_state text CHECK (write_state IS NULL OR write_state IN "
        "('written', 'builder_refused', 'withdrawn', 'replaced'))"
    ) in t
    c = _constraint(t, "kb_import_records_withdrawn_time")
    assert c == "( coalesce(write_state IN ('withdrawn', 'replaced'), false) = (withdrawn_at IS NOT NULL) )", c
    assert INDEXES[3] in _stmts(raw)


def test_import1_s23_takedown_closing():
    raw = _require(UP)
    t = _create_table(raw, "kb_import_host_closings")
    by = re.search(r"opened_by IN \(([^)]*)\)", t)
    assert by and "takedown" in re.findall(r"'(\w+)'", by.group(1))


def test_import1_s24_guard_refuses_row_security_read():
    raw = _require(UP)
    guard = _compact(_dollar_body(raw, "guard"))
    for needle in (
        "r.rolbypassrls",
        "pg_catalog.pg_has_role(current_user, c.relowner, 'USAGE')",
        "NOT c.relforcerowsecurity",
        GUARD_ROW_SECURITY,
    ):
        assert needle in guard, needle
    assert guard.index(GUARD_ROW_SECURITY) < guard.index("WHERE to_regclass(o.obj) IS NOT NULL")
    assert guard.index("'059 guard: public.kb_products or public.kb_offers is missing (045 first)'") < guard.index(
        GUARD_ROW_SECURITY)


# ---------------------------------------------------------------------------
# CONTROL rows: they hold before the unit and after it
# ---------------------------------------------------------------------------


def test_import1_c01_no_code_names_the_staging_objects():
    read, hits = 0, []
    for top in ("app", "scripts"):
        for path in sorted((ROOT / top).rglob("*.py")):
            read += 1
            text = path.read_text(encoding="utf-8", errors="replace")
            if not OBJECT_NAME.search(text):
                continue
            rel = path.relative_to(ROOT).as_posix()
            if rel == C01_ALLOWED_FILE:
                lines = [ln.strip() for ln in text.splitlines() if OBJECT_NAME.search(ln)]
                ok = all(re.fullmatch(r"[A-Z][A-Z0-9_]* = \"kb_import_\w+\"", ln) for ln in lines)
                names = [OBJECT_NAME.search(ln).group(0) for ln in lines]
                if ok and len(names) == len(set(names)) and all(len(OBJECT_NAME.findall(ln)) == 1 for ln in lines):
                    continue
            hits.append(rel)
    assert read > 0, "no .py file read under app/ or scripts/"
    assert hits == [], hits
    tables = _module_literal(ROOT / "app/services/kb_service.py", "KB_TABLES")
    assert not [t for t in tables if OBJECT_NAME.fullmatch(str(t))], tables


def test_import1_c02_no_job_watches_area():
    files = sorted(ROOT.glob("railway*.json"))
    assert files, "no railway*.json"
    hits = []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        for pattern in (data.get("build") or {}).get("watchPatterns") or []:
            for rel in AREA:
                if fnmatch.fnmatch(rel, pattern):
                    hits.append((path.name, pattern, rel))
    assert hits == [], hits
