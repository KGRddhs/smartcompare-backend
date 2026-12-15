"""CK2b-P2 step P2-3: the frozen rows of migration 058, the store key table (RED at main c044f754).

The step adds migrations/058_ck2b_store_key.sql (the table public.kb_product_keys: one row
per product id and key version, no foreign key, row level security on with no policy,
service role only; its assert refuses to commit when anon or authenticated holds a
privilege on it), its rollback migrations/rollback/058_ck2b_store_key.sql and the docs
folder docs/investigations/2026-12-15-ck2b-p2/ (the read-only check, the sitting page, a
README and the local-run page). The build applies nothing: the owner applies the file in
a sitting, after migration 056's.

Nothing here touches a database: every row is a text or AST scan of repository files.
No network, no import of app/ or scripts/. A RED row whose file is missing fails on an
AssertionError from _require or _repo_bytes (never an import error). Rows named *_c0N_* are CONTROL rows;
c02 was re-pinned by step P2-4 (its E-row): the key backfill names the table once. The SQL helpers are
copied from tests/test_ck0a_safe_ground.py (not imported). Pure ASCII, LF.
"""

from __future__ import annotations

import ast
import fnmatch
import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIG = ROOT / "migrations"
RB = MIG / "rollback"
NUM = "058"
NAME = NUM + "_ck2b_store_key.sql"
UP = MIG / NAME
DOWN = RB / NAME
DOCS_REL = "docs/investigations/2026-12-15-ck2b-p2"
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
TABLE = "public.kb_product_keys"
PARSER_REL = "app/services/kb_parse.py"
DRY_REL = "scripts/kb_parse_dry_run.py"

#: The step's area (the relay's ruling ORCH-CK2B-E), as repository paths.
AREA = (
    UP_REL,
    DOWN_REL,
    CHECK_REL,
    SITTING_REL,
    DOCS_REL + "/README.md",
    DOCS_REL + "/" + RECORD_NAME,
    DOCS_REL + "/" + LOCAL_RUN_NAME,
    "tests/test_ck2b_p2_store.py",
    "tests/test_s81_s22b_self_critique_retire.py",
)

#: Numbers the step may not take: reserved by pins (039, 051, 053) or used (054 to 057).
TAKEN_OR_RESERVED = ("039", "051", "053", "054", "055", "056", "057")

#: The CREATE TABLE statement of the up file, compacted (one space between tokens, no ";").
CREATE_TABLE = (
    "CREATE TABLE IF NOT EXISTS public.kb_product_keys ( "
    "product_id text NOT NULL CHECK ( "
    "char_length(product_id) BETWEEN 14 AND 512 AND left(product_id, 11) = 'fragrances|' ), "
    "key_version text NOT NULL CHECK (key_version ~ '^k[0-9]{1,3}$'), "
    "outcome text NOT NULL CHECK (outcome IN ( "
    "'keyed', 'copy_waits', 'too_long', 'not_text', 'placeholder', 'non_latin_title', "
    "'no_house', 'no_core', 'fault' )), "
    "store_key text CHECK ( "
    "store_key IS NULL OR (char_length(store_key) BETWEEN 14 AND 512 "
    "AND left(store_key, 11) = 'fragrances|') ), "
    "key_prefix text CHECK ( "
    "key_prefix IS NULL OR (char_length(key_prefix) BETWEEN 14 AND 512 "
    "AND left(key_prefix, 11) = 'fragrances|') ), "
    "created_at timestamptz NOT NULL DEFAULT now(), "
    "updated_at timestamptz NOT NULL DEFAULT now(), "
    "CONSTRAINT kb_product_keys_pkey PRIMARY KEY (product_id, key_version), "
    "CONSTRAINT kb_product_keys_keyed CHECK ((outcome = 'keyed') = (store_key IS NOT NULL)), "
    "CONSTRAINT kb_product_keys_prefix_only_keyed CHECK ((outcome = 'keyed') = (key_prefix IS NOT NULL)), "
    "CONSTRAINT kb_product_keys_prefix_of_key CHECK ( "
    "store_key IS NULL OR ( "
    "key_prefix IS NOT NULL AND left(store_key, char_length(key_prefix) + 1) = key_prefix || '|' "
    ") ) )"
)

CREATE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_kb_product_keys_store_key ON public.kb_product_keys "
    "(key_version, store_key) WHERE store_key IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_kb_product_keys_prefix ON public.kb_product_keys "
    "(key_version, key_prefix) WHERE key_prefix IS NOT NULL",
)

TRIGGER = (
    "CREATE OR REPLACE TRIGGER kb_product_keys_set_updated_at BEFORE UPDATE ON public.kb_product_keys "
    "FOR EACH ROW EXECUTE FUNCTION public.kb_set_updated_at()"
)

RLS = "ALTER TABLE public.kb_product_keys ENABLE ROW LEVEL SECURITY"
REVOKE = "REVOKE ALL ON TABLE public.kb_product_keys FROM PUBLIC, anon, authenticated, service_role"
GRANT = "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.kb_product_keys TO service_role"

#: The relay's answer 3 (fault F1): the six lines the assert gains, compacted. They stand
#: directly after the foreign key test's END IF; and directly before the block's END.
ASSERT_ROLES = (
    "IF EXISTS ( SELECT 1 FROM unnest(ARRAY['anon', 'authenticated']) AS r (rol) "
    "WHERE has_table_privilege(r.rol, 'public.kb_product_keys', "
    "'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER') ) THEN "
    "RAISE EXCEPTION '058 assert: an app role holds a privilege on kb_product_keys'; END IF;"
)

#: Statement prefixes of the up file, in order (the first and the last compared whole).
UP_KINDS = (
    "BEGIN",
    "SET LOCAL lock_timeout = '5s'",
    "DO $$",
    "CREATE TABLE",
    "CREATE INDEX",
    "CREATE INDEX",
    "CREATE OR REPLACE TRIGGER",
    "ALTER TABLE",
    "REVOKE",
    "GRANT",
    "COMMENT ON TABLE",
    "DO $$",
    "COMMIT",
)

#: The named constraints of the CREATE TABLE.
NAMED = (
    "kb_product_keys_pkey",
    "kb_product_keys_keyed",
    "kb_product_keys_prefix_only_keyed",
    "kb_product_keys_prefix_of_key",
)

#: The generated names of the five column checks (the form LOCAL_RUN_056.md records).
COLUMN_CHECKS = (
    "kb_product_keys_product_id_check",
    "kb_product_keys_key_version_check",
    "kb_product_keys_outcome_check",
    "kb_product_keys_store_key_check",
    "kb_product_keys_key_prefix_check",
)

#: (ID, constraint or SQLSTATE) of every row the local-run page must see refused.
REFUSED = (
    ("R01", "kb_product_keys_pkey"),
    ("R02", "kb_product_keys_product_id_check"),
    ("R02b", "kb_product_keys_product_id_check"),
    ("R03", "kb_product_keys_key_version_check"),
    ("R03b", "kb_product_keys_key_version_check"),
    ("R04", "kb_product_keys_outcome_check"),
    ("R05", "kb_product_keys_store_key_check"),
    ("R06", "kb_product_keys_key_prefix_check"),
    ("R07", "kb_product_keys_keyed"),
    ("R08", "kb_product_keys_prefix_only_keyed"),
    ("R09", "kb_product_keys_prefix_of_key"),
    ("R09b", "kb_product_keys_prefix_of_key"),
    ("R10", "23502"),
)

#: The three partition outcomes of the dry run's count, before the parser's reasons.
PARTITION = ("keyed", "copy_waits", "too_long")


# ---------------------------------------------------------------------------
# helpers (copied from tests/test_ck0a_safe_ground.py:170-254, :465-504, :641-648)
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


#: Catalog columns of type "char". Since PostgreSQL 15 "char" has a type category of its
#: own, so a text literal joined to one by || no longer resolves: ERROR 42725, operator is
#: not unique: unknown || "char" (the relay's run of the 056 check on production, 8 Dec).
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


def _module_literal(path: Path, name: str):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return ast.literal_eval(node.value)
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("%s not found in %s" % (name, path))


def _outcomes(raw: str) -> tuple:
    """The quoted words of the outcome column's IN list."""
    m = re.search(r"outcome IN \((.*?)\)\)", _code(raw), re.S)
    assert m, "no outcome list"
    return tuple(re.findall(r"'([a-z_]+)'", m.group(1)))


def _key_version_pattern(raw: str) -> str:
    m = re.search(r"key_version ~ '([^']+)'", _code(raw))
    assert m, "no key_version pattern"
    return m.group(1)


def _create_table(raw: str) -> str:
    found = [x for x in _stmts(raw) if x.startswith("CREATE TABLE")]
    assert len(found) == 1, found
    return found[0]


# ---------------------------------------------------------------------------
# RED rows: the two SQL files
# ---------------------------------------------------------------------------


def test_ck2b_p2_s01_files_once_number_ruled():
    for path in (UP, DOWN, CHECK, SITTING, README, LOCAL_RUN):
        _require(path)
    assert sorted(p.name for p in MIG.glob(NUM + "_*.sql")) == [NAME]
    assert sorted(p.name for p in RB.glob(NUM + "_*.sql")) == [NAME]
    assert re.fullmatch(r"[0-9]{3}", NUM) and NUM not in TAKEN_OR_RESERVED


@pytest.mark.parametrize("path", [UP, DOWN], ids=["up", "down"])
def test_ck2b_p2_s02_one_transaction(path):
    raw = _require(path)
    st = _stmts(raw)
    if path == UP:
        assert len(st) == len(UP_KINDS), st
        assert st[0] == "BEGIN", st[:1]
        assert st[-1] == "COMMIT", st[-1:]
        for i, kind in enumerate(UP_KINDS):
            assert st[i].startswith(kind), (i, kind, st[i][:60])
    else:
        assert st == ["BEGIN", "DROP TABLE IF EXISTS public.kb_product_keys", "COMMIT"], st
    code = _code(raw)
    assert code.count("BEGIN;") == 1 and code.count("COMMIT;") == 1, "one transaction"


@pytest.mark.parametrize("path", [UP, DOWN, CHECK], ids=["up", "down", "check"])
def test_ck2b_p2_s03_paste_safe_bytes(path):
    raw = _repo_bytes(path)
    assert all(b < 128 for b in raw), "non-ASCII byte"
    assert b"\r" not in raw and b"\t" not in raw, "CR or tab"
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), "not exactly one final newline"
    assert not [ln for ln in raw.split(b"\n") if ln.endswith(b" ")], "trailing space"
    text = raw.decode("ascii")
    assert not re.search(r"\d{8}", text), "an 8-digit run"
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text), "an id-shaped literal"
    assert "@" not in text and "://" not in text, "an address"
    assert not re.search(r"[0-9a-f]{16,}", text, re.I), "a long hex run"
    assert "<date>" not in text, "the date placeholder"


def test_ck2b_p2_s04_guard_first():
    raw = _require(UP)
    s = _strip_comments(raw)
    assert "$guard$" in s
    assert s.index("$guard$") < s.index("CREATE TABLE")
    body = _dollar_body(raw, "guard")
    for needle in (
        "server_version_num",
        "< 150000",
        "to_regclass('public.kb_products') IS NULL",
        "to_regclass('public.kb_product_redirects') IS NULL",
    ):
        assert needle in body, needle
    assert body.count("RAISE EXCEPTION") == 3, body.count("RAISE EXCEPTION")


def test_ck2b_p2_s05_table_exact():
    raw = _require(UP)
    assert [x for x in _stmts(raw) if x.startswith("CREATE TABLE")] == [CREATE_TABLE]


def test_ck2b_p2_s06_named_and_prefix_checks():
    raw = _require(UP)
    t = _create_table(raw)
    for name in NAMED:
        assert ("CONSTRAINT " + name + " ") in t, name
    for needle in (
        "left(store_key, 11) = 'fragrances|'",
        "left(key_prefix, 11) = 'fragrances|'",
        "left(store_key, char_length(key_prefix) + 1) = key_prefix || '|'",
    ):
        assert needle in t, needle
    assert _key_version_pattern(raw) == "^k[0-9]{1,3}$"


def test_ck2b_p2_s07_no_foreign_key():
    raw = _require(UP)
    code = _code(raw).upper()
    assert "REFERENCES" not in code
    assert "FOREIGN KEY" not in code
    body = _dollar_body(raw, "assert")
    assert "contype = 'f'" in body
    assert "conrelid = 'public.kb_product_keys'::regclass" in body


def test_ck2b_p2_s08_indexes_partial_immutable():
    raw = _require(UP)
    found = [x for x in _stmts(raw) if " INDEX " in x]
    assert found == list(CREATE_INDEXES), found
    assert "UNIQUE" not in _code(raw).upper()
    for stmt in found:
        predicate = stmt.split(" WHERE ", 1)[1]
        assert "(" not in predicate, predicate


def test_ck2b_p2_s09_rls_revoke_grant():
    raw = _require(UP)
    _in_order(_stmts(raw), [CREATE_TABLE, RLS, REVOKE, GRANT])
    assert _grants(raw) == [({"SELECT", "INSERT", "UPDATE", "DELETE"}, "TABLE " + TABLE, "service_role")]
    assert "POLICY" not in _code(raw).upper()
    assert _tables_without_rls(raw) == []


def test_ck2b_p2_s10_trigger_and_updated_at():
    raw = _require(UP)
    assert TRIGGER in _stmts(raw)
    t = _create_table(raw)
    assert "updated_at timestamptz NOT NULL DEFAULT now()" in t
    assert "created_at timestamptz NOT NULL DEFAULT now()" in t


def test_ck2b_p2_s11_no_row_written():
    raw = _require(UP)
    stmts = _all_stmts(raw)
    bad = [s for s in stmts if s.upper().startswith(("INSERT", "UPDATE", "DELETE", "TRUNCATE", "COPY", "DROP"))]
    assert bad == [], bad
    assert "ADD COLUMN" not in _strip_comments(raw).upper()
    assert len([s for s in stmts if s.startswith("CREATE TABLE")]) == 1


def test_ck2b_p2_s12_assert_last():
    raw = _require(UP)
    s = _strip_comments(raw)
    assert "$assert$" in s
    assert s.rindex("$assert$") > s.rindex("COMMENT ON TABLE")
    assert _compact(s.rsplit("$assert$", 1)[1]) == "; COMMIT;"
    body = _dollar_body(raw, "assert")
    assert "relrowsecurity" in body
    assert "holds a foreign key" in body
    compact = _compact(body)
    assert ASSERT_ROLES in compact, "the app-role test (the relay's answer 3)"
    assert compact.index(ASSERT_ROLES) > compact.index("holds a foreign key")
    assert compact.endswith("holds a foreign key'; END IF; " + ASSERT_ROLES + " END"), compact[-120:]
    assert body.count("RAISE EXCEPTION") == 3, body.count("RAISE EXCEPTION")


def test_ck2b_p2_s13_header_paths_and_rules():
    raw = _require(UP)
    h = _compact(_header(raw))
    for needle in (
        CHECK_REL,
        SITTING_REL,
        DOWN_REL,
        "MERGING THIS CHANGES NOTHING IN PRODUCTION",
        "own browser sign-in",
        "after migration 056's sitting",
        "03:30",
        "06:15",
        "Re-running the file gives the same end state",
        "No foreign key",
    ):
        assert needle in h, needle


def test_ck2b_p2_s14_outcomes_follow_parser():
    """The outcome list is the dry run's three partition outcomes plus the parser's refusal
    reasons, in order: a new reason without a migration that widens the CHECK fails here."""
    assert _outcomes("outcome IN ('a', 'b'))") == ("a", "b")
    raw = _require(UP)
    reasons = tuple(_module_literal(ROOT / PARSER_REL, "REASONS"))
    assert _outcomes(raw) == PARTITION + reasons, _outcomes(raw)
    dry = _module_literal(ROOT / DRY_REL, "DRY_KEYS")
    refused = {k[len("refused_"):] for k in dry if k.startswith("refused_")}
    assert set(_outcomes(raw)) == {"keyed", "copy_waits"} | refused
    version = _module_literal(ROOT / PARSER_REL, "KEY_VERSION")
    assert re.fullmatch(_key_version_pattern(raw)[1:-1], version), version


# ---------------------------------------------------------------------------
# RED rows: the papers
# ---------------------------------------------------------------------------


def test_ck2b_p2_s15_papers_public_safe():
    for path in (CHECK, SITTING, README, LOCAL_RUN):
        _require(path)
    names = {p.name for p in DOCS.iterdir()}
    # The dated apply record joins the folder after the sitting.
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
        assert not re.search(r"local_[0-9a-f]{6}", text), path.name
        assert not re.search(r"\bS[0-9]{2,3}(-[0-9A-Za-z]+)?\b", text), path.name
        assert not re.search(r"\blane\b|\bside [AB]\b|\bbridge\b|\bsession\b", text, re.I), path.name
        assert not re.search(r"[0-9a-f]{16,}", text, re.I), path.name
        assert not re.search(r"\d{8}", text), path.name
        assert "035 -> 036" not in text, path.name


def test_ck2b_p2_s16_check_read_only():
    raw = _require(CHECK)
    code = _strip_literals(_strip_comments(raw))
    assert len([x for x in code.split(";") if x.strip()]) == 1, "one statement"
    assert code.strip().startswith("WITH")
    words = r"\b(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|CREATE|DROP|GRANT|REVOKE|COPY|CALL|DO)\b"
    found = re.findall(words, code, re.I)
    assert found == [], found
    for word in ("md5", "string_agg", "to_jsonb", "digest"):
        assert not re.search(word, raw, re.I), word
    for n in range(1, 10):
        assert "K%02d" % n in raw, "K%02d" % n
    assert "kb_product_keys" in raw
    for needle in (
        "'K04 app_roles'",
        "CROSS JOIN (VALUES ('anon'), ('authenticated')) AS ar (rname)",
        "has_table_privilege(ar.rname, kr.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')",
        "VALUES ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')",
    ):
        assert needle in raw, needle
    # The "char" rule (the 42725 fault of LOCAL_RUN_056.md) over the check and both SQL files.
    faults = {}
    for path in (CHECK, UP, DOWN):
        bad = _char_concat_faults(_require(path))
        if bad:
            faults[path.name] = bad
    assert faults == {}, faults
    # The detector itself: it must see the faulty form and pass the fixed one.
    assert _char_concat_faults("SELECT 'a=' || con.confdeltype || ' b=' || con.confupdtype") == [
        "con.confdeltype", "con.confupdtype"]
    assert _char_concat_faults("SELECT 'a=' || con.confdeltype::text || ' b=' || con.confupdtype::text") == []
    assert _char_concat_faults("SELECT c.relkind\n  || 'x'") == ["c.relkind"]
    assert _char_concat_faults("SELECT 'd=' || (con.confdeltype)") == ["con.confdeltype"]
    assert _char_concat_faults("SELECT 'd=' || coalesce(con.confdeltype, 'x')") == ["con.confdeltype"]
    assert _char_concat_faults("SELECT nullif(con.contype, 'f') || 'x'") == ["con.contype"]
    assert _char_concat_faults("SELECT con.confdeltype::TEXT || (con.confupdtype)::text") == []
    assert _char_concat_faults("SELECT 'd=' || coalesce(con.confdeltype::text, 'x')") == []


def test_ck2b_p2_s17_sitting_steps():
    raw = _require(SITTING)
    compact = _compact(raw)
    pos = []
    for n in range(1, 6):
        label = "OWNER STEP %d:" % n
        assert label in compact, label
        pos.append(compact.index(label))
    assert pos == sorted(pos), "owner steps out of order"
    assert len(re.findall(r"OWNER STEP \d:", raw)) == 5
    for n in range(1, 10):
        assert re.search(r"^%d\. " % n, raw, re.M), "step %d" % n
    for needle in (
        "03:30",
        "06:15",
        CHECK_NAME,
        DOWN_REL,
        "after migration 056",
        "UNVERIFIED (from memory)",
        "SOURCED",
        "## Undo",
        "## What this sitting does not prove",
        "was made before the merge, every line PASS",
    ):
        assert needle in compact, needle
    assert set(re.findall(r"\b\d{4,}\b", raw)) <= {"150000", "2026"}


def test_ck2b_p2_s18_local_run_page():
    raw = _require(LOCAL_RUN)
    for name in NAMED + COLUMN_CHECKS:
        assert name in raw, name
    # The refused rows are read in their own section only (a results line naming a
    # constraint must not stand in for a lost refused row).
    m = re.search(r"^## Rows that must be REFUSED[^\n]*\n(.*?)(?=^## |\Z)", raw, re.M | re.S)
    assert m, "no section ## Rows that must be REFUSED"
    section = m.group(1)
    ids = [rid for rid, _ in REFUSED]
    starts = []
    for line in section.split("\n"):
        first = re.match(r"^\W*(\w+)", line)
        if first and first.group(1) in ids:
            starts.append(first.group(1))
    assert len(starts) == 13 and sorted(starts) == sorted(ids), starts
    for rid, name in REFUSED:
        pattern = r"^\W*%s\b[^\n]*%s" % (re.escape(rid), re.escape(name))
        assert re.search(pattern, section, re.M), (rid, name)
    for needle in (
        "invented",
        "PostgreSQL 15",
        "23505",
        "23514",
        "23502",
        "42501",
        "updated_at",
        "PASS",
        "FAIL",
        "anon",
        "authenticated",
        "service_role",
        "U01",
        "U02",
        "D01",
        "U03",
        "O01",
        "O02",
        "M1",
        "M2",
        "058 assert: an app role holds a privilege on kb_product_keys",
        "GRANT SELECT ON TABLE public.kb_product_keys TO anon",
        "kb_product_keys_set_updated_at",
    ):
        assert needle in raw, needle
    heads = re.findall(r"^## [^\n]*", raw, re.M)
    assert "## What is run, where" in heads, heads
    assert heads[heads.index("## What is run, where") + 1] == "## What must exist before U01", heads
    for needle in ("stand-in", "NOT RUN", "ID | Result | SQLSTATE seen"):
        assert needle in raw, needle
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", raw)


def test_ck2b_p2_s19_readme_names():
    raw = _require(README)
    for needle in (
        UP_REL,
        DOWN_REL,
        CHECK_NAME,
        SITTING_NAME,
        LOCAL_RUN_NAME,
        "tests/test_ck2b_p2_store.py",
        "text and AST scans",
    ):
        assert needle in raw, needle


# ---------------------------------------------------------------------------
# CONTROL rows: green at main
# ---------------------------------------------------------------------------


def test_ck2b_p2_c01_no_job_watches_area():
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


#: Step P2-4: the key backfill is the one file under app/ and scripts/ that names the
#: table, exactly once, on the line of its one constant (the CK0a c03 form).
C02_ALLOWED = {"scripts/kb_key_backfill.py": 'KEY_TABLE = "kb_product_keys"'}


def test_ck2b_p2_c02_only_the_backfill_names_table():
    """Only the backfill names the table (step P2-4's E-row): once, on its constant line;
    no other file under app/ or scripts/ names it, and the app's kb census does not hold it."""
    needle = "kb_product_keys"
    read, hits, seen = 0, [], set()
    for top in ("app", "scripts"):
        for path in sorted((ROOT / top).rglob("*.py")):
            read += 1
            text = path.read_text(encoding="utf-8", errors="replace")
            if needle not in text:
                continue
            rel = path.relative_to(ROOT).as_posix()
            line = C02_ALLOWED.get(rel)
            if line is not None and text.count(needle) == 1 and \
                    [ln.strip() for ln in text.splitlines() if needle in ln] == [line]:
                seen.add(rel)
                continue
            hits.append(rel)
    assert read > 0, "no .py file read under app/ or scripts/"
    assert hits == [], hits
    assert seen == set(C02_ALLOWED), sorted(seen)
    assert needle not in _module_literal(ROOT / "app/services/kb_service.py", "KB_TABLES")
