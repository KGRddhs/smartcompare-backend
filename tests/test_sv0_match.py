"""SV0 STORED PRICE: the match rows (spec SV0 section 4, file "match").

Every row reaches the module through ``_mod()`` (find_spec + an assertion) INSIDE the
row, never at import time, so while app/services/stored_price_fallback.py is absent
each row is a FAILED row with a clear message, never a collection error. Each row's
body is a module-level ``rule_<row>(mp, caplog, mod)`` helper, so the mutants harness
can hand it a mutated module.

The rows drive the public entry ``fill_missing_prices`` with a fake service-role
client (it records every table / select / ilike / in_ / gte / eq / order / limit /
execute call and answers from an in-memory store; no socket, no database) and read
the outcome from the product data and from the one ``[SV0]`` INFO line. The module's
clock seams (``_now``, ``_monotonic``) are fixed; the switch is set and cleared here.

Rule P: invented houses ("Testhouse ...", "Testoil ..."), invented names, the
invented place word "testland" (patched into SV0_PLACE_WORDS) and made-up hosts
under the reserved endings .example and .test (and one made-up two-letter ending).
Hygiene: pure ASCII, LF.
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
    "ENABLE_SYNC_DB_OFFLOAD", "ENABLE_SV0_SIZE_PEND", "ENABLE_SV0_MARKET_BOUND",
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

def rule_r01(mp, caplog, mod):
    out = _run(mp, caplog, mod, _store_f())
    _served(out, 0, _price_f())
    assert out.r1 == "vision" and out.pd[1]["price"] is None
    assert out.warnings == [] and out.errors == []


def rule_r02(mp, caplog, mod):
    results = []
    for flag in (None, "true"):
        if flag is None:
            mp.delenv("ENABLE_NORMALIZE_WORDS_EMPTY_FIX", raising=False)
        else:
            mp.setenv("ENABLE_NORMALIZE_WORDS_EMPTY_FIX", flag)
        for ask in (ASK_A, "Testhouse Alpha Testland Ember Nine EDP 100ml"):
            store = _store_f(brand="Testhouse Alpha - Testland", pid="fragrances|alpha+testhouse+testland|ember-nine|EDP")
            out = _run(mp, caplog, mod, store, place=("testland",), pd=[_pd(ask), _pd(OTHER)],
                       products=[_prod(ask), _vision()], explicit_pair=(ask, OTHER))
            _served(out, 0, _price_f())
            results.append(_snap(out.pd))
    assert results[0] == results[2] and results[1] == results[3], "the empty-fix switch moved the match"


def rule_r03(mp, caplog, mod):
    store = Store()
    _known_item(store)
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), **_no_house("Ember Nine EDP 100ml"))
    _served(out, 0, _price_f(url=KNOWN_URL, title=EMBER9_KNOWN))


def rule_r04(mp, caplog, mod):
    store = Store()
    _known_item(store)
    store.product("fragrances|beta+testhouse|ember-nine|EDP", "Testhouse Beta", "Testhouse Beta Ember Nine EDP 100ml")
    out = _run(mp, caplog, mod, store, extra=(KNOWN, "Testhouse Beta"), **_no_house("Ember Nine EDP 100ml"))
    assert out.r0 == "house_ambiguous" and out.pd[0]["price"] is None


def rule_r05(mp, caplog, mod):
    store = Store()
    _known_item(store, url=KNOWN_URL, host=HOST_A, amount=25.0, days=2.0)
    url_b = "https://" + HOST_B + "/products/testhouse-known-ember-nine-edp-100ml"
    store.item("Testhouse Known - Testland", "Testhouse Known Ember Nine Eau de Parfum 100ml",
               pid="fragrances|known+testhouse+testland|ember-nine|EDP", url=url_b, host=HOST_B,
               amount=26.0, days=1.0)
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), place=("testland",), **_no_house("Ember Nine EDP 100ml"))
    want = _price_f(amount=26.0, host=HOST_B, url=url_b, title="Testhouse Known Ember Nine Eau de Parfum 100ml",
                    days=1.0)
    _served(out, 0, want)
    offers_q = [q for q in out.client.queries if q["table"] == "kb_offers" and q["select"] != "last_seen"]
    assert len(offers_q[0]["filters"][0][2]) == 2, "both product rows' variants are read (pooled)"


def rule_r06(mp, caplog, mod):
    store = Store()
    _known_item(store)
    ask = "Ember Nine EDP 100ml"
    products = [_prod(ask, brand="Testhouse Gamma", explicit=False), _vision()]
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), pd=[_pd(ask), _pd(OTHER)], products=products,
               explicit_pair=None, query="%s vs %s" % (ask, OTHER))
    assert out.r0 == "house_disagrees" and out.pd[0]["price"] is None


def _r07_case(mp, caplog, mod, ask, stored, slug, audience=None):
    store = Store()
    url = "https://" + HOST_A + "/products/" + slug
    store.item(BRAND_A, stored, pid="fragrances|alpha+testhouse|ember-nine|EDT", url=url, conc="EDT",
               audience=audience)
    out = _run(mp, caplog, mod, store, pd=[_pd(ask), _pd(OTHER)], products=[_prod(ask), _vision()],
               explicit_pair=(ask, OTHER))
    return out, url


def rule_r07(mp, caplog, mod):
    men = "Testhouse Alpha Ember Nine for Men EDT 100ml"
    women = "Testhouse Alpha Ember Nine for Women EDT 100ml"
    plain = "Testhouse Alpha Ember Nine EDT 100ml"
    out, _ = _r07_case(mp, caplog, mod, men, women, "testhouse-alpha-ember-nine-for-women-edt-100ml")
    assert out.r0 == "audience_doubt", out.lines
    out, _ = _r07_case(mp, caplog, mod, plain, men, "testhouse-alpha-ember-nine-for-men-edt-100ml")
    assert out.r0 == "audience_doubt", out.lines
    out, url = _r07_case(mp, caplog, mod, plain, plain, "testhouse-alpha-ember-nine-edt-100ml")
    assert out.r0 == "served", out.lines
    out, url = _r07_case(mp, caplog, mod, men, men, "testhouse-alpha-ember-nine-for-men-edt-100ml",
                         audience="men")
    assert out.r0 == "served" and out.pd[0]["price"]["url"] == url, out.lines
    out, _ = _r07_case(mp, caplog, mod, plain, plain, "testhouse-alpha-ember-nine-for-women-edt-100ml")
    assert out.r0 == "slug_unverified", out.lines


def rule_r08(mp, caplog, mod):
    store = Store()
    store.item(BRAND_A, "Testhouse Alpha Ember Nine Eau de Toilette 100ml",
               pid="fragrances|alpha+testhouse|ember-nine|EDT", url=F_URL.replace("edp", "edt"), conc="EDT")
    out = _run(mp, caplog, mod, store)
    assert out.r0 == "conc_mismatch" and out.pd[0]["price"] is None
    store = Store()
    store.item(BRAND_A, "Testhouse Alpha Ember Nine Intense EDP 100ml",
               pid="fragrances|alpha+testhouse|ember-nine-intense|EDP",
               url="https://" + HOST_A + "/products/testhouse-alpha-ember-nine-intense-edp-100ml")
    out = _run(mp, caplog, mod, store)
    assert out.r0 == "no_candidate" and out.pd[0]["price"] is None


def rule_r09(mp, caplog, mod):
    for size in (50, None):
        store = _store_f(size=size)
        out = _run(mp, caplog, mod, store)
        assert out.r0 == "no_variant_size" and out.pd[0]["price"] is None, (size, out.lines)


def rule_r10(mp, caplog, mod):
    for ask, why in (("Testhouse Alpha Ember Nine EDP", "asked_no_size"),
                     ("Testhouse Alpha Ember Nine EDP 50ml 100ml", "asked_size_ambiguous")):
        out = _run(mp, caplog, mod, _store_f(), pd=[_pd(ask), _pd(OTHER)], products=[_prod(ask), _vision()],
                   explicit_pair=(ask, OTHER))
        assert out.r0 == why and out.client.queries == [], (ask, out.lines)


def rule_r11(mp, caplog, mod):
    ask = "Testhouse Alpha Ember Nine 100ml"
    out = _run(mp, caplog, mod, _store_f(), pd=[_pd(ask), _pd(OTHER)], products=[_prod(ask), _vision()],
               explicit_pair=(ask, OTHER))
    assert out.r0 == "asked_no_concentration" and out.client.queries == []


R12_WORDS = ("Gift Set", "Tester", "Refill", "Sample", "Travel", "Body Lotion", "Perfume Oil")


def rule_r12(mp, caplog, mod):
    for words in R12_WORDS:
        name = "Testhouse Alpha Ember Nine %s EDP 100ml" % words
        slug = name.lower().replace(" ", "-")
        store = Store()
        store.item(BRAND_A, name, pid="fragrances|alpha+testhouse|ember-nine-x|EDP",
                   url="https://" + HOST_A + "/products/" + slug)
        out = _run(mp, caplog, mod, store)
        assert out.r0 == "pack_word" and out.pd[0]["price"] is None, (words, out.lines)
    ask = "Testhouse Alpha Ember Nine Gift Set EDP 100ml"
    store = Store()
    url = "https://" + HOST_A + "/products/testhouse-alpha-ember-nine-gift-set-edp-100ml"
    store.item(BRAND_A, ask, pid="fragrances|alpha+testhouse|ember-nine-gift-set|EDP", url=url)
    out = _run(mp, caplog, mod, store, pd=[_pd(ask), _pd(OTHER)], products=[_prod(ask), _vision()],
               explicit_pair=(ask, OTHER))
    _served(out, 0, _price_f(url=url, title=ask))


def rule_r13(mp, caplog, mod):
    store = Store()
    store.item(BRAND_A, "Ember Nine Perfume Oil 10ml Roll-On by Testoil Works",
               pid="fragrances|alpha+testhouse|ember-nine-oil|Parfum",
               url="https://" + HOST_A + "/products/ember-nine-perfume-oil-10ml")
    out = _run(mp, caplog, mod, store)
    assert out.r0 == "pack_word" and out.pd[0]["price"] is None, out.lines


def rule_r14(mp, caplog, mod):
    for path in ("/products/12345", "/products/testhouse-alpha-ember-nine-intense-edp-100ml",
                 "/products/%D8%A7", "/products/testhouse-alpha-ember-nine-edp-50ml"):
        out = _run(mp, caplog, mod, _store_f(url="https://" + HOST_A + path))
        assert out.r0 == "slug_unverified" and out.pd[0]["price"] is None, (path, out.lines)


def rule_r15(mp, caplog, mod):
    store = Store()
    store.item(KNOWN, "Testhouse Known Ember EDP 100ml", pid="fragrances|known+testhouse|ember|EDP",
               url="https://" + HOST_A + "/products/testhouse-known-ember-edp-100ml", host=HOST_A)
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), **_no_house("Ember EDP 100ml"))
    assert out.r0 == "asked_core_short" and out.pd[0]["price"] is None, out.lines


def rule_r38(mp, caplog, mod):
    def store():
        s = Store()
        s.item("Testoil Works", "Testhouse Alpha Ember Nine EDP 100ml", pid="fragrances|testoil+works|alpha-ember-nine|EDP",
               url="https://" + HOST_C + "/products/testhouse-alpha-ember-nine-edp-100ml", host=HOST_C)
        return s
    out = _run(mp, caplog, mod, store())
    assert out.r0 == "house_not_known" and out.pd[0]["price"] is None, out.lines
    out = _run(mp, caplog, mod, store(), extra=("Testoil Works",))
    assert out.r0 == "brand_not_in_title" and out.pd[0]["price"] is None, out.lines


def rule_r39(mp, caplog, mod):
    def store():
        s = Store()
        s.item("Testoil Works", "Ember Nine EDP 100ml", pid="fragrances|testoil+works|ember-nine|EDP",
               url="https://" + HOST_C + "/products/ember-nine-edp-100ml", host=HOST_C)
        return s
    out = _run(mp, caplog, mod, store(), **_no_house("Ember Nine EDP 100ml"))
    assert out.r0 == "house_not_known" and out.pd[0]["price"] is None, out.lines
    out = _run(mp, caplog, mod, store(), extra=("Testoil Works",), **_no_house("Ember Nine EDP 100ml"))
    assert out.r0 == "brand_not_in_title" and out.pd[0]["price"] is None, out.lines


def rule_r40(mp, caplog, mod):
    name = "Testhouse Alpha Ember Nine like Testhouse Known EDP 100ml"
    store = Store()
    store.item(BRAND_A, name, pid="fragrances|alpha+testhouse|ember-nine-like|EDP",
               url="https://" + HOST_A + "/products/testhouse-alpha-ember-nine-edp-100ml")
    out = _run(mp, caplog, mod, store, extra=(KNOWN,))
    assert out.r0 == "title_names_other_house" and out.pd[0]["price"] is None, out.lines
    store = _store_f(url="https://" + HOST_A + "/products/testhouse-alpha-ember-nine-like-testhouse-known-edp-100ml")
    out = _run(mp, caplog, mod, store, extra=(KNOWN,))
    assert out.r0 == "title_names_other_house" and out.pd[0]["price"] is None, out.lines


def rule_r41(mp, caplog, mod):
    ask = "Testhouse Known Ember Nine EDP 100ml"
    out = _run(mp, caplog, mod, _store_f(), extra=(KNOWN,), pd=[_pd(ask), _pd(OTHER)],
               products=[_prod(ask), _vision()], explicit_pair=(ask, OTHER))
    assert out.r0 == "named_house_not_stored" and out.pd[0]["price"] is None, out.lines


def rule_r42(mp, caplog, mod):
    store = Store()
    store.item(BRAND_A, "Testhouse Alpha Ember Nine EDP 100ml", pid=F_ID,
               url="https://testhousealpha.example/products/testhouse-alpha-ember-nine-edp-100ml",
               host="testhousealpha.example")
    out = _run(mp, caplog, mod, store, **_no_house("Ember Nine EDP 100ml"))
    assert out.r0 == "house_not_known" and out.pd[0]["price"] is None, out.lines


def rule_r43(mp, caplog, mod):
    store = Store()
    _known_item(store)
    store.item("Testhouse Beta", "Testhouse Beta Ember Nine EDP 100ml", pid="fragrances|beta+testhouse|ember-nine|EDP",
               url="https://" + HOST_B + "/products/testhouse-beta-ember-nine-edp-100ml", host=HOST_B)
    ask = "Ember Nine EDP 100ml"
    products = [_prod(ask, brand=KNOWN, search_query="Testhouse Known Ember Nine EDP 100ml", explicit=False),
                _vision()]
    out = _run(mp, caplog, mod, store, extra=(KNOWN, "Testhouse Beta"), pd=[_pd(ask), _pd(OTHER)],
               products=products, explicit_pair=None, query="%s vs %s" % (ask, OTHER))
    assert out.r0 == "house_ambiguous" and out.pd[0]["price"] is None, out.lines


def rule_r44(mp, caplog, mod):
    for ask, why in (("Testhouse Alpha Ember Nine", "asked_no_size"),
                     ("Testhouse Alpha Ember Nine 100ml", "asked_no_concentration")):
        products = [_prod("Testhouse Alpha Ember Nine", variant="100ml",
                          search_query="Testhouse Alpha Ember Nine EDP 100ml", explicit=False), _vision()]
        out = _run(mp, caplog, mod, _store_f(), pd=[_pd(ask), _pd(OTHER)], products=products,
                   explicit_pair=None, query="%s vs %s" % (ask, OTHER))
        assert out.r0 == why and out.pd[0]["price"] is None, (ask, out.lines)


def rule_r45(mp, caplog, mod):
    store = Store()
    url_a = "https://" + HOST_A + "/products/testhouse-ember-nine-edp-100ml"
    url_b = "https://" + HOST_B + "/products/testhouse-ember-nine-edp-100ml"
    store.item("Testhouse - Testland", "Testhouse Ember Nine EDP 100ml", pid="fragrances|testhouse+testland|ember-nine|EDP",
               url=url_a, host=HOST_A, amount=25.0, days=2.0)
    store.item("Testhouse", "Testhouse Ember Nine Eau de Parfum 100ml", pid="fragrances|testhouse|ember-nine|EDP",
               url=url_b, host=HOST_B, amount=25.0, days=3.0)
    out = _run(mp, caplog, mod, store, extra=("Testhouse",), place=("testland",), **_no_house("Ember Nine EDP 100ml"))
    _served(out, 0, _price_f(url=url_a, title="Testhouse Ember Nine EDP 100ml"))
    store = Store()
    store.item("Testhouse - Alpha", "Testhouse Alpha Ember Nine EDP 100ml", pid="fragrances|alpha+testhouse|ember-nine|EDP",
               url="https://" + HOST_A + "/products/testhouse-alpha-ember-nine-edp-100ml")
    store.item("Testhouse - Beta", "Testhouse Beta Ember Nine EDP 100ml", pid="fragrances|beta+testhouse|ember-nine|EDP",
               url="https://" + HOST_B + "/products/testhouse-beta-ember-nine-edp-100ml", host=HOST_B)
    out = _run(mp, caplog, mod, store, extra=("Testhouse",), **_no_house("Ember Nine EDP 100ml"))
    assert out.r0 == "house_ambiguous" and out.pd[0]["price"] is None, out.lines


def rule_r54(mp, caplog, mod):
    store = Store()
    store.item(BRAND_A, "Testhouse Alpha Ember Nine Replica EDP 100ml", pid="fragrances|alpha+testhouse|ember-nine-r|EDP",
               url=F_URL)
    out = _run(mp, caplog, mod, store)
    assert out.r0 == "counterfeit" and out.pd[0]["price"] is None, out.lines


def rule_r55(mp, caplog, mod):
    src = _source(mod)
    assert "ENABLE_KB_FIRST_SERVE" not in src and "kb_first_serve_enabled" not in src
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            assert not any("kb_serve" in a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert "kb_serve" not in (node.module or "") and not any(a.name == "kb_serve" for a in node.names)
    mp.setenv("ENABLE_KB_FIRST_SERVE", "true")
    kb_price = _price_f(amount=31.0, host=HOST_B, url="https://" + HOST_B + "/products/testhouse-alpha-ember-nine-edp-100ml")
    pd = [_pd(ASK_A, price=copy.deepcopy(kb_price), best_price=31.0, retailer=HOST_B), _pd(OTHER)]
    before = _snap(pd[0])
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    _untouched(out, 0, before)
    assert out.client.queries == [] and out.lines == []


def rule_r57(mp, caplog, mod):
    src = _source(mod)
    tree = ast.parse(src)
    env_consts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                  and re.fullmatch(r"ENABLE_[A-Z0-9_]+", n.value)]
    # SV0b (tests/test_sv0b_size_pend.py), SV0-MKT (tests/test_sv0_mkt_market_bound.py), SV0-EARLY
    # (tests/test_sv0_early_read.py), PRICE-LIFE (tests/test_sv0_price_life.py), PRICE-LOWEST
    # (tests/test_sv0_lowest_first.py), OLD-WITNESS (tests/test_sv0_old_witness.py), CK2b-P2-6
    # (tests/test_ck2b_p2_6_hook.py) and SV0-APOSTROPHE (tests/test_sv0_apostrophe.py): the module
    # reads its own nine switches and no other.
    size_pend_switch = "ENABLE_SV0_SIZE_PEND"
    market_bound_switch = "ENABLE_SV0_MARKET_BOUND"
    early_read_switch = "ENABLE_SV0_EARLY_READ"
    price_life_switch = "ENABLE_SV0_PRICE_LIFE"
    lowest_first_switch = "ENABLE_SV0_LOWEST_FIRST"
    old_witness_switch = "ENABLE_SV0_OLD_WITNESS"
    key_serve_switch = "ENABLE_KB_KEY_SERVE"
    apostrophe_switch = "ENABLE_SV0_APOSTROPHE"
    switches = [SWITCH, size_pend_switch, market_bound_switch, early_read_switch, price_life_switch,
                lowest_first_switch, old_witness_switch, key_serve_switch, apostrophe_switch]
    assert env_consts == switches, env_consts
    assert set(re.findall(r"ENABLE_[A-Z0-9_]+", src)) == set(switches)
    env_reads = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                 and n.value.id == "os" and n.attr in ("getenv", "environ", "putenv", "unsetenv")]
    assert len(env_reads) == 9, len(env_reads)
    results = []
    for name in ("ENABLE_NORMALIZE_WORDS_EMPTY_FIX", "ENABLE_EXACT_PRICE_GATE"):
        for value in (None, "true"):
            if value is None:
                mp.delenv(name, raising=False)
            else:
                mp.setenv(name, value)
            out = _run(mp, caplog, mod, _store_f())
            results.append((out.reasons(), _snap(out.pd)))
            mp.delenv(name, raising=False)
    assert len(set(results)) == 1, results
    assert results[0][0][0] == "served"


def rule_r59(mp, caplog, mod):
    query = "ember edp 100ml and quiet harbour edp 100ml"
    store = Store()
    store.item(BRAND_A, ASK_A, pid=F_ID, url=F_URL)
    for name, why in (("Ember Nine", "asked_core_not_typed"), ("Ember", None)):
        products = [_prod(name, search_query=name + " EDP 100ml", explicit=False), _vision()]
        out = _run(mp, caplog, mod, store, pd=[_pd(name + " EDP 100ml"), _pd(OTHER)], products=products,
                   explicit_pair=None, query=query)
        if why:
            assert out.r0 == why, out.lines
        else:
            assert out.r0 != "asked_core_not_typed", out.lines
        assert out.pd[0]["price"] is None


LISTING_URL = "https://" + HOST_B + "/search?q=testhouse+alpha+ember+nine"


def _hidden_converted():
    return {"amount": 30.0, "currency": "BHD", "source_method": "converted_usd", "url": LISTING_URL,
            "retailer": HOST_B}


def rule_r60(mp, caplog, mod):
    live = _hidden_converted()
    probe = copy.deepcopy(live)
    from app.services import price_service as ps
    assert ps.is_price_showable(ASK_A, probe, "fragrances", enforce_correctness=True) is False
    assert probe.get("guard_rejected") == "non_pdp_url", probe
    pd = [_pd(ASK_A, price=copy.deepcopy(live), best_price=30.0, retailer=HOST_B), _pd(OTHER)]
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    _served(out, 0, _price_f())


def _shown_converted():
    return {"amount": 30.0, "currency": "BHD", "source_method": "converted_usd",
            "url": "https://" + HOST_B + "/products/testhouse-alpha-ember-nine-edp-100ml",
            "title": F_NAME, "retailer": HOST_B, "in_stock": True}


def _shown_partner():
    return {"amount": 18.0, "currency": "BHD", "source_method": "page_scrape",
            "url": "https://shop-z.example/products/testhouse-beta-quiet-harbour-edp-100ml",
            "title": OTHER, "retailer": "shop-z.example", "in_stock": True, "size": "100ml"}


def rule_r61(mp, caplog, mod):
    live = _shown_converted()
    assert _showable(ASK_A, live), "precondition: the builder shows this converted price"
    partner = _shown_partner()
    assert _showable(OTHER, partner), "precondition: the builder shows the partner's price"
    pd = [_pd(ASK_A, price=copy.deepcopy(live), best_price=30.0, retailer=HOST_B),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=18.0, retailer="shop-z.example")]
    before = _snap(pd)
    products = [_prod(ASK_A), _prod(OTHER)]
    out = _run(mp, caplog, mod, _store_f(), pd=pd, products=products)
    assert _snap(out.pd) == before
    assert out.client.queries == [] and out.client.tables == [] and out.lines == []


def rule_r62(mp, caplog, mod):
    live = {"amount": 30.0, "currency": "BHD", "source_method": "page_scrape", "url": F_URL,
            "title": F_NAME, "retailer": HOST_A, "in_stock": False}
    assert not _showable(ASK_A, live)
    pd = [_pd(ASK_A, price=copy.deepcopy(live), best_price=30.0, retailer=HOST_A), _pd(OTHER)]
    before = _snap(pd[0])
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    assert out.r0 == "live_refused_same_shop", out.lines
    _untouched(out, 0, before)


def _pending(reason="pending_genuine"):
    return {"amount": None, "currency": "BHD", "unavailable": True, "reason": reason}


def rule_r63(mp, caplog, mod):
    pd = [_pd(ASK_A, price=_pending(), _prescoring_showable_rejected="non_pdp_url"), _pd(OTHER)]
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    _served(out, 0, _price_f())
    assert "_prescoring_showable_rejected" not in out.pd[0], "a shown slot reports no stale pend"
    pd = [_pd(ASK_A, price=_pending(), _prescoring_showable_rejected="out_of_stock"), _pd(OTHER)]
    before = _snap(pd[0])
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    assert out.r0 == "live_out_of_stock", out.lines
    _untouched(out, 0, before)
    assert out.client.queries == []


def rule_r64(mp, caplog, mod):
    pd = [_pd(ASK_A, price=_pending(), _region_guard_rejected="region_currency_mismatch"), _pd(OTHER)]
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    _served(out, 0, _price_f())
    assert "_region_guard_rejected" not in out.pd[0], "a shown slot reports no stale pend"


def rule_r65(mp, caplog, mod):
    pd = [_pd(ASK_A, price=_pending("size_mismatch")), _pd(OTHER)]
    before = _snap(pd[0])
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    assert out.r0 == "guard_pended", out.lines
    _untouched(out, 0, before)
    assert out.client.queries == []


def rule_r66(mp, caplog, mod):
    live = _hidden_converted()
    pd = [_pd(ASK_A, price=copy.deepcopy(live), best_price=30.0, retailer=HOST_B), _pd(OTHER)]
    original = pd[0]["price"]
    before = _snap(pd[0])
    out = _run(mp, caplog, mod, Store(), pd=pd)
    assert out.r0 == "no_candidate", out.lines
    assert out.pd[0]["price"] is original and _snap(out.pd[0]) == before
    assert "guard_rejected" not in original


def _own_shop_case(mp, caplog, mod, host, *, brand=BRAND_A, extra=(BRAND_A,)):
    store = Store()
    url = "https://" + host + "/products/ember-nine-edp-100ml"
    store.item(brand, "Ember Nine EDP 100ml", pid="fragrances|own|ember-nine|EDP", url=url, host=host)
    out = _run(mp, caplog, mod, store, extra=extra, **_no_house("Ember Nine EDP 100ml"))
    return out, url


def rule_r67(mp, caplog, mod):
    out, url = _own_shop_case(mp, caplog, mod, "testhousealpha.example")
    _served(out, 0, _price_f(host="testhousealpha.example", url=url, title="Ember Nine EDP 100ml"))


def rule_r68(mp, caplog, mod):
    out, _ = _own_shop_case(mp, caplog, mod, "testhousealphashop.example")
    assert out.r0 == "brand_not_in_title" and out.pd[0]["price"] is None, out.lines


def rule_r69(mp, caplog, mod):
    out, url = _own_shop_case(mp, caplog, mod, "testhouse-alpha.example")
    _served(out, 0, _price_f(host="testhouse-alpha.example", url=url, title="Ember Nine EDP 100ml"))


def rule_r70(mp, caplog, mod):
    out, url = _own_shop_case(mp, caplog, mod, "testhousealpha.co.zz")
    _served(out, 0, _price_f(host="testhousealpha.co.zz", url=url, title="Ember Nine EDP 100ml"))
    out, url = _own_shop_case(mp, caplog, mod, "www.testhouseknown.example", brand=KNOWN, extra=(KNOWN,))
    _served(out, 0, _price_f(host="www.testhouseknown.example", url=url, title="Ember Nine EDP 100ml"))


def rule_r71(mp, caplog, mod):
    out, _ = _own_shop_case(mp, caplog, mod, "testhousebeta.example")
    assert out.r0 == "brand_not_in_title" and out.pd[0]["price"] is None, out.lines


def rule_r72(mp, caplog, mod):
    out, _ = _own_shop_case(mp, caplog, mod, "xn--testhousealpha.example")
    assert out.r0 == "brand_not_in_title" and out.pd[0]["price"] is None, out.lines


EMBER_KNOWN = "Testhouse Known Ember EDP 100ml"
EMBER_KNOWN_ID = "fragrances|known+testhouse|ember|EDP"
OWN_KNOWN_URL = "https://testhouseknown.example/products/ember-edp-100ml"


def _c4_store(host="testhouseknown.example", url=OWN_KNOWN_URL):
    store = Store()
    store.item(KNOWN, EMBER_KNOWN, pid=EMBER_KNOWN_ID, url=url, host=host)
    return store


def rule_r73(mp, caplog, mod):
    out = _run(mp, caplog, mod, _c4_store(), extra=(KNOWN,), **_no_house("Ember EDP 100ml"))
    _served(out, 0, _price_f(host="testhouseknown.example", url=OWN_KNOWN_URL, title=EMBER_KNOWN))


def rule_r74(mp, caplog, mod):
    store = _c4_store()
    store.product("fragrances|beta+testhouse|ember-rose|EDP", "Testhouse Beta", "Testhouse Beta Ember Rose EDP 50ml")
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), **_no_house("Ember EDP 100ml"))
    assert out.r0 == "asked_core_short" and out.pd[0]["price"] is None, out.lines


def rule_r75(mp, caplog, mod):
    store = _c4_store()
    for k in range(51):
        store.product("fragrances|known+testhouse|ember-line-%02d|EDP" % k, KNOWN, "Testhouse Known Ember Line %02d" % k)
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), **_no_house("Ember EDP 100ml"))
    assert out.r0 == "too_many" and out.pd[0]["price"] is None, out.lines


def rule_r76(mp, caplog, mod):
    store = _c4_store(host=HOST_A, url="https://" + HOST_A + "/products/ember-edp-100ml")
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), **_no_house("Ember EDP 100ml"))
    assert out.r0 == "asked_core_short" and out.pd[0]["price"] is None, out.lines


def rule_r77(mp, caplog, mod):
    out = _run(mp, caplog, mod, _c4_store(), **_no_house("Ember EDP 100ml"))
    assert out.r0 == "house_not_known" and out.pd[0]["price"] is None, out.lines


def rule_r78(mp, caplog, mod):
    out = _run(mp, caplog, mod, _c4_store(), extra=(KNOWN,), **_no_house("Emb EDP 100ml"))
    assert out.r0 == "asked_core_short" and out.pd[0]["price"] is None and out.client.queries == [], out.lines


# rule (f): the two-slot cases (both slots parsed by the model from one " vs " text)

QH_BETA = "Testhouse Beta Quiet Harbour EDP 100ml"
QH_BETA_ID = "fragrances|beta+testhouse|quiet-harbour|EDP"
QH_BETA_URL = "https://" + HOST_B + "/products/testhouse-beta-quiet-harbour-edp-100ml"


def _parsed(name, variant="EDP 100ml", brand="", search_query=None):
    return _prod(name, brand=brand, variant=variant,
                 search_query=search_query if search_query is not None else (name + " " + variant).lower(),
                 explicit=False)


def _two(mp, caplog, mod, store, query, products, *, extra=()):
    pd = [_pd(p["name"] + " " + (p["variant"] or "")) for p in products]
    for p, d in zip(products, pd):
        d["brand"] = p["brand"]
        d["full_name"] = (p["brand"] + " " + d["full_name"]).strip()
    return _run(mp, caplog, mod, store, pd=pd, products=products, explicit_pair=None, query=query, extra=extra)


def rule_r81(mp, caplog, mod):
    def store():
        s = Store()
        _known_item(s)
        s.item("Testhouse Beta", QH_BETA, pid=QH_BETA_ID, url=QH_BETA_URL, host=HOST_B, amount=19.0)
        return s
    query = "ember nine edp 100ml vs quiet harbour edp 100ml"
    houses = (KNOWN, "Testhouse Beta")
    out = _two(mp, caplog, mod, store(), query, [_parsed("Quiet Harbour"), _parsed("Ember Nine")], extra=houses)
    assert out.reasons() == ("raw_slot_mismatch", "raw_slot_mismatch"), out.lines
    assert out.pd[0]["price"] is None and out.pd[1]["price"] is None
    out = _two(mp, caplog, mod, store(), query, [_parsed("Ember Nine"), _parsed("Quiet Harbour")], extra=houses)
    assert out.reasons() == ("served", "served"), out.lines
    assert out.pd[0]["price"]["title"] == EMBER9_KNOWN and out.pd[1]["price"]["title"] == QH_BETA


def rule_r82(mp, caplog, mod):
    def store():
        s = Store()
        _known_item(s)
        s.item(KNOWN, EMBER_KNOWN, pid=EMBER_KNOWN_ID, url="https://" + HOST_A + "/products/testhouse-known-ember-edp-100ml")
        return s
    query = "ember nine edp 100ml vs ember edp 100ml"
    out = _two(mp, caplog, mod, store(), query, [_parsed("Ember"), _parsed("Ember Nine")], extra=(KNOWN,))
    assert out.reasons() == ("raw_slot_mismatch", "raw_slot_mismatch"), out.lines
    assert out.pd[0]["price"] is None and out.pd[1]["price"] is None


QH_MEN = "Testhouse Beta Quiet Harbour for Men EDT 100ml"
QH_WOMEN = "Testhouse Beta Quiet Harbour for Women EDT 100ml"


def _r83_store(with_plain=False):
    s = Store()
    s.item("Testhouse Beta", QH_MEN, pid="fragrances|beta+testhouse|quiet-harbour-men|EDT", conc="EDT", audience="men",
           url="https://" + HOST_A + "/products/testhouse-beta-quiet-harbour-for-men-edt-100ml", host=HOST_A)
    s.item("Testhouse Beta", QH_WOMEN, pid="fragrances|beta+testhouse|quiet-harbour-women|EDT", conc="EDT",
           audience="women", url="https://" + HOST_B + "/products/testhouse-beta-quiet-harbour-for-women-edt-100ml",
           host=HOST_B)
    if with_plain:
        s.item("Testhouse Beta", "Testhouse Beta Quiet Harbour EDT 100ml", pid="fragrances|beta+testhouse|quiet-harbour|EDT",
               conc="EDT", url="https://" + HOST_C + "/products/testhouse-beta-quiet-harbour-edt-100ml", host=HOST_C)
        s.item(KNOWN, "Testhouse Known Ember Nine EDT 100ml", pid="fragrances|known+testhouse|ember-nine|EDT", conc="EDT",
               url="https://" + HOST_C + "/products/testhouse-known-ember-nine-edt-100ml", host=HOST_C)
    return s


def rule_r83(mp, caplog, mod):
    houses = (KNOWN, "Testhouse Beta")
    query = "quiet harbour for men edt 100ml vs quiet harbour for women edt 100ml"
    men, women = _parsed("Quiet Harbour for Men", "EDT 100ml"), _parsed("Quiet Harbour for Women", "EDT 100ml")
    out = _two(mp, caplog, mod, _r83_store(), query, [copy.deepcopy(women), copy.deepcopy(men)], extra=houses)
    assert out.reasons() == ("raw_slot_mismatch", "raw_slot_mismatch"), out.lines
    dropped = _parsed("Quiet Harbour", "EDT 100ml")
    out = _two(mp, caplog, mod, _r83_store(), query, [dropped, copy.deepcopy(women)], extra=houses)
    assert out.r0 == "raw_slot_mismatch" and out.pd[0]["price"] is None, out.lines
    query_c = "quiet harbour edt 100ml vs ember nine edt 100ml"
    added = _parsed("Quiet Harbour for Men", "EDT 100ml")
    out = _two(mp, caplog, mod, _r83_store(with_plain=True), query_c, [added, _parsed("Ember Nine", "EDT 100ml")],
               extra=houses)
    assert out.r0 == "raw_slot_mismatch" and out.pd[0]["price"] is None, out.lines
    out = _two(mp, caplog, mod, _r83_store(), query, [copy.deepcopy(men), copy.deepcopy(women)], extra=houses)
    assert out.reasons() == ("served", "served"), out.lines
    assert out.pd[0]["price"]["title"] == QH_MEN and out.pd[1]["price"]["title"] == QH_WOMEN


def rule_r84(mp, caplog, mod):
    def store():
        s = Store()
        s.item(BRAND_A, "Testhouse Alpha Ember EDP 100ml", pid="fragrances|alpha+testhouse|ember|EDP",
               url="https://" + HOST_A + "/products/testhouse-alpha-ember-edp-100ml", host=HOST_A)
        s.item("Testhouse Beta", "Testhouse Beta Ember EDP 100ml", pid="fragrances|beta+testhouse|ember|EDP",
               url="https://" + HOST_B + "/products/testhouse-beta-ember-edp-100ml", host=HOST_B, amount=24.0)
        return s
    query = "testhouse alpha ember edp 100ml vs testhouse beta ember edp 100ml"
    swapped = [_parsed("Ember", brand="Testhouse Beta"), _parsed("Ember", brand=BRAND_A)]
    out = _two(mp, caplog, mod, store(), query, swapped)
    assert out.reasons() == ("raw_slot_mismatch", "raw_slot_mismatch"), out.lines
    kept = [_parsed("Ember", brand=BRAND_A), _parsed("Ember", brand="Testhouse Beta")]
    out = _two(mp, caplog, mod, store(), query, kept)
    assert out.reasons() == ("served", "served"), out.lines
    assert out.pd[0]["price"]["retailer"] == HOST_A and out.pd[1]["price"]["retailer"] == HOST_B


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_r01_base_row_served_with_the_3e_dict(monkeypatch, caplog):
    """R01: A against F: served; the dict equals 3e exactly (25.0, shop-a, the fixed as_of)."""
    rule_r01(monkeypatch, caplog, _mod())


def test_r02_place_tail_both_halves_served_switch_free(monkeypatch, caplog):
    """R02: F under "Testhouse Alpha - Testland": both asked halves served; identical with
    ENABLE_NORMALIZE_WORDS_EMPTY_FIX unset and "true"."""
    rule_r02(monkeypatch, caplog, _mod())


def test_r03_no_house_one_known_group_served(monkeypatch, caplog):
    """R03: half "Ember Nine EDP 100ml"; the store holds only the Known row (head in title): served."""
    rule_r03(monkeypatch, caplog, _mod())


def test_r04_second_known_group_is_ambiguous(monkeypatch, caplog):
    """R04: as R03 plus a Beta row with no offer (Beta known): house_ambiguous."""
    rule_r04(monkeypatch, caplog, _mod())


def test_r05_house_stored_twice_one_group_offers_pooled(monkeypatch, caplog):
    """R05: as R03 with the house stored plain and "- Testland": served; offers pooled."""
    rule_r05(monkeypatch, caplog, _mod())


def test_r06_parser_guess_disagrees(monkeypatch, caplog):
    """R06: parser brand "Testhouse Gamma" not in RAW: house_disagrees."""
    rule_r06(monkeypatch, caplog, _mod())


def test_r07_audience_on_every_side(monkeypatch, caplog):
    """R07: men vs women; none vs men; all none; all men incl. slug; names none, slug women:
    audience_doubt, audience_doubt, served, served, slug_unverified."""
    rule_r07(monkeypatch, caplog, _mod())


def test_r08_concentration_and_flanker(monkeypatch, caplog):
    """R08: stored EDT vs asked EDP: conc_mismatch; stored "Ember Nine Intense EDP": no_candidate."""
    rule_r08(monkeypatch, caplog, _mod())


def test_r09_variant_size(monkeypatch, caplog):
    """R09: variant 50 for asked 100; variant NULL: no_variant_size x2."""
    rule_r09(monkeypatch, caplog, _mod())


def test_r10_size_from_the_users_text(monkeypatch, caplog):
    """R10: RAW without a size: asked_no_size; with 50ml and 100ml: asked_size_ambiguous."""
    rule_r10(monkeypatch, caplog, _mod())


def test_r11_concentration_from_the_users_text(monkeypatch, caplog):
    """R11: RAW without a concentration: asked_no_concentration."""
    rule_r11(monkeypatch, caplog, _mod())


def test_r12_pack_words(monkeypatch, caplog):
    """R12: stored sets, testers, refills, samples, travel, body lotion, oil: pack_word each; a
    typed set served only when the cores agree."""
    rule_r12(monkeypatch, caplog, _mod())


def test_r13_oil_under_another_maker(monkeypatch, caplog):
    """R13: brand Alpha, name "Ember Nine Perfume Oil 10ml Roll-On by Testoil Works": pack_word."""
    rule_r13(monkeypatch, caplog, _mod())


def test_r14_offer_address_unverified(monkeypatch, caplog):
    """R14: slugs of digits, a flanker, a percent escape, another size: slug_unverified x4."""
    rule_r14(monkeypatch, caplog, _mod())


def test_r15_one_word_core_off_the_houses_shop(monkeypatch, caplog):
    """R15: RAW "Ember EDP 100ml" vs the Known row on shop-a (not the house's own shop):
    asked_core_short."""
    rule_r15(monkeypatch, caplog, _mod())


def test_r38_copy_under_its_makers_house(monkeypatch, caplog):
    """R38: only "Testoil Works / Testhouse Alpha Ember Nine EDP 100ml" on shop-c.test:
    house_not_known; with Testoil Works known: brand_not_in_title."""
    rule_r38(monkeypatch, caplog, _mod())


def test_r39_no_house_copy(monkeypatch, caplog):
    """R39: only "Testoil Works / Ember Nine EDP 100ml": house_not_known; with rule (d) met:
    brand_not_in_title."""
    rule_r39(monkeypatch, caplog, _mod())


def test_r40_rule_b_other_house_in_title_or_slug(monkeypatch, caplog):
    """R40: another known house in the title; the same phrase only in the slug:
    title_names_other_house x2."""
    rule_r40(monkeypatch, caplog, _mod())


def test_r41_rule_a_named_house_not_stored(monkeypatch, caplog):
    """R41: RAW names Known, the store holds only Alpha's row: named_house_not_stored."""
    rule_r41(monkeypatch, caplog, _mod())


def test_r42_rule_d_house_not_known(monkeypatch, caplog):
    """R42: only Alpha rows (not known), title, slug and own-shop label naming the house:
    house_not_known."""
    rule_r42(monkeypatch, caplog, _mod())


def test_r43_parser_guess_is_not_named(monkeypatch, caplog):
    """R43: parser brand Known (not typed), the store holds Known and Beta: house_ambiguous."""
    rule_r43(monkeypatch, caplog, _mod())


def test_r44_parsed_size_never_stands_for_the_users(monkeypatch, caplog):
    """R44: RAW without size (parsed variant 100ml): asked_no_size; with 100ml in RAW:
    asked_no_concentration."""
    rule_r44(monkeypatch, caplog, _mod())


def test_r45_head_rule_only_with_a_place_tail(monkeypatch, caplog):
    """R45: "Testhouse - Testland" with "Testhouse": served; "Testhouse - Alpha" and
    "Testhouse - Beta": house_ambiguous."""
    rule_r45(monkeypatch, caplog, _mod())


def test_r54_counterfeit_title(monkeypatch, caplog):
    """R54: a stored title with a counterfeit keyword: counterfeit."""
    rule_r54(monkeypatch, caplog, _mod())


def test_r55_first_serve_never_read_nor_touched(monkeypatch, caplog):
    """R55: no first-serve switch name, reader or kb_serve import in the module; with both
    switches on, a _cache_source "kb" price is untouched."""
    rule_r55(monkeypatch, caplog, _mod())


def test_r57_one_environment_name_and_switch_free_match(monkeypatch, caplog):
    """R57: exactly the module's eight environment literals and eight reads (its own switches);
    identical results with the empty-fix and the exact-gate switches each unset and "true"."""
    rule_r57(monkeypatch, caplog, _mod())


def test_r59_rule_e_core_not_typed(monkeypatch, caplog):
    """R59: one text without " vs "; the model's name "Ember Nine": asked_core_not_typed; with
    "Ember" the row is judged by the other rules."""
    rule_r59(monkeypatch, caplog, _mod())


def test_r60_hidden_listing_price_is_eligible(monkeypatch, caplog):
    """R60: a converted price on a listing address (the builder's predicate False with
    guard_rejected non_pdp_url): eligible; filled with F's offer."""
    rule_r60(monkeypatch, caplog, _mod())


def test_r61_shown_converted_price_never_touched(monkeypatch, caplog):
    """R61: a converted price on a product page that the builder shows: not eligible;
    untouched byte-equal; no query."""
    rule_r61(monkeypatch, caplog, _mod())


def test_r62_same_shop_hidden_price_refuses(monkeypatch, caplog):
    """R62: the hidden live price is on F's shop, out of stock: live_refused_same_shop."""
    rule_r62(monkeypatch, caplog, _mod())


def test_r63_prescoring_pend(monkeypatch, caplog):
    """R63: a pre-scoring pend non_pdp_url: eligible and filled; out_of_stock: live_out_of_stock."""
    rule_r63(monkeypatch, caplog, _mod())


def test_r64_region_guard_pend(monkeypatch, caplog):
    """R64: a region-guard pend: eligible and filled."""
    rule_r64(monkeypatch, caplog, _mod())


def test_r65_fairness_pend_not_eligible(monkeypatch, caplog):
    """R65: a size_mismatch pend from the reconcile: guard_pended; untouched (Q17 ruled; with the
    SV0b switch ENABLE_SV0_SIZE_PEND unset)."""
    rule_r65(monkeypatch, caplog, _mod())


def test_r66_eligibility_check_leaves_the_dict(monkeypatch, caplog):
    """R66: after the eligibility call the slot's price dict is byte-equal (no guard_rejected)."""
    rule_r66(monkeypatch, caplog, _mod())


def test_r67_own_shop_meets_rule_c(monkeypatch, caplog):
    """R67: no house in title or address, shop testhousealpha.example for Alpha: served."""
    rule_r67(monkeypatch, caplog, _mod())


def test_r68_label_contains_is_not_equal(monkeypatch, caplog):
    """R68: shop testhousealphashop.example: brand_not_in_title."""
    rule_r68(monkeypatch, caplog, _mod())


def test_r69_label_hyphens_dropped(monkeypatch, caplog):
    """R69: shop testhouse-alpha.example: served."""
    rule_r69(monkeypatch, caplog, _mod())


def test_r70_generic_second_level_and_www(monkeypatch, caplog):
    """R70: testhousealpha.co.zz for Alpha; www.testhouseknown.example for Known: served x2."""
    rule_r70(monkeypatch, caplog, _mod())


def test_r71_another_houses_shop(monkeypatch, caplog):
    """R71: Alpha's row on testhousebeta.example: brand_not_in_title."""
    rule_r71(monkeypatch, caplog, _mod())


def test_r72_internationalised_label_never_matches(monkeypatch, caplog):
    """R72: xn--testhousealpha.example: brand_not_in_title."""
    rule_r72(monkeypatch, caplog, _mod())


def test_r73_one_word_core_on_the_houses_shop(monkeypatch, caplog):
    """R73: RAW "Ember EDP 100ml", only Known's row, the offer on its own shop: served."""
    rule_r73(monkeypatch, caplog, _mod())


def test_r74_one_word_used_by_another_house(monkeypatch, caplog):
    """R74: as R73 plus a Beta name holding the word: asked_core_short."""
    rule_r74(monkeypatch, caplog, _mod())


def test_r75_one_word_overflow(monkeypatch, caplog):
    """R75: Q1 returns 51 rows for the word: too_many."""
    rule_r75(monkeypatch, caplog, _mod())


def test_r76_one_word_off_the_houses_shop(monkeypatch, caplog):
    """R76: as R73 with the offer on shop-a.example: asked_core_short."""
    rule_r76(monkeypatch, caplog, _mod())


def test_r77_one_word_house_not_known(monkeypatch, caplog):
    """R77: as R73 with Known not on the lists: house_not_known."""
    rule_r77(monkeypatch, caplog, _mod())


def test_r78_three_letter_word(monkeypatch, caplog):
    """R78: RAW "Emb EDP 100ml": asked_core_short."""
    rule_r78(monkeypatch, caplog, _mod())


def test_r81_rule_f_swapped_order(monkeypatch, caplog):
    """R81: the model's order swapped: both raw_slot_mismatch; the typed order: both served."""
    rule_r81(monkeypatch, caplog, _mod())


def test_r82_rule_f_core_equality_not_subset(monkeypatch, caplog):
    """R82: "ember nine" vs "ember" swapped: both slots raw_slot_mismatch."""
    rule_r82(monkeypatch, caplog, _mod())


def test_r83_rule_f_audience(monkeypatch, caplog):
    """R83: (a) swapped: both raw_slot_mismatch; (b) a dropped men's word; (c) an added men's
    word on its own query: raw_slot_mismatch; (d) each slot its own word: both served."""
    rule_r83(monkeypatch, caplog, _mod())


def test_r84_rule_f_house_in_brand_only(monkeypatch, caplog):
    """R84: the house in brand only, swapped: both raw_slot_mismatch; typed order: both served."""
    rule_r84(monkeypatch, caplog, _mod())


# ---------------------------------------------------------------------------
# fix round B1: the rows R85 onward (spec 0e)
# ---------------------------------------------------------------------------

def _u(host, slug):
    return "https://" + host + "/products/" + slug


TESTOUD_X = "Testoud Wood Smoke EDP 100ml"
TESTOUD_Y = "Testhouse Known Testoud Wood Smoke EDP 100ml"


def _r85_store(with_y=True, x_name=TESTOUD_X):
    s = Store()
    s.item("Testoud", x_name, pid="fragrances|testoud|wood-smoke|EDP",
           url=_u(HOST_A, x_name.lower().replace(" ", "-")), host=HOST_A, amount=12.0)
    if with_y:
        s.item(KNOWN, TESTOUD_Y, pid="fragrances|known+testhouse|testoud-wood-smoke|EDP",
               url=_u(HOST_B, "testhouse-known-testoud-wood-smoke-edp-100ml"), host=HOST_B, amount=30.0)
    return s


def rule_r85(mp, caplog, mod):
    out = _run(mp, caplog, mod, _r85_store(), extra=(KNOWN,), **_no_house(TESTOUD_X))
    assert out.r0 == "house_ambiguous" and out.pd[0]["price"] is None, out.lines
    ask_y = "Testhouse Known Testoud Wood Smoke EDP 100ml"
    out = _run(mp, caplog, mod, _r85_store(), extra=(KNOWN,), **_no_house(ask_y))
    assert out.r0 == "house_ambiguous" and out.pd[0]["price"] is None, out.lines
    out = _run(mp, caplog, mod, _r85_store(with_y=False), extra=(KNOWN,), **_no_house(TESTOUD_X))
    url = _u(HOST_A, "testoud-wood-smoke-edp-100ml")
    _served(out, 0, _price_f(amount=12.0, url=url, title=TESTOUD_X))
    one = "Testoud Wood EDP 100ml"
    out = _run(mp, caplog, mod, _r85_store(with_y=False, x_name=one), extra=(KNOWN,), **_no_house(one))
    assert out.r0 == "asked_core_short" and out.pd[0]["price"] is None, out.lines
    # the user names Known (typed, on the lists); "Testhouse"'s row fits the same text read
    # as the house "Testhouse" and the name "Known Ember Nine": two readings, two houses
    store = Store()
    _known_item(store)
    store.item("Testhouse", "Testhouse Known Ember Nine EDP 100ml", pid="fragrances|testhouse|known-ember-nine|EDP",
               url=_u(HOST_B, "testhouse-known-ember-nine-edp-100ml"), host=HOST_B, amount=31.0)
    ask = "Testhouse Known Ember Nine EDP 100ml"
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), **_no_house(ask))
    assert out.r0 == "house_ambiguous" and out.pd[0]["price"] is None, out.lines


def rule_r86(mp, caplog, mod):
    mp.setenv("ENABLE_EXACT_PRICE_GATE", "false")
    out = _run(mp, caplog, mod, _store_f(name="Testhouse Alpha Ember Nine Eau de Parfum 50ml"))
    assert out.r0 == "title_size" and out.pd[0]["price"] is None, out.lines
    mp.delenv("ENABLE_EXACT_PRICE_GATE", raising=False)
    store = Store()
    store.product(F_ID, BRAND_A, "Testhouse Alpha Ember Nine Eau de Parfum 50ml")
    v50, v100 = store.variant(F_ID, size=50), store.variant(F_ID, size=100)
    store.offer(v50, HOST_A, _u(HOST_A, "testhouse-alpha-ember-nine-edp-50ml"), amount=19.0)
    store.offer(v100, HOST_A, F_URL, amount=38.0)
    query = "testhouse alpha ember nine edp 100ml vs quiet harbour edp 100ml"
    products = [_prod("Ember Nine", brand=BRAND_A, variant="EDP", search_query="testhouse alpha ember nine edp",
                      explicit=False), _vision()]
    out = _run(mp, caplog, mod, store, pd=[_pd("Testhouse Alpha Ember Nine EDP"), _pd(OTHER)], products=products,
               explicit_pair=None, query=query)
    assert out.r0 == "title_size" and out.pd[0]["price"] is None, out.lines
    out = _run(mp, caplog, mod, _store_f(name="Testhouse Alpha Ember Nine Eau de Parfum 50ml 100ml"))
    assert out.r0 == "title_size" and out.pd[0]["price"] is None, out.lines
    bare = "Testhouse Alpha Ember Nine Eau de Parfum"
    out = _run(mp, caplog, mod, _store_f(name=bare))
    _served(out, 0, _price_f(title=bare))


EDT_KNOWN = "Testhouse Known Ember Nine EDT 100ml"


def rule_r87(mp, caplog, mod):
    def store():
        s = Store()
        _known_item(s)
        s.item(KNOWN, EDT_KNOWN, pid="fragrances|known+testhouse|ember-nine|EDT", conc="EDT", host=HOST_B,
               url=_u(HOST_B, "testhouse-known-ember-nine-edt-100ml"), amount=21.0)
        return s
    query = "ember nine edp 100ml vs ember nine edt 100ml"
    swapped = [_parsed("Ember Nine", "EDT 100ml"), _parsed("Ember Nine", "EDP 100ml")]
    out = _two(mp, caplog, mod, store(), query, swapped, extra=(KNOWN,))
    assert out.reasons() == ("asked_conc_ambiguous", "asked_conc_ambiguous"), out.lines
    kept = [_parsed("Ember Nine", "EDP 100ml"), _parsed("Ember Nine", "EDT 100ml")]
    out = _two(mp, caplog, mod, store(), query, kept, extra=(KNOWN,))
    assert out.reasons() == ("served", "served"), out.lines
    assert out.pd[0]["price"]["title"] == EMBER9_KNOWN and out.pd[1]["price"]["title"] == EDT_KNOWN


def rule_r88(mp, caplog, mod):
    def store():
        s = Store()
        s.product(KNOWN_ID, KNOWN, "Testhouse Known Ember Nine EDP")
        v50, v100 = s.variant(KNOWN_ID, size=50), s.variant(KNOWN_ID, size=100)
        s.offer(v50, HOST_A, _u(HOST_A, "testhouse-known-ember-nine-edp-50ml"), amount=15.0)
        s.offer(v100, HOST_A, _u(HOST_A, "testhouse-known-ember-nine-edp-100ml"), amount=25.0)
        return s
    query = "ember nine edp 50ml vs ember nine edp 100ml"
    swapped = [_parsed("Ember Nine", "EDP 100ml"), _parsed("Ember Nine", "EDP 50ml")]
    out = _two(mp, caplog, mod, store(), query, swapped, extra=(KNOWN,))
    assert out.reasons() == ("asked_size_ambiguous", "asked_size_ambiguous"), out.lines
    kept = [_parsed("Ember Nine", "EDP 50ml"), _parsed("Ember Nine", "EDP 100ml")]
    out = _two(mp, caplog, mod, store(), query, kept, extra=(KNOWN,))
    assert out.reasons() == ("served", "served"), out.lines
    assert (out.pd[0]["price"]["amount"], out.pd[1]["price"]["amount"]) == (15.0, 25.0)


def rule_r89(mp, caplog, mod):
    store = Store()
    store.item("Testhouse", "Testhouse Ember Nine EDP 100ml", pid="fragrances|testhouse|ember-nine|EDP",
               url=_u(HOST_A, "testhouse-ember-nine-edp-100ml"))
    out = _run(mp, caplog, mod, store, extra=(BRAND_A,))
    assert out.r0 == "named_house_not_stored" and out.pd[0]["price"] is None, out.lines


def rule_r90(mp, caplog, mod):
    query = "ember nine edp 100ml vs quiet harbour edp 100ml vs ember edp 100ml"
    products = [_parsed("Ember Nine"), _parsed("Quiet Harbour")]
    store = Store()
    _known_item(store)
    out = _two(mp, caplog, mod, store, query, products, extra=(KNOWN,))
    assert out.reasons() == ("query_ambiguous", "query_ambiguous"), out.lines
    assert out.client.queries == [] and out.pd[0]["price"] is None


def rule_r92(mp, caplog, mod):
    out = _run(mp, caplog, mod, _store_f(vconc="EDT"))
    assert out.r0 == "conc_mismatch" and out.pd[0]["price"] is None, out.lines


def rule_r93(mp, caplog, mod):
    out = _run(mp, caplog, mod, _store_f(name="Testhouse Alpha Ember Nine Eau de Toilette 100ml"))
    assert out.r0 == "conc_mismatch" and out.pd[0]["price"] is None, out.lines


def rule_r95(mp, caplog, mod):
    for host in ("m." + HOST_A, "shop-a.test"):
        live = {"amount": 30.0, "currency": "BHD", "source_method": "page_scrape",
                "url": _u(host, "testhouse-alpha-ember-nine-edp-100ml"), "title": F_NAME, "retailer": host,
                "in_stock": False}
        assert not _showable(ASK_A, live)
        pd = [_pd(ASK_A, price=copy.deepcopy(live), best_price=30.0, retailer=host), _pd(OTHER)]
        before = _snap(pd[0])
        out = _run(mp, caplog, mod, _store_f(), pd=pd)
        assert out.r0 == "live_refused_same_shop", (host, out.lines)
        _untouched(out, 0, before)


def rule_r97(mp, caplog, mod):
    store = _c4_store()
    store.product("fragrances|blank|ember-other|EDP", "", "Ember Other EDP 100ml")
    out = _run(mp, caplog, mod, store, extra=(KNOWN,), **_no_house("Ember EDP 100ml"))
    assert out.r0 == "asked_core_short" and out.pd[0]["price"] is None, out.lines


def rule_r98(mp, caplog, mod):
    for brand, ask in (("Parfum", "Ember Nine Eau de Parfum 100ml"), ("Perfume", "Ember Nine Perfume EDP 100ml")):
        store = Store()
        store.item(brand, "Ember Nine EDP 100ml", pid="fragrances|%s|ember-nine|EDP" % brand.lower(),
                   url=_u(HOST_A, "ember-nine-edp-100ml"))
        out = _run(mp, caplog, mod, store, **_no_house(ask))
        assert out.r0 == "house_not_known" and out.pd[0]["price"] is None, (brand, out.lines)


def rule_r99(mp, caplog, mod):
    held = {"amount": 30.0, "currency": "BHD", "source_method": "page_scrape", "url": F_URL, "title": F_NAME,
            "retailer": HOST_A, "in_stock": True}
    pd = [_pd(ASK_A, price=None, _p2_shown_price=held), _pd(OTHER)]
    before = _snap(pd[0])
    out = _run(mp, caplog, mod, _store_f(), pd=pd)
    assert out.r0 == "guard_pended", out.lines
    _untouched(out, 0, before)
    assert out.client.queries == []


def rule_r100(mp, caplog, mod):
    ask = "Ember Nine Gift Set EDP 100ml"
    store = Store()
    store.item("Gift", ask, pid="fragrances|gift|ember-nine-gift-set|EDP",
               url=_u(HOST_A, "ember-nine-gift-set-edp-100ml"))
    out = _run(mp, caplog, mod, store, **_no_house(ask))
    assert out.r0 == "house_not_known" and out.pd[0]["price"] is None, out.lines


def test_r100_pack_word_brand_never_names(monkeypatch, caplog):
    """R100: a stored brand made of a pack word ("Gift") that the user typed ("Ember Nine Gift
    Set EDP 100ml") does not name its row: house_not_known."""
    rule_r100(monkeypatch, caplog, _mod())


def test_r98_padding_brand_never_names(monkeypatch, caplog):
    """R98: a stored brand made of a concentration or padding word ("Parfum", "Perfume")
    standing in the user's text does not name its row: house_not_known x2."""
    rule_r98(monkeypatch, caplog, _mod())


def test_r99_fairness_stash_not_eligible(monkeypatch, caplog):
    """R99: the product holds the fairness step's stashed live price: guard_pended; untouched."""
    rule_r99(monkeypatch, caplog, _mod())


def test_r85_two_readings_two_houses(monkeypatch, caplog):
    """R85: "Testoud Wood Smoke" (a house on no list) where Known's "Testoud Wood Smoke" fits
    the same text under its own brand: house_ambiguous; the mirror (Known typed, Testoud's
    row named by its stored brand): house_ambiguous; Known's row removed: served; a one-word
    core named only by a stored brand off the house's shop: asked_core_short; Known typed
    while "Testhouse"'s row reads the same text as its own product: house_ambiguous."""
    rule_r85(monkeypatch, caplog, _mod())


def test_r86_title_size(monkeypatch, caplog):
    """R86: a stored title naming 50 ml for an asked 100 ml (exact gate "false"; and a parse
    with no size): title_size x2; a title naming 50 ml and 100 ml: title_size; no size: served."""
    rule_r86(monkeypatch, caplog, _mod())


def test_r87_rule_f_concentration_swap(monkeypatch, caplog):
    """R87: "ember nine edp 100ml vs ember nine edt 100ml" swapped: both asked_conc_ambiguous;
    the typed order: both served."""
    rule_r87(monkeypatch, caplog, _mod())


def test_r88_rule_f_size_swap(monkeypatch, caplog):
    """R88: "ember nine edp 50ml vs ember nine edp 100ml" swapped: both asked_size_ambiguous;
    the typed order: both served."""
    rule_r88(monkeypatch, caplog, _mod())


def test_r89_shorter_named_house_never_carries_a_named_house(monkeypatch, caplog):
    """R89: Alpha known and typed, the store holds only "Testhouse / Testhouse Ember Nine":
    named_house_not_stored."""
    rule_r89(monkeypatch, caplog, _mod())


def test_r90_second_vs_refused(monkeypatch, caplog):
    """R90: a text with a second " vs ": query_ambiguous for both slots; no read."""
    rule_r90(monkeypatch, caplog, _mod())


def test_r92_variant_concentration(monkeypatch, caplog):
    """R92: the variant's concentration EDT under an EDP row: conc_mismatch."""
    rule_r92(monkeypatch, caplog, _mod())


def test_r93_title_concentration_beside_an_equal_column(monkeypatch, caplog):
    """R93: column EDP, title "Eau de Toilette": conc_mismatch."""
    rule_r93(monkeypatch, caplog, _mod())


def test_r95_same_shop_subdomain_and_label(monkeypatch, caplog):
    """R95: the hidden live price on a subdomain of F's shop; on a host with F's shop label:
    live_refused_same_shop x2."""
    rule_r95(monkeypatch, caplog, _mod())


def test_r97_malformed_row_fails_the_one_word_test(monkeypatch, caplog):
    """R97: R73 plus a malformed product row (empty brand) holding the word: asked_core_short."""
    rule_r97(monkeypatch, caplog, _mod())
