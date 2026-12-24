"""KB-TITLE, part 1: the text of migration 062, three text columns on the price table.

The change adds migrations/062_kb_offers_shop_title.sql (public.kb_offers gains shop_title,
shop_option and shop_brand: empty in every row, no default, a length check each), its
rollback and the docs folder docs/investigations/2026-12-24-kb-title/ (the read-only check,
the sitting page, a README and the page of the local run). It applies nothing: the owner
applies the file in a sitting.

Every row reads repository files as text: no database, no network, no import of app/ or
scripts/. What the three SQL files do on a real server stands in LOCAL_RUN_062.md.
Rows named *_c0N_* are CONTROL rows: they hold without the change.
"""

from __future__ import annotations

import base64
import fnmatch
import hashlib
import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NAME = "062_kb_offers_shop_title.sql"
UP_REL = "migrations/" + NAME
DOWN_REL = "migrations/rollback/" + NAME
DOCS_REL = "docs/investigations/2026-12-24-kb-title"
CHECK_REL = DOCS_REL + "/APPLY_062_CHECK.sql"
SITTING_REL = DOCS_REL + "/SITTING_062.md"
README_REL = DOCS_REL + "/README.md"
LOCAL_RUN_REL = DOCS_REL + "/LOCAL_RUN_062.md"
RECORD_REL = DOCS_REL + "/APPLY_062_RECORD.md"
PAPERS = (CHECK_REL, SITTING_REL, README_REL, LOCAL_RUN_REL)
SQL_FILES = (UP_REL, DOWN_REL, CHECK_REL)
CORE_REL = "migrations/045_kb_core.sql"

#: (column, most characters), in the order of the file.
COLUMNS = (("shop_title", 512), ("shop_option", 256), ("shop_brand", 128))
GUARD = "DO $guard$"
ASSERT = "DO $assert$"


def _read(rel: str) -> str:
    path = ROOT / rel
    assert path.exists(), "missing %s" % rel
    data = path.read_bytes()
    # CRLF is folded on a Windows checkout only
    return (data.replace(b"\r\n", b"\n") if os.name == "nt" else data).decode("utf-8")


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _code(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _statements(sql: str) -> list:
    """The statements in order; a dollar-quoted body stands as its opening tag."""
    outside = re.sub(r"\$(\w*)\$.*?\$\1\$", r"$\1$", _code(sql), flags=re.DOTALL)
    return [_one_line(s) for s in outside.split(";") if s.strip()]


def _body(sql: str, tag: str) -> str:
    found = re.findall(r"\$%s\$(.*?)\$%s\$" % (tag, tag), _code(sql), re.DOTALL)
    assert len(found) == 1, (tag, len(found))
    return _one_line(found[0])


def _core_table() -> str:
    """The CREATE TABLE of the price table in 045, without comments."""
    code = _code(_read(CORE_REL))
    start = code.index("CREATE TABLE IF NOT EXISTS public.kb_offers (")
    return code[start : code.index("\n);", start)]


# ---------------------------------------------------------------------------
# the two migration files
# ---------------------------------------------------------------------------


def test_kb_title_t01_one_file_each_way():
    for folder in ("migrations", "migrations/rollback"):
        names = [p.name for p in sorted((ROOT / folder).glob("062_*"))]
        assert names == [NAME], (folder, names)


def test_kb_title_t02_the_up_file_statement_by_statement():
    adds = ", ".join(
        "ADD COLUMN IF NOT EXISTS %s text CONSTRAINT kb_offers_%s_len CHECK ( "
        "%s IS NULL OR char_length(%s) BETWEEN 1 AND %d )" % (c, c, c, c, most)
        for c, most in COLUMNS
    )
    found = _statements(_read(UP_REL))
    assert found[:3] == ["BEGIN", "SET LOCAL lock_timeout = '5s'", GUARD]
    assert found[3] == "ALTER TABLE public.kb_offers " + adds
    for statement, (column, _most) in zip(found[4:7], COLUMNS):
        assert statement.startswith(
            "COMMENT ON COLUMN public.kb_offers.%s IS 'KB-TITLE: " % column
        )
        assert statement.endswith(
            "NULL: no text stored (not read yet, none given, or too long). Service role only.'"
        )
    assert found[7:] == [ASSERT, "NOTIFY pgrst, 'reload schema'", "COMMIT"]


def test_kb_title_t03_the_rollback_statement_by_statement():
    drops = ", ".join("DROP COLUMN IF EXISTS " + c for c, _most in COLUMNS)
    assert _statements(_read(DOWN_REL)) == [
        "BEGIN",
        "SET LOCAL lock_timeout = '5s'",
        "ALTER TABLE IF EXISTS public.kb_offers " + drops,
        "NOTIFY pgrst, 'reload schema'",
        "COMMIT",
    ]


@pytest.mark.parametrize("rel", SQL_FILES)
def test_kb_title_t04_bytes_that_survive_a_paste(rel):
    text = _read(rel)
    assert text.isascii(), "a character outside ASCII"
    assert "\r" not in text and "\t" not in text, "CR or tab"
    assert text.endswith("\n") and not text.endswith(
        "\n\n"
    ), "not exactly one final newline"
    assert not re.search(r" $", text, re.M), "a space at a line's end"
    assert not re.search(r"\d{8}", text), "an 8-digit run"
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-|[0-9a-f]{16,}", text, re.I), "an id"
    assert "@" not in text and "://" not in text, "an address"


def test_kb_title_t05_the_guard_and_nothing_else_in_it():
    assert _body(_read(UP_REL), "guard") == (
        "BEGIN "
        "IF current_setting('server_version_num')::int < 150000 THEN "
        "RAISE EXCEPTION '062 guard: PostgreSQL 15 or later is needed'; END IF; "
        "IF to_regclass('public.kb_offers') IS NULL THEN "
        "RAISE EXCEPTION '062 guard: public.kb_offers is missing (045 first)'; END IF; "
        "END"
    )


def test_kb_title_t06_the_assert_and_nothing_else_in_it():
    names = ", ".join("'%s'" % c for c, _most in COLUMNS)
    checks = ", ".join("'kb_offers_%s_len'" % c for c, _most in COLUMNS)
    assert _body(_read(UP_REL), "assert") == (
        "DECLARE c_texts CONSTANT text[] := ARRAY[%s]; BEGIN "
        "IF ( SELECT count(*) FROM pg_catalog.pg_attribute AS a "
        "WHERE a.attrelid = 'public.kb_offers'::regclass AND a.attname::text = ANY (c_texts) "
        "AND a.atttypid = 'text'::regtype AND NOT a.attnotnull AND NOT a.atthasdef "
        "AND NOT a.attisdropped ) <> 3 THEN RAISE EXCEPTION "
        "'062 assert: the three columns are not there as empty text columns'; END IF; "
        "IF ( SELECT count(*) FROM pg_catalog.pg_constraint AS c "
        "WHERE c.conrelid = 'public.kb_offers'::regclass AND c.contype = 'c' AND c.convalidated "
        "AND c.conname::text IN ( %s ) ) <> 3 THEN RAISE EXCEPTION "
        "'062 assert: a length check is missing'; END IF; "
        "IF EXISTS ( SELECT 1 FROM unnest(ARRAY['anon', 'authenticated']) AS r (rol) "
        "CROSS JOIN unnest(c_texts) AS t (col) WHERE has_column_privilege("
        "r.rol, 'public.kb_offers', t.col, 'SELECT, INSERT, UPDATE, REFERENCES') ) THEN "
        "RAISE EXCEPTION '062 assert: an app role holds a privilege on a new column'; END IF; "
        "END" % (names, checks)
    )


def test_kb_title_t07_the_header_says_how_it_is_applied():
    header = _one_line(
        re.sub(r"^--", "", _read(UP_REL).split("BEGIN;", 1)[0], flags=re.M)
    )
    for words in (
        "no row is written, moved or deleted",
        "MERGING THIS CHANGES NOTHING IN PRODUCTION",
        "by the owner, from the owner's own browser sign-in",
        "It needs 045 only",
        "Never between 03:30 and 06:15 local time, never while a job that writes kb_* tables runs",
        "Re-running the file gives the same end state",
        "An empty field says only that no text is stored",
        CHECK_REL,
        SITTING_REL,
        DOWN_REL,
    ):
        assert words in header, words
    for column, most in COLUMNS:
        assert re.search(r"%s .*?1 to %d characters" % (column, most), header), column
    for rel in (UP_REL, DOWN_REL):
        assert "relay" not in _read(rel).lower(), rel


def test_kb_title_t17_the_rollback_says_what_is_lost():
    header = _one_line(_read(DOWN_REL).split("BEGIN;", 1)[0].replace("\n--", " "))
    assert "of pages that are gone are lost for good" in header
    assert "Run it while no job writes prices" in header


# ---------------------------------------------------------------------------
# the check file and the pages
# ---------------------------------------------------------------------------


def test_kb_title_t08_the_check_is_one_statement_that_only_reads():
    raw = _read(CHECK_REL)
    code = re.sub(r"'(?:[^']|'')*'", "''", _code(raw))
    assert len([s for s in code.split(";") if s.strip()]) == 1
    assert code.strip().startswith("WITH")
    writing = r"\b(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|CREATE|DROP|GRANT|REVOKE|COPY|CALL|DO|SET)\b"
    assert re.findall(writing, code, re.I) == []
    # since PostgreSQL 15 a text does not join a "char" catalog column without its own cast
    assert re.findall(r"\S+ \|\| \S+", _code(raw)) == [
        "'kind_' || w.kind,",
        "w.rol || '_holds_any',",
        "'holds_' || lower(w.priv),",
    ]


def test_kb_title_t09_the_check_names_every_answer():
    raw = _read(CHECK_REL)
    header, code = raw.split("\nWITH ", 1)
    sections = ["K%02d" % n for n in range(1, 10)]
    assert re.findall(r"^--   (K\d\d) ", header, re.M) == sections
    assert re.findall(r"^  -- (K\d\d)$", code, re.M) == sections
    for column, _most in COLUMNS:
        assert "('%s')" % column in code and "('kb_offers_%s_len')" % column in code
        assert "to_jsonb(o) ->> '%s'" % column in code


def test_kb_title_t10_the_numbers_of_the_check_follow_045():
    table = _core_table()
    columns = re.findall(r"^    ([a-z_]+) [a-z]", table, re.M)
    checks = len(re.findall(r"\bCHECK \(", table))
    header = _one_line(_read(CHECK_REL).split("\nWITH ", 1)[0].replace("\n--", " "))
    assert (
        "columns %d. STOP on another value. AFTER the same, with columns %d"
        % (
            len(columns),
            len(columns) + 3,
        )
        in header
    )
    assert "kind_c %d. AFTER the same, with kind_c %d" % (checks, checks + 3) in header
    sitting = _one_line(_read(SITTING_REL))
    assert "K02 columns %d; K03 false three times" % len(columns) in sitting
    assert "K05 kind_c %d; K06 false twice" % checks in sitting
    assert "K02 columns %d; K03 true three times" % (len(columns) + 3) in sitting
    assert "K05 kind_c %d; K09 rows" % (checks + 3) in sitting


def test_kb_title_t11_the_sitting_page():
    raw = _read(SITTING_REL)
    page = _one_line(raw)
    assert re.findall(r"OWNER STEP (\d):", raw) == list("12345")
    assert re.findall(r"^(\d)\. ", raw, re.M) == list("123456789")
    for words in (
        "03:30 to 06:15",
        'ENABLE_KB_SHOP_TITLE is not set to "apply" on any service',
        "made before the merge, every line PASS",
        "retried once",
        "every other answer as the check's header gives it for BEFORE",
        "K09 rows is above 0",
        "a missing line or an error: STOP",
        "a second time: STOP",
        "K03 false three times: nothing was applied",
        "K03 true three times: the file was applied",
        "Anything else: nothing more is run",
        "## Undo",
        "runs the check just before it",
        "are lost for good",
        "## What this sitting does not prove",
        UP_REL,
        DOWN_REL,
        CHECK_REL,
        LOCAL_RUN_REL,
    ):
        assert words in page, words


def test_kb_title_t15_what_the_check_calls_a_stop():
    header = _one_line(_read(CHECK_REL).split("\nWITH ", 1)[0].replace("\n--", " "))
    for words in (
        "An answer that differs from its BEFORE value is a STOP",
        "and so are a missing line and an error",
        "rows is above 0 (0 is a STOP",
        "It prints no row content",
    ):
        assert words in header, words


def test_kb_title_t16_the_files_of_the_local_run_are_these():
    """So "all PASS" speaks of these bytes: after any change of an SQL file it is run again."""
    page = _read(LOCAL_RUN_REL)
    for rel in SQL_FILES:
        name = rel.split("migrations/", 1)[-1].rsplit("kb-title/", 1)[-1]
        digest = hashlib.sha256(_read(rel).encode("utf-8")).digest()
        line = "| %s | %s |" % (name, base64.b64encode(digest).decode())
        assert line in page.split("\n"), name


def test_kb_title_t12_the_local_run_passed_whole():
    raw = _read(LOCAL_RUN_REL)
    rows = [
        line.strip("| ").split(" | ")
        for line in raw.split("\n")
        if re.match(r"\| [A-Z]\d\d ", line)
    ]
    checks, steps = re.search(
        r"^(\d+) checks in (\d+) steps, all PASS\.$", raw, re.M
    ).groups()
    assert len(rows) == int(steps) == len({row[0] for row in rows})
    assert sum(int(row[1]) for row in rows) == int(checks)
    assert {row[-1] for row in rows} == {"PASS"}
    seen = {row[0]: row for row in rows}
    for step, words, state in (
        ("G01", "062 guard: public.kb_offers is missing (045 first)", "P0001"),
        ("G02", "refused after five seconds", "55P03"),
        ("G05", "062 assert: an app role holds a privilege on a new column", "P0001"),
        (
            "M01",
            "062 assert: the three columns are not there as empty text columns",
            "P0001",
        ),
        ("M04", "062 assert: a length check is missing", "P0001"),
        ("R01", "kb_offers_shop_title_len", "23514"),
        ("R03", "kb_offers_shop_option_len", "23514"),
        ("R05", "kb_offers_shop_brand_len", "23514"),
        ("P01", "refused", "42501"),
    ):
        assert words in seen[step][3] and seen[step][4] == state, step
    for step in ("U01", "U02", "U03", "B01", "B02", "B03", "O07", "K07"):
        assert step in seen, step


def test_kb_title_t13_the_readme_names_the_files():
    raw = _read(README_REL)
    for rel in (UP_REL, DOWN_REL, "tests/test_kb_title_migration.py"):
        assert rel in raw, rel
    for rel in (CHECK_REL, SITTING_REL, LOCAL_RUN_REL, RECORD_REL):
        assert rel.rsplit("/", 1)[1] in raw, rel


def test_kb_title_t14_the_pages_are_public():
    for rel in PAPERS:
        _read(rel)
    names = {p.name for p in (ROOT / DOCS_REL).iterdir()}
    # the record of the sitting joins the folder after it
    assert names <= {rel.rsplit("/", 1)[1] for rel in PAPERS + (RECORD_REL,)}, sorted(
        names
    )
    for name in sorted(names):
        text = _read(DOCS_REL + "/" + name)
        assert text.isascii(), name
        assert text.endswith("\n") and not text.endswith("\n\n"), name
        assert "@" not in text and "://" not in text, name
        assert not re.search(
            r"\blane\b|\bside [AB]\b|\bbridge\b|\bsession\b|\brelay\b", text, re.I
        ), name
        assert not re.search(r"\bS\d{2,3}\b|local_[0-9a-f]{6}", text), name
        assert not re.search(r"\d{8}|[0-9a-f]{16,}", text, re.I), name


# ---------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------


def test_kb_title_c01_no_job_is_rebuilt_by_these_files():
    area = (UP_REL, DOWN_REL, "tests/" + Path(__file__).name) + PAPERS
    files = sorted(ROOT.glob("railway*.json"))
    assert files, "no railway*.json"
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        for pattern in (data.get("build") or {}).get("watchPatterns") or []:
            assert not [rel for rel in area if fnmatch.fnmatch(rel, pattern)], (
                path.name,
                pattern,
            )


def test_kb_title_c02_the_view_of_the_newest_prices_names_its_columns():
    """So the three columns do not reach it by themselves (what the up file's header says)."""
    code = _code(_read(CORE_REL))
    start = code.index("CREATE OR REPLACE VIEW public.kb_offers_latest")
    view = code[start : code.index("FROM public.kb_offers AS o", start)]
    assert "*" not in view
    named = re.findall(r"^    o\.([a-z_]+),?$", view, re.M)
    assert sorted(named) == sorted(
        re.findall(r"^    ([a-z_]+) [a-z]", _core_table(), re.M)
    )
