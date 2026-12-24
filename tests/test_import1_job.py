"""IMPORT-1 step 3: the import job, off and dry (scripts/cron_kb_import.py)
and its deploy file (railway.kbimport.json).

RED rows (jNN) fail at base on an AssertionError inside their body: the job's module is
reached through ``_job()`` (find_spec and an assertion), its source through
``_job_source()``, the deploy file through ``_deploy()``. CONTROL rows (kNN) hold at
base and after the change: the plan module's names, the client version pins, the other
deploy files' watch lists, the dry-run file's deploy row, and the store client's own
request builder run with its transport replaced in memory (no socket is opened and no
byte leaves the process: the built request is read where it would be sent).
k23 and k47 to k52 are named like them and are no control rows: they fail without the
change (the lists the job writes itself, the shape of a shop's newest offer, two reads
past their first page).

The job is driven through ``main(argv, client=...)`` with a store stand-in held in
memory: it records every call, answers reads from invented tables, and RAISES on every
write (insert, upsert, update, delete, any rpc but the size reading, a storage upload,
update, move, copy or remove). A stand-in row may hold ``ANY`` in a column whose
value the row does not assert: it then matches the value a read asks for and is
answered with it (a read that does not filter that column gets the value an earlier
read of the same run asked for); an ``in`` with an empty list never matches it. A row
may also queue a table's answers one read at a time, answer a table oddly or change
the size answer.
A row may hold ``_size_of(host)`` as a size: it stands for the size that the run's
record of that shop plans (learned from the first read that names both the size and
the shop) and is left out of every answer until then.
A read that names the shop by ``eq`` and one size alone by ``in`` names that pair too.
A read that names the shop by ``eq`` and a list of sizes by ``in`` is refused when it
does not ask for the columns that tell its rows' pairs apart.
A row may cap the rows the stand-in answers one request from its own tables (never a
queued or an odd answer); the stand-in keeps how many rows it answered each request.
A list filter is read back from its text as it is sent, by the store's own grammar of
a list; a list whose text does not read is refused.

One autouse fixture loads the app before any row's own set-up and clears the job's
switch and every knob it reads; each row sets what it needs through monkeypatch. Every
row is one function; a row that tries several values loops inside its body.

Every host is invented under example.test; brands and titles are invented. No row opens
a socket; nothing is written outside tmp_path. Pure ASCII, LF.
"""

from __future__ import annotations

import ast
import dataclasses
import fnmatch
import functools
import gzip
import hashlib
import importlib
import importlib.metadata
import importlib.util
import inspect
import json
import logging
import os
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JOB = "scripts.cron_kb_import"
JOB_REL = "scripts/cron_kb_import.py"
DEPLOY_REL = "railway.kbimport.json"
TEST_REL = "tests/test_import1_job.py"
SEED_DEPLOY = "railway.kbseed.json"
FLAG = "ENABLE_KB_IMPORT"
PREFIX = "[KB_IMPORT]"
JOB_LOGGER = "cron_kb_import"
WATCH = [
    "scripts/cron_kb_import.py",
    "scripts/kb_import_record.py",
    "scripts/kb_import_judge.py",
    "scripts/kb_import_categories.py",
    "scripts/kb_import_plan.py",
    "scripts/kb_seed_common.py",
    "railway.kbimport.json",
]
SOURCES = ("file", "held", "takedown", "clear", "reclose", "prune")
PINNED = "2.31.0"
NOW = datetime(2026, 11, 2, 6, 0, tzinfo=timezone.utc)
D4_NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
HOST = "alpha.example.test"
OTHER = "beta.example.test"
BUCKET = "bucket-one"
OBJECT = "drop-one.jsonl"
SAVE = "save-one.json"
GZ_OBJECT = OBJECT + ".gz"
TITLE = "Slate Meadow Eau de Parfum 100ml"
ANY = "*pair*"
SIZE_TAG = "*size:"
SIZE_ANSWER = {"records": 11, "held": 3, "bodies": 5, "closings_open": 2, "bytes": 7340}
OFF_WORDS = (None, "", "false", "0", "off", "dry", " FALSE ")
BAD_BYTES = ("abc", "0", "1048575", "1073741825", "inf", "-5")
OFF_LINE = "%s mode=off ENABLE_KB_IMPORT not set; skipping run"
APPLY_LINE = "%s mode=apply not built; refusing run"
MODE_LINE = "%s mode=%s source=%s"
TAKEN_DOWN_LINE = (
    "%s pairs_taken_down=%d: the outcome of these pairs assumes that the write"
    " removes the offer rows of their withdrawn or replaced staging rows first"
)
ALLOWED_LINE = (
    "%s a host added to KB_IMPORT_ALLOWED_HOSTS after this dry run moves the ticket:"
    " a second dry run follows such a change"
)
WARNING_FORMS = (
    r"knob refused \([A-Z_]+\)",
    r"store read failed \([A-Za-z_]+\)",
    r"source refused \([A-Za-z_]+\)",
    r"source too big",
    r"source unreadable \([a-z_]+\)",
    r"refused [a-z][a-z0-9_]*",
    r"mode=apply not built; refusing run",
    r"internal error \([A-Za-z_]+\)",
)
STORE_WRITES = ("insert", "upsert", "update", "delete")
STORAGE_WRITES = ("upload", "update", "move", "copy", "remove")
WRITING_FUNCTIONS = (
    "kb_import_lease_take",
    "kb_import_lease_renew",
    "kb_import_lease_give",
    "kb_import_clear_host",
    "kb_import_prune",
    "import1_write_records",
)
PLAN_NAMES = (
    "shop_stamps",
    "plan_outcomes",
    "outcome_counts",
    "own_row_ids",
    "after_rows",
    "d4_model_counts",
    "dry_ticket",
    "TICKET_KEYS",
)
PLAN_CALLS = PLAN_NAMES[:-1]
PLAN_MODULE = "scripts.kb_import_plan"
COUNT_KEYS = ("d4_known", "d4_pair_newer", "d4_pair_stands", "d4_outside_walk")
D4_KEYS = (
    "d4_sizes_shop_bound",
    "d4_sizes_row_bound",
    "d4_sizes_left_feed",
    "d4_prices_far",
    "d4_sizes_collide",
    "d4_card_prices_moved",
)
LOG_METHODS = ("debug", "info", "warning", "error")
STORE_URL = "http://store.example.test"
LEARNED = ("variant_id", "merchant_id", "product_id")
KEY_COLUMNS = ("id", "record_sha256")
CAP = 7
RULING = "w1"
ALONE = ("eq", "variant_id")
PAIR_OFFER_COLUMNS = ("id", "variant_id", "merchant_id")
PAIR_STAGED_COLUMNS = (
    "record_sha256",
    "observed_at",
    "write_state",
    "variant_id",
    "merchant_id",
)


# ---------------------------------------------------------------------------
# set-up: the app first, then a clean switch and clean knobs
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _app_first(monkeypatch):
    importlib.import_module("app.main")
    for name in list(os.environ):
        if name == FLAG or name.startswith("KB_IMPORT_"):
            monkeypatch.delenv(name, raising=False)
    yield


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _job():
    assert _present(JOB), "%s does not exist (the job is not built)" % JOB
    return importlib.import_module(JOB)


def _attr(mod, name):
    assert hasattr(mod, name), "%s.%s is missing" % (mod.__name__, name)
    return getattr(mod, name)


def _common():
    return importlib.import_module("scripts.kb_seed_common")


def _plan():
    return importlib.import_module(PLAN_MODULE)


def _judge():
    return importlib.import_module("scripts.kb_import_judge")


def _rec():
    return importlib.import_module("scripts.kb_import_record")


def _spf():
    return importlib.import_module("app.services.stored_price_fallback")


def _job_source():
    path = ROOT / JOB_REL
    assert path.is_file(), "%s does not exist (the job is not built)" % JOB_REL
    return path.read_text(encoding="utf-8")


def _deploy():
    path = ROOT / DEPLOY_REL
    assert path.is_file(), "%s does not exist (the job is not built)" % DEPLOY_REL
    return path.read_bytes()


def _env(monkeypatch, **values):
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _origin(host):
    return "https://" + host


def _size_of(host):
    return SIZE_TAG + host + "*"


# ---------------------------------------------------------------------------
# invented records and shop rows (the form of tests/test_import1_dry_run.py)
# ---------------------------------------------------------------------------


def _obj(
    host=HOST,
    listing="L1",
    seen=None,
    market="BH",
    method="open_page",
    size="100",
):
    seen = seen if seen is not None else NOW - timedelta(hours=1)
    return {
        "version": 1,
        "collector": {
            "name": "col_one",
            "run_id": "run-1",
            "tool": "tool one",
            "score": None,
        },
        "source": {
            "host": host,
            "url": _origin(host) + "/p/slate-meadow-" + listing.lower(),
            "market": market,
            "listing_id": listing,
            "variant_id": "V1",
        },
        "collection": {
            "method": method,
            "client_name": "TestReader/1.0",
            "identity": "named",
            "robots": "allow",
            "first_status": 200,
            "refusals_before": 0,
            "observed_at": _iso(seen),
            "evidence": {"file": "page-1.html", "sha256": "a" * 64},
        },
        "permission": {"terms": "allowed", "terms_url": None, "terms_read_at": None},
        "product": {
            "category_text": "Perfume",
            "title_text": TITLE,
            "brand_text": "Testhouse Alpha",
            "manufacturer_text": None,
        },
        "identifiers": {"gtin": None, "mpn": None, "sku": None},
        "variant": {
            "size_value": size,
            "size_unit": "ml",
            "pack_kind": "retail",
            "shade_text": None,
            "option_text": None,
        },
        "attributes": {},
        "offer": {
            "amount": "25.500",
            "list_amount": None,
            "currency": "BHD",
            "price_kind": "shelf",
            "price_seen_in": "both",
            "stock": "in_stock",
            "stock_seen_in": "visible",
        },
    }


def _refusal_line(host, moment, status=403):
    return {
        "version": 1,
        "refusal": {
            "collector": {"name": "col_one", "run_id": "run-1", "tool": "tool one"},
            "host": host,
            "url": _origin(host) + "/p/slate-meadow",
            "observed_at": _iso(moment),
            "first_status": status,
            "method": "open_page",
            "client_name": "TestReader/1.0",
            "identity": "named",
        },
    }


def _shop(host, now=NOW, **changes):
    out = {
        "host": host,
        "status": "live",
        "deny": False,
        "blocked_reason": None,
        "registry": [{"mechanism": "html_page", "currency": "BHD", "order": 1}],
        "robots": {
            "state": "allow",
            "origin": _origin(host),
            "fetched_at": _iso(now - timedelta(days=1)),
            "next_reread": _iso(now + timedelta(days=6)),
            "rules": {"qarenbot": [], "star": []},
            "rules_truncated": False,
        },
        "challenge": None,
        "tos": {"verdict": "allowed"},
        "currency_hint": "BHD",
        "country": "BH",
        "platform": None,
        "updated_at": None,
    }
    out.update(changes)
    return out


def _lines(objs):
    return b"\n".join(json.dumps(o).encode("utf-8") for o in objs) + b"\n"


# ---------------------------------------------------------------------------
# the store stand-in: records every call, answers reads, raises on every write
# ---------------------------------------------------------------------------


class WriteRefused(RuntimeError):
    """A write reached the store stand-in."""


def _cmp(left, right):
    if isinstance(left, bool) or isinstance(right, bool):
        return None
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return (left > right) - (left < right)
    if isinstance(left, str) and isinstance(right, str):
        return (left > right) - (left < right)
    return None


class _Answer:
    def __init__(self, data, count=None):
        self.data = data
        self.count = count


def _list_items(text):
    """A sent list's values as the store reads them: a quoted value with its
    backslash escapes, else the text up to the next comma; None when it does not
    read."""
    form = re.compile(r'"((?:[^"\\]|\\.)*)"(?=,|\Z)|([^,)]*)(?=,|\Z)', re.S)
    out, at = [], 0
    while at < len(text):
        found = form.match(text, at)
        if found is None:
            return None
        whole, bare = found.groups()
        plain = whole and re.sub(r"\\(.)", r"\1", whole, flags=re.S)
        out.append(bare if whole is None else plain)
        at = found.end() + 1
    return out


def _client_text(values):
    """The list the store client writes when it is handed the values themselves."""
    marked = ('"%s"' % v if re.search("[,:()]", v) else v for v in values)
    return "(%s)" % ",".join(marked)


class _Listed(list):
    """The values of a list filter, read back from the text that was sent; the text;
    and whether the job wrote it itself. A text that does not read is refused."""

    def __init__(self, text, own):
        whole = text[:1] == "(" and text[-1:] == ")"
        values = _list_items(text[1:-1]) if whole else None
        if values is None:
            raise LookupError("a list that does not read")
        super().__init__(values)
        self.text, self.own = text, own


class _Query:
    def __init__(self, store, table):
        self.store = store
        self.table = table
        self.steps = []

    def _step(self, *step):
        self.steps.append(step)
        self.store.calls.append(("step", self.table) + step)
        return self

    def select(self, columns="*", **kw):
        return self._step("select", columns)

    def eq(self, col, val):
        return self._step("eq", col, val)

    def neq(self, col, val):
        return self._step("neq", col, val)

    def gt(self, col, val):
        return self._step("gt", col, val)

    def gte(self, col, val):
        return self._step("gte", col, val)

    def lt(self, col, val):
        return self._step("lt", col, val)

    def lte(self, col, val):
        return self._step("lte", col, val)

    def in_(self, col, vals):
        return self._step("in", col, _Listed(_client_text(vals), False))

    def filter(self, col, operator, criteria):
        if operator != "in":
            raise LookupError("a filter the stand-in does not know")
        return self._step("in", col, _Listed(criteria, True))

    def is_(self, col, val):
        return self._step("is", col, val)

    def like(self, col, val):
        return self._step("like", col, val)

    def order(self, col, desc=False, **kw):
        return self._step("order", col, bool(desc))

    def range(self, start, end):
        return self._step("range", start, end)

    def limit(self, n, **kw):
        return self._step("limit", n)

    def _refuse(self, kind):
        self.store.writes.append((kind, self.table))
        raise WriteRefused("%s on %s" % (kind, self.table))

    def insert(self, *a, **kw):
        self._refuse("insert")

    def upsert(self, *a, **kw):
        self._refuse("upsert")

    def update(self, *a, **kw):
        self._refuse("update")

    def delete(self, *a, **kw):
        self._refuse("delete")

    def _keeps(self, kind, have, val):
        if kind == "eq":
            return have == val
        if kind == "neq":
            return have != val
        if kind == "in":
            return have in val
        if kind == "is":
            return val in ("null", None) and have is None
        if kind == "like":
            return fnmatch.fnmatchcase(str(have), str(val).replace("%", "*"))
        c = _cmp(have, val)
        if c is None:
            return False
        return {"gt": c > 0, "gte": c >= 0, "lt": c < 0, "lte": c <= 0}[kind]

    def _resolve(self, row):
        out = dict(row)
        for col, have in row.items():
            if isinstance(have, str) and have.startswith(SIZE_TAG):
                host = have[len(SIZE_TAG) : -1]
                if host not in self.store.pairs:
                    return None
                out[col] = self.store.pairs[host]
        return out

    def _match(self, row):
        out = self._resolve(row)
        if out is None:
            return None
        filters = ("eq", "neq", "gt", "gte", "lt", "lte", "in", "is", "like")
        asked = set()
        for step in self.steps:
            if step[0] not in filters:
                continue
            kind, col, val = step
            asked.add(col)
            have = out.get(col)
            if have == ANY and kind in ("eq", "in"):
                if kind == "in" and not val:
                    return None
                out[col] = val[0] if kind == "in" else val
                continue
            if not self._keeps(kind, have, val):
                return None
        for col, have in list(out.items()):
            if have == ANY and col not in asked and col in self.store.learned:
                out[col] = self.store.learned[col]
        return out

    def _learn(self):
        for step in self.steps:
            if step[0] == "eq" and step[1] in LEARNED and step[2] != ANY:
                self.store.learned.setdefault(step[1], step[2])
            if step[0] == "in" and step[1] in LEARNED and len(step[2]) == 1:
                self.store.learned.setdefault(step[1], step[2][0])
        eqs = {s[1]: s[2] for s in self.steps if s[0] == "eq"}
        size, shop = eqs.get("variant_id"), eqs.get("merchant_id")
        lists = [s[2] for s in self.steps if s[0] == "in" and s[1] == "variant_id"]
        if size is None and len(lists) == 1 and len(lists[0]) == 1:
            size = lists[0][0]
        if isinstance(size, str) and isinstance(shop, str) and ANY not in (size, shop):
            if not size.startswith(SIZE_TAG):
                self.store.pairs.setdefault(shop, size)

    def execute(self):
        self.store.calls.append(("execute", self.table))
        self.store.requests.append((self.table, tuple(self.steps)))
        answer = self._answer()
        rows = answer.data
        self.store.answered.append(len(rows) if isinstance(rows, list) else None)
        return answer

    def _whole(self):
        """A read of a shop's sizes by list answers rows of several pairs: one that
        does not ask for the columns those rows are told apart by is refused."""
        eqs = [s[1] for s in self.steps if s[0] == "eq"]
        lists = [s[1] for s in self.steps if s[0] == "in"]
        if "merchant_id" not in eqs or "variant_id" not in lists:
            return
        offers = self.table == "kb_offers"
        want = PAIR_OFFER_COLUMNS if offers else PAIR_STAGED_COLUMNS
        have = [s[1].split(",") for s in self.steps if s[0] == "select"]
        lacks = sorted(set(want) - set(have[0] if have else ()))
        if lacks:
            raise LookupError("a pair read without %s" % lacks)

    def _answer(self):
        self._whole()
        if self.store.queue.get(self.table):
            return _Answer(self.store.queue[self.table].pop(0))
        if self.table in self.store.odd:
            return _Answer(self.store.odd[self.table])
        self._learn()
        found = (self._match(row) for row in self.store.rows(self.table))
        rows = [r for r in found if r]
        for step in reversed([s for s in self.steps if s[0] == "order"]):
            col, desc = step[1], step[2]
            rows.sort(key=lambda r: (r.get(col) is None, str(r.get(col))), reverse=desc)
        for step in self.steps:
            if step[0] == "range":
                rows = rows[step[1] : step[2] + 1]
            elif step[0] == "limit":
                rows = rows[: step[1]]
        if self.store.cap is not None:
            rows = rows[: self.store.cap]
        return _Answer(rows)


class _Bucket:
    def __init__(self, store, bucket):
        self.store = store
        self.bucket = bucket

    def download(self, name, *a, **kw):
        self.store.calls.append(("download", self.bucket, name))
        data = self.store.objects.get((self.bucket, name))
        if isinstance(data, Exception):
            raise data
        if data is None:
            raise FileNotFoundError("no such object")
        return data

    def _refuse(self, kind):
        self.store.writes.append((kind, self.bucket))
        raise WriteRefused("%s on a bucket" % kind)

    def upload(self, *a, **kw):
        self._refuse("upload")

    def update(self, *a, **kw):
        self._refuse("update")

    def move(self, *a, **kw):
        self._refuse("move")

    def copy(self, *a, **kw):
        self._refuse("copy")

    def remove(self, *a, **kw):
        self._refuse("remove")


class _Storage:
    def __init__(self, store):
        self.store = store

    def from_(self, bucket):
        self.store.calls.append(("bucket", bucket))
        return _Bucket(self.store, bucket)


class _Rpc:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return _Answer(self.data)


class FakeStore:
    """The store stand-in: tables by name, objects by (bucket, name), the size."""

    def __init__(self, tables=None, objects=None, size_name=None):
        self.tables = {k: [dict(r) for r in v] for k, v in (tables or {}).items()}
        self.objects = dict(objects or {})
        self.size_name = size_name
        self.calls = []
        self.requests = []
        self.answered = []
        self.cap = None
        self.writes = []
        self.learned = {}
        self.pairs = {}
        self.odd = {}
        self.queue = {}
        self.size_answer = dict(SIZE_ANSWER)
        self.storage = _Storage(self)

    def rows(self, table):
        return self.tables.get(table, [])

    def table(self, name):
        self.calls.append(("table", name))
        return _Query(self, name)

    def from_(self, name):
        return self.table(name)

    def rpc(self, name, params=None, **kw):
        self.calls.append(("rpc", name, params))
        if self.size_name is not None and name == self.size_name:
            return _Rpc(self.size_answer)
        self.writes.append(("rpc", name))
        raise WriteRefused("rpc %s" % name)

    def rpc_names(self):
        return [c[1] for c in self.calls if c[0] == "rpc"]

    def rpc_calls(self):
        return [(c[1], c[2]) for c in self.calls if c[0] == "rpc"]


def _store(
    job,
    shops=None,
    records=None,
    offers=None,
    closings=None,
    objects=None,
    variants=None,
    bodies=None,
):
    common = _common()
    tables = {
        "kb_merchants": shops if shops is not None else [_shop(HOST)],
        "kb_offers": offers or [],
        common.KB_VARIANTS_TABLE: variants or [],
        common.KB_PRODUCTS_TABLE: [],
        _attr(job, "RECORDS_TABLE"): records or [],
        _attr(job, "CLOSINGS_TABLE"): closings or [],
        _attr(job, "THROTTLES_TABLE"): [],
        _attr(job, "BODIES_TABLE"): bodies or [],
    }
    return FakeStore(tables, objects, size_name=_attr(job, "SIZE_RPC"))


def _no_admin(monkeypatch):
    built = []

    def admin():
        built.append(1)
        raise RuntimeError("no client in a row")

    monkeypatch.setattr(_common(), "_admin_client", admin)
    return built


def _logs(caplog):
    caplog.set_level(logging.INFO)


def _ours(caplog):
    return [r for r in caplog.records if r.getMessage().startswith(PREFIX)]


def _warnings(caplog):
    return [r.getMessage() for r in _ours(caplog) if r.levelno == logging.WARNING]


def _totals(caplog):
    head = PREFIX + " totals "
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith(head)]
    assert len(lines) == 1, "one totals line, got %d" % len(lines)
    out = {}
    for part in lines[0][len(head) :].split():
        key, _, value = part.partition("=")
        out[key] = int(value)
    return out


def _file_knobs(monkeypatch, word="true"):
    _env(
        monkeypatch,
        ENABLE_KB_IMPORT=word,
        KB_IMPORT_SOURCE="file",
        KB_IMPORT_BUCKET=BUCKET,
        KB_IMPORT_OBJECT=OBJECT,
    )


def _source_knobs(monkeypatch, source, **knobs):
    _env(monkeypatch, ENABLE_KB_IMPORT="true", KB_IMPORT_SOURCE=source, **knobs)


def _run_dry_file(monkeypatch, caplog, objs=None, data=None, now=NOW, odd=None, **kw):
    job = _job()
    if data is None:
        data = _lines(objs if objs is not None else [_obj()])
    store = _store(job, objects={(BUCKET, OBJECT): data}, **kw)
    store.odd.update(odd or {})
    _no_admin(monkeypatch)
    monkeypatch.setattr(_common(), "_now", lambda: now)
    _file_knobs(monkeypatch)
    _logs(caplog)
    code = job.main([], client=store)
    return job, store, code, data


def _run_source(monkeypatch, caplog, store, source, **knobs):
    job = _job()
    _no_admin(monkeypatch)
    monkeypatch.setattr(_common(), "_now", lambda: NOW)
    _source_knobs(monkeypatch, source, **knobs)
    _logs(caplog)
    return job.main([], client=store)


def _dark(store, job, code, caplog, source):
    """A DRY run of one source: no write, no rpc but the size, done, its mode line."""
    assert store.writes == [], "a write reached the store in DRY: %s" % store.writes
    assert set(store.rpc_names()) <= {job.SIZE_RPC}, store.rpc_names()
    assert code == 0, "the dry run of %s did not end done" % source
    msgs = [r.getMessage() for r in _ours(caplog)]
    assert MODE_LINE % (PREFIX, "dry", source) in msgs, "the mode line is missing"


def _accepted(totals):
    keys = ("accepted_a", "accepted_b", "accepted_c", "accepted_stale")
    return sum(totals.get(k, 0) for k in keys)


def _in_ticket(totals, data):
    sha = hashlib.sha256(data).hexdigest()
    want = _plan().dry_ticket(sha, totals)
    assert totals["dry_ticket"] == want, "the count is not inside the ticket"


def _clean(caplog):
    """Every line of the job: no host, title, bucket, object or digest; its prefix;
    every WARNING one of the pinned forms."""
    ours = [
        r
        for r in caplog.records
        if r.name == JOB_LOGGER or r.getMessage().startswith(PREFIX)
    ]
    blob = "\n".join(r.getMessage() for r in ours)
    assert "example.test" not in blob, "a host in the log"
    assert "Slate" not in blob and "Testhouse" not in blob, "product text in the log"
    for word in (BUCKET, OBJECT, SAVE):
        assert word not in blob, "a knob value in the log"
    assert not re.search(r"[0-9a-f]{64}", blob), "a digest in the log"
    forms = [re.compile(re.escape(PREFIX) + " " + f + "$") for f in WARNING_FORMS]
    for rec in ours:
        if rec.name != JOB_LOGGER:
            continue
        msg = rec.getMessage()
        assert msg.startswith(PREFIX + " "), "a line without the job's prefix"
        if rec.levelno >= logging.WARNING:
            assert any(f.match(msg) for f in forms), "an unpinned warning form"


# ---------------------------------------------------------------------------
# CONTROL rows (green at base)
# ---------------------------------------------------------------------------


def test_import1_job_k01_plan_names_stand():
    plan = _plan()
    missing = [name for name in PLAN_NAMES if not hasattr(plan, name)]
    assert missing == [], missing


def test_import1_job_k02_client_versions_pinned():
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    pins = {}
    for line in text.splitlines():
        name, sep, version = line.partition("==")
        if sep:
            pins[name.strip()] = version.strip()
    for name in ("postgrest", "storage3", "supabase"):
        assert pins.get(name) == PINNED, "%s is not pinned at %s" % (name, PINNED)


def test_import1_job_k03_no_other_deploy_file_watches_the_job():
    changed = (
        JOB_REL,
        DEPLOY_REL,
        TEST_REL,
        "tests/test_import1_dry_run.py",
        ".github/black-clean-paths.txt",
    )
    hits = []
    for path in sorted(ROOT.glob("railway*.json")):
        if path.name == DEPLOY_REL:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for pattern in (data.get("build") or {}).get("watchPatterns") or []:
            for rel in changed:
                if fnmatch.fnmatch(rel, pattern):
                    hits.append((path.name, rel))
    assert hits == [], hits


def test_import1_job_k04_dry_run_k01_skips_the_job_deploy_file():
    path = ROOT / "tests" / "test_import1_dry_run.py"
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    rows = [
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_import1_k01_")
    ]
    assert len(rows) == 1, "the dry-run file's k01 row is not found"
    body = ast.get_source_segment(text, rows[0]) or ""
    skip = 'if path.name == "%s":\n            continue' % DEPLOY_REL
    assert skip in body, "k01 does not skip the job's own deploy file"


def _versions():
    have = []
    for name in ("postgrest", "storage3", "supabase", "httpx"):
        try:
            have.append("%s %s" % (name, importlib.metadata.version(name)))
        except importlib.metadata.PackageNotFoundError:
            have.append("%s absent" % name)
    return "pinned %s; this machine: %s" % (PINNED, ", ".join(have))


def _capture(monkeypatch, answer=None, content=None, status=200):
    """Replace the client transport's send by an in-memory reader of the built
    request: no socket is opened; the answer is a fixed invented one."""
    httpx = importlib.import_module("httpx")
    seen = []

    def handle(self, request):
        seen.append(request)
        if content is not None:
            return httpx.Response(status, content=content)
        return httpx.Response(status, json=answer)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    return seen


# An invented key value, built in parts so that no scanner reads it as a real key.
def _rest():
    postgrest = importlib.import_module("postgrest")
    return postgrest.SyncPostgrestClient(
        STORE_URL + "/rest/v1", headers={"apikey": "-".join(["syn", "value"])}
    )


def _storage_client():
    storage3 = importlib.import_module("storage3")
    return storage3.SyncStorageClient(
        STORE_URL + "/storage/v1", {"apikey": "-".join(["syn", "value"])}
    )


def _params(request):
    return list(request.url.params.multi_items())


def _orders(params):
    out = []
    for key, value in params:
        if key != "order":
            continue
        for item in value.split(","):
            parts = item.split(".")
            desc = len(parts) > 1 and parts[1] == "desc"
            out.append((parts[0], desc))
    return out


def _bounds(request, params):
    """(offset, limit) as the request carries them: query or Range header."""
    query = dict(params)
    if "limit" in query:
        return int(query.get("offset", "0")), int(query["limit"])
    span = request.headers.get("range")
    if span:
        first, _, last = span.partition("-")
        return int(first), int(last) - int(first) + 1
    return None


def test_import1_job_k10_client_select_pages_by_range(monkeypatch):
    rows = [{"host": "h-1"}, {"host": "h-2"}]
    seen = _capture(monkeypatch, answer=rows)
    answer = (
        _rest()
        .table("t_one")
        .select("host,opened_sha256")
        .order("host")
        .order("opened_sha256")
        .range(0, 999)
        .execute()
    )
    where = _versions()
    assert len(seen) == 1, "one request per read; " + where
    req = seen[0]
    params = _params(req)
    assert req.method == "GET", where
    assert req.url.path.endswith("/t_one"), where
    assert ("select", "host,opened_sha256") in params, (params, where)
    want = [("host", False), ("opened_sha256", False)]
    assert _orders(params) == want, (params, where)
    assert _bounds(req, params) == (0, 1000), (params, where)
    assert isinstance(answer.data, list) and answer.data == rows, where


def test_import1_job_k11_client_filter_forms(monkeypatch):
    seen = _capture(monkeypatch, answer=[])
    answer = (
        _rest()
        .table("t_two")
        .select("record_sha256")
        .in_("record_sha256", ["a1", "b2"])
        .gt("offers_written", 0)
        .is_("cleared_at", "null")
        .eq("host", "h-1")
        .execute()
    )
    hosts = ["a.example.test", "b.example.test"]
    _rest().table("t_two").select("host").in_("merchant_id", hosts).execute()
    where = _versions()
    assert len(seen) == 2, "one request per read; " + where
    params = dict(_params(seen[0]))
    inlist = params.get("record_sha256", "").replace('"', "")
    assert inlist == "in.(a1,b2)", (params, where)
    assert params.get("offers_written") == "gt.0", (params, where)
    assert params.get("cleared_at") == "is.null", (params, where)
    assert params.get("host") == "eq.h-1", (params, where)
    assert answer.data == [], where
    sent = dict(_params(seen[1])).get("merchant_id")
    bare = "in.(a.example.test,b.example.test)"
    quoted = 'in.("a.example.test","b.example.test")'
    assert sent in (bare, quoted), (sent, where)


def test_import1_job_k12_client_time_and_newest_first(monkeypatch):
    seen = _capture(monkeypatch, answer=[])
    stamp = "2026-11-02T06:00:00.000001Z"
    (
        _rest()
        .table("t_three")
        .select("record_sha256,observed_at")
        .eq("observed_at", stamp)
        .order("observed_at", desc=True)
        .order("record_sha256", desc=True)
        .limit(1)
        .execute()
    )
    where = _versions()
    assert seen, "no request reached the in-memory transport; " + where
    req = seen[-1]
    params = _params(req)
    assert ("observed_at", "eq." + stamp) in params, (params, where)
    assert "+" not in str(req.url), where
    want = [("observed_at", True), ("record_sha256", True)]
    assert _orders(params) == want, (params, where)
    assert _bounds(req, params) == (0, 1), (params, where)


def test_import1_job_k13_client_rpc_answers_object(monkeypatch):
    seen = _capture(monkeypatch, answer=dict(SIZE_ANSWER))
    answer = _rest().rpc("size_reading", {}).execute()
    where = _versions()
    assert seen, "no request reached the in-memory transport; " + where
    assert seen[-1].method == "POST", where
    assert seen[-1].url.path.endswith("/rpc/size_reading"), where
    assert answer.data == SIZE_ANSWER, (answer.data, where)


def test_import1_job_k14_client_download_answers_bytes(monkeypatch):
    body = b'{"version": 1}\n' * 3
    seen = _capture(monkeypatch, content=body)
    data = _storage_client().from_(BUCKET).download(OBJECT)
    where = _versions()
    assert seen, "no request reached the in-memory transport; " + where
    assert seen[-1].method == "GET", where
    assert seen[-1].url.path.endswith("/%s/%s" % (BUCKET, OBJECT)), where
    assert isinstance(data, bytes) and data == body, where


def test_import1_job_k15_client_download_error_raises(monkeypatch):
    error = {"statusCode": "404", "error": "not_found", "message": "x"}
    seen = _capture(monkeypatch, answer=error, status=400)
    got, raised = None, None
    try:
        got = _storage_client().from_(BUCKET).download(OBJECT)
    except Exception as exc:  # noqa: BLE001 - the row reads that it raised
        raised = exc
    where = _versions()
    assert seen, "no request reached the in-memory transport; " + where
    assert raised is not None, "an error answer did not raise; " + where
    assert got is None, "an error answer was read as bytes; " + where


def test_import1_job_k16_client_like_and_time_floor(monkeypatch):
    seen = _capture(monkeypatch, answer=[])
    stamp = "2026-11-02T06:00:00.000001Z"
    (
        _rest()
        .table("t_four")
        .select("host")
        .like("host", "%.h-1")
        .gte("last_seen", stamp)
        .gt("id", "o-2")
        .execute()
    )
    where = _versions()
    assert seen, "no request reached the in-memory transport; " + where
    req = seen[-1]
    params = dict(_params(req))
    like = params.get("host")
    assert like in ("like.%.h-1", "like.*.h-1"), (params, where)
    assert params.get("last_seen") == "gte." + stamp, (params, where)
    assert params.get("id") == "gt.o-2", (params, where)
    assert "+" not in str(req.url), where


def test_import1_job_k17_client_select_error_raises(monkeypatch):
    error = {"message": "x", "code": "42P01", "details": None, "hint": None}
    seen = _capture(monkeypatch, answer=error, status=400)
    raised = None
    try:
        _rest().table("t_five").select("host").execute()
    except Exception as exc:  # noqa: BLE001 - the row reads that it raised
        raised = exc
    where = _versions()
    assert seen, "no request reached the in-memory transport; " + where
    assert raised is not None, "an error answer of a read did not raise; " + where


def _one_bound(request, params):
    """One offset and one limit in the query, or one Range header and no offset."""
    keys = [key for key, _ in params]
    if "limit" in keys:
        return keys.count("limit") == 1 and keys.count("offset") <= 1
    return "range" in request.headers and "offset" not in keys


def test_import1_job_k18_client_fresh_builders_and_keyset(monkeypatch):
    seen = _capture(monkeypatch, answer=[])
    for start in (0, 2):
        query = _rest().table("t_six").select("id").order("id")
        query.range(start, start + 1).execute()
    _rest().table("t_six").select("id").gt("id", "o-2").order("id").limit(2).execute()
    where = _versions()
    assert len(seen) == 3, "one request per read; " + where
    for req, start in zip(seen[:2], (0, 2)):
        params = _params(req)
        assert _one_bound(req, params), (params, where)
        assert _bounds(req, params) == (start, 2), (params, where)
        assert _orders(params) == [("id", False)], (params, where)
    params = _params(seen[2])
    filters = [p for p in params if p[0] not in ("select", "order", "limit", "offset")]
    assert filters == [("id", "gt.o-2")], (params, where)
    assert _orders(params) == [("id", False)], (params, where)
    assert _one_bound(seen[2], params), (params, where)
    assert _bounds(seen[2], params) == (0, 2), (params, where)


# ---------------------------------------------------------------------------
# RED rows: the modes
# ---------------------------------------------------------------------------


def test_import1_job_j01_off_one_line_no_client(monkeypatch, caplog):
    job = _job()
    _logs(caplog)
    for word in OFF_WORDS:
        with monkeypatch.context() as mp:
            if word is not None:
                mp.setenv(FLAG, word)
            built = _no_admin(mp)
            read = []
            mp.setattr(job, "_merchants", lambda store: read.append(1) or [])
            caplog.clear()
            code = job.main([])
            ours = _ours(caplog)
            msgs = [r.getMessage() for r in ours]
            assert code == 0, "word %r: the run did not end done" % (word,)
            assert built == [] and read == [], "word %r: a client or a read" % (word,)
            assert msgs == [OFF_LINE % PREFIX], "word %r: not one fixed line" % (word,)
            assert ours[0].levelno == logging.INFO, "word %r: not INFO" % (word,)
            _clean(caplog)


def test_import1_job_j02_switch_read_first_and_once():
    tree = ast.parse(_job_source())
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert "main" in funcs, "no main"
    main = funcs["main"]
    args = [a.arg for a in main.args.args]
    assert args[:2] == ["argv", "client"], args
    body = [
        s
        for s in main.body
        if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
    ]

    def name_of(call):
        f = call.func
        return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")

    def calls_run_mode(node, depth=0):
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                name = name_of(sub)
                if name == "run_mode":
                    return True
                if depth == 0 and name in funcs:
                    if calls_run_mode(funcs[name], 1):
                        return True
        return False

    assert body and calls_run_mode(body[0]), "the switch is not read first"
    reads = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and name_of(n) == "run_mode"
    ]
    assert len(reads) == 1, "the switch is read %d times, not once" % len(reads)


def test_import1_job_j03_apply_word_refused(monkeypatch, caplog):
    job = _job()
    store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
    built = _no_admin(monkeypatch)
    _file_knobs(monkeypatch, word="apply")
    monkeypatch.setenv("KB_IMPORT_SOURCE", "everything-now")
    _logs(caplog)
    code = job.main([], client=store)
    assert code == 2, "apply is not built: the run must refuse"
    assert built == [] and store.calls == [] and store.writes == []
    ours = _ours(caplog)
    msgs = [r.getMessage() for r in ours]
    assert not [m for m in msgs if "knob refused" in m], "a knob read before apply"
    assert msgs == [APPLY_LINE % PREFIX], "one fixed line"
    assert ours[0].levelno == logging.WARNING
    _clean(caplog)


def test_import1_job_j04_dry_run_option_downgrades_apply(monkeypatch, caplog):
    job = _job()
    store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
    _no_admin(monkeypatch)
    monkeypatch.setattr(_common(), "_now", lambda: NOW)
    _file_knobs(monkeypatch, word="apply")
    _logs(caplog)
    code = job.main(["--dry-run"], client=store)
    assert code == 0
    assert store.writes == []
    msgs = [r.getMessage() for r in _ours(caplog)]
    assert MODE_LINE % (PREFIX, "dry", "file") in msgs
    assert "dry_ticket" in _totals(caplog)
    _clean(caplog)


def test_import1_job_j05_bad_source_word_names_the_knob(monkeypatch, caplog):
    job = _job()
    store = FakeStore()
    _no_admin(monkeypatch)
    _env(monkeypatch, ENABLE_KB_IMPORT="true", KB_IMPORT_SOURCE="everything-now")
    _logs(caplog)
    code = job.main([], client=store)
    assert code == 2
    assert store.calls == [], "the store was read before the knobs"
    warns = _warnings(caplog)
    assert warns == ["%s knob refused (KB_IMPORT_SOURCE)" % PREFIX], warns
    assert "everything-now" not in caplog.text, "a knob value in the log"
    assert _totals(caplog).get("knob_refused") == 1
    _clean(caplog)


def test_import1_job_j06_strict_knob_refuses(monkeypatch, caplog):
    job = _job()
    _logs(caplog)
    for value in BAD_BYTES:
        with monkeypatch.context() as mp:
            store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
            _no_admin(mp)
            _file_knobs(mp)
            mp.setenv("KB_IMPORT_MAX_BYTES", value)
            caplog.clear()
            code = job.main([], client=store)
            assert code == 2, "value %r: a bad knob must refuse, never clamp" % value
            assert store.calls == [], "value %r: the store was read" % value
            warns = _warnings(caplog)
            want = ["%s knob refused (KB_IMPORT_MAX_BYTES)" % PREFIX]
            assert warns == want, "value %r: %s" % (value, warns)
            assert _totals(caplog).get("knob_refused") == 1, "value %r" % value
            _clean(caplog)


def test_import1_job_j07_strict_int_reading(monkeypatch):
    job = _job()
    strict = _attr(job, "_strict_int")
    name = "KB_IMPORT_MAX_BYTES"
    low, high, default = 1048576, 1073741824, 268435456
    assert strict(name, default, low, high) == default, "unset reads the default"
    for text, want in (("1048576", low), ("1073741824", high), ("2500000", 2500000)):
        monkeypatch.setenv(name, text)
        assert strict(name, default, low, high) == want, text
    for text in ("1048575", "1073741825", "x", "nan", "-1"):
        monkeypatch.setenv(name, text)
        assert strict(name, default, low, high) is None, text


def test_import1_job_j08_no_client_exits_two(monkeypatch, caplog):
    job = _job()
    built = _no_admin(monkeypatch)
    _env(monkeypatch, ENABLE_KB_IMPORT="true", KB_IMPORT_SOURCE="prune")
    _logs(caplog)
    code = job.main([])
    assert built == [1], "the service-role client was not asked for"
    assert code == 2, "a hand-started run that cannot act must not read as done"
    assert _totals(caplog).get("no_client") == 1
    _clean(caplog)


# ---------------------------------------------------------------------------
# RED rows: no write call reachable in DRY, one row per source
# ---------------------------------------------------------------------------


def test_import1_job_j10_dry_file_reaches_no_write(monkeypatch, caplog):
    objs = [_obj(), _refusal_line(OTHER, NOW - timedelta(hours=2))]
    shops = [_shop(HOST), _shop(OTHER)]
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, objs, shops=shops)
    _dark(store, job, code, caplog, "file")
    totals = _totals(caplog)
    missing = [k for k in ("records", "dry_ticket") if k not in totals]
    assert missing == [], missing
    _clean(caplog)


def _store_chain(node, bound=frozenset()):
    """True when a call's receiver chain reaches table, from_, rpc or storage, or a
    name bound to such a chain."""
    cur = node
    while True:
        if isinstance(cur, ast.Call):
            f = cur.func
            if isinstance(f, ast.Attribute) and f.attr in ("table", "from_", "rpc"):
                return True
            cur = f.value if isinstance(f, ast.Attribute) else None
        elif isinstance(cur, ast.Attribute):
            if cur.attr == "storage":
                return True
            cur = cur.value
        elif isinstance(cur, ast.Name):
            return cur.id == "storage" or cur.id in bound
        else:
            return False


def _store_names(tree):
    """Every name an assignment binds to a store chain, to a fixed point (so that
    query = query.eq(...) keeps it)."""
    bound = set()
    while True:
        added = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value:
                targets, value = [node.target], node.value
            else:
                continue
            if not _store_chain(value, bound):
                continue
            for target in targets:
                if isinstance(target, ast.Name) and target.id not in bound:
                    bound.add(target.id)
                    added = True
        if not added:
            return bound


def _write_calls(tree):
    bad = []
    writes = STORE_WRITES + STORAGE_WRITES
    bound = _store_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            target = node.func.value
            named = isinstance(target, ast.Name) and target.id == "counts"
            plain = attr == "update" and named
            if attr in writes and (_store_chain(target, bound) or not plain):
                bad.append("%s at %d" % (attr, node.lineno))
            if attr == "rpc":
                first = node.args[0] if node.args else None
                if not (isinstance(first, ast.Name) and first.id == "SIZE_RPC"):
                    bad.append("rpc at %d" % node.lineno)
            if attr == "offers":
                bad.append("offers at %d" % node.lineno)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "getattr":
            names = [a.value for a in node.args if isinstance(a, ast.Constant)]
            if set(names) & set(writes):
                bad.append("getattr at %d" % node.lineno)
        if isinstance(node, ast.Constant) and node.value in WRITING_FUNCTIONS:
            bad.append("a writing function's name at %d" % node.lineno)
        if isinstance(node, ast.Name) and node.id == "KbWriter":
            bad.append("KbWriter at %d" % node.lineno)
        if isinstance(node, ast.Attribute) and node.attr == "KbWriter":
            bad.append("KbWriter at %d" % node.lineno)
    return bad


def test_import1_job_j11_job_file_holds_no_write_call():
    bad = _write_calls(ast.parse(_job_source()))
    assert bad == [], bad


def _held_body(host):
    """A record of the host as the staging store keeps it: (its digest, its body)."""
    raw = json.dumps(_obj(host=host)).encode("utf-8")
    record = _rec().parse_line(raw, 1, NOW).record
    assert record is not None, "premise: the invented line reads as a record"
    body = _rec().canonical_obj(record)
    again = _rec().from_canonical(body)
    assert again is not None, "premise: the body reads back"
    digest = _rec().record_digest(record)
    assert _rec().record_digest(again) == digest, "premise: the body keeps its digest"
    return digest, body


def _held_rows(*marks):
    """Held staging rows of HOST under the first re-judged reason, one per mark."""
    reason = _judge().REJUDGE_REASONS[0]
    rows = []
    for mark in marks:
        row = {"record_sha256": mark * 64, "merchant_id": HOST, "state": "held"}
        row["reason"] = reason
        rows.append(row)
    return rows


def test_import1_job_j12_dry_held_counts(monkeypatch, caplog):
    job = _job()
    reason = _judge().REJUDGE_REASONS[0]
    assert reason == "terms_not_read", "premise: the first re-judged reason"
    accepted, held = _held_body(HOST), _held_body(OTHER)
    rows = [
        {"record_sha256": "1" * 64, "merchant_id": HOST, "state": "held"},
        {"record_sha256": "2" * 64, "merchant_id": HOST, "state": "held"},
        {"record_sha256": "3" * 64, "merchant_id": HOST, "state": "accepted"},
        {"record_sha256": accepted[0], "merchant_id": HOST, "state": "held"},
        {"record_sha256": held[0], "merchant_id": OTHER, "state": "held"},
    ]
    for row in rows:
        row["reason"] = reason
    bodies = [
        {"record_sha256": "2" * 64, "record": {"version": 1}},
        {"record_sha256": accepted[0], "record": accepted[1]},
        {"record_sha256": held[0], "record": held[1]},
    ]
    shops = [_shop(HOST), _shop(OTHER, tos=None)]
    assert hasattr(job, "IN_BYTES"), "the job holds no bound of a list's length"
    monkeypatch.setattr(job, "IN_BYTES", _cost("0" * 64))
    store = _store(job, shops=shops, records=rows, bodies=bodies)
    code = _run_source(monkeypatch, caplog, store, "held")
    _dark(store, job, code, caplog, "held")
    totals = _totals(caplog)
    want = {
        "held_read": 4,
        "held_no_body": 1,
        "held_unreadable": 1,
        "held_changed": 1,
        "held_accepted": 1,
    }
    got = {k: totals.get(k) for k in want}
    assert got == want, got
    _clean(caplog)


def _written(host, sha, ids, state="written"):
    seen = NOW - timedelta(days=2)
    return {
        "record_sha256": sha,
        "merchant_id": host,
        "variant_id": "v-1",
        "write_state": state,
        "offers_written": len([i for i in ids if i]),
        "offer_id_a": ids[0],
        "offer_id_b": ids[1],
        "offer_stamp": seen.isoformat(),
        "observed_at": seen.isoformat(),
        "state": "accepted",
    }


def test_import1_job_j13_dry_takedown_counts(monkeypatch, caplog):
    job = _job()
    rows = [
        _written(HOST, "4" * 64, ("o-1", "o-2")),
        _written(HOST, "5" * 64, ("o-3", None)),
        _written(OTHER, "6" * 64, ("o-4", None)),
        _written(HOST, "7" * 64, ("o-5", None), state="withdrawn"),
    ]
    store = _store(job, shops=[_shop(HOST), _shop(OTHER)], records=rows)
    knobs = {"KB_IMPORT_TAKEDOWN_HOST": HOST, "KB_IMPORT_TAKEDOWN_RULING": "w1"}
    code = _run_source(monkeypatch, caplog, store, "takedown", **knobs)
    _dark(store, job, code, caplog, "takedown")
    totals = _totals(caplog)
    assert totals.get("takedown_rows") == 2, totals.get("takedown_rows")
    assert totals.get("takedown_offers") == 3, totals.get("takedown_offers")
    _clean(caplog)


def _closing(host, cleared=None, ruling=None, opened=None):
    digest = hashlib.sha256(("%s|%s" % (host, cleared)).encode("ascii")).hexdigest()
    return {
        "host": host,
        "host_form": "source",
        "opened_at": opened.isoformat() if opened else None,
        "cleared_at": cleared.isoformat() if cleared else None,
        "clear_ruling": ruling,
        "created_at": (NOW - timedelta(days=3)).isoformat(),
        "opened_sha256": digest,
    }


def test_import1_job_j14_dry_clear_counts(monkeypatch, caplog):
    job = _job()
    key = _judge().host_key(HOST)
    parent = _judge().host_chain(HOST)[1]
    closings = [
        _closing(key),
        _closing(key, cleared=NOW - timedelta(days=1), ruling="w0"),
        _closing("sub." + key),
        _closing(_judge().host_key(OTHER)),
        _closing(parent),
    ]
    knobs = {"KB_IMPORT_CLEAR_HOST": HOST, "KB_IMPORT_CLEAR_RULING": "w1"}
    for subdomains, want in ((None, 1), ("yes", 2)):
        with monkeypatch.context() as mp:
            store = _store(job, shops=[_shop(HOST), _shop(OTHER)], closings=closings)
            if subdomains is not None:
                mp.setenv("KB_IMPORT_CLEAR_SUBDOMAINS", subdomains)
            caplog.clear()
            code = _run_source(mp, caplog, store, "clear", **knobs)
            _dark(store, job, code, caplog, "clear")
            totals = _totals(caplog)
            where = "subdomains %r" % (subdomains,)
            assert totals.get("clear_open") == want, (where, totals.get("clear_open"))
            assert totals.get("clear_parent_open") == 1, where
            _clean(caplog)


def test_import1_job_j15_dry_reclose_counts(monkeypatch, caplog):
    job = _job()
    day = timedelta(days=1)
    saved = {
        "closings": [
            _closing(HOST, NOW - 9 * day, "w1", opened=NOW - 20 * day),
            _closing(HOST, NOW - 8 * day, "w1", opened=NOW - 19 * day),
            _closing(HOST, NOW - 5 * day, "w2", opened=NOW - 18 * day),
            _closing(HOST, opened=NOW - 4 * day),
            _closing(OTHER),
            _closing(OTHER, NOW - 7 * day, "w1", opened=NOW - 17 * day),
        ],
        "spans": [
            {
                "host": HOST,
                "collector_name": "col_one",
                "run_id": "run-%d" % n,
                "marked_at": (NOW - n * day).isoformat(),
                "last_marked_at": (NOW - n * day).isoformat(),
                "marked_sha256": str(n) * 64,
            }
            for n in (1, 2)
        ],
    }
    data = json.dumps(saved).encode("ascii")
    shops = [_shop(HOST), _shop(OTHER)]
    store = _store(job, shops=shops, objects={(BUCKET, SAVE): data})
    knobs = {"KB_IMPORT_BUCKET": BUCKET, "KB_IMPORT_OBJECT": SAVE}
    code = _run_source(monkeypatch, caplog, store, "reclose", **knobs)
    _dark(store, job, code, caplog, "reclose")
    totals = _totals(caplog)
    keys = ("reclose_closings", "reclose_spans", "reclose_groups", "reclose_open")
    got = {k: totals.get(k) for k in keys}
    want = dict(zip(keys, (6, 2, 3, 2)))
    assert got == want, got
    _clean(caplog)


def test_import1_job_j16_dry_prune_one_size_reading(monkeypatch, caplog):
    job = _job()
    store = _store(job)
    code = _run_source(monkeypatch, caplog, store, "prune")
    _dark(store, job, code, caplog, "prune")
    assert store.rpc_calls() == [(job.SIZE_RPC, {})], "one size reading, no argument"
    totals = _totals(caplog)
    keys = ("staging_rows", "staging_held", "staging_bodies", "staging_bytes")
    got = {k: totals.get(k) for k in keys}
    want = dict(zip(keys, (11, 3, 5, 7340)))
    assert got == want, got
    assert totals.get("closings_open") == 2
    _clean(caplog)


# ---------------------------------------------------------------------------
# RED rows: the dry run of a file
# ---------------------------------------------------------------------------


def test_import1_job_j20_dry_file_counts_and_ticket(monkeypatch, caplog):
    objs = [_obj(), _refusal_line(OTHER, NOW - timedelta(hours=2))]
    shops = [_shop(HOST), _shop(OTHER)]
    job, store, code, data = _run_dry_file(monkeypatch, caplog, objs, shops=shops)
    assert code == 0
    assert store.writes == []
    totals = _totals(caplog)
    assert totals.get("records") == 1 and totals.get("refusal_lines") == 1, totals
    assert _accepted(totals) == 1, "premise: the invented record is accepted"
    plan = _plan()
    missing = [k for k in plan.TICKET_KEYS if k not in totals]
    assert missing == [], "ticket counts missing from the totals: %s" % missing
    sha = hashlib.sha256(data).hexdigest()
    assert totals["dry_ticket"] == plan.dry_ticket(sha, totals), "not the plan's ticket"
    assert totals["record_known"] == totals["d4_known"], "record_known is not pass 2's"
    assert totals["pair_newer"] == totals["d4_pair_newer"], "pair_newer is not pass 2's"
    downloads = [c for c in store.calls if c[0] == "download"]
    assert downloads == [("download", BUCKET, OBJECT)], "one download of the object"
    _clean(caplog)


def test_import1_job_j21_dry_log_lines_clean(monkeypatch, caplog):
    objs = [_obj(), _refusal_line(OTHER, NOW - timedelta(hours=2))]
    shops = [_shop(HOST), _shop(OTHER)]
    _run_dry_file(monkeypatch, caplog, objs, shops=shops)
    _clean(caplog)
    forms = [re.compile(re.escape(PREFIX) + " " + f + "$") for f in WARNING_FORMS]
    for rec in caplog.records:
        if rec.name == JOB_LOGGER and rec.levelno >= logging.WARNING:
            msg = rec.getMessage()
            assert any(f.match(msg) for f in forms), "an unpinned warning form"
    for rec in caplog.records:
        if rec.name == JOB_LOGGER:
            assert rec.getMessage().startswith(PREFIX + " "), "the job's prefix"


def test_import1_job_j22_allowed_hosts_counted_and_in_ticket(monkeypatch, caplog):
    _run_dry_file(monkeypatch, caplog)
    first = _totals(caplog)
    assert _accepted(first) == 1, "premise: the invented record is accepted"
    assert first.get("hosts_not_allowed") == 1, "an unlisted host is not counted"
    msgs = [r.getMessage() for r in _ours(caplog)]
    assert ALLOWED_LINE % PREFIX in msgs, "the second-dry-run sentence is missing"
    _clean(caplog)
    caplog.clear()
    monkeypatch.setenv("KB_IMPORT_ALLOWED_HOSTS", _judge().host_key(HOST))
    _run_dry_file(monkeypatch, caplog)
    second = _totals(caplog)
    assert second.get("hosts_not_allowed") == 0
    moved = first["dry_ticket"] != second["dry_ticket"]
    assert moved, "the allowed list does not move the ticket"
    _clean(caplog)


def test_import1_job_j23_host_outside_bahrain_counted(monkeypatch, caplog):
    shops = [_shop(HOST, country="AE")]
    objs = [_obj(market="AE")]
    _, _, _, data = _run_dry_file(monkeypatch, caplog, objs, shops=shops)
    totals = _totals(caplog)
    assert _accepted(totals) == 1, "premise: the invented record is accepted"
    assert totals.get("hosts_outside_bh") == 1, totals.get("hosts_outside_bh")
    assert totals.get("d4_hosts_outside_bh") == 1
    _in_ticket(totals, data)
    _clean(caplog)


def _staged(state, seen, sha, oid):
    return {
        "record_sha256": sha,
        "variant_id": _size_of(HOST),
        "merchant_id": HOST,
        "write_state": state,
        "offers_written": 1,
        "offer_id_a": oid,
        "offer_id_b": None,
        "offer_stamp": seen.isoformat(),
        "observed_at": seen.isoformat(),
        "state": "accepted",
    }


def test_import1_job_j24_taken_down_pair_named_with_its_count(monkeypatch, caplog):
    row = _staged("withdrawn", NOW - timedelta(days=3), "e" * 64, "o-9")
    _run_dry_file(monkeypatch, caplog, records=[row])
    totals = _totals(caplog)
    assert _accepted(totals) == 1, "premise: the invented record is accepted"
    assert totals.get("pairs_taken_down") == 1, totals.get("pairs_taken_down")
    msgs = [r.getMessage() for r in _ours(caplog)]
    assert TAKEN_DOWN_LINE % (PREFIX, 1) in msgs, "the assumption is not said"
    _clean(caplog)


def test_import1_job_j25_no_taken_down_line_without_such_pair(monkeypatch, caplog):
    _run_dry_file(monkeypatch, caplog)
    totals = _totals(caplog)
    assert totals.get("pairs_taken_down") == 0
    msgs = [r.getMessage() for r in _ours(caplog)]
    said = [m for m in msgs if "pairs_taken_down=" in m and " totals " not in m]
    assert said == [], "the assumption is said with no such pair"
    _clean(caplog)


def test_import1_job_j26_offer_record_with_no_rows_counted(monkeypatch, caplog):
    stale = _obj(seen=NOW - timedelta(days=8))
    _run_dry_file(monkeypatch, caplog, [stale])
    totals = _totals(caplog)
    assert totals.get("accepted_stale") == 1, "premise: the stale record is accepted"
    others = totals.get("d4_outside_walk", 0) + totals.get("d4_pair_stands", 0)
    assert others == 0, "premise: the record's outcome is offer"
    assert totals.get("offer_records_no_rows") == 1, totals.get("offer_records_no_rows")
    _clean(caplog)


def test_import1_job_j27_known_record_planned_known(monkeypatch, caplog):
    raw = json.dumps(_obj()).encode("utf-8")
    sha = _rec().record_digest(_rec().parse_line(raw, 1, NOW).record)
    row = {"record_sha256": sha, "state": "accepted", "write_state": "written"}
    _, _, _, data = _run_dry_file(monkeypatch, caplog, records=[row])
    totals = _totals(caplog)
    assert totals.get("record_known") == 1 and totals.get("d4_known") == 1, totals
    _in_ticket(totals, data)
    _clean(caplog)


def test_import1_job_j28_newer_staged_record_planned_pair_newer(monkeypatch, caplog):
    row = _staged("written", NOW, "f" * 64, "o-1")
    _, _, _, data = _run_dry_file(monkeypatch, caplog, records=[row])
    totals = _totals(caplog)
    assert totals.get("pair_newer") == 1 and totals.get("d4_pair_newer") == 1, totals
    _in_ticket(totals, data)
    _clean(caplog)


def test_import1_job_j29_house_row_of_any_age_stands(monkeypatch, caplog):
    house = {
        "id": "h-1",
        "variant_id": _size_of(HOST),
        "merchant_id": HOST,
        "market": "SA",
        "observed_currency": "SAR",
        "amount": 30.0,
        "list_vs_sale": "sale",
        "in_stock": True,
        "last_seen": (NOW - timedelta(days=40)).isoformat(),
        "evidence_rung": "operator",
    }
    _run_dry_file(monkeypatch, caplog, offers=[house])
    totals = _totals(caplog)
    assert totals.get("d4_pair_stands") == 1, totals.get("d4_pair_stands")
    _clean(caplog)


def test_import1_job_j30_cleared_closing_refuses_at_its_end(monkeypatch, caplog):
    """A closing cleared at the record's own time refuses the record (both ends of
    the interval count); a closing cleared one second before the record's time lets
    the record through (one accepted)."""
    seen = NOW - timedelta(hours=1)
    for cleared, want in ((seen, 0), (seen - timedelta(seconds=1), 1)):
        closing = {
            "host": _judge().host_key(HOST),
            "host_form": "source",
            "opened_at": None,
            "cleared_at": cleared.isoformat(),
            "created_at": (NOW - timedelta(days=2)).isoformat(),
            "opened_sha256": "c" * 64,
        }
        caplog.clear()
        _run_dry_file(monkeypatch, caplog, closings=[closing])
        totals = _totals(caplog)
        where = "cleared %d s before the record" % (seen - cleared).seconds
        assert totals.get("records") == 1, where
        assert _accepted(totals) == want, where
        _clean(caplog)


def test_import1_job_j31_merchants_at_cap_refused(monkeypatch, caplog):
    common = _common()
    small = 2
    for name in ("PAGE_SIZE", "MAX_PAGES"):
        monkeypatch.setattr(common, name, small)
    cap = common.PAGE_SIZE * common.MAX_PAGES
    rows = [{"host": "h%d.example.test" % i} for i in range(cap)]
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, shops=rows)
    assert code == 2
    assert _totals(caplog).get("merchants_over") == 1
    warns = _warnings(caplog)
    assert "%s refused merchants_over" % PREFIX in warns, warns
    _clean(caplog)


def test_import1_job_j32_download_raise_is_source_refused(monkeypatch, caplog):
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, data=OSError("down"))
    assert code == 2
    assert _totals(caplog).get("source_refused") == 1
    warns = _warnings(caplog)
    assert "%s source refused (OSError)" % PREFIX in warns, warns
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j33_object_over_byte_knob_too_big(monkeypatch, caplog):
    bound = 1048576
    monkeypatch.setenv("KB_IMPORT_MAX_BYTES", str(bound))
    plain = _lines([_obj()])
    exact = plain + b" " * (bound - len(plain))
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, data=exact)
    assert code == 0, "an object of exactly the bound is not too big"
    assert "source_too_big" not in _totals(caplog)
    _clean(caplog)
    caplog.clear()
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, data=exact + b" ")
    assert code == 2
    assert _totals(caplog).get("source_too_big") == 1
    warns = _warnings(caplog)
    assert "%s source too big" % PREFIX in warns, warns
    _clean(caplog)


def test_import1_job_j34_card_window_and_skew_named():
    job = _job()
    serve = importlib.import_module("app.services.kb_serve")
    fresh = _attr(job, "CARD_FRESH")
    assert fresh == timedelta(days=7), "the card's fresh window is not the default"
    skew = _attr(job, "CARD_SKEW")
    want = timedelta(seconds=serve.FUTURE_SKEW_SECONDS)
    assert skew == want, "the card's skew is not the card module's own"
    assert "FUTURE_SKEW_SECONDS" in _job_source(), "the skew is not read by its name"


def test_import1_job_j35_store_names_on_constant_lines():
    job = _job()
    want = {
        "RECORDS_TABLE": "kb_import_records",
        "BODIES_TABLE": "kb_import_bodies",
        "CLOSINGS_TABLE": "kb_import_host_closings",
        "THROTTLES_TABLE": "kb_import_throttles",
        "SIZE_RPC": "kb_import_staging_size",
    }
    for name, value in want.items():
        assert getattr(job, name, None) == value, name
    assert _attr(job, "PREFIX") == PREFIX
    assert _attr(job, "FLAG") == FLAG
    assert tuple(_attr(job, "SOURCES")) == SOURCES


def test_import1_job_j36_partner_records_counted(monkeypatch, caplog):
    objs = [_obj(method="partner_export")]
    _, _, _, data = _run_dry_file(monkeypatch, caplog, objs)
    totals = _totals(caplog)
    assert totals.get("records") == 1, "premise: the line reads as a record"
    assert totals.get("partner_records") == 1, totals.get("partner_records")
    assert totals.get("d4_partner_records") == 1
    _in_ticket(totals, data)
    _clean(caplog)


def test_import1_job_j37_one_stamp_per_shop_outside_walk(monkeypatch, caplog):
    objs = [
        _obj(listing="L1", size="30", seen=NOW - timedelta(hours=1)),
        _obj(listing="L2", size="50", seen=NOW - timedelta(hours=3)),
        _obj(listing="L3", size="100", seen=NOW - timedelta(hours=8)),
    ]
    _run_dry_file(monkeypatch, caplog, objs)
    totals = _totals(caplog)
    assert _accepted(totals) == 3, "premise: the three records are accepted"
    assert totals.get("d4_pair_newer") == 0, "premise: three pairs"
    assert totals.get("d4_outside_walk") == 1, totals.get("d4_outside_walk")
    _clean(caplog)


def _plan_binds(tree):
    """The names the job binds the plan module to, and the plan names it imports."""
    binds, by_name = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == PLAN_MODULE:
            by_name.extend(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom) and node.module == "scripts":
            names = [a for a in node.names if a.name == PLAN_MODULE[8:]]
            binds.extend(a.asname or a.name for a in names)
        if isinstance(node, ast.Import):
            names = [a for a in node.names if a.name == PLAN_MODULE]
            binds.extend(a.asname or a.name for a in names)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            args = node.value.args
            first = args[0] if args else None
            if isinstance(first, ast.Constant) and first.value == PLAN_MODULE:
                binds.extend(t.id for t in node.targets if isinstance(t, ast.Name))
    return binds, by_name


def _spy(calls, name, real):
    def spy(*args, **kwargs):
        answer = real(*args, **kwargs)
        calls.setdefault(name, []).append((kwargs, answer))
        return answer

    return spy


def test_import1_job_j38_plan_functions_called(monkeypatch, caplog):
    job = _job()
    tree = ast.parse(_job_source())
    binds, by_name = _plan_binds(tree)
    assert len(binds) == 1, "the plan module is not bound to one name: %s" % binds
    assert not set(by_name) & set(PLAN_CALLS), "a plan function imported by name"
    defined = {
        n.name
        for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert not defined & set(PLAN_CALLS), "a plan function defined in the job"
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Attribute):
            value = node.value
            stored = isinstance(value.value, ast.Name) and value.value.id in binds
            assert not (stored and value.attr in PLAN_CALLS), "a plan function stored"
    plan = _plan()
    calls = {}
    for name in PLAN_CALLS:
        monkeypatch.setattr(plan, name, _spy(calls, name, getattr(plan, name)))
    _run_dry_file(monkeypatch, caplog)
    missing = [name for name in PLAN_CALLS if name not in calls]
    assert missing == [], "plan functions not called: %s" % missing
    given = calls["d4_model_counts"][-1][0]
    assert given.get("card_fresh") == job.CARD_FRESH, "the card's window not handed"
    assert given.get("card_skew") == job.CARD_SKEW, "the card's skew not handed"
    totals = _totals(caplog)
    counted = calls["outcome_counts"][-1][1]
    assert {k: totals.get(k) for k in COUNT_KEYS} == {k: counted[k] for k in COUNT_KEYS}
    model = calls["d4_model_counts"][-1][1]
    assert {k: totals.get(k) for k in D4_KEYS} == {k: model[k] for k in D4_KEYS}
    assert totals.get("dry_ticket") == calls["dry_ticket"][-1][1], "not the plan's"
    _clean(caplog)


def _format_of(node, constants):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def _plain_arg(node, caught):
    if isinstance(node, ast.Name):
        return node.id not in caught
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Attribute) and node.attr == "__name__":
        inner = node.value
        return (
            isinstance(inner, ast.Call)
            and getattr(inner.func, "id", "") == "type"
            and len(inner.args) == 1
            and isinstance(inner.args[0], ast.Name)
        )
    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "len":
        return len(node.args) == 1 and not node.keywords
    return False


def test_import1_job_j39_log_calls_fixed_forms():
    tree = ast.parse(_job_source())
    bad = []
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    constants[target.id] = node.value.value
    caught = {
        n.name for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.name
    }
    getters = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Name) and f.id == "print":
            bad.append("print at %d" % node.lineno)
        if isinstance(f, ast.Attribute) and f.attr == "getLogger":
            getters.append(node)
    assert len(getters) == 1, "not one getLogger call"
    first = getters[0].args[0] if getters[0].args else None
    assert isinstance(first, ast.Constant) and first.value == JOB_LOGGER
    loggers = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.value is getters[0]:
            loggers.update(t.id for t in node.targets if isinstance(t, ast.Name))
    assert loggers, "the logger is not bound to a module name"
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        owner = node.func.value
        if not (isinstance(owner, ast.Name) and owner.id in loggers):
            continue
        where = "line %d" % node.lineno
        if node.func.attr not in LOG_METHODS:
            bad.append("%s: method %s" % (where, node.func.attr))
            continue
        if node.keywords:
            bad.append("%s: a keyword" % where)
        fmt = _format_of(node.args[0], constants) if node.args else None
        if not (isinstance(fmt, str) and fmt.startswith("%s ")):
            bad.append("%s: the format" % where)
            continue
        rest = node.args[1:]
        if not all(_plain_arg(a, caught) for a in rest):
            bad.append("%s: an argument" % where)
        holes = len(re.findall(r"%[sd]", fmt.replace("%%", "")))
        if holes != len(rest):
            bad.append("%s: %d holes, %d arguments" % (where, holes, len(rest)))
    assert bad == [], bad


# ---------------------------------------------------------------------------
# RED rows: the dry rows of the file source
# ---------------------------------------------------------------------------


def test_import1_job_j50_line_bound_source_unreadable(monkeypatch, caplog):
    rec = _rec()
    with monkeypatch.context() as mp:
        mp.setattr(rec, "MAX_LINES", 3)
        objs = [_obj(listing="L%d" % n) for n in range(1, 5)]
        job, store, code, _ = _run_dry_file(mp, caplog, objs)
        assert code == 2, "an object over the line bound must refuse the run"
        assert _totals(caplog).get("source_unreadable") == 1
        warns = _warnings(caplog)
        assert warns == ["%s source unreadable (too_many_lines)" % PREFIX], warns
        assert store.writes == []
        _clean(caplog)
    caplog.clear()
    long_line = b"x" * (rec.MAX_LINE_BYTES + 1) + b"\n"
    data = _lines([_obj()]) + long_line
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, data=data)
    totals = _totals(caplog)
    assert code == 0, "a line over the line limit must not end the run"
    assert totals.get("line_too_long") == 1, totals.get("line_too_long")
    assert totals.get("records") == 1, "the run did not go on after the long line"
    _clean(caplog)


def test_import1_job_j51_nan_score_line_not_a_record(monkeypatch, caplog):
    obj = _obj()
    obj["collector"]["score"] = float("nan")
    data = json.dumps(obj).encode("ascii") + b"\n"
    assert b"NaN" in data, "premise: the line holds a NaN"
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, data=data)
    totals = _totals(caplog)
    assert code == 0
    assert totals.get("line_not_json") == 1, totals.get("line_not_json")
    assert totals.get("records") == 0 and _accepted(totals) == 0, totals
    _clean(caplog)


def _house(oid, host, seen, size, **extra):
    """A kb_offers row as the snapshot reads it back (its times with an offset)."""
    text = seen.isoformat()
    row = {
        "id": oid,
        "variant_id": size,
        "merchant_id": host,
        "market": "BH",
        "amount": 25.5,
        "observed_currency": "BHD",
        "evidence_rung": "platform_api",
        "size_ml": 100.0,
        "list_vs_sale": "unknown",
        "in_stock": True,
        "first_seen": text,
        "last_seen": text,
        "captured_at": text,
        "canonical_url": _origin(host) + "/p/" + oid,
    }
    row.update(extra)
    return row


def _run_d4(monkeypatch, caplog, offers, objs=None, **kw):
    objs = objs if objs is not None else [_obj(seen=D4_NOW - HOUR)]
    shops = [_shop(HOST, now=D4_NOW), _shop(OTHER, now=D4_NOW)]
    return _run_dry_file(
        monkeypatch, caplog, objs, now=D4_NOW, shops=shops, offers=offers, **kw
    )


def _product_of(monkeypatch, caplog, run):
    """The product id the judge gives the row's record, read from one run of it."""
    judge = _judge()
    real, seen = judge.judge, []

    def spy(*args, **kwargs):
        verdict = real(*args, **kwargs)
        seen.append(getattr(verdict, "product_id", None))
        return verdict

    with monkeypatch.context() as mp:
        mp.setattr(judge, "judge", spy)
        run(mp)
    caplog.clear()
    ids = [pid for pid in seen if isinstance(pid, str) and pid]
    assert ids, "premise: the judge names the record's product"
    return ids[0]


def _d4_only(caplog, code, data, key, records=1):
    assert code == 0, "the dry run did not end done"
    totals = _totals(caplog)
    assert _accepted(totals) == records, "premise: the records are accepted"
    got = {k: totals.get(k) for k in D4_KEYS}
    want = dict(dict.fromkeys(D4_KEYS, 0), **{key: 1})
    assert got == want, got
    _in_ticket(totals, data)
    return totals


def test_import1_job_j52_d4_sizes_shop_bound(monkeypatch, caplog):
    monkeypatch.setattr(_spf(), "SV0_MAX_SHOPS", 1)
    offers = [_house("h-1", OTHER, D4_NOW - HOUR, _size_of(HOST))]
    objs = [_obj(seen=D4_NOW - 2 * HOUR)]
    _, _, code, data = _run_d4(monkeypatch, caplog, offers, objs)
    _d4_only(caplog, code, data, "d4_sizes_shop_bound")
    _clean(caplog)


def test_import1_job_j53_d4_sizes_row_bound(monkeypatch, caplog):
    monkeypatch.setattr(_spf(), "SV0_OFFER_ROWS_LIMIT", 3)
    offers = [
        _house("h-1", OTHER, D4_NOW - HOUR, _size_of(HOST)),
        _house("h-2", OTHER, D4_NOW - 2 * HOUR, _size_of(HOST)),
    ]
    objs = [_obj(seen=D4_NOW - 2 * HOUR)]
    _, _, code, data = _run_d4(monkeypatch, caplog, offers, objs)
    _d4_only(caplog, code, data, "d4_sizes_row_bound")
    _clean(caplog)


def test_import1_job_j54_d4_sizes_left_feed(monkeypatch, caplog):
    offers = [_house("h-1", HOST, D4_NOW - 20 * HOUR, "v-house", size_ml=50.0)]
    _, _, code, data = _run_d4(monkeypatch, caplog, offers)
    _d4_only(caplog, code, data, "d4_sizes_left_feed")
    _clean(caplog)


def test_import1_job_j55_d4_prices_far(monkeypatch, caplog):
    offers = [_house("h-1", OTHER, D4_NOW - HOUR, _size_of(HOST), amount=10.0)]
    objs = [
        _obj(seen=D4_NOW - 2 * HOUR),
        _obj(host=OTHER, listing="L2", size="50", seen=D4_NOW - HOUR),
    ]
    _, _, code, data = _run_d4(monkeypatch, caplog, offers, objs)
    _d4_only(caplog, code, data, "d4_prices_far", records=2)
    _clean(caplog)


def test_import1_job_j56_d4_sizes_collide(monkeypatch, caplog):
    rung = importlib.import_module("scripts.kb_import_categories").IMPORT_RUNG
    stamp = D4_NOW - 2 * HOUR
    offers = [
        _house("h-1", HOST, stamp, _size_of(HOST), amount=10.0, list_vs_sale="list"),
        _house(
            "o-0",
            HOST,
            stamp,
            _size_of(HOST),
            amount=8.0,
            list_vs_sale="sale",
            evidence_rung=rung,
        ),
    ]
    staged = {
        "record_sha256": "d" * 64,
        "variant_id": _size_of(HOST),
        "merchant_id": HOST,
        "write_state": "written",
        "offers_written": 1,
        "offer_id_a": "o-0",
        "offer_id_b": None,
        "offer_stamp": stamp.isoformat(),
        "observed_at": stamp.isoformat(),
        "state": "accepted",
    }
    _, _, code, data = _run_d4(monkeypatch, caplog, offers, records=[staged])
    totals = _d4_only(caplog, code, data, "d4_sizes_collide")
    assert totals.get("d4_pair_stands") == 1, "premise: the house row stands"
    _clean(caplog)


def test_import1_job_j57_d4_card_prices_moved(monkeypatch, caplog):
    deny = importlib.import_module("app.services.deny_hosts")
    monkeypatch.setattr(
        deny,
        "kb_source_allowed",
        lambda url: isinstance(url, str) and url.startswith("https://"),
    )
    offers = [_house("h-1", OTHER, D4_NOW - 3 * HOUR, _size_of(HOST))]
    pid = _product_of(monkeypatch, caplog, lambda mp: _run_d4(mp, caplog, offers))
    variants = [{"id": _size_of(HOST), "product_id": pid}]
    _, _, code, data = _run_d4(monkeypatch, caplog, offers, variants=variants)
    _d4_only(caplog, code, data, "d4_card_prices_moved")
    _clean(caplog)


def test_import1_job_j58_read_not_a_list_fails(monkeypatch, caplog):
    job = _job()
    odd = {job.CLOSINGS_TABLE: {"x": 1}}
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, odd=odd)
    assert code == 2, "a read that is not a list must fail the run"
    totals = _totals(caplog)
    assert totals.get("store_read_failed") == 1, totals.get("store_read_failed")
    form = re.compile(re.escape(PREFIX) + r" store read failed \([A-Za-z_]+\)$")
    assert [w for w in _warnings(caplog) if form.match(w)], "the warning is missing"
    printed = [k for k in _plan().TICKET_KEYS if k in totals]
    assert printed == [] and "dry_ticket" not in totals, printed
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j59_closings_over(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "CLOSINGS_MAX_ROWS"), "the range read has no bound of rows"
    bound = job.PAGE + 1
    assert bound == 1001, "premise: the bound is crossed on the second page"
    monkeypatch.setattr(job, "CLOSINGS_MAX_ROWS", bound)
    closings = [_closing("h%d.example.test" % n) for n in range(bound)]
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, closings=closings)
    assert code == 2
    assert _totals(caplog).get("closings_over") == 1
    warns = _warnings(caplog)
    assert "%s refused closings_over" % PREFIX in warns, warns
    _clean(caplog)


def test_import1_job_j60_d4_snapshot_over(monkeypatch, caplog):
    job = _job()
    _attr(job, "SNAPSHOT_MAX_ROWS")
    monkeypatch.setattr(job, "SNAPSHOT_MAX_ROWS", 1)
    offers = [
        _house("h-%d" % n, HOST, NOW - HOUR, "v-%d" % n, size_ml=float(n))
        for n in (1, 2, 3)
    ]
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, offers=offers)
    assert code == 2
    totals = _totals(caplog)
    assert totals.get("d4_snapshot_over") == 1
    warns = _warnings(caplog)
    assert "%s refused d4_snapshot_over" % PREFIX in warns, warns
    printed = [k for k in D4_KEYS if k in totals]
    assert printed == [] and "dry_ticket" not in totals, printed
    _clean(caplog)


def _members(entry):
    if isinstance(entry, tuple):
        return list(entry)
    if dataclasses.is_dataclass(entry):
        return [getattr(entry, f.name) for f in dataclasses.fields(entry)]
    slots = getattr(type(entry), "__slots__", None)
    if slots:
        return [getattr(entry, s) for s in slots]
    return list(vars(entry).values())


def _flat(value):
    if isinstance(value, (int, str, datetime)):
        return True
    if isinstance(value, tuple):
        return len(value) <= 2 and all(isinstance(v, str) for v in value)
    return False


def test_import1_job_j61_plan_entry_stays_slim():
    job = _job()
    raw = json.dumps(_obj()).encode("utf-8")
    record = _rec().parse_line(raw, 1, NOW).record
    assert record is not None, "premise: the invented line reads as a record"
    entry = _attr(job, "_plan_entry")(1, record, HOST, "v-1")
    members = _members(entry)
    assert members, "the plan entry has no members"
    assert not [m for m in members if m is record], "the parsed record is kept"
    assert all(_flat(m) for m in members), [type(m).__name__ for m in members]


# ---------------------------------------------------------------------------
# RED rows: a fresh builder per request, the shop's own rows, the plan's size,
# the keyset, the arguments, an unforeseen error, the take-down's key
# ---------------------------------------------------------------------------


def _root_ok(node, params, tops):
    """A read's callable starts its chain at store, at a call of a module-level
    function, at a module the job imports, or at a call of a parameter of a
    function around it (a callable handed in, called afresh)."""
    cur = node
    while True:
        if isinstance(cur, ast.Call):
            f = cur.func
            if isinstance(f, ast.Name):
                return f.id in tops or f.id in params
            cur = f.value if isinstance(f, ast.Attribute) else None
        elif isinstance(cur, ast.Attribute):
            cur = cur.value
        elif isinstance(cur, ast.Name):
            return cur.id == "store" or cur.id in tops
        else:
            return False


def _lambda_roots(tree):
    """The lines of every argument-free lambda handed to a call whose chain starts
    at a local name (a query object made outside the callable)."""
    tops = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            tops.update((a.asname or a.name).split(".")[0] for a in node.names)
    params = {}
    for func in ast.walk(tree):
        if isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names = {a.arg for a in func.args.args + func.args.kwonlyargs}
            for node in ast.walk(func):
                if isinstance(node, ast.Lambda):
                    params.setdefault(id(node), set()).update(names)
    bad = []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        for arg in list(call.args) + [k.value for k in call.keywords]:
            if not (isinstance(arg, ast.Lambda) and not arg.args.args):
                continue
            if not isinstance(arg.body, (ast.Call, ast.Attribute, ast.Name)):
                continue
            if not _root_ok(arg.body, params.get(id(arg), set()), tops):
                bad.append(arg.lineno)
    return sorted(set(bad))


def _bound_args(calls, name, real):
    """A spy that keeps every call's arguments by parameter name."""
    sig = inspect.signature(real)

    def spy(*args, **kwargs):
        calls.setdefault(name, []).append(sig.bind(*args, **kwargs).arguments)
        return real(*args, **kwargs)

    return spy


def test_import1_job_j62_fresh_builder_per_request(monkeypatch, caplog):
    job = _job()
    bad = _lambda_roots(ast.parse(_job_source()))
    assert bad == [], "a read's builder made outside its callable at %s" % bad
    for name in ("PAGE", "KEYSET_PAGE"):
        _attr(job, name)
        monkeypatch.setattr(job, name, 2)
    size, recent = _size_of(HOST), NOW - 2 * HOUR
    old, three = NOW - timedelta(days=40), NOW - timedelta(days=3)
    offers, records = [], []
    for n in (1, 2, 3):
        offers.append(_house("s-%d" % n, HOST, recent, "v-s%d" % n))
        offers.append(_house("z-%d" % n, OTHER, recent, size))
        offers.append(_house("f-%d" % n, OTHER, recent, "v-p%d" % n))
        offers.append(_house("p-%d" % n, HOST, old, size))
        mark = "abc"[n - 1]
        records.append(_staged("withdrawn", three, mark * 64, "r-%d" % n))
        own = _written(HOST, str(n + 3) * 64, ("q-%d" % n, None))
        own["variant_id"] = "v-o%d" % n
        records.append(own)
    pid = _product_of(
        monkeypatch,
        caplog,
        lambda mp: _run_dry_file(mp, caplog, offers=offers, records=records),
    )
    variants = [{"id": "v-p%d" % n, "product_id": pid} for n in (1, 2, 3)]
    plan = _plan()
    calls = {}
    for name in ("d4_model_counts", "own_row_ids"):
        monkeypatch.setattr(plan, name, _bound_args(calls, name, getattr(plan, name)))
    _, store, code, _ = _run_dry_file(
        monkeypatch, caplog, offers=offers, variants=variants, records=records
    )
    assert code == 0, "the dry run did not end done"
    assert set(calls) == {"d4_model_counts", "own_row_ids"}, sorted(calls)
    model = calls["d4_model_counts"][-1]
    have = {row.get("id") for row in model["before"] if isinstance(row, dict)}
    for prefix in ("s", "z", "f", "p"):
        ids = {"%s-%d" % (prefix, n) for n in (1, 2, 3)}
        assert ids <= have, "the %s rows are not all in BEFORE" % prefix
    sizes = [sorted(ids) for ids in model["products"].values()]
    assert ["v-p1", "v-p2", "v-p3"] in sizes, "the product's sizes are not all read"
    staged = calls["own_row_ids"][-1]["staged"]
    shas = {row.get("record_sha256") for row in staged if isinstance(row, dict)}
    for mark in ("a", "b", "c", "4", "5", "6"):
        assert mark * 64 in shas, "a staged row is not handed to own_row_ids"
    for table, steps in store.requests:
        bounds = [s for s in steps if s[0] in ("range", "limit")]
        keys = [s for s in steps if s[0] in ("gt", "gte") and s[1] in KEY_COLUMNS]
        assert len(bounds) <= 1, "%s: %d ranges or limits" % (table, len(bounds))
        assert len(keys) <= 1, "%s: %d key filters" % (table, len(keys))
        empty = [s for s in steps if s[0] in ("gt", "gte") and s[2] == ""]
        assert empty == [], "%s: a key filter with an empty value" % table
    _clean(caplog)


def test_import1_job_j63_shop_own_rows_are_not_house_rows(monkeypatch, caplog):
    rung = importlib.import_module("scripts.kb_import_categories").IMPORT_RUNG
    seen = D4_NOW - 20 * HOUR
    offers = [_house("h-1", HOST, seen, "v-house", size_ml=50.0, evidence_rung=rung)]
    own = {
        "record_sha256": "9" * 64,
        "merchant_id": HOST,
        "variant_id": "v-house",
        "write_state": "written",
        "offers_written": 1,
        "offer_id_a": "h-1",
        "offer_id_b": None,
        "offer_stamp": seen.isoformat(),
        "observed_at": seen.isoformat(),
        "state": "accepted",
    }
    _, _, code, data = _run_d4(monkeypatch, caplog, offers, records=[own])
    assert code == 0, "the dry run did not end done"
    totals = _totals(caplog)
    assert _accepted(totals) == 1, "premise: the record is accepted"
    assert totals.get("d4_sizes_left_feed") == 0, totals.get("d4_sizes_left_feed")
    _in_ticket(totals, data)
    _clean(caplog)


def test_import1_job_j64_plan_kept_small_and_planned_rows_counted(monkeypatch, caplog):
    job = _job()
    real = _attr(job, "_pass_two")
    kept = []

    def spy(*args, **kwargs):
        answer = real(*args, **kwargs)
        kept.append(answer)
        return answer

    monkeypatch.setattr(job, "_pass_two", spy)
    objs = [_obj(listing="L1", size="30"), _obj(listing="L2", size="50")]
    _, _, code, _ = _run_dry_file(monkeypatch, caplog, objs)
    assert code == 0 and len(kept) == 1, "pass 2 did not run once"
    members = _members(kept[0])
    lists = [m for m in members if isinstance(m, list)]
    assert len(lists) == 1, "the plan keeps not one list of entries"
    assert len(lists[0]) == 2, "premise: two entries kept"
    for entry in lists[0]:
        assert all(_flat(m) for m in _members(entry)), "an entry is not flat"
    for member in members:
        if isinstance(member, list):
            continue
        if isinstance(member, (set, frozenset)):
            assert all(isinstance(v, str) for v in member), "a set of no text"
            continue
        assert isinstance(member, int), "the plan keeps a %s" % type(member).__name__
    _clean(caplog)
    caplog.clear()
    monkeypatch.setattr(job, "SNAPSHOT_MAX_ROWS", 1)
    _, store, code, _ = _run_dry_file(monkeypatch, caplog, objs)
    assert code == 2, "planned rows over the row bound must refuse the run"
    totals = _totals(caplog)
    assert totals.get("d4_snapshot_over") == 1
    assert "%s refused d4_snapshot_over" % PREFIX in _warnings(caplog)
    printed = [k for k in D4_KEYS if k in totals]
    assert printed == [] and "dry_ticket" not in totals, printed
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j65_keyset_strict(monkeypatch, caplog):
    job = _job()
    _attr(job, "KEYSET_PAGE")
    monkeypatch.setattr(job, "KEYSET_PAGE", 2)
    reason = _judge().REJUDGE_REASONS[0]
    row = {"record_sha256": "1" * 64, "merchant_id": HOST, "state": "held"}
    row["reason"] = reason
    again = dict(row, record_sha256="2" * 64)
    form = re.compile(re.escape(PREFIX) + r" store read failed \([A-Za-z_]+\)$")
    for label, answer in (("no mapping", [row, 7]), ("same page", [row, again])):
        with monkeypatch.context() as mp:
            store = _store(job)
            store.odd[job.RECORDS_TABLE] = answer
            mp.setenv("KB_IMPORT_HELD_LIMIT", "10")
            caplog.clear()
            code = _run_source(mp, caplog, store, "held")
            assert code == 2, "%s: the read did not fail" % label
            totals = _totals(caplog)
            assert totals.get("store_read_failed") == 1, label
            assert "held_read" not in totals, "%s: a count after a failed read" % label
            assert [w for w in _warnings(caplog) if form.match(w)], label
            assert store.writes == [], label
            _clean(caplog)


def test_import1_job_j66_bad_argument_refused(monkeypatch, caplog, capsys):
    job = _job()
    for n, word in enumerate(("--zz-unheard", "-h")):
        with monkeypatch.context() as mp:
            store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
            _no_admin(mp)
            mp.setattr(_common(), "_now", lambda: NOW)
            _file_knobs(mp)
            _logs(caplog)
            caplog.clear()
            capsys.readouterr()
            try:
                code = job.main([word], client=store)
            except SystemExit as exc:
                code = "exit %s" % (exc.code,)
            out = capsys.readouterr()
            assert code == 2, "argument %d: not refused with exit 2" % n
            warns = _warnings(caplog)
            assert "%s refused bad_argument" % PREFIX in warns, warns
            assert _totals(caplog).get("bad_argument") == 1, n
            lines = [r.getMessage() for r in caplog.records]
            lines += out.out.splitlines() + out.err.splitlines()
            text = re.compile(r"(?<![\w-])" + re.escape(word) + r"(?![\w-])")
            said = [ln for ln in lines if text.search(ln)]
            assert said == [], "argument %d: its text stands in a line" % n
            assert store.writes == [], n
            _clean(caplog)
    caplog.clear()
    assert job.main(["--zz-unheard"]) == 0, "off returns before any argument is read"
    assert _warnings(caplog) == [], "off logged a warning"


def test_import1_job_j67_unforeseen_error_names_its_type(monkeypatch, caplog):
    _job()
    detail = "zq private detail"

    def boom(*args, **kwargs):
        raise RuntimeError(detail)

    monkeypatch.setattr(_plan(), "plan_outcomes", boom)
    _, store, code, _ = _run_dry_file(monkeypatch, caplog)
    assert code == 2, "an unforeseen error must end the run with exit 2"
    assert _totals(caplog).get("internal_error") == 1
    warns = _warnings(caplog)
    assert warns == ["%s internal error (RuntimeError)" % PREFIX], warns
    assert detail not in caplog.text, "the exception's text stands in a line"
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j68_takedown_closing_key(monkeypatch, caplog):
    job = _job()
    form = _attr(job, "_takedown_sha")
    want = hashlib.sha256(b"takedown\nh.example.test\nw1").hexdigest()
    assert form("h.example.test", "w1") == want, "not the take-down's closing key"
    key = _judge().host_key(HOST)
    sha = hashlib.sha256(("takedown\n%s\nw1" % key).encode("utf-8")).hexdigest()
    closing = dict(_closing(key), opened_sha256=sha)
    store = _store(job, shops=[_shop(HOST)], closings=[closing])
    knobs = {"KB_IMPORT_TAKEDOWN_HOST": HOST, "KB_IMPORT_TAKEDOWN_RULING": "w1"}
    code = _run_source(monkeypatch, caplog, store, "takedown", **knobs)
    assert code == 2, "a take-down word already used must refuse the run"
    assert _totals(caplog).get("takedown_word_used") == 1
    assert "%s refused takedown_word_used" % PREFIX in _warnings(caplog)
    assert store.writes == []
    _clean(caplog)


# ---------------------------------------------------------------------------
# RED rows: every refusing knob, the gzip object, the save's items, the held
# limit, the size answer, the caps, the passes, every page, the take-down's key
# ---------------------------------------------------------------------------


def _knob_cases():
    """(source, knobs of the run, the refused knob's name, its bad value or None for
    unset)."""
    reason = _judge().REJUDGE_REASONS[0]
    files = {"KB_IMPORT_BUCKET": BUCKET, "KB_IMPORT_OBJECT": OBJECT}
    down = {"KB_IMPORT_TAKEDOWN_HOST": HOST, "KB_IMPORT_TAKEDOWN_RULING": "w1"}
    clear = {"KB_IMPORT_CLEAR_HOST": HOST, "KB_IMPORT_CLEAR_RULING": "w1"}
    percent = HOST.replace(".", "%.", 1)
    comma = HOST.replace(".", ",", 1)
    long = ("a" * 60 + ".") * 4 + "example.test"
    return [
        ("file", files, "KB_IMPORT_BUCKET", None),
        ("file", files, "KB_IMPORT_OBJECT", "  "),
        ("file", files, "KB_IMPORT_PLAIN_BYTES", "abc"),
        ("file", files, "KB_IMPORT_ALLOWED_HOSTS", HOST + ",,"),
        ("held", {}, "KB_IMPORT_HELD_REASONS", "no_such_reason"),
        ("held", {}, "KB_IMPORT_HELD_REASONS", reason + "," + reason),
        ("held", {}, "KB_IMPORT_HELD_REASONS", "past_refusal"),
        ("held", {}, "KB_IMPORT_HELD_LIMIT", "x"),
        ("held", {}, "KB_IMPORT_HELD_LIMIT", "0"),
        ("takedown", down, "KB_IMPORT_TAKEDOWN_HOST", percent),
        ("takedown", down, "KB_IMPORT_TAKEDOWN_HOST", comma),
        ("clear", clear, "KB_IMPORT_CLEAR_HOST", percent),
        ("clear", clear, "KB_IMPORT_CLEAR_HOST", comma),
        ("takedown", down, "KB_IMPORT_TAKEDOWN_HOST", long),
        ("clear", clear, "KB_IMPORT_CLEAR_HOST", long),
        ("takedown", down, "KB_IMPORT_TAKEDOWN_RULING", "a" * 33),
        ("takedown", down, "KB_IMPORT_TAKEDOWN_RULING", "W1"),
        ("clear", clear, "KB_IMPORT_CLEAR_RULING", "a" * 33),
        ("clear", clear, "KB_IMPORT_CLEAR_RULING", "W1"),
        ("clear", clear, "KB_IMPORT_CLEAR_SUBDOMAINS", "maybe"),
    ]


def test_import1_job_j69_every_refusing_knob(monkeypatch, caplog):
    job = _job()
    _logs(caplog)
    for n, (source, knobs, name, value) in enumerate(_knob_cases()):
        with monkeypatch.context() as mp:
            store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
            built = _no_admin(mp)
            mp.setattr(_common(), "_now", lambda: NOW)
            _source_knobs(mp, source, **knobs)
            if value is None:
                mp.delenv(name, raising=False)
            else:
                mp.setenv(name, value)
            caplog.clear()
            code = job.main([], client=store)
            where = "case %d (%s)" % (n, name)
            assert code == 2, where + ": a bad knob must refuse the run"
            assert store.calls == [] and built == [], where + ": the store was touched"
            warns = _warnings(caplog)
            assert warns == ["%s knob refused (%s)" % (PREFIX, name)], (where, warns)
            assert _totals(caplog) == {"knob_refused": 1}, where
            if value is not None and value.strip():
                msgs = [r.getMessage() for r in _ours(caplog)]
                said = [m for m in msgs if value.strip() in m]
                assert said == [], where + ": the value stands in a line"
            _clean(caplog)


def _run_named(monkeypatch, caplog, store, name):
    """A DRY run of the file source over the object of the given name."""
    job = _job()
    _no_admin(monkeypatch)
    monkeypatch.setattr(_common(), "_now", lambda: NOW)
    _file_knobs(monkeypatch)
    monkeypatch.setenv("KB_IMPORT_OBJECT", name)
    _logs(caplog)
    return job.main([], client=store)


def test_import1_job_j70_gzip_object_read_as_plain(monkeypatch, caplog):
    job = _job()
    plain = _lines([_obj(), _refusal_line(OTHER, NOW - timedelta(hours=2))])
    shops = [_shop(HOST), _shop(OTHER)]
    _run_dry_file(monkeypatch, caplog, data=plain, shops=shops)
    first = _totals(caplog)
    assert _accepted(first) == 1, "premise: the invented record is accepted"
    packed = gzip.compress(plain, mtime=0)
    store = _store(job, shops=shops, objects={(BUCKET, GZ_OBJECT): packed})
    caplog.clear()
    assert _run_named(monkeypatch, caplog, store, GZ_OBJECT) == 0, "the gzip object"
    second = _totals(caplog)
    same = {k: v for k, v in second.items() if k != "dry_ticket"}
    assert same == {k: v for k, v in first.items() if k != "dry_ticket"}, "counts"
    _in_ticket(second, packed)
    _clean(caplog)
    broken = packed[: len(packed) // 2]
    store = _store(job, shops=shops, objects={(BUCKET, GZ_OBJECT): broken})
    caplog.clear()
    code = _run_named(monkeypatch, caplog, store, GZ_OBJECT)
    assert code == 2, "a broken gzip object must refuse the run"
    assert _totals(caplog) == {"source_unreadable": 1}, "a count after a broken object"
    form = re.compile(re.escape(PREFIX) + r" source unreadable \([a-z_]+\)$")
    warns = _warnings(caplog)
    assert len(warns) == 1 and form.match(warns[0]), warns
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j71_reclose_save_items_checked(monkeypatch, caplog):
    job = _job()
    day = timedelta(days=1)
    good = _closing(HOST, NOW - 9 * day, "w1", opened=NOW - 20 * day)
    saves = [
        {"closings": [7], "spans": []},
        {"closings": [good], "spans": [7]},
        {"closings": [dict(good, host="")], "spans": []},
        {"closings": [dict(good, clear_ruling=None)], "spans": []},
        {"closings": [_closing(HOST, ruling="w1", opened=NOW - day)], "spans": []},
    ]
    datas = [b"{not json"] + [json.dumps(s).encode("ascii") for s in saves]
    form = re.compile(re.escape(PREFIX) + r" source unreadable \([a-z_]+\)$")
    knobs = {"KB_IMPORT_BUCKET": BUCKET, "KB_IMPORT_OBJECT": SAVE}
    for n, data in enumerate(datas):
        with monkeypatch.context() as mp:
            store = _store(job, objects={(BUCKET, SAVE): data})
            caplog.clear()
            code = _run_source(mp, caplog, store, "reclose", **knobs)
            assert code == 2, "save %d: not refused" % n
            assert _totals(caplog) == {"source_unreadable": 1}, "save %d: a count" % n
            warns = _warnings(caplog)
            assert len(warns) == 1 and form.match(warns[0]), (n, warns)
            assert store.writes == [], n
            _clean(caplog)


def test_import1_job_j72_held_limit_truncates(monkeypatch, caplog):
    job = _job()
    store = _store(job, records=_held_rows("1", "2"))
    code = _run_source(monkeypatch, caplog, store, "held", KB_IMPORT_HELD_LIMIT="1")
    _dark(store, job, code, caplog, "held")
    totals = _totals(caplog)
    got = {k: totals.get(k) for k in ("held_read", "truncated")}
    assert got == {"held_read": 1, "truncated": 1}, got
    _clean(caplog)


def _failed_read(caplog, code, store, label):
    """exit 2, the one count store_read_failed, one WARNING of its form, no write."""
    form = re.compile(re.escape(PREFIX) + r" store read failed \([A-Za-z_]+\)$")
    assert code == 2, "%s: the read did not fail" % label
    assert _totals(caplog) == {"store_read_failed": 1}, "%s: a count" % label
    warns = _warnings(caplog)
    assert len(warns) == 1 and form.match(warns[0]), (label, warns)
    assert store.writes == [], label
    _clean(caplog)


def test_import1_job_j73_size_answer_shape(monkeypatch, caplog):
    job = _job()
    missing = {k: v for k, v in SIZE_ANSWER.items() if k != "bytes"}
    answers = (missing, dict(SIZE_ANSWER, bytes="7340"), [dict(SIZE_ANSWER)])
    for n, answer in enumerate(answers):
        with monkeypatch.context() as mp:
            store = _store(job)
            store.size_answer = answer
            caplog.clear()
            code = _run_source(mp, caplog, store, "prune")
            _failed_read(caplog, code, store, "answer %d" % n)


def test_import1_job_j74_refusals_over_cap(monkeypatch, caplog):
    monkeypatch.setattr(_judge(), "MAX_REFUSAL_ENTRIES", 1)
    objs = [
        _refusal_line(HOST, NOW - timedelta(hours=3)),
        _refusal_line(OTHER, NOW - timedelta(hours=2)),
        _obj(),
    ]
    shops = [_shop(HOST), _shop(OTHER)]
    _, store, code, _ = _run_dry_file(monkeypatch, caplog, objs, shops=shops)
    assert code == 2, "past the refusal memory's cap the run must refuse"
    assert _totals(caplog) == {"refusals_over_cap": 1}, "a count past the cap"
    assert _warnings(caplog) == ["%s refused refusals_over_cap" % PREFIX]
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j75_duplicate_line_and_builder_refusal(monkeypatch, caplog):
    plan = _plan()
    calls = {}
    spy = _bound_args(calls, "plan_outcomes", plan.plan_outcomes)
    monkeypatch.setattr(plan, "plan_outcomes", spy)
    _, _, code, _ = _run_dry_file(monkeypatch, caplog, [_obj(), _obj()])
    assert code == 0, "the dry run did not end done"
    totals = _totals(caplog)
    assert totals.get("records") == 2 and totals.get("dup_digest") == 1, totals
    planned = list(calls["plan_outcomes"][-1]["records"])
    assert len(planned) == 1, "a line given twice: %d plan entries" % len(planned)
    _clean(caplog)
    cat = importlib.import_module("scripts.kb_import_categories")
    kind = type(cat.REGISTRY["perfume"])
    build = kind.build_rows

    def refuse_second(self, record, verdict, row, *args, **kwargs):
        if record.source.listing_id == "L2":
            return None, None, []
        return build(self, record, verdict, row, *args, **kwargs)

    monkeypatch.setattr(kind, "build_rows", refuse_second)
    calls.clear()
    caplog.clear()
    objs = [_obj(listing="L1"), _obj(listing="L2")]
    _, _, code, _ = _run_dry_file(monkeypatch, caplog, objs)
    assert code == 0, "a refused record must not end the run"
    totals = _totals(caplog)
    assert totals.get("records") == 2 and totals.get("builder_refused") == 1, totals
    planned = list(calls["plan_outcomes"][-1]["records"])
    assert len(planned) == 1, "a record the builder refuses is planned"
    _clean(caplog)


def _moved_judge(real, change):
    def changed(*args, **kwargs):
        return dataclasses.replace(real(*args, **kwargs), **change)

    return changed


def _plan_then(patcher, real_plan, judge, changed):
    def plan_then_change(*args, **kwargs):
        answer = real_plan(*args, **kwargs)
        patcher.setattr(judge, "judge", changed)
        return answer

    return plan_then_change


def test_import1_job_j76_third_pass_disagrees(monkeypatch, caplog):
    plan, judge = _plan(), _judge()
    real_plan, real_judge = plan.plan_outcomes, judge.judge
    for change in ({"state": "held"}, {"variant_id": "v-moved"}):
        where = "the judge's %s moved" % sorted(change)[0]
        with monkeypatch.context() as mp:
            changed = _moved_judge(real_judge, change)
            then = _plan_then(mp, real_plan, judge, changed)
            mp.setattr(plan, "plan_outcomes", then)
            caplog.clear()
            _, store, code, _ = _run_dry_file(mp, caplog)
            assert code == 2, where + ": a third pass that disagrees must end the run"
            assert _totals(caplog) == {"internal_error": 1}, where
            warns = _warnings(caplog)
            assert warns == ["%s internal error (PassMismatch)" % PREFIX], where
            assert store.writes == [], where
            _clean(caplog)


def test_import1_job_j77_takedown_of_the_stop_key(monkeypatch, caplog):
    job = _job()
    rows = [
        _written(HOST, "4" * 64, ("o-1", "o-2")),
        _written(HOST, "5" * 64, ("o-3", None)),
        _written(OTHER, "6" * 64, ("o-4", None)),
        _written(HOST, "7" * 64, ("o-5", None), state="withdrawn"),
    ]
    shops = [_shop(HOST), _shop(OTHER)]
    stop = _judge().STOP_KEY
    knobs = {"KB_IMPORT_TAKEDOWN_HOST": stop, "KB_IMPORT_TAKEDOWN_RULING": "w1"}
    assert hasattr(job, "IN_BYTES"), "the job holds no bound of a list's length"
    limit = max(_cost(HOST), _cost(OTHER))
    assert len(_packed([HOST, OTHER], limit)) == 2, "premise: two lists"
    with monkeypatch.context() as mp:
        mp.setattr(job, "IN_BYTES", limit)
        store = _store(job, shops=shops, records=rows)
        code = _run_source(mp, caplog, store, "takedown", **knobs)
        _dark(store, job, code, caplog, "takedown")
        totals = _totals(caplog)
        got = {k: totals.get(k) for k in ("takedown_rows", "takedown_offers")}
        assert got == {"takedown_rows": 3, "takedown_offers": 4}, got
        _clean(caplog)
    _attr(job, "KEYSET_MAX_ROWS")
    monkeypatch.setattr(job, "KEYSET_MAX_ROWS", 2)
    store = _store(job, shops=shops, records=rows)
    caplog.clear()
    code = _run_source(monkeypatch, caplog, store, "takedown", **knobs)
    assert code == 2, "a take-down read past its row bound must fail"
    assert _totals(caplog) == {"store_read_failed": 1}, "a count past the bound"
    assert _warnings(caplog) == ["%s store read failed (bound)" % PREFIX]
    _clean(caplog)


def test_import1_job_j78_every_page_checked(monkeypatch, caplog):
    job = _job()
    one, two, three = _held_rows("1", "2", "3")
    keyset = [
        ("a key twice in one page", 3, [[one, dict(one)]]),
        ("a keyset page longer than asked", 2, [[one, two, three], []]),
    ]
    for label, size, answers in keyset:
        with monkeypatch.context() as mp:
            mp.setattr(job, "KEYSET_PAGE", size)
            store = _store(job)
            store.queue[job.RECORDS_TABLE] = answers
            caplog.clear()
            code = _run_source(mp, caplog, store, "held")
            _failed_read(caplog, code, store, label)
    first, second, third = (_closing("h%d.example.test" % n) for n in (1, 2, 3))
    ranged = [
        ("a range page holding no mapping", None, [[first, 7]]),
        ("a range page longer than the page", 2, [[first, second, third], []]),
    ]
    for label, size, answers in ranged:
        with monkeypatch.context() as mp:
            if size is not None:
                mp.setattr(job, "PAGE", size)
            store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
            store.queue[job.CLOSINGS_TABLE] = answers
            caplog.clear()
            code = _run_named(mp, caplog, store, OBJECT)
            _failed_read(caplog, code, store, label)


def test_import1_job_j79_takedown_key_read_first(monkeypatch, caplog):
    job = _job()
    key = _judge().host_key(HOST)
    sha = hashlib.sha256(("takedown\n%s\nw1" % key).encode("utf-8")).hexdigest()
    closing = dict(_closing(key), opened_sha256=sha)
    store = _store(job, shops=[_shop(HOST)], closings=[closing])
    store.odd["kb_merchants"] = {"shops": "refused"}
    knobs = {"KB_IMPORT_TAKEDOWN_HOST": HOST, "KB_IMPORT_TAKEDOWN_RULING": "w1"}
    code = _run_source(monkeypatch, caplog, store, "takedown", **knobs)
    assert code == 2, "a take-down word already used must refuse the run"
    assert _totals(caplog) == {"takedown_word_used": 1}, "the key is not read first"
    assert _warnings(caplog) == ["%s refused takedown_word_used" % PREFIX]
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j80_held_body_of_another_record(monkeypatch, caplog):
    job = _job()
    digest, body = _held_body(HOST)
    assert digest != "1" * 64, "premise: the body is another record's"
    bodies = [{"record_sha256": "1" * 64, "record": body}]
    store = _store(job, records=_held_rows("1"), bodies=bodies)
    code = _run_source(monkeypatch, caplog, store, "held")
    _dark(store, job, code, caplog, "held")
    totals = _totals(caplog)
    keys = ("held_read", "held_unreadable", "held_changed", "held_accepted")
    got = {k: totals.get(k) for k in keys}
    assert got == dict(zip(keys, (1, 1, 0, 0))), got
    _clean(caplog)


# ---------------------------------------------------------------------------
# the reads in batches: an empty answer ends a read; lists by their sent length
# ---------------------------------------------------------------------------


def _hosts(count):
    """Invented shops beside HOST, in their own order."""
    return ["s%02d-%s" % (n, HOST) for n in range(1, count + 1)]


def _cost(value):
    """What a value costs in a list at most: its text with a backslash before each
    backslash and each quote mark, percent-encoded whole, and nine characters for
    two quote marks and a comma as they are sent."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return len(urllib.parse.quote(escaped, safe="")) + 9


def _packed(values, bound):
    """The lists the bound allows: the values in their order, a list closed before a
    value would lift its cost over the bound, one value at least in a list."""
    out, used = [], 0
    for value in values:
        cost = _cost(value)
        if out and used + cost <= bound:
            out[-1].append(value)
            used += cost
        else:
            out.append([value])
            used = cost
    return out


def _reads(store):
    """The stand-in's requests as reads: requests that differ only in their paging
    (the range, the limit, the keyset's own filter). A later page (the keyset's own
    filter, or a range past the first row) joins the last read of the same table
    and other steps, also when other requests stand between them (a source that
    reads a page's bodies before it asks for the next page): (table and other
    steps, the first request's steps, the count of rows each request was answered)."""
    out = []
    for (table, steps), size in zip(store.requests, store.answered):
        later = [s for s in steps if s[0] == "gt" and s[1] in KEY_COLUMNS]
        later += [s for s in steps if s[0] == "range" and s[1] > 0]
        paging = later + [s for s in steps if s[0] in ("range", "limit")]
        key = (table, [s for s in steps if s not in paging])
        same = [read for read in out if read[0] == key]
        if later and same:
            same[-1][2].append(size)
        else:
            out.append((key, steps, [size]))
    return out


def _paged_read(steps):
    """True for a request of a read in pages: a range, or a limit after an ascending
    order on a key column (the keyset's form)."""
    kinds = [step[0] for step in steps]
    keyed = [s for s in steps if s[0] == "order" and s[1] in KEY_COLUMNS and not s[2]]
    return "range" in kinds or ("limit" in kinds and bool(keyed))


def _ends_well(steps, sizes):
    """A read's end: an empty last answer, or as many rows as its list of digests
    holds (the one limit a read of these rows reaches)."""
    if sizes[-1] == 0:
        return True
    lists = [s[2] for s in steps if s[0] == "in" and s[1] == "record_sha256"]
    return len(lists) == 1 and sum(size or 0 for size in sizes) == len(lists[0])


def _run_wide(mp, caplog, store, source, knobs):
    """One dry run of a source over a prepared stand-in."""
    if source == "file":
        return _run_named(mp, caplog, store, OBJECT)
    return _run_source(mp, caplog, store, source, **knobs)


def _wide_file(job, hosts, shops):
    """The file source's wide store: one record a shop of one size, eight of them
    staged already; old and recent house rows; staged and own rows; closings, the
    last one on the last shop."""
    rec = _rec()
    objs = [_obj(host=host) for host in hosts]
    old, recent = NOW - timedelta(days=40), NOW - 2 * HOUR
    offers, records = [], []
    for line_no, obj in enumerate(objs[1:9], 2):
        raw = json.dumps(obj).encode("utf-8")
        sha = rec.record_digest(rec.parse_line(raw, line_no, NOW).record)
        known = dict(record_sha256=sha, state="accepted", write_state="written")
        records.append(known)
    for n in range(1, 10):
        offers.append(_house("a-%d" % n, hosts[0], old, _size_of(hosts[0])))
        fresh = _house("r-%d" % n, hosts[2], recent, "v-r%d" % n)
        offers.append(dict(fresh, size_ml=float(n)))
        staged = _staged("withdrawn", NOW - timedelta(days=3), str(n) * 64, "g-%d" % n)
        staged.update(merchant_id=hosts[1], variant_id=_size_of(hosts[1]))
        records.append(staged)
        own = _written(hosts[3], ("a%d" % n) * 32, ("q-%d" % n, None))
        own["variant_id"] = "v-o%d" % n
        records.append(own)
    key = _judge().host_key
    closings = [_closing(key("c%02d-%s" % (n, HOST))) for n in range(1, 10)]
    closings.append(_closing(key(hosts[-1])))
    return _store(
        job,
        shops=shops,
        records=records,
        offers=offers,
        closings=closings,
        objects={(BUCKET, OBJECT): _lines(objs)},
    )


def _wide_store(job, source):
    """An invented store whose reads of one source's dry run hold more rows than CAP,
    and the source's knobs: ten shops; nine rows or more wherever the source reads
    rows (reclose and prune read none)."""
    hosts = _hosts(10)
    shops = [_shop(host) for host in hosts]
    judge = _judge()
    if source == "file":
        return _wide_file(job, hosts, shops), {}
    if source == "held":
        held = _held_rows("0")[0]
        rows = [dict(held, record_sha256="%064x" % n) for n in range(1, 81)]
        return _store(job, shops=shops, records=rows), {}
    if source == "takedown":
        rows = []
        for n in range(1, 10):
            rows.append(_written(hosts[-1], str(n) * 64, ("t-%d" % n, None)))
        knobs = {
            "KB_IMPORT_TAKEDOWN_HOST": judge.STOP_KEY,
            "KB_IMPORT_TAKEDOWN_RULING": RULING,
        }
        return _store(job, shops=shops, records=rows), knobs
    if source == "clear":
        key, parent = judge.host_key(hosts[0]), judge.host_chain(hosts[0])[1]
        rows = []
        for n in range(9):
            rows.append(dict(_closing(key), opened_sha256="%064x" % n))
            rows.append(dict(_closing(parent), opened_sha256="%064x" % (n + 9)))
        knobs = {"KB_IMPORT_CLEAR_HOST": hosts[0], "KB_IMPORT_CLEAR_RULING": RULING}
        return _store(job, closings=rows), knobs
    if source == "reclose":
        saved = {"closings": [_closing(HOST), _closing(OTHER)], "spans": []}
        data = json.dumps(saved).encode("ascii")
        knobs = {"KB_IMPORT_BUCKET": BUCKET, "KB_IMPORT_OBJECT": SAVE}
        return _store(job, objects={(BUCKET, SAVE): data}), knobs
    return _store(job), {}


def _staged_row(sha, host, size, seen, state="written", written=1):
    """A staging row of one pair with every staged column."""
    row = _written(host, sha, ("i-" + sha[:2], None), state=state)
    row.update(variant_id=size, offers_written=written)
    row["observed_at"] = row["offer_stamp"] = seen.isoformat()
    return row


def _planned(monkeypatch, caplog, shops, objs):
    """The plan's entries of the invented lines, read from one run over empty tables."""
    plan = _plan()
    calls = {}
    name = "plan_outcomes"
    with monkeypatch.context() as mp:
        mp.setattr(plan, name, _bound_args(calls, name, getattr(plan, name)))
        _run_dry_file(mp, caplog, objs, shops=shops)
    caplog.clear()
    assert calls.get(name), "premise: the plan's outcomes were asked for"
    return list(calls[name][-1]["records"])


def _pairs_case(monkeypatch, caplog, job):
    """Six planned pairs over three invented shops (one size at all three, one at
    two) with their staging and offer rows: a pair with two staged rows of one time,
    one whose newest row holds the smaller digest, one whose newest row is of no
    staged state, a withdrawn row that wrote no offer, rows of pairs not planned."""
    first, second, third = hosts = _hosts(3)
    shops = [_shop(host) for host in hosts]
    wanted = [(second, "100"), (first, "50"), (first, "30")]
    wanted += [(third, "100"), (second, "50"), (first, "100")]
    objs = [
        _obj(host=host, listing="L%d" % n, size=size)
        for n, (host, size) in enumerate(wanted, 1)
    ]
    entries = _planned(monkeypatch, caplog, shops, objs)
    assert len(entries) == len(objs), "premise: every invented record is planned"
    shops_of = [entry.merchant_id for entry in entries]
    assert shops_of == [host for host, _ in wanted], "premise: the entries' order"
    ids = {pair: entry.variant_id for pair, entry in zip(wanted, entries)}
    v30, v50, v100 = ids[(first, "30")], ids[(first, "50")], ids[(first, "100")]
    assert len({v30, v50, v100}) == 3, "premise: three sizes"
    assert ids[(second, "50")] == v50, "premise: one size id at two shops"
    assert ids[(second, "100")] == v100 == ids[(third, "100")], "premise: at three"
    day = timedelta(days=1)
    offers = [
        _house("o-3", first, NOW - 40 * day, v50),
        _house("o-1", first, NOW - 2 * day, v50),
        _house("o-2", first, NOW - 9 * day, v50),
        _house("o-4", second, NOW - 3 * day, v100),
        _house("o-5", second, NOW - 3 * day, v30),
    ]
    records = [
        _staged_row("2" * 64, first, v100, NOW - 2 * day),
        _staged_row("7" * 64, first, v100, NOW - 2 * day, state="withdrawn"),
        _staged_row("c" * 64, first, v100, NOW - 7 * day, state="replaced"),
        _staged_row("1" * 64, second, v50, NOW - day),
        _staged_row("f" * 64, second, v50, NOW - 6 * day),
        _staged_row("5" * 64, third, v100, NOW - 2 * day, state="parked"),
        _staged_row("4" * 64, third, v100, NOW - 4 * day),
        _staged_row("9" * 64, first, v30, NOW - day, state="withdrawn", written=0),
        _staged_row("b" * 64, second, v30, NOW - day),
    ]
    for entry in (entries[0], entries[4]):
        known = {"record_sha256": entry.record_sha256, "state": "accepted"}
        records.append(dict(known, write_state="written"))
    objects = {(BUCKET, OBJECT): _lines(objs)}
    return _store(job, shops=shops, offers=offers, records=records, objects=objects)


def _pair_model(job, store, records):
    """What the plan's reads owe it, pair by pair, from the stand-in's own tables:
    the staged digests; a pair's newest staged row by time, then by digest; its
    offer rows by id; its staging rows by digest."""
    plan = _plan()
    staged = store.rows(job.RECORDS_TABLE)
    planned = {entry.record_sha256 for entry in records}
    known = {row["record_sha256"] for row in staged} & planned
    newest, pair_rows, staging = {}, {}, {}
    for entry in records:
        pair = (entry.variant_id, entry.merchant_id)
        mine = [
            row
            for row in staged
            if (row.get("variant_id"), row.get("merchant_id")) == pair
            and (row.get("offers_written") or 0) > 0
        ]
        mine.sort(key=lambda row: row["record_sha256"])
        seen = [plan.parse_time(row["observed_at"]) for row in mine]
        top = mine[max(zip(seen, range(len(mine))))[1]] if mine else None
        cut = job.NEWEST_COLUMNS.split(",")
        newest[pair] = {name: top[name] for name in cut} if top else None
        cut = job.STAGED_COLUMNS.split(",")
        staging[pair] = [
            {name: row[name] for name in cut}
            for row in mine
            if row["write_state"] in job.STAGED_STATES
        ]
        offers = [
            dict(row)
            for row in store.rows("kb_offers")
            if (row.get("variant_id"), row.get("merchant_id")) == pair
        ]
        pair_rows[pair] = sorted(offers, key=lambda row: row["id"])
    return known, newest, pair_rows, staging


def _model_reads(job):
    """A stand-in for the job's pair reads that asks the store nothing: the model's
    answer from the stand-in's tables, the offer rows handed to the snapshot."""

    def reads(store, kept, seen, columns):
        known, newest, pair_rows, staging = _pair_model(job, store, kept.entries)
        for rows in pair_rows.values():
            seen.add(rows)
        return known, newest, pair_rows, staging

    return reads


def _pair_requests(job, store):
    """The requests of the plan's pair reads, in their order: (table, shop, sizes) of
    every request that names one shop and a list of sizes."""
    out = []
    for table, steps in store.requests:
        shops = [s[2] for s in steps if s[0] == "eq" and s[1] == "merchant_id"]
        sizes = [s[2] for s in steps if s[0] == "in" and s[1] == "variant_id"]
        if shops and sizes and table in ("kb_offers", job.RECORDS_TABLE):
            out.append((table, shops[0], tuple(sizes[0])))
    return out


def _built_again(monkeypatch, requests):
    """Each distinct request of a stand-in built again by the store client itself,
    its transport replaced in memory, a list by the text the stand-in was handed:
    (table, steps, the request as it is sent)."""
    seen = _capture(monkeypatch, answer=[])
    client = _rest()
    done, out = [], []
    for table, steps in requests:
        if (table, steps) in done:
            continue
        done.append((table, steps))
        query = client.table(table)
        for step in steps:
            if step[0] == "select":
                query = query.select(step[1])
            elif step[0] == "in":
                query = query.filter(step[1], "in", step[2].text)
            elif step[0] == "is":
                query = query.is_(step[1], step[2])
            elif step[0] == "order":
                query = query.order(step[1], desc=step[2])
            elif step[0] in ("range", "limit"):
                query = getattr(query, step[0])(*step[1:])
            else:
                query = getattr(query, step[0])(step[1], step[2])
        query.execute()
        out.append((table, steps, seen[-1]))
    return out


def _wire(request):
    """A request's line as it is sent, without its origin: the path and the query."""
    return str(request.url)[len(STORE_URL) :]


def _wire_list(request, column):
    """The list a request carries on one column, as it is sent, without its
    brackets; an empty text when the request carries none."""
    for item in str(request.url).partition("?")[2].split("&"):
        name, _, value = item.partition("=")
        if name != column or not value.startswith("in."):
            continue
        text = value[3:]
        for head in ("%28", "("):
            if text.startswith(head):
                text = text[len(head) :]
                break
        for tail in ("%29", ")"):
            if text.endswith(tail):
                text = text[: -len(tail)]
                break
        return text
    return ""


# The whole totals line of k19's run of a file, as literals, its ticket included.
FILE_TOTALS = {
    "accepted_a": 1,
    "accepted_b": 0,
    "accepted_c": 0,
    "accepted_stale": 0,
    "builder_refused": 0,
    "closings_new": 0,
    "d4_card_prices_moved": 0,
    "d4_hosts_outside_bh": 0,
    "d4_known": 0,
    "d4_outside_walk": 0,
    "d4_pair_newer": 0,
    "d4_pair_stands": 0,
    "d4_partner_records": 0,
    "d4_prices_far": 0,
    "d4_sizes_collide": 0,
    "d4_sizes_left_feed": 0,
    "d4_sizes_row_bound": 0,
    "d4_sizes_shop_bound": 0,
    "dry_ticket": 51842513988075,
    "dup_digest": 0,
    "hosts_not_allowed": 1,
    "hosts_outside_bh": 0,
    "line_blank": 0,
    "line_field_type": 0,
    "line_future": 0,
    "line_not_json": 0,
    "line_not_object": 0,
    "line_not_utf8": 0,
    "line_required": 0,
    "line_section_type": 0,
    "line_too_long": 0,
    "line_unknown_key": 0,
    "line_url_host": 0,
    "line_version": 0,
    "lines": 1,
    "offer_records_no_rows": 0,
    "pair_newer": 0,
    "pairs_taken_down": 0,
    "partner_records": 0,
    "record_known": 0,
    "records": 1,
    "refusal_lines": 0,
    "refusals_from_bad_lines": 0,
    "throttle_marks_new": 0,
}


def test_import1_job_k19_dry_counts_and_lines_as_before(monkeypatch, caplog):
    job = _job()
    judge = _judge()
    shops = [_shop(HOST), _shop(OTHER)]
    written = [
        _written(HOST, "4" * 64, ("o-1", "o-2")),
        _written(OTHER, "6" * 64, ("o-4", None)),
    ]
    closings = [_closing(judge.host_key(HOST)), _closing(judge.host_chain(HOST)[1])]
    saved = {"closings": [_closing(HOST), _closing(OTHER)], "spans": []}
    save = {(BUCKET, SAVE): json.dumps(saved).encode("ascii")}
    takedown = {"KB_IMPORT_TAKEDOWN_HOST": HOST, "KB_IMPORT_TAKEDOWN_RULING": RULING}
    clear = {"KB_IMPORT_CLEAR_HOST": HOST, "KB_IMPORT_CLEAR_RULING": RULING}
    reclose = {"KB_IMPORT_BUCKET": BUCKET, "KB_IMPORT_OBJECT": SAVE}
    held = dict.fromkeys(("held_unreadable", "held_changed", "held_accepted"), 0)
    held.update(held_read=2, held_no_body=2, truncated=0)
    taken = {"takedown_rows": 1, "takedown_offers": 2}
    cleared = {"clear_open": 1, "clear_parent_open": 1}
    closed = dict(reclose_closings=2, reclose_spans=0, reclose_groups=0, reclose_open=2)
    size = dict(staging_rows=11, staging_held=3, staging_bodies=5, staging_bytes=7340)
    size["closings_open"] = 2
    cases = (
        ("held", {"records": _held_rows("1", "2")}, {}, held),
        ("takedown", {"shops": shops, "records": written}, takedown, taken),
        ("clear", {"closings": closings}, clear, cleared),
        ("reclose", {"objects": save}, reclose, closed),
        ("prune", {}, {}, size),
    )
    for source, tables, knobs, want in cases:
        with monkeypatch.context() as mp:
            store = _store(job, **tables)
            caplog.clear()
            code = _run_source(mp, caplog, store, source, **knobs)
            _dark(store, job, code, caplog, source)
            assert _totals(caplog) == want, (source, _totals(caplog))
            own = [r.getMessage() for r in caplog.records if r.name == JOB_LOGGER]
            assert own == [MODE_LINE % (PREFIX, "dry", source)], (source, own)
            _clean(caplog)
    with monkeypatch.context() as mp:
        caplog.clear()
        _, _, code, data = _run_dry_file(mp, caplog)
        totals = _totals(caplog)
        own = [r.getMessage() for r in caplog.records if r.name == JOB_LOGGER]
        want = [MODE_LINE % (PREFIX, "dry", "file"), ALLOWED_LINE % PREFIX]
        assert code == 0 and own == want, (code, own)
        assert totals == FILE_TOTALS, totals
        _in_ticket(totals, data)
        _clean(caplog)
    with monkeypatch.context() as mp:
        _logs(caplog)
        caplog.clear()
        code = job.main([])
        msgs = [r.getMessage() for r in _ours(caplog)]
        assert (code, msgs) == (0, [OFF_LINE % PREFIX]), (code, msgs)
        store = _store(job)
        _file_knobs(mp, word=_common().MODE_APPLY)
        caplog.clear()
        code = job.main([], client=store)
        msgs = [r.getMessage() for r in _ours(caplog)]
        assert (code, msgs) == (2, [APPLY_LINE % PREFIX]), (code, msgs)
        assert store.calls == [] and store.writes == []


def test_import1_job_k20_file_counts_are_the_per_pair_counts(monkeypatch, caplog):
    job = _job()
    _attr(job, "_pair_reads")
    seen = []
    for model in (False, True):
        with monkeypatch.context() as mp:
            store = _pairs_case(mp, caplog, job)
            if model:
                mp.setattr(job, "_pair_reads", _model_reads(job))
            caplog.clear()
            code = _run_named(mp, caplog, store, OBJECT)
            assert code == 0, "premise: the dry run ends done (the model: %s)" % model
            totals = _totals(caplog)
            _in_ticket(totals, store.objects[(BUCKET, OBJECT)])
            seen.append(totals)
    assert seen[0] == seen[1], "the job's counts are not the per-pair model's"
    got = {k: seen[0].get(k) for k in ("records", "record_known", "pairs_taken_down")}
    assert got == {"records": 6, "record_known": 2, "pairs_taken_down": 1}, got


def test_import1_job_k21_pair_staged_rows_count_to_the_row_bound(monkeypatch, caplog):
    job = _job()
    _attr(job, "SNAPSHOT_MAX_ROWS")
    bound = 2
    monkeypatch.setattr(job, "SNAPSHOT_MAX_ROWS", bound)
    old = NOW - timedelta(days=3)
    rows = [_staged("withdrawn", old, mark * 64, "g-" + mark) for mark in "abc"]
    job, store, code, _ = _run_dry_file(monkeypatch, caplog, records=rows)
    assert code == 2, "a pair's staged rows past the row bound must refuse the run"
    assert _totals(caplog) == {"d4_snapshot_over": 1}, _totals(caplog)
    assert _warnings(caplog) == ["%s refused d4_snapshot_over" % PREFIX]
    assert store.writes == []
    _clean(caplog)


def test_import1_job_k22_keyset_key_that_is_no_text_fails(monkeypatch, caplog):
    job = _job()
    held = dict(_held_rows("1")[0], record_sha256=None)
    store = _store(job)
    store.queue[job.RECORDS_TABLE] = [[held]]
    code = _run_source(monkeypatch, caplog, store, "held")
    _failed_read(caplog, code, store, "a key that is no text")


# Invented ids that hold a quote mark or a backslash beside a comma, a colon or a
# bracket.
ODD_IDS = (
    'a"b,c',
    "a\\b,c",
    'a"b:c',
    "a\\b:c",
    'a"b(c)',
    "a\\(b)",
    '","',
    "\\,",
    ',"',
    "a:\\",
    '\\",\\\\"',
    '\u0639"\u0637,\\\u0631',
)


def _list_queries(job, store, values):
    """A query of every place where the job sends a list, each built by the job's own
    function: (the place, the list's column, the query)."""
    since = _iso(NOW)
    house = _spf().SV0_OFFER_COLUMNS
    return [
        ("the closings", "host", job._open_query(store, "in", values)),
        ("the take-down", "merchant_id", job._takedown_query(store, values)),
        ("the bodies", "record_sha256", job._bodies_query(store, values)),
        ("the digests", "record_sha256", job._known_query(store, values)),
        (
            "the pairs' offer rows",
            "variant_id",
            _attr(job, "_pair_offers_query")(store, house, HOST, values),
        ),
        (
            "the pairs' staging rows",
            "variant_id",
            _attr(job, "_pair_records_query")(store, HOST, values),
        ),
        ("the sizes", "variant_id", job._sizes_query(store, house, values, since)),
        ("the products", "product_id", job._variants_query(store, values)),
    ]


def test_import1_job_k23_client_list_keeps_odd_values(monkeypatch):
    job = _job()
    seen = _capture(monkeypatch, answer=[])
    odd = ["a\\b.c", 'a"b.c', "a\\b", 'a"b', "a,b", "a(b)c", "a+b", "a%b", "a b"]
    odd += ["a.b", "a|b", "a:b", "\u0639\u0637\u0631", *ODD_IDS]
    where = _versions()
    rest = _rest()
    for value in odd:
        for values in ([value], [value, "z"]):
            job._variants_query(rest, values).execute()
            sent = _wire_list(seen[-1], "product_id")
            most = sum(_cost(part) for part in values)
            assert len(sent) <= most, (ascii(value), len(values), where)
            got = _list_items(urllib.parse.unquote_plus(sent))
            assert got == values, (ascii(value), ascii(got), where)


def test_import1_job_k47_job_writes_every_list_itself():
    job = _job()
    nodes = ast.walk(ast.parse(_job_source()))
    calls = [node.func for node in nodes if isinstance(node, ast.Call)]
    names = [f.attr for f in calls if isinstance(f, ast.Attribute)]
    got = (names.count("in_"), names.count("filter"))
    assert got == (0, 1), "not one place that sends a list: %s" % (got,)
    values = ['a"b,c', "a\\b:c", "plain", '"(\\")']
    text = '("a\\"b,c","a\\\\b:c","plain","\\"(\\\\\\")")'
    for place, column, query in _list_queries(job, _store(job), values):
        lists = [step for step in query.steps if step[0] == "in"]
        assert [step[1] for step in lists] == [column], (place, len(lists))
        sent = lists[0][2]
        assert sent.own, "%s: the list is left to the store client" % place
        assert sent.text == text, (place, sent.text)
        assert sent == values, (place, list(sent))


def test_import1_job_k48_client_sends_the_jobs_list_whole(monkeypatch):
    job = _job()
    seen = _capture(monkeypatch, answer=[])
    where = _versions()
    rest = _rest()
    lists = [[value] for value in ODD_IDS] + [list(ODD_IDS), ["z", *ODD_IDS, "z z"]]
    for values in lists:
        for place, column, query in _list_queries(job, rest, values):
            query.execute()
            sent = _wire_list(seen[-1], column)
            got = _list_items(urllib.parse.unquote_plus(sent))
            assert got == values, (place, ascii(values), ascii(got), where)


def _marked_run(monkeypatch, caplog, job, mark, case):
    """A file's dry run whose record's size and product ids hold the mark, over a
    store with rows of that size at both shops, of a further size of the product and
    of the case: (the totals, what the plan and the model were handed, the store)."""
    plan, judge = _plan(), _judge()
    day = timedelta(days=1)
    pid = _product_of(monkeypatch, caplog, lambda p: _run_dry_file(p, caplog))
    parts = pid.split("|")
    parts[2] += mark
    pid = "|".join(parts)
    size, more = pid + "|100", pid + "|50"
    offers = [_house("x-1", OTHER, NOW - 2 * HOUR, size)]
    offers.append(_house("x-2", OTHER, NOW - 2 * HOUR, more))
    records = []
    if case == "stands":
        offers.append(_house("h-1", HOST, NOW - 40 * day, size))
    if case == "newer":
        records.append(_staged_row("1" * 64, HOST, size, NOW))
    if case == "taken":
        records.append(_staged_row("2" * 64, HOST, size, NOW - 3 * day, "withdrawn"))
    calls = {}
    change = {"variant_id": size, "product_id": pid}
    with monkeypatch.context() as mp:
        mp.setattr(judge, "judge", _moved_judge(judge.judge, change))
        for name in ("plan_outcomes", "d4_model_counts"):
            mp.setattr(plan, name, _bound_args(calls, name, getattr(plan, name)))
        caplog.clear()
        _, store, code, _ = _run_dry_file(
            mp,
            caplog,
            shops=[_shop(HOST), _shop(OTHER)],
            offers=offers,
            records=records,
            variants=[{"id": size, "product_id": pid}, {"id": more, "product_id": pid}],
        )
    assert code == 0, "%s: the dry run did not end done" % case
    return _totals(caplog), calls, store


def test_import1_job_k49_odd_ids_are_found_as_plain_ones(monkeypatch, caplog):
    job = _job()
    keys = ("d4_pair_newer", "d4_pair_stands", "pairs_taken_down")
    cases = (("newer", (1, 0, 0)), ("stands", (0, 1, 0)), ("taken", (0, 0, 1)))
    for case, want in cases:
        plain, first, _ = _marked_run(monkeypatch, caplog, job, "plain", case)
        got = tuple(plain[key] for key in keys)
        assert got == want, "premise: a plain id, %s: %s" % (case, got)
        rows = sorted(row["id"] for row in first["d4_model_counts"][-1]["before"])
        assert {"x-1", "x-2"} <= set(rows), "premise: the sizes' rows: %s" % rows
        for mark in ODD_IDS:
            label = "%s, %s" % (case, ascii(mark))
            totals, calls, store = _marked_run(monkeypatch, caplog, job, mark, case)
            given = calls["plan_outcomes"][-1]
            model = _pair_model(job, store, given["records"])
            names = ("known", "staged_newest", "pair_rows", "staging_rows")
            for name, owed in zip(names, model):
                assert given[name] == owed, "%s: %s is not the model's" % (label, name)
            have = calls["d4_model_counts"][-1]["before"]
            assert sorted(row["id"] for row in have) == rows, label
            assert totals == plain, "%s: the counts are not a plain id's" % label


def test_import1_job_k50_newest_offer_of_no_shape_fails(monkeypatch, caplog):
    job = _job()
    cases = (
        ("a newest offer that is no mapping", [7], 2),
        ("a newest offer that is nothing", [None], 2),
        ("a newest offer without its time's field", [{}], 2),
        ("a shop without an offer", [], 0),
        ("a newest offer", [{"last_seen": _iso(NOW - HOUR)}], 0),
    )
    for label, answer, want in cases:
        with monkeypatch.context() as mp:
            store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
            store.queue["kb_offers"] = [[], [], answer]
            caplog.clear()
            code = _run_named(mp, caplog, store, OBJECT)
            asked = [steps for name, steps in store.requests if name == "kb_offers"]
            assert ("order", "last_seen", True) in asked[2], "premise: the third read"
            assert code == want, "%s: exit %s" % (label, code)
            if want:
                _failed_read(caplog, code, store, label)


def _spans_of(store, table, step=None):
    """The ranges asked of one table, in order; of the requests that hold the step."""
    asked = [steps for name, steps in store.requests if name == table]
    asked = [steps for steps in asked if step is None or step in steps]
    return [s[1:] for steps in asked for s in steps if s[0] == "range"]


def test_import1_job_k51_spans_read_past_their_first_page(monkeypatch, caplog):
    job = _job()
    monkeypatch.setattr(job, "PAGE", 2)
    spans = []
    for n, host in enumerate(("aa1.example.test", "aa2.example.test", HOST), 1):
        span = {"host": host, "collector_name": "col_two", "run_id": "run-%d" % n}
        span.update(marked_at="no time", last_marked_at=None)
        spans.append(dict(span, marked_sha256=str(n) * 64))
    for count, accepted in ((2, 1), (3, 0)):
        with monkeypatch.context() as mp:
            store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
            store.tables[job.THROTTLES_TABLE] = spans[:count]
            caplog.clear()
            code = _run_named(mp, caplog, store, OBJECT)
            assert code == 0, "premise: the dry run ends done"
            got = _accepted(_totals(caplog))
            assert got == accepted, "%d spans: %d accepted" % (count, got)
    asked = _spans_of(store, job.THROTTLES_TABLE)
    assert asked == [(0, 1), (2, 3), (3, 4)], asked


def test_import1_job_k52_closings_below_read_past_their_first_page(monkeypatch, caplog):
    job = _job()
    monkeypatch.setattr(job, "PAGE", 2)
    key = _judge().host_key(HOST)
    closings = [_closing("s%d.%s" % (n, key)) for n in (1, 2, 3)]
    store = _store(job, closings=closings)
    knobs = {"KB_IMPORT_CLEAR_HOST": HOST, "KB_IMPORT_CLEAR_RULING": RULING}
    knobs["KB_IMPORT_CLEAR_SUBDOMAINS"] = "yes"
    source = "clear"
    code = _run_source(monkeypatch, caplog, store, source, **knobs)
    _dark(store, job, code, caplog, source)
    assert _totals(caplog).get("clear_open") == 3, _totals(caplog)
    asked = _spans_of(store, job.CLOSINGS_TABLE, ("like", "host", "%." + key))
    assert asked == [(0, 1), (2, 3), (3, 4)], asked
    _clean(caplog)


def test_import1_job_j81_capped_store_changes_nothing(monkeypatch, caplog):
    job = _job()
    plan = _plan()
    calls, plain = {}, {}
    name = "d4_model_counts"
    monkeypatch.setattr(plan, name, _bound_args(calls, name, getattr(plan, name)))
    for source in SOURCES:
        runs = []
        for cap in (None, CAP):
            with monkeypatch.context() as mp:
                store, knobs = _wide_store(job, source)
                store.cap = cap
                caplog.clear()
                code = _run_wide(mp, caplog, store, source, knobs)
                assert store.writes == [], (source, cap, store.writes)
                runs.append((code, _totals(caplog)))
        assert runs[0][0] == 0, "premise: the dry run of %s ends done" % source
        assert runs[0] == runs[1], "%s: a capped store moved the run" % source
        plain[source] = runs[0][1]
    got = [
        plain["file"].get("records"),
        plain["held"].get("held_read"),
        plain["takedown"].get("takedown_rows"),
        plain["clear"].get("clear_open"),
        plain["clear"].get("clear_parent_open"),
    ]
    assert got == [10, 80, 9, 9, 9], "premise: reads wider than the cap: %s" % got
    model = calls.get(name, [])
    before = [sorted(row["id"] for row in call["before"]) for call in model]
    assert len(before) == 2, "premise: the model ran in both runs of a file"
    assert before[0] == before[1], "a capped store moved the snapshot"
    assert len(before[0]) > CAP, "premise: the snapshot is wider than the cap"


def test_import1_job_j82_every_read_ends_on_an_empty_answer(monkeypatch, caplog):
    job = _job()
    for source in SOURCES:
        with monkeypatch.context() as mp:
            store, knobs = _wide_store(job, source)
            caplog.clear()
            code = _run_wide(mp, caplog, store, source, knobs)
            assert code == 0, "premise: the dry run of %s ends done" % source
            reads = [read for read in _reads(store) if _paged_read(read[1])]
            if source not in ("reclose", "prune"):
                rows = [sum(size or 0 for size in sizes) for _, _, sizes in reads]
                assert rows and max(rows) > CAP, "premise: %s reads rows" % source
            for (table, _), steps, sizes in reads:
                if "range" in [step[0] for step in steps]:
                    second = {job.CLOSINGS_TABLE: "opened_sha256"}
                    second[job.THROTTLES_TABLE] = "marked_sha256"
                    want = ["host", second[table]] if table in second else ["host"]
                    orders = [s[1] for s in steps if s[0] == "order"]
                    assert orders == want, (source, table, orders)
                last = (source, table, sizes[-1])
                assert _ends_well(steps, sizes), "a read ends on rows: %s %s %s" % last


def test_import1_job_j83_lists_packed_by_what_is_sent(monkeypatch):
    job = _job()
    assert hasattr(job, "_batches"), "the job packs no list by its sent length"
    batches = _attr(job, "_batches")
    bound = _attr(job, "IN_BYTES")
    assert (bound, _attr(job, "REST_MAX")) == (5000, 1000), bound
    old = [name for name in ("IN_BATCH", "SIZE_BATCH") if hasattr(job, name)]
    assert old == [], "a bound by count stands: %s" % old
    assert [list(part) for part in batches([])] == [], "an empty input makes a list"
    arabic = "\u0639\u0637\u0631"
    cases = (
        ("0" * 64, 200, [68, 68, 64]),
        ("v" * 54, 200, [79, 79, 42]),
        (arabic, 400, [185, 185, 30]),
        ("a,b", 400, [357, 43]),
        ('q"t', 400, [294, 106]),
        ("b\\s", 400, [294, 106]),
        ("s p", 400, [357, 43]),
    )
    for value, count, want in cases:
        sizes = [len(part) for part in batches([value] * count)]
        assert sizes == want, (ascii(value), sizes)
    mixed = [value for value, _, _ in cases] * 60
    got = [list(part) for part in batches(mixed)]
    assert got == _packed(mixed, bound), "the lists are not the bound's, in order"
    fits = "b" * (bound - 9)
    assert [list(part) for part in batches([fits, "c"])] == [[fits], ["c"]]
    word = None
    try:
        list(batches(["c", "b" * (bound - 8)]))
    except Exception as stop:  # noqa: BLE001 - the row reads what was raised
        word = getattr(stop, "word", type(stop).__name__)
    assert word == "id_over_bound", word


def test_import1_job_j84_lists_and_request_lines_under_the_bound(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "IN_BYTES"), "the job holds no bound of a list's length"
    bound, rest = _attr(job, "IN_BYTES"), _attr(job, "REST_MAX")
    requests = []
    for source in ("file", "held", "takedown", "clear"):
        with monkeypatch.context() as mp:
            store, knobs = _wide_store(job, source)
            caplog.clear()
            code = _run_wide(mp, caplog, store, source, knobs)
            assert code == 0, "premise: the dry run of %s ends done" % source
            requests.extend(store.requests)
    with monkeypatch.context() as mp:
        pid = _product_of(mp, caplog, lambda p: _run_dry_file(p, caplog))
        variants = [{"id": "\u0639" * 300, "product_id": pid}]
        _, store, code, _ = _run_dry_file(mp, caplog, variants=variants)
        assert code == 0, "premise: the dry run of a long size id ends done"
        requests.extend(store.requests)
    where = _versions()
    longest = widest = 0
    for table, steps, request in _built_again(monkeypatch, requests):
        line = _wire(request)
        listed = [step for step in steps if step[0] == "in"]
        assert len(listed) <= 1, "%s: two lists in one request" % table
        text = _wire_list(request, listed[0][1]) if listed else ""
        assert bool(text) == bool(listed), (table, "the list is not found", where)
        assert len(text) <= bound, (table, len(text), where)
        # The one line that may pass the rest: the last size id read, outside a list.
        sizes = table == _common().KB_VARIANTS_TABLE
        last = [s[2] for s in steps if sizes and s[:2] == ("gt", "id")]
        late = sum(len(urllib.parse.quote(key, safe="")) for key in last)
        over = len(line) - len(text) - late
        assert over <= rest, (table, over, where)
        longest = max(longest, len(text))
        widest = max(widest, over + late)
    assert longest > bound // 2, "premise: no list near the bound: %d" % longest
    assert widest > rest, "premise: no line with a long last size id: %d" % widest


def test_import1_job_j85_batched_pair_reads_match_the_model(monkeypatch, caplog):
    job = _job()
    store = _pairs_case(monkeypatch, caplog, job)
    plan = _plan()
    calls = {}
    name = "plan_outcomes"
    monkeypatch.setattr(plan, name, _bound_args(calls, name, getattr(plan, name)))
    store.cap = 1  # each row on a page of its own: the newest is chosen over pages
    code = _run_named(monkeypatch, caplog, store, OBJECT)
    assert code == 0, "premise: the dry run ends done"
    got = calls[name][-1]
    known, newest, pair_rows, staging = _pair_model(job, store, got["records"])
    tops = sorted(row["record_sha256"][0] for row in newest.values() if row)
    assert tops == ["1", "5", "7"], "premise: the model's newest rows: %s" % tops
    counts = sorted(len(rows) for rows in staging.values())
    assert counts == [0, 0, 0, 1, 2, 3], "premise: the staging rows: %s" % counts
    counts = sorted(len(rows) for rows in pair_rows.values())
    assert counts == [0, 0, 0, 0, 1, 3], "premise: the offer rows: %s" % counts
    assert len(known) == 2, "premise: two staged digests"
    assert set(got["known"]) == known, "the staged digests are not the model's"
    assert dict(got["pair_rows"]) == pair_rows, "the offer rows are not the model's"
    assert dict(got["staging_rows"]) == staging, "the staging rows are not the model's"
    assert dict(got["staged_newest"]) == newest, "the newest rows are not the model's"


def test_import1_job_j86_row_of_no_listed_pair_fails_the_read(monkeypatch, caplog):
    job = _job()
    size = _planned(monkeypatch, caplog, [_shop(HOST)], [_obj()])[0].variant_id
    offer = _house("x-1", HOST, NOW - HOUR, "v-stray")
    staged = _staged_row("8" * 64, HOST, "v-stray", NOW - 2 * HOUR)
    far = _house("x-2", OTHER, NOW - HOUR, size)
    apart = _staged_row("9" * 64, OTHER, size, NOW - 2 * HOUR)
    cases = (
        ("an offer row", "kb_offers", [[offer]]),
        ("a staged row", job.RECORDS_TABLE, [[staged], [staged]]),
        ("an offer row of another shop", "kb_offers", [[far]]),
        ("a staged row of another shop", job.RECORDS_TABLE, [[apart], [apart]]),
    )
    for label, table, answers in cases:
        with monkeypatch.context() as mp:
            store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
            store.queue[table] = answers
            caplog.clear()
            code = _run_named(mp, caplog, store, OBJECT)
            assert code == 2, "%s of no listed pair did not fail the read" % label
            _failed_read(caplog, code, store, label)
    shops = [_shop(HOST), _shop(OTHER)]
    objs = [_obj(), _obj(host=OTHER, listing="L2")]
    entries = _planned(monkeypatch, caplog, shops, objs)
    pairs = [(entry.merchant_id, entry.variant_id) for entry in entries]
    assert pairs == [(HOST, size), (OTHER, size)], "premise: one size at two shops"
    store = _store(job, shops=shops, objects={(BUCKET, OBJECT): _lines(objs)})
    store.queue["kb_offers"] = [[far]]
    code = _run_named(monkeypatch, caplog, store, OBJECT)
    label = "an offer row of a planned pair of another list"
    assert code == 2, "%s did not fail the read" % label
    _failed_read(caplog, code, store, label)


def test_import1_job_j87_staged_time_that_does_not_read_fails(monkeypatch, caplog):
    job = _job()
    cases = (("a text that is no time", "no time"), ("no time at all", None))
    for label, value in cases:
        with monkeypatch.context() as mp:
            row = _staged("written", NOW - timedelta(days=2), "9" * 64, "o-7")
            row["observed_at"] = value
            objects = {(BUCKET, OBJECT): _lines([_obj()])}
            store = _store(job, records=[row], objects=objects)
            caplog.clear()
            code = _run_named(mp, caplog, store, OBJECT)
            assert code == 2, "%s was read as a staged time" % label
            _failed_read(caplog, code, store, label)


def test_import1_job_j88_pair_reads_cost_two_requests_a_list(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "IN_BYTES"), "the job holds no bound of a list's length"
    bound = _attr(job, "IN_BYTES")
    gone = ("_newest_query", "_pair_query", "_staged_query")
    old = [name for name in gone if hasattr(job, name)]
    assert old == [], "a per-pair query stands: %s" % old
    hosts = _hosts(3)
    shops = [_shop(host) for host in hosts]
    wanted = [(host, size) for host in hosts for size in ("30", "50", "100")]
    objs = [
        _obj(host=host, listing="L%d" % n, size=size)
        for n, (host, size) in enumerate(wanted, 1)
    ]
    entries = _planned(monkeypatch, caplog, shops, objs)
    ids = {}
    for entry in entries:
        ids.setdefault(entry.merchant_id, set()).add(entry.variant_id)
    sizes = sorted(ids.get(hosts[0], ()))
    assert len(sizes) == 3, "premise: three sizes at a shop"
    pairs = [sorted(ids.get(host, ())) for host in hosts]
    assert pairs == [sizes] * 3, "premise: the three sizes at each shop"
    low = _cost(sizes[0]) + _cost(sizes[1])
    card = ["v-p%d-" % n + "x" * (low // 2 - 14) for n in (1, 2, 3)]
    parts = [len(part) for part in _packed(card, low)]
    assert parts == [2, 1], "premise: two of the product's sizes fit: %s" % parts
    shas = [entry.record_sha256 for entry in entries]
    assert len(_packed(shas, low)) > 1, "premise: more than one list of digests"
    known = [
        dict(record_sha256=sha, state="accepted", write_state="written")
        for sha in (shas[0], shas[-1])
    ]
    pid = _product_of(
        monkeypatch,
        caplog,
        lambda mp: _run_dry_file(mp, caplog, objs, shops=shops),
    )
    variants = [{"id": vid, "product_id": pid} for vid in card]
    objects = {(BUCKET, OBJECT): _lines(objs)}
    for limit, lists in ((bound, 3), (low, 6)):
        with monkeypatch.context() as mp:
            mp.setattr(job, "IN_BYTES", limit)
            assert _cost("0" * 64) <= limit, "premise: a digest fits a list"
            tables = dict(shops=shops, objects=objects, variants=variants)
            store = _store(job, records=known, **tables)
            caplog.clear()
            code = _run_named(mp, caplog, store, OBJECT)
            assert code == 0, "premise: the dry run ends done (a bound of %d)" % limit
            found = _totals(caplog).get("record_known")
            assert found == 2, "the staged digests under %d: %s" % (limit, found)
            parts = [tuple(part) for part in _packed(sizes, limit)]
            want = [(host, part) for host in sorted(hosts) for part in parts]
            assert len(want) == lists, "premise: %d lists under %d" % (len(want), limit)
            got = _pair_requests(job, store)
            for table in ("kb_offers", job.RECORDS_TABLE):
                asked = [(shop, part) for name, shop, part in got if name == table]
                assert asked == want, (table, limit, asked)
            staged = set(job.STAGED_COLUMNS.split(",")) | {"variant_id", "merchant_id"}
            house = set(_spf().SV0_OFFER_COLUMNS.split(","))
            forms = {
                "kb_offers": (house, "id", job.PAGE, 5),
                job.RECORDS_TABLE: (staged, "record_sha256", job.KEYSET_PAGE, 6),
            }
            for table, steps in store.requests:
                if not [s for s in steps if s[:2] == ("in", "variant_id")]:
                    continue
                if not [s for s in steps if s[:2] == ("eq", "merchant_id")]:
                    continue
                columns, key, page, count = forms[table]
                assert set(steps[0][1].split(",")) == columns, (table, steps[0])
                assert ("order", key, False) in steps, (table, key)
                assert ("limit", page) in steps, (table, page)
                assert len(steps) == count, (table, len(steps))
                wrote = ("gt", "offers_written", 0) in steps
                assert wrote == (table == job.RECORDS_TABLE), table
            alone = [s for _, steps in store.requests for s in steps if s[:2] == ALONE]
            assert alone == [], "a request asks for one pair alone"
            for table, steps in store.requests:
                for step in (s for s in steps if s[0] == "in"):
                    cost = sum(_cost(value) for value in step[2])
                    assert len(step[2]) == 1 or cost <= limit, (table, limit, cost)
            offers = [steps for name, steps in store.requests if name == "kb_offers"]
            shop = ("eq", "merchant_id")
            bare = [steps for steps in offers if shop not in [s[:2] for s in steps]]
            whole = [s[2] for steps in bare for s in steps if s[0] == "in"]
            lists_of = _packed(sizes, limit) + _packed(card, limit)
            assert whole == lists_of, "the planned and the card's sizes: %s" % limit


def test_import1_job_j89_id_over_the_bound_refuses_before_its_read(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "IN_BYTES"), "the job holds no bound of a list's length"
    bound = _attr(job, "IN_BYTES")
    hosts = sorted(_hosts(200))
    assert len(_packed(hosts, bound)) > 1, "premise: more than one list of short ids"
    shops = [_shop(host) for host in hosts + ["z" * bound + "." + HOST]]
    source = "takedown"
    stop = _judge().STOP_KEY
    knobs = {"KB_IMPORT_TAKEDOWN_HOST": stop, "KB_IMPORT_TAKEDOWN_RULING": RULING}
    store = _store(job, shops=shops)
    code = _run_source(monkeypatch, caplog, store, source, **knobs)
    assert code == 2, "an id over the bound did not refuse the run"
    assert _totals(caplog) == {"id_over_bound": 1}, _totals(caplog)
    assert _warnings(caplog) == ["%s refused id_over_bound" % PREFIX]
    sent = [steps for table, steps in store.requests if table == job.RECORDS_TABLE]
    assert sent == [], "a request of the read left before the refusal"
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j90_digest_lists_read_to_their_end(monkeypatch, caplog):
    job = _job()
    rec = _rec()
    held = _held_rows("1", "2", "3")
    shas = [row["record_sha256"] for row in held]
    bodies = [{"record_sha256": sha, "record": {"version": 1}} for sha in shas]
    source = "held"
    with monkeypatch.context() as mp:
        store = _store(job, records=held)
        store.queue[job.BODIES_TABLE] = [bodies[:2], bodies[2:], []]
        code = _run_source(mp, caplog, store, source)
        _dark(store, job, code, caplog, source)
        totals = _totals(caplog)
        keys = ("held_read", "held_no_body", "held_unreadable")
        got = {k: totals.get(k) for k in keys}
        assert got == dict(zip(keys, (3, 0, 3))), got
        asked = [steps for table, steps in store.requests if table == job.BODIES_TABLE]
        limits = [s[1] for steps in asked for s in steps if s[0] == "limit"]
        assert limits == [3, 1], "bodies not asked for by their count: %s" % limits
        orders = [s[1:] for steps in asked for s in steps if s[0] == "order"]
        assert orders == [("record_sha256", False)] * 2, orders
    sizes = ("30", "50", "100")
    objs = [_obj(listing="L%d" % n, size=size) for n, size in enumerate(sizes, 1)]
    known = []
    for n, obj in enumerate(objs, 1):
        raw = json.dumps(obj).encode("utf-8")
        sha = rec.record_digest(rec.parse_line(raw, n, NOW).record)
        known.append(dict(record_sha256=sha, state="accepted", write_state="written"))
    known.sort(key=lambda row: row["record_sha256"])
    with monkeypatch.context() as mp:
        store = _store(job, objects={(BUCKET, OBJECT): _lines(objs)})
        store.queue[job.RECORDS_TABLE] = [known[:2], known[2:]]
        caplog.clear()
        code = _run_named(mp, caplog, store, OBJECT)
        totals = _totals(caplog)
        got = (code, totals.get("record_known"), totals.get("d4_known"))
        assert got == (0, 3, 3), "the staged digests are not all read: %s" % (got,)
        asked = [steps for table, steps in store.requests if table == job.RECORDS_TABLE]
        limits = [s[1] for steps in asked[:2] for s in steps if s[0] == "limit"]
        assert limits == [3, 1], "digests not asked for by their count: %s" % limits


def test_import1_job_j91_shop_list_read_by_the_job_in_pages(monkeypatch, caplog):
    job = _job()
    common = _common()
    real, used = common.read_merchant_rows, []
    spy = lambda client: used.append(1) or real(client)  # noqa: E731 - a one-line spy
    monkeypatch.setattr(common, "read_merchant_rows", spy)
    _, store, code, _ = _run_dry_file(monkeypatch, caplog)
    assert code == 0, "premise: the dry run ends done"
    assert used == [], "the shop list is read through the shared helper"
    asked = [steps for table, steps in store.requests if table == "kb_merchants"]
    want = (("select", common.READ_COLUMNS), ("order", "host", False))
    rest = [tuple(s for s in steps if s[0] != "range") for steps in asked]
    assert rest == [want, want], "the shop list is not asked for as the helper asks"
    spans = [s[1:] for steps in asked for s in steps if s[0] == "range"]
    assert spans == [(0, job.PAGE - 1), (1, job.PAGE)], spans
    _clean(caplog)


def test_import1_job_j92_range_read_bound_counts_rows(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "CLOSINGS_MAX_ROWS"), "the range read has no bound of rows"
    assert _attr(job, "CLOSINGS_MAX_ROWS") == 1000000, job.CLOSINGS_MAX_ROWS
    assert not hasattr(job, "CLOSINGS_MAX_PAGES"), "a bound of pages stands"
    key = _judge().host_key(HOST)
    closings = [dict(_closing(key), opened_sha256="%064x" % n) for n in range(5)]
    knobs = {"KB_IMPORT_CLEAR_HOST": HOST, "KB_IMPORT_CLEAR_RULING": RULING}
    source = "clear"
    for bound, want in ((5, (2, {"closings_over": 1})), (6, (0, {"clear_open": 5}))):
        with monkeypatch.context() as mp:
            mp.setattr(job, "CLOSINGS_MAX_ROWS", bound)
            store = _store(job, closings=closings)
            caplog.clear()
            code = _run_source(mp, caplog, store, source, **knobs)
            totals = _totals(caplog)
            got = (code, {k: totals.get(k) for k in want[1]})
            assert got == want, "a bound of %d rows over five: %s" % (bound, got)
            assert (code == 2) == (len(totals) == 1), totals
            _clean(caplog)


def test_import1_job_j93_clear_parent_hosts_go_in_bounded_lists(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "IN_BYTES"), "the job holds no bound of a list's length"
    host = "a.b.c." + HOST
    parents = list(_judge().host_chain(host)[1:])
    assert len(parents) == 4, "premise: four parents"
    closings = []
    for n, parent in enumerate(parents):
        closings.append(dict(_closing(parent), opened_sha256="%064x" % n))
    closings.append(dict(_closing(parents[-1]), opened_sha256="f" * 64))
    limit = max(_cost(parent) for parent in parents)
    monkeypatch.setattr(job, "IN_BYTES", limit)
    store = _store(job, closings=closings)
    knobs = {"KB_IMPORT_CLEAR_HOST": host, "KB_IMPORT_CLEAR_RULING": RULING}
    source = "clear"
    code = _run_source(monkeypatch, caplog, store, source, **knobs)
    _dark(store, job, code, caplog, source)
    totals = _totals(caplog)
    assert totals.get("clear_parent_open") == 5, totals.get("clear_parent_open")
    lists = [s[2] for _, steps in store.requests for s in steps if s[0] == "in"]
    asked = [part for n, part in enumerate(lists) if n == 0 or part != lists[n - 1]]
    assert asked == _packed(parents, limit), "the parents are not sent in bounded lists"
    assert len(asked) == 4, "premise: a list a parent under this bound"
    _clean(caplog)


def test_import1_job_j94_shop_list_over_the_range_bound(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "CLOSINGS_MAX_ROWS"), "the range read has no bound of rows"
    bound = 1
    monkeypatch.setattr(job, "CLOSINGS_MAX_ROWS", bound)
    job, store, code, _ = _run_dry_file(monkeypatch, caplog)
    assert code == 2, "a shop list at the range read's bound must refuse the run"
    assert _totals(caplog) == {"merchants_over": 1}, _totals(caplog)
    assert _warnings(caplog) == ["%s refused merchants_over" % PREFIX]
    assert store.writes == []
    _clean(caplog)


def test_import1_job_j95_newest_staged_row_by_its_instant(monkeypatch, caplog):
    job = _job()
    size = _planned(monkeypatch, caplog, [_shop(HOST)], [_obj()])[0].variant_id
    early = _staged_row("1" * 64, HOST, size, NOW - 2 * HOUR)
    late = _staged_row("2" * 64, HOST, size, NOW - HOUR // 2)
    zone = timezone(timedelta(hours=-2))
    late["observed_at"] = (NOW - HOUR // 2).astimezone(zone).isoformat()
    assert late["observed_at"] < early["observed_at"], "premise: the texts' order"
    store = _store(job, objects={(BUCKET, OBJECT): _lines([_obj()])})
    store.queue[job.RECORDS_TABLE] = [[], [early, late]]
    code = _run_named(monkeypatch, caplog, store, OBJECT)
    totals = _totals(caplog)
    got = (code, totals.get("pair_newer"))
    assert got == (0, 1), "the newest staged row is not the newest instant: %s" % (got,)


def test_import1_job_j96_product_ids_go_in_bounded_lists(monkeypatch, caplog):
    job = _job()
    assert hasattr(job, "IN_BYTES"), "the job holds no bound of a list's length"
    objs, pids = [], set()
    for n, word in enumerate(("Meadow", "Orchard", "Thicket"), 1):
        obj = _obj(listing="L%d" % n)
        obj["product"]["title_text"] = TITLE.replace("Meadow", word)
        objs.append(obj)
    for obj in objs:
        run = functools.partial(_run_dry_file, caplog=caplog, objs=[obj])
        pids.add(_product_of(monkeypatch, caplog, run))
    pids = sorted(pids)
    assert len(pids) == 3, "premise: three invented products: %d" % len(pids)
    limit = _cost(pids[0]) + _cost(pids[1])
    parts = _packed(pids, limit)
    assert [len(part) for part in parts] == [2, 1], "premise: two products fit"
    assert _cost("0" * 64) <= limit, "premise: a digest fits a list"
    monkeypatch.setattr(job, "IN_BYTES", limit)
    store = _store(job, objects={(BUCKET, OBJECT): _lines(objs)})
    code = _run_named(monkeypatch, caplog, store, OBJECT)
    assert code == 0, "premise: the dry run ends done"
    table = _common().KB_VARIANTS_TABLE
    sent = [steps for name, steps in store.requests if name == table]
    asked = [s[2] for steps in sent for s in steps if s[0] == "in"]
    assert asked == parts, "the product ids are not sent in bounded lists"
    _clean(caplog)


# ---------------------------------------------------------------------------
# RED rows: the deploy file and the format list
# ---------------------------------------------------------------------------


def test_import1_job_j40_deploy_file_exact():
    raw = _deploy().replace(b"\r\n", b"\n")
    assert b"\r" not in raw and raw.endswith(b"\n"), "no bare CR; one final newline"
    raw.decode("ascii")
    data = json.loads(raw)
    seed = json.loads((ROOT / SEED_DEPLOY).read_text(encoding="utf-8"))
    want = {
        "$schema": seed["$schema"],
        "build": {"watchPatterns": WATCH},
        "deploy": {
            "startCommand": "python -m scripts.cron_kb_import",
            "restartPolicyType": "NEVER",
        },
    }
    assert data == want, data


def test_import1_job_j41_deploy_watches_no_app_file():
    data = json.loads(_deploy())
    patterns = data["build"]["watchPatterns"]
    assert not [p for p in patterns if p.startswith("app/")], patterns
    assert not [p for p in patterns if "*" in p or "?" in p], "a glob pattern"
    assert "cronSchedule" not in data["deploy"]


def test_import1_job_j42_format_list_holds_the_new_files():
    path = ROOT / ".github" / "black-clean-paths.txt"
    entries = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]
    for rel in (JOB_REL, TEST_REL):
        assert rel in entries, "%s is not in the format list" % rel
