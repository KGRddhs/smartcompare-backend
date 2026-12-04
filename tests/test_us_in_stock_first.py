"""US IN-STOCK-FIRST (ENABLE_IN_STOCK_FIRST, default OFF, read per call): an out-of-stock page does
not end the page race.

Rule: when the page the race would choose is explicitly out of stock, the race goes on inside the
same budgets. A page that says it is in stock replaces it if its size, price and currency fit and it
passes the price floors; else today's page stays. No new fetch. Switch off, or the exact price gate
off: nothing changes.

Every row drives the REAL _get_price, the REAL fan_out_price_lookup and the real reader wrapper; only
the page READING is stubbed (price and stock handed in, after a short delay), except in the rows that
feed real HTML through the extractor; the render-wave rows use stand-in readers with the real ranks. No fan-out result is written by hand: the race itself decides what a
row returns (B3 sets the held page by hand, B4 calls one reading function). The network leaves around it are stubbed; hosts are example.com. ASCII, LF.

RED: fails on main 9cf3b6da on an assertion and passes once the unit is built (RED_IDS below).
Every other id is a pin: it passes on main and after the unit, except BUILD_IDS, which were added with
the build and fail on main too.
"""
from __future__ import annotations

import asyncio
import copy
import os
import time
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest

os.environ.setdefault("OPENAI_API_KEY", "sk" + "-test-dummy")

import app.main  # noqa: F401,E402  (FIRST: the dotenv guard)
import app.services.price_service as ps  # noqa: E402
import app.services.structured_comparison_service as scs  # noqa: E402

FLAG = "ENABLE_IN_STOCK_FIRST"
EXACT, PNL, LMG, FOLD = (
    "ENABLE_EXACT_PRICE_GATE", "ENABLE_PRICE_NOT_LOST", "ENABLE_LISTING_MATCH_GUARD", "ENABLE_MATCH_FOLD",
)
PRIORITY = "ENABLE_GENUINE_PRICE_PRIORITY"
FRAG = "fragrances"
TYPED = "Dior Sauvage EDP 100ml"
TYPED_NO_SIZE = "Dior Sauvage EDP"
TITLE = "Dior Sauvage Eau de Parfum 100ml"
A, B, C, R = ("shop-a.example.com", "shop-b.example.com", "shop-c.example.com", "shop-r.example.com")
SLOW = 5.0  # a page reader that would answer far too late: it must be cancelled, never awaited
BUILD_IDS = ("test_us_b1_a_shop_page_that_says_in_stock_replaces", "test_us_b2_refused_pages_never_become_alternates",
             "test_us_b3_a_cut_search_returns_the_held_page", "test_us_b4_a_page_states_its_own_stock")

_MIXES = [(e, p, l, f) for e in (1, 0) for p in (0, 1) for l in (0, 1) for f in (0, 1)]
_MIX_IDS = ["exact%d_pnl%d_lmg%d_fold%d" % m for m in _MIXES]
RED_IDS = tuple(
    ["test_us_r1_an_in_stock_page_replaces_the_winner",
     "test_us_r2_the_slow_reader_is_cancelled_once_an_in_stock_page_came",
     "test_us_r3_the_parked_reseller_hit_replaces_the_winner",
     "test_us_r4_two_out_of_stock_pages_then_an_in_stock_one",
     "test_us_r5_render_wave_in_stock_page_of_a_lower_rank",
     "test_us_r6_one_store_write_with_the_in_stock_price",
     "test_us_w_r1_with_the_priority_switch_on"]
    + ["test_us_w_r1[%s]" % i for m, i in zip(_MIXES, _MIX_IDS) if m[0] == 1]
)


# --------------------------------------------------------------------------- fixtures
@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name in ("WARMER_CONTEXT", "PRICE_CACHE_BUST"):
            monkeypatch.delenv(name, raising=False)
    yield


def on(mp):
    mp.setenv(FLAG, "true")


class Page:
    """One shop page of a row: what its reader finds there, and how long the read takes."""

    def __init__(self, host, amount, stock=True, after=0.02, *, name=TITLE, size="100ml",
                 original="BHD", html=None, empty=False, block=0.0):
        self.host, self.amount, self.stock, self.after = host, amount, stock, after
        self.name, self.size, self.original = name, size, original
        self.html, self.empty, self.block = html, empty, block
        self.url = "https://%s/products/dior-sauvage-eau-de-parfum-100ml" % host

    def price(self):
        """The page's price dict as the page reader returns it (extract_price_from_html)."""
        raw = {"amount": self.amount, "original_currency": self.original, "currency": "BHD",
               "retailer": self.host, "url": self.url, "in_stock": self.stock, "confidence": 1.0,
               "estimated": False, "source_method": "page_scrape"}
        if self.name is not None:
            raw["name"] = self.name
        if self.size:
            raw["size"] = self.size
        return raw


def rendered(page, rank, method):
    """A stand-in render reader with the real rank; returns the candidate after the page's delay."""
    raw = page.price()
    raw["source_method"] = method

    async def read(_product):
        await asyncio.sleep(page.after)
        return {"value": page.amount, "source_method": method, "rank": rank, "raw_data": copy.deepcopy(raw)}
    return read


def reseller_hit(amount=47.0, stock=True, size="100ml"):
    url = "https://%s/products/dior-sauvage-eau-de-parfum-100ml" % R
    return {"amount": amount, "currency": "BHD", "original_currency": "BHD", "retailer": R, "url": url,
            "in_stock": stock, "estimated": False, "confidence": 0.9, "source_method": "shopify_json",
            "title": TITLE, "name": TITLE, "size": size}


class Run:
    """One price search; keeps what the rows read."""

    def __init__(self):
        self.price, self.svc = None, None
        self.persisted, self.started, self.cut, self.render_waves = [], [], [], 0
        self.elapsed = 0.0

    @property
    def stash(self):
        return [c for pool in self.svc._price_candidates.values() for c in pool]


def drive(mp, pages, *, typed=TYPED, reseller=None, render=None, render_only=False, compare_in=None,
          category=FRAG):
    """The REAL _get_price with the network leaves stubbed. `pages` = the shops whose pages the curl
    wave reads; `render` = stand-in readers for the paid wave; `reseller` = the Shopify reseller hit."""
    run = Run()
    svc = run.svc = scs.StructuredComparisonService()
    by_host = {p.host: p for p in pages}
    for name in ("get_cached", "set_cached", "get_negative_cache", "set_negative_cache"):
        mp.setattr(scs, name, lambda *a, **k: None)
    mp.setattr(scs, "validate_price_query", lambda *a, **k: True)

    async def _none(*a, **k):
        return None
    mp.setattr("app.services.product_data_service.get_cached_price", _none, raising=False)
    mp.setattr(svc, "_save_price_to_db", lambda *a, **k: None, raising=False)

    async def _persist(cache_key, price_obj, *a, **k):
        run.persisted.append(copy.deepcopy(price_obj))
    mp.setattr(svc, "_persist_genuine_price", _persist)
    mp.setattr(scs, "_should_escalate_price_scrape", lambda *a, **k: True)
    for name in (
        "get_shopify_sources_for_category", "get_algolia_sources_for_category",
        "get_sitemap_sources_for_category", "get_jsonapi_sources_for_category",
        "get_woo_sources_for_category", "get_salla_sources_for_category",
        "get_occ_sources_for_category", "get_magento_gql_sources_for_category",
        "get_unbxd_sources_for_category", "get_restjson_sources_for_category",
        "get_noon_sources_for_category", "get_gcc_shopify_pagescrape_sources_for_category",
    ):
        mp.setattr(scs, name, lambda c: [])
    mp.setattr(scs, "sitemap_discovery_is_cold", lambda c: False)
    mp.setattr(scs, "sitemap_unbuilt_domains", lambda c: [])
    mp.setattr(scs, "ENABLE_PAGE_SCRAPE", True)
    mp.setattr(scs, "get_official_domain", lambda *a, **k: None)
    if reseller is not None:
        mp.setattr(scs, "get_shopify_sources_for_category", lambda c: [SimpleNamespace(domain=R)])

        async def _shop(domain, product_name, currency="BHD", resolved_category=None):
            return copy.deepcopy(reseller)
        mp.setattr(scs, "fetch_shopify_price", _shop)

    async def _shopping(*a, **k):
        return {"shopping": [], "organic": [], "shopping_region": "bahrain"}
    mp.setattr(scs, "search_product_prices", _shopping)
    mp.setattr(scs, "extract_price_from_shopping", lambda *a, **k: None)

    async def _no_organic(*a, **k):
        return {"organic": [], "knowledge_graph": None}
    mp.setattr(scs, "search_price_organic", _no_organic, raising=False)

    async def _no_extract(*a, **k):
        return None, {}
    mp.setattr(scs, "extract_price", _no_extract)
    mp.setattr(scs, "extract_price_from_training_data", _no_extract)

    async def _search(*a, **k):
        return {"organic": []}
    mp.setattr(scs, "search_web", _search)
    harvest = [(p.url, p.host, "route-" + p.host, 1.0) for p in pages]
    mp.setattr(scs, "_harvest_candidate_urls", lambda *a, **k: list(harvest))
    mp.setattr(scs, "_merge_organic_pdp_harvest", lambda cu, hv, *a, **k: (cu, hv))
    mp.setattr(scs, "validate_scrape_url", lambda *a, **k: True)
    mp.setattr(scs, "is_render_only_domain", lambda *a, **k: render_only)

    # The page fetch: the only stub inside the race. It answers after the page's delay.
    async def _html(url, domain, *a, **k):
        page = by_host.get(urlparse(url).netloc)
        return page.html if page is not None else None
    mp.setattr(ps, "curl_fetch_html_same_site", _html)

    async def _fetch(url, full_name, currency="BHD", *a, **k):
        host = urlparse(url).netloc
        page = by_host[host]
        run.started.append(host)
        try:
            await asyncio.sleep(page.after)
            if page.block:
                time.sleep(page.block)  # a reader that holds the event loop
            if page.html is not None:
                return await ps.fetch_page_price(url, full_name, currency, **k)
            if page.empty:
                return {"_got_html": True}
            raw = page.price()
            if not ps.exact_gate_enabled():
                raw.pop("name", None)  # a page carries no name while the exact price gate is off
            return raw
        except asyncio.CancelledError:
            run.cut.append(host)
            raise
    mp.setattr(scs, "fetch_page_price", _fetch)

    real_build = scs._build_escalation_scrapers

    def _build(**k):
        if k.get("wave") == "render":
            run.render_waves += 1
            return [r for r in (render or [])]
        return real_build(**k)
    mp.setattr(scs, "_build_escalation_scrapers", _build)

    async def _go():
        if compare_in is not None:
            svc._compare_deadline = time.monotonic() + compare_in
        return await asyncio.wait_for(
            svc._get_price("", typed, None, "bahrain", typed, nocache=True, category=category), timeout=20)
    t0 = time.monotonic()
    run.price = asyncio.run(_go())
    run.elapsed = time.monotonic() - t0
    return run


def assert_winner(run, amount, stock):
    assert isinstance(run.price, dict), run.price
    assert (run.price.get("amount"), run.price.get("in_stock")) == (amount, stock), run.price


OOS = Page(A, 42.0, False, 0.02)  # the out-of-stock page every row starts with


# --------------------------------------------------------------------------- RED
def test_us_r1_an_in_stock_page_replaces_the_winner(monkeypatch):
    """R1: the first page is out of stock, another page of the same size is in stock a moment later."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 0.2)])
    assert_winner(run, 45.0, True)


def test_us_r2_the_slow_reader_is_cancelled_once_an_in_stock_page_came(monkeypatch):
    """R2: the race ends at the in-stock page, not at the slow third reader; no reader is started twice."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 0.2), Page(C, 46.0, True, SLOW)])
    assert_winner(run, 45.0, True)
    assert run.elapsed < 2.5, run.elapsed
    assert sorted(run.started) == sorted([A, B, C]) and run.cut == [C], (run.started, run.cut)


def test_us_r3_the_parked_reseller_hit_replaces_the_winner(monkeypatch):
    """R3: every page is out of stock or empty; a Shopify reseller found earlier is in stock."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 43.0, empty=True, after=0.1)], reseller=reseller_hit())
    assert_winner(run, 47.0, True)
    assert [r["route"] for r in run.svc._tier15_routes.values()] == ["shopify_fallback"]


def test_us_r4_two_out_of_stock_pages_then_an_in_stock_one(monkeypatch):
    """R4: a second out-of-stock page does not end the race either."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 43.0, False, 0.1), Page(C, 44.0, True, 0.2)])
    assert_winner(run, 44.0, True)


def test_us_r5_render_wave_in_stock_page_of_a_lower_rank(monkeypatch):
    """R5: the paid wave finds an out-of-stock page of rank 90, then an in-stock page of rank 70."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS], render_only=True, render=[
        rendered(Page(A, 42.0, False, 0.02), 90, "firecrawl_brand_domain"),
        rendered(Page(B, 45.0, True, 0.2), 70, "scrapedo_rendered")])
    assert_winner(run, 45.0, True)


def test_us_r6_one_store_write_with_the_in_stock_price(monkeypatch):
    """R6: the one store write holds the in-stock price, not the out-of-stock one."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 0.2)])
    assert [p["amount"] for p in run.persisted] == [45.0]


@pytest.mark.parametrize("mix", _MIXES, ids=_MIX_IDS)
def test_us_w_r1(monkeypatch, mix):
    """W on R1: the flag mix of UL-b. Gate on (exact1): the in-stock page wins; gate off: nothing changes."""
    exact, pnl, lmg, fold = mix
    on(monkeypatch)
    for name, value in ((EXACT, exact), (PNL, pnl), (LMG, lmg), (FOLD, fold)):
        monkeypatch.setenv(name, "true" if value else "false")
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 0.2), Page(C, 46.0, True, SLOW)])
    if exact:
        assert_winner(run, 45.0, True)
    else:
        assert_winner(run, 42.0, False)
        assert sorted(run.cut) == sorted([B, C]), "gate off: the out-of-stock page ended the race at once"
        assert run.elapsed < 2.5, run.elapsed


def test_us_w_r1_with_the_priority_switch_on(monkeypatch):
    """W on R1 with ENABLE_GENUINE_PRICE_PRIORITY on: it changes the race's clock, not this rule."""
    on(monkeypatch)
    monkeypatch.setenv(PRIORITY, "true")
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 0.2)])
    assert_winner(run, 45.0, True)


# --------------------------------------------------------------------------- PINS
def test_us_p1_switch_off_the_out_of_stock_page_ends_the_race(monkeypatch):
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 0.2), Page(C, 46.0, True, SLOW)])
    assert_winner(run, 42.0, False)
    assert sorted(run.cut) == sorted([B, C]) and run.elapsed < 2.5, (run.cut, run.elapsed)


def test_us_p2_no_in_stock_page_leaves_todays_winner_and_stash(monkeypatch):
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 43.0, False, 0.1)])
    assert_winner(run, 42.0, False)
    assert [c["raw_data"]["amount"] for c in run.stash] == [42.0], "today's alternates, no more"


def test_us_p3_an_in_stock_page_of_another_size_does_not_replace(monkeypatch):
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 38.0, True, 0.2, name="Dior Sauvage Eau de Parfum 50ml", size="50ml")],
                typed=TYPED_NO_SIZE)
    assert_winner(run, 42.0, False)


def test_us_p4_a_page_under_the_price_floor_does_not_replace(monkeypatch):
    """P4: 22 BHD is under the 25 BHD floor, though the display gate would show it for this house."""
    on(monkeypatch)
    name = "Al Haramain Amber Oud Gold Edition Eau de Parfum 100ml"
    run = drive(monkeypatch, [Page(A, 27.0, False, 0.02, name=name), Page(B, 22.0, True, 0.2, name=name)],
                typed="Al Haramain Amber Oud Gold Edition EDP 100ml")
    assert_winner(run, 27.0, False)
    assert run.render_waves == 0, "the paid wave was not started by the refusal"


def test_us_p5_a_converted_page_of_the_render_wave_does_not_replace(monkeypatch):
    """P5: the paid reader overwrites the label, so only the original currency shows the conversion."""
    on(monkeypatch)
    converted = Page(B, 41.0, True, 0.2, original="AED")
    run = drive(monkeypatch, [OOS], render_only=True, render=[
        rendered(Page(A, 42.0, False, 0.02), 90, "firecrawl_brand_domain"),
        rendered(converted, 70, "scrapedo_rendered")])
    assert_winner(run, 42.0, False)


def test_us_p7_exact_gate_off_the_switch_does_nothing(monkeypatch):
    on(monkeypatch)
    monkeypatch.setenv(EXACT, "false")
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 0.2), Page(C, 46.0, True, SLOW)])
    assert_winner(run, 42.0, False)
    assert sorted(run.cut) == sorted([B, C]) and run.elapsed < 2.5, (run.cut, run.elapsed)


def test_us_p8a_a_page_after_the_wait_limit_does_not_replace(monkeypatch):
    on(monkeypatch)
    monkeypatch.setattr(ps, "IN_STOCK_HOLD_SECONDS", 0.3, raising=False)
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 1.0), Page(C, 46.0, True, SLOW)])
    assert_winner(run, 42.0, False)
    assert run.elapsed < 2.5, run.elapsed


def test_us_p8b_the_wait_ends_before_the_price_limit(monkeypatch):
    on(monkeypatch)
    monkeypatch.setattr(scs, "_PRICE_RACE_TIMEOUT", 1.2)
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 1.0), Page(C, 46.0, True, SLOW)])
    assert_winner(run, 42.0, False)
    assert run.elapsed < 2.5, run.elapsed


def test_us_p9_an_in_stock_page_first_ends_the_race_at_once(monkeypatch):
    on(monkeypatch)
    run = drive(monkeypatch, [Page(A, 44.0, True, 0.02), Page(B, 42.0, False, 0.2), Page(C, 46.0, True, SLOW)])
    assert_winner(run, 44.0, True)
    assert sorted(run.cut) == sorted([B, C]) and run.elapsed < 2.5, (run.cut, run.elapsed)


def test_us_p10a_a_page_with_unknown_stock_first_ends_the_race_at_once(monkeypatch):
    on(monkeypatch)
    run = drive(monkeypatch, [Page(A, 44.0, None, 0.02), Page(B, 42.0, False, 0.2), Page(C, 46.0, True, SLOW)])
    assert_winner(run, 44.0, None)
    assert sorted(run.cut) == sorted([B, C]) and run.elapsed < 2.5, (run.cut, run.elapsed)


def test_us_p10b_a_page_with_unknown_stock_during_the_wait_neither_ends_nor_replaces(monkeypatch):
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 44.0, None, 0.1), Page(C, 43.0, False, 0.2)])
    assert_winner(run, 42.0, False)


def test_us_p11_the_parked_reseller_hit_must_be_in_stock_and_the_same_size(monkeypatch):
    on(monkeypatch)
    pages = [OOS, Page(B, 43.0, empty=True, after=0.1)]
    run = drive(monkeypatch, pages, reseller=reseller_hit(amount=46.0, stock=False))
    assert_winner(run, 42.0, False)
    run = drive(monkeypatch, pages, reseller=reseller_hit(amount=40.0, size="50ml"))
    assert_winner(run, 42.0, False)


def test_us_p12_every_reader_is_started_exactly_once(monkeypatch):
    on(monkeypatch)
    pages = [OOS, Page(B, 43.0, False, 0.1), Page(C, 44.0, False, 0.15)]
    run = drive(monkeypatch, pages)
    assert_winner(run, 42.0, False)
    assert sorted(run.started) == sorted([A, B, C]), run.started


def shop_page(stock_line):
    """A WooCommerce page in the repo's own shape; only its stock line differs."""
    return SOLD_OUT_SHOP_PAGE.replace("<p class=\"stock out-of-stock\">Out of stock</p>", stock_line)


SOLD_OUT_SHOP_PAGE = (
    "<html><head><title>" + TITLE + "</title>"
    "<meta property=\"og:title\" content=\"" + TITLE + "\"></head><body>"
    "<div class=\"product\"><h1 class=\"product_title\">" + TITLE + "</h1>"
    "<p class=\"price\"><span class=\"woocommerce-Price-amount amount\"><bdi>40.000&nbsp;"
    "<span class=\"woocommerce-Price-currencySymbol\">BHD</span></bdi></span></p>"
    "<p class=\"stock out-of-stock\">Out of stock</p></div></body></html>"
)


def test_us_p13_a_page_that_only_assumes_its_stock_does_not_replace(monkeypatch):
    """P13: a WooCommerce price span says in stock without reading it, while the page's own text says
    sold out. Its price lies inside the band, so only the stock rule can refuse it."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 40.0, html=SOLD_OUT_SHOP_PAGE, after=0.1)])
    assert_winner(run, 42.0, False)


def test_us_b1_a_shop_page_that_says_in_stock_replaces(monkeypatch):
    """B1 (built): a WooCommerce page that itself says it is in stock replaces the held page."""
    on(monkeypatch)
    page = shop_page("<p class=\"stock in-stock\">In stock</p>")
    run = drive(monkeypatch, [OOS, Page(B, 40.0, html=page, after=0.1)])
    assert_winner(run, 40.0, True)


def test_us_b2_refused_pages_never_become_alternates(monkeypatch):
    """B2 (built): the pair's same-size step reads the alternates; a page the checks refused must not be
    there (it could be shown as an available price)."""
    on(monkeypatch)
    run = drive(monkeypatch, [OOS, Page(B, 40.0, html=SOLD_OUT_SHOP_PAGE, after=0.1), Page(C, 45.0, True, 0.2)])
    assert_winner(run, 45.0, True)
    assert sorted(c["raw_data"]["amount"] for c in run.stash) == [42.0, 45.0], run.stash


def test_us_b3_a_cut_search_returns_the_held_page(monkeypatch):
    """B3 (built): when the price limit cuts the search while a page is held, the search answers with that
    page (today's result) and not with a parked converted price."""
    on(monkeypatch)
    svc = scs.StructuredComparisonService()
    key = scs._shopping_cache_key("", TYPED, None)
    svc._parked_price[key] = {"amount": 99.0, "currency": "BHD", "source_method": "converted_usd"}
    svc._held_pages = {key: {"fan": {"best": {"raw_data": OOS.price()}, "hold": {"outcome": "kept"}}}}
    price = svc._price_fallback_on_miss("price", key, FRAG)
    assert (price["amount"], price["in_stock"]) == (42.0, False)


def test_us_b4_a_page_states_its_own_stock():
    """B4 (built): only the page's own product says whether it is in stock, and sold out always wins."""
    from bs4 import BeautifulSoup

    def state(body):
        page = "<html><head><title>" + TITLE + " - Shop</title>" + body + "</head><body></body></html>"
        return ps._page_stock_state(BeautifulSoup(page, "html.parser"))

    def product(name, available):
        return {"@type": "Product", "name": name, "offers": {"availability": "https://schema.org/" + available}}

    def jsonld(*products):
        import json
        return '<script type="application/ld+json">' + json.dumps(list(products)) + "</script>"

    assert state(jsonld(product("Dior Sauvage", "InStock"), product(TITLE, "OutOfStock"))) is False
    assert state(jsonld(product("Dior Sauvage Eau de Parfum 100ml", "InStock"))) is True
    assert state(jsonld(product("Chanel Bleu Perfume", "InStock"))) is None, "another product says nothing here"
    assert state('<p class="stock">Not in stock</p>') is False


def test_us_p20_a_weight_stated_on_one_side_only_does_not_replace(monkeypatch):
    """P20: a sold-out 454 g cream is not replaced by a page that names no size."""
    on(monkeypatch)
    name = "CeraVe Moisturizing Cream"
    run = drive(monkeypatch, [Page(A, 9.0, False, 0.02, name=name + " 454 g", size=None),
                              Page(B, 7.0, True, 0.2, name=name, size=None)],
                typed=name, category="skincare")
    assert_winner(run, 9.0, False)


def test_us_p14_a_held_page_below_the_floor_starts_no_wait(monkeypatch):
    """P14: today the floor refuses this page and the parked reseller hit is shown at once; it stays so."""
    on(monkeypatch)
    name = "Lattafa Yara Eau de Parfum 100ml"
    hit = dict(reseller_hit(amount=23.0), title=name, name=name)
    run = drive(monkeypatch, [Page(A, 20.0, False, 0.02, name=name), Page(B, 24.0, True, SLOW, name=name)],
                typed="Lattafa Yara EDP 100ml", reseller=hit)
    assert_winner(run, 23.0, True)
    assert run.elapsed < 2.5, run.elapsed


def test_us_p15_without_a_size_the_price_must_be_close(monkeypatch):
    """P15: no size on either page; a page at 70 percent of the price may be a smaller bottle."""
    on(monkeypatch)
    plain = "Dior Sauvage Eau de Parfum"
    run = drive(monkeypatch, [Page(A, 44.0, False, 0.02, name=plain, size=None),
                              Page(B, 31.0, True, 0.2, name=plain, size=None)], typed=TYPED_NO_SIZE)
    assert_winner(run, 44.0, False)


def test_us_p19_a_page_that_states_no_size_does_not_replace_a_sized_one(monkeypatch):
    """P19: the held page says 100ml and the other says no size: it may be a smaller bottle."""
    on(monkeypatch)
    plain = "Dior Sauvage Eau de Parfum"
    run = drive(monkeypatch, [OOS, Page(B, 40.0, True, 0.2, name=plain, size=None)], typed=TYPED_NO_SIZE)
    assert_winner(run, 42.0, False)


def test_us_p16_a_blocked_event_loop_never_loses_the_held_page(monkeypatch):
    """P16: a reader holds the event loop past every limit of the wait; the held page is still returned."""
    on(monkeypatch)
    monkeypatch.setattr(scs, "_fan_out_budget_seconds", lambda: 1.0)
    run = drive(monkeypatch, [OOS, Page(B, 43.0, False, 0.3, block=1.2)])
    assert_winner(run, 42.0, False)


def test_us_p17_the_wait_ends_before_the_comparison_deadline(monkeypatch):
    on(monkeypatch)
    monkeypatch.setenv("PHASE2_MIN_RESIDUAL_SECONDS", "0.5")
    run = drive(monkeypatch, [OOS, Page(B, 45.0, True, 1.0), Page(C, 46.0, True, SLOW)], compare_in=2.0)
    assert_winner(run, 42.0, False)
    assert run.elapsed < 2.5, run.elapsed


def test_us_p18_a_sold_out_first_page_of_an_assuming_reader_stays_as_today(monkeypatch):
    """P18: today the WooCommerce reader says 'in stock' without reading it, so the page wins. The stock
    reading of this unit must not change a first page."""
    on(monkeypatch)
    run = drive(monkeypatch, [Page(B, 40.0, html=SOLD_OUT_SHOP_PAGE, after=0.02), Page(A, 42.0, False, 0.5),
                              Page(C, 46.0, True, SLOW)])
    assert_winner(run, 40.0, True)
    assert sorted(run.cut) == sorted([A, C]), run.cut


@pytest.mark.parametrize("mix", _MIXES, ids=_MIX_IDS)
def test_us_w_p2(monkeypatch, mix):
    """W on P2: no in-stock page arrives in any flag mix; today's winner stays."""
    exact, pnl, lmg, fold = mix
    on(monkeypatch)
    for name, value in ((EXACT, exact), (PNL, pnl), (LMG, lmg), (FOLD, fold)):
        monkeypatch.setenv(name, "true" if value else "false")
    run = drive(monkeypatch, [OOS, Page(B, 43.0, False, 0.1)])
    assert_winner(run, 42.0, False)


def test_us_w_p2_with_the_priority_switch_on(monkeypatch):
    on(monkeypatch)
    monkeypatch.setenv(PRIORITY, "true")
    run = drive(monkeypatch, [OOS, Page(B, 43.0, False, 0.1)])
    assert_winner(run, 42.0, False)
