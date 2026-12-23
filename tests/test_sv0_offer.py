"""SV0 STORED PRICE: the offer rows (spec SV0 section 4, file "offer").

The harness (module access through ``_mod()`` inside each row, the in-memory store, the
fake service-role client, the run and the outcome) is the one of tests/test_sv0_match.py,
copied here so each file stands alone. Each row's body is a module-level
``rule_<row>(mp, caplog, mod)`` helper (the mutants harness hands it a mutated module).

Rule P: invented houses, names and the place word "testland"; made-up hosts under
.example and .test. Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import asyncio
import copy
import importlib
import importlib.util
import json
import logging
import re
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
    "ENABLE_SYNC_DB_OFFLOAD", "ENABLE_SV0_READ_TIME",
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


def _offer_case(mp, caplog, mod, *, now=NOW, shop=None, **offer_kw):
    """F with one offer of shop-a built from ``offer_kw``; ``shop`` overrides the shop row."""
    store = Store()
    store.product(F_ID, BRAND_A, F_NAME)
    vid = store.variant(F_ID)
    store.offer(vid, HOST_A, F_URL, now=now, **offer_kw)
    if shop is not None:
        store.shop(HOST_A, **shop)
    return _run(mp, caplog, mod, store, now=now)


def _shops_case(mp, caplog, mod, offers, *, now=NOW):
    """F with one offer per (host, amount, days[, extra]) entry."""
    store = Store()
    store.product(F_ID, BRAND_A, F_NAME)
    vid = store.variant(F_ID)
    for entry in offers:
        host, amount, days = entry[:3]
        extra = entry[3] if len(entry) > 3 else {}
        url = extra.pop("url", "https://" + host + "/products/testhouse-alpha-ember-nine-edp-100ml")
        store.offer(vid, host, url, amount=amount, days=days, now=now, **extra)
    return _run(mp, caplog, mod, store, now=now), store


def _url(host, slug="testhouse-alpha-ember-nine-edp-100ml"):
    return "https://" + host + "/products/" + slug


def rule_r16(mp, caplog, mod):
    for kw in ({"market": "AE"}, {"market": "AE", "currency": "AED"}, {"market": "BH", "currency": "AED"}):
        out = _offer_case(mp, caplog, mod, **kw)
        assert out.r0 == "market" and out.pd[0]["price"] is None, (kw, out.lines)
    out = _offer_case(mp, caplog, mod, shop={"country": "QA"})
    assert out.r0 == "market" and out.pd[0]["price"] is None, out.lines


def rule_r17(mp, caplog, mod):
    for stock in (None, False):
        out = _offer_case(mp, caplog, mod, in_stock=stock)
        assert out.r0 == "stock" and out.pd[0]["price"] is None, (stock, out.lines)


R18_NOW = datetime(2026, 12, 20, 6, 0, 0, tzinfo=timezone.utc)


def rule_r18(mp, caplog, mod):
    cases = ((timedelta(days=-7, seconds=-1), "age"), (timedelta(days=-7, seconds=60), "served"),
             (timedelta(seconds=301), "future"), (timedelta(seconds=300), "served"))
    for delta, why in cases:
        seen = R18_NOW + delta
        out = _offer_case(mp, caplog, mod, now=R18_NOW, seen=_iso(seen))
        assert out.r0 == why, (delta, out.lines)
        if why == "served":
            assert out.pd[0]["price"]["as_of"] == _z(seen)
        else:
            assert out.pd[0]["price"] is None


def rule_r19(mp, caplog, mod):
    for shop, why in (({"status": "candidate"}, "shop_status"), ({"status": "blocked"}, "shop_status"),
                      ({"deny": True}, "shop_status"), ({"tos": {}}, "shop_terms"),
                      ({"tos": {"verdict": "pending"}}, "shop_terms"), ({"tos": "allowed"}, "shop_terms")):
        out = _offer_case(mp, caplog, mod, shop=shop)
        assert out.r0 == why and out.pd[0]["price"] is None, (shop, out.lines)


def rule_r20(mp, caplog, mod):
    for kw, shop in (({"rung": "own_token"}, None), ({"rung": "operator"}, None),
                     ({"rung": "expected_missing"}, {"currency_hint": None})):
        out = _offer_case(mp, caplog, mod, shop=shop, **kw)
        assert out.r0 == "rung" and out.pd[0]["price"] is None, (kw, out.lines)
    out = _offer_case(mp, caplog, mod, rung="expected_missing")
    assert out.r0 == "served", out.lines


def rule_r21(mp, caplog, mod):
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 10.0, 2.0), (HOST_B, 25.0, 2.0)])
    assert out.r0 == "far_price" and out.pd[0]["price"] is None, out.lines
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 20.0, 2.0), (HOST_B, 28.0, 2.0)])
    assert out.r0 == "served" and out.pd[0]["price"]["amount"] == 20.0, out.lines
    assert out.pd[0]["price"]["retailer"] == HOST_A
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 10.0, 2.0), (HOST_B, 11.0, 2.0), (HOST_C, 30.0, 2.0)])
    assert out.r0 == "served" and out.pd[0]["price"]["amount"] == 10.0, out.lines
    assert out.pd[0]["price"]["retailer"] == HOST_A
    out, _ = _shops_case(mp, caplog, mod, [(HOST_C, 30.0, 2.0)])
    assert out.r0 == "served" and out.pd[0]["price"]["amount"] == 30.0, out.lines
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 10.0, 2.0), (HOST_B, 11.0, 2.0), (HOST_C, 30.0, 1.0)])
    assert out.r0 == "served" and out.pd[0]["price"]["retailer"] != HOST_C, "30.0 is far from the median"
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 25.0, 2.0)])
    _served(out, 0, _price_f())


def rule_r22(mp, caplog, mod):
    for amount in (0, -1, float("nan"), 2500, "25"):
        out = _offer_case(mp, caplog, mod, amount=amount)
        assert out.r0 == "absurd" and out.pd[0]["price"] is None, (amount, out.lines)


def rule_r23(mp, caplog, mod):
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 20.0, 2.0), (HOST_A, 15.0, 2.0 + 60.0 / 86400)])
    assert out.r0 == "collision" and out.pd[0]["price"] is None, out.lines
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 20.0, 2.0, {"lvs": "sale"}), (HOST_A, 25.0, 2.0, {"lvs": "list"})])
    assert out.r0 == "served" and out.pd[0]["price"]["amount"] == 20.0, out.lines


def rule_r24(mp, caplog, mod):
    out, _ = _shops_case(mp, caplog, mod, [(HOST_B, 30.0, 1.0), (HOST_A, 20.0, 2.0)])
    assert out.r0 == "served", out.lines
    assert (out.pd[0]["price"]["retailer"], out.pd[0]["price"]["amount"]) == (HOST_B, 30.0)
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 22.0, 2.0), (HOST_B, 21.0, 2.0)])
    assert (out.pd[0]["price"]["retailer"], out.pd[0]["price"]["amount"]) == (HOST_B, 21.0), out.lines
    out, _ = _shops_case(mp, caplog, mod, [(HOST_B, 21.0, 2.0), (HOST_A, 21.0, 2.0)])
    assert (out.pd[0]["price"]["retailer"], out.pd[0]["price"]["amount"]) == (HOST_A, 21.0), out.lines


def rule_r25(mp, caplog, mod):
    store = Store()
    store.item(BRAND_A, "Testhouse Alpha Ember Nine Decant EDP 100ml", pid="fragrances|alpha+testhouse|ember-nine-d|EDP",
               url=F_URL)
    out = _run(mp, caplog, mod, store)
    assert out.r0 == "pack_word" and out.pd[0]["price"] is None, out.lines
    from app.services import price_service as ps
    mp.setattr(ps, "is_price_showable", lambda *a, **k: False)
    out = _run(mp, caplog, mod, _store_f())
    assert out.r0 == "not_showable" and out.pd[0]["price"] is None, out.lines


PARTNER_50 = "Testhouse Beta Quiet Harbour EDP 50ml"


def rule_r26(mp, caplog, mod):
    for size in ("50ml", None):
        partner = {"amount": 18.0, "currency": "BHD", "source_method": "page_scrape",
                   "url": "https://shop-z.example/products/testhouse-beta-quiet-harbour-edp-50ml",
                   "title": PARTNER_50, "retailer": "shop-z.example", "in_stock": True}
        if size:
            partner["size"] = size
        assert _showable(PARTNER_50, partner), "precondition: the builder shows the partner's price"
        pd = [_pd(ASK_A), _pd(PARTNER_50, price=copy.deepcopy(partner), best_price=18.0, retailer="shop-z.example")]
        before = _snap(pd[1])
        out = _run(mp, caplog, mod, _store_f(), pd=pd, products=[_prod(ASK_A), _prod(PARTNER_50)],
                   explicit_pair=(ASK_A, PARTNER_50))
        _served(out, 0, _price_f())
        assert out.r1 == "-" and _snap(out.pd[1]) == before, out.lines


R46_NOW = datetime(2026, 12, 14, 6, 0, 0, tzinfo=timezone.utc)


def rule_r46(mp, caplog, mod):
    now = R46_NOW  # 4 d before it still lies after SV0_NOT_BEFORE
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 20.0, 4.0), (HOST_A, 24.0, 0.1, {"in_stock": False})], now=now)
    assert out.r0 == "superseded" and out.pd[0]["price"] is None, out.lines
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 24.0, 0.1, {"in_stock": False})], now=now)
    assert out.r0 == "stock" and out.pd[0]["price"] is None, out.lines


def rule_r47(mp, caplog, mod):
    store = Store()
    store.product(F_ID, BRAND_A, F_NAME)
    v1 = store.variant(F_ID)
    tail_id = "fragrances|alpha+testhouse+testland|ember-nine|EDP"
    store.product(tail_id, "Testhouse Alpha - Testland", "Testhouse Alpha Ember Nine EDP 100ml")
    v2 = store.variant(tail_id)
    store.offer(v1, HOST_A, F_URL, amount=25.0, days=2.0)
    store.offer(v2, HOST_A, F_URL, amount=25.0, days=0.1, in_stock=False)
    out = _run(mp, caplog, mod, store, place=("testland",))
    assert out.r0 == "superseded" and out.pd[0]["price"] is None, out.lines


def rule_r48(mp, caplog, mod):
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 22.0, 3.0), (HOST_A, 24.0, 0.1)])
    assert out.r0 == "served" and out.pd[0]["price"]["amount"] == 24.0, out.lines


def rule_r49(mp, caplog, mod):
    tester = {"url": _url(HOST_A, "testhouse-alpha-ember-nine-tester-edp-100ml")}
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 15.0, 2.0, tester), (HOST_A, 25.0, 2.0 + 40.0 / 86400)])
    assert out.r0 == "served" and out.pd[0]["price"]["amount"] == 25.0, out.lines
    assert out.pd[0]["price"]["url"] == F_URL
    second = {"url": _url(HOST_A, "testhouse-alpha-ember-nine-edp-100ml-2")}
    out, _ = _shops_case(mp, caplog, mod, [(HOST_A, 20.0, 2.0), (HOST_A, 26.0, 2.0 + 40.0 / 86400, second)])
    assert out.r0 == "collision" and out.pd[0]["price"] is None, out.lines


def rule_r50(mp, caplog, mod):
    out, _ = _shops_case(mp, caplog, mod, [(HOST_B, 25.0, 1.0), (HOST_B, 60.0, 3.0), (HOST_A, 24.0, 2.0)])
    assert out.r0 == "served", out.lines
    assert (out.pd[0]["price"]["retailer"], out.pd[0]["price"]["amount"]) == (HOST_B, 25.0)


def rule_r51(mp, caplog, mod):
    ask = "Testhouse Alpha Ember Nine for Men EDP 100ml"
    store = Store()
    store.item(BRAND_A, "Testhouse Alpha Ember Nine for Men EDP 100ml", pid=F_ID, url=F_URL, audience="men")
    out = _run(mp, caplog, mod, store, pd=[_pd(ask), _pd(OTHER)], products=[_prod(ask), _vision()],
               explicit_pair=(ask, OTHER))
    assert out.r0 == "slug_unverified" and out.pd[0]["price"] is None, out.lines


def rule_r53(mp, caplog, mod):
    out = _offer_case(mp, caplog, mod, seen="2026-12-08T20:02:59Z")
    assert out.r0 == "before_strict" and out.pd[0]["price"] is None, out.lines
    out = _offer_case(mp, caplog, mod, seen="2026-12-08T20:03:00Z")
    assert out.r0 == "served" and out.pd[0]["price"]["as_of"] == "2026-12-08T20:03:00Z", out.lines


def _left_feed_case(mp, caplog, mod, later_hours):
    store = _store_f()
    other = store.product("fragrances|gamma+testhouse|other-line|EDT", "Testhouse Gamma", "Testhouse Gamma Other Line EDT 50ml",
                          conc="EDT")
    ov = store.variant(other, size=50, conc="EDT")
    seen = NOW - timedelta(days=2) + timedelta(hours=later_hours)
    store.offer(ov, HOST_A, _url(HOST_A, "testhouse-gamma-other-line-edt-50ml"), amount=12.0, seen=_iso(seen))
    return _run(mp, caplog, mod, store)


def rule_r79(mp, caplog, mod):
    out = _left_feed_case(mp, caplog, mod, 30)
    assert out.r0 == "left_feed" and out.pd[0]["price"] is None, out.lines


def rule_r80(mp, caplog, mod):
    out = _left_feed_case(mp, caplog, mod, 1)
    _served(out, 0, _price_f())


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_r16_market_and_currency(monkeypatch, caplog):
    """R16: market AE; AE with AED; BH with AED; shop country QA: market x4."""
    rule_r16(monkeypatch, caplog, _mod())


def test_r17_stock_unknown_or_false(monkeypatch, caplog):
    """R17: in_stock None; False: stock x2."""
    rule_r17(monkeypatch, caplog, _mod())


def test_r18_age_and_future(monkeypatch, caplog):
    """R18: 7 d + 1 s; 7 d - 60 s; now + 301 s; now + 300 s: age, served, future, served."""
    rule_r18(monkeypatch, caplog, _mod())


def test_r19_shop_status_and_terms(monkeypatch, caplog):
    """R19: candidate; blocked; deny; tos {}; pending; "allowed" as a string: shop_status x3,
    shop_terms x3."""
    rule_r19(monkeypatch, caplog, _mod())


def test_r20_rungs(monkeypatch, caplog):
    """R20: own_token; operator; expected_missing with currency_hint NULL: rung x3."""
    rule_r20(monkeypatch, caplog, _mod())


def test_r21_far_price(monkeypatch, caplog):
    """R21: two shops 10/25 both far_price; 20/28 both pass; 10/11/30 median 11, 30 refused,
    winner 10; one shop served."""
    rule_r21(monkeypatch, caplog, _mod())


def test_r22_absurd_amounts(monkeypatch, caplog):
    """R22: 0, -1, NaN, 2500, "25": absurd x5."""
    rule_r22(monkeypatch, caplog, _mod())


def test_r23_collision_and_sale_list(monkeypatch, caplog):
    """R23: one shop, same walk, 20.0 and 15.0: collision; a sale 20 + list 25 pair: 20 served."""
    rule_r23(monkeypatch, caplog, _mod())


def test_r24_winner_rule(monkeypatch, caplog):
    """R24: newest wins; then lower; then the host ascending."""
    rule_r24(monkeypatch, caplog, _mod())


def test_r25_decant_title_and_display_predicate(monkeypatch, caplog):
    """R25: a stored title with "Decant": pack_word; a fake is_price_showable False: not_showable."""
    rule_r25(monkeypatch, caplog, _mod())


def test_r26_turned_pair_size_fill_stays(monkeypatch, caplog):
    """R26 (TURNED, C2): the partner shows 50 ml / a price with no size: the fill stays; the
    partner byte-equal."""
    rule_r26(monkeypatch, caplog, _mod())


def test_r46_newest_walk_only(monkeypatch, caplog):
    """R46: an older in-stock row and a newer out-of-stock row of one shop: refused, the older
    superseded; the newer alone: stock."""
    rule_r46(monkeypatch, caplog, _mod())


def test_r47_newest_walk_across_the_groups_variants(monkeypatch, caplog):
    """R47: one shop under the plain and the "- Testland" product, the newer refusing: refused,
    the older superseded."""
    rule_r47(monkeypatch, caplog, _mod())


def test_r48_repriced_listing(monkeypatch, caplog):
    """R48: 22.0 three days ago, 24.0 today: 24.0 served, never 22.0."""
    rule_r48(monkeypatch, caplog, _mod())


def test_r49_two_listings_one_walk(monkeypatch, caplog):
    """R49: a tester slug and a plain one 40 s apart: the plain served; two plain at 20/26:
    collision."""
    rule_r49(monkeypatch, caplog, _mod())


def test_r50_superseded_row_never_pooled(monkeypatch, caplog):
    """R50: shop-b newest 25.0, older 60.0, shop-a 24.0: the pool is {24, 25}; served by the
    winner rule."""
    rule_r50(monkeypatch, caplog, _mod())


def test_r51_silent_slug_under_a_stated_audience(monkeypatch, caplog):
    """R51: RAW and title "for Men", the slug without an audience word: slug_unverified."""
    rule_r51(monkeypatch, caplog, _mod())


def test_r53_not_before(monkeypatch, caplog):
    """R53: last_seen 20:02:59Z: before_strict; 20:03:00Z: served."""
    rule_r53(monkeypatch, caplog, _mod())


def test_r79_left_feed(monkeypatch, caplog):
    """R79: the shop's newest sighting is 30 h after the offer's walk: left_feed."""
    rule_r79(monkeypatch, caplog, _mod())


def test_r80_inside_the_walk(monkeypatch, caplog):
    """R80: the shop's newest sighting lies inside the offer's walk: served."""
    rule_r80(monkeypatch, caplog, _mod())


# ---------------------------------------------------------------------------
# fix round B1: the rows R91, R94, R96 (spec 0e)
# ---------------------------------------------------------------------------

def rule_r91(mp, caplog, mod):
    from app.services import deny_hosts as dh
    real = dh.normalize_host
    mp.setattr(dh, "is_denied_host", lambda h: real(h) == HOST_A)
    out = _offer_case(mp, caplog, mod)
    assert out.r0 == "shop_denied" and out.pd[0]["price"] is None, out.lines
    mp.setattr(dh, "is_denied_host", lambda h: False)
    mp.setattr(dh, "kb_source_allowed", lambda v: False)
    out = _offer_case(mp, caplog, mod)
    assert out.r0 == "shop_denied" and out.pd[0]["price"] is None, out.lines


def rule_r94(mp, caplog, mod):
    store = Store()
    store.product(F_ID, BRAND_A, F_NAME)
    vid = store.variant(F_ID)
    store.offer(vid, HOST_A, _url(HOST_B))
    out = _run(mp, caplog, mod, store)
    assert out.r0 == "slug_unverified" and out.pd[0]["price"] is None, out.lines


def rule_r96(mp, caplog, mod):
    store = _store_f()
    client = FakeClient(store, data_override={("kb_offers", 2): []})
    out = _run(mp, caplog, mod, store, client=client)
    assert out.r0 == "left_feed" and out.pd[0]["price"] is None, out.lines


def test_r91_denied_host_and_source(monkeypatch, caplog):
    """R91: the shop host denied; the offer's address refused by the source guard:
    shop_denied x2 (both guards faked: no real banned host is named here)."""
    rule_r91(monkeypatch, caplog, _mod())


def test_r94_address_off_the_shop_host(monkeypatch, caplog):
    """R94: the offer of shop-a with its address on shop-b: slug_unverified."""
    rule_r94(monkeypatch, caplog, _mod())


def test_r96_empty_newest_sighting(monkeypatch, caplog):
    """R96: the shop's newest-sighting query (Q6) returns no row: left_feed."""
    rule_r96(monkeypatch, caplog, _mod())
