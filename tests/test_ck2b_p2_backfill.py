"""CK2b-P2 step P2-4: rows b01 to b18 of SPEC_CK2b-P2-4 (the key backfill).

Every row imports scripts.kb_key_backfill INSIDE the test: a missing script is an AssertionError naming it.
A fake client in the house's pattern stands for the store: no database, no network. Invented rows only.
Row b18 is the orchestrator's (the relay's answer 3: exit 2 with the switch on and no client); b17 is the
one CONTROL row. A failure names a row, a count or a kind, never an input text.
"""
import ast
import copy
import fnmatch
import importlib
import importlib.util
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = "scripts.kb_key_backfill"
SCRIPT_REL = "scripts/kb_key_backfill.py"
MODULE = "app.services.kb_store_key"
COMMON = "scripts.kb_seed_common"
MIG_REL = "migrations/058_ck2b_store_key.sql"
FLAG = "ENABLE_KB_KEY_ROWS"
PRODUCTS = "kb_products"
KEYS = "kb_product_keys"
OFFERS = "kb_offers"
LOGGERS = ("kb_key_backfill", "kb_seed_common")
FIVE = ("product_id", "key_version", "outcome", "store_key", "key_prefix")

EN_DASH = "\U00002013"
ARABIC = "\U00000639\U00000637\U00000631"  # three Arabic letters
MARKER = "velquarin"                       # invented
TH = "Testhouse"                           # invented brand
LONG = "Ember " + "Nine " * 120 + "EDP"     # a title over 512 characters
UNREAD_ID = "fragrances|testhouse|quelssan|EDP"  # a present row whose product is not read

#: kb_store_key.REASONS written out: parametrizes b08 without importing app/
REASONS_058 = ("not_text", "placeholder", "non_latin_title", "no_house", "no_core", "fault")
#: migration 058's outcome list, as the belt of the test reads it
TABLE_058 = ("keyed", "copy_waits", "too_long") + REASONS_058
#: spec 3.2's 31 count keys, rows_present_pack and rows_held_out
COUNT_KEYS = (
    "rows_read",
    "skipped_bad_id", "skipped_duplicate_id", "skipped_not_text", "skipped_unknown_reason",
    "skipped_table_check",
    "keyed", "copy_waits", "too_long",
    "refused_not_text", "refused_placeholder", "refused_non_latin_title", "refused_no_house",
    "refused_no_core", "refused_fault",
    "keys_distinct", "join_groups", "join_rows", "join_largest", "prefix_groups",
    "key_table_missing", "rows_present", "rows_present_same", "rows_present_changed",
    "rows_present_unread", "rows_present_pack", "rows_held_out", "rows_to_insert",
    "mode_apply", "rows_sent", "rows_inserted", "rows_insert_ignored", "write_failed",
)
OUTCOME_KEYS = COUNT_KEYS[6:15]
#: tests/test_ck2b_dry_run.py:46 (copied)
D04_CLIENTS = ("socket", "http", "urllib", "requests", "httpx", "aiohttp", "supabase", "psycopg")
#: tests/test_s81_s16_kb_seed.py:379-381 (copied)
MODE_TABLE = [(None, "off"), ("", "off"), ("false", "off"), ("0", "off"), ("no", "off"), (" OFF ", "off"),
              ("garbage", "off"), ("true", "dry"), ("1", "dry"), ("yes", "dry"), ("on", "dry"),
              (" TRUE ", "dry"), ("apply", "apply"), (" APPLY ", "apply"), ("dry", "off")]
OFF_VALUES = (None, "", "false", "0", "no", " OFF ", "garbage", "dry")
TOP_IMPORTS = {"__future__", "argparse", "itertools", "json", "logging", "sys", "collections", "pathlib",
               "typing", "scripts"}
#: the step's area (the relay's REPLY, answer 1), as repository paths
AREA = ("scripts/kb_key_backfill.py", "tests/test_ck2b_p2_backfill.py", "tests/test_ck2b_p2_store.py")

#: spec 3.9's log lines (byte for byte)
OFF_LINE = "[KB_KEY_ROWS] mode=off ENABLE_KB_KEY_ROWS not set; skipping run"
MODE_LINE = "[KB_KEY_ROWS] mode=%s (apply inserts missing key rows; dry writes no row)"
NO_CLIENT_LINE = "[KB_KEY_ROWS] no service-role client (%s)"

#: the invented rows P0 to P5 (spec 5.1) and what the parser makes of them (the test author's trace)
KEY0 = "fragrances|testhouse|embernine|EDP|-|bottle"
PFX0 = "fragrances|testhouse|embernine"
P_ROWS = (
    ("fragrances|testhouse|ember-nine|EDP", TH, "Ember Nine EDP", ("keyed", KEY0, PFX0)),
    ("fragrances|testhouse|nine-ember|EDP", TH, "Ember Nine Eau de Parfum", ("keyed", KEY0, PFX0)),
    ("fragrances|testhouse|ember-nine-copy|EDP", TH, "Ember Nine EDP" + EN_DASH + " by Testoil Works",
     ("copy_waits", None, None)),
    ("fragrances|unknown|ember-nine|EDP", "Unknown", "Ember Nine EDP", ("placeholder", None, None)),
    ("fragrances|testhouse|arabic|-", TH, ARABIC + " EDP", ("non_latin_title", None, None)),
    ("fragrances|testhouse|ember-long|EDP", TH, LONG, ("too_long", None, None)),
)
EXPECT = {pid: want for pid, _brand, _name, want in P_ROWS}
#: the counts of a DRY run over P0 to P5 on an empty key table (every other key 0)
P_COUNTS = {"rows_read": 6, "keyed": 2, "copy_waits": 1, "too_long": 1, "refused_placeholder": 1,
            "refused_non_latin_title": 1, "keys_distinct": 1, "join_groups": 1, "join_rows": 2,
            "join_largest": 2, "prefix_groups": 1, "rows_to_insert": 6}
#: b11's bad ids: no head, 13 characters, 513 characters, None, an int
BAD_IDS = ("ck2b-p24-p1", "fragrances|ab", "fragrances|" + "x" * 502, None, 42)


# ---------------------------------------------------------------------------
# harness (tests/test_ck2b_dry_run.py:50-74 and tests/test_s81_s16_kb_seed.py:62-66 forms)
# ---------------------------------------------------------------------------

def _mod():
    """The script, imported inside the row: a missing script is an AssertionError naming it."""
    spec = importlib.util.find_spec(SCRIPT)
    assert spec is not None, "scripts/kb_key_backfill.py is missing (CK2b-P2-4 not built)"
    return importlib.import_module(SCRIPT)


def _kp():
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "app/services/kb_store_key.py is missing (CK2b-K3 not built)"
    return importlib.import_module(MODULE)


def _common():
    return importlib.import_module(COMMON)


def _clean(monkeypatch):
    """Every ENABLE_* variable removed for this row (monkeypatch restores them after it)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _repo_bytes(rel):
    """A repository file's bytes; CRLF folded to LF only on a Windows checkout."""
    data = (ROOT / rel).read_bytes()
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _set(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, value)


class _Factory:
    """The admin client factory, replaced: it counts its calls and returns its result."""

    def __init__(self, result=None):
        self.calls, self.result = 0, result

    def __call__(self):
        self.calls += 1
        return self.result


class _RaisingFactory(_Factory):
    """A factory that raises (a missing client configuration): it counts its calls."""

    def __call__(self):
        self.calls += 1
        raise KeyError("ck2b-p24")


def _setup(monkeypatch, caplog, value, factory=None):
    """The row's ground: no ENABLE_* variable but the switch at value, both loggers at INFO, and the admin
    factory replaced (no row ever reaches a real client)."""
    _clean(monkeypatch)
    _set(monkeypatch, value)
    caplog.set_level(logging.INFO, logger="kb_key_backfill")
    caplog.set_level(logging.INFO, logger="kb_seed_common")
    factory = factory if factory is not None else _Factory(None)
    monkeypatch.setattr(_common(), "_admin_client", factory)
    return factory


def _run(mod, capsys, argv, client):
    rc = mod.main(argv, client=client)
    out, err = capsys.readouterr()
    return rc, out, err


def _line(mod, out):
    """The one stdout line: 33 int counts in COUNT_KEYS order."""
    assert out.count("\n") == 1, "not exactly one stdout line"
    c = json.loads(out)
    assert isinstance(c, dict) and list(c) == list(mod.COUNT_KEYS), "the keys are not COUNT_KEYS in order"
    assert all(type(v) is int for v in c.values()), "a count that is not an int"
    return c


def _records(caplog):
    return [r for r in caplog.records if r.name in LOGGERS]


def _warnings(caplog):
    return [r.getMessage() for r in _records(caplog) if r.levelno == logging.WARNING]


def _want(tag, c, want):
    off = sorted(k for k, v in want.items() if c[k] != v)
    assert off == [], "%s: counts off: %s" % (tag, off)


def _identities(c):
    """I1 to I7 of spec 3.7."""
    built = sum(c[k] for k in OUTCOME_KEYS)
    skipped = (c["skipped_bad_id"] + c["skipped_duplicate_id"] + c["skipped_not_text"]
               + c["skipped_unknown_reason"] + c["skipped_table_check"])
    assert c["rows_read"] == skipped + built, "I1"
    assert built == (c["rows_present_same"] + c["rows_present_changed"] + c["rows_held_out"]
                     + c["rows_to_insert"]), "I2"
    assert c["rows_present"] == (c["rows_present_same"] + c["rows_present_changed"]
                                 + c["rows_present_unread"]), "I3"
    assert c["rows_present_pack"] <= c["rows_present"], "I3 pack"
    if c["key_table_missing"] == 1:
        assert c["rows_present"] == 0 and c["rows_held_out"] + c["rows_to_insert"] == built, "I4"
    assert c["keys_distinct"] <= c["keyed"], "I5 keys_distinct"
    assert c["join_rows"] >= 2 * c["join_groups"], "I5 join_rows"
    assert c["join_largest"] <= c["join_rows"], "I5 join_largest"
    assert 2 * c["prefix_groups"] <= c["keyed"], "I5 prefix_groups"
    assert (c["join_groups"] == 0) == (c["join_rows"] == 0), "I5 join zero"
    if c["mode_apply"] == 0:
        assert (c["rows_sent"], c["rows_inserted"], c["rows_insert_ignored"], c["write_failed"]) == (0, 0, 0, 0), "I6"
    assert c["rows_inserted"] + c["rows_insert_ignored"] == c["rows_sent"] <= c["rows_to_insert"], "I7"
    if c["mode_apply"] == 1 and c["key_table_missing"] == 0 and c["write_failed"] == 0:
        assert c["rows_sent"] == c["rows_to_insert"], "I7 apply"


def _bounded(value):
    return isinstance(value, str) and 14 <= len(value) <= 512 and value.startswith("fragrances|")


def _table_ok(row):
    """The checks of migration 058 on one sent row, re-typed (independent of the script's belt)."""
    if not isinstance(row, dict) or set(row) != set(FIVE):
        return False
    pid, version, outcome, key, prefix = (row[k] for k in FIVE)
    if not _bounded(pid):
        return False
    if not isinstance(version, str) or not re.fullmatch(r"k[0-9]{1,3}", version):
        return False
    if outcome not in TABLE_058:
        return False
    if (key is not None and not _bounded(key)) or (prefix is not None and not _bounded(prefix)):
        return False
    keyed = outcome == "keyed"
    if keyed != (key is not None) or keyed != (prefix is not None):
        return False
    return key is None or key.startswith(prefix + "|")


def _row(pid, outcome, key=None, prefix=None, version="k3"):
    return {"product_id": pid, "key_version": version, "outcome": outcome, "store_key": key, "key_prefix": prefix}


def _expected_row(product):
    outcome, key, prefix = EXPECT[product["id"]]
    return _row(product["id"], outcome, key, prefix)


def _products():
    return [{"id": pid, "brand": brand, "name": name} for pid, brand, name, _want in P_ROWS]


def _b11_rows():
    """b11's rows after P0: five bad ids, a non-text brand, a non-text name, P0 a second time."""
    rows = [{"id": pid, "brand": TH, "name": "Ember Nine EDP"} for pid in BAD_IDS]
    rows.append({"id": "fragrances|testhouse|quelssan-nb|-", "brand": None, "name": "Ember Nine EDP"})
    rows.append({"id": "fragrances|testhouse|quelssan-nn|-", "brand": TH, "name": 7})
    rows.append(_products()[0])
    return rows


def _tables(products, keys=(), offers=()):
    offers = [dict(offer, id=n) for n, offer in enumerate(offers)]
    return {PRODUCTS: copy.deepcopy(list(products)), KEYS: copy.deepcopy(list(keys)), OFFERS: offers}


def _offer(pid, size, amount, shop="shop-a.example", currency="BHD", kind="unknown"):
    return {"variant_id": "%s|%s" % (pid, size), "merchant_id": shop, "observed_currency": currency,
            "amount": amount, "list_vs_sale": kind, "last_seen": "2026-12-23T09:0%d:00Z" % (int(amount) % 10),
            "canonical_url": "https://%s/p/%s-%s" % (shop, pid.split("|")[2], size)}


def _upserts(client, since=0):
    return [o for o in client.ops[since:] if o["op"] == "upsert"]


def _sent(client):
    return [r for o in _upserts(client) for r in o["payload"]]


def _pid(row):
    return row["product_id"]


# ---------------------------------------------------------------------------
# SQL helpers (tests/test_ck2b_p2_store.py:197-208 and :330-334, copied)
# ---------------------------------------------------------------------------

def _strip_comments(sql):
    return re.sub(r"--[^\n]*", "", sql)


def _code(sql):
    """SQL outside every dollar-quoted body and comment."""
    no_comments = _strip_comments(sql)
    return re.sub(r"\$(\w*)\$.*?\$\1\$", "$$", no_comments, flags=re.DOTALL)


def _outcomes(raw):
    """The quoted words of the outcome column's IN list."""
    m = re.search(r"outcome IN \((.*?)\)\)", _code(raw), re.S)
    assert m, "no outcome list"
    return tuple(re.findall(r"'([a-z_]+)'", m.group(1)))


# ---------------------------------------------------------------------------
# the fake client (tests/test_s81_d22_nightly_learning.py:467-612, copied) with two additions in
# _execute after the op is recorded: (b) fail_write_at, (a) insert-ignore on the key table
# ---------------------------------------------------------------------------

def _ts(value):
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    return value


def _cmp_key(value):
    v = _ts(value)
    if isinstance(v, datetime):
        return (0, v.timestamp(), "")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return (1, float(v), "")
    return (2, 0.0, str(v))


class _Resp:
    def __init__(self, data):
        self.data = data
        self.count = None


class _Query:
    def __init__(self, client, table):
        self.client, self.table = client, table
        self.op, self.payload, self.kwargs = None, None, {}
        self.filters, self.orders, self.columns = [], [], None
        self.lim, self.rng = None, None

    def select(self, columns="*", **kwargs):
        if self.op is None:
            self.op = "select"
        self.columns = columns
        return self

    def upsert(self, rows, **kwargs):
        self.op, self.payload, self.kwargs = "upsert", copy.deepcopy(rows), dict(kwargs)
        return self

    def insert(self, rows, **kwargs):
        self.op, self.payload, self.kwargs = "insert", copy.deepcopy(rows), dict(kwargs)
        return self

    def update(self, payload, **kwargs):
        self.op, self.payload, self.kwargs = "update", copy.deepcopy(payload), dict(kwargs)
        return self

    def delete(self, **kwargs):
        self.op, self.kwargs = "delete", dict(kwargs)
        return self

    def order(self, column, desc=False, **kwargs):
        self.orders.append((column, bool(desc)))
        return self

    def limit(self, n, **kwargs):
        self.lim = n
        return self

    def range(self, start, end, **kwargs):
        self.rng = (start, end)
        return self

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def _filter(*args, **kwargs):
            self.filters.append((name, list(args)))
            return self
        return _filter

    def execute(self):
        return self.client._execute(self)


def _match(row, name, args):
    if len(args) < 2:
        return True
    col, val = args[0], args[1]
    have = row.get(col)
    if name == "eq":
        return str(have) == str(val) if not isinstance(val, bool) else have is val
    if name == "in_":
        return have in list(val)
    if name in ("gte", "gt", "lte", "lt"):
        if have is None:
            return False
        a, b = _cmp_key(have), _cmp_key(val)
        return {"gte": a >= b, "gt": a > b, "lte": a <= b, "lt": a < b}[name]
    return True


def _project(row, columns):
    if not columns or columns.strip() == "*":
        return copy.deepcopy(row)
    out = {}
    for item in columns.split(","):
        item = item.strip()
        key = item.split(":", 1)[0] if ":" in item else item
        out[key] = copy.deepcopy(row.get(key))
    return out


class _PgErr(Exception):
    def __init__(self, code):
        super().__init__("pg probe")
        self.code = code


class _Client:
    def __init__(self, tables, raise_on=None, fail_write_at=None):
        self.tables = copy.deepcopy(tables)
        self.raise_on = dict(raise_on or {})
        self.ops = []
        self.table_calls = 0
        self.fail_write_at = fail_write_at
        self.write_ops = 0

    def table(self, name):
        self.table_calls += 1
        return _Query(self, name)

    def _execute(self, q):
        self.ops.append({"table": q.table, "op": q.op, "payload": q.payload, "kwargs": q.kwargs,
                         "filters": [(n, list(a)) for n, a in q.filters], "orders": list(q.orders),
                         "columns": q.columns, "rng": q.rng, "lim": q.lim})
        if q.table in self.raise_on:
            raise self.raise_on[q.table]()
        if q.op != "select":
            # (b) the n-th write op is recorded above, then raises; nothing of its batch is stored
            self.write_ops += 1
            if self.fail_write_at is not None and self.write_ops == self.fail_write_at:
                raise RuntimeError("fake-write-failure")
            # (a) insert-ignore on (product_id, key_version): the rows it inserted come back
            if q.op == "upsert" and q.table == KEYS and q.kwargs.get("ignore_duplicates") is True:
                return _Resp(self._insert_ignore(q.payload))
            return _Resp([])
        rows = [r for r in self.tables.get(q.table, [])
                if all(_match(r, n, a) for n, a in q.filters)]
        for col, desc in reversed(q.orders):
            rows.sort(key=lambda r, c=col: _cmp_key(r.get(c)), reverse=desc)
        if q.rng is not None:
            rows = rows[q.rng[0]: q.rng[1] + 1]
        if q.lim is not None:
            rows = rows[: q.lim]
        return _Resp([_project(r, q.columns) for r in rows])

    def _insert_ignore(self, rows):
        table = self.tables.setdefault(KEYS, [])
        have = {(r.get("product_id"), r.get("key_version")) for r in table}
        got = []
        for row in rows if isinstance(rows, list) else [rows]:
            pair = (row.get("product_id"), row.get("key_version"))
            if pair in have:
                continue
            have.add(pair)
            table.append(copy.deepcopy(row))
            got.append(copy.deepcopy(row))
        return got

    def selects(self, table=None):
        return [o for o in self.ops if o["op"] == "select" and (table is None or o["table"] == table)]

    def writes(self):
        return [o for o in self.ops if o["op"] != "select"]


# ---------------------------------------------------------------------------
# RED rows: they fail at a main without the script, on _mod()'s AssertionError
# ---------------------------------------------------------------------------

def test_ck2b_p2_b01_off_does_nothing(monkeypatch, caplog, capsys):
    mod = _mod()
    for n, value in enumerate(OFF_VALUES):
        factory = _setup(monkeypatch, caplog, value)
        caplog.clear()
        rc, out, _err = _run(mod, capsys, [], None)
        assert rc == 0 and out == "", "b01.%d: exit %r or a stdout line (no client)" % (n, rc)
        assert factory.calls == 0, "b01.%d: the client factory was called %d times" % (n, factory.calls)
        recs = [(r.levelno, r.getMessage()) for r in _records(caplog)]
        assert recs == [(logging.INFO, OFF_LINE)], "b01.%d: %d records, not the one OFF line" % (n, len(recs))
        fake = _Client(_tables(_products()))
        caplog.clear()
        rc, out, _err = _run(mod, capsys, [], fake)
        assert rc == 0 and out == "", "b01.%d: exit %r or a stdout line (a client)" % (n, rc)
        assert fake.ops == [], "b01.%d: %d client ops with the switch off" % (n, len(fake.ops))
        recs = [(r.levelno, r.getMessage()) for r in _records(caplog)]
        assert recs == [(logging.INFO, OFF_LINE)], "b01.%d: %d records with a client" % (n, len(recs))


def test_ck2b_p2_b02_mode_table(monkeypatch, caplog, capsys):
    mod = _mod()
    assert mod.FLAG == FLAG, "b02: the switch name"
    for n, (value, expected) in enumerate(MODE_TABLE):
        _setup(monkeypatch, caplog, value)
        assert mod.key_rows_mode() == expected, "b02.%d: mode for the table's value" % n
    _setup(monkeypatch, caplog, "apply")
    fake = _Client(_tables(_products()))
    rc, out, _err = _run(mod, capsys, ["--dry-run"], fake)
    assert rc == 0, "b02: exit %r with --dry-run" % rc
    c = _line(mod, out)
    assert c["mode_apply"] == 0, "b02: --dry-run did not downgrade apply"
    assert fake.writes() == [], "b02: a write op with --dry-run"
    _setup(monkeypatch, caplog, "true")
    fake = _Client(_tables([]))
    try:
        mod.main(["--no-such-option"], client=fake)
    except SystemExit as exc:
        assert exc.code == 2, "b02: bad argument exit %r" % (exc.code,)
    else:
        raise AssertionError("b02: a bad argument did not exit")
    capsys.readouterr()


def test_ck2b_p2_b03_dry_table_present(monkeypatch, caplog, capsys):
    mod = _mod()
    _setup(monkeypatch, caplog, "true")
    fake = _Client(_tables(_products()))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b03: exit %r" % rc
    c = _line(mod, out)
    want = dict.fromkeys(COUNT_KEYS, 0)
    want.update(P_COUNTS)
    _want("b03", c, want)
    assert fake.writes() == [], "b03: a write op in DRY"
    pages = [(o["columns"], o["filters"], o["orders"], o["rng"]) for o in fake.selects(PRODUCTS)]
    assert pages == [("id,brand,name", [], [("id", False)], (0, 499))], "b03: the product read"
    pages = [(o["columns"], o["filters"], o["orders"], o["rng"]) for o in fake.selects(KEYS)]
    assert pages == [("product_id,outcome,store_key,key_prefix", [("eq", ["key_version", "k3"])],
                      [("product_id", False)], (0, 499))], "b03: the key read"
    recs = [(r.levelno, r.getMessage()) for r in _records(caplog)]
    assert recs == [(logging.INFO, MODE_LINE % "dry")], "b03: %d records, not the one mode line" % len(recs)
    _identities(c)


@pytest.mark.parametrize("code", ("42P01", "PGRST205"))
def test_ck2b_p2_b04_dry_table_missing(monkeypatch, caplog, capsys, code):
    mod = _mod()
    _setup(monkeypatch, caplog, "true")
    fake = _Client(_tables(_products()), raise_on={KEYS: lambda: _PgErr(code)})
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b04: exit %r" % rc
    c = _line(mod, out)
    _want("b04", c, {"key_table_missing": 1, "rows_present": 0, "rows_to_insert": 6, "mode_apply": 0})
    assert fake.writes() == [], "b04: a write op"
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=keys absent (_PgErr)"], "b04: the warnings"
    _identities(c)
    _setup(monkeypatch, caplog, "apply")
    caplog.clear()
    fake = _Client(_tables(_products()), raise_on={KEYS: lambda: _PgErr(code)})
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2, "b04.apply: exit %r" % rc
    c = _line(mod, out)
    _want("b04.apply", c, {"key_table_missing": 1, "rows_present": 0, "rows_to_insert": 6, "mode_apply": 1,
                           "rows_sent": 0, "rows_inserted": 0, "write_failed": 0})
    assert fake.writes() == [], "b04.apply: a write op with the table missing"
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=keys absent (_PgErr)",
                                 "[KB_KEY_ROWS] apply refused: key table absent; nothing sent"], "b04.apply: the warnings"
    _identities(c)


def test_ck2b_p2_b05_other_read_errors(monkeypatch, caplog, capsys):
    mod = _mod()
    _setup(monkeypatch, caplog, "true")
    fake = _Client(_tables(_products()), raise_on={KEYS: lambda: _PgErr("42501")})
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2 and out == "", "b05.1: exit %r or a stdout line" % rc
    assert fake.writes() == [], "b05.1: a write op"
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=keys failed (_PgErr)"], "b05.1: the warnings"
    caplog.clear()
    fake = _Client(_tables(_products()), raise_on={PRODUCTS: RuntimeError})
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2 and out == "", "b05.2: exit %r or a stdout line" % rc
    assert fake.selects(KEYS) == [], "b05.2: the key table read after a failed product read"
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=products failed (RuntimeError)"], "b05.2: the warnings"


def test_ck2b_p2_b06_apply_inserts_missing_only(monkeypatch, caplog, capsys):
    mod = _mod()
    _setup(monkeypatch, caplog, "apply")
    p = _products()
    present = [
        _row(p[0]["id"], "keyed", KEY0, PFX0),                # (a) P0 exactly as built
        _row(p[3]["id"], "no_core"),                          # (b) P3, changed
        _row(p[1]["id"], "keyed", KEY0, PFX0, version="k1"),  # (c) P1 of another key version
        _row(UNREAD_ID, "no_core"),                           # (d) a product not read
    ]
    fake = _Client(_tables(p, present))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b06: exit %r" % rc
    c = _line(mod, out)
    _want("b06", c, {"rows_present": 3, "rows_present_same": 1, "rows_present_changed": 1,
                     "rows_present_unread": 1, "rows_to_insert": 4, "rows_sent": 4, "rows_inserted": 4,
                     "rows_insert_ignored": 0, "mode_apply": 1, "write_failed": 0})
    writes = fake.writes()
    assert len(writes) == 1, "b06: %d write ops, not one" % len(writes)
    w = writes[0]
    assert (w["table"], w["op"]) == (KEYS, "upsert"), "b06: the write is not an upsert of the key table"
    assert w["kwargs"] == {"on_conflict": "product_id,key_version", "ignore_duplicates": True}, "b06: kwargs"
    want = sorted((_expected_row(r) for r in (p[1], p[2], p[4], p[5])), key=_pid)
    assert w["payload"] == want, "b06: the batch is not P1, P2, P4, P5 in product_id order"
    assert all(set(r) == set(FIVE) for r in w["payload"]), "b06: a sent row without exactly the five keys"
    stored = {(r["product_id"], r["key_version"]): r for r in fake.tables[KEYS]}
    for n, r in enumerate(present[1:]):
        assert stored.get((r["product_id"], r["key_version"])) == r, "b06: present row %d changed" % (n + 1)
    assert {o["op"] for o in fake.ops} <= {"select", "upsert"}, "b06: an op that is not select or upsert"
    _identities(c)


def test_ck2b_p2_b07_second_apply_sends_nothing(monkeypatch, caplog, capsys):
    mod = _mod()
    _setup(monkeypatch, caplog, "apply")
    fake = _Client(_tables(_products()))
    rc1, out1, _err = _run(mod, capsys, [], fake)
    c1 = _line(mod, out1)
    before, since = copy.deepcopy(fake.tables[KEYS]), len(fake.ops)
    rc2, out2, _err = _run(mod, capsys, [], fake)
    c2 = _line(mod, out2)
    assert (rc1, rc2) == (0, 0), "b07: exits %r" % ((rc1, rc2),)
    _want("b07", c2, {"rows_present": 6, "rows_present_same": 6, "rows_to_insert": 0, "rows_sent": 0})
    assert [o for o in fake.ops[since:] if o["op"] != "select"] == [], "b07: a write op in the second run"
    assert fake.tables[KEYS] == before, "b07: the key table moved in the second run"
    _identities(c1)
    _identities(c2)


@pytest.mark.parametrize("reason", REASONS_058)
def test_ck2b_p2_b08_outcomes_as_the_table_wants(monkeypatch, caplog, capsys, reason):
    mod = _mod()
    kp = _kp()
    _setup(monkeypatch, caplog, "apply")
    # (i) the six invented rows, sent as the table wants them
    p = _products()
    fake = _Client(_tables(p))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b08.i: exit %r" % rc
    _line(mod, out)
    sent = _sent(fake)
    assert sorted(sent, key=_pid) == sorted((_expected_row(r) for r in p), key=_pid), "b08.i: the sent rows"
    assert all(_table_ok(r) for r in sent), "b08.i: a sent row that 058 refuses"
    # (ii) every reason of 058's list is written as itself
    assert REASONS_058 == tuple(kp.REASONS), "b08.ii: the parser's REASONS moved"
    monkeypatch.setattr(kp, "parse_listing", lambda *args, **kwargs: kp.Parsed(ok=False, reason=reason))
    fake = _Client(_tables(p[:1]))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b08.ii: exit %r" % rc
    c = _line(mod, out)
    assert _sent(fake) == [_row(p[0]["id"], reason)], "b08.ii: the sent row of the refusal"
    assert c["refused_" + reason] == 1, "b08.ii: the refusal's count"


def test_ck2b_p2_b09_unknown_reason_never_fault(monkeypatch, caplog, capsys):
    mod = _mod()
    kp = _kp()
    real = kp.parse_listing
    for n, later in enumerate(("later_reason", None)):
        _setup(monkeypatch, caplog, "apply")
        p = _products()

        def parse(*args, _later=later, _p3=(p[3]["brand"], p[3]["name"]), **kwargs):
            if args[:2] == _p3:
                return kp.Parsed(ok=False, reason=_later)
            return real(*args, **kwargs)

        monkeypatch.setattr(kp, "parse_listing", parse)
        fake = _Client(_tables(p))
        rc, out, _err = _run(mod, capsys, [], fake)
        assert rc == 0, "b09.%d: exit %r" % (n, rc)
        c = _line(mod, out)
        _want("b09.%d" % n, c, {"skipped_unknown_reason": 1, "refused_fault": 0, "refused_placeholder": 0})
        assert p[3]["id"] not in {_pid(r) for r in _sent(fake)}, "b09.%d: the unknown reason was sent" % n


def test_ck2b_p2_b10_call_form(monkeypatch, caplog, capsys):
    mod = _mod()
    kp = _kp()
    _setup(monkeypatch, caplog, "true")
    calls = []

    def spy(name, fn):
        def inner(*args, **kwargs):
            result = fn(*args, **kwargs)
            calls.append((name, args, kwargs, result))
            return result
        return inner

    monkeypatch.setattr(kp, "parse_listing", spy("parse", kp.parse_listing))
    monkeypatch.setattr(kp, "store_product_key", spy("key", kp.store_product_key))
    monkeypatch.setattr(kp, "store_key_prefix", spy("prefix", kp.store_key_prefix))
    p = _products()
    fake = _Client(_tables(p))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b10: exit %r" % rc
    c = _line(mod, out)
    inputs = {(r["brand"], r["name"]) for r in p}
    parses = [x for x in calls if x[0] == "parse"]
    assert len(parses) == 6, "b10: %d parser calls, not one per row" % len(parses)
    assert all(args in inputs and kwargs == {} for _n, args, kwargs, _r in parses), "b10: a parser call form"
    last = None
    for n, (name, args, kwargs, result) in enumerate(calls):
        if name == "parse":
            last = result
            continue
        assert kwargs == {} and len(args) == 1, "b10: call %d (%s) form" % (n, name)
        assert args[0] is last, "b10: call %d (%s) not given the row's own Parsed" % (n, name)
    assert len([x for x in calls if x[0] == "key"]) == len(parses), "b10: store_product_key not once per row"
    assert len([x for x in calls if x[0] == "prefix"]) == c["keyed"] == 2, "b10: store_key_prefix count"


def test_ck2b_p2_b11_bad_rows_never_sent(monkeypatch, caplog, capsys):
    mod = _mod()
    kp = _kp()
    real = kp.parse_listing
    for value, apply in (("true", 0), ("apply", 1)):
        _setup(monkeypatch, caplog, value)
        seen = []

        def parse(*args, **kwargs):
            seen.append(args)
            return real(*args, **kwargs)

        monkeypatch.setattr(kp, "parse_listing", parse)
        p0 = _products()[0]
        fake = _Client(_tables([p0] + _b11_rows()))
        rc, out, _err = _run(mod, capsys, [], fake)
        assert rc == 0, "b11.%d: exit %r" % (apply, rc)
        c = _line(mod, out)
        _want("b11.%d" % apply, c, {"rows_read": 9, "skipped_bad_id": 5, "skipped_not_text": 2,
                                    "skipped_duplicate_id": 1, "keyed": 1, "mode_apply": apply})
        assert seen == [(TH, "Ember Nine EDP")], "b11.%d: %d parser calls, not P0's one" % (apply, len(seen))
        batches = [o["payload"] for o in _upserts(fake)]
        assert batches == ([[_expected_row(p0)]] if apply else []), "b11.%d: the batches" % apply
        _identities(c)


def test_ck2b_p2_b12_failed_batch(monkeypatch, caplog, capsys):
    mod = _mod()
    _setup(monkeypatch, caplog, "apply")
    rows = [{"id": "fragrances|testhouse|ember-nine-%03d|EDP" % i, "brand": TH, "name": "Ember Nine EDP"}
            for i in range(250)]
    fake = _Client(_tables(rows), fail_write_at=2)
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2, "b12.1: exit %r" % rc
    c = _line(mod, out)
    _want("b12.1", c, {"write_failed": 1, "rows_to_insert": 250, "rows_sent": 100, "rows_inserted": 100})
    assert len(_upserts(fake)) == 2, "b12.1: %d upsert ops, not two" % len(_upserts(fake))
    assert len(fake.tables[KEYS]) == 100, "b12.1: %d stored rows" % len(fake.tables[KEYS])
    assert _warnings(caplog) == ["[KB_KEY_ROWS] write failed (RuntimeError)"], "b12.1: the warnings"
    _identities(c)
    fake.fail_write_at = None
    since = len(fake.ops)
    caplog.clear()
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b12.2: exit %r" % rc
    c = _line(mod, out)
    _want("b12.2", c, {"rows_present_same": 100, "rows_to_insert": 150, "rows_sent": 150,
                       "rows_inserted": 150, "write_failed": 0})
    assert len(_upserts(fake, since)) == 2, "b12.2: %d upsert ops, not two" % len(_upserts(fake, since))
    assert len(fake.tables[KEYS]) == 250, "b12.2: %d stored rows" % len(fake.tables[KEYS])
    _identities(c)


def test_ck2b_p2_b13_no_text_in_any_output(monkeypatch, caplog, capsys):
    mod = _mod()
    rows = [
        {"id": "fragrances|testhouse|velquarin-nine|EDP", "brand": TH, "name": "Velquarin Nine EDP"},
        {"id": "fragrances|velquarin|velquarin-copy|EDP", "brand": "Velquarin",
         "name": "Velquarin Nine EDP" + EN_DASH + " by Testoil Works"},
        {"id": "velquarin-ck2b-p24", "brand": "Velquarin", "name": "Velquarin Nine EDP"},
        {"id": "fragrances|testhouse|velquarin-no-name|-", "brand": "Velquarin", "name": 7},
    ]
    cases = (("true", {}, None, 0), ("apply", {}, None, 0), ("apply", {}, 1, 2),
             ("true", {KEYS: RuntimeError}, None, 2))
    for n, (value, raise_on, fail_at, want_rc) in enumerate(cases):
        _setup(monkeypatch, caplog, value)
        caplog.clear()
        fake = _Client(_tables(rows), raise_on=raise_on, fail_write_at=fail_at)
        rc, out, err = _run(mod, capsys, [], fake)
        assert rc == want_rc, "b13.%d: exit %r" % (n, rc)
        text = "\n".join([out, err] + [r.getMessage() for r in caplog.records])
        assert MARKER not in text.lower(), "b13.%d: the marker in an output" % n
        assert not [r for r in rows if r["id"] in text], "b13.%d: an id in an output" % n


def test_ck2b_p2_b14_identities(monkeypatch, caplog, capsys):
    mod = _mod()
    p = _products()
    present = [_row(p[3]["id"], "no_core"), _row(UNREAD_ID, "no_core")]
    for value, apply in (("true", 0), ("apply", 1)):
        _setup(monkeypatch, caplog, value)
        fake = _Client(_tables(p + _b11_rows(), present))
        rc, out, _err = _run(mod, capsys, [], fake)
        assert rc == 0, "b14.%d: exit %r" % (apply, rc)
        c = _line(mod, out)
        _identities(c)
        _want("b14.%d" % apply, c, {"refused_not_text": 0, "rows_present_changed": 1, "rows_present_unread": 1,
                                    "mode_apply": apply})
        bad = dict(c)
        bad["skipped_bad_id"] += 1
        try:
            _identities(bad)
        except AssertionError:
            pass
        else:
            raise AssertionError("b14.%d: the identities missed a raised skipped_bad_id" % apply)


def test_ck2b_p2_b15_paging_and_bound(monkeypatch, caplog, capsys):
    mod = _mod()
    common = _common()
    _setup(monkeypatch, caplog, "true")
    monkeypatch.setattr(common, "PAGE_SIZE", 2)
    products = _products()[:5]
    present = [_row("fragrances|testhouse|quelssan-%d|EDP" % i, "no_core") for i in range(3)]
    fake = _Client(_tables(products, present))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b15.1: exit %r" % rc
    c = _line(mod, out)
    _want("b15.1", c, {"rows_read": 5, "rows_present": 3, "rows_present_unread": 3})
    pages = fake.selects(PRODUCTS)
    assert [o["rng"] for o in pages] == [(0, 1), (2, 3), (4, 5)], "b15.1: the product pages"
    assert all(o["orders"] == [("id", False)] for o in pages), "b15.1: a product page not ordered once by id"
    pages = fake.selects(KEYS)
    assert [o["rng"] for o in pages] == [(0, 1), (2, 3)], "b15.1: the key pages"
    assert all(o["orders"] == [("product_id", False)] for o in pages), "b15.1: a key page not ordered once"
    assert all(o["filters"] == [("eq", ["key_version", "k3"])] for o in pages), "b15.1: a key page filter"
    _setup(monkeypatch, caplog, "apply")
    monkeypatch.setattr(common, "MAX_PAGES", 2)
    caplog.clear()
    fake = _Client(_tables(products, present))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2 and out == "", "b15.2: exit %r or a stdout line at the bound" % rc
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=products truncated rows=4"], "b15.2: the warnings"
    assert fake.writes() == [], "b15.2: a write op at the bound"
    caplog.clear()
    keys4 = [_row("fragrances|testhouse|quelssan-%d|EDP" % i, "no_core") for i in range(4)]
    fake = _Client(_tables(products[:3], keys4))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2 and out == "", "b15.3: exit %r or a stdout line at the key bound" % rc
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=keys truncated rows=4"], "b15.3: the warnings"
    assert fake.writes() == [], "b15.3: a write op at the key bound"


def test_ck2b_p2_b16_script_text():
    mod = _mod()
    kp = _kp()
    data = _repo_bytes(SCRIPT_REL)
    assert all(b < 128 for b in data), "b16: a non-ASCII byte"
    assert b"\r" not in data, "b16: a CR"
    text = data.decode("ascii")
    assert ("fet" + "cher") not in text.lower(), "b16: the census word"
    for word in D04_CLIENTS:
        assert not re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % word, text, re.I), "b16: a client word"
    assert text.count(KEYS) == 1, "b16: the table named %d times" % text.count(KEYS)
    assert [ln.strip() for ln in text.splitlines() if KEYS in ln] == ['KEY_TABLE = "%s"' % KEYS], "b16: line"
    tree = ast.parse(text)
    kb = {node.value for node in ast.walk(tree)
          if isinstance(node, ast.Constant) and isinstance(node.value, str)
          and re.fullmatch(r"kb_[a-z0-9_]+", node.value)}
    assert kb == {KEYS, "kb_key_backfill"}, "b16: the kb_ literals"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + [a.name for a in node.names]
        else:
            continue
        assert not [x for x in names if "kb_service" in x], "b16: an import naming kb_service"
    tops = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            tops |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            tops.add((node.module or "").split(".")[0])
    assert tops <= TOP_IMPORTS, "b16: module-level imports %s" % sorted(tops - TOP_IMPORTS)
    inside = {id(sub) for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
              for sub in ast.walk(fn)}
    late = [node for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("app.services")]
    assert all(id(node) in inside for node in late), "b16: an app.services import outside a function"
    assert tuple(mod.COUNT_KEYS) == COUNT_KEYS and len(COUNT_KEYS) == 33, "b16: COUNT_KEYS"
    raw = (ROOT / MIG_REL).read_text(encoding="utf-8")
    assert tuple(mod.TABLE_OUTCOMES) == _outcomes(raw), "b16: TABLE_OUTCOMES differs from 058's list"
    assert tuple(mod.TABLE_OUTCOMES[3:]) == REASONS_058 == tuple(kp.REASONS), "b16: the reasons"
    assert mod.KEY_COLUMNS == "product_id,outcome,store_key,key_prefix", "b16: KEY_COLUMNS"
    assert mod.ON_CONFLICT == "product_id,key_version", "b16: ON_CONFLICT"


def test_ck2b_p2_b18_no_client_exits_two(monkeypatch, caplog, capsys):
    mod = _mod()
    cases = (("true", "dry", _Factory(None), "RuntimeError"),
             ("apply", "apply", _Factory(None), "RuntimeError"),
             ("true", "dry", _RaisingFactory(), "KeyError"))
    for n, (value, mode, factory, type_name) in enumerate(cases):
        tag = "b18.%d.%s" % (n, mode)
        factory = _setup(monkeypatch, caplog, value, factory)
        caplog.clear()
        rc, out, _err = _run(mod, capsys, [], None)
        assert rc == 2 and out == "", "%s: exit %r or a stdout line" % (tag, rc)
        assert factory.calls == 1, "%s: the factory called %d times" % (tag, factory.calls)
        recs = [(r.name, r.levelno, r.getMessage()) for r in _records(caplog)]
        want = [("kb_key_backfill", logging.INFO, MODE_LINE % mode),
                ("kb_seed_common", logging.WARNING, NO_CLIENT_LINE % type_name)]
        assert recs == want, "%s: %d records" % (tag, len(recs))


# ---------------------------------------------------------------------------
# a pack whose title does not say so: "Ember Nine 24 ml" at exactly twice the price of the 12 ml
# bottle. A bottle's key holds no price, so the script reads the offers and holds the row out.
# ---------------------------------------------------------------------------

ONE, TWO, COPY = (P_ROWS[n][0] for n in (0, 1, 2))  # ONE and TWO have one key, COPY has none
OTHER = "fragrances|testhouse|ember-ten|EDP"         # a key of its own
TOILETTE = "fragrances|testhouse|ember-nine|EDT"     # its key differs in the strength alone
SINGLE, PACK = _offer(ONE, 12, 7.25), _offer(TWO, 24, 14.5)


def _held_products():
    return _products() + [{"id": OTHER, "brand": TH, "name": "Ember Ten EDP"},
                          {"id": TOILETTE, "brand": TH, "name": "Ember Nine EDT"}]


def test_ck2b_p2_b19_the_write_skips_an_unsaid_pack(monkeypatch, caplog, capsys):
    mod = _mod()
    p = _products()
    for value, apply in (("true", 0), ("apply", 1)):
        _setup(monkeypatch, caplog, value)
        fake = _Client(_tables(p, offers=[SINGLE, PACK]))
        rc, out, _err = _run(mod, capsys, [], fake)
        assert rc == 0, "b19.%d: exit %r" % (apply, rc)
        c = _line(mod, out)
        _want("b19.%d" % apply, c, {"keyed": 2, "join_rows": 2, "rows_held_out": 1, "rows_to_insert": 5,
                                    "rows_sent": 5 * apply, "mode_apply": apply})
        want = {r["id"] for r in p} - {TWO} if apply else set()
        assert {_pid(r) for r in _sent(fake)} == want, "b19.%d: the sent rows" % apply
        _identities(c)


def test_ck2b_p2_b19b_the_next_run_skips_it_too(monkeypatch, caplog, capsys):
    """The single bottle's row stands in the table by then."""
    mod = _mod()
    _setup(monkeypatch, caplog, "apply")
    fake = _Client(_tables(_products(), [_row(ONE, "keyed", KEY0, PFX0)], [SINGLE, PACK]))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b19b: exit %r" % rc
    c = _line(mod, out)
    _want("b19b", c, {"rows_present_same": 1, "rows_present_pack": 0, "rows_held_out": 1, "rows_sent": 4})
    assert TWO not in {_pid(r) for r in _sent(fake)}, "b19b: the pack was sent"
    _identities(c)


@pytest.mark.parametrize("case, offers, held", (
    ("one row sells both sizes", [SINGLE, _offer(ONE, 24, 14.5)], {ONE}),
    ("the larger one is read first", [PACK, SINGLE], {TWO}),
    ("three times, with decimals", [_offer(ONE, 10, 1.1), _offer(TWO, 30, 3.3)], {TWO}),
    ("three times, with three decimals", [_offer(ONE, 10, 1.125), _offer(TWO, 30, 3.375)], {TWO}),
    ("an older price counts too", [_offer(ONE, 12, 8), SINGLE, PACK], {TWO}),
    ("an older price behind it", [SINGLE, _offer(ONE, 12, 8), PACK], {TWO}),
    ("beside a price that fits nothing", [SINGLE, _offer(TWO, 50, 20), PACK], {TWO}),
    ("ten times", [_offer(ONE, 10, 1), _offer(TWO, 100, 10)], {TWO}),
    ("two list prices", [_offer(ONE, 12, 7.25, kind="list"), _offer(TWO, 24, 14.5, kind="list")], {TWO}),
    ("two sale prices", [_offer(ONE, 12, 7.25, kind="sale"), _offer(TWO, 24, 14.5, kind="sale")], {TWO}),
    ("one price of an unknown kind", [_offer(ONE, 12, 7.25, kind="list"), PACK], {TWO}),
    ("a list price beside a sale price", [_offer(ONE, 12, 7.25, kind="sale"), _offer(TWO, 24, 14.5, kind="list")], set()),
    ("a sale price beside a list price", [_offer(ONE, 12, 7.25, kind="list"), _offer(TWO, 24, 14.5, kind="sale")], set()),
    ("sizes that are none", [_offer(ONE, 0, 7.25), _offer(ONE, chr(178), 7.25), PACK], set()),
    ("two strengths", [SINGLE, _offer(TOILETTE, 24, 14.5)], set()),
    ("in two shops", [SINGLE, PACK, _offer(ONE, 12, 5, "shop-b.example"), _offer(TWO, 24, 10, "shop-b.example")],
     {TWO}),
    ("in one shop of three", [SINGLE, _offer(TWO, 24, 10.5), _offer(ONE, 12, 5, "shop-b.example"),
                               _offer(TWO, 24, 10, "shop-b.example"), _offer(ONE, 24, 9, "shop-c.example")], {TWO}),
    ("both rows", [SINGLE, _offer(ONE, 36, 21.75), PACK], {ONE, TWO}),
    ("almost twice the price", [SINGLE, _offer(TWO, 24, 14.499)], set()),
    ("a little over twice the price", [SINGLE, _offer(TWO, 24, 14.501)], set()),
    ("twice the price, not the size", [_offer(ONE, 30, 10), _offer(TWO, 50, 20)], {TWO}),
    ("twice the size at three times the price", [SINGLE, _offer(TWO, 24, 21.75)], {TWO}),
    ("two and a half times", [_offer(ONE, 30, 4), _offer(TWO, 75, 10)], set()),
    ("two and a half times the size at twice the price", [_offer(ONE, 30, 4), _offer(TWO, 75, 8)], {TWO}),
    ("both sizes at one price", [SINGLE, _offer(TWO, 24, 7.25)], set()),
    ("one size at two prices", [SINGLE, _offer(TWO, 12, 14.5)], set()),
    ("one size at one price", [SINGLE, _offer(TWO, 12, 7.25)], set()),
    ("the larger one costs half", [_offer(ONE, 12, 14.5), _offer(TWO, 24, 7.25)], set()),
    ("two shops", [SINGLE, _offer(TWO, 24, 14.5, "shop-b.example")], set()),
    ("two currencies", [SINGLE, _offer(TWO, 24, 14.5, currency="AED")], set()),
    ("two keys", [SINGLE, _offer(OTHER, 24, 14.5)], set()),
    ("the larger one states no size", [SINGLE, _offer(TWO, "-", 14.5)], set()),
    ("the smaller one states no size", [_offer(ONE, "-", 7.25), PACK], set()),
    ("a row without a key", [_offer(COPY, 12, 7.25), _offer(COPY, 24, 14.5)], set()),
    ("a product that was not read", [_offer(UNREAD_ID, 12, 7.25), _offer(UNREAD_ID, 24, 14.5)], set()),
))
def test_ck2b_p2_b20_what_is_held_out(monkeypatch, caplog, capsys, case, offers, held):
    mod = _mod()
    _setup(monkeypatch, caplog, "apply")
    p = _held_products()
    fake = _Client(_tables(p, offers=offers))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0, "b20: exit %r (%s)" % (rc, case)
    c = _line(mod, out)
    assert {r["id"] for r in p} - {_pid(r) for r in _sent(fake)} == held, "b20: %s" % case
    assert c["rows_held_out"] == len(held), "b20: the count (%s)" % case
    _identities(c)


@pytest.mark.parametrize("row", ((TWO, "keyed", KEY0, PFX0), (TWO, "copy_waits")))
def test_ck2b_p2_b21_a_pack_whose_row_is_in_the_table(monkeypatch, caplog, capsys, tmp_path, row):
    """It is not held out, for this script never deletes; it is counted and listed with a mark."""
    mod = _mod()
    _setup(monkeypatch, caplog, "apply")
    fake = _Client(_tables(_products(), [_row(*row)], [SINGLE, PACK, _offer(ONE, 36, 21.75)]))
    rc, out, _err = _run(mod, capsys, ["--held-out", str(tmp_path / "held.txt")], fake)
    assert rc == 0, "b21: exit %r" % rc
    c = _line(mod, out)
    _want("b21", c, {"rows_present": 1, "rows_present_pack": 1, "rows_held_out": 1, "rows_sent": 4})
    found = [json.loads(line) for line in (tmp_path / "held.txt").read_text(encoding="utf-8").splitlines()]
    assert [(pair["product_id"], pair["row_present"]) for pair in found] == [(ONE, False), (TWO, True)], "b21: the list"
    _identities(c)


def test_ck2b_p2_b22_the_list_for_a_person(monkeypatch, caplog, capsys, tmp_path):
    """--held-out writes the pairs of offers to a new file, never over one. No other output names them."""
    mod = _mod()
    offers = [PACK, SINGLE, _offer(ONE, 36, 21.75), _offer(OTHER, 24, 14.5)]
    small = {"of_product_id": ONE, "of_size_ml": 12, "of_amount": 7.25, "of_list_vs_sale": "unknown",
             "of_last_seen": "2026-12-23T09:07:00Z", "of_canonical_url": "https://shop-a.example/p/ember-nine-12"}
    want = [
        {"shop": "shop-a.example", "currency": "BHD", "product_id": ONE, "size_ml": 36, "amount": 21.75,
         "list_vs_sale": "unknown", "last_seen": "2026-12-23T09:01:00Z",
         "canonical_url": "https://shop-a.example/p/ember-nine-36", **small, "row_present": False},
        {"shop": "shop-a.example", "currency": "BHD", "product_id": TWO, "size_ml": 24, "amount": 14.5,
         "list_vs_sale": "unknown", "last_seen": "2026-12-23T09:04:00Z",
         "canonical_url": "https://shop-a.example/p/nine-ember-24", **small, "row_present": False},
    ]
    for value in ("true", "apply"):
        _setup(monkeypatch, caplog, value)
        caplog.clear()
        path = tmp_path / value
        fake = _Client(_tables(_held_products(), offers=offers))
        rc, out, err = _run(mod, capsys, ["--held-out", str(path)], fake)
        assert rc == 0, "b22.%s: exit %r" % (value, rc)
        assert _line(mod, out)["rows_held_out"] == 2, "b22.%s: the count" % value
        text = path.read_text(encoding="utf-8")
        assert [json.loads(line) for line in text.splitlines()] == want, "b22.%s: the list" % value
        said = "\n".join([out, err] + [r.getMessage() for r in caplog.records])
        for name in ("ember", "shop-a", str(path)):
            assert name not in said, "b22.%s: a name in an output" % value
        # a list that stands there, a folder that does not and no name at all: nothing is sent
        for other, kind in ((path, "FileExistsError"), (tmp_path / "none" / "x", "FileNotFoundError"), ("", "FileNotFoundError")):
            caplog.clear()
            fake = _Client(_tables(_held_products(), offers=offers))
            rc, out, _err = _run(mod, capsys, ["--held-out", str(other)], fake)
            assert rc == 2 and out == "", "b22.%s: exit %r or a stdout line (%s)" % (value, rc, kind)
            assert fake.writes() == [] and path.read_text(encoding="utf-8") == text, "b22.%s: a write" % value
            assert _warnings(caplog) == ["[KB_KEY_ROWS] held-out list failed (%s)" % kind], "b22.%s" % value


def test_ck2b_p2_b22b_the_first_dry_run(monkeypatch, caplog, capsys, tmp_path):
    """The key table does not stand yet: the pairs are found and listed all the same."""
    mod = _mod()
    _setup(monkeypatch, caplog, "true")
    fake = _Client(_tables(_products(), offers=[SINGLE, PACK]), raise_on={KEYS: lambda: _PgErr("42P01")})
    rc, out, _err = _run(mod, capsys, ["--held-out", str(tmp_path / "held.txt")], fake)
    assert rc == 0, "b22b: exit %r" % rc
    c = _line(mod, out)
    _want("b22b", c, {"key_table_missing": 1, "rows_present_pack": 0, "rows_held_out": 1, "rows_to_insert": 5})
    assert len((tmp_path / "held.txt").read_text(encoding="utf-8").splitlines()) == 1, "b22b: the list"
    _identities(c)


def test_ck2b_p2_b23_the_offer_read(monkeypatch, caplog, capsys):
    mod = _mod()
    common = _common()
    _setup(monkeypatch, caplog, "apply")
    monkeypatch.setattr(common, "PAGE_SIZE", 2)
    offers = [_offer(OTHER, 50, 20), _offer(OTHER, 100, 30), SINGLE, _offer(COPY, 50, 20), PACK]
    fake = _Client(_tables(_held_products(), offers=offers))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 0 and _line(mod, out)["rows_held_out"] == 1, "b23.1: exit %r or the count" % rc
    pages = [(o["columns"], o["filters"], o["orders"], o["rng"]) for o in fake.selects(OFFERS)]
    columns = "variant_id,merchant_id,observed_currency,amount,list_vs_sale,last_seen,canonical_url"
    assert pages == [(columns, [], [("id", False)], rng) for rng in ((0, 1), (2, 3), (4, 5))], "b23.1: the pages"
    caplog.clear()
    fake = _Client(_tables(_products(), offers=offers), raise_on={OFFERS: RuntimeError})
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2 and out == "" and fake.writes() == [], "b23.2: exit %r, a stdout line or a write" % rc
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=offers failed (RuntimeError)"], "b23.2: the warnings"
    caplog.clear()
    monkeypatch.setattr(common, "MAX_PAGES", 2)
    fake = _Client(_tables(_products()[:3], offers=offers))
    rc, out, _err = _run(mod, capsys, [], fake)
    assert rc == 2 and out == "" and fake.writes() == [], "b23.3: exit %r, a stdout line or a write" % rc
    assert _warnings(caplog) == ["[KB_KEY_ROWS] read=offers truncated rows=4"], "b23.3: the warnings"


def test_ck2b_p2_b24_the_reviewed_rows_are_sent(monkeypatch, caplog, capsys, tmp_path):
    """A person has read them: they are no packs. They leave the list, and the others stay held out."""
    mod = _mod()
    _setup(monkeypatch, caplog, "apply")
    offers = [SINGLE, PACK, _offer(OTHER, 12, 7.25), _offer(OTHER, 24, 14.5)]
    done = tmp_path / "read.txt"
    done.write_text("\n%s\n%s\n" % (TWO, COPY), encoding="utf-8")
    fake = _Client(_tables(_held_products(), offers=offers))
    argv = ["--reviewed", str(done), "--held-out", str(tmp_path / "held.txt")]
    rc, out, _err = _run(mod, capsys, argv, fake)
    assert rc == 0, "b24: exit %r" % rc
    assert _line(mod, out)["rows_held_out"] == 1, "b24: the count"
    assert {r["id"] for r in _held_products()} - {_pid(r) for r in _sent(fake)} == {OTHER}, "b24: the sent rows"
    found = [json.loads(line) for line in (tmp_path / "held.txt").read_text(encoding="utf-8").splitlines()]
    assert [pair["product_id"] for pair in found] == [OTHER], "b24: the list"


def test_ck2b_p2_b25_where_the_two_files_may_stand(monkeypatch, caplog, capsys, tmp_path):
    """Not in the repository, for they name products; and a file of --reviewed must be there. The folder
    "none" does not stand there: a script without the check leaves no file behind."""
    mod = _mod()
    here = Path(mod.__file__).resolve()
    _setup(monkeypatch, caplog, "apply")
    for argv, said in ((["--held-out", str(here.parents[1] / "none" / "x")], "outside the repository"),
                       (["--held-out", str(here.parent / "none" / "x")], "outside the repository"),
                       (["--reviewed", str(here)], "outside the repository"),
                       (["--reviewed", str(tmp_path / "none")], "FileNotFoundError")):
        fake = _Client(_tables(_products()))
        with pytest.raises(SystemExit) as stop:
            mod.main(argv, client=fake)
        assert stop.value.code == 2 and fake.ops == [], "b25: %r" % argv
        assert said in capsys.readouterr().err, "b25: %r" % argv


# ---------------------------------------------------------------------------
# CONTROL row: green at main
# ---------------------------------------------------------------------------

def test_ck2b_p2_b17_no_job_watches_area():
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
