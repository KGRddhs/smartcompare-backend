"""SV0 STORED PRICE: the seam rows (spec SV0 section 4, file "seam"; part 2 of section 6).

These rows drive the comparison service's two entries (REST compare_from_text and the
stream compare_from_text_streaming) through the FY25 faked pipeline of
tests/test_s81_s18_kb_first_serve.py (copied here with invented identities, never
imported); the fairness-reconcile fake is the last hook before the pre-scoring guards and
the SV0 step and sets each slot's price. A spy around the module's fill_missing_prices
keeps before / after copies of product_data. C01 replays the S81-18 golden through that
file's own helpers (by import, at call time) with the SV0 switch off; C01 and C02 are the
CONTROL rows and pass at MAIN (no module, no seam lines). The module is reached through
``_mod()`` inside each RED row. Every live leg is a fake; fire-and-forget work is closed;
no socket, no database.

Rule P: invented houses, names and hosts (.example / .test). Hygiene: pure ASCII, LF.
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
    "ENABLE_SYNC_DB_OFFLOAD", "ENABLE_SV0_SIZE_PEND", "ENABLE_SV0_MARKET_BOUND",
    "ENABLE_SV0_READ_TIME",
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
# the seam harness: the FY25 faked compare of tests/test_s81_s18_kb_first_serve.py,
# copied (never imported) with invented identities; the S81-18 golden of C01 is
# replayed through that file's own helpers.
# ---------------------------------------------------------------------------

S18_NAME = "tests.test_s81_s18_kb_first_serve"
SEAM_CLEARED_ENV = (
    "ENABLE_VERDICT_CACHE_LOG", "KB_FIRST_SERVE_TIMEOUT_SECONDS", "KB_FIRST_SERVE_MAX_ASOF_DAYS",
    "VERDICT_CACHE_LOG_MAX_KEYS", "OPENAI_MODEL_VERDICT", "ENABLE_KB_INGEST", "ENABLE_FIELD_STATUS_METADATA",
    "KB_INGEST_GAP_MAX", "ENABLE_LIVE_ROBOTS_REGISTRY", "ENABLE_LIVE_ROBOTS_HEALTH_FLUSH",
    "ENABLE_PARSE_PRESPLIT", "ENABLE_PARSE_BUDGET", "PARSE_TIMEOUT_SECONDS",
    "ENABLE_UNIFIED_SEARCH_BOUND", "UNIFIED_SEARCH_TIMEOUT_SECONDS",
    "ENABLE_PHASE2_RESIDUAL_GUARD", "PHASE2_MIN_RESIDUAL_SECONDS", "DEBUG_STAGE_TIMINGS",
    "ENABLE_FULL_STREAM_DEADLINE", "ENABLE_RESULT_STATUS_METADATA", "ENABLE_LLM_LEDGER_V2",
    "ENABLE_LLM_SPEND_BREAKER", "ENABLE_ANTHROPIC_TEXT", "ENABLE_ANTHROPIC_VISION",
    "ENABLE_ANTHROPIC_VERDICT", "ENABLE_ANTHROPIC_CRITIC", "ENABLE_ANTHROPIC_MODERATION",
    "ENABLE_SONNET_ESCALATION", "ENABLE_OPENAI_PRE_V3", "ENABLE_FRAGRANCE_ONLY_GATE",
    "ENABLE_JSONLD_RATING", "ENABLE_IMAGE_PIPELINE_V2", "ENABLE_PREVERDICT_DISCONNECT_ABORT",
    "ENABLE_TIER_FILL_RESIDUAL_GUARD", "ENABLE_ALL_TIMEOUT_CAP_AS_TIMEOUT", "ENABLE_REQUEST_CONTEXT_HEADERS",
    "ENABLE_PAID_ROUTE_METERING", "ENABLE_COMPARE_AUTH_REQUIRED", "ENABLE_SEARCH_LOG_TRUTH",
    "ENABLE_COMPARISON_ID_ECHO", "ENABLE_ANON_USAGE_GATE", "ENABLE_CAMERA_FAILURE_ENVELOPE",
    "ENABLE_VISION_IDENTITY_V2", "ENABLE_DEVICE_DAILY_QUOTA", "ENABLE_RIYADH_RESET",
    "ENABLE_ARABIC_VERDICT_OUTPUT", "ENABLE_RESULT_GATE", "ENABLE_PRICE_NOT_LOST", "ENABLE_PRODUCT_RESOLVER",
    "ENABLE_SV0_SIZE_PEND", "ENABLE_SV0_MARKET_BOUND", "ENABLE_SV0_READ_TIME",
)
OFF_SPELLINGS = [None, "", "false", "0", "off", "no", "garbage"]
OFF_IDS = ["unset", "empty", "false", "zero", "off", "no", "garbage"]
LEGS = ("_get_price", "_get_specs", "_get_reviews", "_get_verified_rating", "_smart_fallback_extract",
        "search_web", "get_product_image_url", "tier2_fill_non_negotiables", "tier3_synthesize_non_negotiables")
VOLATILE = frozenset({"elapsed_ms", "elapsed_seconds", "timestamp", "generated_at", "created_at", "started_at",
                      "cached_at", "fetched_at", "at", "stage_timings_ms", "orchestrator_timings_ms", "request_id"})
USAGE = {"prompt_tokens": 100, "completion_tokens": 50}

BETA = "Testhouse Beta"
BETA_ID = "fragrances|beta+testhouse|quiet-harbour|EDP"
BETA_NAME = "Testhouse Beta Quiet Harbour Eau de Parfum"  # no size: the 50 ml variant shares it
BETA_URL = "https://" + HOST_B + "/products/testhouse-beta-quiet-harbour-edp-100ml"
BETA50_URL = "https://" + HOST_B + "/products/testhouse-beta-quiet-harbour-edp-50ml"
LIVE_HOST = "live-shop.example"
S_QUERY = "Testhouse Alpha Ember Nine EDP 100ml vs Testhouse Beta Quiet Harbour EDP 100ml"
S_QUERY_50 = "Testhouse Alpha Ember Nine EDP 100ml vs Testhouse Beta Quiet Harbour EDP 50ml"


def _parsed_pair(size1="100ml"):
    return {"products": [
        {"brand": BRAND_A, "name": "Ember Nine Eau de Parfum 100ml", "variant": None, "category": "fragrances",
         "search_query": "Testhouse Alpha Ember Nine Eau de Parfum 100ml"},
        {"brand": BETA, "name": "Quiet Harbour Eau de Parfum " + size1, "variant": None, "category": "fragrances",
         "search_query": "Testhouse Beta Quiet Harbour Eau de Parfum " + size1},
    ], "comparison_type": "value"}


VISION_PAIR = [{"brand": BRAND_A, "name": "Ember Nine Eau de Parfum 100ml"},
               {"brand": BETA, "name": "Quiet Harbour Eau de Parfum 100ml"}]


def _live(brand_text, amount, slug):
    return {"amount": amount, "currency": "BHD", "estimated": False, "source_method": "page_scrape",
            "retailer": LIVE_HOST, "url": "https://" + LIVE_HOST + "/products/" + slug,
            "title": brand_text, "in_stock": True}


LIVE0 = _live(F_NAME, 44.0, "testhouse-alpha-ember-nine-edp-100ml")
LIVE1 = _live(BETA_NAME, 41.0, "testhouse-beta-quiet-harbour-edp-100ml")
KEEP = object()


@pytest.fixture(autouse=True)
def _seam_env(monkeypatch):
    for name in SEAM_CLEARED_ENV:
        monkeypatch.delenv(name, raising=False)
    yield


def _seam_store():
    store = _store_f()
    store.item(BETA, BETA_NAME, pid=BETA_ID, url=BETA_URL, host=HOST_B, amount=33.0)
    vid50 = store.variant(BETA_ID, size=50)
    store.offer(vid50, HOST_B, BETA50_URL, amount=19.0)
    return store


def _install(mp, svc, state):
    import app.services.structured_comparison_service as scs
    from app.services import audit_service as _audit
    from app.services import content_safety_service as _cs
    from app.services import scoring_service as _ss

    calls = state.setdefault("calls", {k: [] for k in LEGS})
    parsed = state.get("parsed") or _parsed_pair()

    def _rec(name, args):
        calls[name].append([str(a)[:80] for a in args[:2]])

    async def _parse(query):
        return json.loads(json.dumps(parsed)), dict(USAGE)

    async def _gen(*_a, **_k):
        return ({"winner_index": 0, "winner_declaration": "Testhouse Alpha wins", "winner_reason": "longevity",
                 "verdict": "v", "pros": {}, "cons": {}}, {"prompt_tokens": 7, "completion_tokens": 3})

    async def _cat_llm(*_a, **_k):
        return "fragrances"

    async def _search(query, num_results=10, **kwargs):
        _rec("search_web", [query])
        return {"organic": [{"title": "T " + query[:20], "link": "https://reviews.example/a",
                             "snippet": "eau de parfum woody longevity 8 hours"}]}

    async def _specs(*a, **_k):
        _rec("_get_specs", a)
        return {"concentration": "Eau de Parfum", "scent_family": "amber", "longevity": "8 hours"}

    async def _price(*a, **_k):
        _rec("_get_price", a)
        text = " ".join(str(x) for x in a[:3])
        return copy.deepcopy(LIVE1 if BETA in text else LIVE0)

    async def _reviews(*a, **_k):
        _rec("_get_reviews", a)
        return {"highlights": ["good"], "summary": "ok"}

    async def _rating(*a, **_k):
        _rec("_get_verified_rating", a)
        return {"rating": 4.5, "review_count": 10, "rating_verified": True,
                "rating_source": {"name": "reviews", "url": "https://reviews.example/r"}}

    async def _fallback(*a, **_k):
        _rec("_smart_fallback_extract", a)
        return {}

    async def _tier2(*a, **k):
        _rec("tier2_fill_non_negotiables", [k.get("brand"), k.get("name")])
        return {}

    async def _tier3(*a, **k):
        _rec("tier3_synthesize_non_negotiables", [k.get("brand"), k.get("name")])
        return {}

    async def _image(*a, **_k):
        _rec("get_product_image_url", a)
        return None

    async def _moderate(_self, _text):
        return _cs.SafetyResult(allowed=True)

    def _reconcile(product_data, query, category, candidates_by_name=None, **kw):
        # the last hook before the pre-scoring guards and the SV0 step: set each slot's price
        for i, value in enumerate(state.get("prices") or ()):
            if value is KEEP:
                continue
            pd = product_data[i]
            pd["price"] = copy.deepcopy(value)
            pd["best_price"] = value.get("amount") if isinstance(value, dict) else None
            pd["retailer"] = value.get("retailer") if isinstance(value, dict) else None
        return None

    async def _blocked_log(*_a, **_k):
        return None

    async def _no_profile(*_a, **_k):
        return None

    async def _demo(*_a, **_k):
        return None

    def _ff(coro, label=None, *a, **k):
        state.setdefault("ff", []).append(label)
        close = getattr(coro, "close", None)
        if callable(close):
            close()

    async def _persist(_self, cache_key, price_obj, *a, **k):
        state.setdefault("persisted", []).append(copy.deepcopy(price_obj))

    mp.setattr(_audit, "log_content_blocked", _blocked_log)
    mp.setattr(_cs.ContentSafetyService, "moderate_output", _moderate)
    mp.setattr(scs, "parse_product_query", _parse)
    mp.setattr(scs, "generate_comparison", _gen)
    mp.setattr(scs, "reconcile_pair_fairness", _reconcile)
    mp.setattr(scs, "classify_category_llm", _cat_llm)
    mp.setattr(scs, "get_scoring_service", lambda: _ss.ScoringService())
    mp.setattr(scs, "search_web", _search)
    mp.setattr(scs, "tier2_fill_non_negotiables", _tier2)
    mp.setattr(scs, "tier3_synthesize_non_negotiables", _tier3)
    mp.setattr(scs, "collect_retailer_ratings", lambda *a, **k: [])
    mp.setattr(scs, "get_product_image_url", _image)
    mp.setattr(scs, "get_user_demographics", _demo)
    mp.setattr(scs, "_fire_and_forget", _ff)
    mp.setattr(scs.StructuredComparisonService, "_persist_genuine_price", _persist)
    svc._get_specs = _specs
    svc._get_price = _price
    svc._get_reviews = _reviews
    svc._get_verified_rating = _rating
    svc._smart_fallback_extract = _fallback
    svc._fetch_behavior_profile = _no_profile
    return calls


async def _drive(mp, kind, state, query, kwargs):
    import app.services.structured_comparison_service as scs

    mp.setattr(scs, "STREAM_HARD_CAP_SECONDS", 30.0)
    svc = scs.StructuredComparisonService()
    state["svc"] = svc
    _install(mp, svc, state)
    if kind == "rest":
        return await asyncio.wait_for(svc.compare_from_text(query, region="bahrain", nocache=True, **kwargs), 60)
    events = []

    async def _drain():
        async for event in svc.compare_from_text_streaming(query, region="bahrain", nocache=True, **kwargs):
            events.append(list(event))
    await asyncio.wait_for(_drain(), 60)
    return events


def _compare(mp, kind, *, state, query=S_QUERY, vision=None):
    kwargs = {}
    if vision:
        kwargs["vision_products"] = copy.deepcopy(vision)
    return asyncio.run(_drive(mp, kind, state, query, kwargs))


def _normalize(obj):
    if isinstance(obj, dict):
        return {str(k): _normalize(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, (list, tuple)):
        return [_normalize(v) for v in obj]
    if isinstance(obj, float):
        return repr(obj)
    return obj


def _complete(events):
    for kind, payload in events:
        if kind == "complete":
            return payload
    raise AssertionError("no complete event: %r" % ([e[0] for e in events],))


def _event(events, name):
    for kind, payload in events:
        if kind == name:
            return payload
    raise AssertionError("no %s event: %r" % (name, [e[0] for e in events]))


def _sv0_lines(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("[SV0]")]


def _seam_on(mp, mod, state, *, switch="true", store=None, residual=20.0):
    """The SV0 seams for a driven compare: the fake client, the fixed _now, a _monotonic
    that leaves ``residual`` seconds before the compare's own recorded deadline, and a spy
    around fill_missing_prices (before / after copies of product_data and the keywords)."""
    if switch is None:
        mp.delenv(SWITCH, raising=False)
    else:
        mp.setenv(SWITCH, switch)
    mp.setattr(mod, "SV0_EXTRA_HOUSES", ())
    client = FakeClient(store if store is not None else _seam_store())
    mp.setattr(mod, "_admin_client", lambda: client)
    mp.setattr(mod, "_now", lambda: NOW)
    mp.setattr(mod, "_monotonic", lambda: state["svc"]._compare_deadline - residual)
    spy = state.setdefault("spy", [])
    real = mod.fill_missing_prices

    async def _wrapped(product_data, products, **kw):
        entry = {"before": json.loads(_snap(product_data)), "kw": dict(kw)}
        spy.append(entry)
        await real(product_data, products, **kw)
        entry["after"] = json.loads(_snap(product_data))
    mp.setattr(mod, "fill_missing_prices", _wrapped)
    return client


def _public(price):
    return {k: v for k, v in price.items() if not k.startswith("_")}


SEAM_PRICE0 = _price_f()
BETA_PRICE = _price_f(amount=33.0, host=HOST_B, url=BETA_URL, title=BETA_NAME)


# ---------------------------------------------------------------------------
# the rule helpers
# ---------------------------------------------------------------------------

def rule_r31d(mp, caplog, mod):
    mp.setenv("ENABLE_FULL_STREAM_DEADLINE", "true")
    state = {"prices": [None, KEEP]}
    client = _seam_on(mp, mod, state, residual=1.4)
    caplog.set_level(logging.INFO)
    _compare(mp, "stream", state=state)
    spy = state["spy"]
    assert len(spy) == 1, spy
    assert spy[0]["kw"]["deadline"] == state["svc"]._compare_deadline, spy[0]["kw"]
    assert spy[0]["after"] == spy[0]["before"]
    lines = _sv0_lines(caplog)
    assert len(lines) == 1 and LINE.match(lines[0]).group(3) == "no_time", lines
    assert client.tables == []


def _r33_run(mp, caplog, mod, kind, gate):
    if gate is None:
        mp.delenv("ENABLE_EXACT_PRICE_GATE", raising=False)
    else:
        mp.setenv("ENABLE_EXACT_PRICE_GATE", gate)
    off_state = {"prices": [None, KEEP]}
    _seam_on(mp, mod, off_state, switch=None)
    off = _compare(mp, kind, state=off_state)
    state = {"prices": [None, KEEP]}
    _seam_on(mp, mod, state)
    caplog.set_level(logging.INFO)
    caplog.clear()
    on = _compare(mp, kind, state=state)
    spy = state["spy"]
    assert len(spy) == 1, "the seam called the step once"
    assert spy[0]["before"][0]["price"] is None
    assert spy[0]["after"][0]["price"] == SEAM_PRICE0, spy[0]["after"][0]["price"]
    assert spy[0]["after"][1] == spy[0]["before"][1]
    assert spy[0]["kw"]["region"] == "bahrain" and spy[0]["kw"]["category"] == "fragrances"
    lines = _sv0_lines(caplog)
    assert len(lines) == 1 and LINE.match(lines[0]).group(3) == "served", lines
    return off, on


def rule_r33(mp, caplog, mod):
    for gate in (None, "false"):
        off, on = _r33_run(mp, caplog, mod, "rest", gate)
        assert on.get("success") is True, str(on)[:300]
        got = on["products"][0]["price"]
        want = _public(SEAM_PRICE0) if gate is None else SEAM_PRICE0
        assert got == want, (gate, got)
        # slot 1: untouched by the step (the spy, byte for byte) and its price surface on the
        # wire equal to the switch-off run (scores that read both prices may move: the verdict
        # now sees slot 0's price)
        for key in ("price", "best_price", "currency", "retailer"):
            assert _normalize(on["products"][1].get(key)) == _normalize(off["products"][1].get(key)), (gate, key)


def rule_r34(mp, caplog, mod):
    off, on = _r33_run(mp, caplog, mod, "stream", None)
    prices = _event(on, "prices")["product_0"]["price"]
    complete = _complete(on)["products"][0]["price"]
    assert prices == complete == _public(SEAM_PRICE0), (prices, complete)
    assert _normalize(_event(on, "prices")["product_1"]) == _normalize(_event(off, "prices")["product_1"])
    for key in ("price", "best_price", "currency", "retailer"):
        assert _normalize(_complete(on)["products"][1].get(key)) == _normalize(_complete(off)["products"][1].get(key))


def rule_r35(mp, caplog, mod):
    from app.services import kb_ingest as ki
    from app.services import live_robots as lr

    mp.setenv("ENABLE_KB_INGEST", "true")
    mp.setenv("ENABLE_PRICE_NOT_LOST", "true")
    snaps = []
    real_build = ki.build_job

    def _build(*a, **k):
        snap = real_build(*a, **k)
        snaps.append(snap)
        return snap
    mp.setattr(ki, "build_job", _build)
    state = {"prices": [None, KEEP]}
    _seam_on(mp, mod, state)
    _compare(mp, "rest", state=state)
    spy = state["spy"]
    assert spy and spy[0]["after"][0]["price"] == SEAM_PRICE0
    stored = spy[0]["after"][0]["price"]
    assert ki._check_cached({}, stored) == "cached", "the store gate's cached rule refuses the stored price"
    assert not [p for p in state.get("persisted", []) if isinstance(p, dict) and p.get("_cache_source") == "kb"]
    assert not [p for p in state.get("persisted", []) if isinstance(p, dict) and p.get("amount") == 25.0]
    assert snaps, "the ingest tail built its job"

    class _KbQ:
        def __init__(self, client, table):
            self.client, self.table, self.op, self.payload = client, table, None, None

        def upsert(self, rows, **kw):
            self.op, self.payload = "upsert", copy.deepcopy(rows)
            return self

        def insert(self, rows, **kw):
            self.op, self.payload = "insert", copy.deepcopy(rows)
            return self

        def update(self, payload, **kw):
            self.op, self.payload = "update", copy.deepcopy(payload)
            return self

        def select(self, *a, **kw):
            self.op = self.op or "select"
            return self

        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            return lambda *a, **k: self

        def execute(self):
            self.client.ops.append({"table": self.table, "op": self.op, "payload": self.payload})
            rows = self.payload if isinstance(self.payload, list) else ([self.payload] if self.payload else [])
            return types.SimpleNamespace(data=[dict(r) for r in rows] if self.op in ("upsert", "insert") else [])

    class _KbC:
        def __init__(self):
            self.ops = []

        def table(self, name):
            return _KbQ(self, name)

    kbc = _KbC()
    record = {"state": "allow", "status": 200, "fetched_at": _z(NOW - timedelta(hours=1)),
              "next_reread": _z(NOW + timedelta(hours=23)), "crawl_delay": None, "origin": "https://" + HOST_A,
              "source": "robots_txt", "rules": {"qarenbot": [["allow", "/"]], "star": [["allow", "/"]]}, "probed": "/"}
    records = {HOST_A: {"host": HOST_A, "status": "live", "deny": False, "robots": record, "challenge": None}}
    mp.setattr(ki, "_now", lambda: NOW)
    mp.setattr(ki, "_admin_client", lambda: kbc)
    mp.setattr(lr, "records_snapshot", lambda: copy.deepcopy(records))
    mp.setattr(lr, "load_records_sync", lambda *_a, **_k: copy.deepcopy(records))
    ki.run_job(snaps[-1])
    offer_writes = [o for o in kbc.ops if o["table"] == "kb_offers" and o["op"] in ("upsert", "insert", "update")
                    and o["payload"]]
    flat = []
    for o in offer_writes:
        flat.extend(o["payload"] if isinstance(o["payload"], list) else [o["payload"]])
    assert not [r for r in flat if isinstance(r, dict) and r.get("merchant_id") == HOST_A], flat


def rule_r36(mp, caplog, mod):
    state = {}
    client = _seam_on(mp, mod, state)
    caplog.set_level(logging.INFO)
    _compare(mp, "rest", state=state, vision=VISION_PAIR)
    for entry in state["spy"]:
        assert entry["after"] == entry["before"]
    assert client.tables == [] and _sv0_lines(caplog) == []
    # the reason, on the entry itself: slot 0 a camera product, slot 1 eligible
    caplog.clear()
    out = _run(mp, caplog, mod, _store_f(), pd=[_pd(OTHER), _pd(ASK_A)],
               products=[_vision(OTHER), _prod(ASK_A)], explicit_pair=(OTHER, ASK_A))
    assert out.r0 == "vision" and out.pd[0]["price"] is None, out.lines


R37_CASES = (
    ("estimate", {"amount": 20.0, "currency": "BHD", "estimated": True, "source_method": "estimated",
                  "retailer": None, "url": None}, True),
    ("validation_rejected", {"amount": 0, "currency": "BHD", "estimated": False,
                             "source_method": "validation_rejected"}, False),
    ("size_mismatch", {"amount": None, "currency": "BHD", "unavailable": True, "reason": "size_mismatch",
                       "size": "100ml"}, False),
    ("converted_shown", {"amount": 30.0, "currency": "BHD", "source_method": "converted_usd",
                         "url": "https://" + HOST_B + "/products/testhouse-alpha-ember-nine-edp-100ml",
                         "title": F_NAME, "retailer": HOST_B, "in_stock": True}, False),
)


def rule_r37(mp, caplog, mod):
    for label, price, replaced in R37_CASES:
        state = {"prices": [price, KEEP]}
        _seam_on(mp, mod, state)
        _compare(mp, "rest", state=state)
        spy = state["spy"]
        assert len(spy) == 1, label
        assert spy[0]["before"][0]["price"] == price, (label, spy[0]["before"][0]["price"])
        if replaced:
            assert spy[0]["after"][0]["price"] == SEAM_PRICE0, label
        else:
            assert spy[0]["after"][0] == spy[0]["before"][0], label


def rule_r52(mp, caplog, mod):
    state = {"prices": [None, None], "parsed": _parsed_pair("50ml")}
    _seam_on(mp, mod, state)
    caplog.set_level(logging.INFO)
    _compare(mp, "rest", state=state, query=S_QUERY_50)
    after = state["spy"][0]["after"]
    assert after[0]["price"] == SEAM_PRICE0, after[0]["price"]
    want1 = _price_f(amount=19.0, host=HOST_B, url=BETA50_URL, title=BETA_NAME, size="50ml")
    assert after[1]["price"] == want1, after[1]["price"]
    lines = _sv0_lines(caplog)
    assert len(lines) == 1 and LINE.match(lines[0]).group(2) == "2", lines


def rule_r58(mp, caplog, mod):
    state = {"prices": [None, KEEP]}
    client = _seam_on(mp, mod, state)
    _compare(mp, "rest", state=state)
    spy = state["spy"]
    assert spy[0]["before"][1]["price"]["amount"] == LIVE1["amount"]
    assert spy[0]["after"][1] == spy[0]["before"][1]
    words = json.dumps(client.queries).lower()
    assert "harbour" not in words and "quiet" not in words and BETA_ID not in words, "slot 1 was never queried"
    assert spy[0]["after"][0]["price"] == SEAM_PRICE0


def _boom_recorders(mp, fired, clocks=True):
    from app.services import database_service

    class _Boom:
        def rpc(self, *a, **k):
            fired.append("rpc")
            raise AssertionError("SV0 OFF: rpc called")

        def table(self, *a, **k):
            fired.append("table")
            raise AssertionError("SV0 OFF: table called")

    mp.setattr(database_service, "get_admin_supabase_client", lambda *a, **k: _Boom())
    if _present(MOD):
        sv0 = importlib.import_module(MOD)
        mp.setattr(sv0, "_admin_client", lambda: _Boom(), raising=False)
        if not clocks:
            mp.setattr(sv0, "_now", lambda: NOW, raising=False)
            mp.setattr(sv0, "_monotonic", lambda: MONO, raising=False)
            return

        def _clock(*a, **k):
            fired.append("clock")
            raise AssertionError("SV0 OFF: the clock was read")
        mp.setattr(sv0, "_now", _clock, raising=False)
        mp.setattr(sv0, "_monotonic", _clock, raising=False)


def control_c01(mp, caplog, value):
    s18 = importlib.import_module(S18_NAME)
    for name in s18.CLEARED_ENV:
        mp.delenv(name, raising=False)
    if _present("app.services.kb_serve"):
        seen = getattr(importlib.import_module("app.services.kb_serve"), "_SEEN", None)
        if hasattr(seen, "clear"):
            seen.clear()
    s18._full_config(mp, flag=None, log_flag=None)
    if value is None:
        mp.delenv(SWITCH, raising=False)
    else:
        mp.setenv(SWITCH, value)
    fired = []
    s18._raising_recorders(mp, fired)
    _boom_recorders(mp, fired)
    caplog.set_level(logging.INFO)
    caplog.clear()
    got = json.loads(json.dumps(s18._golden_snapshot(mp)))
    want = s18._golden()["scenarios"]
    moved = sorted(name for name in s18.SCENARIOS if got.get(name) != want.get(name))
    assert moved == [], moved
    assert fired == [], fired
    assert _sv0_lines(caplog) == []


def control_c02(mp, caplog):
    fired = []
    runs = {}
    for switch in (None, "true"):
        state = {"prices": [KEEP, KEEP]}
        if switch is None:
            mp.delenv(SWITCH, raising=False)
        else:
            mp.setenv(SWITCH, switch)
        _boom_recorders(mp, fired, clocks=False)
        caplog.set_level(logging.INFO)
        caplog.clear()
        if _present(MOD):
            sv0 = importlib.import_module(MOD)
            spy = state.setdefault("spy", [])
            real = sv0.fill_missing_prices

            async def _wrapped(product_data, products, _real=real, _spy=spy, **kw):
                entry = {"before": json.loads(_snap(product_data))}
                _spy.append(entry)
                await _real(product_data, products, **kw)
                entry["after"] = json.loads(_snap(product_data))
            mp.setattr(sv0, "fill_missing_prices", _wrapped)
        body = _compare(mp, "rest", state=state)
        assert body.get("success") is True, str(body)[:300]
        shown = [(p.get("price") or {}).get("amount") is not None for p in body["products"]]
        assert shown == [True, True], "precondition: the builder shows both live prices"
        runs[switch] = _normalize(body)
        for entry in state.get("spy", []):
            assert entry["after"] == entry["before"]
        assert _sv0_lines(caplog) == []
    assert fired == [], fired
    assert runs["true"] == runs[None]


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_r31d_stream_deadline_reaches_the_step(monkeypatch, caplog):
    """R31d: stream with ENABLE_FULL_STREAM_DEADLINE "true" and 1.4 s left: no_time (the seam
    passed the deadline)."""
    rule_r31d(monkeypatch, caplog, _mod())


def test_r33_rest_slot_filled_partner_untouched(monkeypatch, caplog):
    """R33: REST, slot 0 None, slot 1 shown: slot 0 holds the 3e dict; the response's slot 0
    equals it minus _ keys with the gate on (unset) and whole with the gate off; slot 1
    byte-equal to the switch-off run."""
    rule_r33(monkeypatch, caplog, _mod())


def test_r34_stream_prices_event_and_complete_agree(monkeypatch, caplog):
    """R34: stream: the prices event and complete agree on slot 0; slot 1 unchanged."""
    rule_r34(monkeypatch, caplog, _mod())


def test_r35_no_write_back_of_the_stored_price(monkeypatch, caplog):
    """R35: ENABLE_KB_INGEST and ENABLE_PRICE_NOT_LOST on: no kb_offers row built for the
    stored price; no cache write."""
    rule_r35(monkeypatch, caplog, _mod())


def test_r36_camera_products_untouched(monkeypatch, caplog):
    """R36: a camera product (_vision): vision; untouched."""
    rule_r36(monkeypatch, caplog, _mod())


def test_r37_which_live_prices_are_replaced(monkeypatch, caplog):
    """R37: an estimate: replaced; validation_rejected, a size_mismatch pend, a shown converted
    price: untouched (the size_mismatch case as Q17 is ruled)."""
    rule_r37(monkeypatch, caplog, _mod())


def test_r52_turned_two_typed_sizes_both_fills_stay(monkeypatch, caplog):
    """R52 (TURNED, C2): both slots eligible at 100 ml and 50 ml: both fills stay, each at its
    own typed size."""
    rule_r52(monkeypatch, caplog, _mod())


def test_r58_shown_partner_never_queried(monkeypatch, caplog):
    """R58: slot 1 shows a live price, the store a different one: slot 1 byte-equal; never
    queried."""
    rule_r58(monkeypatch, caplog, _mod())


@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=OFF_IDS)
def test_c01_switch_off_is_today(monkeypatch, caplog, value):
    """C01 (CONTROL, passes at MAIN): ENABLE_SV0_STORED_PRICE unset, "", "false", "0", "off",
    "no", "garbage": the S81-18 golden scenarios unchanged; a raising admin client records no
    table call; no [SV0] line."""
    control_c01(monkeypatch, caplog, value)


def test_c02_shown_prices_never_read(monkeypatch, caplog):
    """C02 (CONTROL, passes at MAIN): switch on, both slots hold prices the builder shows: no
    client call; product_data byte-equal; no [SV0] line."""
    control_c02(monkeypatch, caplog)
