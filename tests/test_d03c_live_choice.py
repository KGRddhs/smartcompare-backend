"""D03c: the live price search asks the house's one host list (app/services/deny_hosts.py).

A listed host is not chosen and none of its pages is read. In a selection with a limit the place it held
stays empty: no other host moves up.

Every listed host of this file is invented and put on the list by the row itself; the rows over the app's own
registry name no host. No network, no database.
"""

from __future__ import annotations

import ast
import asyncio
import logging
import os
import random
import re
from pathlib import Path

os.environ.setdefault("OPENAI_API_KEY", "sk-test-dummy")

import pytest  # noqa: E402

from app.services import deny_hosts  # noqa: E402
from app.services import price_service as ps  # noqa: E402
from app.services import source_router as sr  # noqa: E402
from app.services import structured_comparison_service as scs  # noqa: E402
from tests import test_inc_slow1_early_site_discovery as rig  # noqa: E402

SWITCH = "ENABLE_DATA_GUARDS_V2"
OFF = [None, "", "false", "0", "off", "no", "garbage"]
ON = ["true", " ON ", "1", "yes"]
CLOSED = ("closed-a.example", "closed-b.example")
REAL_CLOSED = deny_hosts.CLOSED_HOSTS
SCS_FILE = Path(scs.__file__)

#: one entry for each way the registry marks how a shop is asked
SHAPES = {
    "shopify": {"is_shopify": True},
    "algolia": {"is_algolia": True},
    "json": {"mechanism": "json_api"},
    "sitemap": {"mechanism": "sitemap"},
    "curl": {"mechanism": "curl"},
    "woo": {"mechanism": "woo_store_json"},
    "salla": {"mechanism": "salla_api"},
    "occ": {"mechanism": "occ_rest"},
    "gql": {"mechanism": "magento_graphql"},
    "unbxd": {"mechanism": "unbxd"},
    "rest": {"mechanism": "rest_json"},
    "noon": {"mechanism": "noon_catalog"},
    "page": {},
    "gcc": {"tier": "gcc"},
    "feed": {"tier": "gcc", "sample_url": "https://shop.example/products.json"},
    "global": {"tier": "global"},
    "review": {"usage": "review"},
}
SELECTORS = sorted(
    n for n in vars(sr) if n.startswith("get_") and n.endswith("_sources_for_category")
)
LIMITS = (1, 2, 5, 8, 30)
#: the selections that cut their list to the first BH_GCC_FANOUT_K rows
CAPPED = {
    "woo": "get_woo_sources_for_category",
    "salla": "get_salla_sources_for_category",
    "occ": "get_occ_sources_for_category",
    "gql": "get_magento_gql_sources_for_category",
    "unbxd": "get_unbxd_sources_for_category",
    "rest": "get_restjson_sources_for_category",
    "noon": "get_noon_sources_for_category",
    "feed": "get_gcc_shopify_pagescrape_sources_for_category",
}


def _clean(monkeypatch):
    """No ambient switch, an empty memo and the two invented hosts on the list."""
    for name in (
        SWITCH,
        "ENABLE_LONGEST_HOST_MATCH",
        "ENABLE_MERCHANT_REGISTRY_DB",
        "ENABLE_ORGANIC_PDP_HARVEST",
        "BH_GCC_FANOUT_K",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sr, "_ROUTABLE_MEMO", None)
    monkeypatch.setattr(sr, "_LOOKUP_MEMO", None)
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", CLOSED)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    _clean(monkeypatch)


def _switch(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)


def _shop(host, **kw):
    kw.setdefault("tier", "bahrain")
    return sr.Source(host, kw.pop("tier"), ("fragrances",), 2.0, **kw)


def _registry(places=(0, 2, 5)):
    """Eight rows for each shape; the rows at ``places`` stand on a listed host."""
    rows = []
    for shape, kw in SHAPES.items():
        for n in range(8):
            apex = CLOSED[n % 2] if n in places else "open.example"
            rows.append(_shop(f"{shape}{n}.{apex}", **kw))
    return rows


def _query_hosts(query):
    return re.findall(r"site:(\S+)", query)


def _choices(category="fragrances"):
    """Every selection of the router for one category: name -> hosts in order."""
    out = {n: [s.domain for s in getattr(sr, n)(category)] for n in SELECTORS}
    for usage in ("price", "review"):
        rows = sr.get_sources_for_category(category, usage=usage)
        out["usage " + usage] = [s.domain for s in rows]
    for tier in ("bahrain", "gcc", "global"):
        for limit in LIMITS:
            query = sr.build_site_discovery_query("q", category, tier=tier, limit=limit)
            out[f"query {tier} {limit}"] = _query_hosts(query)
    return out


def _choices_of_before(monkeypatch, category="fragrances"):
    """The same selections where the router asks no list."""
    with monkeypatch.context() as m:
        m.setattr(sr, "is_denied_host", lambda host: False)
        m.setattr(sr, "_ROUTABLE_MEMO", None)
        return _choices(category)


def _open(hosts):
    return [h for h in hosts if not deny_hosts.is_denied_host(h)]


# ---------------------------------------------------------------------------
# the choice of shops
# ---------------------------------------------------------------------------


def test_the_rows_below_cover_every_selection(monkeypatch):
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", _registry())
    assert len(SELECTORS) == 14 and set(CAPPED.values()) <= set(SELECTORS)
    before = _choices_of_before(monkeypatch)
    assert all(before.values())
    thin = {k for k, v in before.items() if _open(v) == v}
    assert thin == set(), "a selection of this file holds no listed host"


@pytest.mark.parametrize("value", OFF)
def test_a_selection_holds_no_listed_host_and_all_others_as_before(value, monkeypatch):
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", _registry())
    _switch(monkeypatch, value)
    before = _choices_of_before(monkeypatch)
    assert _choices() == {k: _open(v) for k, v in before.items()}


@pytest.mark.parametrize("place", range(6))
@pytest.mark.parametrize("shape", sorted(CAPPED))
def test_the_place_of_a_listed_host_stays_empty(shape, place, monkeypatch):
    monkeypatch.setenv("BH_GCC_FANOUT_K", "3")
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", _registry(places=(place,)))
    rows = getattr(sr, CAPPED[shape])("fragrances")
    expected = [f"{shape}{n}.open.example" for n in range(3) if n != place]
    assert [s.domain for s in rows] == expected


@pytest.mark.parametrize("place", range(6))
def test_the_place_in_a_site_query_stays_empty(place, monkeypatch):
    registry = [r for r in _registry(places=(place,)) if r.domain.startswith("global")]
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", registry)
    query = sr.build_site_discovery_query("q", "fragrances", tier="global", limit=3)
    expected = [f"global{n}.open.example" for n in range(3) if n != place]
    assert _query_hosts(query) == expected


def test_a_site_query_of_listed_hosts_alone_is_empty(monkeypatch):
    registry = [_shop("a.closed-a.example"), _shop("closed-b.example")]
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", registry)
    assert sr.build_site_discovery_query("q", "fragrances") == ""
    assert sr.get_sources_for_category("fragrances") == []


@pytest.mark.parametrize("value", ON)
def test_with_the_guards_on_the_next_host_takes_the_place(value, monkeypatch):
    """D03 as it was: with its switch on a limit is counted over the open rows."""
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", _registry())
    with monkeypatch.context() as m:
        m.setattr(sr, "SOURCE_REGISTRY", [r for r in _registry() if _open([r.domain])])
        expected = _choices_of_before(monkeypatch)
        m.setattr(sr, "_ROUTABLE_MEMO", None)
    _switch(monkeypatch, value)
    assert _choices() == expected


def test_a_registry_without_a_listed_host_is_chosen_from_as_before(monkeypatch):
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", _registry(places=()))
    before = _choices_of_before(monkeypatch)
    for value in OFF + ON:
        _switch(monkeypatch, value)
        assert _choices() == before, value


def test_the_registry_is_left_alone_and_a_new_one_is_read(monkeypatch):
    first, second = _registry(), _registry(places=(1, 3))
    for registry in (first, second, first):
        kept = list(registry)
        monkeypatch.setattr(sr, "SOURCE_REGISTRY", registry)
        rows = sr._routable_registry()
        assert [r.domain for r in rows] == _open([r.domain for r in kept])
        assert sr._routable_registry() is rows
        assert len(registry) == len(kept)
        assert all(a is b for a, b in zip(registry, kept, strict=True))
        assert all(any(r is k for k in kept) for r in rows)


@pytest.mark.parametrize("value", OFF + ON)
def test_an_address_on_a_listed_host_is_read_as_before(value, monkeypatch):
    """Its weight, its use and its render mark; only the guards' own switch drops them."""
    rows = [
        _shop("closed-a.example", usage="both", is_render_only=True),
        _shop("open.example", usage="both", is_render_only=True),
    ]
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", rows)
    _switch(monkeypatch, value)
    got = {}
    for host in ("closed-a", "open", "unknown"):
        url = f"https://www.{host}.example/p/item-1"
        got[host] = (
            sr.score_source(url, "fragrances"),
            sr.source_usage(url, "fragrances"),
            sr.is_render_only_domain(url),
        )
    known, unknown = (2.0, "both", True), (0.5, "price", False)
    assert got["open"] == known and got["unknown"] == unknown
    assert got["closed-a"] == (known if value in OFF else unknown)


@pytest.mark.parametrize("value", OFF)
def test_a_lookup_still_knows_a_listed_host(value, monkeypatch):
    """The lookup view refuses with a host's tier; it selects nothing."""
    rows = [_shop("closed-a.example", tier="global"), _shop("open.example")]
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", rows)
    _switch(monkeypatch, value)
    assert sr.registry_tier("https://shop.closed-a.example/x") == "global"
    assert sr.match_registry_apex("shop.closed-a.example") == "closed-a.example"
    assert sr._registry_row_for_host("closed-a.example") is rows[0]


# ---------------------------------------------------------------------------
# the app's own registry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("catalog", ["false", "true"])
def test_the_choice_from_the_app_registry_holds_no_listed_host(catalog, monkeypatch):
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", REAL_CLOSED)
    monkeypatch.setenv("ENABLE_BH_GCC_CATALOG_SOURCES", catalog)
    registry = sr._LITERAL_ROWS + sr._load_catalog_rows()
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", registry)
    categories = sorted({c for r in registry for c in r.categories}) + ["other"]
    for category in categories:
        before = _choices_of_before(monkeypatch, category)
        now = _choices(category)
        assert now == {k: _open(v) for k, v in before.items()}, category
        # A site query that is empty makes the search ask for the name alone.
        assert [
            k for k in now if k.startswith("query") and before[k] and not now[k]
        ] == []
    listed = [r for r in registry if deny_hosts.is_denied_host(r.domain)]
    assert not any(r.is_render_only for r in listed)


def test_the_app_registry_starts_the_same_early_searches(monkeypatch):
    """What the price search decides from the lists alone is decided as before."""
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", REAL_CLOSED)
    monkeypatch.setenv("ENABLE_BH_GCC_CATALOG_SOURCES", "true")
    registry = sr._LITERAL_ROWS + sr._load_catalog_rows()
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", registry)

    def decided(category):
        return (
            bool(sr.get_algolia_sources_for_category(category)),
            bool(sr.get_shopify_sources_for_category(category)),
            bool(scs._bahrain_discovery_only_sources(category)),
        )

    def early():
        early_categories = sorted(scs._EARLY_SITE_DISCOVERY_CATEGORIES)
        queries = [scs._early_bahrain_site_query("q", c)[0] for c in early_categories]
        return [_query_hosts(q) for q in queries]

    categories = sorted({c for r in registry for c in r.categories}) + ["other"]
    with monkeypatch.context() as m:
        m.setattr(sr, "is_denied_host", lambda host: False)
        before = [decided(c) for c in categories], early()
    assert [decided(c) for c in categories] == before[0]
    assert early() == [_open(hosts) for hosts in before[1]] and all(early())


# ---------------------------------------------------------------------------
# the gate before a page is read
# ---------------------------------------------------------------------------

LISTED_FORMS = [
    "https://closed-a.example/p/item-1",
    "http://www.closed-a.example/p/item-1",
    "https://shop.closed-b.example:8443/p/item-1",
    "https://CLOSED-A.example./p/item-1",
    "https://closed-a" + chr(0x3002) + "example/p/item-1",
]
#: address -> what the gate says of it; none of them is listed
OTHER_ADDRESSES = {
    "https://open.example/p/item-1": True,
    "http://open.example/p/item-1": True,
    "https://not-closed-a.example/p/item-1": True,
    "https://closed-a.example.open.test/p/item-1": True,
    "https://open.example/p/item-1?from=closed-a.example": True,
    "https://open.example/search?q=item": False,
    "https://open.example/category/items": False,
    "https://open.example/collections/items/products/item-1": False,
    "https://open.example/c/items": False,
    "https://open.example/browse/items": False,
    "ftp://open.example/p/item-1": False,
    "//open.example/p/item-1": False,
    "https://localhost/p/item-1": False,
    "open.example/p/item-1": False,
    "https://[open.example/p/item-1": False,
    "": False,
}


@pytest.mark.parametrize("value", OFF + ON)
def test_the_gate_refuses_a_listed_address(value, monkeypatch, caplog):
    _switch(monkeypatch, value)
    caplog.set_level(logging.INFO)
    assert [ps.validate_scrape_url(u) for u in LISTED_FORMS] == [False] * 5
    assert ps.validate_scrape_url("https://closed-a.example/search?q=item") is False
    assert [r for r in caplog.records if "URL validation" in r.getMessage()] == []


@pytest.mark.parametrize("value", OFF + ON)
def test_the_gate_reads_every_other_address_as_before(value, monkeypatch, caplog):
    _switch(monkeypatch, value)
    caplog.set_level(logging.INFO)
    got = {u: ps.validate_scrape_url(u) for u in OTHER_ADDRESSES}
    assert got == OTHER_ADDRESSES
    assert ps.validate_scrape_url(None) is False
    lines = [r for r in caplog.records if "rejected non-product URL" in r.getMessage()]
    assert len(lines) == 5


def test_the_shape_half_is_the_gate_without_the_list():
    shape = getattr(ps, "is_product_url", None)
    assert callable(shape)
    assert {u: shape(u) for u in OTHER_ADDRESSES} == OTHER_ADDRESSES
    assert shape(LISTED_FORMS[0]) is True
    assert shape("https://closed-a.example/search") is False


# ---------------------------------------------------------------------------
# the pharmacy pages and the hosts written into the code
# ---------------------------------------------------------------------------


class _Pages:
    """The page client of the pharmacy step: keeps each address, answers "not found"."""

    read: list = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, **kwargs):
        type(self).read.append(url)
        return type("Answer", (), {"status_code": 404, "text": ""})()


def _pharmacy_reads(monkeypatch, links):
    async def no_search(*args, **kwargs):
        return {"organic": []}

    monkeypatch.setattr(_Pages, "read", [])
    monkeypatch.setattr(ps.httpx, "AsyncClient", _Pages)
    monkeypatch.setattr(ps, "search_web", no_search)
    organic = [{"link": link} for link in links]
    found = asyncio.run(ps.fetch_pharmacy_price(organic, "Brand", "Brand Item", "BHD"))
    assert found is None
    return _Pages.read


@pytest.mark.parametrize("value", [None, "true"])
@pytest.mark.parametrize("place", range(5))
def test_a_pharmacy_page_on_a_listed_host_is_not_read(place, value, monkeypatch):
    _switch(monkeypatch, value)
    name, other = list(ps.PHARMACY_DOMAINS)[:2]
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", (*CLOSED, other))
    links = [f"https://{name}/{n}" for n in range(5)]
    assert _pharmacy_reads(monkeypatch, links) == links[:3]
    links[place] = f"https://{other}/{place}"
    expected = [u for n, u in enumerate(links[:3]) if n != place]
    assert _pharmacy_reads(monkeypatch, links) == expected


def _supplement_hosts():
    """The host set that the supplement stage starts from, read from the source."""
    tree = ast.parse(SCS_FILE.read_text(encoding="utf-8"))
    found = [
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and [getattr(t, "id", "") for t in node.targets]
        == ["known_supplement_retailers"]
    ]
    assert len(found) == 1
    return found[0]


def test_the_hosts_written_into_the_price_search_are_not_listed(monkeypatch):
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", REAL_CLOSED)
    fixed = {
        "supplement stage": _supplement_hosts(),
        "pharmacy step": set(ps.PHARMACY_DOMAINS),
        "backfill": set(scs._LAZY_BACKFILL_DOMAINS),
    }
    assert all(fixed.values())
    assert {
        k: [h for h in v if deny_hosts.is_denied_host(h)] for k, v in fixed.items()
    } == {k: [] for k in fixed}


# ---------------------------------------------------------------------------
# the pages a web search names
# ---------------------------------------------------------------------------

PAGE_SHOPS = [
    _shop("open.example"),
    _shop("closed-a.example"),
    _shop("early.example", is_render_only=True),
    _shop("drawn.example", is_render_only=True),
    _shop("drawn.closed-b.example", is_render_only=True),
    _shop("late.example", is_render_only=True),
    _shop("gulf.example", tier="gcc"),
    _shop("gulf.closed-b.example", tier="gcc"),
    _shop("said.closed-a.example", tier="gcc", usage="review"),
]


def _page(n, host="open.example"):
    return f"https://bahrain.{host}/item-alpha-mist-{n}"


def _handed_on(pages):
    """What the two waves hand to a reader, in order: (reader, link)."""
    read = []

    def reader(name):
        async def page(url, *args):
            read.append((name, url))

        return page

    with pytest.MonkeyPatch.context() as m:
        for name in ("curl", "firecrawl", "scrapedo"):
            m.setattr(scs, f"_{name}_scraper", reader(name))
        m.setattr(scs.firecrawl_service, "should_fan_out", lambda url, mode=None: True)
        for wave in ("curl", "render"):
            readers = scs._build_escalation_scrapers(
                candidate_urls=pages,
                full_name="q",
                currency="BHD",
                scraping_mode="hard",
                wave=wave,
            )
            for one in readers:
                with pytest.raises(StopIteration):  # it waits for nothing
                    one({}).send(None)
    return read


def _pool(results, category="fragrances", house="house.example"):
    """The pages of one search as the price search collects them."""
    rows = scs._harvest_candidate_urls(results, house, category)
    pages = [(link, label) for link, label, _route, _weight in rows]
    return scs._merge_organic_pdp_harvest(pages, rows, results, category, "")


def _as_before(work):
    """``work()`` in a house where neither the router nor the page gate asks a list."""
    with pytest.MonkeyPatch.context() as m:
        m.setattr(sr, "is_denied_host", lambda host: False)
        m.setattr(sr, "_ROUTABLE_MEMO", None)
        m.setattr(ps, "is_denied_url", lambda url: False)
        m.setattr(scs, "is_denied_url", lambda url: False)
        return work()


def _some_results(rng, listed=True):
    """The answer of one web search: pages of every kind, some of them twice."""
    hosts = [r.domain for r in PAGE_SHOPS] + ["other.bh", "unknown.example"]
    hosts += ["house.example", "shop.closed-a.example.bh"]
    if not listed:
        hosts = _open(hosts)

    def link():
        shape = rng.choice(
            ["/product/item-{}", "/item-alpha-mist-{}", "/en-sa/product/item-{}"] * 3
            + ["/search/item-{}", "/item-{}?q=x", "/collections/all-{}"]
        )
        address = "https://www." + rng.choice(hosts) + shape.format(rng.randrange(6))
        return address + rng.choice(["", "", "", "#top"])

    def item():
        out = {"link": link(), "title": "Item"}
        if rng.random() < 0.3:
            out.update(currency="BHD", price=12.5)
        if rng.random() < 0.3:
            out["snippet"] = "Price BHD 12"
        if rng.random() < 0.3:
            out["sitelinks"] = [{"link": link(), "title": "Item"} for _ in range(2)]
        return out

    return {
        tier: {"organic": [item() for _ in range(rng.randrange(1, 11))]}
        for tier in ("bahrain", "official", "authorized", "gcc", "global")
        if rng.random() < 0.8
    }


@pytest.mark.parametrize("value", OFF)
def test_no_page_on_a_listed_host_is_read_and_all_others_as_before(value, monkeypatch):
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", PAGE_SHOPS)
    _switch(monkeypatch, value)
    rng, fewer = random.Random(f"pages {value}"), 0
    for _ in range(120):
        results = _some_results(rng)
        pages, routes = _as_before(lambda found=results: _pool(found))
        assert _pool(results) == (pages, routes), "the pool itself moved"
        before = _as_before(lambda these=pages: _handed_on(these))
        now = _handed_on(pages)
        assert now == [p for p in before if not deny_hosts.is_denied_url(p[1])]
        fewer += now != before
    assert fewer > 60, fewer


@pytest.mark.parametrize("value", ON)
def test_with_the_guards_on_a_listed_page_has_no_place(value, monkeypatch):
    """D03 as it was: the next page takes the place of a listed one."""
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", PAGE_SHOPS)
    _switch(monkeypatch, value)
    links = [_page(n) for n in range(6)]
    listed = [
        _page(9, "closed-a.example"),
        "https://drawn.closed-b.example/product/item-1",
    ]
    results = {"global": {"organic": [{"link": u} for u in listed + links]}}
    assert [link for link, _label in _pool(results)[0]] == links[:4]
    rng = random.Random(f"guards {value}")
    for _ in range(60):
        pages = _pool(_some_results(rng))[0]
        assert not any(deny_hosts.is_denied_url(link) for link, _label in pages)
        assert _handed_on(pages) == _as_before(lambda pages=pages: _handed_on(pages))


@pytest.mark.parametrize("value", OFF)
@pytest.mark.parametrize("place", range(6))
def test_the_place_of_a_listed_page_stays_empty(place, value, monkeypatch):
    _switch(monkeypatch, value)
    links = [_page(n) for n in range(6)]
    links[place] = _page(place, "closed-a.example")
    results = {"global": {"organic": [{"link": u, "title": "Item"} for u in links]}}
    read = [link for _reader, link in _handed_on(_pool(results)[0])]
    assert read == [u for n, u in enumerate(links[:4]) if n != place]


@pytest.mark.parametrize("value", OFF + ON)
def test_the_own_site_of_a_house_can_be_listed(value, monkeypatch):
    """Its page stands in the pool and is not read; with the guards on it has no place."""
    _switch(monkeypatch, value)
    page = "https://www.closed-a.example/product/item-1"
    results = {"official": {"organic": [{"link": page, "title": "Item"}]}}
    before = _as_before(lambda: _pool(results, house="closed-a.example")[0])
    assert [link for link, _label in before] == [page]
    assert _as_before(lambda: _handed_on(before)) == [("curl", page)]
    pages = _pool(results, house="closed-a.example")[0]
    assert pages == (before if value in OFF else [])
    assert _handed_on(pages) == []


def test_a_listed_shop_that_must_be_drawn_uses_its_place(monkeypatch):
    """Two shops of this kind are drawn in one search; a listed one counts as one."""
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", PAGE_SHOPS)
    hosts = ["drawn.closed-b.example", "drawn.example", "late.example"]
    pages = [(f"https://{h}/product/item-1", h) for h in hosts]
    assert _handed_on(pages) == [
        ("firecrawl", "https://drawn.example/product/item-1"),
        ("scrapedo", "https://drawn.example/product/item-1"),
    ]
    # A search page uses no place, on whichever host.
    searches = [(f"https://{h}/search/item-1", h) for h in ("early.example", hosts[0])]
    both = {p[0] for p in pages[1:]}
    assert {link for _reader, link in _handed_on(searches + pages[1:])} == both
    monkeypatch.setenv(SWITCH, "true")
    assert {link for _reader, link in _handed_on(pages)} == both


def test_a_listed_search_page_has_no_place():
    links = [_page(n) for n in range(6)]
    listed = _page(9, "closed-a.example")
    search = "https://bahrain.closed-a.example/search/item-alpha-mist-1"
    for first, kept in (([listed, listed + "#top"], 3), ([search], 4)):
        results = {"global": {"organic": [{"link": u} for u in first + links]}}
        read = [link for _reader, link in _handed_on(_pool(results)[0])]
        assert read == links[:kept]


@pytest.mark.parametrize("value", [None, "true"])
def test_the_later_search_starts_and_reads_as_before(value, monkeypatch):
    """The search for the pages of two fixed shops, which a found page makes needless."""
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", PAGE_SHOPS)
    _switch(monkeypatch, value)
    asked, read = [], []
    shop = scs._LAZY_BACKFILL_DOMAINS[0]
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", (*CLOSED, f"old.{shop}"))
    listed = f"https://old.{shop}/search/?q=x"
    answers = [[listed, f"https://{shop}/search/?q=x"]]

    async def web(query, **kwargs):
        asked.append(query)
        links = answers[0] if shop in query else []
        return {"organic": [{"link": u, "title": ""} for u in links]}

    async def page(url, **kwargs):
        read.append(url)

    monkeypatch.setattr(scs, "search_web", web)
    monkeypatch.setattr(scs, "curl_fetch_html", page)

    def search(found):
        asked.clear(), read.clear()
        rows = scs._harvest_candidate_urls(found, None, "fragrances")
        asyncio.run(scs._lazy_bh_pdp_backfill(rows, "q", "fragrances"))
        return len(asked), list(read)

    found = {
        "gcc": {"organic": [{"link": "https://gulf.closed-b.example/product/x-1"}]}
    }
    assert _as_before(lambda: search(found)) == (0, [])
    assert search(found)[0] == (0 if value is None else 2)  # D03 as it was
    # A page on a listed host keeps the one place and is not read.
    assert _as_before(lambda: search({})) == (2, [listed])
    assert search({}) == (2, [])
    answers[0] = answers[0][1:]
    assert search({}) == (2, answers[0])


# ---------------------------------------------------------------------------
# a whole price search
# ---------------------------------------------------------------------------

WHOLE = [
    _shop("gql.closed-a.example", mechanism="magento_graphql"),
    _shop("store.closed-b.example", is_shopify=True),
    _shop("store.open.example", is_shopify=True),
    _shop("json.open.example", mechanism="json_api"),
    _shop("page.closed-a.example", tier="gcc"),
    _shop("page.open.example", tier="gcc"),
]


def _whole_search(monkeypatch, priced):
    """One real ``_get_price`` over WHOLE; every seam keeps what it was asked for."""
    asked = []
    price = rig._genuine("json.open.example", 39.0) if priced else None

    async def store(domain, *args, **kwargs):
        asked.append(domain)

    async def json_shop(*args, **kwargs):
        asked.append("json.open.example")
        return dict(price) if price else None

    async def web(query, *args, **kwargs):
        asked.extend(_query_hosts(query))
        return {"organic": []}

    with monkeypatch.context() as m:
        race = rig._Race(m, real_registry=True, shopping_delay=0.01)
        m.setattr(sr, "SOURCE_REGISTRY", WHOLE)
        m.setattr(sr, "_ROUTABLE_MEMO", None)
        m.setattr(scs, "build_site_discovery_query", sr.build_site_discovery_query)
        m.setattr(scs, "search_web", web)
        m.setattr(scs, "fetch_magento_graphql_price", store)
        m.setattr(scs, "fetch_shopify_price", store)
        m.setattr(scs, "fetch_nasser_price", json_shop)
        found = asyncio.run(race.run())
    return sorted(set(asked)), found


@pytest.mark.parametrize("priced", [True, False])
@pytest.mark.parametrize("value", [None, "true"])
def test_a_whole_search_asks_no_listed_host_and_goes_on(value, priced, monkeypatch):
    """One listed host is the only shop of its system: that system is left out."""
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", WHOLE)
    assert (
        _open(s.domain for s in sr.get_magento_gql_sources_for_category("fragrances"))
        == []
    )
    _switch(monkeypatch, value)
    asked, found = _whole_search(monkeypatch, priced)
    open_hosts = {s.domain for s in WHOLE if _open([s.domain])}
    if priced:  # a shop's own price ends the search before a site is searched
        open_hosts -= {"page.open.example"}
        assert found["amount"] == 39.0
    assert set(asked) == open_hosts
    # The same search in a house whose list holds none of these hosts.
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", ())
    everyone, same = _whole_search(monkeypatch, priced)
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", CLOSED)
    assert _open(everyone) == asked and len(everyone) > len(asked)
    assert same == found


# ---------------------------------------------------------------------------
# the weekly check of the registry's hosts
# ---------------------------------------------------------------------------


def test_the_weekly_check_leaves_a_listed_host_out(monkeypatch, capsys):
    from scripts import verify_source_registry as check

    asked = []

    def answer(host):
        asked.append(host)
        return "alive", "http=200"

    rows = [_shop("open.example"), _shop("closed-a.example"), _shop("last.example")]
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", rows)
    monkeypatch.setattr(check, "_check", answer)
    assert check.main() == 0
    assert asked == [*check.CONTROLS, "open.example", "last.example"]
    assert "closed-a" not in capsys.readouterr().out
