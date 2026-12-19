"""INC-SEEN: the offer writers keep a row's newest seen time, and one refused row no longer stops the other
updates of a writer's call; a new switch ENABLE_KB_OFFER_SEEN_GUARD (off / dry / apply), off by default.

RED rows (test_inc_seen_rNN_*) fail before the change on an AssertionError inside their body: every new name
is read with getattr and asserted, and a raise of the unchanged writer is caught and asserted. CONTROL rows
(test_inc_seen_cNN_*) pass before and after the change: with the switch absent or at an off word every writer
sends what it sends today, request for request.

Hermetic: the writers' own stand-ins (the feed walker's FakeClient, the ingest job's _KbClient, the enrich
job's _Client) are extended here by small subclasses that keep a store, apply the filters an update or a read
carries and model the store's seen-order check (first_seen <= last_seen) by raising. No request leaves a row
and no row needs a database. Every switch is set inside the row. Every key and host is invented: under
example.test in this file, and the borrowed sibling worlds' own invented hosts; a failure message names a
row, a column or a count, never a page or a product.
Three sibling test files whose rows pin exact request sequences clear the switch themselves before their rows
run (row r38 holds them to it).
"""
import ast
import copy
import hashlib
import importlib
import inspect
import logging
import os
import re
import types
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from tests import test_hra_reader_shop_rows as hra
from tests import test_s81_d09_feed_walker as d09
from tests import test_s81_s17_kb_ingest as s17
from tests import test_s81_s19_gap_queue as s19

ROOT = Path(__file__).resolve().parents[1]
FLAG = "ENABLE_KB_OFFER_SEEN_GUARD"
OFFERS = "kb_offers"
KEY = ("variant_id", "merchant_id", "market", "observed_currency", "amount", "list_vs_sale")
SET = ("last_seen", "in_stock", "evidence_rung", "canonical_url")
UPSERT_KW = {"on_conflict": "variant_id,merchant_id,market,observed_currency,amount,list_vs_sale",
             "ignore_duplicates": True}
SEEN_KEYS = ("reobserved", "repeat", "updated", "stale", "back", "before_first", "unread", "failed", "lost")
WRITER = "[KB_WRITER]"
INGEST = "[KB_INGEST]"
SHOP_A = "shop-a.example.test"  # invented
SHOP_B = "shop-b.example.test"  # invented
DAY = datetime(2026, 12, 1, tzinfo=timezone.utc)
OFF_WORDS = (None, "", "false", " 0 ", "OFF", "dry", "garbage")
DRY_WORDS = ("true", "1", "yes", "on")
FILTERS = ("eq", "in_", "lte", "lt", "gte", "gt")
SELECT_COLUMNS = "variant_id,merchant_id,market,observed_currency,amount,list_vs_sale,first_seen,last_seen"
#: sha256 of the polite fetcher's class source (inspect.getsource, CR LF folded to LF) before this change.
FETCHER_SHA = "238f82d775ad0d8cc4f7e7cf6ce6210b3efd6e381096c45cdd85bbc3d2f4d13f"
#: logger calls per file before this change, and the calls this change adds.
BASE_LOGGER_CALLS = {"scripts/kb_seed_common.py": 2, "scripts/cron_kb_enrich.py": 13, "app/services/kb_ingest.py": 2}
NEW_LOGGER_CALLS = {"scripts/kb_seed_common.py": 2, "scripts/cron_kb_enrich.py": 0, "app/services/kb_ingest.py": 2}
_COUNTS_FORMAT = ("offer_seen mode=%s reobserved=%d repeat=%d updated=%d stale=%d back=%d before_first=%d "
                  "unread=%d failed=%d lost=%d")
NEW_FORMATS = {
    "scripts/kb_seed_common.py": {"%s offer_update_failed (%s)", "%s " + _COUNTS_FORMAT},
    "scripts/cron_kb_enrich.py": set(),
    "app/services/kb_ingest.py": {"[KB_INGEST] offer_update_failed (%s)", "[KB_INGEST] " + _COUNTS_FORMAT},
}


# ---------------------------------------------------------------------------
# environment and modules
# ---------------------------------------------------------------------------

def _clean(monkeypatch):
    """Every ENABLE_* variable and every knob a row can read is removed (the walker rows' belt), then the
    ingest and enrich rows' own names; the switch is absent until a row sets it."""
    hra._clean_env(monkeypatch)
    for name in tuple(s17.CLEARED_ENV) + (s19.FLAG, s19.FILL, s19.WEB) + tuple(s19.KNOBS) + (FLAG,):
        monkeypatch.delenv(name, raising=False)


def _mode(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, value)


def _common():
    return importlib.import_module("scripts.kb_seed_common")


def _ingest():
    return importlib.import_module("app.services.kb_ingest")


def _kb():
    return importlib.import_module("app.services.kb_service")


def _enrich():
    return importlib.import_module("scripts.cron_kb_enrich")


def _walker():
    return importlib.import_module("scripts.cron_feed_walker")


def _operator():
    return importlib.import_module("app.services.kb_operator")


def _d16():
    return importlib.import_module("tests.test_s81_d16_operator_ingest")


def _new(owner, name, label):
    value = getattr(owner, name, None)
    assert value is not None, "%s.%s is missing (INC-SEEN not built)" % (label, name)
    return value


def _call(fn):
    """The type name of what ``fn`` raises, else None (a raise of the unchanged writer stays an assertion)."""
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - the row asserts on the type name
        return type(exc).__name__
    return None


# ---------------------------------------------------------------------------
# invented rows and times
# ---------------------------------------------------------------------------

def _t(minutes):
    return DAY + timedelta(minutes=minutes)


def _iso(minutes):
    """The builder's time text (datetime.isoformat of an aware time)."""
    return _t(minutes).isoformat()


def _z(minutes):
    """The filter's time text: UTC, microseconds, 'Z'."""
    return _t(minutes).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _vid(i):
    return "seen-v%d|100" % i


def _offer(i, minutes, *, merchant=SHOP_A, stock=True, rung="page_evidence", path=None):
    """A builder-shaped offer row (the exact key set of KB_BUILDER_KEYS["kb_offers"])."""
    stamp = _iso(minutes)
    return {"variant_id": _vid(i), "merchant_id": merchant, "market": "BH", "amount": "10.000",
            "observed_currency": "BHD", "evidence_rung": rung, "size_ml": 100, "list_vs_sale": "unknown",
            "in_stock": stock, "first_seen": stamp, "last_seen": stamp, "captured_at": stamp,
            "canonical_url": "https://%s/products/%s" % (merchant, path or "item-%d" % i)}


def _stored(i, first, last, **kw):
    row = _offer(i, last, **kw)
    row["first_seen"] = _iso(first)
    return row


def _four(row):
    return tuple(row[c] for c in SET)


def _line(prefix, mode, **counts):
    return "%s offer_seen mode=%s %s" % (prefix, mode, " ".join("%s=%d" % (k, counts.get(k, 0)) for k in SEEN_KEYS))


def _seen_lines(caplog, prefix):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(prefix + " offer_seen ")]


def _warnings(caplog, prefix):
    return [(r.levelno, r.getMessage()) for r in caplog.records
            if r.getMessage().startswith(prefix + " offer_update_failed")]


# ---------------------------------------------------------------------------
# the store model shared by the stand-ins
# ---------------------------------------------------------------------------

def _n(value):
    """A comparable text form of a key value (10.000 == 10)."""
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            return str(Decimal(str(value)).normalize())
        except (InvalidOperation, ValueError):
            return str(value)
    return str(value)


def _when(value):
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _holds(row, name, args):
    if len(args) < 2:
        return True
    col, val = args[0], args[1]
    have = row.get(col)
    if name == "eq":
        return _n(have) == _n(val)
    if name == "in_":
        return _n(have) in {_n(v) for v in val}
    if have is None:
        return False
    a, b = _when(have), _when(val)
    return {"lte": a <= b, "lt": a < b, "gte": a >= b, "gt": a > b}[name]


def _hits(rows, filters):
    return [r for r in rows if all(_holds(r, name, list(args)) for name, args in filters if name in FILTERS)]


def _seen_order(rows, payload):
    """The store's seen-order check: an update whose result has first_seen > last_seen is refused whole."""
    for r in rows:
        after = dict(r, **(payload or {}))
        first, last = after.get("first_seen"), after.get("last_seen")
        if first and last and _when(first) > _when(last):
            raise RuntimeError("seen-order")


class _Store:
    def __init__(self, tables=None, check=True):
        self.tables = {t: [dict(r) for r in rows] for t, rows in (tables or {}).items()}
        self.check = check

    def rows(self, table):
        return self.tables.setdefault(table, [])

    def upsert(self, table, payload, kwargs):
        rows = self.rows(table)
        payload = payload if isinstance(payload, list) else [payload]
        cols = tuple(c for c in str(kwargs.get("on_conflict") or "id").split(",") if c)
        out = []
        for row in payload:
            key = tuple(_n(row.get(c)) for c in cols)
            if any(tuple(_n(r.get(c)) for c in cols) == key for r in rows):
                continue
            rows.append(dict(row))
            out.append(dict(row))
        return out

    def update(self, table, payload, filters):
        hit = _hits(self.rows(table), filters)
        if self.check and table == OFFERS:
            _seen_order(hit, payload)
        for r in hit:
            r.update(payload or {})
        return [dict(r) for r in hit]

    def select(self, table, filters):
        return [dict(r) for r in _hits(self.rows(table), filters)]

    def offer(self, i, merchant=SHOP_A):
        (row,) = [r for r in self.rows(OFFERS) if r["variant_id"] == _vid(i) and r["merchant_id"] == merchant]
        return row


class SeenQuery(d09.FakeQuery):
    """d09's FakeQuery tests an op name against its class's list, so the time filters are allowed here."""

    def __getattr__(self, name):
        if name not in d09.FakeQuery.OPS + ("lte", "lt", "gte", "gt"):
            raise AttributeError(name)

        def op(*a, **k):
            hook = self.client.build_fail
            if hook is not None and hook(name, a):
                raise RuntimeError("seen-build")
            self.ops.append((name, a, k))
            return self
        return op

    def execute(self):
        self.client.events.append(("db", self.table, self.kind()))
        self.client.executed.append(self)
        if self.client.fail is not None and self.client.fail(self):
            raise RuntimeError("seen-refused")
        return d09._Resp(self.client.answer_for(self))


class SeenClient(d09.FakeClient):
    """The walker's and the enrich job's writer client: insert-ignore on the observation key, the update's
    filters applied, the seen-order check modelled; ``fail`` refuses one executed query, ``build_fail`` raises
    while a query is built, ``answer`` replaces an update's answer."""

    def __init__(self, rows=(), *, fail=None, build_fail=None, answer=None, check=True):
        super().__init__([], (), returned=None, fail=fail)
        self.store = _Store({OFFERS: list(rows)}, check=check)
        self.build_fail, self.answer = build_fail, answer

    def table(self, name):
        return SeenQuery(self, name)

    def answer_for(self, q):
        kind = q.kind()
        filters = [(n, a) for n, a, _k in q.ops if n in FILTERS]
        if kind == "upsert":
            ((a, k),) = q.arg("upsert")
            return self.store.upsert(q.table, list(a[0]), k)
        if kind == "update":
            ((a, _k),) = q.arg("update")
            data = self.store.update(q.table, a[0], filters)
            return self.answer(q, data) if self.answer is not None else data
        if kind == "select":
            return self.store.select(q.table, filters)
        return []

    def requests(self, kinds=None):
        return [(q.table, list(q.ops)) for q in self.executed if kinds is None or q.kind() in kinds]

    def updates(self):
        return [q for q in self.executed if q.table == OFFERS and q.kind() == "update"]

    def row(self, i, merchant=SHOP_A):
        return self.store.offer(i, merchant)


class SeenKbClient(s17._KbClient):
    """The ingest path's and the operator path's client: s17's recorder (any filter name is recorded) over
    the same store model; every request is one entry of ``ops``; a filter name the store model does not
    know raises on the offers table, so no row passes because a call was swallowed."""

    def __init__(self, tables=None, *, fail=None, answer=None, check=True):
        super().__init__()
        self.seen = _Store(tables, check=check)
        self.fail, self.answer = fail, answer

    def _execute(self, q):
        with self.lock:
            entry = {"table": q.table, "op": q.op, "payload": copy.deepcopy(q.payload), "kwargs": dict(q.kwargs),
                     "filters": [list(f) for f in q.filters], "columns": q.columns}
            self.ops.append(entry)
            if q.table == OFFERS and [f[0] for f in q.filters if f[0] not in FILTERS]:
                raise AssertionError("an unknown filter on the offers table")
            if self.fail is not None and self.fail(entry):
                raise RuntimeError("seen-refused")
            filters = [(f[0], f[1]) for f in q.filters if f[0] in FILTERS]
            if q.op in ("upsert", "insert"):
                out = self.seen.upsert(q.table, q.payload, q.kwargs)
                entry["returned"] = out
                return s17._Resp(out)
            if q.op == "update":
                data = self.seen.update(q.table, q.payload, filters)
                return s17._Resp(self.answer(entry, data) if self.answer is not None else data)
            if q.op == "select":
                return s17._Resp(self.seen.select(q.table, filters))
            return s17._Resp([])

    def row(self, i, merchant=SHOP_A):
        return self.seen.offer(i, merchant)


def _refuse_writer(i):
    return lambda q: q.table == OFFERS and q.kind() == "update" and ("eq", ("variant_id", _vid(i)), {}) in q.ops


def _refuse_ingest(i):
    return lambda e: (e["table"] == OFFERS and e["op"] == "update"
                      and ["eq", ["variant_id", _vid(i)], {}] in e["filters"])


def _writer(client):
    return _common().KbWriter(client)


def _ingest_apply(client, rows, *, catch=True):
    """kb_ingest's insert then its re-observation function with mode apply, as run_job will call it."""
    ki, kb = _ingest(), _kb()
    params = inspect.signature(ki._offer_rows_changed).parameters
    assert "mode" in params and "catch" in params, "_offer_rows_changed takes no mode / catch (INC-SEEN not built)"
    returned = ki._insert_ignore(client, OFFERS, rows, tuple(kb.KB_OFFER_OBSERVATION_KEY))
    counts = {"offer_updates": 0}
    raised = _call(lambda: ki._offer_rows_changed(client, kb, rows, returned, counts, mode="apply", catch=catch))
    return counts, raised


def _s13_pair():
    """s17's S13 world: one product of a Bahrain shop, one of a shop with no record (no offer row)."""
    p0 = s17._on_bahrain(s17._product(0))
    p1 = s17._product(1)
    p1 = s17._with_price(p1, url=p1["price"]["url"].split("?")[0].replace(s17.HOST_B, s17.HOST_Z))
    return [p0, p1]


def _ingest_job(monkeypatch, client):
    return s17._run_job(monkeypatch, _s13_pair(), client=client, records=s17._bahrain_records())


def _entries(client):
    return [{k: v for k, v in o.items() if k != "thread"} for o in client.ops]


# ---------------------------------------------------------------------------
# RED rows: the switch
# ---------------------------------------------------------------------------

def test_inc_seen_r01_mode_table(monkeypatch):
    """The jobs' mode table for both helpers; the word dry is off; both helpers agree."""
    _clean(monkeypatch)
    writer_mode = _new(_common(), "offer_seen_mode", "kb_seed_common")
    ingest_mode = _new(_ingest(), "offer_seen_mode", "kb_ingest")
    table = [(v, "off") for v in OFF_WORDS] + [(v, "dry") for v in DRY_WORDS] + [(" APPLY ", "apply")]
    for value, want in table:
        _mode(monkeypatch, value)
        assert writer_mode() == want, ("kb_seed_common", value)
        assert ingest_mode() == want, ("kb_ingest", value)


def test_inc_seen_r02_switch_read_once_per_run(monkeypatch):
    """One KbWriter and three offers() calls read the switch once; run_job reads it once per job; the
    operator's route reads it once per request."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    reads = []
    real = os.getenv

    def counting(name, *a, **k):
        if name == FLAG:
            reads.append(name)
        return real(name, *a, **k)
    monkeypatch.setattr(os, "getenv", counting)
    writer = _writer(SeenClient([_stored(0, -1440, -1440)]))
    for minutes in (0, 10, 20):
        writer.offers([_offer(0, minutes)])
    assert len(reads) == 1, ("writer reads", len(reads))
    reads.clear()
    client = SeenKbClient()
    _ingest_job(monkeypatch, client)
    _ingest_job(monkeypatch, client)
    assert len(reads) == 2, ("job reads", len(reads))
    op, d16 = _operator(), _d16()
    now = DAY + timedelta(days=1)
    monkeypatch.setattr(op, "_now", lambda: now)
    kb_client = SeenKbClient({"kb_merchants": [d16._merchant(d16.HOST_A)]}, check=False)
    op.ingest(kb_client, op.OperatorIngest(**d16._body(og_image=None, specs={}, captured_at=_iso(60))), now)
    reads.clear()
    op.ingest(kb_client, op.OperatorIngest(**d16._body(og_image=None, specs={}, captured_at=_iso(120))), now)
    assert len(reads) == 1, ("operator reads", len(reads))


# ---------------------------------------------------------------------------
# RED rows: KbWriter.offers under apply
# ---------------------------------------------------------------------------

def test_inc_seen_r03_writer_older_read_leaves_row(monkeypatch, caplog):
    """An older observation never overwrites a newer one; the update carries lte on its own time."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    stored = _stored(0, -1440, 120, stock=False)
    client = SeenClient([stored])
    new = _offer(0, 0, stock=True, rung="platform_api", path="item-0-alt")
    raised = _call(lambda: _writer(client).offers([new]))
    assert raised is None, raised
    assert _four(client.row(0)) == _four(stored), "a set column moved"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, stale=1)]
    (upd,) = client.updates()
    assert ("lte", ("last_seen", _z(0)), {}) in upd.ops, "no lte filter on the update"
    assert upd.ops[0] == ("update", ({c: new[c] for c in SET},), {}), "the update's arguments"


def test_inc_seen_r04_writer_equal_time_updates(monkeypatch, caplog):
    """An observation at the stored time updates in_stock, rung and URL; last_seen stays."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    client = SeenClient([_stored(0, -1440, 120, stock=False)])
    new = _offer(0, 120, stock=True, rung="platform_api", path="item-0-alt")
    raised = _call(lambda: _writer(client).offers([new]))
    assert raised is None, raised
    assert _four(client.row(0)) == _four(new), "the equal-time update did not land"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, updated=1)]


def test_inc_seen_r05_writer_newer_moves_all_four(monkeypatch, caplog):
    """A newer observation moves all four set columns."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    client = SeenClient([_stored(0, -1440, 120, stock=False)])
    new = _offer(0, 180, stock=True, rung="platform_api", path="item-0-alt")
    raised = _call(lambda: _writer(client).offers([new]))
    assert raised is None, raised
    assert _four(client.row(0)) == _four(new), "the newer update did not land"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, updated=1)]


def test_inc_seen_r06_writer_before_first_seen_kept(monkeypatch, caplog):
    """A time earlier than first_seen leaves the row whole (first_seen too) and raises nothing."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    stored = _stored(0, 60, 60, stock=False)
    client = SeenClient([stored])
    raised = _call(lambda: _writer(client).offers([_offer(0, 0)]))
    assert raised is None, raised
    assert client.row(0) == stored, "the row moved"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, stale=1)]


def test_inc_seen_r07_writer_one_refused_row_counted(monkeypatch, caplog):
    """One refused update is counted and logged; the call's other updates are sent."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    client = SeenClient([_stored(i, -1440, -1440) for i in range(4)], fail=_refuse_writer(1))
    out = []
    raised = _call(lambda: out.append(_writer(client).offers([_offer(i, 0) for i in range(4)])))
    assert raised is None, raised
    assert out == [3], out
    assert [client.row(i)["last_seen"] for i in range(4)] == [_iso(0), _iso(-1440), _iso(0), _iso(0)]
    assert _warnings(caplog, WRITER) == [(logging.WARNING, "[KB_WRITER] offer_update_failed (RuntimeError)")]
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=4, updated=3, failed=1)]


def test_inc_seen_r08_walker_host_write_goes_on(monkeypatch, caplog):
    """The walker's host write with one refused update logs no host-level failure; the rest is sent."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    client = SeenClient([_stored(i, -1440, -1440) for i in range(4)], fail=_refuse_writer(1))
    writer = _writer(client)
    walk = types.SimpleNamespace(host=SHOP_A, product_rows={}, variant_rows={},
                                 offer_rows=[_offer(i, 0) for i in range(4)])
    _walker()._write_host(writer, walk)
    assert not [r for r in caplog.records if "write failed" in r.getMessage()], "a host-level write failure"
    assert [client.row(i)["last_seen"] for i in (0, 2, 3)] == [_iso(0)] * 3


def test_inc_seen_r09_dry_writes_as_off_and_counts(monkeypatch, caplog):
    """Dry sends today's inserts and updates and adds one read per merchant and 25 re-observations; the world
    of a row inserted later elsewhere gives its counts line literally and the raise goes on as today."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    stored = [_stored(i, -1440, -1440) for i in range(27)] + [_stored(27, -1440, -1440, merchant=SHOP_B)]
    rows = [_offer(i, 0) for i in range(27)] + [_offer(27, 0, merchant=SHOP_B)] + [_offer(99, 0)]
    sent = {}
    for value in (None, "true"):
        _mode(monkeypatch, value)
        client = SeenClient(stored)
        _writer(client).offers(copy.deepcopy(rows))
        sent[value] = client
    writes = ("upsert", "update")
    assert sent["true"].requests(writes) == sent[None].requests(writes), "dry writes differ"
    selects = sent["true"].requests(("select",))
    assert [ops[1][1][1] for _table, ops in selects] == [SHOP_A, SHOP_A, SHOP_B], "one read per merchant chunk"
    assert selects[0][1] == [("select", (SELECT_COLUMNS,), {}), ("eq", ("merchant_id", SHOP_A), {}),
                             ("in_", ("variant_id", sorted({_vid(i) for i in range(25)})), {}),
                             ("gt", ("last_seen", _z(0)), {})], "the read's filters"
    assert sent[None].requests(("select",)) == [], "off reads"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "dry", reobserved=28, updated=28)]
    caplog.clear()
    _mode(monkeypatch, "true")
    client = SeenClient([_stored(0, -1440, -1440), _stored(1, 60, 60), _stored(2, -1440, 120)])
    raised = _call(lambda: _writer(client).offers([_offer(i, 0) for i in range(4)]))
    assert raised == "RuntimeError", raised
    assert _seen_lines(caplog, WRITER) == [
        "[KB_WRITER] offer_seen mode=dry reobserved=3 repeat=0 updated=1 stale=0 back=1 before_first=1 "
        "unread=0 failed=1 lost=1"]


def test_inc_seen_r10_dry_read_fault_counts_unread(monkeypatch, caplog):
    """A raising dry read counts its chunk unread; the writes stay today's and nothing raises."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    stored = [_stored(0, -1440, 120), _stored(2, -1440, 120)]
    rows = [_offer(0, 0), _offer(2, 0)]
    sent = {}
    for value in (None, "true"):
        _mode(monkeypatch, value)
        client = SeenClient(stored, fail=lambda q: q.kind() == "select")
        raised = _call(lambda: _writer(client).offers(copy.deepcopy(rows)))
        assert raised is None, (value, raised)
        sent[value] = client.requests(("upsert", "update"))
    assert sent["true"] == sent[None], "dry writes differ"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "dry", reobserved=2, updated=2, unread=2)]


def _logger_calls(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger"]


def _allowed_arg(node):
    """The prefix constant, the mode word, an exception's type name, or the integer tally (starred)."""
    if isinstance(node, ast.Name) and node.id in ("OFFER_SEEN_PREFIX", "mode"):
        return True
    if (isinstance(node, ast.Attribute) and node.attr == "seen_mode" and isinstance(node.value, ast.Name)
            and node.value.id == "self"):
        return True
    if (isinstance(node, ast.Attribute) and node.attr == "__name__" and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name) and node.value.func.id == "type"):
        return True
    if isinstance(node, ast.Starred) and isinstance(node.value, ast.ListComp):
        comp = node.value
        gens = comp.generators
        return (isinstance(comp.elt, ast.Subscript) and isinstance(comp.elt.value, ast.Name)
                and comp.elt.value.id == "tally" and len(gens) == 1 and not gens[0].ifs
                and isinstance(gens[0].iter, ast.Name) and gens[0].iter.id in ("OFFER_SEEN_KEYS", "_OFFER_SEEN_KEYS"))
    return False


def test_inc_seen_r11_new_log_lines_constant(monkeypatch, caplog):
    """Every logger call the change adds has a constant format with %s / %d only and arguments that are the
    prefix constant, the mode word, the integer tally or an exception's type name; no other logger call is
    added; no record of the change holds a host, an address, a key or a time."""
    for path, base in BASE_LOGGER_CALLS.items():
        calls = _logger_calls(path)
        assert len(calls) == base + NEW_LOGGER_CALLS[path], (path, "logger calls", len(calls))
        new = [c for c in calls if c.args and isinstance(c.args[0], ast.Constant) and isinstance(c.args[0].value, str)
               and ("offer_seen" in c.args[0].value or "offer_update_failed" in c.args[0].value)]
        assert len(new) == NEW_LOGGER_CALLS[path], (path, "new calls", len(new))
        assert {c.args[0].value for c in new} == NEW_FORMATS[path], (path, "formats")
        for call in new:
            fmt = call.args[0].value
            assert set(re.findall(r"%.", fmt)) <= {"%s", "%d"}, (path, call.lineno)
            assert not call.keywords, (path, call.lineno)
            assert call.func.attr == ("warning" if "offer_update_failed" in fmt else "info"), (path, call.lineno)
            assert all(_allowed_arg(a) for a in call.args[1:]), (path, call.lineno, "argument")
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    client = SeenClient([_stored(i, -1440, -1440) for i in range(4)], fail=_refuse_writer(1))
    _call(lambda: _writer(client).offers([_offer(i, 0) for i in range(4)]))
    kb_client = SeenKbClient({OFFERS: [_stored(i, -1440, -1440) for i in range(4)]}, fail=_refuse_ingest(1))
    _ingest_apply(kb_client, [_offer(i, 0) for i in range(4)])
    mine = [r.getMessage() for r in caplog.records
            if "offer_seen" in r.getMessage() or "offer_update_failed" in r.getMessage()]
    assert len(mine) == 4, len(mine)
    for msg in mine:
        assert "example.test" not in msg and "http" not in msg and "seen-v" not in msg, "a key or host logged"
        assert not re.search(r"\d{4}-\d\d-\d\d", msg), "a time logged"


def test_inc_seen_r12_writer_repeated_key_newer_read(monkeypatch, caplog):
    """Apply sends a later row of a key the call inserted to the guarded update; dry skips it as today."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    rows = [_offer(8, 10, stock=True), _offer(8, 30, stock=False)]
    _mode(monkeypatch, "apply")
    client = SeenClient()
    assert _call(lambda: _writer(client).offers(copy.deepcopy(rows))) is None
    got = client.row(8)
    assert (got["first_seen"], got["last_seen"], got["in_stock"]) == (_iso(10), _iso(30), False), "a new key"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, repeat=1, updated=1)]
    caplog.clear()
    client = SeenClient([_stored(8, -1440, 5)])
    assert _call(lambda: _writer(client).offers(copy.deepcopy(rows))) is None
    assert (client.row(8)["last_seen"], client.row(8)["in_stock"]) == (_iso(30), False), "a standing key"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=2, updated=2)]
    caplog.clear()
    _mode(monkeypatch, "true")
    client = SeenClient()
    assert _call(lambda: _writer(client).offers(copy.deepcopy(rows))) is None
    assert client.updates() == [] and client.row(8)["last_seen"] == _iso(10), "dry sent the repeat"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "dry", repeat=1)]


def test_inc_seen_r13_writer_loss_count(monkeypatch, caplog):
    """A fault outside the per-row catch counts failed 1 and lost = the rows not sent, then raises."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    rows = [_offer(i, 0) for i in range(4)]
    url2 = rows[2]["canonical_url"]
    client = SeenClient([_stored(i, -1440, -1440) for i in range(4)],
                        build_fail=lambda name, a: name == "update" and a[0].get("canonical_url") == url2)
    raised = _call(lambda: _writer(client).offers(rows))
    assert raised == "RuntimeError", raised
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=4, updated=2, failed=1, lost=2)]
    assert [client.row(i)["last_seen"] for i in range(4)] == [_iso(0), _iso(0), _iso(-1440), _iso(-1440)]


# ---------------------------------------------------------------------------
# RED rows: the enrich job
# ---------------------------------------------------------------------------

def _s19_env(monkeypatch):
    """s19's own fixture, here (its fixtures do not reach this file)."""
    for name in (s19.FLAG, s19.FILL, s19.WEB) + tuple(s19.KNOBS):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(_common(), "_now", lambda: s19.NOW)
    from app.services import llm_spend_breaker as br

    def _boom(*_a, **_k):
        raise AssertionError("the enrich job never calls the spend breaker")
    for name in ("reserve", "settle", "record"):
        if hasattr(br, name):
            monkeypatch.setattr(br, name, _boom)


def _s19_offer(pid, url, days):
    stamp = (s19.NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    return {"variant_id": s19._vid(pid, 100), "merchant_id": s19.HOST_A, "market": "BH", "observed_currency": "BHD",
            "amount": "42.500", "canonical_url": url, "last_seen": stamp, "captured_at": stamp,
            "first_seen": stamp, "list_vs_sale": "unknown", "evidence_rung": "page_evidence",
            "size_ml": 100, "in_stock": True}


def test_inc_seen_r14_enrich_leg_goes_on_after_refused_row(monkeypatch, caplog):
    """A refresh leg over two products whose first offer update is refused: the leg goes on, the second
    product's update is sent, one refusal WARNING, one counts line per offers() call."""
    _clean(monkeypatch)
    _s19_env(monkeypatch)
    _mode(monkeypatch, "apply")
    pa, pb = s19._pid("A"), s19._pid("B")
    tables = {"kb_gaps": [s19._gap(pa, "price", demand=5), s19._gap(pb, "image", demand=2)],
              "kb_products": s19._products("A", "B"),
              "kb_merchants": [s19._merchant(s19.HOST_A, template=s19.TEMPLATE_A)],
              "kb_offers": [_s19_offer(pa, s19.PDP_A, 3), _s19_offer(pb, s19.PDP_A2, 10)], "kb_variants": []}
    plan = {u: ("status", 200, "<html/>") for u in (s19.PDP_A, s19.PDP_A2)}
    extract = {u: dict(s19.EXTRACTED, url=u) for u in (s19.PDP_A, s19.PDP_A2)}
    refused = []

    class _Refusing(s19._Client):
        """s19's client has no fail hook: this one refuses the FIRST offer update and models the check;
        a filter name s19's matcher does not know raises on the offers table (the refresh leg's read
        filters with like, which it knows)."""

        def _execute(self, q):
            if q.table == OFFERS and [f[0] for f in q.filters if f[0] not in FILTERS + ("like",)]:
                raise AssertionError("an unknown filter on the offers table")
            if q.table == OFFERS and q.op == "update":
                if not refused:
                    refused.append(1)
                    with self.lock:
                        self.ops.append({"table": q.table, "op": q.op, "payload": q.payload, "kwargs": q.kwargs,
                                         "filters": q.filters, "columns": q.columns})
                    raise RuntimeError("seen-refused")
                _seen_order(_hits(self.tables.get(OFFERS, []), q.filters), q.payload)
            return super()._execute(q)
    monkeypatch.setattr(s19, "_Client", _Refusing)
    res = s19._run(monkeypatch, caplog, "apply", tables=tables, plan=plan, extract=extract,
                   argv=["--leg", "refresh"], fill=False, env={"KB_ENRICH_HEAD_N": "2", "KB_ENRICH_TAIL_WEEKDAY": "3"})
    messages = [r.getMessage() for r in caplog.records]
    assert not [m for m in messages if "leg=refresh failed" in m], "the leg ended"
    ups = [o for o in res["client"].ops if o["table"] == OFFERS and o["op"] == "update"]
    assert len(ups) == 2, len(ups)
    assert ("eq", ["variant_id", s19._vid(pb, 100)]) in ups[1]["filters"], "the second product's update"
    assert _warnings(caplog, WRITER) == [(logging.WARNING, "[KB_WRITER] offer_update_failed (RuntimeError)")]
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, failed=1),
                                           _line(WRITER, "apply", reobserved=1, updated=1)]


def test_inc_seen_r15_enrich_stamp_is_fetch_time_under_apply(monkeypatch):
    """Under apply an enrich offer is stamped at its fetch, off and dry keep the run start; then the newer
    read wins in both write orders."""
    _clean(monkeypatch)
    enrich, common = _enrich(), _common()
    run = enrich.EnrichRun.__new__(enrich.EnrichRun)
    run.now = _t(0)
    monkeypatch.setattr(common, "_now", lambda: _t(90))
    stamp = getattr(run, "_offer_stamp", None)
    assert stamp is not None, "EnrichRun._offer_stamp is missing (INC-SEEN not built)"
    for mode, want in (("apply", _t(90)), ("dry", _t(0)), ("off", _t(0))):
        run.writer = types.SimpleNamespace(seen_mode=mode)
        assert stamp() == want, mode
    run.writer = types.SimpleNamespace(seen_mode="apply")
    minutes = int((stamp() - DAY).total_seconds() // 60)
    enrich_row, walker_row = _offer(0, minutes, stock=False), _offer(0, 40, stock=True)
    _mode(monkeypatch, "apply")
    for order in ((enrich_row, walker_row), (walker_row, enrich_row)):
        client = SeenClient([_stored(0, -1440, -1440)])
        writer = _writer(client)
        for row in order:
            assert _call(lambda r=row: writer.offers([dict(r)])) is None
        assert (client.row(0)["last_seen"], client.row(0)["in_stock"]) == (_iso(90), False), "write order"


# ---------------------------------------------------------------------------
# RED rows: the ingest path and the operator's call
# ---------------------------------------------------------------------------

def test_inc_seen_r16_ingest_older_read_leaves_row(monkeypatch, caplog):
    """The ingest path: an older observation never overwrites a newer one; lte on its own time."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    stored = _stored(0, -1440, 120, stock=False)
    client = SeenKbClient({OFFERS: [stored]})
    counts, raised = _ingest_apply(client, [_offer(0, 0, stock=True, rung="platform_api", path="item-0-alt")])
    assert raised is None, raised
    assert _four(client.row(0)) == _four(stored), "a set column moved"
    assert counts == {"offer_updates": 0}, counts
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, stale=1)]
    (upd,) = [o for o in client.ops if o["table"] == OFFERS and o["op"] == "update"]
    assert ["lte", ["last_seen", _z(0)], {}] in upd["filters"], "no lte filter on the update"
    assert upd["kwargs"] == {}, "the update's arguments"


def test_inc_seen_r17_ingest_equal_time_updates(monkeypatch, caplog):
    """The ingest path: an equal time updates."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    client = SeenKbClient({OFFERS: [_stored(0, -1440, 120, stock=False)]})
    new = _offer(0, 120, stock=True, rung="platform_api", path="item-0-alt")
    counts, raised = _ingest_apply(client, [new])
    assert raised is None, raised
    assert _four(client.row(0)) == _four(new), "the equal-time update did not land"
    assert counts == {"offer_updates": 1}, counts
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, updated=1)]


def test_inc_seen_r18_ingest_newer_moves_all_four(monkeypatch, caplog):
    """The ingest path: a newer observation moves all four set columns."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    client = SeenKbClient({OFFERS: [_stored(0, -1440, 120, stock=False)]})
    new = _offer(0, 180, stock=True, rung="platform_api", path="item-0-alt")
    counts, raised = _ingest_apply(client, [new])
    assert raised is None, raised
    assert _four(client.row(0)) == _four(new), "the newer update did not land"
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, updated=1)]


def test_inc_seen_r19_ingest_before_first_seen_kept(monkeypatch, caplog):
    """The ingest path: a time earlier than first_seen leaves the row whole and raises nothing."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    stored = _stored(0, 60, 60, stock=False)
    client = SeenKbClient({OFFERS: [stored]})
    counts, raised = _ingest_apply(client, [_offer(0, 0)])
    assert raised is None, raised
    assert client.row(0) == stored, "the row moved"
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, stale=1)]


def test_inc_seen_r20_ingest_one_refused_row_counted(monkeypatch, caplog):
    """The ingest path with catch: one refused update is counted and logged; the others are sent."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    client = SeenKbClient({OFFERS: [_stored(i, -1440, -1440) for i in range(4)]}, fail=_refuse_ingest(1))
    counts, raised = _ingest_apply(client, [_offer(i, 0) for i in range(4)])
    assert raised is None, raised
    assert counts == {"offer_updates": 3}, counts
    assert [client.row(i)["last_seen"] for i in range(4)] == [_iso(0), _iso(-1440), _iso(0), _iso(0)]
    assert _warnings(caplog, INGEST) == [(logging.WARNING, "[KB_INGEST] offer_update_failed (RuntimeError)")]
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=4, updated=3, failed=1)]


def test_inc_seen_r21_ingest_repeated_key_newer_read(monkeypatch, caplog):
    """The ingest path: a later row of a key the call inserted goes to the guarded update."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    client = SeenKbClient({OFFERS: []})
    counts, raised = _ingest_apply(client, [_offer(8, 10, stock=True), _offer(8, 30, stock=False)])
    assert raised is None, raised
    assert (client.row(8)["last_seen"], client.row(8)["in_stock"]) == (_iso(30), False), "the newer read"
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, repeat=1, updated=1)]


def test_inc_seen_r22_ingest_job_goes_on_after_refused_row(monkeypatch, caplog):
    """run_job with one refused offer update under apply still sends what follows it, logs one job line and
    counts only touched rows as offer_updates."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    _mode(monkeypatch, "apply")
    tails = {}
    for refuse in (False, True):
        client = SeenKbClient()
        _ingest_job(monkeypatch, client)
        client.ops.clear()
        if refuse:
            client.fail = lambda e: e["table"] == OFFERS and e["op"] == "update"
        caplog.clear()
        raised = _call(lambda c=client: _ingest_job(monkeypatch, c))
        assert raised is None, (refuse, raised)
        steps = [(o["table"], o["op"]) for o in client.ops]
        assert (OFFERS, "update") in steps, (refuse, "no re-observation")
        tails[refuse] = steps[steps.index((OFFERS, "update")) + 1:]
        jobs = [r.getMessage() for r in caplog.records if r.getMessage().startswith("[KB_INGEST] job ")]
        assert len(jobs) == 1, (refuse, len(jobs))
        assert re.search(r"\boffer_updates=%d\b" % (0 if refuse else 1), jobs[0]), (refuse, "offer_updates")
    assert tails[True] == tails[False] and tails[True], "the job stopped after the refused update"
    assert len(_warnings(caplog, INGEST)) == 1


def test_inc_seen_r23_operator_call_guarded_and_raising(monkeypatch, caplog):
    """The operator's exact call: an older time leaves the row and raises nothing; a refused update still
    propagates (the route's refusal stays) after one counts line with failed 1."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    ki, kb = _ingest(), _kb()
    stored = _stored(0, -1440, 120, stock=False)
    client = SeenKbClient({OFFERS: [stored]})
    offers = [_offer(0, 0, stock=None, rung="operator")]
    returned = ki._insert_ignore(client, OFFERS, offers, tuple(kb.KB_OFFER_OBSERVATION_KEY))
    reobserved = {"offer_updates": 0}
    raised = _call(lambda: ki._offer_rows_changed(client, kb, offers, returned, reobserved))
    assert raised is None, raised
    assert client.row(0) == stored, "the older post moved the row"
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, stale=1)]
    caplog.clear()
    client2 = SeenKbClient({OFFERS: [_stored(0, -1440, -1440)]}, fail=_refuse_ingest(0))
    offers2 = [_offer(0, 0, stock=None, rung="operator")]
    returned2 = ki._insert_ignore(client2, OFFERS, offers2, tuple(kb.KB_OFFER_OBSERVATION_KEY))
    raised = _call(lambda: ki._offer_rows_changed(client2, kb, offers2, returned2, {"offer_updates": 0}))
    assert raised == "RuntimeError", raised
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, failed=1)]


# ---------------------------------------------------------------------------
# RED rows: the store's answer (a row back; an empty list; no rows at all)
# ---------------------------------------------------------------------------

ANSWERS = (("rows", lambda q, data: data, {"updated": 1}), ("empty", lambda q, data: [], {"stale": 1}),
           ("none", lambda q, data: None, {"unread": 1}))


def test_inc_seen_r24_writer_three_answers(monkeypatch, caplog):
    """An update answer with rows counts updated, an empty list stale, an answer carrying no rows at all
    (None) unread, never zero touched."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    for name, answer, want in ANSWERS:
        caplog.clear()
        client = SeenClient([_stored(0, -1440, -1440)], answer=answer)
        out = []
        assert _call(lambda c=client, o=out: o.append(_writer(c).offers([_offer(0, 0)]))) is None, name
        assert out == [want.get("updated", 0)], (name, out)
        assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, **want)], name


def test_inc_seen_r25_ingest_three_answers(monkeypatch, caplog):
    """The same three answers through the ingest path."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    for name, answer, want in ANSWERS:
        caplog.clear()
        client = SeenKbClient({OFFERS: [_stored(0, -1440, -1440)]}, answer=answer)
        counts, raised = _ingest_apply(client, [_offer(0, 0)])
        assert raised is None, (name, raised)
        assert counts == {"offer_updates": want.get("updated", 0)}, (name, counts)
        assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, **want)], name


# ---------------------------------------------------------------------------
# RED rows: the ingest path's count-only mode and the enrich job's own stamp
# ---------------------------------------------------------------------------

def test_inc_seen_r26_ingest_dry_writes_as_off_and_counts(monkeypatch, caplog):
    """The ingest path at the count-only mode sends today's insert and updates and ONE read per merchant before
    the first update; the world of a row inserted later elsewhere gives its counts line literally and the
    raise goes on as today; a refused read counts unread and raises nothing."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    ki, kb = _ingest(), _kb()
    params = inspect.signature(ki._offer_rows_changed).parameters
    assert "mode" in params and "catch" in params, "_offer_rows_changed takes no mode / catch (INC-SEEN not built)"
    observed = tuple(kb.KB_OFFER_OBSERVATION_KEY)

    def run(client, rows, mode):
        returned = ki._insert_ignore(client, OFFERS, rows, observed)
        counts = {"offer_updates": 0}
        raised = _call(lambda: ki._offer_rows_changed(client, kb, rows, returned, counts, mode=mode, catch=True))
        return counts, raised

    world = [_stored(0, -1440, -1440), _stored(2, -1440, 120)]
    rows = [_offer(0, 0), _offer(2, 0)]
    sent = {}
    for mode in ("off", "dry"):
        client = SeenKbClient({OFFERS: world}, check=False)
        counts, raised = run(client, copy.deepcopy(rows), mode)
        assert raised is None, (mode, raised)
        assert counts == {"offer_updates": 2}, (mode, counts)
        sent[mode] = client.ops
    writes = ("upsert", "update")
    assert [e for e in sent["dry"] if e["op"] in writes] == [e for e in sent["off"] if e["op"] in writes], \
        "dry writes differ"
    reads = [i for i, e in enumerate(sent["dry"]) if e["op"] == "select"]
    updates = [i for i, e in enumerate(sent["dry"]) if e["op"] == "update"]
    assert len(reads) == 1 and updates and reads[0] < updates[0], "one read before the first update"
    read = sent["dry"][reads[0]]
    assert (read["table"], read["columns"]) == (OFFERS, SELECT_COLUMNS), "the read's columns"
    assert read["filters"] == [["eq", ["merchant_id", SHOP_A], {}], ["in_", ["variant_id", [_vid(0), _vid(2)]], {}],
                               ["gt", ["last_seen", _z(0)], {}]], "the read's filters"
    assert [e for e in sent["off"] if e["op"] == "select"] == [], "off reads"
    caplog.clear()
    client = SeenKbClient({OFFERS: [_stored(0, -1440, -1440), _stored(1, 60, 60), _stored(2, -1440, 120)]})
    counts, raised = run(client, [_offer(i, 0) for i in range(4)], "dry")
    assert raised == "RuntimeError", raised
    assert _seen_lines(caplog, INGEST) == [
        "[KB_INGEST] offer_seen mode=dry reobserved=3 repeat=0 updated=1 stale=0 back=1 before_first=1 "
        "unread=0 failed=1 lost=1"]
    caplog.clear()
    client = SeenKbClient({OFFERS: world}, check=False, fail=lambda e: e["op"] == "select")
    counts, raised = run(client, copy.deepcopy(rows), "dry")
    assert raised is None, raised
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "dry", reobserved=2, updated=2, unread=2)]


def _harvest_last_seen(monkeypatch):
    """The enrich job's harvest itself, the clock moved: one stored offer of s19's product A (seen a day before
    the run), the run started at 0, the fetch at 90; s19's extracted price. The last_seen of the one offer
    update it sends."""
    enrich, common = _enrich(), _common()
    pid = s19._pid("A")
    stored = dict(_s19_offer(pid, s19.PDP_A, 0), first_seen=_iso(-1440), last_seen=_iso(-1440),
                  captured_at=_iso(-1440))
    client = SeenClient([stored])
    run = enrich.EnrichRun(client, None, _t(0), False)
    monkeypatch.setattr(common, "_now", lambda: _t(90))
    monkeypatch.setattr(importlib.import_module("app.services.price_service"), "extract_price_from_html",
                        lambda *_a, **_k: dict(s19.EXTRACTED, url=s19.PDP_A))
    res = types.SimpleNamespace(url=s19.PDP_A, body="<html/>")
    product = s19._products("A")[0]
    run.harvest("refresh", pid, product, s19._merchant(s19.HOST_A, template=s19.TEMPLATE_A), res, s19.PDP_A,
                offer=stored)
    (upd,) = client.updates()
    return upd.ops[0][1][0]["last_seen"]


def test_inc_seen_r27_enrich_harvest_stamps_fetch_time(monkeypatch):
    """Under apply the offer the enrich job's harvest writes carries the fetch's own time."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    assert _harvest_last_seen(monkeypatch) == _iso(90), "the enrich offer is not stamped at its fetch"


# ---------------------------------------------------------------------------
# RED rows: a time the guard cannot use, a read answer that is no list, the writer's own counts
# ---------------------------------------------------------------------------

#: a time that cannot be parsed, one that carries no zone, one at the edge of the range, and the type name
#: each costs its row under apply (a time that parses to nothing is the fixed word ValueError)
BAD_TIMES = (("not-a-time", "ValueError"), (_t(0).replace(tzinfo=None).isoformat(), "ValueError"),
             ("0001-01-01T00:00:00+05:00", "OverflowError"))


def _bad(i, text, **kw):
    row = _offer(i, 0, **kw)
    row["last_seen"] = text
    return row


def test_inc_seen_r28_writer_bad_time_costs_one_row(monkeypatch, caplog):
    """Under apply a time that cannot be parsed, carries no zone or lies at the edge of the range costs its own
    row only: counted failed, one WARNING with the type name, no request for it, the next row sent."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    for text, name in BAD_TIMES:
        caplog.clear()
        client = SeenClient([_stored(0, -1440, -1440), _stored(1, -1440, -1440)], check=False)
        out = []
        raised = _call(lambda c=client, o=out, t=text: o.append(_writer(c).offers([_bad(0, t), _offer(1, 0)])))
        assert raised is None, (name, raised)
        assert out == [1], (name, out)
        assert [client.row(i)["last_seen"] for i in (0, 1)] == [_iso(-1440), _iso(0)], name
        ups = client.updates()
        assert len(ups) == 1 and ("eq", ("variant_id", _vid(1)), {}) in ups[0].ops, (name, "the requests sent")
        assert _warnings(caplog, WRITER) == [(logging.WARNING, "[KB_WRITER] offer_update_failed (%s)" % name)], name
        assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=2, updated=1, failed=1)], name


def test_inc_seen_r29_ingest_bad_time_costs_one_row(monkeypatch, caplog):
    """The ingest path with catch: the same three times each cost their own row only."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    for text, name in BAD_TIMES:
        caplog.clear()
        client = SeenKbClient({OFFERS: [_stored(0, -1440, -1440), _stored(1, -1440, -1440)]}, check=False)
        counts, raised = _ingest_apply(client, [_bad(0, text), _offer(1, 0)])
        assert raised is None, (name, raised)
        assert counts == {"offer_updates": 1}, (name, counts)
        assert [client.row(i)["last_seen"] for i in (0, 1)] == [_iso(-1440), _iso(0)], name
        ups = [o for o in client.ops if o["table"] == OFFERS and o["op"] == "update"]
        assert len(ups) == 1 and ["eq", ["variant_id", _vid(1)], {}] in ups[0]["filters"], (name, "the requests")
        assert _warnings(caplog, INGEST) == [(logging.WARNING, "[KB_INGEST] offer_update_failed (%s)" % name)], name
        assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=2, updated=1, failed=1)], name


def test_inc_seen_r30_operator_bad_time_raises(monkeypatch, caplog):
    """The operator's exact call keeps its raise for the same three times: no request for the row, no WARNING,
    one counts line with failed 1."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    ki, kb = _ingest(), _kb()
    for text, name in BAD_TIMES:
        caplog.clear()
        stored = _stored(0, -1440, -1440)
        client = SeenKbClient({OFFERS: [stored]}, check=False)
        offers = [_bad(0, text, stock=None, rung="operator")]
        returned = ki._insert_ignore(client, OFFERS, offers, tuple(kb.KB_OFFER_OBSERVATION_KEY))
        raised = _call(lambda c=client, o=offers, r=returned:
                       ki._offer_rows_changed(c, kb, o, r, {"offer_updates": 0}))
        assert raised == name, (name, raised)
        assert client.row(0) == stored, (name, "the row moved")
        assert [o for o in client.ops if o["op"] == "update"] == [], (name, "an update was sent")
        assert _warnings(caplog, INGEST) == [], name
        assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, failed=1)], name


def test_inc_seen_r31_writer_dry_answer_no_list_unread(monkeypatch, caplog):
    """At the count-only mode a read answer that is no list counts its chunk unread, never as nothing stored;
    the writes stay today's."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)

    class _NoList(SeenClient):
        read_answer = None

        def answer_for(self, q):
            return self.read_answer if q.kind() == "select" else super().answer_for(q)
    stored = [_stored(0, -1440, 120), _stored(2, -1440, 120)]
    rows = [_offer(0, 0), _offer(2, 0)]
    for data in (None, {}):
        sent = {}
        for value in (None, "true"):
            _mode(monkeypatch, value)
            caplog.clear()
            client = _NoList(stored)
            client.read_answer = data
            raised = _call(lambda c=client: _writer(c).offers(copy.deepcopy(rows)))
            assert raised is None, (data, value, raised)
            sent[value] = client.requests(("upsert", "update"))
        assert sent["true"] == sent[None], (data, "dry writes differ")
        assert _seen_lines(caplog, WRITER) == [_line(WRITER, "dry", reobserved=2, updated=2, unread=2)], data


def test_inc_seen_r32_ingest_dry_answer_no_list_unread(monkeypatch, caplog):
    """The ingest path at the count-only mode: a read answer that is no list counts its rows unread."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    ki, kb = _ingest(), _kb()
    params = inspect.signature(ki._offer_rows_changed).parameters
    assert "mode" in params and "catch" in params, "_offer_rows_changed takes no mode / catch (INC-SEEN not built)"

    class _NoList(SeenKbClient):
        read_answer = None

        def _execute(self, q):
            resp = super()._execute(q)
            return s17._Resp(self.read_answer) if q.op == "select" else resp
    for data in (None, {}):
        caplog.clear()
        client = _NoList({OFFERS: [_stored(0, -1440, 120), _stored(2, -1440, 120)]})
        client.read_answer = data
        rows = [_offer(0, 0), _offer(2, 0)]
        returned = ki._insert_ignore(client, OFFERS, rows, tuple(kb.KB_OFFER_OBSERVATION_KEY))
        counts = {"offer_updates": 0}
        raised = _call(lambda c=client, r=rows, d=returned, n=counts:
                       ki._offer_rows_changed(c, kb, r, d, n, mode="dry", catch=True))
        assert raised is None, (data, raised)
        assert counts == {"offer_updates": 2}, (data, counts)
        assert len([o for o in client.ops if o["op"] == "select"]) == 1, (data, "one read")
        assert _seen_lines(caplog, INGEST) == [_line(INGEST, "dry", reobserved=2, updated=2, unread=2)], data


def test_inc_seen_r33_writer_apply_counts(monkeypatch):
    """Under apply the writer's own counts carry the rows updated, stale and failed of a call, of a call that
    raises too."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    names = ("kb_offers_sent", "offer_updates", "offer_stale", "offer_failed")
    client = SeenClient([_stored(0, -1440, -1440), _stored(1, -1440, -1440), _stored(2, -1440, 120),
                         _stored(3, -1440, -1440)], fail=_refuse_writer(1))
    writer = _writer(client)
    raised = _call(lambda: writer.offers([_offer(i, 0) for i in range(4)]))
    assert raised is None, raised
    assert {k: writer.counts.get(k, 0) for k in names} == {
        "kb_offers_sent": 4, "offer_updates": 2, "offer_stale": 1, "offer_failed": 1}, "a call that goes through"
    rows = [_offer(i, 0) for i in range(4)]
    url2 = rows[2]["canonical_url"]
    client = SeenClient([_stored(i, -1440, -1440) for i in range(4)],
                        build_fail=lambda name, a: name == "update" and a[0].get("canonical_url") == url2)
    writer = _writer(client)
    assert _call(lambda: writer.offers(rows)) == "RuntimeError", "the fault outside the per-row catch"
    assert {k: writer.counts.get(k, 0) for k in names} == {
        "kb_offers_sent": 4, "offer_updates": 2, "offer_stale": 0, "offer_failed": 1}, "a call that raises"


def test_inc_seen_r34_writer_repeated_key_older_read_stale(monkeypatch, caplog):
    """Under apply a later row of a key the call inserted whose time is OLDER than the inserted row's is counted
    stale and leaves the row."""
    _clean(monkeypatch)
    _mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)
    client = SeenClient()
    raised = _call(lambda: _writer(client).offers([_offer(8, 30, stock=False), _offer(8, 10, stock=True)]))
    assert raised is None, raised
    got = client.row(8)
    assert (got["first_seen"], got["last_seen"], got["in_stock"]) == (_iso(30), _iso(30), False), "the row moved"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "apply", reobserved=1, repeat=1, stale=1)]
    ups = client.updates()
    assert len(ups) == 1 and ("lte", ("last_seen", _z(10)), {}) in ups[0].ops, "the guarded update"


def test_inc_seen_r35_ingest_repeated_key_older_read_stale(monkeypatch, caplog):
    """The ingest path: a later row of a key the call inserted, older than the inserted row, is counted stale."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    client = SeenKbClient({OFFERS: []})
    counts, raised = _ingest_apply(client, [_offer(8, 30, stock=False), _offer(8, 10, stock=True)])
    assert raised is None, raised
    assert counts == {"offer_updates": 0}, counts
    got = client.row(8)
    assert (got["first_seen"], got["last_seen"], got["in_stock"]) == (_iso(30), _iso(30), False), "the row moved"
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "apply", reobserved=1, repeat=1, stale=1)]


def test_inc_seen_r36_writer_dry_bad_time_chunk_unread(monkeypatch, caplog):
    """At the count-only mode a chunk holding a time that cannot be read counts unread and is not read; the
    other shop's chunk is read; the writes stay today's."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    stored = [_stored(0, -1440, -1440), _stored(1, -1440, -1440), _stored(2, -1440, -1440, merchant=SHOP_B)]
    rows = [_bad(0, "not-a-time"), _offer(1, 0), _offer(2, 0, merchant=SHOP_B)]
    sent = {}
    for value in (None, "true"):
        _mode(monkeypatch, value)
        caplog.clear()
        client = SeenClient(stored, check=False)
        assert _call(lambda c=client: _writer(c).offers(copy.deepcopy(rows))) is None, value
        sent[value] = client
    writes = ("upsert", "update")
    assert sent["true"].requests(writes) == sent[None].requests(writes), "dry writes differ"
    assert [ops[1][1][1] for _table, ops in sent["true"].requests(("select",))] == [SHOP_B], "the reads"
    assert _seen_lines(caplog, WRITER) == [_line(WRITER, "dry", reobserved=3, updated=3, unread=2)]


def test_inc_seen_r37_ingest_dry_bad_time_unread(monkeypatch, caplog):
    """The ingest path at the count-only mode: a time that cannot be read counts unread and sends no read."""
    _clean(monkeypatch)
    caplog.set_level(logging.INFO)
    ki, kb = _ingest(), _kb()
    params = inspect.signature(ki._offer_rows_changed).parameters
    assert "mode" in params and "catch" in params, "_offer_rows_changed takes no mode / catch (INC-SEEN not built)"
    client = SeenKbClient({OFFERS: [_stored(0, -1440, -1440), _stored(1, -1440, -1440)]}, check=False)
    rows = [_bad(0, "not-a-time"), _offer(1, 0)]
    returned = ki._insert_ignore(client, OFFERS, rows, tuple(kb.KB_OFFER_OBSERVATION_KEY))
    counts = {"offer_updates": 0}
    raised = _call(lambda: ki._offer_rows_changed(client, kb, rows, returned, counts, mode="dry", catch=True))
    assert raised is None, raised
    assert counts == {"offer_updates": 2}, counts
    assert [o for o in client.ops if o["op"] == "select"] == [], "a read was sent"
    assert _seen_lines(caplog, INGEST) == [_line(INGEST, "dry", reobserved=2, updated=2, unread=2)]


SIBLING_FILES = ("tests/test_s81_s17_kb_ingest.py", "tests/test_s81_s19_gap_queue.py",
                 "tests/test_s81_d16_operator_ingest.py")


def _cleared_names(path):
    """The text constants of ``path``'s own list of names cleared from the environment before its rows run:
    the tuple bound to CLEARED_ENV, and the tuple its ``_env`` fixture loops over."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    parts = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "CLEARED_ENV"
                                                for t in node.targets):
            parts.append(node.value)
        elif isinstance(node, ast.FunctionDef) and node.name == "_env":
            parts.extend(loop.iter for loop in ast.walk(node) if isinstance(loop, ast.For))
    return {c.value for part in parts for c in ast.walk(part)
            if isinstance(c, ast.Constant) and isinstance(c.value, str)}


def test_inc_seen_r38_sibling_files_clear_the_switch():
    """Three sibling test files pin exact request sequences with the switch absent: each one's own list of
    names cleared from the environment before its rows run holds the switch's name."""
    for path in SIBLING_FILES:
        assert FLAG in _cleared_names(path), (path, "does not clear the switch")


# ---------------------------------------------------------------------------
# CONTROL rows: off is today, request for request
# ---------------------------------------------------------------------------

def _off_world():
    """Every kind of row: a new key, re-observations older, equal and newer than the stored time, a new key
    twice in one call, and a time earlier than the stored first_seen (the check is off in these worlds, so
    every request is seen)."""
    stored = [_stored(0, -1440, 120), _stored(1, -1440, 120), _stored(2, -1440, 120), _stored(3, 60, 60)]
    rows = [_offer(9, 10), _offer(0, 0, stock=False), _offer(1, 120, rung="platform_api"),
            _offer(2, 180, path="item-2-alt"), _offer(8, 10), _offer(8, 30, stock=False), _offer(3, 0)]
    return stored, rows


def _update_ops(row):
    """What today's re-observation sends for one row: the four set columns, then eq on the six key columns."""
    return [("update", ({"last_seen": row["last_seen"], "in_stock": row["in_stock"],
                         "evidence_rung": row["evidence_rung"], "canonical_url": row["canonical_url"]},), {}),
            ("eq", ("variant_id", row["variant_id"]), {}), ("eq", ("merchant_id", row["merchant_id"]), {}),
            ("eq", ("market", row["market"]), {}), ("eq", ("observed_currency", row["observed_currency"]), {}),
            ("eq", ("amount", row["amount"]), {}), ("eq", ("list_vs_sale", row["list_vs_sale"]), {})]


def _payload_order_ok(ops):
    return all(list(a[0]) == list(SET) for name, a, _k in ops if name == "update")


def test_inc_seen_c01_walker_writer_off_sends_today(monkeypatch, caplog):
    """The reader jobs' writer as the nightly reader calls it (_write_host): with the switch absent or off the
    requests are one insert of the call's rows, then one update per row whose key the insert did not return,
    in the call's order, with eq filters only; no record."""
    for value in OFF_WORDS:
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        caplog.clear()
        caplog.set_level(logging.INFO)
        stored, rows = _off_world()
        client = SeenClient(stored, check=False)
        writer = _writer(client)
        walk = types.SimpleNamespace(host=SHOP_A, product_rows={}, variant_rows={}, offer_rows=copy.deepcopy(rows))
        _walker()._write_host(writer, walk)
        want = [(OFFERS, [("upsert", (rows,), UPSERT_KW)])] + \
            [(OFFERS, _update_ops(rows[i])) for i in (1, 2, 3, 6)]
        assert client.requests() == want, (value, "requests")
        assert all(_payload_order_ok(ops) for _table, ops in client.requests()), value
        assert writer.counts["offer_updates"] == 4, value
        assert [r for r in caplog.records if r.name in d09.G2_LOGGERS] == [], (value, "records")


def test_inc_seen_c02_enrich_writer_off_sends_today(monkeypatch, caplog):
    """The same writer as the enrich job calls it (EnrichRun's KbWriter, one row per call)."""
    enrich = _enrich()
    for value in OFF_WORDS:
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        caplog.clear()
        caplog.set_level(logging.INFO)
        stored, rows = _off_world()
        client = SeenClient(stored, check=False)
        run = enrich.EnrichRun(client, None, _t(0), False)
        for row in copy.deepcopy(rows):
            run.writer.offers([row])
        want = []
        for i, row in enumerate(rows):
            want.append((OFFERS, [("upsert", ([row],), UPSERT_KW)]))
            if i in (1, 2, 3, 5, 6):
                want.append((OFFERS, _update_ops(row)))
        assert client.requests() == want, (value, "requests")
        assert all(_payload_order_ok(ops) for _table, ops in client.requests()), value
        assert [r for r in caplog.records if r.name == "kb_seed_common"] == [], (value, "records")


def test_inc_seen_c03_ingest_path_off_sends_today(monkeypatch, caplog):
    """The ingest path as run_job calls it: one insert, then one update per row whose key the insert did not
    return, eq filters only; offer_updates counts the updates sent; no record."""
    ki, kb = _ingest(), _kb()
    for value in OFF_WORDS:
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        caplog.clear()
        caplog.set_level(logging.INFO)
        stored, rows = _off_world()
        client = SeenKbClient({OFFERS: stored}, check=False)
        sent = copy.deepcopy(rows)
        returned = ki._insert_ignore(client, OFFERS, sent, tuple(kb.KB_OFFER_OBSERVATION_KEY))
        counts = {"offer_updates": 0}
        ki._offer_rows_changed(client, kb, sent, returned, counts)
        got = [(o["table"], o["op"], o["payload"], o["kwargs"], o["filters"], o["columns"]) for o in client.ops]
        want = [(OFFERS, "upsert", rows, UPSERT_KW, [], None)]
        for i in (1, 2, 3, 6):
            ops = _update_ops(rows[i])
            want.append((OFFERS, "update", ops[0][1][0], {}, [[n, list(a), k] for n, a, k in ops[1:]], None))
        assert got == want, (value, "requests")
        assert all(list(o["payload"]) == list(SET) for o in client.ops if o["op"] == "update"), value
        assert counts == {"offer_updates": 4}, (value, counts)
        assert [r for r in caplog.records if r.getMessage().startswith(INGEST)] == [], (value, "records")


def test_inc_seen_c04_operator_route_off_sends_today(monkeypatch, caplog):
    """The operator's route (kb_operator.ingest), one row per request: a new key, then a newer, an equal, an
    older time and one earlier than the stored first_seen; every request is compared whole (the table, the
    call, its body, its arguments, its filters, its columns) with today's: the registry read, the products,
    variants and offers inserts (the offer as its full row), one update with eq filters only for each
    re-observation, the gaps close. A key twice in one call cannot happen here."""
    op, d16, ki, kb = _operator(), _d16(), _ingest(), _kb()
    now = DAY + timedelta(days=1)
    canonical = kb.canonical_offer_url(d16._body()["page_url"])
    host = ki._url_host(canonical)
    labels = host.split(".")
    merchant = str(d16._merchant(d16.HOST_A)["host"]).strip().lower()
    pid = d16._pid()
    conc = pid.split("|")[3]
    conc = conc if conc in kb.kb_concentrations() else None
    vid = kb.kb_variant_key(pid, conc, 100)
    product = kb.build_product_row(id=pid, brand=d16.BRAND, name=d16.NAME, identity_confidence="high",
                                   updated_at=now, concentration=conc)
    variant = kb.build_variant_row(id=vid, product_id=pid, updated_at=now, concentration=conc, size_ml=100)
    assert None not in (canonical, product, variant), "the builders refused the reused world"
    by_id = {"on_conflict": "id", "ignore_duplicates": True}
    registry = ("kb_merchants", "select", None, {},
                [["in_", ["host", [".".join(labels[i:]) for i in range(len(labels) - 1)]], {}]],
                "host,status,deny,tos")
    filled = ["price", "size"] + ([] if conc is None else ["concentration"])
    close = ("kb_gaps", "update", {"state": "closed"}, {},
             [["eq", ["product_key", pid], {}], ["in_", ["field", filled], {}],
              ["in_", ["state", ["open", "needs_operator"]], {}]], None)
    for value in OFF_WORDS:
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        monkeypatch.setattr(op, "_now", lambda: now)
        caplog.clear()
        caplog.set_level(logging.INFO)
        client = SeenKbClient({"kb_merchants": [d16._merchant(d16.HOST_A)]}, check=False)
        for step, minutes in enumerate((60, 120, 120, 90, 0)):
            body = op.OperatorIngest(**d16._body(og_image=None, specs={}, captured_at=_t(minutes).isoformat()))
            client.ops.clear()
            op.ingest(client, body, now)
            stamp = _iso(minutes)
            offer = {"variant_id": vid, "merchant_id": merchant, "market": "BH", "amount": "42.500",
                     "observed_currency": "BHD", "evidence_rung": "operator", "size_ml": 100,
                     "list_vs_sale": "unknown", "in_stock": True, "first_seen": stamp, "last_seen": stamp,
                     "captured_at": stamp, "canonical_url": canonical}
            want = [registry, ("kb_products", "upsert", [product], by_id, [], None),
                    ("kb_variants", "upsert", [variant], by_id, [], None),
                    (OFFERS, "upsert", [offer], UPSERT_KW, [], None)]
            if step:
                want.append((OFFERS, "update", {c: offer[c] for c in SET}, {},
                             [["eq", [c, offer[c]], {}] for c in KEY], None))
            want.append(close)
            got = [(o["table"], o["op"], o["payload"], o["kwargs"], o["filters"], o["columns"]) for o in client.ops]
            assert got == want, (value, step, "requests")
            for upd in [o for o in client.ops if o["table"] == OFFERS and o["op"] == "update"]:
                assert list(upd["payload"]) == list(SET), (value, step, "payload order")
        assert not [r for r in caplog.records if "offer_seen" in r.getMessage()], (value, "records")


def test_inc_seen_c05_walker_run_off_words_equal_unset(monkeypatch, caplog):
    """The D09 reader world run whole with the switch absent and at each off word: the events, every executed
    query, the rows and every record of the walker's loggers equal the absent run's."""
    common, fw = d09._mods()
    runs = {}
    for value in (None, "false", " 0 ", "OFF", "dry"):
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        caplog.clear()
        caplog.set_level(logging.INFO)
        page = d09._shop_page([d09._shop_product(0), d09._shop_product(1)])
        routes = {"https://" + d09.SHOP + "/products.json": page}

        def returned(q, rows):
            return [] if q.table == OFFERS else rows
        rig = d09.Rig(monkeypatch, common, merchants=[d09._merchant(d09.SHOP)], routes=routes, returned=returned)
        assert d09._run(fw, "apply", monkeypatch) == 0
        seq = [(q.table, q.kind()) for q in rig.client.executed if q.table != "kb_merchants"]
        n = len(rig.client.rows(OFFERS))
        assert n == 2, (value, n)
        assert seq == [("kb_products", "upsert"), ("kb_variants", "upsert"), (OFFERS, "upsert")] + \
            [(OFFERS, "update")] * n, (value, "sequence")
        for q in rig.client.executed:
            if q.kind() == "update":
                assert [name for name, _a, _k in q.ops] == ["update"] + ["eq"] * 6, (value, "filters")
        runs[value] = (list(rig.events), [(q.table, list(q.ops)) for q in rig.client.executed],
                       rig.client.rows(OFFERS),
                       [(r.name, r.levelno, r.getMessage()) for r in caplog.records if r.name in d09.G2_LOGGERS])
    for value, got in runs.items():
        assert got == runs[None], (value, "differs from the absent switch")


def test_inc_seen_c06_ingest_job_off_words_equal_unset(monkeypatch, caplog):
    """s17's S13 world (a second job re-observes one offer) under each off word: the requests equal the
    absent run's, one update with eq filters only, no counts record."""
    runs = {}
    for value in (None, "false", " 0 ", "OFF", "dry"):
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        caplog.set_level(logging.INFO)
        client = SeenKbClient()
        _ingest_job(monkeypatch, client)
        client.ops.clear()
        caplog.clear()
        _ingest_job(monkeypatch, client)
        ups = [o for o in client.ops if o["table"] == OFFERS and o["op"] == "update"]
        assert len(ups) == 1 and [f[0] for f in ups[0]["filters"]] == ["eq"] * 6, (value, "update")
        assert not [r for r in caplog.records if "offer_seen" in r.getMessage()], (value, "records")
        runs[value] = _entries(client)
    for value, got in runs.items():
        assert got == runs[None], (value, "differs from the absent switch")


def test_inc_seen_c07_operator_ingest_off_words_equal_unset(monkeypatch, caplog):
    """kb_operator.ingest with the switch absent and at each off word: a new post then an older one; the
    requests and the records equal the absent run's; one update with eq filters only."""
    op, d16 = _operator(), _d16()
    now = DAY + timedelta(days=1)
    runs = {}
    for value in (None, "false", " 0 ", "OFF", "dry"):
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        monkeypatch.setattr(op, "_now", lambda: now)
        caplog.clear()
        caplog.set_level(logging.INFO)
        client = SeenKbClient({"kb_merchants": [d16._merchant(d16.HOST_A)]}, check=False)
        for minutes in (120, 60):
            body = op.OperatorIngest(**d16._body(captured_at=_t(minutes).isoformat()))
            op.ingest(client, body, now)
        ups = [o for o in client.ops if o["table"] == OFFERS and o["op"] == "update"]
        assert len(ups) == 1 and [f[0] for f in ups[0]["filters"]] == ["eq"] * 6, (value, "update")
        runs[value] = (_entries(client), [(r.name, r.levelno, r.getMessage()) for r in caplog.records])
    for value, got in runs.items():
        assert got == runs[None], (value, "differs from the absent switch")


def test_inc_seen_c08_store_client_update_returns_rows():
    """The installed store client's update carries the touched rows back by default (returning =
    representation); the repository pins its version in requirements.txt. A later version that changes the
    default fails here, and says so."""
    postgrest = importlib.import_module("postgrest")
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    pin = re.search(r"(?m)^postgrest==([0-9][0-9A-Za-z.]*)\s*$", text)
    assert pin is not None, "requirements.txt pins no postgrest version"
    param = inspect.signature(postgrest.SyncRequestBuilder.update).parameters.get("returning")
    assert param is not None, "the store client's update has no returning argument (pinned %s)" % pin.group(1)
    default = getattr(param.default, "value", param.default)
    assert default == "representation", (
        "the store client's update no longer returns the touched rows by default: %s (pinned %s, installed %s)"
        % (default, pin.group(1), getattr(postgrest, "__version__", "unknown")))


def test_inc_seen_c09_polite_fetcher_source_unmoved(monkeypatch):
    """No line of the polite fetcher moved: its class source, CR LF folded to LF, has today's digest."""
    _clean(monkeypatch)
    text = inspect.getsource(_common().PoliteFetcher).replace("\r\n", "\n")
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == FETCHER_SHA, "the polite fetcher's source moved"


def test_inc_seen_c10_enrich_harvest_off_keeps_run_start(monkeypatch):
    """With the switch absent, at each off word and at the count-only mode the offer the enrich job's harvest
    writes carries the run's start, as today."""
    for value in OFF_WORDS + ("true",):
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        assert _harvest_last_seen(monkeypatch) == _iso(0), (value, "the enrich offer left the run's start")


def test_inc_seen_c11_gaps_update_unguarded_under_apply(monkeypatch):
    """The gaps table's update stays out of this change: one re-observed gap row sends the same requests with
    the switch absent and under apply, an update of last_seen with eq filters only."""
    kb = _kb()
    pid = s19._pid("A")
    stored = kb.build_gap_row(product_key=pid, field="price", first_seen=_t(-1440))
    row = kb.build_gap_row(product_key=pid, field="price", first_seen=_t(30))
    assert stored is not None and row is not None, "the gap builder refused the invented rows"
    sent = {}
    for value in (None, "apply"):
        _clean(monkeypatch)
        _mode(monkeypatch, value)
        client = SeenClient()
        client.store.tables["kb_gaps"] = [dict(stored)]
        assert _writer(client).gaps([dict(row)]) == 1, (value, "gap updates")
        sent[value] = client.requests()
        ups = [ops for table, ops in sent[value] if table == "kb_gaps" and ops[0][0] == "update"]
        assert len(ups) == 1 and [name for name, _a, _k in ups[0]] == ["update", "eq", "eq"], (value, "filters")
    assert sent["apply"] == sent[None], "the gaps requests moved under apply"


def test_inc_seen_c12_writer_dry_counts_as_today(monkeypatch):
    """At the count-only mode the writer's own counts are today's, on a call that goes through and on one that
    raises: the update count is added only after the loop, and no key is added."""
    worlds = (([_stored(0, -1440, 120), _stored(2, -1440, 120)], [_offer(0, 0), _offer(2, 0)], None,
               {"kb_offers_sent": 2, "offer_updates": 2}),
              ([_stored(0, -1440, -1440), _stored(1, 60, 60), _stored(2, -1440, 120)],
               [_offer(i, 0) for i in range(4)], "RuntimeError", {"kb_offers_sent": 4}))
    for stored, rows, want_raise, want in worlds:
        for value in (None, "true"):
            _clean(monkeypatch)
            _mode(monkeypatch, value)
            writer = _writer(SeenClient(stored))
            raised = _call(lambda w=writer, r=rows: w.offers(copy.deepcopy(r)))
            assert raised == want_raise, (value, raised)
            assert dict(writer.counts) == want, (value, dict(writer.counts))


CODE_FILES = ("scripts/kb_seed_common.py", "scripts/cron_kb_enrich.py", "app/services/kb_ingest.py")
_ENV_CALLS = ("setdefault", "pop", "update", "clear", "popitem", "__setitem__", "__delitem__")


def _env_writes(path):
    """The lines of ``path`` that write the process environment: an assignment into or a deletion from the
    environment mapping, or a call that sets or removes a variable."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, (ast.Assign, ast.Delete)):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        for target in targets:
            for part in ast.walk(target):
                if isinstance(part, (ast.Subscript, ast.Attribute)) and "environ" in ast.unparse(part):
                    found.append(node.lineno)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            func = node.func
            if func.attr in ("putenv", "unsetenv") or (
                    func.attr in _ENV_CALLS and "environ" in ast.unparse(func.value)):
                found.append(node.lineno)
    return sorted(set(found))


def test_inc_seen_c13_code_files_never_write_environment():
    """None of the three code files of this change writes the process environment: no assignment into the
    environment mapping, no call that sets or removes a variable."""
    for path in CODE_FILES:
        assert _env_writes(path) == [], (path, "writes the environment")
