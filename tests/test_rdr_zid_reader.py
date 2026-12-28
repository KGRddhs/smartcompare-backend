"""RDR-ZID: the nightly reader for shops on the Zid system, behind a switch that is off.

Rows of spec RDR-ZID section 4: 5 CONTROL rows (green before and after the build:
with ENABLE_FEED_WALKER_ZID unset, off or garbage the walk is today's, request for
request and byte for byte) and 16 RED rows (the reader module, the seam in
scripts/cron_feed_walker.py and the watch line in railway.feedwalker.json).

Rules of this file. A RED row fails at base on an AssertionError only: the new
module is found with ``importlib.util.find_spec`` inside the row, a new walker name
is read through ``_need``, and every other change is observed through the walker's
``main``. Hermetic: the D09 rig (fake fetch, SSRF validator, sleep, clock and
in-memory client); no row opens a socket. Every fixture below is INVENTED: hosts
under the reserved name ``example.test``, a made-up brand and made-up product
names; no page of a real shop is copied here. A failure message names a host, a
field, a fixture URL path or a count, never a page or a row.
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
MODULE = "scripts.feed_reader_zid"
ZID = "ENABLE_FEED_WALKER_ZID"
DELAY_KNOB = "FEED_WALKER_ZID_DELAY_SECONDS"
BUDGET_KNOB = "FEED_WALKER_ZID_MAX_REQUESTS"
LOGGER = "cron_feed_walker"

HOST = "zid-shop-one.example.test"
ORIGIN = "https://" + HOST
OTHER = "https://other-site.example.test"
SHOP = d09.SHOP
SHOP_ROUTES = {"https://" + SHOP + "/products.json": d09._shop_page([d09._shop_product()])}

ROBOTS_BODY = "User-agent: *\nAllow: /\nSitemap: " + ORIGIN + "/sitemap.xml\n"
CEDAR_NAME = "Quiet Cedar Eau de Parfum 100ml"
BRAND = "Zedmark Orvane"


def _index(locs):
    return "<sitemapindex>" + "".join("<sitemap><loc>%s</loc></sitemap>" % u for u in locs) + "</sitemapindex>"


def _urlset(locs):
    return "<urlset>" + "".join("<url><loc>%s</loc></url>" % u for u in locs) + "</urlset>"


INDEX_XML = _index([ORIGIN + "/sitemaps/products-1.xml", ORIGIN + "/sitemaps/pages-1.xml"])
PRODUCT_LOCS = [ORIGIN + "/products/quiet-cedar", ORIGIN + "/en/products/quiet-cedar", ORIGIN + "/products/still-moss",
                ORIGIN + "/categories/oud", OTHER + "/products/far-away"]
PRODUCTS_XML = _urlset(PRODUCT_LOCS)
PRODUCTS_XML_5 = _urlset(PRODUCT_LOCS + [ORIGIN + "/products/pale-reed", ORIGIN + "/products/slow-tide",
                                         ORIGIN + "/products/warm-flint"])

CEDAR_NODE = {"@context": "https://schema.org", "@type": "Product", "name": CEDAR_NAME,
              "brand": {"@type": "Brand", "name": BRAND},
              "offers": {"@type": "Offer", "price": "99.00", "priceCurrency": "SAR",
                         "availability": "https://schema.org/InStock", "sku": "QC-100"}}
OG_TAGS = ('<meta property="product:price:amount" content="190.00">'
           '<meta property="product:price:currency" content="SAR">'
           '<meta property="product:sale_price:amount" content="99.00">'
           '<meta property="product:sale_price:currency" content="SAR">')


def _page(node=None, raw=None, og=True):
    """An invented product page: one JSON-LD block (``raw`` text or ``node``) and the OG price tags."""
    ld = raw if raw is not None else json.dumps(CEDAR_NODE if node is None else node)
    return ("<!doctype html><html><head><title>Invented fixture page</title>" + (OG_TAGS if og else "")
            + '<script type="application/ld+json">' + ld + "</script></head>"
            + "<body><h1>Invented fixture page</h1><p>Made up for a test.</p></body></html>")


PAGE_CEDAR = _page()
PAGE_MOSS = ("<!doctype html><html><head><title>Invented fixture page</title></head>"
             "<body><h1>Still Moss</h1><p>Made up for a test, without structured data.</p></body></html>")

TEXT = {"content-type": "text/plain"}
XML = {"content-type": "application/xml"}
HTML = {"content-type": "text/html"}
EXPECTED_URLS = [ORIGIN + "/robots.txt", ORIGIN + "/sitemap.xml", ORIGIN + "/sitemaps/products-1.xml",
                 ORIGIN + "/en/products/quiet-cedar", ORIGIN + "/products/still-moss"]
CEDAR_URL = ORIGIN + "/en/products/quiet-cedar"
MOSS_URL = ORIGIN + "/products/still-moss"
KB_TABLES = ("kb_products", "kb_variants", "kb_offers")


def zid_row(**kw):
    return d09._merchant(HOST, mechanism="zid", currency_hint="SAR", entry_currency="SAR", country="SA", tier="gcc",
                         **kw)


def routes():
    return {ORIGIN + "/robots.txt": (200, TEXT, ROBOTS_BODY),
            ORIGIN + "/sitemap.xml": (200, XML, INDEX_XML),
            ORIGIN + "/sitemaps/products-1.xml": (200, XML, PRODUCTS_XML),
            CEDAR_URL: (200, HTML, PAGE_CEDAR),
            MOSS_URL: (200, HTML, PAGE_MOSS)}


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
    assert hasattr(mod, name), "%s is missing (RDR-ZID not built)" % name
    return getattr(mod, name)


def _reader():
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "scripts/feed_reader_zid.py does not exist (RDR-ZID not built)"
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
    d09._set(monkeypatch, ZID, switch)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes_)
    rep = Path(tmp_path) / name
    assert d09._run(fw, walker, monkeypatch, ["--report", str(rep)]) == 0, "main did not return 0"
    return rig, d09._report(rep)


def _host(report, host):
    found = [h for h in report["hosts"] if h["host"] == host]
    assert len(found) == 1, "host %s: %d report entries" % (host, len(found))
    return found[0]


def _zid_host(report):
    found = [h for h in report["hosts"] if h["host"] == HOST]
    assert len(found) == 1, "the Zid host was not walked (%d report entries)" % len(found)
    return found[0]


def _upserts(rig):
    return {t: len(rig.client.rows(t)) for t in KB_TABLES}


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_rdr_zid_c1_switch_unset_zid_row_not_walked(monkeypatch, tmp_path):
    common, fw = d09._mods()
    rig_a, rep_a = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP)], dict(SHOP_ROUTES), switch=None,
                         name="a.json")
    rig_b, rep_b = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), zid_row()], _routes_b(), switch=None,
                         name="b.json")
    assert HOST not in [r["host"] for r, _ in fw.select_hosts([zid_row()])], "the Zid row was selected"
    same = hra._digest(rep_b) == hra._digest(rep_a)
    assert same, "the report changed with a Zid row present (switch unset)"
    assert _paths(rig_b.urls()) == _paths(rig_a.urls()) and rig_b.urls() == rig_a.urls(), "the requests changed"
    assert not [u for u in rig_b.urls() if HOST in u], "a URL of the Zid host was fetched"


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
def test_rdr_zid_c2_switch_off_spellings_no_import(monkeypatch, tmp_path, value):
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    rig, _ = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), zid_row()], _routes_b(), switch=value)
    assert MODULE not in sys.modules, "spelling %r imported the reader module" % (value,)
    assert not [u for u in rig.urls() if HOST in u], "spelling %r fetched a URL of the Zid host" % (value,)
    if value == d09.OFF_SPELLINGS[0]:
        text = _repo_bytes("scripts/cron_feed_walker.py").decode("utf-8")
        hits = _module_level_reader_imports(text)
        assert hits == [], "the walker imports a reader at module level: %s" % hits


def test_rdr_zid_c3_seed_selection_unchanged_both_states(monkeypatch):
    common, fw = d09._mods()
    rows = d09._seed_rows()
    for value in (None, "true", "apply"):
        d09._set(monkeypatch, ZID, value)
        hosts = [r["host"] for r, _ in fw.select_hosts(rows)]
        assert len(hosts) == 25, "switch %r: %d hosts selected" % (value, len(hosts))
        digest = hashlib.sha256("\n".join(hosts).encode("ascii")).hexdigest()
        assert digest == d09.FEED_HOSTS_SHA256, "switch %r: the selected host list changed" % (value,)


def test_rdr_zid_c4_other_mechanisms_still_no_reader(monkeypatch, tmp_path):
    salla, mag = "salla-shop.example.test", "mag-shop.example.test"
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(salla, mechanism="salla_api"),
                                             d09._merchant(mag, mechanism="magento_graphql")], {}, switch="true")
    for host in (salla, mag):
        h = _host(rep, host)
        assert h["reason"] == "no_reader", "host %s: reason %s" % (host, h["reason"])
        dry = [k for k in h["counts"] if k.startswith("dry_")]
        assert dry == [], "host %s: dry counts %s" % (host, dry)
    assert rig.fetches == [], "%d requests made" % len(rig.fetches)


BROWSER_WORDS = ("mozilla", "chrome", "safari", "gecko", "applewebkit")
BROWSER_KEYS = {"sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest", "sec-ch-ua", "referer", "accept-language",
                "upgrade-insecure-requests"}


def test_rdr_zid_c5_request_headers_are_todays(monkeypatch, tmp_path):
    from app.services import robots_eval
    from app.services import robots_registry as rr

    expected = {"User-Agent": robots_eval.QARENBOT_UA, "Accept": "*/*"}
    for n, value in enumerate((None, "true")):
        rig, _ = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), zid_row()], _routes_b(), switch=value,
                       name="c5_%d.json" % n)
        assert rig.fetches, "switch %r: no request made" % (value,)
        for f in rig.fetches:
            where = "switch %r, %s%s" % (value, urlsplit(f["url"]).hostname, _path(f["url"]))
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
            assert keys == [], "browser headers %s on %s" % (keys, where)


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------

DELAY_TABLE = [(None, 10.0), ("", 10.0), ("garbage", 10.0), ("0", 10.0), ("-1", 10.0), ("1", 2.0), ("15", 15.0),
               ("999", 60.0)]
BUDGET_TABLE = [(None, 40), ("garbage", 40), ("0", 40), ("3", 3), ("999", 200)]


def test_rdr_zid_r01_module_and_knobs(monkeypatch):
    zr = _reader()
    assert zr.MECHANISM == "zid", "MECHANISM"
    assert zr.FLAG == ZID, "FLAG"
    assert zr.PRODUCT_MARKERS == ("/products/",), "PRODUCT_MARKERS"
    assert zr.GONE == (404, 410), "GONE"
    assert zr.GONE_CAP == 10, "GONE_CAP"
    for raw, want in DELAY_TABLE:
        d09._set(monkeypatch, DELAY_KNOB, raw)
        got = zr.delay_seconds()
        assert got == want, "delay knob %r: %s" % (raw, got)
    for raw, want in BUDGET_TABLE:
        d09._set(monkeypatch, BUDGET_KNOB, raw)
        got = zr.max_requests()
        assert got == want, "budget knob %r: %s" % (raw, got)


SWITCH_TABLE = ([(v, "off") for v in d09.OFF_SPELLINGS + ["dry"]]
                + [(v, "dry") for v in ("true", "1", "yes", "on", " TRUE ")]
                + [("apply", "apply"), (" APPLY ", "apply")])


@pytest.mark.parametrize("value,expected", SWITCH_TABLE)
def test_rdr_zid_r02_seam_and_switch_table(monkeypatch, value, expected):
    common, fw = d09._mods()
    extra = _need(fw, "EXTRA_READERS")
    assert extra.get("zid") == (ZID, "feed_reader_zid"), "EXTRA_READERS['zid']"
    for mech, (flag, mod) in extra.items():
        assert (ROOT / "scripts" / (mod + ".py")).is_file(), "%s: scripts/%s.py does not exist" % (mech, mod)
    d09._set(monkeypatch, ZID, value)
    on = _need(fw, "extra_mechanisms_on")()
    got = _need(fw, "_extra_reader")("zid")
    if expected == "off":
        assert "zid" not in on, "switch %r: zid is on" % (value,)
        assert got is None, "switch %r: a reader answered" % (value,)
    else:
        assert "zid" in on, "switch %r: zid is off" % (value,)
        assert got is not None and got[1] == expected, "switch %r: mode" % (value,)
        assert got[0].__name__ == MODULE, "switch %r: module" % (value,)
    assert fw._extra_reader(["zid"]) is None, "a non-string mechanism got a reader"
    assert fw._feed_entry(zid_row()) is None, "_feed_entry with one argument answered for a zid row"


def test_rdr_zid_r03_dry_walk_reads_the_expected_urls(monkeypatch, tmp_path):
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], routes(), switch="true", walker="true")
    h = _zid_host(rep)
    assert rig.urls() == EXPECTED_URLS, "requests %s" % _paths(rig.urls())
    c = h["counts"]
    assert h["reason"] == "ok", "reason %s" % h["reason"]
    assert (h["pages"], h["products"], h["kept"], h["offers"]) == (2, 2, 1, 0), \
        "pages %d products %d kept %d offers %d" % (h["pages"], h["products"], h["kept"], h["offers"])
    assert c.get("dry_products") == 1, "dry_products %s" % c.get("dry_products")
    assert c.get("dry_variants") == 1, "dry_variants %s" % c.get("dry_variants")
    assert c.get("dry_offers") == 2, "dry_offers %s" % c.get("dry_offers")
    assert c.get("zid_no_jsonld") == 1, "zid_no_jsonld %s" % c.get("zid_no_jsonld")
    assert c.get("zid_gone", 0) == 0, "zid_gone %s" % c.get("zid_gone")
    assert rep["ranking"] == [], "ranking holds %d entries" % len(rep["ranking"])
    assert all(u.startswith(ORIGIN + "/") for u in rig.urls()), "a URL off the shop's origin"
    assert rig.sleeps == [10.0] * 4, "sleeps %s" % rig.sleeps
    assert rig.max_in_flight == 1, "max in flight %d" % rig.max_in_flight


def test_rdr_zid_r04_no_url_without_its_robots_verdict(monkeypatch, tmp_path):
    from scripts import kb_seed_common as common

    # (a) the stored rules disallow one product page
    row_a = zid_row(robots=d09._robots(ORIGIN, body="User-agent: *\nDisallow: /products/still-moss\n"))
    rig_a, rep_a = _walk(monkeypatch, tmp_path, [row_a], routes(), name="a.json")
    assert MOSS_URL not in rig_a.urls(), "/products/still-moss was fetched against the stored rules"
    assert CEDAR_URL in rig_a.urls(), "/en/products/quiet-cedar was not fetched"
    # (b) the robots file declares a sitemap on another site only
    rt_b = routes()
    rt_b[ORIGIN + "/robots.txt"] = (200, TEXT, "User-agent: *\nAllow: /\nSitemap: " + OTHER + "/sitemap.xml\n")
    row_b = zid_row()
    rig_b, rep_b = _walk(monkeypatch, tmp_path, [row_b], rt_b, name="b.json")
    h = _zid_host(rep_b)
    assert h["reason"] == "no_sitemap", "(b) reason %s" % h["reason"]
    assert rig_b.urls() == [ORIGIN + "/robots.txt"], "(b) requests %s" % _paths(rig_b.urls())
    # (c) the stored rules disallow the sitemap folder for the named agent
    row_c = zid_row(robots=d09._robots(ORIGIN, body="User-agent: QarenBot\nDisallow: /sitemaps/\n\n"
                                                    "User-agent: *\nAllow: /\n"))
    rig_c, rep_c = _walk(monkeypatch, tmp_path, [row_c], routes(), name="c.json")
    assert not [u for u in rig_c.urls() if "/sitemaps/" in u], "(c) a sitemap under /sitemaps/ was fetched"
    h = _zid_host(rep_c)
    assert h["reason"] == "no_product_urls", "(c) reason %s" % h["reason"]
    # (d) every fetched URL passes its row's gate
    for label, row, rig in (("a", row_a, rig_a), ("b", row_b, rig_b), ("c", row_c, rig_c)):
        for url in rig.urls():
            reason = common.url_gate(row, url, d09.NOW, require_tos=True)
            assert reason is None, "(%s) %s fetched without its robots verdict (%s)" % (label, _path(url), reason)


REFUSALS = [(429, {}, "throttled"), (503, {}, "throttled"), (403, {}, "bad_feed"), (500, {}, "bad_feed"),
            (200, {"cf-mitigated": "challenge"}, "challenge")]


@pytest.mark.parametrize("status,headers,reason", REFUSALS)
def test_rdr_zid_r05_refusal_ends_the_host(monkeypatch, tmp_path, status, headers, reason):
    rt = routes()
    rt[CEDAR_URL] = (status, dict(HTML, **headers), "")
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, switch="apply", walker="apply")
    h = _zid_host(rep)
    assert h["reason"] == reason, "status %d: reason %s" % (status, h["reason"])
    urls = rig.urls()
    assert urls and urls[-1] == CEDAR_URL, "status %d: the refused URL is not the last request" % status
    assert len(set(urls)) == len(urls), "status %d: a URL was requested twice" % status
    up = _upserts(rig)
    assert sum(up.values()) == 0, "status %d: upserts %s" % (status, up)


@pytest.mark.parametrize("status", [404, 410])
def test_rdr_zid_r06_gone_page_is_skipped(monkeypatch, tmp_path, status):
    rt = routes()
    rt[CEDAR_URL] = (status, HTML, "")
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt)
    h = _zid_host(rep)
    assert h["counts"].get("zid_gone") == 1, "status %d: zid_gone %s" % (status, h["counts"].get("zid_gone"))
    assert rig.urls()[-1:] == [MOSS_URL], "status %d: the walk did not go on to /products/still-moss" % status
    assert h["reason"] == "ok", "status %d: reason %s" % (status, h["reason"])


def test_rdr_zid_r07_budget_counts_every_request(monkeypatch, tmp_path):
    monkeypatch.setenv(BUDGET_KNOB, "3")
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], routes(), name="b3.json")
    h = _zid_host(rep)
    assert rig.urls() == EXPECTED_URLS[:3], "budget 3: requests %s" % _paths(rig.urls())
    assert h["reason"] == "zid_budget", "budget 3: reason %s" % h["reason"]
    assert h["counts"].get("zid_unread") == 2, "budget 3: zid_unread %s" % h["counts"].get("zid_unread")
    monkeypatch.setenv(BUDGET_KNOB, "1")
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], routes(), name="b1.json")
    h = _zid_host(rep)
    assert rig.urls() == EXPECTED_URLS[:1], "budget 1: requests %s" % _paths(rig.urls())
    assert h["reason"] == "zid_budget", "budget 1: reason %s" % h["reason"]
    assert h["counts"].get("zid_budget_spent") == 1, \
        "budget 1: zid_budget_spent %s" % h["counts"].get("zid_budget_spent")
    monkeypatch.setenv(BUDGET_KNOB, "4")
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], routes(), name="b4.json")
    h = _zid_host(rep)
    # one slot left for the two product URLs (sorted by key: cedar, moss); the
    # night's window starts at (day * slots) % 2, day = the rig clock's ordinal
    day = d09.NOW.date().toordinal()
    product_pages = EXPECTED_URLS[3:]
    expected4 = EXPECTED_URLS[:3] + [product_pages[(day * 1) % len(product_pages)]]
    assert rig.urls() == expected4, "budget 4: requests %s" % _paths(rig.urls())
    assert h["reason"] == "ok", "budget 4: reason %s" % h["reason"]
    assert h["counts"].get("zid_unread") == 1, "budget 4: zid_unread %s" % h["counts"].get("zid_unread")


def test_rdr_zid_r08_window_rotates_by_day():
    window = _need(_reader(), "window")
    x = list("abcde")
    assert window(x, 2, 0) == ["a", "b"], "day 0"
    assert window(x, 2, 1) == ["c", "d"], "day 1"
    assert window(x, 2, 2) == ["e", "a"], "day 2"
    assert window(x, 9, 7) == x, "slots over the list"
    assert window([], 3, 1) == [], "empty list"
    assert window(x, 0, 1) == [], "no slot"


FORBIDDEN = ("impersonate", "QarenBot", "NAMED_AGENT", "User-Agent", "Mozilla", "Authorization", "api_key", "cookie",
             "kb_service", ".table(")


def test_rdr_zid_r09_module_source_hygiene():
    _reader()
    raw = _repo_bytes("scripts/feed_reader_zid.py")
    assert all(b < 128 for b in raw), "scripts/feed_reader_zid.py is not ASCII"
    assert b"\r" not in raw, "scripts/feed_reader_zid.py holds a CR"
    text = raw.decode("ascii")
    folded = text.lower()
    for word in FORBIDDEN:
        assert word.lower() not in folded, "scripts/feed_reader_zid.py names %s" % word
    tree = ast.parse(text)
    for node in tree.body:
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + ["%s.%s" % (node.module or "", a.name) for a in node.names]
        for name in names:
            bad = name == "app" or name.startswith("app.") or name.startswith("scripts.cron_feed_walker")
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


def _graph_page():
    node = dict(CEDAR_NODE)
    node.pop("@context")
    return _page(raw=json.dumps({"@context": "https://schema.org",
                                 "@graph": [{"@type": "WebPage", "name": "Invented"}, node]}))


def _brand_str_page():
    node = dict(CEDAR_NODE)
    node["brand"] = BRAND
    return _page(node=node)


def _aggregate_page():
    node = dict(CEDAR_NODE)
    node["offers"] = {"@type": "AggregateOffer", "lowPrice": "99.00", "highPrice": "99.00", "priceCurrency": "SAR",
                      "sku": "QC-100"}
    return _page(node=node)


def _two_prices_page():
    node = dict(CEDAR_NODE)
    node["offers"] = [{"@type": "Offer", "price": "99.00", "priceCurrency": "SAR"},
                      {"@type": "Offer", "price": "149.00", "priceCurrency": "SAR"}]
    return _page(node=node)


ONE = {"name": CEDAR_NAME, "brand": BRAND, "price": "99.00", "currency": "SAR", "sku": "QC-100", "multi": False}
PARSE_CASES = [
    ("cedar", lambda: PAGE_CEDAR, ONE),
    ("graph", _graph_page, ONE),
    ("brand_string", _brand_str_page, ONE),
    ("aggregate_one_price", _aggregate_page, {"name": CEDAR_NAME, "brand": BRAND, "price": "99.00", "multi": False}),
    ("two_prices", _two_prices_page, {"multi": True}),
    ("moss", lambda: PAGE_MOSS, None),
    ("malformed", lambda: _page(raw='{"@type": "Product", "name": '), None),
    ("none", lambda: None, None),
    ("bytes", lambda: b"x", None),
    ("empty", lambda: "", None),
]


@pytest.mark.parametrize("case,body,want", PARSE_CASES, ids=[c[0] for c in PARSE_CASES])
def test_rdr_zid_r10_parse_product_page(case, body, want):
    parse = _need(_reader(), "parse_product_page")
    got = parse(body())
    if want is None:
        assert got is None, "case %s: a product was parsed" % case
        return
    assert isinstance(got, dict), "case %s: no product parsed" % case
    for key, value in want.items():
        assert got.get(key) == value, "case %s: field %s" % (case, key)


def test_rdr_zid_r11_apply_and_mixed_night(monkeypatch, tmp_path):
    from scripts import kb_seed_common as common

    # (a) walker apply, switch apply: the rows are written
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], routes(), switch="apply", walker="apply", name="a.json")
    h = _zid_host(rep)
    assert h["reason"] == "ok", "(a) reason %s" % h["reason"]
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
    kinds_ok = sorted((o["list_vs_sale"], float(o["amount"])) for o in offers) == [("list", 190.0), ("sale", 99.0)]
    assert kinds_ok, "(a) offer fields list_vs_sale / amount"
    currency_ok = all(o["observed_currency"] == "SAR" for o in offers)
    assert currency_ok, "(a) offer field observed_currency"
    rung_ok = all(o["evidence_rung"] == "page_evidence" for o in offers)
    assert rung_ok, "(a) offer field evidence_rung"
    url_ok = all(urlsplit(o["canonical_url"]).hostname == HOST for o in offers)
    assert url_ok, "(a) offer field canonical_url host"
    # (b) the mixed night: the walker applies, the Zid switch is dry
    zid_pid = common.kb_leaf().kb_product_id(BRAND, CEDAR_NAME)
    assert zid_pid is not None, "(b) no juice id for the fixture"
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), zid_row()], _routes_b(), switch="true",
                     walker="apply", name="b.json")
    h = _zid_host(rep)
    n_dry = h["counts"].get("dry_offers")
    assert n_dry == 2, "(b) dry_offers %s" % n_dry
    shop_reason = _host(rep, SHOP)["reason"]
    assert shop_reason == "ok", "(b) the Shopify host reason %s" % shop_reason
    offers = rig.client.rows("kb_offers")
    n_offers = len(offers)
    all_shop = n_offers > 0 and all(o["merchant_id"] == SHOP for o in offers)
    assert all_shop, "(b) %d offer rows; field merchant_id not all the Shopify host" % n_offers
    n_zid_offers = sum(1 for o in offers if HOST in o["canonical_url"])
    assert n_zid_offers == 0, "(b) %d offer rows name the Zid host" % n_zid_offers
    n_zid_products = sum(1 for p in rig.client.rows("kb_products") if p["id"] == zid_pid)
    assert n_zid_products == 0, "(b) %d Zid product rows written" % n_zid_products
    n_zid_variants = sum(1 for v in rig.client.rows("kb_variants") if v["product_id"] == zid_pid)
    assert n_zid_variants == 0, "(b) %d Zid variant rows written" % n_zid_variants
    zid_ranked = zid_pid in [r["pid"] for r in rep["ranking"]]
    assert not zid_ranked, "(b) the Zid juice is ranked"
    # (c) no brand on the page: counted, nothing written
    node = dict(CEDAR_NODE)
    node.pop("brand")
    rt = routes()
    rt[CEDAR_URL] = (200, HTML, _page(node=node))
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, switch="apply", walker="apply", name="c.json")
    h = _zid_host(rep)
    n_no_brand = h["counts"].get("no_brand")
    assert n_no_brand == 1, "(c) no_brand %s" % n_no_brand
    n_products = len(rig.client.rows("kb_products"))
    assert n_products == 0, "(c) %d product rows written" % n_products
    # (d) no variant key: the product row stays, no offer row
    monkeypatch.setattr(common.kb_leaf(), "kb_variant_key", lambda *a, **k: None)
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], routes(), switch="apply", walker="apply", name="d.json")
    h = _zid_host(rep)
    n_no_variant = h["counts"].get("no_variant")
    assert n_no_variant == 1, "(d) no_variant %s" % n_no_variant
    n_products = len(rig.client.rows("kb_products"))
    assert n_products == 1, "(d) %d product rows" % n_products
    n_offers = len(rig.client.rows("kb_offers"))
    assert n_offers == 0, "(d) %d offer rows written" % n_offers


def test_rdr_zid_r12_one_constant_log_line(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _walk(monkeypatch, tmp_path, [zid_row()], routes(), switch="true")
    recs = caplog.records[start:]
    mine = [r for r in recs if r.name == LOGGER and ("zid host=" + HOST) in r.getMessage()]
    assert len(mine) == 1, "%d zid lines for the host" % len(mine)
    msg = mine[0].getMessage()
    assert "requests=5 " in msg, "requests count"
    assert "offers=2 " in msg, "offers count"
    for word in ("Quiet Cedar", BRAND, "99.00"):
        named = [r for r in recs if word in r.getMessage()]
        assert named == [], "%d log records name a fixture value" % len(named)


def test_rdr_zid_r13_watch_pattern():
    cfg = json.loads((ROOT / "railway.feedwalker.json").read_text(encoding="utf-8"))
    pats = cfg["build"]["watchPatterns"]
    assert "scripts/feed_reader_zid.py" in pats, "the reader module is not watched"
    for p in ("scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "railway.feedwalker.json"):
        assert p in pats, "%s is no longer watched" % p


def test_rdr_zid_r14_error_in_the_reader_is_contained(monkeypatch, tmp_path, caplog):
    common, fw = d09._mods()
    orig = fw._offers

    def boom(walk, *a, **k):
        if walk.host == HOST:
            raise RuntimeError("invented failure")
        return orig(walk, *a, **k)

    monkeypatch.setattr(fw, "_offers", boom)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP), zid_row()], _routes_b(), switch="true")
    h = _zid_host(rep)
    assert h["reason"] == "error_RuntimeError", "reason %s" % h["reason"]
    assert _host(rep, SHOP)["reason"] == "ok", "the Shopify host did not end ok"
    mine = [r for r in caplog.records[start:] if r.name == LOGGER and ("zid host=" + HOST) in r.getMessage()]
    assert len(mine) == 1, "%d zid lines for the host" % len(mine)


CHALLENGE_404 = (404, {"cf-mitigated": "challenge"}, "")


def test_rdr_zid_r15_challenge_checked_before_gone(monkeypatch, tmp_path):
    rt = routes()
    rt[CEDAR_URL] = CHALLENGE_404
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, name="page.json")
    h = _zid_host(rep)
    assert h["reason"] == "challenge", "page: reason %s" % h["reason"]
    assert h["counts"].get("zid_gone", 0) == 0, "page: counted as gone"
    assert rig.urls()[-1:] == [CEDAR_URL], "page: the challenged URL is not the last request"
    rt = routes()
    rt[ORIGIN + "/robots.txt"] = CHALLENGE_404
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, name="robots.json")
    h = _zid_host(rep)
    assert h["reason"] == "challenge", "robots: reason %s" % h["reason"]
    assert rig.urls() == [ORIGIN + "/robots.txt"], "robots: requests %s" % _paths(rig.urls())
    rt = routes()
    rt[ORIGIN + "/sitemap.xml"] = CHALLENGE_404
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, name="sitemap.json")
    h = _zid_host(rep)
    assert h["reason"] == "challenge", "sitemap: reason %s" % h["reason"]
    assert rig.urls()[-1:] == [ORIGIN + "/sitemap.xml"], "sitemap: requests %s" % _paths(rig.urls())


def test_rdr_zid_r16_gone_cap_ends_the_host(monkeypatch, tmp_path):
    rt = routes()
    # eleven dead product pages, keys of equal width (dead-reed-01 .. dead-reed-11): none has a route, the rig
    # answers 404
    dead = [ORIGIN + "/products/dead-reed-%02d" % i for i in range(1, 12)]
    rt[ORIGIN + "/sitemaps/products-1.xml"] = (200, XML, _urlset(dead))
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, switch="apply", walker="apply", name="cap.json")
    h = _zid_host(rep)
    assert h["reason"] == "zid_gone_cap", "reason %s" % h["reason"]
    assert h["counts"].get("zid_gone") == 10, "zid_gone %s" % h["counts"].get("zid_gone")
    pages = [u for u in rig.urls() if "/products/" in _path(u)]
    assert len(pages) == 10, "%d product-page requests" % len(pages)
    assert pages[-1] == dead[9], "last product page %s" % _path(pages[-1])
    assert dead[10] not in rig.urls(), "read past the gone cap"
    up = _upserts(rig)
    assert sum(up.values()) == 0, "upserts %s" % up
    # nine dead pages and one good page: under the cap, the walk ends ok and the good page's row is written
    rt = routes()
    rt[ORIGIN + "/sitemaps/products-1.xml"] = (200, XML, _urlset(dead[:9] + [CEDAR_URL]))
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, switch="apply", walker="apply",
                     name="gone_nine.json")
    h = _zid_host(rep)
    assert h["reason"] == "ok", "nine dead: reason %s" % h["reason"]
    assert h["counts"].get("zid_gone") == 9, "nine dead: zid_gone %s" % h["counts"].get("zid_gone")
    pages = [u for u in rig.urls() if "/products/" in _path(u)]
    assert len(pages) == 10, "nine dead: %d product-page requests" % len(pages)
    up = _upserts(rig)
    assert up["kb_products"] == 1, "nine dead: upserts %s" % up
    rt = routes()
    rt[ORIGIN + "/sitemaps/products-1.xml"] = (404, XML, "")
    rig, rep = _walk(monkeypatch, tmp_path, [zid_row()], rt, name="gone_sitemap.json")
    h = _zid_host(rep)
    assert h["reason"] == "zid_sitemap_gone", "sitemap gone: reason %s" % h["reason"]
    pages = [u for u in rig.urls() if "/products/" in _path(u)]
    assert pages == [], "sitemap gone: %d product-page requests" % len(pages)
