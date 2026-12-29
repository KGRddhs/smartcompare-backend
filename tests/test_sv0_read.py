"""SV0 STORED PRICE: the read rows (spec SV0 section 4, file "read").

The harness is the one of tests/test_sv0_match.py, copied here so each file stands
alone. Each row's body is a module-level ``rule_<row>(mp, caplog, mod)`` helper. No row
opens a socket or reads a database: the client is the in-memory fake. R28 measures the
bound with the wall clock of the test itself (the module's clock seams stay fixed).

Rule P: invented houses, names and hosts. Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import ast
import asyncio
import copy
import importlib
import importlib.util
import json
import logging
import re
import threading
import time
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MOD = "app.services.stored_price_fallback"
MOD_PATH = ROOT / "app" / "services" / "stored_price_fallback.py"
SWITCH = "ENABLE_SV0_STORED_PRICE"
CLEARED_ENV = (
    SWITCH, "ENABLE_KB_FIRST_SERVE", "ENABLE_EXACT_PRICE_GATE", "ENABLE_NORMALIZE_WORDS_EMPTY_FIX",
    "ENABLE_DATA_GUARDS_V2", "ENABLE_REGION_CURRENCY_GUARD", "ENABLE_PRESCORING_SHOWABLE_GUARD",
    "ENABLE_SHOWABLE_NAME_IDENTITY", "ENABLE_VARIANT_DESCRIPTOR_AXES", "ENABLE_LISTING_MATCH_GUARD",
    "ENABLE_LISTING_MATCH_PLAIN_LINES", "ENABLE_MATCH_FOLD", "ENABLE_MATCH_BASE_GUARDS",
    "ENABLE_MATCH_TWIN_GUARDS", "ENABLE_FRAGRANCE_GLASS_EXEMPTION", "ENABLE_BUDGET_FRAGRANCE_FLOOR",
    "ENABLE_SYNC_DB_OFFLOAD",
)
NOW = datetime(2026, 12, 12, 6, 0, 0, tzinfo=timezone.utc)
MONO = 1000.0
LINE = re.compile(r"^\[SV0\] slots=(\d+) served=(\d+) r0=(\S+) r1=(\S+) ms=(\d+)$")

HOST_A = "shop-a.example"
HOST_B = "shop-b.example"
HOST_C = "shop-c.test"
BRAND_A = "Testhouse Alpha"
F_ID = "fragrances|alpha+testhouse|ember-nine|EDP"
F_NAME = "Testhouse Alpha Ember Nine Eau de Parfum 100ml"
F_URL = "https://" + HOST_A + "/products/testhouse-alpha-ember-nine-edp-100ml"
ASK_A = "Testhouse Alpha Ember Nine EDP 100ml"
OTHER = "Testhouse Beta Quiet Harbour EDP 100ml"
KNOWN = "Testhouse Known"
EMBER9_KNOWN = "Testhouse Known Ember Nine EDP 100ml"
KNOWN_ID = "fragrances|known+testhouse|ember-nine|EDP"
KNOWN_URL = "https://" + HOST_A + "/products/testhouse-known-ember-nine-edp-100ml"


# ---------------------------------------------------------------------------
# module access
# ---------------------------------------------------------------------------

def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod():
    assert _present(MOD), "app/services/stored_price_fallback.py does not exist (SV0 not implemented)"
    return importlib.import_module(MOD)


def _source(mod):
    """The module's source text (a mutant handed in by the mutants harness carries its own)."""
    text = getattr(mod, "__sv0_mutant_source__", None)
    return text if isinstance(text, str) else MOD_PATH.read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_s81_s18_kb_first_serve.py)

    for name in CLEARED_ENV:
        monkeypatch.delenv(name, raising=False)
    yield


# ---------------------------------------------------------------------------
# the store and the fake service-role client
# ---------------------------------------------------------------------------

def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _z(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value):
    try:
        out = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return out if out.tzinfo else out.replace(tzinfo=timezone.utc)


class Store:
    """The in-memory store the fake client answers from (invented rows only)."""

    def __init__(self):
        self.products, self.variants, self.offers, self.merchants = [], [], [], []
        self._n = 0

    def product(self, pid, brand, name, *, conc="EDP", audience=None):
        self.products.append({"id": pid, "brand": brand, "name": name, "concentration": conc,
                              "audience": audience})
        return pid

    def variant(self, pid, *, size=100, conc="EDP", vid=None):
        vid = vid or "%s|%s" % (pid, size if size is not None else "x")
        self.variants.append({"id": vid, "product_id": pid, "concentration": conc, "size_ml": size})
        return vid

    def shop(self, host, *, status="live", deny=False, tos=None, country="BH", currency_hint="BHD"):
        self.merchants = [m for m in self.merchants if m["host"] != host]
        self.merchants.append({"host": host, "country": country, "currency_hint": currency_hint,
                               "status": status, "deny": deny,
                               "tos": {"verdict": "allowed"} if tos is None else tos})

    def offer(self, vid, host, url, *, amount=25.0, seen=None, days=2.0, rung="platform_api",
              in_stock=True, market="BH", currency="BHD", lvs="unknown", now=NOW):
        self._n += 1
        seen = seen if seen is not None else _iso(now - timedelta(days=days))
        row = {"id": "00000000-0000-4000-8000-%012d" % self._n, "variant_id": vid, "merchant_id": host,
               "market": market, "amount": amount, "observed_currency": currency, "evidence_rung": rung,
               "size_ml": None, "list_vs_sale": lvs, "in_stock": in_stock, "first_seen": seen,
               "last_seen": seen, "captured_at": seen, "canonical_url": url}
        self.offers.append(row)
        if not any(m["host"] == host for m in self.merchants):
            self.shop(host)
        return row

    def item(self, brand, name, *, pid, url, host=HOST_A, conc="EDP", size=100, audience=None,
             vconc="same", **offer_kw):
        self.product(pid, brand, name, conc=conc, audience=audience)
        vid = self.variant(pid, size=size, conc=conc if vconc == "same" else vconc)
        self.offer(vid, host, url, **offer_kw)
        return vid


class _Query:
    def __init__(self, client, table):
        self.client, self.table = client, table
        self.rec = {"table": table, "select": None, "filters": [], "order": None, "limit": None}

    def _f(self, *item):
        self.rec["filters"].append(list(item))
        return self

    def select(self, columns, *a, **k):
        self.rec["select"] = columns
        return self

    def ilike(self, column, pattern):
        return self._f("ilike", column, pattern)

    def in_(self, column, values):
        return self._f("in_", column, list(values))

    def gte(self, column, value):
        return self._f("gte", column, value)

    def eq(self, column, value):
        return self._f("eq", column, value)

    def order(self, column, desc=False, **k):
        self.rec["order"] = [column, bool(desc)]
        return self

    def limit(self, n):
        self.rec["limit"] = n
        return self

    def execute(self):
        c = self.client
        c.queries.append(copy.deepcopy(self.rec))
        nth = sum(1 for q in c.queries if q["table"] == self.table)
        key = (self.table, nth)
        if key in c.raising:
            raise c.raising[key]
        if key in c.data_override:
            return types.SimpleNamespace(data=copy.deepcopy(c.data_override[key]))
        rows = {"kb_products": c.store.products, "kb_variants": c.store.variants,
                "kb_offers": c.store.offers, "kb_merchants": c.store.merchants}[self.table]
        out = [dict(r) for r in rows]
        for op, column, value in self.rec["filters"]:
            if op == "ilike":
                needle = value.strip("%").lower()
                out = [r for r in out if needle in str(r.get(column) or "").lower()]
            elif op == "in_":
                out = [r for r in out if r.get(column) in value]
            elif op == "eq":
                out = [r for r in out if r.get(column) == value]
            elif op == "gte":
                floor = _parse(value)
                out = [r for r in out if _parse(r.get(column)) is not None and _parse(r.get(column)) >= floor]
        if self.rec["order"]:
            column, desc = self.rec["order"]
            out.sort(key=lambda r: _parse(r.get(column)) or datetime.min.replace(tzinfo=timezone.utc),
                     reverse=desc)
        if self.rec["limit"] is not None:
            out = out[: self.rec["limit"]]
        if self.table == "kb_offers" and self.rec["select"] == "last_seen":
            out = [{"last_seen": r["last_seen"]} for r in out]
        return types.SimpleNamespace(data=out)


class FakeClient:
    """The service-role client recorder (precedent tests/test_s81_s18_kb_first_serve.py)."""

    def __init__(self, store, *, raising=None, data_override=None):
        self.store = store
        self.raising = dict(raising or {})
        self.data_override = dict(data_override or {})
        self.queries = []
        self.tables = []
        self.rpcs = []

    def table(self, name):
        self.tables.append(name)
        return _Query(self, name)

    def rpc(self, *a, **k):
        self.rpcs.append(a[:1])
        raise AssertionError("SV0 never calls an rpc")


# ---------------------------------------------------------------------------
# products, product data and the run
# ---------------------------------------------------------------------------

def _prod(name, *, brand="", variant=None, search_query=None, explicit=True):
    out = {"brand": brand, "name": name, "variant": variant, "category": "fragrances",
           "search_query": search_query if search_query is not None else name}
    if explicit:
        out["_explicit"] = True
    return out


def _vision(name=OTHER):
    return {"brand": "", "name": name, "variant": None, "category": "fragrances", "search_query": name,
            "_vision": True}


def _pd(full_name, price=None, **extra):
    out = {"brand": "", "name": full_name, "full_name": full_name, "variant": None,
           "category": "fragrances", "price": price, "best_price": None, "currency": "BHD", "retailer": None}
    out.update(extra)
    return out


class Outcome:
    def __init__(self, pd, client, lines, warnings, errors):
        self.pd, self.client, self.lines, self.warnings, self.errors = pd, client, lines, warnings, errors

    def reasons(self):
        assert len(self.lines) == 1, "expected ONE [SV0] INFO line, got %r" % (self.lines,)
        m = LINE.match(self.lines[0])
        assert m, self.lines[0]
        return m.group(3), m.group(4)

    @property
    def r0(self):
        return self.reasons()[0]

    @property
    def r1(self):
        return self.reasons()[1]


def _run(mp, caplog, mod, store, *, pd=None, products=None, query=None, explicit_pair="default",
         region="bahrain", category="fragrances", deadline=None, now=NOW, mono=MONO, switch="true",
         extra=(), place=(), client=None):
    """Drive fill_missing_prices once. Defaults: slot 0 asks ASK_A as an explicit pair
    half, slot 1 is a camera product (never eligible: reason 'vision')."""
    if switch is None:
        mp.delenv(SWITCH, raising=False)
    else:
        mp.setenv(SWITCH, switch)
    mp.setattr(mod, "SV0_EXTRA_HOUSES", tuple(extra))
    mp.setattr(mod, "SV0_PLACE_WORDS", frozenset(set(mod.SV0_PLACE_WORDS) | set(place)))
    client = client if client is not None else FakeClient(store)
    mp.setattr(mod, "_admin_client", lambda: client)
    mp.setattr(mod, "_now", lambda: now)
    mp.setattr(mod, "_monotonic", lambda: mono)
    if pd is None:
        pd = [_pd(ASK_A), _pd(OTHER)]
    if products is None:
        products = [_prod(ASK_A), _vision()]
    if explicit_pair == "default":
        explicit_pair = (ASK_A, OTHER)
    if query is None:
        query = "%s vs %s" % (pd[0]["full_name"], pd[1]["full_name"])
    caplog.set_level(logging.INFO)
    caplog.clear()
    asyncio.run(mod.fill_missing_prices(pd, products, query=query, explicit_pair=explicit_pair,
                                        region=region, category=category, deadline=deadline))
    msgs = [(r.levelno, r.getMessage()) for r in caplog.records]
    lines = [m for lv, m in msgs if m.startswith("[SV0]") and lv == logging.INFO]
    warnings = [m for lv, m in msgs if m.startswith("[SV0]") and lv == logging.WARNING]
    errors = [m for lv, m in msgs if lv >= logging.ERROR]
    return Outcome(pd, client, lines, warnings, errors)


def _store_f(store=None, **kw):
    store = store if store is not None else Store()
    kw.setdefault("pid", F_ID)
    kw.setdefault("url", F_URL)
    store.item(kw.pop("brand", BRAND_A), kw.pop("name", F_NAME), **kw)
    return store


def _price_f(amount=25.0, host=HOST_A, url=F_URL, title=F_NAME, days=2.0, now=NOW, size="100ml"):
    return {"amount": amount, "currency": "BHD", "retailer": host, "url": url,
            "source_method": "page_scrape", "estimated": False, "title": title, "size": size,
            "in_stock": True, "as_of": _z(now - timedelta(days=days)), "_cached": True, "_cache_source": "kb"}


def _snap(obj):
    return json.dumps(obj, sort_keys=True, default=str)


def _served(out, i, price):
    assert out.reasons()[i] == "served", out.lines
    assert out.pd[i]["price"] == price, out.pd[i]["price"]
    assert out.pd[i]["best_price"] == price["amount"]
    assert out.pd[i]["currency"] == "BHD" and out.pd[i]["retailer"] == price["retailer"]


def _untouched(out, i, before):
    assert _snap(out.pd[i]) == before, (out.pd[i], out.lines)


def _known_item(store, name=EMBER9_KNOWN, *, pid=KNOWN_ID, url=KNOWN_URL, brand=KNOWN, **kw):
    return store.item(brand, name, pid=pid, url=url, **kw)


def _no_house(name, *, other=OTHER):
    """Slot 0 asks ``name`` (an explicit half with no house); slot 1 is a camera product."""
    return {"pd": [_pd(name), _pd(other)], "products": [_prod(name), _vision(other)],
            "explicit_pair": (name, other)}


def _showable(name, price):
    from app.services import price_service as ps
    return ps.is_price_showable(name, copy.deepcopy(price), "fragrances", enforce_correctness=True)


# ---------------------------------------------------------------------------
# the rule helpers (one per row; the mutants harness hands each a mutated module)
# ---------------------------------------------------------------------------

def _shown_converted():
    return {"amount": 30.0, "currency": "BHD", "source_method": "converted_usd",
            "url": "https://" + HOST_B + "/products/testhouse-alpha-ember-nine-edp-100ml",
            "title": F_NAME, "retailer": HOST_B, "in_stock": True}


def rule_r27(mp, caplog, mod):
    for key in (("kb_products", 1), ("kb_offers", 1)):
        pd = [_pd(ASK_A), _pd(OTHER)]
        before = _snap(pd)
        client = FakeClient(_store_f(), raising={key: RuntimeError("sv0 probe")})
        out = _run(mp, caplog, mod, _store_f(), pd=pd, client=client)
        assert _snap(out.pd) == before, key
        assert out.warnings == ["[SV0] read failed: RuntimeError"], (key, out.warnings)
        assert out.errors == [], out.errors
        assert "sv0 probe" not in " ".join(out.lines + out.warnings)


def rule_r28(mp, caplog, mod):
    release = threading.Event()

    def _slow(client, plan):
        release.wait(6.0)
        return {}
    mp.setattr(mod, "_read_store", _slow)
    mp.setenv(SWITCH, "true")
    mp.setattr(mod, "SV0_EXTRA_HOUSES", ())
    client = FakeClient(_store_f())
    mp.setattr(mod, "_admin_client", lambda: client)
    mp.setattr(mod, "_now", lambda: NOW)
    mp.setattr(mod, "_monotonic", lambda: MONO)
    pd = [_pd(ASK_A), _pd(OTHER)]
    before = _snap(pd)
    caplog.set_level(logging.INFO)
    caplog.clear()

    async def _go():
        started = time.monotonic()
        try:
            await mod.fill_missing_prices(pd, [_prod(ASK_A), _vision()], query=ASK_A + " vs " + OTHER,
                                          explicit_pair=(ASK_A, OTHER), region="bahrain", category="fragrances",
                                          deadline=None)
            return time.monotonic() - started
        finally:
            release.set()
    elapsed = asyncio.run(_go())
    # The bound is the module's number. The clock shows that the step does not wait for the read
    # (6 s), with 3 s of room: this rule runs in several files, also on slow machines.
    assert mod.SV0_TIMEOUT_SECONDS == 1.5
    assert elapsed < 1.5 + 3.0, elapsed
    assert _snap(pd) == before
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("[SV0]") and r.levelno == logging.INFO]
    assert len(lines) == 1 and LINE.match(lines[0]).group(3) == "timeout", lines


def rule_r29(mp, caplog, mod):
    store = _store_f()
    for k in range(51):
        store.product("fragrances|alpha+testhouse|ember-nine-%02d|EDP" % k, BRAND_A,
                      "Testhouse Alpha Ember Nine Line %02d EDP 100ml" % k)
    out = _run(mp, caplog, mod, store)
    assert out.r0 == "too_many" and out.pd[0]["price"] is None, out.lines
    store = _store_f()
    offer = dict(store.offers[0])
    client = FakeClient(store, data_override={("kb_offers", 1): [dict(offer) for _ in range(501)]})
    out = _run(mp, caplog, mod, store, client=client)
    assert out.r0 == "too_many" and out.pd[0]["price"] is None, out.lines


def rule_r30(mp, caplog, mod):
    calls = []
    client = FakeClient(_store_f())

    def _client():
        calls.append("admin")
        return client
    mp.setattr(mod, "_INFLIGHT", {"n": 2})
    out = _run(mp, caplog, mod, _store_f(), client=client)
    assert out.r0 == "busy" and out.pd[0]["price"] is None, out.lines
    assert client.tables == []
    mp.setattr(mod, "_admin_client", _client)
    mp.setenv(SWITCH, "true")
    pd = [_pd(ASK_A), _pd(OTHER)]
    asyncio.run(mod.fill_missing_prices(pd, [_prod(ASK_A), _vision()], query="q", explicit_pair=(ASK_A, OTHER),
                                        region="bahrain", category="fragrances", deadline=None))
    assert calls == [] and pd[0]["price"] is None


def rule_r31a(mp, caplog, mod):
    out = _run(mp, caplog, mod, _store_f(), deadline=MONO + 1.4)
    assert out.r0 == "no_time" and out.client.tables == [] and out.pd[0]["price"] is None, out.lines


def rule_r31b(mp, caplog, mod):
    out = _run(mp, caplog, mod, _store_f(), deadline=MONO + 1.6)
    assert out.client.tables, "the read runs"
    _served(out, 0, _price_f())


def rule_r31c(mp, caplog, mod):
    # the recorded stream deadline (MONO + 30) lies in the past for the module's clock;
    # the stream with the full deadline off passes deadline=None, so the read runs
    out = _run(mp, caplog, mod, _store_f(), deadline=None, mono=MONO + 30.0 + 60.0)
    assert out.client.tables, "the read runs"
    _served(out, 0, _price_f())


R32_OFFER_COLUMNS = ("id,variant_id,merchant_id,market,amount,observed_currency,evidence_rung,size_ml,"
                     "list_vs_sale,in_stock,first_seen,last_seen,captured_at,canonical_url")


def rule_r32(mp, caplog, mod):
    out = _run(mp, caplog, mod, _store_f())
    _served(out, 0, _price_f())
    pcols = "id,brand,name,concentration,audience"
    toks = ["alpha", "ember", "nine", "testhouse"]
    want = [
        {"table": "kb_products", "select": pcols, "filters": [["ilike", "name", "%" + t + "%"] for t in toks],
         "order": None, "limit": 51},
        {"table": "kb_products", "select": pcols, "filters": [["ilike", "id", "%" + t + "%"] for t in toks],
         "order": None, "limit": 51},
        {"table": "kb_variants", "select": "id,product_id,concentration,size_ml",
         "filters": [["in_", "product_id", [F_ID]]], "order": None, "limit": 200},
        {"table": "kb_offers", "select": R32_OFFER_COLUMNS,
         "filters": [["in_", "variant_id", [F_ID + "|100"]], ["gte", "last_seen", _z(NOW - timedelta(days=30))]],
         "order": None, "limit": 501},
        {"table": "kb_merchants", "select": "host,country,currency_hint,status,deny,tos",
         "filters": [["in_", "host", [HOST_A]]], "order": None, "limit": 100},
        {"table": "kb_offers", "select": "last_seen", "filters": [["eq", "merchant_id", HOST_A]],
         "order": ["last_seen", True], "limit": 1},
    ]
    assert out.client.queries == want, json.dumps(out.client.queries, indent=1)
    assert out.client.rpcs == []
    shown = _shown_converted()
    pd = [_pd(ASK_A, price=copy.deepcopy(shown)), _pd(OTHER)]
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    assert out.client.tables == [] and out.lines == []


def rule_r56(mp, caplog, mod):
    src = _source(mod)
    banned = {"httpx", "requests", "aiohttp", "curl_cffi", "urllib.request", "socket"}
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            names = {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names = {node.module or ""} | {"%s.%s" % (node.module or "", a.name) for a in node.names}
        else:
            continue
        hit = {n for n in names for b in banned if n == b or n.startswith(b + ".")}
        assert not hit, hit
    assert "robots_registry" not in src and "request_context" not in src
    import socket

    real_connect = socket.socket.connect

    def _boom(self, address, *a, **k):
        host = address[0] if isinstance(address, tuple) and address else address
        if host not in ("127.0.0.1", "::1", "localhost"):  # the event loop's own self-pipe is loopback
            raise AssertionError("SV0 opened a socket")
        return real_connect(self, address, *a, **k)
    mp.setattr(socket.socket, "connect", _boom)
    out = _run(mp, caplog, mod, _store_f())
    _served(out, 0, _price_f())


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_r27_fault_leaves_today_byte_for_byte(monkeypatch, caplog):
    """R27: the client raises on Q1; on Q4: product_data byte-equal; one WARNING
    "[SV0] read failed: RuntimeError"; no ERROR."""
    rule_r27(monkeypatch, caplog, _mod())


def test_r28_one_bound_on_the_read(monkeypatch, caplog):
    """R28: _read_store blocks 6 s: returns within 1.5 + 3 s; byte-equal; timeout. The
    row measures the bound with the test's own wall clock (the spec's bound is wall time);
    the module's clock seams stay fixed."""
    rule_r28(monkeypatch, caplog, _mod())


def test_r29_overflow(monkeypatch, caplog):
    """R29: Q1 returns 51 rows; Q4 returns 501: too_many x2."""
    rule_r29(monkeypatch, caplog, _mod())


def test_r30_two_reads_in_flight(monkeypatch, caplog):
    """R30: two reads in flight, a third compare: no client call; busy."""
    rule_r30(monkeypatch, caplog, _mod())


def test_r31a_short_residual(monkeypatch, caplog):
    """R31a: deadline set, residual 1.4 s: no client call; no_time."""
    rule_r31a(monkeypatch, caplog, _mod())


def test_r31b_enough_residual(monkeypatch, caplog):
    """R31b: deadline set, residual 1.6 s: the read runs."""
    rule_r31b(monkeypatch, caplog, _mod())


def test_r31c_no_deadline(monkeypatch, caplog):
    """R31c: deadline None, monotonic past the recorded stream deadline: the read runs."""
    rule_r31c(monkeypatch, caplog, _mod())


def test_r32_the_queries(monkeypatch, caplog):
    """R32: A against F: Q1 to Q6 in order, one ilike per filter token, the named columns,
    filters and limits; no rpc; no call with no eligible slot."""
    rule_r32(monkeypatch, caplog, _mod())


def test_r56_no_network(monkeypatch, caplog):
    """R56: no HTTP client or socket import; no robots_registry / request_context text; a run
    with socket.socket.connect patched to raise completes."""
    rule_r56(monkeypatch, caplog, _mod())


C01M_SPELLINGS = (None, "", "false", "0", "off", "no", "garbage", " TRUE1 ")


def control_c01m(mp, caplog, mod):
    """The module half of C01: with the switch off the entry returns before any other work."""
    src = _source(mod)
    fn = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "fill_missing_prices"]
    assert len(fn) == 1
    first = fn[0].body[0]
    assert isinstance(first, ast.If) and isinstance(first.test, ast.UnaryOp) and isinstance(first.test.op, ast.Not)
    call = first.test.operand
    assert isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_switch_on", ast.dump(first.test)
    assert len(first.body) == 1 and isinstance(first.body[0], ast.Return) and first.body[0].value is None
    for value in C01M_SPELLINGS:
        fired = []

        def _boom(*a, _name="seam", **k):
            fired.append(_name)
            raise AssertionError("SV0 OFF: " + _name)
        if value is None:
            mp.delenv(SWITCH, raising=False)
        else:
            mp.setenv(SWITCH, value)
        for name in ("_now", "_monotonic", "_admin_client", "_read_store", "_ps", "_dh", "_eligibility", "_fill"):
            mp.setattr(mod, name, lambda *a, _n=name, **k: _boom(_name=_n), raising=False)
        pd = [_pd(ASK_A), _pd(OTHER)]
        before = _snap(pd)
        caplog.set_level(logging.DEBUG)
        caplog.clear()
        asyncio.run(mod.fill_missing_prices(pd, [_prod(ASK_A), _vision()], query=ASK_A + " vs " + OTHER,
                                            explicit_pair=(ASK_A, OTHER), region="bahrain",
                                            category="fragrances", deadline=None))
        assert fired == [], (value, fired)
        mine = [r for r in caplog.records if r.name == mod.__name__ or r.getMessage().startswith("[SV0]")]
        assert _snap(pd) == before and mine == [], value


def test_c01m_switch_off_does_no_work(monkeypatch, caplog):
    """C01 (module half; RED while the module is absent): unset, "", "false", "0", "off",
    "no", "garbage" and an unknown word: the switch is the first statement; no clock, no
    client, no read, no log, product_data byte-equal."""
    control_c01m(monkeypatch, caplog, _mod())
