"""CK0a SAFE GROUND: the frozen rows of migration 056 (RED at main 2eb61658).

The unit adds migrations/056_ck0a_safe_ground.sql (the eight 045 foreign keys
from ON DELETE CASCADE to ON DELETE RESTRICT, NOT VALID then VALIDATE; the
merge-log, product-redirect and before-values tables, service role only), its
rollback migrations/rollback/056_ck0a_safe_ground.sql and the docs folder
docs/investigations/2026-12-08-ck0a/ (the read-only check, the sitting page and
a README). The build applies nothing: the owner applies the file in a sitting.

Nothing here touches a database: every row is a text, AST or git ls-files scan
of repository files. No network, no import of app/ or scripts/. A RED row whose
file is missing fails on an AssertionError from _require (never an import
error). Rows named *_c0N_* are CONTROL rows, green at main (C03 is retired by
the first unit that reads or writes the new tables). The SQL helpers are copied
from tests/test_inc_sec1_app_user_access.py (not imported). Pure ASCII, LF.
"""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from tests import test_migration_043_delete_user_cascade as t043

ROOT = Path(__file__).resolve().parents[1]
MIG = ROOT / "migrations"
RB = MIG / "rollback"
NUM = "056"
NAME = NUM + "_ck0a_safe_ground.sql"
UP = MIG / NAME
DOWN = RB / NAME
DOCS_REL = "docs/investigations/2026-12-08-ck0a"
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
DOWN_REL = "migrations/rollback/" + NAME

#: The build's area (ruling ORCH-SIDEB-F point 5), as repository paths.
AREA = (
    "migrations/" + NAME,
    DOWN_REL,
    CHECK_REL,
    SITTING_REL,
    DOCS_REL + "/README.md",
    DOCS_REL + "/" + RECORD_NAME,
    DOCS_REL + "/" + LOCAL_RUN_NAME,
    "tests/test_ck0a_safe_ground.py",
    "tests/test_s81_s22b_self_critique_retire.py",
)

#: Numbers the unit may not take: reserved by pins (039, 051, 053) or used (054, 055).
TAKEN_OR_RESERVED = ("039", "051", "053", "054", "055")

#: (constraint, child, column, parent, parent column): the eight 045 cascades
#: (045_kb_core.sql lines 152, 170, 171, 204, 205, 230, 254, 304).
FKS = (
    ("kb_variants_product_id_fkey", "kb_variants", "product_id", "kb_products", "id"),
    ("kb_offers_variant_id_fkey", "kb_offers", "variant_id", "kb_variants", "id"),
    ("kb_offers_merchant_id_fkey", "kb_offers", "merchant_id", "kb_merchants", "host"),
    ("kb_images_product_id_fkey", "kb_images", "product_id", "kb_products", "id"),
    ("kb_images_variant_id_fkey", "kb_images", "variant_id", "kb_variants", "id"),
    ("kb_specs_product_id_fkey", "kb_specs", "product_id", "kb_products", "id"),
    ("kb_reviews_product_id_fkey", "kb_reviews", "product_id", "kb_products", "id"),
    ("kb_feedback_product_id_fkey", "kb_feedback", "product_id", "kb_products", "id"),
)

NEW = ("kb_merge_log", "kb_product_redirects", "kb_before_values")

NEW_FKS = (
    "kb_merge_log_winner_fkey", "kb_merge_log_loser_fkey", "kb_merge_log_undoes_fkey",
    "kb_product_redirects_from_fkey", "kb_product_redirects_to_fkey",
    "kb_product_redirects_merge_fkey",
)

GUARD_RELATIONS = (
    "public.kb_merchants", "public.kb_products", "public.kb_variants", "public.kb_offers",
    "public.kb_images", "public.kb_specs", "public.kb_reviews", "public.kb_feedback",
)

#: The compacted CREATE TABLE statements of the spec (frozen).
CREATE_TABLES = {
    "kb_merge_log": (
        "CREATE TABLE IF NOT EXISTS public.kb_merge_log ( "
        "id uuid PRIMARY KEY DEFAULT gen_random_uuid(), "
        "kind text NOT NULL CHECK (kind IN ('merge', 'undo')), "
        "winner_product_id text NOT NULL, "
        "loser_product_id text NOT NULL, "
        "merge_rule text NOT NULL CHECK (merge_rule ~ '^[a-z][a-z0-9_]{0,63}$'), "
        "undoes uuid, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "CONSTRAINT kb_merge_log_winner_fkey FOREIGN KEY (winner_product_id) "
        "REFERENCES public.kb_products (id) ON DELETE RESTRICT, "
        "CONSTRAINT kb_merge_log_loser_fkey FOREIGN KEY (loser_product_id) "
        "REFERENCES public.kb_products (id) ON DELETE RESTRICT, "
        "CONSTRAINT kb_merge_log_undoes_fkey FOREIGN KEY (undoes) "
        "REFERENCES public.kb_merge_log (id) ON DELETE RESTRICT, "
        "CONSTRAINT kb_merge_log_two_products CHECK (winner_product_id <> loser_product_id), "
        "CONSTRAINT kb_merge_log_undo_names_merge CHECK ((kind = 'undo') = (undoes IS NOT NULL)), "
        "CONSTRAINT kb_merge_log_undo_once UNIQUE (undoes), "
        "CONSTRAINT kb_merge_log_id_pair UNIQUE (id, winner_product_id, loser_product_id) )"
    ),
    "kb_product_redirects": (
        "CREATE TABLE IF NOT EXISTS public.kb_product_redirects ( "
        "from_product_id text PRIMARY KEY, "
        "to_product_id text NOT NULL, "
        "merge_id uuid NOT NULL, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "CONSTRAINT kb_product_redirects_from_fkey FOREIGN KEY (from_product_id) "
        "REFERENCES public.kb_products (id) ON DELETE RESTRICT, "
        "CONSTRAINT kb_product_redirects_to_fkey FOREIGN KEY (to_product_id) "
        "REFERENCES public.kb_products (id) ON DELETE RESTRICT, "
        "CONSTRAINT kb_product_redirects_merge_fkey FOREIGN KEY (merge_id, to_product_id, from_product_id) "
        "REFERENCES public.kb_merge_log (id, winner_product_id, loser_product_id) ON DELETE RESTRICT, "
        "CONSTRAINT kb_product_redirects_not_self CHECK (from_product_id <> to_product_id), "
        "CONSTRAINT kb_product_redirects_one_merge UNIQUE (merge_id) )"
    ),
    "kb_before_values": (
        "CREATE TABLE IF NOT EXISTS public.kb_before_values ( "
        "id uuid PRIMARY KEY DEFAULT gen_random_uuid(), "
        "run_label text NOT NULL CHECK (run_label ~ '^[a-z0-9][a-z0-9_.:-]{0,63}$'), "
        "table_name text NOT NULL CHECK (table_name ~ '^kb_[a-z][a-z0-9_]{0,59}$' "
        "AND table_name <> 'kb_feedback'), "
        "row_key text NOT NULL CHECK (char_length(row_key) BETWEEN 1 AND 600), "
        "column_name text NOT NULL CHECK (column_name ~ '^[a-z][a-z0-9_]{0,62}$'), "
        "old_value jsonb NOT NULL, "
        "captured_at timestamptz NOT NULL DEFAULT now(), "
        "CONSTRAINT kb_before_values_one_field UNIQUE (run_label, table_name, row_key, column_name) )"
    ),
}

CREATE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_kb_merge_log_winner ON public.kb_merge_log (winner_product_id)",
    "CREATE INDEX IF NOT EXISTS idx_kb_merge_log_loser ON public.kb_merge_log (loser_product_id)",
    "CREATE INDEX IF NOT EXISTS idx_kb_product_redirects_to ON public.kb_product_redirects (to_product_id)",
)

ALL_PRIVS = "'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'"

#: LF sha256 (hex) of the 045 texts at main (as pinned at tests/test_s81_s16b_kb_brands.py:116-119).
SHA_045 = {
    "migrations/045_kb_core.sql": "ba853c75a98953e5ca40ba06ffd92fe3acf4a7f6ceb9c19ea5ffd7339f867075",
    "migrations/rollback/045_kb_core.sql": "4a7fcbabc946e5dfbea8e2180dfe8e7ceaa91a8afc439f803dac050eae9043ba",
}

#: Tables whose rows are tied to a person, an account or a device: count and digest only,
#: never exported (relay ruling of 20:46Z, way 1).
PERSON_TIED = ("kb_feedback",)


# ---------------------------------------------------------------------------
# helpers (copied from tests/test_inc_sec1_app_user_access.py:364-466)
# ---------------------------------------------------------------------------


def _require(path: Path) -> str:
    assert path.exists(), "missing %s" % path.relative_to(ROOT).as_posix()
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _strip_literals(sql: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def _code(sql: str) -> str:
    """SQL outside every dollar-quoted body and comment."""
    no_comments = _strip_comments(sql)
    return re.sub(r"\$(\w*)\$.*?\$\1\$", "$$", no_comments, flags=re.DOTALL)


def _stmts(sql: str) -> list:
    return [_compact(s) for s in _code(sql).split(";") if s.strip()]


def _dollar_body(sql: str, tag: str) -> str:
    m = re.search(r"\$%s\$(.*?)\$%s\$" % (tag, tag), _strip_comments(sql), re.DOTALL)
    assert m, "no $%s$ block" % tag
    return m.group(1)


def _exec_strings(sql: str) -> list:
    """The SQL text of every EXECUTE '<literal>' (comments stripped, quotes undoubled)."""
    return [
        _compact(m.replace("''", "'"))
        for m in re.findall(r"EXECUTE\s+'((?:[^']|'')*)'", _strip_comments(sql))
    ]


def _all_stmts(sql: str) -> list:
    return _stmts(sql) + _exec_strings(sql)


def _grants(sql: str) -> list:
    out = []
    for s in _all_stmts(sql):
        m = re.match(r"GRANT (.+?) ON (.+) TO (.+)$", s)
        if m:
            privs = {p.strip() for p in m.group(1).split(",")}
            out.append((privs, m.group(2).strip(), m.group(3).strip()))
    return out


def _tables_without_rls(sql: str) -> list:
    """P10 detector: tables CREATEd in the SQL without an ENABLE ROW LEVEL SECURITY."""
    code = _code(sql)
    created = re.findall(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?((?:\w+\.)?\w+)",
        code,
        re.IGNORECASE,
    )
    missing = []
    for name in created:
        bare = name.split(".")[-1]
        pat = (
            r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:\w+\.)?%s\s+"
            r"ENABLE\s+ROW\s+LEVEL\s+SECURITY" % re.escape(bare)
        )
        if not re.search(pat, code, re.IGNORECASE):
            missing.append(name)
    return missing


def _in_order(stmts: list, wanted: list) -> None:
    pos = []
    for w in wanted:
        assert w in stmts, "missing statement: %s" % w
        pos.append(stmts.index(w))
    assert pos == sorted(pos), "out of order: %r" % wanted


def _header(raw: str) -> str:
    return raw.split("BEGIN;", 1)[0]


def _ascii(path: Path) -> str:
    data = path.read_bytes()
    assert all(b < 128 for b in data), "non-ASCII byte in %s" % path.name
    return data.decode("ascii")


def _swap(fk: tuple, rule: str, if_exists: bool) -> list:
    name, child, col, parent, pcol = fk
    drop = "ALTER TABLE public.%s DROP CONSTRAINT %s%s" % (child, "IF EXISTS " if if_exists else "", name)
    return [
        drop,
        "ALTER TABLE public.%s ADD CONSTRAINT %s FOREIGN KEY (%s) REFERENCES public.%s (%s) "
        "ON DELETE %s NOT VALID" % (child, name, col, parent, pcol, rule),
        "ALTER TABLE public.%s VALIDATE CONSTRAINT %s" % (child, name),
    ]


#: The exact ALTER TABLE statements the up file may hold, in order: 24 swaps, 3 RLS lines.
UP_ALTERS = [s for fk in FKS for s in _swap(fk, "RESTRICT", False)] + [
    "ALTER TABLE public.%s ENABLE ROW LEVEL SECURITY" % t for t in NEW
]


# ---------------------------------------------------------------------------
# RED rows: the up file
# ---------------------------------------------------------------------------


def test_ck0a_r01_files_exist_once_and_number_ruled():
    for path in (UP, DOWN, CHECK):
        _require(path)
    assert sorted(p.name for p in MIG.glob(NUM + "_*.sql")) == [NAME]
    assert sorted(p.name for p in RB.glob(NUM + "_*.sql")) == [NAME]
    assert re.fullmatch(r"[0-9]{3}", NUM) and NUM not in TAKEN_OR_RESERVED


@pytest.mark.parametrize("path", [UP, DOWN], ids=["up", "down"])
def test_ck0a_r02_one_transaction(path):
    raw = _require(path)
    st = _stmts(raw)
    assert st[0] == "BEGIN", st[:1]
    assert st[1] == "SET LOCAL lock_timeout = '5s'", st[1:2]
    assert st[-1] == "COMMIT", st[-1:]
    code = _code(raw)
    assert code.count("BEGIN;") == 1 and code.count("COMMIT;") == 1


@pytest.mark.parametrize("path", [UP, DOWN, CHECK], ids=["up", "down", "check"])
def test_ck0a_r03_paste_safe_bytes(path):
    _require(path)
    text = _ascii(path)
    assert "\r" not in text and "\t" not in text, "CR or tab"
    assert text.endswith("\n") and not text.endswith("\n\n"), "not exactly one final newline"
    assert not [ln for ln in text.split("\n") if ln.endswith(" ")], "trailing space"
    assert not re.search(r"\d{8}", text), "an 8-digit run"
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text), "an id-shaped literal"
    assert "@" not in text and "://" not in text, "an address"


def test_ck0a_r04_guard_first():
    raw = _require(UP)
    s = _strip_comments(raw)
    assert "$guard$" in s, "no $guard$ block"
    g = s.index("$guard$")
    assert g < s.index("ALTER TABLE") and g < s.index("CREATE TABLE")
    body = _dollar_body(raw, "guard")
    for fk in FKS:
        assert fk[0] in body, fk[0]
    for rel in GUARD_RELATIONS:
        assert rel in body, rel
    for name in NEW_FKS:
        assert name in body, name
    for needle in ("confdeltype IN ('c', 'r')", "confupdtype = 'a'", "NOT c.condeferrable",
                   "server_version_num", "half state"):
        assert needle in body, needle
    assert "comparisons" not in raw, "the riders are cut (ruling ORCH-SIDEB-F point 3)"


def test_ck0a_r05_eight_restrict_swaps():
    raw = _require(UP)
    st = _stmts(raw)
    for fk in FKS:
        _in_order(st, _swap(fk, "RESTRICT", False))
    assert "ON DELETE CASCADE" not in _code(raw).upper()


def test_ck0a_r06_three_tables_exact():
    raw = _require(UP)
    st = _stmts(raw)
    for table in NEW:
        assert CREATE_TABLES[table] in st, table
    for idx in CREATE_INDEXES:
        assert idx in st, idx
    assert st.index(CREATE_TABLES["kb_merge_log"]) < st.index(CREATE_TABLES["kb_product_redirects"])
    created = [s for s in st if s.startswith("CREATE TABLE")]
    assert len(created) == 3, created


def test_ck0a_r07_service_role_only():
    raw = _require(UP)
    st = _stmts(raw)
    for table in NEW:
        assert "ALTER TABLE public.%s ENABLE ROW LEVEL SECURITY" % table in st, table
        assert "REVOKE ALL ON TABLE public.%s FROM PUBLIC, anon, authenticated, service_role" % table in st
    assert _grants(raw) == [
        ({"SELECT", "INSERT"}, "TABLE public.kb_merge_log", "service_role"),
        ({"SELECT", "INSERT", "UPDATE", "DELETE"}, "TABLE public.kb_product_redirects", "service_role"),
        ({"SELECT", "INSERT"}, "TABLE public.kb_before_values", "service_role"),
    ]
    assert not [s for s in st if s.upper().startswith("CREATE POLICY")]
    assert _tables_without_rls(raw) == []


def test_ck0a_r08_exact_statements_no_rider_no_row_written():
    """The up file holds exactly the 24 swaps and 3 RLS lines as ALTER TABLE statements,
    no ADD COLUMN anywhere (the riders are cut, ruling ORCH-SIDEB-F point 3), no row
    statement, DROP only inside the eight swaps and REVOKE only on the three new tables."""
    raw = _require(UP)
    st = _stmts(raw)
    alters = [s for s in st if s.upper().startswith("ALTER")]
    assert alters == UP_ALTERS, alters
    assert not re.search(r"\bADD\s+COLUMN\b", _code(raw), re.I), "an added column"
    assert not re.search(r"\bADD\s+COLUMN\b", _strip_comments(raw), re.I), "an added column in a block"
    bad = [s for s in st if re.match(r"(INSERT|UPDATE|DELETE|TRUNCATE|COPY|DROP)\b", s, re.I)]
    assert bad == [], bad
    drops = [s for s in st if " DROP " in s.upper()]
    assert drops == ["ALTER TABLE public.%s DROP CONSTRAINT %s" % (fk[1], fk[0]) for fk in FKS], drops
    revokes = [s for s in st if s.upper().startswith("REVOKE")]
    assert revokes == [
        "REVOKE ALL ON TABLE public.%s FROM PUBLIC, anon, authenticated, service_role" % t for t in NEW
    ], revokes


def test_ck0a_r09_assert_last():
    raw = _require(UP)
    s = _strip_comments(raw)
    assert "$assert$" in s, "no $assert$ block"
    last = s.rindex("$assert$")
    assert last > s.rindex("ALTER TABLE") and last > s.rindex("COMMENT ON TABLE")
    assert _compact(s.rsplit("$assert$", 1)[1]) == "; COMMIT;"
    body = _dollar_body(raw, "assert")
    for needle in ("<> 14", "confdeltype <> 'r'", "NOT c.convalidated", "relrowsecurity",
                   "pg_policies", "has_table_privilege", ALL_PRIVS):
        assert needle in body, needle


def test_ck0a_r10_header_states_apply_and_paths():
    head = _header(_require(UP))
    for needle in (CHECK_REL, SITTING_REL, DOWN_REL, "MERGING THIS CHANGES NOTHING IN PRODUCTION",
                   "own browser sign-in", "sha256", "whole text", "03:30", "06:15"):
        assert needle in head, needle


# ---------------------------------------------------------------------------
# RED rows: the rollback, the check, the docs folder
# ---------------------------------------------------------------------------


def test_ck0a_r11_rollback_refuses_then_restores():
    raw = _require(DOWN)
    sd = _strip_comments(raw)
    assert "$refuse$" in sd, "no $refuse$ block"
    r = sd.index("$refuse$")
    assert r < sd.index("DROP ") and r < sd.index("ALTER TABLE")
    ex = _exec_strings(raw)
    for table in NEW:
        assert "SELECT EXISTS (SELECT 1 FROM public.%s)" % table in ex, table
    st = _stmts(raw)
    for fk in FKS:
        _in_order(st, _swap(fk, "CASCADE", True))
    _in_order(st, ["DROP TABLE IF EXISTS public.%s" % t for t in
                   ("kb_product_redirects", "kb_before_values", "kb_merge_log")])
    alters = [s for s in st if s.upper().startswith("ALTER")]
    assert alters == [s for fk in FKS for s in _swap(fk, "CASCADE", True)], alters
    body = _dollar_body(raw, "assert")
    assert "n_all <> 8" in body and "n_cascade <> 8" in body and "confdeltype = 'c'" in body
    head = _header(raw)
    for needle in ("DESTRUCTIVE", "REFUSES", "ruled rollback", CHECK_REL):
        assert needle in head, needle
    assert not [s for s in st if re.match(r"(INSERT|UPDATE|DELETE|TRUNCATE)\b", s, re.I)]
    assert "comparisons" not in raw and "COLUMN" not in _code(raw).upper()


def test_ck0a_r12_check_read_only_one_statement():
    raw = _require(CHECK)
    bare = _strip_literals(_strip_comments(raw))
    stmts = [s.strip() for s in bare.split(";") if s.strip()]
    assert len(stmts) == 1, len(stmts)
    assert stmts[0].upper().startswith(("SELECT", "WITH"))
    for word in ("INSERT", "UPDATE", "DELETE", "ALTER", "CREATE", "DROP", "GRANT", "REVOKE",
                 "TRUNCATE", "COPY"):
        assert not re.search(r"\b%s\b" % word, bare, re.I), word
    nc = _strip_comments(raw)
    assert not re.search(r"\bADD\s+COLUMN\b|category_used|doubt", nc, re.I), "a rider line"
    head = raw.split("WITH", 1)[0]
    for n in range(1, 8):
        assert "'K0%d " % n in nc, "K0%d label" % n
        assert "K0%d " % n in head, "K0%d in the header" % n
    assert "FROM public.comparisons" not in nc
    assert "con.confupdtype" in nc and "con.condeferrable" in nc
    # The 055 pattern (APPLY_055_CHECK.sql:109-112): both app roles refused on the new tables.
    assert "has_table_privilege('anon', kr.oid, %s)" % ALL_PRIVS in nc
    assert "has_table_privilege('authenticated', kr.oid, %s)" % ALL_PRIVS in nc


#: Catalog columns of type "char". Since PostgreSQL 15 "char" has a type category of its
#: own, so a text literal joined to one by || no longer resolves: ERROR 42725, operator is
#: not unique: unknown || "char" (the relay's run of the check on production, 8 Dec).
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

#: The column carries its own cast: optional closing brackets, then ::text (any case).
_CAST_AFTER = re.compile(r"\s*(?:\)\s*)*::\s*text\b", re.I)
#: Joined on the right: closing brackets, or the rest of a coalesce(/nullif( call, then ||.
_JOIN_AFTER = re.compile(r"\s*(?:\)\s*)*(?:,[^()]*\)\s*(?:\)\s*)*)?\|\|")
#: Joined on the left: || then only opening brackets or coalesce(/nullif( wrappers.
_JOIN_BEFORE = re.compile(r"\|\|\s*(?:\(\s*|(?:coalesce|nullif)\s*\(\s*)*$", re.I)


def _char_concat_faults(sql: str) -> list:
    """Every "char" catalog column that stands next to || without its own ::text cast.

    The code is read with comments stripped; string literals are blanked in the code and
    their own text (the SQL inside query_to_xml and EXECUTE strings) is read as well.
    Whitespace and line breaks between the column and the operator are allowed."""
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


def test_ck0a_r14_char_catalog_columns_cast_before_concat():
    """Fault 1 of the relay's ruling of 8 Dec: K01 joined con.confdeltype and con.confupdtype
    to text literals with || and failed on the production server before a row printed.
    RED on the committed check file (those two operands); the mutation that turns it red
    again: drop the ::text from either K01 operand, or join any column of the list (for
    example c.relkind or con.contype) to a literal or a text value by || without ::text."""
    faults = {}
    for path in (UP, DOWN, CHECK):
        found = _char_concat_faults(_require(path))
        if found:
            faults[path.name] = found
    assert faults == {}, faults
    # The detector itself: it must see the committed form and pass the fixed one.
    assert _char_concat_faults("SELECT 'a=' || con.confdeltype || ' b=' || con.confupdtype") == [
        "con.confdeltype", "con.confupdtype"]
    assert _char_concat_faults("SELECT 'a=' || con.confdeltype::text || ' b=' || con.confupdtype::text") == []
    assert _char_concat_faults("SELECT c.relkind\n  || 'x'") == ["c.relkind"]
    assert _char_concat_faults("SELECT 'd=' || (con.confdeltype)") == ["con.confdeltype"]
    assert _char_concat_faults("SELECT 'd=' || coalesce(con.confdeltype, 'x')") == ["con.confdeltype"]
    assert _char_concat_faults("SELECT nullif(con.contype, 'f') || 'x'") == ["con.contype"]
    assert _char_concat_faults("SELECT con.confdeltype::TEXT || (con.confupdtype)::text") == []
    assert _char_concat_faults("SELECT 'd=' || coalesce(con.confdeltype::text, 'x')") == []


def test_ck0a_r13_docs_folder_public_safe():
    for path in (CHECK, SITTING, README, LOCAL_RUN):
        _require(path)
    names = {p.name for p in DOCS.iterdir()}
    # The dated apply record joins the folder after the sitting (ruling ORCH-SIDEB-F point 4);
    # the record of the local run (relay's ruling of 8 Dec, point 2) is there from round 2 on.
    assert {CHECK_NAME, SITTING_NAME, "README.md", LOCAL_RUN_NAME} <= names, sorted(names)
    assert names <= {CHECK_NAME, SITTING_NAME, "README.md", LOCAL_RUN_NAME, RECORD_NAME}, sorted(names)
    for path in sorted(DOCS.iterdir()):
        text = _ascii(path)
        assert "@" not in text and "://" not in text, path.name
        assert not re.search(r"\b[a-z0-9]{20}\.[a-z]+\.co\b|pooler|\.co\b", text, re.I), path.name
        assert not re.search(r"local_[0-9a-f]{6}", text), path.name
        assert not re.search(r"\bS[0-9]{2,3}(-[0-9A-Za-z]+)?\b", text), path.name
        assert not re.search(r"\blane\b|\bside [AB]\b|\bbridge\b|\bsession\b", text, re.I), path.name
        assert not re.search(r"[0-9a-f]{16,}", text, re.I), path.name
        assert not re.search(r"\d{8}", text), path.name
    sitting = SITTING.read_text(encoding="utf-8")
    for needle in ("UNVERIFIED (from memory)", "SOURCED", "Free", "Pro",
                   "thirty days after", "never longer than a year"):
        assert needle in sitting, needle
    assert "pending" not in sitting.lower(), "the snapshot rule is ruled (relay reply of 20:46Z)"
    for table in PERSON_TIED:
        assert re.search(r"%s[^\n]*(count and digest only|no rows exported)" % table, sitting), table
    for n in range(1, 11):
        assert re.search(r"^%d\. " % n, sitting, re.M), "step %d" % n
    readme = README.read_text(encoding="utf-8")
    for name in ("migrations/" + NAME, DOWN_REL, CHECK_NAME, SITTING_NAME, LOCAL_RUN_NAME):
        assert name in readme, name


#: The owner's five steps of the sitting (relay's ruling of 8 Dec, point 3), in order.
OWNER_STEPS = (
    "OWNER STEP 1: sign in",
    "OWNER STEP 2: paste the up file",
    "OWNER STEP 3: send the editor text",
    "OWNER STEP 4: Run once",
    "OWNER STEP 5: send what the editor answered",
)


def test_ck0a_r15_sitting_relay_takes_snapshot_owner_five_steps():
    """The relay takes the snapshot and runs the check with its own read-only tool; the
    owner's steps are only the five of the ruling; his own export and check runs stay as a
    marked fallback; kb_feedback is count and digest only; no count and no digest on the page."""
    sitting = _require(SITTING)
    flat = _compact(sitting)
    pos = []
    for step in OWNER_STEPS:
        assert step in flat, step
        pos.append(flat.index(step))
    assert pos == sorted(pos), "owner steps out of order"
    assert len(re.findall(r"OWNER STEP \d:", flat)) == len(OWNER_STEPS), "an owner step beyond the five"
    assert set(re.findall(r"OWNER STEP (\d)", flat)) == {"1", "2", "3", "4", "5"}, "an owner step beyond the five"
    for needle in ("THE RELAY takes the snapshot", "the relay's read-only tool",
                   "computing K05 again from the file", "one file of JSON lines per table",
                   "before the snapshot", "after the snapshot", "after the apply",
                   "SOURCED: the relay's ruling of 8 Dec"):
        assert needle in flat, needle
    # Round 2: the export statement in the database's own order, one owner step 4
    # for every Run, the lock sentence, nothing about backups of production.
    export = "SELECT to_jsonb(t)::text AS j FROM public.<table> AS t ORDER BY 1"
    for needle in (export, "never sorted again outside the database", "never a sixth step",
                   "the 5 second lock timeout bounds only the up file's own wait for its locks"):
        assert needle in flat, needle
    assert "ORDER BY id" not in sitting, "three of the ten tables have no id column"
    assert "no backups" not in sitting.lower()
    assert re.search(r"^## FALLBACK", sitting, re.M), "no marked fallback section"
    fallback = sitting.split("## FALLBACK", 1)[1]
    for needle in ("export", "check", "CSV", export):
        assert needle in _compact(fallback), needle
    for table in PERSON_TIED:
        assert re.search(r"%s[^\n]*count and digest only" % table, sitting), table
    # No count and no digest: no 32-hex or 64-hex run, no number of four or more digits
    # other than the version floor and the year of the dated ledger.
    assert not re.search(r"[0-9a-f]{32}", sitting, re.I)
    assert set(re.findall(r"\b\d{4,}\b", sitting)) <= {"150000", "2026"}, re.findall(r"\b\d{4,}\b", sitting)
    assert not re.search(r"\b(count|rows|md5|sha256)\s*[=:]\s*\d", sitting, re.I)


def test_ck0a_r16_local_run_record():
    """The record of the real run on a throwaway local server (relay's ruling of 8 Dec,
    point 2): versions, invented rows, what was not run, the refusals with their SQLSTATE."""
    text = _require(LOCAL_RUN)
    flat = _compact(text)
    for needle in ("18.1", "17.6", "invented", "NOT run", "045", "rollback", "service_role",
                   "anon", "authenticated", "23001", "23503", "42501", "throwaway"):
        assert needle in flat, needle
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text), "an id-shaped literal"
    # The RESTRICT code differs between 18 (23001) and 17 (23503): one bullet of the last
    # section says both (found by the reads of round 2).
    last = text.rsplit("\n## ", 1)[1]
    bullets = [_compact(b) for b in last.split("\n- ")[1:]]
    assert [b for b in bullets if "23001" in b and "23503" in b], "no bullet names both codes"
    for needle in ("M1", "M2", "default privileges", "056 guard: missing relation(s)",
                   "half state", "does not know", "not as 045 left them"):
        assert needle in flat, needle


# ---------------------------------------------------------------------------
# CONTROL rows (green at main and after the build)
# ---------------------------------------------------------------------------


def test_ck0a_c01_045_unedited():
    for rel, want in SHA_045.items():
        data = (ROOT / rel).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(data).hexdigest() == want, rel


def _module_literal(path: Path, name: str):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return ast.literal_eval(node.value)
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("%s not found in %s" % (name, path))


def test_ck0a_c02_app_census_holds_no_new_table():
    """Only what CK0a owns: the new tables are not in the app's kb census (a later unit
    that reads them adds them there with its own E-row)."""
    path = ROOT / "app" / "services" / "kb_service.py"
    assert not set(NEW) & set(_module_literal(path, "KB_TABLES"))
    assert not set(NEW) & set(_module_literal(path, "KB_COLUMNS"))


def _py_files():
    for top in ("app", "scripts"):
        yield from sorted((ROOT / top).rglob("*.py"))


#: CK1 (the baseline checks, log only) is the first reader: it reads the redirect table
#: once, through the one constant line below; nothing else in app/ or scripts/ names any
#: of the three tables.
C03_ALLOWED = {("scripts/kb_baseline.py", "kb_product_redirects"):
               'KB_PRODUCT_REDIRECTS_TABLE = "kb_product_redirects"'}


def test_ck0a_c03_dark_nothing_reads_them():
    """Dark launch, with CK1 as the first reader: no file under app/ or scripts/ names
    kb_merge_log or kb_before_values, and kb_product_redirects stands only in
    scripts/kb_baseline.py, exactly once, on the line that assigns its one constant."""
    hits, seen = [], set()
    for path in _py_files():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for table in NEW:
            if table not in text:
                continue
            line = C03_ALLOWED.get((rel, table))
            if line is not None:
                assert text.count(table) == 1, (rel, table, text.count(table))
                assert [ln.strip() for ln in text.splitlines() if table in ln] == [line], (rel, table)
                seen.add((rel, table))
                continue
            hits.append((rel, table))
    assert hits == [], hits
    stale = [key for key in C03_ALLOWED if (ROOT / key[0]).is_file() and key not in seen]
    assert stale == [], stale


_SNAPSHOT_FILE = re.compile(r"(^|/)kb_[a-z_]+[^/]*\.(csv|tsv|dump|sql\.gz|gz|zip)$|kb_snapshot", re.I)


def test_ck0a_c04_no_snapshot_tracked():
    listed = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if listed.returncode != 0:
        pytest.skip("git not available")
    assert not [p for p in listed.stdout.splitlines() if _SNAPSHOT_FILE.search(p)]


def test_ck0a_c05_043_fence_green():
    files = t043.real_forward_files()
    report = t043.fence_report(files)
    assert t043._all_gaps(report) == set(), "043 fence gaps: %r" % t043._all_gaps(report)
    users_tables = t043.fence_user_tables(files)
    assert set(users_tables) == set(t043.KNOWN_USER_TABLES), sorted(users_tables)
    assert not [t for t in users_tables if t.startswith("kb_")]


def test_ck0a_c06_no_job_watches_the_files():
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


#: Delete shapes on the three parent tables (ruling ORCH-SIDEB-F point 2).
_PARENT_NAMES = r"(kb_products|kb_variants|kb_merchants|KB_PRODUCTS_TABLE|KB_VARIANTS_TABLE|KB_MERCHANTS_TABLE)"
_DELETE_SHAPES = (
    re.compile(r"(?:table|from_)\(\s*[\"']?(?:\w+\.)?" + _PARENT_NAMES + r"[\"']?\s*\)\s*\.\s*delete\s*\(", re.S),
    re.compile(r"DELETE\s+FROM\s+(?:public\.)?(kb_products|kb_variants|kb_merchants)\b", re.I),
    re.compile(r"TRUNCATE\s+(?:TABLE\s+)?(?:public\.)?(kb_products|kb_variants|kb_merchants)\b", re.I),
)
#: Database functions that delete, each known to delete only child rows: the account hook
#: (kb_feedback, 048_compare_runs.sql:222), the two judge prunes and the offers prune (045).
_KNOWN_DELETING_RPCS = {"delete_user_cascade", "kb_prune_feedback", "compare_runs_prune", "kb_prune_offers"}


def test_ck0a_c07_no_code_deletes_a_parent_kb_row():
    hits = []
    rpcs = set()
    for path in _py_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for rx in _DELETE_SHAPES:
            for m in rx.finditer(text):
                hits.append((path.relative_to(ROOT).as_posix(), m.group(0)[:80]))
        rpcs.update(re.findall(r"\.rpc\(\s*[\"'](\w+)[\"']", text))
        rpcs.update(re.findall(r"\b\w*_RPC\s*=\s*[\"'](\w+)[\"']", text))
    assert hits == [], hits
    unknown = [r for r in rpcs if re.search(r"delete|prune|purge|truncate", r, re.I)
               and r not in _KNOWN_DELETING_RPCS]
    assert unknown == [], sorted(rpcs)
