"""INC-SLOW1: a local site search started early, behind ENABLE_EARLY_SITE_DISCOVERY (default OFF).

With the switch on, for the categories of _EARLY_SITE_DISCOVERY_CATEGORIES, a category that has an
Algolia store and local price shops reachable only through the site: search starts that local site
search together with the shopping stage, and lists those shops first in its query. When that early
search was used and the shop pages then missed, the later stages keep their old start (the hold): not
before the price race limit. Two log-only lines in the paid render wrappers say, per returned call,
the stage, the host, the milliseconds and the outcome, and nothing else.

RED rows (test_r*, test_rb*, test_rl1, test_rl2) fail before the build on an AssertionError and pass
after it. PIN rows (test_p*, test_pb*, test_rl3..rl5) pass before and after. Every row drives the real
code with every network seam faked: hosts only under .invalid, invented product names, no request
leaves the process (each async row checks the network guard itself; the autouse fixture checks it
again at teardown). Every row patches the race limit (3 s unless it says otherwise) so a race that
reaches the hold waits at most that long.
"""
import asyncio
import copy
import logging
import os
import re
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

os.environ.setdefault("OPENAI_API_KEY", "sk-test-dummy")

import pytest  # noqa: E402

from app.services import source_router  # noqa: E402
from app.services import structured_comparison_service as scs  # noqa: E402
from tests import _netguard  # noqa: E402


SWITCH = "ENABLE_EARLY_SITE_DISCOVERY"
BRAND = "Velvora"
NAME = "Quiet Amber Mist"
FULL = "Velvora Quiet Amber Mist"
SUPP_NAME = "Quiet Melatonin Mist"
CAT = "fragrances"
EARLY_PREFIX = "[PRICE] early site discovery: category="
HOLD_LINE = "[PRICE] early site discovery hold"
DONE_PREFIX = "RENDER_CALL_DONE"
ALGOLIA_HOST = "algolia-store.invalid"
OFFICIAL = "brand.invalid"
DEFAULT_BH = FULL + " site:bahrain-tier.invalid"
DEFAULT_GLOBAL = FULL + " site:global-tier.invalid"
DEFAULT_GCC = FULL + " site:gcc-tier.invalid"
OFF_VALUES = (None, "", "false", "0", "off", "no", "garbage")
ON_VALUES = ("true", "TRUE", " on ", "1", "yes")
HANG = 30.0
L2_DELAY = 0.05
CLEAN = {"pending": 0, "warned": [], "netguard": []}
_REAL_GETENV = os.getenv
ZERO_WRITES = {"persist": 0, "tier3": 0, "marker": 0, "set_cached": 0, "db": 0}
_KNOBS = (
    "DEBUG_STAGE_TIMINGS", "PRICE_CACHE_BUST", "SCRAPING_MODE", "FAN_OUT_BUDGET_SECONDS",
    "GENUINE_MIN_BUDGET_SECONDS", "RENDER_WAVE_MAX_DOMAINS", "GENUINE_PRICE_CACHE_TTL_SECONDS",
    "SERPER_SHOPPING_PRIMARY_COUNTRIES", "FIRECRAWL_API_KEY", "SCRAPEDO_API_TOKEN",
)


def _src(domain, mechanism="", *, tier="bahrain", shopify=False, algolia=False, usage="price"):
    """A registry row stand-in with the attributes the selectors and the helpers read."""
    return SimpleNamespace(
        domain=domain, tier=tier, mechanism=mechanism, is_shopify=shopify, is_algolia=algolia,
        usage=usage, categories=(), requires_super=False, weight=1.0,
    )


TWO_ONLY = (_src("shop-a.invalid"), _src("shop-b.invalid"))
MIXED = (
    _src("direct-a.invalid", "woo_store_json"), _src("shop-a.invalid"), _src("direct-b.invalid", "curl"),
    _src("shop-b.invalid"), _src("direct-c.invalid", shopify=True), _src("gcc-a.invalid", tier="gcc"),
    _src("review-a.invalid", usage="review"),
)
NINE_ONLY = (_src("direct-a.invalid", "woo_store_json"),) + tuple(
    _src("shop-%s.invalid" % c) for c in "abcdefghi")
DIRECT_ONLY = (
    _src("direct-a.invalid", "woo_store_json"), _src("direct-b.invalid", "curl"),
    _src("direct-c.invalid", shopify=True), _src("gcc-a.invalid", tier="gcc"),
)
PAGE_CANDIDATE = ("https://shop-a.invalid/p/item-1", "shop-a.invalid", "registry", 3.0)


def _genuine(host, amount, method="local_bhd"):
    return {
        "amount": amount, "currency": "BHD", "original_currency": "BHD", "retailer": host,
        "url": "https://%s/p/item-1" % host, "title": FULL, "in_stock": True, "estimated": False,
        "source_method": method,
    }


PARKED = {
    "amount": 30.0, "currency": "BHD", "original_currency": "USD", "retailer": "far-store.invalid",
    "url": "https://far-store.invalid/p/item-1", "title": FULL, "source_method": "converted_usd",
    "retailer_score": 0.5,
}
TIER2_BHD = {
    "amount": 35.0, "currency": "BHD", "original_currency": "BHD", "retailer": "shop-x.invalid",
    "url": "https://shop-x.invalid/p/item-1", "title": FULL,
}
FAN_WIN = {
    "best": {"value": 41.0, "source_method": "page_scrape_jsonld", "rank": 85,
             "raw_data": _genuine("shop-a.invalid", 41.0, "page_scrape")},
    "alternates": [], "cancelled_count": 0, "elapsed_seconds": 0.1,
}
FAN_EMPTY = {"best": None, "alternates": [], "cancelled_count": 0, "elapsed_seconds": 0.0}


def _diff(row, got, want):
    keys = sorted(k for k in set(got) | set(want) if got.get(k) != want.get(k))
    return "%s: differs on %s; got %r" % (row, keys, {k: got.get(k) for k in keys})


def _set_switch(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)


def _getenv_spy(monkeypatch):
    """Every os.getenv key read while the spy is in place (the house idiom _flag_on reads it)."""
    real = _REAL_GETENV
    reads = []

    def spy(key, default=None):
        reads.append(key)
        return real(key, default)

    monkeypatch.setattr(os, "getenv", spy)
    return reads


def _catalog_registry(monkeypatch):
    """The registry as production builds it with the catalog switch on (H7): literals plus the
    catalog rows; the memos reset so every selector re-reads it."""
    monkeypatch.setenv("ENABLE_BH_GCC_CATALOG_SOURCES", "true")
    monkeypatch.setattr(
        source_router, "SOURCE_REGISTRY",
        source_router._LITERAL_ROWS + source_router._load_catalog_rows())
    monkeypatch.setattr(source_router, "_ROUTABLE_MEMO", None, raising=False)
    monkeypatch.setattr(source_router, "_LOOKUP_MEMO", None, raising=False)


def _literal_registry(monkeypatch):
    """The literal registry, whatever the process environment held at import (a local env file
    may set the catalog switch): the rows of the code only; the memos reset."""
    monkeypatch.setattr(source_router, "SOURCE_REGISTRY", list(source_router._LITERAL_ROWS))
    monkeypatch.setattr(source_router, "_ROUTABLE_MEMO", None, raising=False)
    monkeypatch.setattr(source_router, "_LOOKUP_MEMO", None, raising=False)


class _Tap(logging.Handler):
    """Every log record of the row (the service logger, the root and asyncio), de-duplicated."""

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []
        self.recwarn = None

    def emit(self, record):
        self.records.append(record)

    def clear(self):
        self.records.clear()

    def messages(self):
        out, seen = [], set()
        for record in list(self.records):
            if id(record) in seen:
                continue
            seen.add(id(record))
            try:
                out.append(record.getMessage())
            except Exception:  # noqa: BLE001 - a bad format still counts as text
                out.append(str(record.msg))
        return out

    def early_lines(self):
        return [m for m in self.messages() if m.startswith(EARLY_PREFIX)]

    def hold_lines(self):
        return [m for m in self.messages() if m.startswith(HOLD_LINE)]

    def done_lines(self):
        return [m for m in self.messages() if m.startswith(DONE_PREFIX)]


@pytest.fixture(autouse=True)
def tap(monkeypatch, request, caplog, recwarn):
    """Hermetic in any order: every ENABLE_ name and every knob the path reads is cleared, the
    cached readers are reset, the race limit is 3 s (H12), and the row's own network-guard
    records must be empty at teardown (H9)."""
    for key in list(os.environ):
        if key.startswith("ENABLE_"):
            monkeypatch.delenv(key, raising=False)
    for key in _KNOBS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(scs, "_DEBUG_STAGE_TIMINGS", False)
    monkeypatch.setattr(scs, "_PRICE_RACE_TIMEOUT", 3.0)
    monkeypatch.setattr(source_router, "_ROUTABLE_MEMO", None, raising=False)
    monkeypatch.setattr(source_router, "_LOOKUP_MEMO", None, raising=False)
    caplog.set_level(logging.INFO, logger=scs.logger.name)
    handler = _Tap()
    handler.recwarn = recwarn
    loggers = (scs.logger, logging.getLogger(), logging.getLogger("asyncio"))
    for lg in loggers:
        lg.addHandler(handler)
    try:
        yield handler
    finally:
        for lg in loggers:
            lg.removeHandler(handler)
    blocked = [r for r in _netguard.blocked_records() if r[0] == request.node.nodeid]
    assert blocked == [], "network attempts in %s: %r" % (request.node.nodeid, blocked)


async def _settle(h, tap, request):
    """H9 in the row: two loop turns, then no fake search task pending, no never-retrieved or
    never-awaited text, no network-guard record of this row."""
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    tasks = h.search.tasks if h is not None else []
    warned = [m for m in tap.messages() if "never retrieved" in m or "was never awaited" in m]
    warned += [str(w.message) for w in tap.recwarn.list
               if "never awaited" in str(w.message) or "never retrieved" in str(w.message)]
    return {
        "pending": sum(1 for t in tasks if not t.done()),
        "warned": warned,
        "netguard": [r for r in _netguard.blocked_records() if r[0] == request.node.nodeid],
    }


class _Search:
    """search_web: a plain function that records (time, query, kwargs) at CALL time (so a task
    created and cancelled before its first step still counts), then returns a coroutine that
    sleeps the row's delay (or HANG for the tiers named in `hang`) and answers no results."""

    def __init__(self, delay, hang=(), official=None):
        self.delay = delay
        self.hang = set(hang)
        self.official = official
        self.calls = []
        self.started = []
        self.cancelled = []
        self.tasks = []

    def tier_of(self, query):
        if query.endswith("site:global-tier.invalid"):
            return "authorized"
        if query.endswith("site:gcc-tier.invalid"):
            return "gcc"
        if self.official and query.endswith("site:" + self.official):
            return "official"
        return "bahrain"

    def __call__(self, query, *args, **kwargs):
        self.calls.append((time.monotonic(), query, dict(kwargs)))
        return self._answer(query)

    async def _answer(self, query):
        self.tasks.append(asyncio.current_task())
        self.started.append(query)
        try:
            await asyncio.sleep(HANG if self.tier_of(query) in self.hang else self.delay)
        except asyncio.CancelledError:
            self.cancelled.append(query)
            raise
        return {"organic": []}

    def reset(self):
        self.calls, self.started, self.cancelled, self.tasks = [], [], [], []


class _Shopping:
    """search_product_prices: sleeps the row's S and answers an empty shopping list."""

    def __init__(self, delay):
        self.delay = delay
        self.starts = []
        self.ends = []

    async def __call__(self, *args, **kwargs):
        self.starts.append(time.monotonic())
        try:
            await asyncio.sleep(self.delay)
        finally:
            self.ends.append(time.monotonic())
        return {"shopping": [], "organic": [], "shopping_region": "us_fallback"}

    @property
    def start(self):
        return self.starts[0] if self.starts else None

    @property
    def end(self):
        return self.ends[0] if self.ends else None

    def reset(self):
        self.starts, self.ends = [], []


class _Spy:
    """An async spy that records its call times and answers a copy of `answer`."""

    def __init__(self, answer):
        self.answer = answer
        self.times = []

    async def __call__(self, *args, **kwargs):
        self.times.append(time.monotonic())
        return copy.deepcopy(self.answer)


async def _no_answer(*args, **kwargs):
    return None


async def _noop_scraper(product):
    return None


class _Race:
    """The harness H: the real _get_price with every cache, store, search, model and fetcher seam
    faked (H1-H6, H10). Nothing here reaches a network host."""

    def __init__(self, monkeypatch, *, category=CAT, brand=BRAND, name=NAME, rows=TWO_ONLY,
                 algolia=True, shopify=(), jsonapi=(), official=None, shopping_delay=0.5,
                 search_delay=0.3, hang=(), tier1="parked", escalate=True, harvest=(), fan=None,
                 algolia_price=None, shopify_price=None, jsonapi_price=None, t2=None, t3=None,
                 real_registry=False):
        mp = monkeypatch
        self.category, self.brand, self.name = category, brand, name
        self.full = scs._shopping_cache_key(brand, name, None)
        for amount in (30.0, 35.0, 37.0, 38.0, 39.0, 41.0, 44.0, 45.0):
            # H10: the fakes' amounts are never refused by the two price guards for this name.
            assert not scs.is_implausible_low_fragrance_price(self.full, amount, self.full), amount
            assert not scs.is_implausible_high_value_price(self.full, amount), amount
        self.svc = scs.get_comparison_service()
        # H1: caches and writes.
        self.set_cached = MagicMock()
        mp.setattr(scs, "get_cached", lambda *a, **k: None)
        mp.setattr(scs, "set_cached", self.set_cached)

        async def _l2_read(*a, **k):
            # The L2 read of production takes time before the clock of 4.2 starts; 50 ms here
            # keeps the emulated cut strictly earlier than the hold's end in the RB rows.
            await asyncio.sleep(L2_DELAY)
            return None

        mp.setattr("app.services.product_data_service.get_cached_price", _l2_read)
        mp.setattr(scs, "get_negative_cache", lambda *a, **k: None)
        mp.setattr(scs, "set_negative_cache", MagicMock())
        mp.setattr(scs, "record_tier15_attempt", lambda *a, **k: None)
        mp.setattr(scs, "record_tier15_hit", lambda *a, **k: None)
        mp.setattr(scs, "sitemap_discovery_is_cold", lambda *a, **k: False)
        mp.setattr(scs, "should_cache_price", lambda *a, **k: True)
        self.svc._save_price_to_db = MagicMock()
        self.svc._record_negative_price_cache = MagicMock()
        self.svc._persist_genuine_price = AsyncMock(return_value=None)
        self.svc._persist_tier3_estimate = AsyncMock(return_value=True)
        self.svc._cache_price_and_clear_sentinel = AsyncMock(return_value=None)
        # H2.
        mp.setattr(scs, "ENABLE_PAGE_SCRAPE", True)
        mp.setattr(scs, "_should_escalate_price_scrape", lambda *a, **k: escalate)
        # H3: selectors.
        if not real_registry:
            algolia_rows = [_src(ALGOLIA_HOST, algolia=True)] if algolia else []
            mp.setattr(scs, "get_algolia_sources_for_category", lambda c: list(algolia_rows))
            mp.setattr(scs, "get_shopify_sources_for_category", lambda c: list(shopify))
            mp.setattr(scs, "get_jsonapi_sources_for_category", lambda c: list(jsonapi))
            for fn in ("get_sitemap_sources_for_category", "get_woo_sources_for_category",
                       "get_salla_sources_for_category", "get_occ_sources_for_category",
                       "get_magento_gql_sources_for_category", "get_unbxd_sources_for_category",
                       "get_restjson_sources_for_category", "get_noon_sources_for_category",
                       "get_gcc_shopify_pagescrape_sources_for_category"):
                mp.setattr(scs, fn, lambda c: [])
            the_rows = tuple(rows)

            def _sources(category_, usage=None):
                return [r for r in the_rows if usage is None or r.usage in (usage, "both")]

            mp.setattr(scs, "get_sources_for_category", _sources)
        # H4.
        mp.setattr(scs, "build_site_discovery_query",
                   lambda q, c, tier="bahrain", limit=4: "%s site:%s-tier.invalid" % (q, tier))
        mp.setattr(scs, "get_official_domain", lambda *a, **k: official)
        # H5: searches, the shopping stage, the model calls, every fetcher.
        self.shop = _Shopping(shopping_delay)
        self.search = _Search(search_delay, hang=hang, official=official)
        mp.setattr(scs, "search_product_prices", self.shop)
        mp.setattr(scs, "search_web", self.search)
        tier1_answer = dict(PARKED) if tier1 == "parked" else tier1
        mp.setattr(scs, "extract_price_from_shopping",
                   lambda *a, **k: copy.deepcopy(tier1_answer) if tier1_answer else None)
        self.organic = _Spy({"organic": [], "knowledge_graph": None})
        self.t2spy = _Spy((copy.deepcopy(t2), {}))
        self.t3spy = _Spy((copy.deepcopy(t3), {}))
        mp.setattr(scs, "search_price_organic", self.organic)
        mp.setattr(scs, "extract_price", self.t2spy)
        mp.setattr(scs, "extract_price_from_training_data", self.t3spy)

        async def _algolia(domain, product_name, category_="other", *a, **k):
            if not algolia_price:
                return None
            return dict(copy.deepcopy(algolia_price), retailer=domain, url="https://%s/p/item-1" % domain)

        mp.setattr("app.services.algolia_service.fetch_algolia_price", _algolia)

        async def _shopify(domain, product_name, currency="BHD", *a, **k):
            return copy.deepcopy(shopify_price) if shopify_price else None

        mp.setattr(scs, "fetch_shopify_price", _shopify)
        self.jsonapi_starts = []
        self.jsonapi_ends = []

        async def _jsonapi_fetch(*a, **k):
            self.jsonapi_starts.append(time.monotonic())
            await asyncio.sleep(0.05)
            self.jsonapi_ends.append(time.monotonic())
            return copy.deepcopy(jsonapi_price) if jsonapi_price else None

        # the module's own name of its JSON-API direct-store fetcher
        mp.setattr(scs, "fetch_nasser_price", _jsonapi_fetch)
        for fn in ("fetch_magento_graphql_price", "fetch_noon_price", "fetch_woocommerce_store_api_price",
                   "fetch_salla_api_price", "fetch_occ_rest_price", "fetch_unbxd_price",
                   "fetch_rest_json_price", "fetch_bolo_price", "fetch_boutiqaat_price"):
            mp.setattr(scs, fn, _no_answer)
        self.suppl = {n: AsyncMock(return_value=None)
                      for n in ("fetch_iherb_price", "fetch_pharmacy_price", "fetch_page_price")}
        for n, spy in self.suppl.items():
            mp.setattr(scs, n, spy)
        mp.setattr(scs, "_sitemap_fetch_coro", lambda *a, **k: _no_answer())
        mp.setattr(scs, "select_best", lambda rows_, *a, **k: (
            sorted([r for r in rows_ if isinstance(r, dict) and r.get("amount")],
                   key=lambda r: r["amount"]) or [None])[0])
        # H6: the page reading.
        self.harvest = list(harvest)
        self.harvest_at, self.harvest_tiers = [], []

        def _harvest(results_by_tier, official_domain, category_, query_name=None, **k):
            self.harvest_at.append(time.monotonic())
            self.harvest_tiers.append(sorted(results_by_tier))
            return list(self.harvest)

        mp.setattr(scs, "_harvest_candidate_urls", _harvest)
        mp.setattr(scs, "_merge_organic_pdp_harvest", lambda cu, hv, *a, **k: (cu, hv))
        mp.setattr(scs, "_build_escalation_scrapers",
                   lambda *, candidate_urls, wave="all", **k: (
                       [_noop_scraper] if (wave == "curl" and candidate_urls) else []))
        self.fan = fan
        self.fan_at = []

        async def _fan(*a, **k):
            self.fan_at.append(time.monotonic())
            return copy.deepcopy(self.fan or FAN_EMPTY)

        mp.setattr(scs, "fan_out_price_lookup", _fan)
        self.result, self.outcome, self.t_run, self.t_end = None, None, None, None

    def writes(self):
        return {
            "persist": self.svc._persist_genuine_price.await_count,
            "tier3": self.svc._persist_tier3_estimate.await_count,
            "marker": self.svc._record_negative_price_cache.call_count,
            "set_cached": self.set_cached.call_count,
            "db": self.svc._save_price_to_db.call_count,
        }

    def reset(self):
        self.shop.reset()
        self.search.reset()
        self.harvest_at, self.harvest_tiers, self.fan_at, self.jsonapi_starts = [], [], [], []
        self.jsonapi_ends = []
        self.organic.times, self.t2spy.times, self.t3spy.times = [], [], []

    def calls_before_shop_end(self):
        end = self.shop.end
        return [(t, q) for t, q, _k in self.search.calls if end is None or t < end]

    def calls_after_shop_end(self):
        end = self.shop.end
        return [(t, q) for t, q, _k in self.search.calls if end is not None and t >= end]

    def early_by_tier(self):
        return {self.search.tier_of(q): q for _t, q in self.calls_before_shop_end()}

    def result_key(self):
        r = self.result or {}
        return (r.get("source_method"), r.get("amount"))

    async def run(self, outer=20.0):
        """H8: _get_price inside asyncio.wait_for(..., outer); the RB rows pass the race limit as
        `outer` to emulate the compare path's cut (built before _get_price's first line)."""
        coro = self.svc._get_price(self.brand, self.name, None, "bahrain", self.full, False, self.category)
        self.t_run = time.monotonic()
        try:
            self.result = await asyncio.wait_for(coro, timeout=outer)
            self.outcome = "returned"
        except asyncio.TimeoutError:
            self.result, self.outcome = None, "timeout"
        self.t_end = time.monotonic()
        return self.result


# ===========================================================================
# RED rows: the early start, the query, the line, the switch
# ===========================================================================

@pytest.mark.asyncio
async def test_r1_on_search_starts_with_the_shopping_stage(monkeypatch, tap, request):
    """R1: with the switch on, a local site search starts with the shopping stage: exactly three
    searches in the whole race, none after the consume."""
    _set_switch(monkeypatch, "true")
    h = _Race(monkeypatch, shopping_delay=1.5, search_delay=1.5)
    await h.run()
    # S = D = 1.5 s. On: the three calls are made in _get_price's synchronous part, before the
    # shopping await, so t_call - t_shop_start <= 0 < 0.75. Base: the inline discovery makes them
    # after the shopping stage (t_shop_start + 1.5 or later), none under 0.75. The race then holds
    # until the 3 s limit and runs the tail (which sends no site: search).
    rel = [t - h.shop.start for t, _q, _k in h.search.calls]
    consume = h.harvest_at[0] if h.harvest_at else None
    got = {
        "early_calls": sum(1 for r in rel if r < 0.75),
        "calls_in_race": len(h.search.calls),
        "after_consume": sum(1 for t, _q, _k in h.search.calls if consume is not None and t > consume),
        "tiers": sorted(h.search.tier_of(q) for _t, q, _k in h.search.calls),
        "clean": await _settle(h, tap, request),
    }
    want = {"early_calls": 3, "calls_in_race": 3, "after_consume": 0,
            "tiers": ["authorized", "bahrain", "gcc"], "clean": CLEAN}
    assert got == want, _diff("R1", got, want)


@pytest.mark.asyncio
async def test_r1b_official_domain_adds_one_early_call(monkeypatch, tap, request):
    """R1b: an official domain adds one early call (its site: query); all four start before the
    shopping stage ends."""
    _set_switch(monkeypatch, "true")
    h = _Race(monkeypatch, official=OFFICIAL, shopping_delay=1.0, search_delay=0.3)
    await h.run()
    # S = 1.0 s. On: four calls at t <= t_shop_start < t_shop_end. Base: four calls, all after
    # t_shop_end (inline).
    official_q = [q for _t, q, _k in h.search.calls if q.endswith("site:" + OFFICIAL)]
    got = {
        "calls": len(h.search.calls),
        "official_queries": official_q,
        "before_shop_end": len(h.calls_before_shop_end()),
        "clean": await _settle(h, tap, request),
    }
    want = {"calls": 4, "official_queries": [FULL + " site:" + OFFICIAL], "before_shop_end": 4,
            "clean": CLEAN}
    assert got == want, _diff("R1b", got, want)


@pytest.mark.asyncio
async def test_r2_fan_out_entered_before_shopping_plus_half_search(monkeypatch, tap, request):
    """R2: the page reading is entered earlier and its genuine price wins (not the parked one)."""
    _set_switch(monkeypatch, "true")
    h = _Race(monkeypatch, shopping_delay=1.5, search_delay=1.5, harvest=[PAGE_CANDIDATE], fan=FAN_WIN)
    await h.run()
    # S = D = 1.5 s. On: the search ran during the shopping stage; the consume is immediate, the
    # fan-out is entered at about 1.5 s. Base: the inline search starts at 1.5 and ends at 3.0.
    # Bound: S + D / 2 = 2.25 s.
    entry = (h.fan_at[0] - h.shop.start) if h.fan_at else None
    got = {
        "entered_before_2_25": entry is not None and entry < 2.25,
        "result": h.result_key(),
        "clean": await _settle(h, tap, request),
    }
    want = {"entered_before_2_25": True, "result": ("page_scrape_jsonld", 41.0), "clean": CLEAN}
    assert got == want, _diff("R2", got, want) + "; entry %r" % entry


def test_r3b_full_registry_query_lists_only_discovery_only_shops(monkeypatch):
    """R3b: on the registry with its catalog rows, the early local site search query names the
    first 8 shops reachable only through it, in registry order (no host literal here)."""
    helper = getattr(scs, "_early_bahrain_site_query", None)
    assert helper is not None, "R3b: structured_comparison_service has no _early_bahrain_site_query"
    _catalog_registry(monkeypatch)
    only = [s.domain for s in scs._bahrain_discovery_only_sources(CAT)]
    query, hosts, only_n = helper(FULL, CAT)
    got = {
        "registry_has_8_only": len(only) >= 8,
        "named": re.findall(r"site:(\S+)", query),
        "hosts": hosts, "discovery_only": only_n,
        "prefix": query.startswith(FULL + " site:"),
    }
    want = {"registry_has_8_only": True, "named": only[:8], "hosts": 8, "discovery_only": 8,
            "prefix": True}
    assert got == want, _diff("R3b", got, want) + " (registry_has_8_only False: the registry moved)"


def test_r3c_helper_lists_only_then_rest_once_within_limit(monkeypatch):
    """R3c: the helper lists the shops reachable only through the search first, then the other
    local price rows, each once, at most `limit` hosts, and counts both."""
    helper = getattr(scs, "_early_bahrain_site_query", None)
    assert helper is not None, "R3c: structured_comparison_service has no _early_bahrain_site_query"

    def run(rows, **kw):
        the_rows = tuple(rows)
        monkeypatch.setattr(scs, "get_sources_for_category", lambda c, usage=None: [
            r for r in the_rows if usage is None or r.usage in (usage, "both")])
        return helper(FULL, CAT, **kw)

    def q(*hosts):
        return FULL + " " + " OR ".join("site:%s" % d for d in hosts)

    got = {
        "default": run(MIXED),
        "limit_3": run(MIXED, limit=3),
        "limit_1": run(MIXED, limit=1),
        "direct_only": run(DIRECT_ONLY),
        "no_rows": run(()),
    }
    want = {
        "default": (q("shop-a.invalid", "shop-b.invalid", "direct-a.invalid", "direct-b.invalid",
                      "direct-c.invalid"), 5, 2),
        "limit_3": (q("shop-a.invalid", "shop-b.invalid", "direct-a.invalid"), 3, 2),
        "limit_1": (q("shop-a.invalid"), 1, 1),
        "direct_only": (q("direct-a.invalid", "direct-b.invalid", "direct-c.invalid"), 3, 0),
        "no_rows": ("", 0, 0),
    }
    assert got == want, _diff("R3c", got, want)


def test_r3d_helper_never_raises(monkeypatch):
    """R3d: a failing registry read gives ("", 0, 0), never an exception."""
    helper = getattr(scs, "_early_bahrain_site_query", None)
    assert helper is not None, "R3d: structured_comparison_service has no _early_bahrain_site_query"

    def boom(*a, **k):
        raise RuntimeError("registry read failed")

    monkeypatch.setattr(scs, "_bahrain_discovery_only_sources", boom)
    try:
        got = helper(FULL, CAT)
    except Exception as exc:  # noqa: BLE001 - the row reports it as a value
        got = "raised %s" % type(exc).__name__
    assert got == ("", 0, 0), "R3d: helper answered %r" % (got,)


@pytest.mark.asyncio
async def test_r3e_empty_helper_keeps_default_bahrain_query(monkeypatch, tap, request):
    """R3e: when the helper answers nothing, the early local site search keeps the default query."""
    _set_switch(monkeypatch, "true")
    monkeypatch.setattr(scs, "_early_bahrain_site_query", lambda *a, **k: ("", 0, 0), raising=False)
    h = _Race(monkeypatch, shopping_delay=1.0, harvest=[PAGE_CANDIDATE], fan=FAN_WIN)
    await h.run()
    # S = 1.0 s. On: the default bahrain query is sent at t <= t_shop_start. Base: no early call.
    got = {"early_bahrain": h.early_by_tier().get("bahrain"), "clean": await _settle(h, tap, request)}
    want = {"early_bahrain": DEFAULT_BH, "clean": CLEAN}
    assert got == want, _diff("R3e", got, want)


@pytest.mark.asyncio
async def test_r4_one_early_line_names_category_and_counts_only(monkeypatch, tap, request):
    """R4: exactly one early line per race; the category and two counts, nothing else."""
    _set_switch(monkeypatch, "true")
    h = _Race(monkeypatch, rows=MIXED)
    await h.run()
    lines = tap.early_lines()
    leaks = [w for w in (FULL, NAME, "site:", ".invalid", "http") for m in lines if w in m]
    # MIXED: only = shop-a, shop-b; rest = direct-a, direct-b, direct-c (gcc-a and the review row
    # leave): hosts = 5, discovery_only = 2.
    got = {
        "lines": len(lines),
        "ends": bool(lines) and lines[0].endswith("category=fragrances hosts=5 discovery_only=2"),
        "leaks": leaks,
        "clean": await _settle(h, tap, request),
    }
    want = {"lines": 1, "ends": True, "leaks": [], "clean": CLEAN}
    assert got == want, _diff("R4", got, want) + "; lines %r" % lines


@pytest.mark.asyncio
async def test_r5_bahrain_query_puts_discovery_only_shops_first(monkeypatch, tap, request):
    """R5: the early local query lists 8 shops reachable only through it (the direct store leaves);
    the two other tiers keep their default queries."""
    _set_switch(monkeypatch, "true")
    h = _Race(monkeypatch, rows=NINE_ONLY, shopping_delay=1.0, harvest=[PAGE_CANDIDATE], fan=FAN_WIN)
    await h.run()
    bh = FULL + " " + " OR ".join("site:shop-%s.invalid" % c for c in "abcdefgh")
    got = {"early": h.early_by_tier(), "clean": await _settle(h, tap, request)}
    want = {"early": {"bahrain": bh, "authorized": DEFAULT_GLOBAL, "gcc": DEFAULT_GCC}, "clean": CLEAN}
    assert got == want, _diff("R5", got, want)


@pytest.mark.asyncio
async def test_r6_switch_read_per_call(monkeypatch, tap, request):
    """R6: one service object, three races: unset, on, unset; the switch is read per call."""
    h = _Race(monkeypatch, shopping_delay=1.0, harvest=[PAGE_CANDIDATE], fan=FAN_WIN)
    counts = []
    for value in (None, "true", None):
        _set_switch(monkeypatch, value)
        h.reset()
        await h.run()
        counts.append(len(h.calls_before_shop_end()))
    # S = 1.0 s; each race ends at the page winner (about 1.0 s on, 1.3 s off).
    got = {"early_per_race": counts, "clean": await _settle(h, tap, request)}
    want = {"early_per_race": [0, 3, 0], "clean": CLEAN}
    assert got == want, _diff("R6", got, want)


@pytest.mark.asyncio
async def test_r7_on_values(monkeypatch, tap, request):
    """R7: every value _flag_on accepts starts the early local site search."""
    h = _Race(monkeypatch, shopping_delay=1.0, harvest=[PAGE_CANDIDATE], fan=FAN_WIN)
    got_values = {}
    for value in ON_VALUES:
        monkeypatch.setenv(SWITCH, value)
        h.reset()
        await h.run()
        # S = 1.0 s: the early calls are recorded at t <= t_shop_start, under 0.5 s after it.
        got_values[value] = sum(1 for t, _q, _k in h.search.calls if t - h.shop.start < 0.5)
    got = {"early": got_values, "clean": await _settle(h, tap, request)}
    want = {"early": {v: 3 for v in ON_VALUES}, "clean": CLEAN}
    assert got == want, _diff("R7", got, want)


R8_EXITS = (
    ("direct_hit", dict(jsonapi=(_src("direct-j.invalid", "json_api"),),
                        jsonapi_price=_genuine("direct-j.invalid", 39.0)), ("local_bhd", 39.0)),
    ("tier1_genuine", dict(tier1=_genuine("shop-t.invalid", 38.0)), ("local_bhd", 38.0)),
    ("official_shopify", dict(shopify=(_src(OFFICIAL, shopify=True),), official=OFFICIAL,
                              shopify_price=_genuine(OFFICIAL, 45.0, "shopify_json")), ("shopify_json", 45.0)),
    ("algolia_hit", dict(algolia_price=_genuine(ALGOLIA_HOST, 44.0)), ("local_bhd", 44.0)),
    ("no_escalation", dict(escalate=False), ("converted_usd", 30.0)),
    ("outer_cut", dict(shopping_delay=5.0), "timeout"),
)


@pytest.mark.asyncio
async def test_r8_started_then_cancelled(monkeypatch, tap, request):
    """R8: at each of the six exits the early searches that started are cancelled and none is
    left pending."""
    _set_switch(monkeypatch, "true")
    got, want = {}, {}
    for exit_name, opts, expected in R8_EXITS:
        kw = dict(shopping_delay=0.3, hang=("bahrain", "official", "authorized", "gcc"))
        kw.update(opts)
        h = _Race(monkeypatch, **kw)
        await h.run(outer=0.5 if exit_name == "outer_cut" else 20.0)
        clean = await _settle(h, tap, request)
        reached = h.outcome if expected == "timeout" else h.result_key()
        got[exit_name] = {
            "started": len(h.search.started) > 0,
            "all_cancelled": sorted(h.search.cancelled) == sorted(h.search.started),
            "exit": reached,
            "clean": clean,
        }
        want[exit_name] = {"started": True, "all_cancelled": True, "exit": expected, "clean": CLEAN}
    assert got == want, _diff("R8", got, want)


def test_r9_predicate_table_reads_the_switch_last(monkeypatch):
    """R9: the predicate is True only when every condition holds, and reads the switch once, last,
    only when the five other conditions hold."""
    pred = getattr(scs, "_early_site_discovery", None)
    assert pred is not None, "R9: structured_comparison_service has no _early_site_discovery"
    reads = _getenv_spy(monkeypatch)

    def case(switch="true", page=True, cat=CAT, supp=False, alg=True, disc=True):
        _set_switch(monkeypatch, switch)
        monkeypatch.setattr(scs, "ENABLE_PAGE_SCRAPE", page)
        before = reads.count(SWITCH)
        out = bool(pred(cat, supp, alg, disc))
        return (out, reads.count(SWITCH) - before)

    got = {
        "all": case(), "category": case(cat="fashion"), "supplement": case(supp=True),
        "no_algolia": case(alg=False), "no_discovery_only": case(disc=False),
        "page_scrape_off": case(page=False), "switch_off": case(switch=None),
    }
    want = {
        "all": (True, 1), "category": (False, 0), "supplement": (False, 0), "no_algolia": (False, 0),
        "no_discovery_only": (False, 0), "page_scrape_off": (False, 0), "switch_off": (False, 1),
    }
    assert got == want, _diff("R9", got, want)


@pytest.mark.asyncio
async def test_r10_priority_harvest_keeps_finished_early_tiers(monkeypatch, tap, request):
    """R10: with the genuine-priority switch on, finished early tiers are kept and the unfinished
    one is dropped, with no exception."""
    _set_switch(monkeypatch, "true")
    monkeypatch.setenv("ENABLE_GENUINE_PRICE_PRIORITY", "true")
    monkeypatch.setenv("GENUINE_MIN_BUDGET_SECONDS", "1.0")
    monkeypatch.setattr(scs, "_PRICE_RACE_TIMEOUT", 4.0)
    h = _Race(monkeypatch, shopping_delay=0.5, search_delay=0.3, hang=("gcc",))
    # Limit 4.0, reserve 1.0: the shopping clamp is about 3.0 s (> S = 0.5); the harvest wait is
    # max(0.5, min(8.0, 4.0 - 0.55 - 1.0)) = about 2.45 s, so it ends near 3.0 s with bahrain and
    # authorized done (0.3 s) and gcc still pending (cancelled). On: the hold then runs to 4.0 s.
    error = None
    try:
        await h.run()
    except Exception as exc:  # noqa: BLE001 - reported as a value
        error = type(exc).__name__
    got = {
        "early_before_shop_end": len(h.calls_before_shop_end()),
        "harvest_saw": h.harvest_tiers[0] if h.harvest_tiers else None,
        "error": error, "outcome": h.outcome,
        "clean": await _settle(h, tap, request),
    }
    want = {"early_before_shop_end": 3, "harvest_saw": ["authorized", "bahrain"], "error": None,
            "outcome": "returned", "clean": CLEAN}
    assert got == want, _diff("R10", got, want)


@pytest.mark.asyncio
async def test_r13_patched_scope_fires_for_a_non_supplement_twin(monkeypatch, tap, request):
    """R13: P3's setup with a name without a supplement word fires three early searches, all made
    before the first adapter fetcher returns: they are scheduled before it starts and run in its
    first wait (the scope is read from the module at call time)."""
    _set_switch(monkeypatch, "true")
    monkeypatch.setattr(scs, "_EARLY_SITE_DISCOVERY_CATEGORIES", frozenset({"fragrances", "other"}),
                        raising=False)
    h = _Race(monkeypatch, category="other", rows=NINE_ONLY, hang=("bahrain", "authorized", "gcc"),
              jsonapi=(_src("direct-j.invalid", "json_api"),), jsonapi_price=_genuine("direct-j.invalid", 39.0))
    await h.run()
    first_done = h.jsonapi_ends[0] if h.jsonapi_ends else None
    got = {
        "calls": len(h.search.calls),
        "before_first_fetcher_returns": sum(1 for t, _q, _k in h.search.calls
                                            if first_done is not None and t < first_done),
        "result": h.result_key(),
        "clean": await _settle(h, tap, request),
    }
    want = {"calls": 3, "before_first_fetcher_returns": 3, "result": ("local_bhd", 39.0), "clean": CLEAN}
    assert got == want, _diff("R13", got, want)


# ===========================================================================
# RED rows: the hold (B1)
# ===========================================================================

def _b_race(monkeypatch, **kw):
    """The common B setup: an Algolia store, two shops reachable only through the search,
    S = 0.5 s, D = 0.3 s, no page candidate, a parked converted Tier-1 price, a Tier-2 model read
    naming a local shop."""
    opts = dict(shopping_delay=0.5, search_delay=0.3, harvest=(), t2=TIER2_BHD)
    opts.update(kw)
    return _Race(monkeypatch, **opts)


@pytest.mark.asyncio
async def test_rb1_missed_page_reading_tail_waits_for_the_cut(monkeypatch, tap, request):
    """RB1: after the early search was used and the page reading missed, the later stages wait for
    the race limit, so the compare path's cut ends the race as before: no Tier 2, no model call,
    no write; the parked price is what the cut returns."""
    _set_switch(monkeypatch, "true")
    h = _b_race(monkeypatch)
    await h.run(outer=scs._PRICE_RACE_TIMEOUT)
    # Limit 3.0. On: 4.2 runs after the 50 ms L2 read, so the hold ends at t_run + 0.05 + 3.0, after
    # the cut at t_run + 3.0: TimeoutError, the tail never runs. Base: the inline search ends at
    # about 0.85 s, the tail runs and returns the Tier-2 price (one Tier-2 search, one write).
    fallback = h.svc._price_fallback_on_miss("price", scs._shopping_cache_key(BRAND, NAME, None), CAT) or {}
    got = {
        "outcome": h.outcome,
        "tier2_search": len(h.organic.times), "tier2_model": len(h.t2spy.times),
        "tier3_model": len(h.t3spy.times), "writes": h.writes(),
        "fallback": (fallback.get("source_method"), fallback.get("amount")),
        "hold_lines": tap.hold_lines(),
        "clean": await _settle(h, tap, request),
    }
    want = {
        "outcome": "timeout", "tier2_search": 0, "tier2_model": 0, "tier3_model": 0,
        "writes": ZERO_WRITES, "fallback": ("converted_usd", 30.0), "hold_lines": [HOLD_LINE],
        "clean": CLEAN,
    }
    assert got == want, _diff("RB1", got, want)


@pytest.mark.asyncio
async def test_rb2_no_tier1_pick_plants_no_marker_inside_the_cut(monkeypatch, tap, request):
    """RB2: with no Tier-1 pick and no Tier-2 price, the Tier-3 estimate and its no-price marker
    are not reached inside the cut."""
    _set_switch(monkeypatch, "true")
    estimate = {"amount": 33.0, "currency": "BHD", "source_method": "gpt_training"}
    h = _b_race(monkeypatch, tier1=None, t2=None, t3=estimate)
    await h.run(outer=scs._PRICE_RACE_TIMEOUT)
    # Base: Tier 2 finds nothing, Tier 7 has no park, Tier 3 runs: one training call, one
    # estimate write (the fake answers True), one marker call. On: the cut at 3.0 s first.
    got = {
        "outcome": h.outcome, "training": len(h.t3spy.times),
        "tier3_write": h.svc._persist_tier3_estimate.await_count,
        "marker": h.svc._record_negative_price_cache.call_count,
        "hold_lines": tap.hold_lines(),
        "clean": await _settle(h, tap, request),
    }
    want = {"outcome": "timeout", "training": 0, "tier3_write": 0, "marker": 0,
            "hold_lines": [HOLD_LINE], "clean": CLEAN}
    assert got == want, _diff("RB2", got, want)


@pytest.mark.asyncio
async def test_rb3_priority_on_same_bound(monkeypatch, tap, request):
    """RB3: RB1 with the genuine-priority switch on: the same zero counts."""
    _set_switch(monkeypatch, "true")
    monkeypatch.setenv("ENABLE_GENUINE_PRICE_PRIORITY", "true")
    monkeypatch.setenv("GENUINE_MIN_BUDGET_SECONDS", "0.5")
    h = _b_race(monkeypatch)
    await h.run(outer=scs._PRICE_RACE_TIMEOUT)
    # Reserve 0.5: the shopping clamp is about 2.45 s (> 0.5) and the harvest wait about 1.95 s
    # (> 0.3): nothing is clamped; the hold ends after the cut as in RB1.
    got = {
        "outcome": h.outcome, "tier2_search": len(h.organic.times), "tier3_model": len(h.t3spy.times),
        "writes": h.writes(), "hold_lines": tap.hold_lines(),
        "clean": await _settle(h, tap, request),
    }
    want = {"outcome": "timeout", "tier2_search": 0, "tier3_model": 0, "writes": ZERO_WRITES,
            "hold_lines": [HOLD_LINE], "clean": CLEAN}
    assert got == want, _diff("RB3", got, want)


@pytest.mark.asyncio
async def test_rb4_uncapped_caller_runs_the_tail_after_the_limit(monkeypatch, tap, request):
    """RB4: a caller without a cut runs the later stages after the wait, at the race limit."""
    _set_switch(monkeypatch, "true")
    monkeypatch.setattr(scs, "_PRICE_RACE_TIMEOUT", 1.5)
    h = _b_race(monkeypatch)
    await h.run()
    # Limit 1.5. On: 4.2 sets not_before = t42 + 1.5 and the shopping fake starts after 4.2 by
    # synchronous work only, so the hold ends at about t_shop_start + 1.5 (the search ends at 0.3,
    # the shopping at 0.5, the fall-through at about 0.5) and Tier 2 follows at once: in
    # [1.4, 1.75] (the window of the spec, never widened). Base: 0.5 + 0.3 = about 0.8 (< 1.4).
    # A literal 15.0 limit gives 15; a full limit from the fall-through gives 0.5 + 1.5 = 2.0.
    t2 = (h.organic.times[0] - h.shop.start) if h.organic.times else None
    got = {
        "tier2_in_window": t2 is not None and 1.4 <= t2 <= 1.75,
        "terminal": h.result_key() in (("local_bhd", 35.0), ("converted_usd", 30.0)),
        "hold_lines": tap.hold_lines(),
        "clean": await _settle(h, tap, request),
    }
    want = {"tier2_in_window": True, "terminal": True, "hold_lines": [HOLD_LINE], "clean": CLEAN}
    assert got == want, _diff("RB4", got, want) + "; tier 2 at %r s" % t2


# ===========================================================================
# RED rows: the two log-only lines in the render wrappers (ruling ORCH-SLOW1-A point 5)
# ===========================================================================

HOST_R = "shop-r.invalid"
URL_R = "https://shop-r.invalid/p/item-1"
PRIVATE_URL = "https://shop-r.invalid/products/velvora-quiet-amber-mist?q=Velvora+Quiet+Amber+Mist&ref=k9q"
FAKE_CRED = "FAKECRED-7Q2Z"
_DONE_RE = re.compile(r"^RENDER_CALL_DONE((?: [a-z_]+=\S+)+)$")


def _wrapper(provider):
    return scs._firecrawl_scraper if provider == "firecrawl" else scs._scrapedo_scraper


def _answer(provider, status, exc=None, event=None):
    html = "<html><body>item</body></html>" if status == 200 else None
    cost = 5 if status else 0

    async def answer():
        if exc is not None:
            raise exc
        if event is not None:
            await event.wait()
        return (html, status) if provider == "firecrawl" else (html, status, cost)

    return answer


def _render_seams(monkeypatch, provider, answer, timings=True):
    """RL harness: the wrapper driven directly; the provider, its gate, the usage records and the
    page parse are faked; the timings switch as the row says."""
    monkeypatch.setattr(scs, "_DEBUG_STAGE_TIMINGS", timings)
    monkeypatch.setattr(scs, "_debug_timings_enabled", lambda: timings)

    async def gate_ok(*a, **k):
        return True

    monkeypatch.setattr(scs, "_provider_gate_ok_async", gate_ok)
    for n in ("record_usage", "record_success", "record_failure", "_record_provider_attempt"):
        monkeypatch.setattr(scs, n, lambda *a, **k: None)
    monkeypatch.setattr(scs, "_extract_price_from_html_maybe_offloaded", _no_answer)
    monkeypatch.setattr(scs, "validate_scrape_url", lambda *a, **k: True)
    mod = scs.firecrawl_service if provider == "firecrawl" else scs.scrapedo_service
    attr = "scrape_page_with_status" if provider == "firecrawl" else "render_page_with_status"
    calls = []

    async def fake(url, *a, **k):
        calls.append(url)
        return await answer()

    monkeypatch.setattr(mod, "is_available", lambda: True)
    monkeypatch.setattr(mod, attr, fake)
    return calls


def _done_problems(line, provider, status):
    """The line holds the four fields only: stage (naming the provider), host, ms (an integer),
    outcome (the status integer); no address beyond the host, no product text."""
    m = _DONE_RE.match(line)
    if not m:
        return ["not 'RENDER_CALL_DONE key=value ...'"]
    pairs = [p.split("=", 1) for p in m.group(1).split()]
    fields = dict(pairs)
    problems = []
    if len(fields) != len(pairs) or set(fields) != {"stage", "host", "ms", "outcome"}:
        problems.append("fields %s" % [k for k, _v in pairs])
    if provider not in fields.get("stage", ""):
        problems.append("stage %r" % fields.get("stage"))
    if fields.get("host") != HOST_R:
        problems.append("host %r" % fields.get("host"))
    if not fields.get("ms", "").isdigit():
        problems.append("ms %r" % fields.get("ms"))
    if re.sub(r"\D", "", fields.get("outcome", "")) != str(status):
        problems.append("outcome %r" % fields.get("outcome"))
    low = line.lower()
    problems += ["holds %r" % w for w in ("http", "/p/", "velvora", "quiet amber") if w in low]
    return problems


async def _done_line_row(monkeypatch, tap, provider):
    got, want = {}, {}
    for status in (200, 403, 0):
        tap.clear()
        calls = _render_seams(monkeypatch, provider, _answer(provider, status))
        out = await _wrapper(provider)(URL_R, FULL, "BHD", HOST_R)
        lines = tap.done_lines()
        got[status] = {
            "provider_called": len(calls), "returned_none": out is None, "lines": len(lines),
            "problems": _done_problems(lines[0], provider, status) if lines else ["no line"],
        }
        want[status] = {"provider_called": 1, "returned_none": True, "lines": 1, "problems": []}
    return got, want


@pytest.mark.asyncio
async def test_rl1_firecrawl_done_line_four_fields(monkeypatch, tap):
    """RL1: one line per returned Firecrawl call (200, 403, 0) with the four fields only."""
    got, want = await _done_line_row(monkeypatch, tap, "firecrawl")
    assert got == want, _diff("RL1", got, want)


@pytest.mark.asyncio
async def test_rl2_scrapedo_done_line_four_fields(monkeypatch, tap):
    """RL2: one line per returned Scrape.do call (200, 403, 0) with the four fields only."""
    got, want = await _done_line_row(monkeypatch, tap, "scrapedo")
    assert got == want, _diff("RL2", got, want)


# ===========================================================================
# PIN rows
# ===========================================================================

@pytest.mark.asyncio
async def test_p1_off_values_keep_todays_order(monkeypatch, tap, request):
    """P1: with the switch off (every off value), no site: call before the shopping stage ends; the
    inline discovery then sends its three default queries after it; no early line."""
    h = _Race(monkeypatch, shopping_delay=1.0, harvest=[PAGE_CANDIDATE], fan=FAN_WIN)
    got_values = {}
    for value in OFF_VALUES:
        _set_switch(monkeypatch, value)
        h.reset()
        tap.clear()
        await h.run()
        got_values[repr(value)] = {
            "before": len(h.calls_before_shop_end()),
            "after": sorted(q for _t, q in h.calls_after_shop_end()),
            "early_lines": len(tap.early_lines()),
        }
    want_one = {"before": 0, "after": sorted([DEFAULT_BH, DEFAULT_GLOBAL, DEFAULT_GCC]), "early_lines": 0}
    got = {"values": got_values, "clean": await _settle(h, tap, request)}
    want = {"values": {repr(v): want_one for v in OFF_VALUES}, "clean": CLEAN}
    assert got == want, _diff("P1", got, want)


@pytest.mark.asyncio
async def test_p2_no_discovery_only_shop_sends_no_search(monkeypatch, tap, request):
    """P2: switch on, an Algolia store, no shop reachable only through the search: no search."""
    _set_switch(monkeypatch, "true")
    h = _Race(monkeypatch, rows=(_src("direct-a.invalid", "woo_store_json"),),
              algolia_price=_genuine(ALGOLIA_HOST, 44.0))
    await h.run()
    got = {"calls": len(h.search.calls), "result": h.result_key(), "clean": await _settle(h, tap, request)}
    want = {"calls": 0, "result": ("local_bhd", 44.0), "clean": CLEAN}
    assert got == want, _diff("P2", got, want)


@pytest.mark.asyncio
async def test_p2b_out_of_scope_category_on_literal_registry_sends_no_search(monkeypatch, tap, request):
    """P2b: switch on, a category outside the scope on the real literal registry (it has an Algolia
    store and shops reachable only through the search; every adapter fetcher faked): no search."""
    _set_switch(monkeypatch, "true")
    _literal_registry(monkeypatch)
    h = _Race(monkeypatch, category="fashion", name="Linen Field Shirt", real_registry=True,
              algolia_price=_genuine(ALGOLIA_HOST, 18.5))
    facts = {
        "has_algolia": bool(scs.get_algolia_sources_for_category("fashion")),
        "has_discovery_only": bool(scs._bahrain_discovery_only_sources("fashion")),
    }
    await h.run()
    got = {"facts": facts, "calls": len(h.search.calls), "result_method": (h.result or {}).get("source_method"),
           "clean": await _settle(h, tap, request)}
    want = {"facts": {"has_algolia": True, "has_discovery_only": True}, "calls": 0,
            "result_method": "local_bhd", "clean": CLEAN}
    assert got == want, _diff("P2b", got, want) + " (facts False: the literal registry moved)"


@pytest.mark.asyncio
async def test_p3_supplement_never_sends_the_early_query(monkeypatch, tap, request):
    """P3: a supplement name (scope patched to include its category) never sends the early local
    site search; the race ends at the adapter direct hit before any supplement fetcher."""
    _set_switch(monkeypatch, "true")
    monkeypatch.setattr(scs, "_EARLY_SITE_DISCOVERY_CATEGORIES", frozenset({"fragrances", "other"}),
                        raising=False)
    h = _Race(monkeypatch, category="other", name=SUPP_NAME, rows=NINE_ONLY,
              hang=("bahrain", "authorized", "gcc"),
              jsonapi=(_src("direct-j.invalid", "json_api"),), jsonapi_price=_genuine("direct-j.invalid", 39.0))
    await h.run()
    got = {
        "shopping_awaited": len(h.shop.starts), "result": h.result_key(), "calls": len(h.search.calls),
        "early_lines": len(tap.early_lines()),
        "supplement_fetchers": {n: s.await_count for n, s in h.suppl.items()},
        "clean": await _settle(h, tap, request),
    }
    want = {
        "shopping_awaited": 0, "result": ("local_bhd", 39.0), "calls": 0, "early_lines": 0,
        "supplement_fetchers": {n: 0 for n in h.suppl}, "clean": CLEAN,
    }
    assert got == want, _diff("P3", got, want)


@pytest.mark.asyncio
async def test_p4_page_scrape_off_sends_no_site_search(monkeypatch, tap, request):
    """P4: switch on, the page scrape constant off: no site: search."""
    _set_switch(monkeypatch, "true")
    h = _Race(monkeypatch)
    monkeypatch.setattr(scs, "ENABLE_PAGE_SCRAPE", False)
    await h.run()
    got = {"site_queries": [q for _t, q, _k in h.search.calls if "site:" in q],
           "outcome": h.outcome, "clean": await _settle(h, tap, request)}
    want = {"site_queries": [], "outcome": "returned", "clean": CLEAN}
    assert got == want, _diff("P4", got, want)


@pytest.mark.asyncio
async def test_p5_no_algolia_store_decides_as_today_reads_no_switch(monkeypatch, tap, request):
    """P5: switch on, no Algolia store: today's decision, the default query, no switch read."""
    _set_switch(monkeypatch, "true")
    pred = getattr(scs, "_early_site_discovery", None)
    pred_calls = []

    def pred_spy(*a, **k):
        pred_calls.append(a)
        return pred(*a, **k) if pred is not None else False

    monkeypatch.setattr(scs, "_early_site_discovery", pred_spy, raising=False)
    shop_row = (_src("reseller-a.invalid", shopify=True),)
    cases = {
        "shopify_and_disc_only": TWO_ONLY,
        "shopify_only": (_src("direct-a.invalid", "woo_store_json"),),
    }
    got, want = {}, {}
    for case, rows in cases.items():
        h = _Race(monkeypatch, algolia=False, shopify=shop_row, rows=rows, shopping_delay=0.5)
        reads = _getenv_spy(monkeypatch)
        del pred_calls[:]
        await h.run()
        monkeypatch.setattr(os, "getenv", _REAL_GETENV)
        got[case] = {
            "switch_reads": reads.count(SWITCH),
            "early": h.early_by_tier().get("bahrain"),
            "site_before_shop_end": len(h.calls_before_shop_end()),
            "clean": await _settle(h, tap, request),
        }
        want[case] = {
            "switch_reads": 0,
            "early": DEFAULT_BH if case == "shopify_and_disc_only" else None,
            "site_before_shop_end": 3 if case == "shopify_and_disc_only" else 0,
            "clean": CLEAN,
        }
        if case == "shopify_and_disc_only":
            got[case]["predicate_calls"] = len(pred_calls)
            want[case]["predicate_calls"] = 0
    assert got == want, _diff("P5", got, want)



def test_p6_registry_facts_fragrances(monkeypatch):
    """P6: with the catalog rows the scope's category has an Algolia store and at least 8 shops
    reachable only through the search; on the literal registry it has no Algolia store (why the
    change is inert in tests that do not rebuild the registry)."""
    _literal_registry(monkeypatch)
    literal = {"algolia": len(scs.get_algolia_sources_for_category(CAT))}
    _catalog_registry(monkeypatch)
    catalog = {
        "has_algolia": len(scs.get_algolia_sources_for_category(CAT)) >= 1,
        "has_8_only": len(scs._bahrain_discovery_only_sources(CAT)) >= 8,
    }
    got = {"literal": literal, "catalog": catalog}
    want = {"literal": {"algolia": 0},
            "catalog": {"has_algolia": True, "has_8_only": True}}
    assert got == want, _diff("P6", got, want) + " (a failure here means the registry moved)"


@pytest.mark.asyncio
async def test_p7_switch_off_prefetch_path_keeps_default_query(monkeypatch, tap, request):
    """P7: switch off (every off value), no Algolia store, a Shopify row and a shop reachable only
    through the search (today's prefetch fires): the default query, no early line, no switch read."""
    shop_row = (_src("reseller-a.invalid", shopify=True),)
    h = _Race(monkeypatch, algolia=False, shopify=shop_row, rows=TWO_ONLY, shopping_delay=0.5)
    got_values = {}
    for value in OFF_VALUES:
        _set_switch(monkeypatch, value)
        h.reset()
        tap.clear()
        reads = _getenv_spy(monkeypatch)
        await h.run()
        monkeypatch.setattr(os, "getenv", _REAL_GETENV)
        got_values[repr(value)] = {
            "early_bahrain": h.early_by_tier().get("bahrain"),
            "early_lines": len(tap.early_lines()),
            "switch_reads": reads.count(SWITCH),
        }
    want_one = {"early_bahrain": DEFAULT_BH, "early_lines": 0, "switch_reads": 0}
    got = {"values": got_values, "clean": await _settle(h, tap, request)}
    want = {"values": {repr(v): want_one for v in OFF_VALUES}, "clean": CLEAN}
    assert got == want, _diff("P7", got, want)


@pytest.mark.asyncio
async def test_pb1_switch_off_tail_unchanged(monkeypatch, tap, request):
    """PB1: the RB4 setup with the switch off: the tail starts as today, no hold. [no_algolia_prefetch]
    covers a category whose prefetch fires today."""
    monkeypatch.setattr(scs, "_PRICE_RACE_TIMEOUT", 1.5)
    cases = (
        ("absent", None, {}),
        ("false", "false", {}),
        ("no_algolia_prefetch", None, dict(algolia=False, shopify=(_src("reseller-a.invalid", shopify=True),))),
    )
    got, want = {}, {}
    for case, value, opts in cases:
        _set_switch(monkeypatch, value)
        tap.clear()
        h = _b_race(monkeypatch, **opts)
        await h.run()
        # Base and after: Tier 2 at about 0.8 s (inline) or 0.5 s (prefetched): before 1.2 s. A hold
        # would put it at 1.4 s or later.
        t2 = (h.organic.times[0] - h.shop.start) if h.organic.times else None
        got[case] = {"tier2_before_1_2": t2 is not None and t2 < 1.2, "hold_lines": tap.hold_lines(),
                     "result": h.result_key(), "clean": await _settle(h, tap, request)}
        want[case] = {"tier2_before_1_2": True, "hold_lines": [], "result": ("local_bhd", 35.0),
                      "clean": CLEAN}
    assert got == want, _diff("PB1", got, want)


@pytest.mark.asyncio
async def test_pb2_escalation_not_fired_tail_not_held(monkeypatch, tap, request):
    """PB2: switch on, no escalation: the early tasks are cancelled and the tail is not held."""
    _set_switch(monkeypatch, "true")
    monkeypatch.setattr(scs, "_PRICE_RACE_TIMEOUT", 1.5)
    h = _b_race(monkeypatch, escalate=False)
    await h.run()
    t2 = (h.organic.times[0] - h.shop.start) if h.organic.times else None
    got = {"tier2_before_1_2": t2 is not None and t2 < 1.2, "hold_lines": tap.hold_lines(),
           "clean": await _settle(h, tap, request)}
    want = {"tier2_before_1_2": True, "hold_lines": [], "clean": CLEAN}
    assert got == want, _diff("PB2", got, want)


@pytest.mark.asyncio
async def test_pb3_page_reading_win_returns_before_the_limit(monkeypatch, tap, request):
    """PB3: switch on, a page-reading winner returns before the limit; no Tier 2, no hold."""
    _set_switch(monkeypatch, "true")
    h = _b_race(monkeypatch, harvest=[PAGE_CANDIDATE], fan=FAN_WIN)
    await h.run()
    # Limit 3.0. Base: 0.05 + 0.5 + 0.3 = about 0.85 s; on: about 0.55 s; a hold before the harvest
    # would make it 3.0 s.
    got = {"result": h.result_key(), "fast": (h.t_end - h.t_run) < 1.5, "tier2": len(h.organic.times),
           "hold_lines": tap.hold_lines(), "clean": await _settle(h, tap, request)}
    want = {"result": ("page_scrape_jsonld", 41.0), "fast": True, "tier2": 0, "hold_lines": [],
            "clean": CLEAN}
    assert got == want, _diff("PB3", got, want)


@pytest.mark.asyncio
async def test_pb4_reseller_fallback_returns_before_the_limit(monkeypatch, tap, request):
    """PB4: switch on, a parked reseller hit and a missed page reading: the reseller price returns
    before the limit; no hold."""
    _set_switch(monkeypatch, "true")
    h = _b_race(monkeypatch, shopify=(_src("reseller-a.invalid", shopify=True),),
                shopify_price=_genuine("reseller-a.invalid", 37.0, "shopify_json"))
    await h.run()
    got = {"result": h.result_key(), "fast": (h.t_end - h.t_run) < 1.5, "hold_lines": tap.hold_lines(),
           "clean": await _settle(h, tap, request)}
    want = {"result": ("shopify_json", 37.0), "fast": True, "hold_lines": [], "clean": CLEAN}
    assert got == want, _diff("PB4", got, want)


@pytest.mark.asyncio
async def test_rl3_no_done_line_on_raise_or_cancel(monkeypatch, tap):
    """RL3 (pin): a provider call that raises (its own error line) or is cancelled writes no done
    line."""
    got, want = {}, {}
    for provider in ("firecrawl", "scrapedo"):
        tap.clear()
        calls = _render_seams(monkeypatch, provider, _answer(provider, 0, exc=RuntimeError("boom")))
        await _wrapper(provider)(URL_R, FULL, "BHD", HOST_R)
        errors = [m for m in tap.messages() if m.startswith("[ADAPTER DROP] fanout:%s:" % provider) and ": ERROR " in m]
        got[provider + "_raise"] = {"called": len(calls), "error_lines": len(errors), "done": len(tap.done_lines())}
        want[provider + "_raise"] = {"called": 1, "error_lines": 1, "done": 0}
        tap.clear()
        event = asyncio.Event()
        calls = _render_seams(monkeypatch, provider, _answer(provider, 200, event=event))
        task = asyncio.ensure_future(_wrapper(provider)(URL_R, FULL, "BHD", HOST_R))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        got[provider + "_cancel"] = {"called": len(calls), "cancelled": task.cancelled(), "done": len(tap.done_lines())}
        want[provider + "_cancel"] = {"called": 1, "cancelled": True, "done": 0}
    assert got == want, _diff("RL3", got, want)


@pytest.mark.asyncio
async def test_rl4_done_line_gated_on_timings(monkeypatch, tap):
    """RL4 (pin): with the stage-timings switch off a returned call writes no done line."""
    got, want = {}, {}
    for provider in ("firecrawl", "scrapedo"):
        tap.clear()
        calls = _render_seams(monkeypatch, provider, _answer(provider, 200), timings=False)
        await _wrapper(provider)(URL_R, FULL, "BHD", HOST_R)
        got[provider] = {"called": len(calls), "done": len(tap.done_lines())}
        want[provider] = {"called": 1, "done": 0}
    assert got == want, _diff("RL4", got, want)


@pytest.mark.asyncio
async def test_rl5_done_line_holds_no_private_text(monkeypatch, tap):
    """RL5 (pin, the ruling's point 5): a call whose address carries a path, a query string and a
    product name, with a recognisable fake provider credential, logs no line holding any of them;
    a done line, when written, holds the host."""
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-" + FAKE_CRED)
    monkeypatch.setenv("SCRAPEDO_API_TOKEN", "sd-" + FAKE_CRED)
    forbidden = ("/products/", "?q=", "ref=k9q", "velvora", "quiet amber", FAKE_CRED.lower())
    got, want = {}, {}
    for provider in ("firecrawl", "scrapedo"):
        for status in (200, 403, 0):
            tap.clear()
            calls = _render_seams(monkeypatch, provider, _answer(provider, status))
            await _wrapper(provider)(PRIVATE_URL, FULL, "BHD", HOST_R)
            msgs = tap.messages()
            key = "%s_%d" % (provider, status)
            got[key] = {
                "called": len(calls),
                "leaks": sorted({w for m in msgs for w in forbidden if w in m.lower()}),
                "done_without_host": [m for m in tap.done_lines() if ("host=" + HOST_R) not in m],
            }
            want[key] = {"called": 1, "leaks": [], "done_without_host": []}
    assert got == want, _diff("RL5", got, want)
