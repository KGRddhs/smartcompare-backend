"""RDR-SALLA: the nightly reader for shops on the Salla system, behind a switch that is off.

Rows of spec RDR-SALLA section 4: 6 CONTROL rows (green before and after the build:
with ENABLE_FEED_WALKER_SALLA unset, off or garbage the walk is today's, request for
request and byte for byte; a ``salla_api`` row still ends ``no_reader``; no live
selector takes a ``salla_pages`` row) and 18 RED rows (the reader module, its
registration line in scripts/cron_feed_walker.py and the watch line in
railway.feedwalker.json), plus one RED row r19 added after the adversary's read (a
child sitemap's own ``.xml`` entries are never requested).

Rules of this file. A RED row fails at base on an AssertionError only: the new
module is found with ``importlib.util.find_spec`` inside the row, a new walker name
is read through ``_need`` or ``dict.get``, and every other change is observed
through the walker's ``main``. Hermetic: the D09 rig (fake fetch, SSRF validator,
sleep, clock and in-memory client); no row opens a socket. Every fixture below is
INVENTED: hosts under the reserved name ``example.test``, a made-up brand and
made-up product names; no page of a real shop is copied here. A failure message
names a host, a field, a fixture URL path or a count, never a page or a row.
"""
import ast
import hashlib
import importlib
import importlib.util
import json
import logging
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
MODULE = "scripts.feed_reader_salla"
DELAY_KNOB = "FEED_WALKER_SALLA_DELAY_SECONDS"
BUDGET_KNOB = "FEED_WALKER_SALLA_MAX_REQUESTS"
LOGGER = "cron_feed_walker"

HOST = "salla-shop-one.example.test"
ORIGIN = "https://" + HOST
OTHER = "https://other-site.example.test"
MECH = "salla_pages"
FLAG = "ENABLE_FEED_WALKER_SALLA"
SHOP = d09.SHOP
SHOP_ROUTES = {"https://" + SHOP + "/products.json": d09._shop_page([d09._shop_product()])}
#: the platform's own interface host: never requested (C5 checks every fetched host against it)
PLATFORM_API_HOST = "api.salla.dev"

ROBOTS_BODY = "User-agent: *\nAllow: /\nSitemap: " + ORIGIN + "/sitemap.xml\n"
FERN_NAME = "Calm Fern Eau de Parfum 100ml"
BRAND = "Essfold Tirren"


def _index(locs):
    return "<sitemapindex>" + "".join("<sitemap><loc>%s</loc></sitemap>" % u for u in locs) + "</sitemapindex>"


def _urlset(locs):
    return "<urlset>" + "".join("<url><loc>%s</loc></url>" % u for u in locs) + "</urlset>"


INDEX_XML = _index([ORIGIN + "/sitemap_products_1.xml", ORIGIN + "/sitemap_pages_1.xml"])
PRODUCT_LOCS = [ORIGIN + "/ar/calm-fern/p1001", ORIGIN + "/en/calm-fern/p1001", ORIGIN + "/grey-pebble/p1002",
                ORIGIN + "/categories/c55", OTHER + "/far-away/p1003"]
PRODUCTS_XML = _urlset(PRODUCT_LOCS)
PRODUCTS_XML_5 = _urlset(PRODUCT_LOCS + [ORIGIN + "/amber-reed/p1004", ORIGIN + "/slow-dune/p1005",
                                         ORIGIN + "/warm-flint/p1006"])
PAGES_XML = _urlset([ORIGIN + "/p/about"])

SITE_NODE = {"@type": "WebSite", "name": "Shop One"}
FERN_NODE = {"@type": "Product", "name": FERN_NAME, "brand": {"@type": "Brand", "name": BRAND},
             "offers": {"@type": "Offer", "price": "150.00", "priceCurrency": "SAR",
                        "availability": "https://schema.org/InStock", "sku": "CF-100"}}
FERN_LD = {"@context": "https://schema.org", "@graph": [SITE_NODE, FERN_NODE]}
OG_TAGS = ('<meta property="product:price:amount" content="220.00">'
           '<meta property="product:price:currency" content="SAR">'
           '<meta property="product:sale_price:amount" content="150.00">'
           '<meta property="product:sale_price:currency" content="SAR">')


def _page(ld=None, raw=None, og=True):
    """An invented product page: one JSON-LD block (``raw`` text or the ``ld`` object) and the OG price tags."""
    text = raw if raw is not None else json.dumps(FERN_LD if ld is None else ld)
    return ("<!doctype html><html><head><title>Invented fixture page</title>" + (OG_TAGS if og else "")
            + '<script type="application/ld+json">' + text + "</script></head>"
            + "<body><h1>Invented fixture page</h1><p>Made up for a test.</p></body></html>")


PAGE_FERN = _page()
PAGE_PEBBLE = ('<!doctype html><html><head><title>Invented fixture page</title>'
               '<meta property="og:type" content="website"></head>'
               "<body><h1>Grey Pebble</h1><p>Made up for a test, without structured data.</p></body></html>")

TEXT = {"content-type": "text/plain"}
XML = {"content-type": "application/xml"}
HTML = {"content-type": "text/html"}
FERN_URL = ORIGIN + "/en/calm-fern/p1001"
PEBBLE_URL = ORIGIN + "/grey-pebble/p1002"
PRODUCTS_CHILD = ORIGIN + "/sitemap_products_1.xml"
PAGES_CHILD = ORIGIN + "/sitemap_pages_1.xml"
EXPECTED_URLS = [ORIGIN + "/robots.txt", ORIGIN + "/sitemap.xml", PRODUCTS_CHILD, FERN_URL, PEBBLE_URL]
KB_TABLES = ("kb_products", "kb_variants", "kb_offers")
PRODUCT_PATH = re.compile(r"/p\d+/?$")


def salla_row(**kw):
    return d09._merchant(HOST, mechanism=MECH, currency_hint="SAR", entry_currency="SAR", country="SA", tier="gcc",
                         **kw)


def routes():
    return {ORIGIN + "/robots.txt": (200, TEXT, ROBOTS_BODY),
            ORIGIN + "/sitemap.xml": (200, XML, INDEX_XML),
            PRODUCTS_CHILD: (200, XML, PRODUCTS_XML),
            PAGES_CHILD: (200, XML, PAGES_XML),
            FERN_URL: (200, HTML, PAGE_FERN),
            PEBBLE_URL: (200, HTML, PAGE_PEBBLE)}


def _routes_b():
    out = dict(SHOP_ROUTES)
    out.update(routes())
    return out


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    hra._clean_env(monkeypatch)
    for name in (DELAY_KNOB, BUDGET_KNOB):
        monkeypatch.delenv(name, raising=False)
    yield


def _need(mod, name):
    assert hasattr(mod, name), "%s is missing (RDR-SALLA not built)" % name
    return getattr(mod, name)


def _reader():
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "scripts/feed_reader_salla.py does not exist (RDR-SALLA not built)"
    return importlib.import_module(MODULE)


def _repo_bytes(rel):
    """A repository file's bytes; CRLF folded to LF only on a Windows checkout."""
    data = (ROOT / rel).read_bytes()
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _path(url):
    return urlsplit(url).path if isinstance(url, str) else "?"


def _paths(urls):
    return [_path(u) for u in urls]


def _walk(monkeypatch, tmp_path, merchants, routes_, switch="true", walker="true", name="r.json"):
    common, fw = d09._mods()
    d09._set(monkeypatch, FLAG, switch)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes_)
    rep = Path(tmp_path) / name
    assert d09._run(fw, walker, monkeypatch, ["--report", str(rep)]) == 0, "main did not return 0"
    return rig, d09._report(rep)


def _host(report, host):
    found = [h for h in report["hosts"] if h["host"] == host]
    assert len(found) == 1, "host %s: %d report entries" % (host, len(found))
    return found[0]


def _salla_host(report):
    found = [h for h in report["hosts"] if h["host"] == HOST]
    assert len(found) == 1, "the Salla host was not walked (%d report entries)" % len(found)
    return found[0]


def _upserts(rig):
    return {t: len(rig.client.rows(t)) for t in KB_TABLES}


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_rdr_salla_c1_switch_unset_row_not_walked(monkeypatch, tmp_path):
    common, fw = d09._mods()
    rig_a, rep_a = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP)], dict(SHOP_ROUTES), switch=None,
                         name="a.json")
    rig_b, rep_b = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), salla_row()], _routes_b(), switch=None,
                         name="b.json")
    assert HOST not in [r["host"] for r, _ in fw.select_hosts([salla_row()])], "the Salla row was selected"
    same = rep_b == rep_a
    assert same, "the report changed with a Salla row present (switch unset)"
    assert rig_b.urls() == rig_a.urls(), "the requests changed: %s" % _paths(rig_b.urls())
    assert not [u for u in rig_b.urls() if HOST in u], "a URL of the Salla host was fetched"


def _module_level_reader_imports(text):
    """Module-level imports naming a ``feed_reader_*`` module, and module-level
    statements (outside function bodies) calling ``importlib.import_module``."""
    hits = []
    for node in ast.parse(text).body:
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + ["%s.%s" % (node.module or "", a.name) for a in node.names]
        for name in names:
            if any(part.startswith("feed_reader_") for part in name.split(".")):
                hits.append("import line %d" % node.lineno)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == "import_module"):
                hits.append("import_module line %d" % sub.lineno)
    return hits


@pytest.mark.parametrize("value", d09.OFF_SPELLINGS + ["dry"])
def test_rdr_salla_c2_off_spellings_no_import(monkeypatch, tmp_path, value):
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    rig, _ = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), salla_row()], _routes_b(), switch=value)
    assert MODULE not in sys.modules, "spelling %r imported the reader module" % (value,)
    assert not [u for u in rig.urls() if HOST in u], "spelling %r fetched a URL of the Salla host" % (value,)
    if value == d09.OFF_SPELLINGS[0]:
        text = _repo_bytes("scripts/cron_feed_walker.py").decode("utf-8")
        hits = _module_level_reader_imports(text)
        assert hits == [], "the walker imports a reader at module level: %s" % hits


def test_rdr_salla_c3_seed_selection_unchanged(monkeypatch):
    common, fw = d09._mods()
    rows = d09._seed_rows()
    for value in (None, "true", "apply"):
        d09._set(monkeypatch, FLAG, value)
        hosts = [r["host"] for r, _ in fw.select_hosts(rows)]
        assert len(hosts) == 25, "switch %r: %d hosts selected" % (value, len(hosts))
        digest = hashlib.sha256("\n".join(hosts).encode("ascii")).hexdigest()
        assert digest == d09.FEED_HOSTS_SHA256, "switch %r: the selected host list changed" % (value,)


def test_rdr_salla_c4_salla_api_still_no_reader_byte_for_byte(monkeypatch, tmp_path):
    api_host, mag_host = "salla-api-shop.example.test", "mag-shop.example.test"
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    first = None
    for n, value in enumerate((None, "true", "apply")):
        rows = [d09._merchant(api_host, mechanism="salla_api", currency_hint="SAR", entry_currency="SAR",
                              country="SA", tier="gcc"),
                d09._merchant(mag_host, mechanism="magento_graphql")]
        rig, rep = _walk(monkeypatch, tmp_path, rows, {}, switch=value, walker="true", name="c4_%d.json" % n)
        for host in (api_host, mag_host):
            h = _host(rep, host)
            assert h["reason"] == "no_reader", "switch %r, host %s: reason %s" % (value, host, h["reason"])
            assert h["pages"] == 0, "switch %r, host %s: pages %d" % (value, host, h["pages"])
            dry = [k for k in h["counts"] if k.startswith("dry_")]
            assert dry == [], "switch %r, host %s: dry counts %s" % (value, host, dry)
        assert rig.fetches == [], "switch %r: %d requests made" % (value, len(rig.fetches))
        data = (Path(tmp_path) / ("c4_%d.json" % n)).read_bytes()
        if first is None:
            first = data
        assert data == first, "switch %r: the report bytes differ from the switch-unset run" % (value,)
        assert MODULE not in sys.modules, "switch %r imported the reader module" % (value,)


BROWSER_WORDS = ("mozilla", "chrome", "safari", "gecko", "applewebkit")
BROWSER_KEYS = {"sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest", "sec-ch-ua", "referer", "accept-language",
                "upgrade-insecure-requests", "store-identifier", "cookie", "authorization"}


def test_rdr_salla_c5_request_headers_are_todays(monkeypatch, tmp_path):
    from app.services import robots_eval
    from app.services import robots_registry as rr

    expected = {"User-Agent": robots_eval.QARENBOT_UA, "Accept": "*/*"}
    for n, value in enumerate((None, "true")):
        rig, _ = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), salla_row()], _routes_b(), switch=value,
                       name="c5_%d.json" % n)
        assert rig.fetches, "switch %r: no request made" % (value,)
        for f in rig.fetches:
            fhost = (urlsplit(f["url"]).hostname or "").lower()
            where = "switch %r, %s%s" % (value, fhost, _path(f["url"]))
            headers = f["headers"]
            todays = headers == expected and headers == rr._REQUEST_HEADERS
            assert todays, "headers are not today's on %s" % where
            order_ok = list(headers) == ["User-Agent", "Accept"]
            assert order_ok, "header order changed on %s" % where
            assert f["allow_redirects"] is False, "redirects followed by the library on %s" % where
            folded = " ".join(str(v) for v in headers.values()).lower()
            words = [w for w in BROWSER_WORDS if w in folded]
            assert words == [], "browser words %s on %s" % (words, where)
            keys = sorted(k for k in headers if str(k).lower() in BROWSER_KEYS)
            assert keys == [], "browser or interface headers %s on %s" % (keys, where)
            platform = fhost == PLATFORM_API_HOST or fhost.endswith(".salla.dev")
            assert not platform, "the platform's interface host was requested (switch %r)" % (value,)


#: every selector function of app/services/source_router.py (``get_*_sources_for_category``); the
#: clause below fails when the router gains one this list does not hold (adversary finding 1)
LIVE_SELECTORS = ("get_shopify_sources_for_category", "get_algolia_sources_for_category",
                  "get_jsonapi_sources_for_category", "get_curl_pagescrape_sources_for_category",
                  "get_sitemap_sources_for_category", "get_woo_sources_for_category", "get_salla_sources_for_category",
                  "get_occ_sources_for_category", "get_magento_gql_sources_for_category",
                  "get_unbxd_sources_for_category", "get_restjson_sources_for_category",
                  "get_noon_sources_for_category", "get_gcc_shopify_pagescrape_sources_for_category")
SCAN_SUFFIXES = (".py", ".json")


def _app_files():
    """(path, text) of every .py and .json file under app/ (the precedent: SHOPS-2's c04 scan)."""
    for path in sorted((ROOT / "app").rglob("*")):
        if "__pycache__" in path.parts or not path.is_file() or path.suffix.lower() not in SCAN_SUFFIXES:
            continue
        yield path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8", errors="replace")


def _names_mech(files):
    """The paths of (path, text) pairs whose text names the new mechanism."""
    return sorted(rel for rel, text in files if MECH in text)


def _use_registry(monkeypatch, sr, src):
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", list(sr._LITERAL_ROWS) + [src])
    monkeypatch.setattr(sr, "_ROUTABLE_MEMO", None)
    monkeypatch.setattr(sr, "_LOOKUP_MEMO", None)


def test_rdr_salla_c6_live_salla_selector_never_takes_the_row(monkeypatch):
    import app.services.source_router as sr

    row = {"domain": HOST, "tier": "gcc", "weight": 1.5, "categories": ["fragrances"], "mechanism": MECH,
           "is_shopify": False, "is_algolia": False, "is_render_only": False, "currency": "SAR", "country": "KSA",
           "genuine_method": "page_scrape_jsonld", "sample_url": ORIGIN + "/en/calm-fern/p1001",
           "priority_rank": 1, "status": "live"}
    for mech, want in ((MECH, False), ("salla_api", True)):
        src = sr._row_to_source(dict(row, mechanism=mech))
        assert src is not None, "mechanism %s: the row did not convert" % mech
        _use_registry(monkeypatch, sr, src)
        got = HOST in [s.domain for s in sr.get_salla_sources_for_category("fragrances")]
        assert got is want, "mechanism %s: the live Salla selector %s the row" % (
            mech, "took" if got else "did not take")
    # (a) every live selector of the router, the row in both catalogue tiers and with a
    # /products.json sample (the one selector that keys on the sample, after the mechanism)
    found = sorted(n for n in dir(sr) if re.fullmatch(r"get_\w+_sources_for_category", n)
                   and callable(getattr(sr, n)))
    assert found == sorted(LIVE_SELECTORS), "the router's selectors differ from the list: %s" % (
        sorted(set(found) ^ set(LIVE_SELECTORS)),)
    for tier in ("bahrain", "gcc"):
        for sample in (ORIGIN + "/en/calm-fern/p1001", ORIGIN + "/products.json"):
            src = sr._row_to_source(dict(row, tier=tier, sample_url=sample))
            assert src is not None, "tier %s: the row did not convert" % tier
            _use_registry(monkeypatch, sr, src)
            for name in LIVE_SELECTORS:
                took = HOST in [s.domain for s in getattr(sr, name)("fragrances")]
                assert not took, "tier %s, sample %s: %s took the salla_pages row" % (tier, _path(sample), name)
    # (b) no file under app/ names the new mechanism
    hits = _names_mech(list(_app_files()))
    assert hits == [], "app files that name the new mechanism: %s" % hits


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------

DELAY_TABLE = [(None, 10.0), ("", 10.0), ("garbage", 10.0), ("0", 10.0), ("-1", 10.0), ("1", 2.0), ("15", 15.0),
               ("999", 60.0)]
BUDGET_TABLE = [(None, 40), ("garbage", 40), ("0", 40), ("3", 3), ("999", 200)]


def test_rdr_salla_r01_module_and_knobs(monkeypatch):
    mod = _reader()
    assert mod.MECHANISM == MECH, "MECHANISM"
    assert mod.FLAG == FLAG, "FLAG"
    assert mod.GONE == (404, 410), "GONE"
    assert mod.GONE_CAP == 10, "GONE_CAP"
    for raw, want in DELAY_TABLE:
        d09._set(monkeypatch, DELAY_KNOB, raw)
        got = mod.delay_seconds()
        assert got == want, "delay knob %r: %s" % (raw, got)
    for raw, want in BUDGET_TABLE:
        d09._set(monkeypatch, BUDGET_KNOB, raw)
        got = mod.max_requests()
        assert got == want, "budget knob %r: %s" % (raw, got)


SWITCH_TABLE = ([(v, "off") for v in d09.OFF_SPELLINGS + ["dry"]]
                + [(v, "dry") for v in ("true", "1", "yes", "on", " TRUE ")]
                + [("apply", "apply"), (" APPLY ", "apply")])


@pytest.mark.parametrize("value,expected", SWITCH_TABLE)
def test_rdr_salla_r02_seam_and_switch_table(monkeypatch, value, expected):
    common, fw = d09._mods()
    extra = _need(fw, "EXTRA_READERS")
    registered = extra.get(MECH) == (FLAG, "feed_reader_salla")
    assert registered, "EXTRA_READERS['salla_pages'] is missing (RDR-SALLA not built)"
    assert "salla_api" not in extra, "salla_api is an EXTRA_READERS key"
    for mech, (flag, mod) in extra.items():
        assert (ROOT / "scripts" / (mod + ".py")).is_file(), "%s: scripts/%s.py does not exist" % (mech, mod)
    d09._set(monkeypatch, FLAG, value)
    on = _need(fw, "extra_mechanisms_on")()
    got = _need(fw, "_extra_reader")(MECH)
    if expected == "off":
        assert MECH not in on, "switch %r: salla_pages is on" % (value,)
        assert got is None, "switch %r: a reader answered" % (value,)
    else:
        assert MECH in on, "switch %r: salla_pages is off" % (value,)
        assert got is not None and got[1] == expected, "switch %r: mode" % (value,)
        assert got[0].__name__ == MODULE, "switch %r: module" % (value,)
    assert fw._extra_reader([MECH]) is None, "a non-string mechanism got a reader"
    assert fw._feed_entry(salla_row()) is None, "_feed_entry with one argument answered for a salla_pages row"
    entry = fw._feed_entry(salla_row(), frozenset({MECH}))
    assert entry is not None and entry.get("mechanism") == MECH, "_feed_entry with the extra set: mechanism"


def test_rdr_salla_r03_dry_walk_reads_the_expected_urls(monkeypatch, tmp_path):
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], routes(), switch="true", walker="true")
    h = _salla_host(rep)
    assert rig.urls() == EXPECTED_URLS, "requests %s" % _paths(rig.urls())
    c = h["counts"]
    assert h["reason"] == "ok", "reason %s" % h["reason"]
    assert (h["pages"], h["products"], h["kept"], h["offers"]) == (2, 2, 1, 0), \
        "pages %d products %d kept %d offers %d" % (h["pages"], h["products"], h["kept"], h["offers"])
    assert c.get("dry_products") == 1, "dry_products %s" % c.get("dry_products")
    assert c.get("dry_variants") == 1, "dry_variants %s" % c.get("dry_variants")
    assert c.get("dry_offers") == 2, "dry_offers %s" % c.get("dry_offers")
    assert c.get("salla_no_jsonld") == 1, "salla_no_jsonld %s" % c.get("salla_no_jsonld")
    assert c.get("salla_gone", 0) == 0, "salla_gone %s" % c.get("salla_gone")
    assert rep["ranking"] == [], "ranking holds %d entries" % len(rep["ranking"])
    assert all(u.startswith(ORIGIN + "/") for u in rig.urls()), "a URL off the shop's origin"
    assert rig.sleeps == [10.0] * 4, "sleeps %s" % rig.sleeps
    assert rig.max_in_flight == 1, "max in flight %d" % rig.max_in_flight


def test_rdr_salla_r04_no_url_without_its_robots_verdict(monkeypatch, tmp_path):
    from scripts import kb_seed_common as common

    # (a) the stored rules disallow one product page
    row_a = salla_row(robots=d09._robots(ORIGIN, body="User-agent: *\nDisallow: /grey-pebble/\n"))
    rig_a, rep_a = _walk(monkeypatch, tmp_path, [row_a], routes(), name="a.json")
    assert PEBBLE_URL not in rig_a.urls(), "/grey-pebble/p1002 was fetched against the stored rules"
    assert FERN_URL in rig_a.urls(), "/en/calm-fern/p1001 was not fetched"
    # (b) the robots file declares a sitemap on another site only
    rt_b = routes()
    rt_b[ORIGIN + "/robots.txt"] = (200, TEXT, "User-agent: *\nAllow: /\nSitemap: " + OTHER + "/sitemap.xml\n")
    row_b = salla_row()
    rig_b, rep_b = _walk(monkeypatch, tmp_path, [row_b], rt_b, name="b.json")
    h = _salla_host(rep_b)
    assert h["reason"] == "no_sitemap", "(b) reason %s" % h["reason"]
    assert rig_b.urls() == [ORIGIN + "/robots.txt"], "(b) requests %s" % _paths(rig_b.urls())
    # (c) the stored rules disallow the products child for the named agent
    row_c = salla_row(robots=d09._robots(ORIGIN, body="User-agent: QarenBot\nDisallow: /sitemap_products\n\n"
                                                      "User-agent: *\nAllow: /\n"))
    rig_c, rep_c = _walk(monkeypatch, tmp_path, [row_c], routes(), name="c.json")
    assert not [u for u in rig_c.urls() if u.startswith(ORIGIN + "/sitemap_products")], \
        "(c) the products child was fetched against the stored rules"
    assert PAGES_CHILD in rig_c.urls(), "(c) the pages child was not fetched"
    h = _salla_host(rep_c)
    assert h["reason"] == "no_product_urls", "(c) reason %s" % h["reason"]
    # (d) every fetched URL passes its row's gate
    for label, row, rig in (("a", row_a, rig_a), ("b", row_b, rig_b), ("c", row_c, rig_c)):
        for url in rig.urls():
            reason = common.url_gate(row, url, d09.NOW, require_tos=True)
            assert reason is None, "(%s) %s fetched without its robots verdict (%s)" % (label, _path(url), reason)


REFUSALS = [(429, {}, "throttled"), (503, {}, "throttled"), (403, {}, "bad_feed"), (500, {}, "bad_feed"),
            (200, {"cf-mitigated": "challenge"}, "challenge")]


@pytest.mark.parametrize("status,headers,reason", REFUSALS)
def test_rdr_salla_r05_refusal_ends_the_host(monkeypatch, tmp_path, status, headers, reason):
    rt = routes()
    rt[FERN_URL] = (status, dict(HTML, **headers), "")
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, switch="apply", walker="apply")
    h = _salla_host(rep)
    assert h["reason"] == reason, "status %d: reason %s" % (status, h["reason"])
    urls = rig.urls()
    assert urls and urls[-1] == FERN_URL, "status %d: the refused URL is not the last request" % status
    assert len(set(urls)) == len(urls), "status %d: a URL was requested twice" % status
    up = _upserts(rig)
    assert sum(up.values()) == 0, "status %d: upserts %s" % (status, up)


@pytest.mark.parametrize("status", [404, 410])
def test_rdr_salla_r06_gone_page_is_skipped(monkeypatch, tmp_path, status):
    rt = routes()
    rt[FERN_URL] = (status, HTML, "")
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt)
    h = _salla_host(rep)
    assert h["counts"].get("salla_gone") == 1, "status %d: salla_gone %s" % (status, h["counts"].get("salla_gone"))
    assert PEBBLE_URL in rig.urls(), "status %d: /grey-pebble/p1002 was not fetched" % status
    assert h["reason"] == "ok", "status %d: reason %s" % (status, h["reason"])


def test_rdr_salla_r07_budget_counts_every_request(monkeypatch, tmp_path):
    monkeypatch.setenv(BUDGET_KNOB, "3")
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], routes(), name="b3.json")
    h = _salla_host(rep)
    assert rig.urls() == EXPECTED_URLS[:3], "budget 3: requests %s" % _paths(rig.urls())
    assert h["reason"] == "salla_budget", "budget 3: reason %s" % h["reason"]
    assert h["counts"].get("salla_unread") == 2, "budget 3: salla_unread %s" % h["counts"].get("salla_unread")
    monkeypatch.setenv(BUDGET_KNOB, "1")
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], routes(), name="b1.json")
    h = _salla_host(rep)
    assert rig.urls() == EXPECTED_URLS[:1], "budget 1: requests %s" % _paths(rig.urls())
    assert h["reason"] == "salla_budget", "budget 1: reason %s" % h["reason"]
    assert h["counts"].get("salla_budget_spent") == 1, \
        "budget 1: salla_budget_spent %s" % h["counts"].get("salla_budget_spent")
    monkeypatch.setenv(BUDGET_KNOB, "4")
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], routes(), name="b4.json")
    h = _salla_host(rep)
    # one slot left for the two product URLs (sorted by key: p1001, p1002); the
    # night's window starts at (day * slots) % 2, day = the rig clock's ordinal
    # (BASE_CHECK finding F1: at this clock that is /grey-pebble/p1002)
    day = d09.NOW.date().toordinal()
    product_pages = EXPECTED_URLS[3:]
    expected4 = EXPECTED_URLS[:3] + [product_pages[(day * 1) % len(product_pages)]]
    assert rig.urls() == expected4, "budget 4: requests %s" % _paths(rig.urls())
    assert h["reason"] == "ok", "budget 4: reason %s" % h["reason"]
    assert h["counts"].get("salla_unread") == 1, "budget 4: salla_unread %s" % h["counts"].get("salla_unread")
    for label in ("budget 4",):
        assert h["reason"] not in ("no_product_urls",), "%s: reason %s" % (label, h["reason"])


def test_rdr_salla_r08_window_rotates_by_day():
    window = _need(_reader(), "window")
    x = list("abcde")
    assert window(x, 2, 0) == ["a", "b"], "day 0"
    assert window(x, 2, 1) == ["c", "d"], "day 1"
    assert window(x, 2, 2) == ["e", "a"], "day 2"
    assert window(x, 9, 7) == x, "slots over the list"
    assert window([], 3, 1) == [], "empty list"
    assert window(x, 0, 1) == [], "no slot"


FORBIDDEN = ("QarenBot", "NAMED_AGENT", "impersonate", "User-Agent", "Mozilla", "Authorization", "api_key", "cookie",
             "Store-Identifier", PLATFORM_API_HOST, "salla_service", "kb_service", ".table(")
#: the one literal that may hold the walker's module name: the logger name of 3.6 (BASE_CHECK finding F2)
LOGGER_LITERAL = 'logging.getLogger("cron_feed_walker")'
NET_MODULES = ("requests", "httpx", "aiohttp", "curl_cffi", "urllib.request", "socket", "app.services.salla_service")


def _import_names(node):
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if isinstance(node, ast.ImportFrom):
        return [node.module or ""] + ["%s.%s" % (node.module or "", a.name) for a in node.names]
    return []


def test_rdr_salla_r09_module_source_hygiene():
    _reader()
    raw = _repo_bytes("scripts/feed_reader_salla.py")
    assert all(b < 128 for b in raw), "scripts/feed_reader_salla.py is not ASCII"
    assert b"\r" not in raw, "scripts/feed_reader_salla.py holds a CR"
    text = raw.decode("ascii")
    folded = text.lower()
    for word in FORBIDDEN:
        assert word.lower() not in folded, "scripts/feed_reader_salla.py names %s" % word
    assert text.count(LOGGER_LITERAL) == 1, "the logger line is not the frozen one"
    rest = text.replace(LOGGER_LITERAL, "").lower()
    assert "cron_feed_walker" not in rest, "scripts/feed_reader_salla.py names cron_feed_walker outside its logger"
    assert not re.search(r"[\"']kb_[a-z_]+[\"']", text), "scripts/feed_reader_salla.py holds a kb_ literal"
    tree = ast.parse(text)
    for node in ast.walk(tree):
        for name in _import_names(node):
            net = any(name == m or name.startswith(m + ".") for m in NET_MODULES)
            assert not net, "network import at line %d" % node.lineno
            assert not name.startswith("scripts.cron_feed_walker"), "walker import at line %d" % node.lineno
    for node in tree.body:
        for name in _import_names(node):
            bad = name == "app" or name.startswith("app.")
            assert not bad, "module-top import at line %d" % node.lineno
    calls = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger"):
            calls.append(node)
    assert calls, "no logger call found"
    for call in calls:
        assert call.func.attr != "error", "logger.error at line %d" % call.lineno
        fmt = call.args[0] if call.args else None
        assert isinstance(fmt, ast.Constant) and isinstance(fmt.value, str), \
            "logger call at line %d: the format is not a constant string" % call.lineno
        marks = set(re.findall(r"%.", fmt.value))
        assert marks <= {"%s", "%d"}, "logger call at line %d: marks %s" % (call.lineno, sorted(marks))
        assert not call.keywords, "logger call at line %d: keywords" % call.lineno
    assert "logger.error" not in text, "logger.error named"


def _standalone_page():
    node = dict(FERN_NODE)
    node["@context"] = "https://schema.org"
    return _page(ld=node)


def _brand_str_page():
    node = dict(FERN_NODE)
    node["@context"] = "https://schema.org"
    node["brand"] = BRAND
    return _page(ld=node)


def _aggregate_page():
    node = dict(FERN_NODE)
    node["offers"] = {"@type": "AggregateOffer", "lowPrice": "150.00", "highPrice": "150.00", "priceCurrency": "SAR",
                      "sku": "CF-100"}
    return _page(ld={"@context": "https://schema.org", "@graph": [SITE_NODE, node]})


def _two_prices_page():
    node = dict(FERN_NODE)
    node["offers"] = [{"@type": "Offer", "price": "150.00", "priceCurrency": "SAR"},
                      {"@type": "Offer", "price": "220.00", "priceCurrency": "SAR"}]
    return _page(ld={"@context": "https://schema.org", "@graph": [SITE_NODE, node]})


ONE = {"name": FERN_NAME, "brand": BRAND, "price": "150.00", "currency": "SAR", "sku": "CF-100", "multi": False}
PARSE_CASES = [
    ("fern_graph", lambda: PAGE_FERN, ONE),
    ("standalone", _standalone_page, ONE),
    ("brand_string", _brand_str_page, ONE),
    ("aggregate_one_price", _aggregate_page, {"name": FERN_NAME, "brand": BRAND, "price": "150.00", "multi": False}),
    ("two_prices", _two_prices_page, {"multi": True}),
    ("pebble", lambda: PAGE_PEBBLE, None),
    ("malformed", lambda: _page(raw='{"@type": "Product", "name": '), None),
    ("none", lambda: None, None),
    ("bytes", lambda: b"x", None),
    ("empty", lambda: "", None),
]


@pytest.mark.parametrize("case,body,want", PARSE_CASES, ids=[c[0] for c in PARSE_CASES])
def test_rdr_salla_r10_parse_product_page(case, body, want):
    parse = _need(_reader(), "parse_product_page")
    got = parse(body())
    if want is None:
        assert got is None, "case %s: a product was parsed" % case
        return
    assert isinstance(got, dict), "case %s: no product parsed" % case
    for key, value in want.items():
        assert got.get(key) == value, "case %s: field %s" % (case, key)


def test_rdr_salla_r11_apply_and_mixed_night(monkeypatch, tmp_path):
    from scripts import kb_seed_common as common

    # (a) walker apply, switch apply: the rows are written
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], routes(), switch="apply", walker="apply", name="a.json")
    h = _salla_host(rep)
    assert h["reason"] == "ok", "(a) reason %s" % h["reason"]
    assert rig.urls() == EXPECTED_URLS, "(a) requests %s" % _paths(rig.urls())
    products = rig.client.rows("kb_products")
    variants = rig.client.rows("kb_variants")
    offers = rig.client.rows("kb_offers")
    n_products, n_variants, n_offers = len(products), len(variants), len(offers)
    assert n_products == 1, "(a) %d product rows" % n_products
    brand_ok = products[0]["brand"] == BRAND
    assert brand_ok, "(a) product field brand"
    assert n_variants == 1, "(a) %d variant rows" % n_variants
    size_ok = variants[0]["size_ml"] == 100
    assert size_ok, "(a) variant field size_ml"
    assert n_offers == 2, "(a) %d offer rows" % n_offers
    kinds_ok = sorted((o["list_vs_sale"], float(o["amount"])) for o in offers) == [("list", 220.0), ("sale", 150.0)]
    assert kinds_ok, "(a) offer fields list_vs_sale / amount"
    currency_ok = all(o["observed_currency"] == "SAR" for o in offers)
    assert currency_ok, "(a) offer field observed_currency"
    rung_ok = all(o["evidence_rung"] == "page_evidence" for o in offers)
    assert rung_ok, "(a) offer field evidence_rung"
    url_ok = all(urlsplit(o["canonical_url"]).hostname == HOST for o in offers)
    assert url_ok, "(a) offer field canonical_url host"
    # (b) the mixed night: the walker applies, the Salla switch is dry
    salla_pid = common.kb_leaf().kb_product_id(BRAND, FERN_NAME)
    assert salla_pid is not None, "(b) no juice id for the fixture"
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), salla_row()], _routes_b(), switch="true",
                     walker="apply", name="b.json")
    h = _salla_host(rep)
    for key, want in (("dry_products", 1), ("dry_variants", 1), ("dry_offers", 2)):
        got = h["counts"].get(key)
        assert got == want, "(b) %s %s" % (key, got)
    shop_reason = _host(rep, SHOP)["reason"]
    assert shop_reason == "ok", "(b) the Shopify host reason %s" % shop_reason
    offers = rig.client.rows("kb_offers")
    n_offers = len(offers)
    all_shop = n_offers > 0 and all(o["merchant_id"] == SHOP for o in offers)
    assert all_shop, "(b) %d offer rows; field merchant_id not all the Shopify host" % n_offers
    n_salla_offers = sum(1 for o in offers if HOST in o["canonical_url"])
    assert n_salla_offers == 0, "(b) %d offer rows name the Salla host" % n_salla_offers
    n_salla_products = sum(1 for p in rig.client.rows("kb_products") if p["id"] == salla_pid)
    assert n_salla_products == 0, "(b) %d Salla product rows written" % n_salla_products
    n_salla_variants = sum(1 for v in rig.client.rows("kb_variants") if v["product_id"] == salla_pid)
    assert n_salla_variants == 0, "(b) %d Salla variant rows written" % n_salla_variants
    salla_ranked = salla_pid in [r["pid"] for r in rep["ranking"]]
    assert not salla_ranked, "(b) the Salla juice is ranked"
    # (c) no brand on the page: counted, nothing written
    node = dict(FERN_NODE)
    node.pop("brand")
    rt = routes()
    rt[FERN_URL] = (200, HTML, _page(ld={"@context": "https://schema.org", "@graph": [SITE_NODE, node]}))
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, switch="apply", walker="apply", name="c.json")
    h = _salla_host(rep)
    n_no_brand = h["counts"].get("no_brand")
    assert n_no_brand == 1, "(c) no_brand %s" % n_no_brand
    n_products = len(rig.client.rows("kb_products"))
    assert n_products == 0, "(c) %d product rows written" % n_products
    # (d) no variant key: the product row stays, no offer row
    monkeypatch.setattr(common.kb_leaf(), "kb_variant_key", lambda *a, **k: None)
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], routes(), switch="apply", walker="apply", name="d.json")
    h = _salla_host(rep)
    n_no_variant = h["counts"].get("no_variant")
    assert n_no_variant == 1, "(d) no_variant %s" % n_no_variant
    n_products = len(rig.client.rows("kb_products"))
    assert n_products == 1, "(d) %d product rows" % n_products
    n_offers = len(rig.client.rows("kb_offers"))
    assert n_offers == 0, "(d) %d offer rows written" % n_offers


def test_rdr_salla_r12_one_constant_log_line(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _walk(monkeypatch, tmp_path, [salla_row()], routes(), switch="true")
    recs = caplog.records[start:]
    mine = [r for r in recs if r.name == LOGGER and ("salla host=" + HOST) in r.getMessage()]
    assert len(mine) == 1, "%d salla lines for the host" % len(mine)
    msg = mine[0].getMessage()
    assert "requests=5 " in msg, "requests count"
    assert "offers=2 " in msg, "offers count"
    for word in ("Calm Fern", BRAND, "150.00", "p1001"):
        named = [r for r in recs if word in r.getMessage()]
        assert named == [], "%d log records name a fixture value" % len(named)


def test_rdr_salla_r13_watch_pattern():
    cfg = json.loads((ROOT / "railway.feedwalker.json").read_text(encoding="utf-8"))
    pats = cfg["build"]["watchPatterns"]
    assert "scripts/feed_reader_salla.py" in pats, "the reader module is not watched"
    for p in ("scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "railway.feedwalker.json"):
        assert p in pats, "%s is no longer watched" % p


def test_rdr_salla_r14_error_in_the_reader_is_contained(monkeypatch, tmp_path, caplog):
    common, fw = d09._mods()
    orig = fw._offers

    def boom(walk, *a, **k):
        if walk.host == HOST:
            raise RuntimeError("invented failure")
        return orig(walk, *a, **k)

    monkeypatch.setattr(fw, "_offers", boom)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), salla_row()], _routes_b(), switch="true")
    h = _salla_host(rep)
    assert h["reason"] == "error_RuntimeError", "reason %s" % h["reason"]
    assert _host(rep, SHOP)["reason"] == "ok", "the Shopify host did not end ok"
    mine = [r for r in caplog.records[start:] if r.name == LOGGER and ("salla host=" + HOST) in r.getMessage()]
    assert len(mine) == 1, "%d salla lines for the host" % len(mine)


#: (case, J, S, L, sale currency, list currency, expected); None = the tag absent
PRICE_CASES = [
    ("shelf_is_sale", "150", "150", "220", "SAR", "SAR", (150.0, 220.0)),
    ("json_is_list", "220", "150", "220", "SAR", "SAR", (150.0, 220.0)),
    ("no_tags", "150", None, None, None, None, (150.0, None)),
    ("only_list_equal", "150", None, "150", None, "SAR", (150.0, None)),
    ("disagrees", "180", "150", "220", "SAR", "SAR", (None, None)),
    ("sale_other_currency", "150", "150", None, "AED", None, (150.0, None)),
    ("sale_takes_list_currency", "150", "150", "220", None, "SAR", (150.0, 220.0)),
    ("json_unparseable", "n/a", "150", "220", "SAR", "SAR", (None, None)),
]


@pytest.mark.parametrize("case,j,s,l,s_cur,l_cur,want", PRICE_CASES, ids=[c[0] for c in PRICE_CASES])
def test_rdr_salla_r15_price_rule(case, j, s, l, s_cur, l_cur, want):
    amounts = _need(_reader(), "amounts")
    og = {}
    for key, value in (("product:sale_price:amount", s), ("product:sale_price:currency", s_cur),
                       ("product:price:amount", l), ("product:price:currency", l_cur)):
        if value is not None:
            og[key] = value
    got = amounts(j, og, "SAR")
    assert tuple(got) == want, "case %s: %s" % (case, got)


def _disallow_row():
    return salla_row(robots=d09._robots(ORIGIN, body="User-agent: *\nDisallow: /x/\n"))


#: (case, [(url, from_product_child)], row factory or None, expected URLs in order)
URL_CASES = [
    ("rule_a_language", [(ORIGIN + "/ar/x/p7", False), (ORIGIN + "/en/x/p7", False)], None, [ORIGIN + "/en/x/p7"]),
    ("rule_a_bare", [(ORIGIN + "/p8", False)], None, [ORIGIN + "/p8"]),
    ("rule_b_product_child", [(ORIGIN + "/en/sea-glass", True)], None, [ORIGIN + "/en/sea-glass"]),
    ("rule_b_not_from_child", [(ORIGIN + "/en/sea-glass", False)], None, []),
    ("cms_page", [(ORIGIN + "/p/about", True)], None, []),
    ("category", [(ORIGIN + "/categories/c1", True)], None, []),
    ("other_site", [(OTHER + "/x/p9", False)], None, []),
    ("disallowed", [(ORIGIN + "/x/p10", False)], _disallow_row, []),
    ("sorted_by_key", [(ORIGIN + "/b/p20", False), (ORIGIN + "/en/sea-glass", True), (ORIGIN + "/a/p100", False)],
     None, [ORIGIN + "/a/p100", ORIGIN + "/b/p20", ORIGIN + "/en/sea-glass"]),
]


@pytest.mark.parametrize("case,locs,row_f,want", URL_CASES, ids=[c[0] for c in URL_CASES])
def test_rdr_salla_r16_product_urls(case, locs, row_f, want):
    from app.services import sitemap_discovery_service as sds

    reader = _reader()
    product_urls = _need(reader, "product_urls")
    row = row_f() if row_f is not None else salla_row()
    got = product_urls(locs, row, d09.NOW, HOST)
    assert got == want, "case %s: %s" % (case, _paths(got))
    pattern = _need(reader, "PRODUCT_ID_RE")
    for url, _ in locs:
        p = urlsplit(url).path
        same = bool(pattern.search(p)) == bool(sds._SALLA_PDP_RE.search(p))
        assert same, "case %s: PRODUCT_ID_RE and the shape constant disagree on %s" % (case, p)


CHALLENGE_404 = (404, {"cf-mitigated": "challenge"}, "")


def test_rdr_salla_r17_challenge_checked_before_gone(monkeypatch, tmp_path):
    rt = routes()
    rt[FERN_URL] = CHALLENGE_404
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, name="page.json")
    h = _salla_host(rep)
    assert h["reason"] == "challenge", "page: reason %s" % h["reason"]
    assert h["counts"].get("salla_gone", 0) == 0, "page: counted as gone"
    assert rig.urls()[-1:] == [FERN_URL], "page: the challenged URL is not the last request"
    rt = routes()
    rt[ORIGIN + "/robots.txt"] = CHALLENGE_404
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, name="robots.json")
    h = _salla_host(rep)
    assert h["reason"] == "challenge", "robots: reason %s" % h["reason"]
    assert rig.urls() == [ORIGIN + "/robots.txt"], "robots: requests %s" % _paths(rig.urls())
    rt = routes()
    rt[ORIGIN + "/sitemap.xml"] = CHALLENGE_404
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, name="sitemap.json")
    h = _salla_host(rep)
    assert h["reason"] == "challenge", "sitemap: reason %s" % h["reason"]
    assert rig.urls()[-1:] == [ORIGIN + "/sitemap.xml"], "sitemap: requests %s" % _paths(rig.urls())


def test_rdr_salla_r18_gone_cap_ends_the_host(monkeypatch, tmp_path):
    rt = routes()
    # eleven dead product pages, keys of equal width (p2001 .. p2011): none has a route, the rig answers 404
    dead = [ORIGIN + "/dead-reed/p%d" % (2000 + i) for i in range(1, 12)]
    rt[PRODUCTS_CHILD] = (200, XML, _urlset(dead))
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, switch="apply", walker="apply", name="cap.json")
    h = _salla_host(rep)
    assert h["reason"] == "salla_gone_cap", "reason %s" % h["reason"]
    assert h["counts"].get("salla_gone") == 10, "salla_gone %s" % h["counts"].get("salla_gone")
    pages = [u for u in rig.urls() if PRODUCT_PATH.search(_path(u))]
    assert len(pages) == 10, "%d product-page requests" % len(pages)
    assert pages[-1] == dead[9], "last product page %s" % _path(pages[-1])
    assert dead[10] not in rig.urls(), "read past the gone cap"
    up = _upserts(rig)
    assert sum(up.values()) == 0, "upserts %s" % up
    # nine dead pages and one good page: under the cap, the walk ends ok and the good page's row is written
    rt = routes()
    rt[PRODUCTS_CHILD] = (200, XML, _urlset(dead[:9] + [FERN_URL]))
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, switch="apply", walker="apply",
                     name="gone_nine.json")
    h = _salla_host(rep)
    assert h["reason"] == "ok", "nine dead: reason %s" % h["reason"]
    assert h["counts"].get("salla_gone") == 9, "nine dead: salla_gone %s" % h["counts"].get("salla_gone")
    pages = [u for u in rig.urls() if PRODUCT_PATH.search(_path(u))]
    assert len(pages) == 10, "nine dead: %d product-page requests" % len(pages)
    up = _upserts(rig)
    assert up["kb_products"] == 1, "nine dead: upserts %s" % up
    rt = routes()
    rt[PRODUCTS_CHILD] = (404, XML, "")
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, name="gone_sitemap.json")
    h = _salla_host(rep)
    assert h["reason"] == "salla_sitemap_gone", "sitemap gone: reason %s" % h["reason"]
    pages = [u for u in rig.urls() if PRODUCT_PATH.search(_path(u))]
    assert pages == [], "sitemap gone: %d product-page requests" % len(pages)


#: an invented address of the shop's own origin ending in .xml, listed inside the products child
CHILD_XML = ORIGIN + "/sitemap-x.xml"


def test_rdr_salla_r19_child_xml_location_not_requested(monkeypatch, tmp_path):
    rt = routes()
    rt[PRODUCTS_CHILD] = (200, XML, _urlset(PRODUCT_LOCS + [CHILD_XML]))
    rt[CHILD_XML] = (200, XML, _urlset([ORIGIN + "/deep-moss/p1007"]))
    rig, rep = _walk(monkeypatch, tmp_path, [salla_row()], rt, name="child_xml.json")
    h = _salla_host(rep)
    assert CHILD_XML not in rig.urls(), "a child sitemap's own .xml entry was requested"
    assert rig.urls() == EXPECTED_URLS, "requests %s" % _paths(rig.urls())
    assert h["reason"] == "ok", "reason %s" % h["reason"]
