"""RDR-ROBOTS: both further readers also obey the robots file they fetch in the walk.

Rows of spec RDR-ROBOTS section 4 (ruled version 3) with the lane's word (LANE_WORD_1,
FIX_ORDER_1): 26 rows, 16 RED rows (r01-r14, k02, c03) with 41 cases and 10 CONTROL rows
(c01, c02, c04-c10, k01) with 24 cases, 65 cases in all. Every reader row runs for both
readers (the Zid reader and the Salla reader); c10 runs for the Salla reader only. M4: an
address, and every redirect hop, is requested only when the stored robots record AND both
rule lists of the robots file fetched in the walk allow it; a whole-site disallow, an
unreadable file, a refused hop and every declared sitemap dropped end the host. M2: the
child marker is read after the host (the path and the query), never on the host. M3: only
the <loc> of a <url> or <sitemap> entry is read, and a file address is never requested. M6:
one-pass cuts with a count bound, for the JSON-LD blocks and for the price tags. Letter B:
one optional keyword-only predicate on the polite fetcher; with it unset every caller of the
fetcher that the repository holds makes today's requests (k01 re-takes the census).

Rules of this file. A RED row fails at base on an AssertionError only: a reader module
is reached through the precedents' ``_reader`` inside the row, a new name through
``_need``, the new keyword through ``inspect.signature``. Hermetic: the D09, D11 and S16
rigs (fake fetch, SSRF validator, sleep, clock and in-memory client); no row opens a
socket. Every fixture is INVENTED: hosts under the reserved name ``example.test``, the
precedents' made-up brands and product names, made-up XML name spaces under
``https://example.test/ns/``; no page of a real shop is copied here. A failure message
names a reader, a host, a fixture path, a field or a count, never a page.
"""
import ast
import asyncio
import importlib
import inspect
import json
import logging
import re
import sys
import time
import warnings
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_rdr_salla_reader as s
from tests import test_rdr_zid_reader as z
from tests import test_s81_d09_feed_walker as d09
from tests import test_s81_d11_pdp_discovery as d11
from tests import test_s81_s16c_wdqs_exemption as s16c

ROOT = Path(__file__).resolve().parents[1]
THIS = "tests/test_rdr_robots.py"
LOGGER = "cron_feed_walker"
STRICT_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
READER_KNOBS = (z.DELAY_KNOB, z.BUDGET_KNOB, s.DELAY_KNOB, s.BUDGET_KNOB)


class Reader:
    """One reader's adapter (spec RDR-ROBOTS section 4, READERS)."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


ZID = Reader(t=z, module="scripts.feed_reader_zid", p="zid", mech="zid", row=z.zid_row, routes=z.routes,
             host=z.HOST, origin=z.ORIGIN, expected=z.EXPECTED_URLS, first=z.CEDAR_URL, second=z.MOSS_URL,
             child=z.ORIGIN + "/sitemaps/products-1.xml", page_ok=z.PAGE_CEDAR, page_nold=z.PAGE_MOSS,
             node=z.CEDAR_NODE, page_path=lambda i: "/products/item-%d" % i, page_prefix="/products/item-",
             og_ok={"product:price:amount": "190.00", "product:price:currency": "SAR",
                    "product:sale_price:amount": "99.00", "product:sale_price:currency": "SAR"},
             ld=lambda node: json.dumps(node), loc_item=lambda url: url,
             img=z.ORIGIN + "/products/quiet-cedar-photo", file_url=z.ORIGIN + "/products/still-moss.png",
             moved_host="zid-product-hall.example.test", pages_child="/sitemaps/pages-1.xml",
             pages_body=lambda origin: z._urlset([]))
SALLA = Reader(t=s, module="scripts.feed_reader_salla", p="salla", mech="salla_pages", row=s.salla_row,
               routes=s.routes, host=s.HOST, origin=s.ORIGIN, expected=s.EXPECTED_URLS, first=s.FERN_URL,
               second=s.PEBBLE_URL, child=s.PRODUCTS_CHILD, page_ok=s.PAGE_FERN, page_nold=s.PAGE_PEBBLE,
               node=s.FERN_NODE, page_path=lambda i: "/q-item/p%d" % (2000 + i), page_prefix="/q-item/p",
               og_ok={"product:price:amount": "220.00", "product:price:currency": "SAR",
                      "product:sale_price:amount": "150.00", "product:sale_price:currency": "SAR"},
               ld=lambda node: json.dumps({"@context": "https://schema.org", "@graph": [s.SITE_NODE, node]}),
               loc_item=lambda url: (url, True),
               img=s.ORIGIN + "/images/calm-fern-front", file_url=s.ORIGIN + "/media/grey-pebble.webp",
               moved_host="salla-product-hall.example.test", pages_child="/sitemap_pages_1.xml",
               pages_body=lambda origin: s._urlset([origin + "/en/about-us"]))
READERS = [ZID, SALLA]
IDS = ["zid", "salla"]

#: the pattern of both readers at base (scripts/feed_reader_zid.py:73-74), the frozen reference of r11
OLD_LD = re.compile(r"<script\b[^>]*\btype\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script\s*>",
                    re.IGNORECASE | re.DOTALL)
OG_HEAD = "<!doctype html><html><head><title>Invented fixture page</title>"
OG_TAIL = "</head><body><p>Made up for a test.</p></body></html>"
LD_OPEN = '<script type="application/ld+json">'
NS_SITEMAP = "https://example.test/ns/sitemap"
NS_IMAGE = "https://example.test/ns/image"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    hra._clean_env(monkeypatch)
    for name in READER_KNOBS:
        monkeypatch.delenv(name, raising=False)
    yield


def _need(mod, name):
    assert hasattr(mod, name), "%s is missing (RDR-ROBOTS not built)" % name
    return getattr(mod, name)


def _path(url):
    return urlsplit(url).path if isinstance(url, str) else "?"


def row_at(R, host):
    return d09._merchant(host, mechanism=R.mech, currency_hint="SAR", entry_currency="SAR", country="SA", tier="gcc")


def moved(R, host):
    """The reader's routes with every key AND every address in every body moved to ``host``."""
    out = {}
    for key, (status, headers, body) in R.routes().items():
        out[key.replace(R.host, host)] = (status, headers, body.replace(R.host, host))
    return out


def fresh(R, body):
    """The reader's routes with the robots file fetched in the walk answering ``body``."""
    out = R.routes()
    out[R.origin + "/robots.txt"] = (200, z.TEXT, body + "Sitemap: " + R.origin + "/sitemap.xml\n")
    return out


def _reader_lines(records, R):
    return [r for r in records if r.name == LOGGER and (R.p + " host=") in r.getMessage()]


def _walker_lines(records, host):
    return [r for r in records if r.name == LOGGER and ("host=%s reason=" % host) in r.getMessage()]


def _no_upsert(R, rig):
    up = R.t._upserts(rig)
    assert sum(up.values()) == 0, "%s: upserts %s" % (R.p, up)


def CORNERS(R):
    """Six pages holding the reader's node, each block written as a corner of the base pattern."""
    good = R.ld(R.node)
    odd = R.ld(dict(R.node, category="a</scripts>b"))
    return {
        "u": OG_HEAD + '<SCRIPT TYPE="application/ld+json">' + good + "</SCRIPT>" + OG_TAIL,
        "q": OG_HEAD + "<script type=application/ld+json>" + good + "</script >" + OG_TAIL,
        "a": OG_HEAD + "<script data-x='1' type='application/ld+json'>" + good + "</script\n>" + OG_TAIL,
        "j": (OG_HEAD + '<script type="text/javascript">var t = {"@type": "Product"};</script>'
              + LD_OPEN + good + "</script>" + OG_TAIL),
        "m": OG_HEAD + LD_OPEN + '{"@type": "Product", "name": </script>' + LD_OPEN + good + "</script>" + OG_TAIL,
        "s": OG_HEAD + LD_OPEN + odd + "</script>" + OG_TAIL,
    }


def OG_CORNERS(R):
    """Nine (page, expected) pairs; each expected value is what og_prices gives at base."""
    many = "".join('<meta name="x-%d" content="%d">' % (i, i) for i in range(200))
    tags = {
        "a": ('<meta content="12.50" property="product:price:amount">', {"product:price:amount": "12.50"}),
        "b": ("<META PROPERTY='product:price:currency' CONTENT='SAR'>", {"product:price:currency": "SAR"}),
        "c": ('<meta\n  property = "product:sale_price:amount"\n  content = " 9.75 " />',
              {"product:sale_price:amount": "9.75"}),
        "d": ('<meta property="product:price:amount" content="1.00"><meta property="product:price:amount" '
              'content="2.00">', {"product:price:amount": "1.00"}),
        "e": ('<meta content="a>b" property="product:price:amount"><meta property="product:price:amount" '
              'content="3.00">', {"product:price:amount": "3.00"}),
        "f": ('<meta 9property="product:sale_price:currency" data-x content="SAR">',
              {"product:sale_price:currency": "SAR"}),
        "g": ('<metadata property="product:price:amount" content="5.00"><meta property=product:price:amount '
              'content=6.00>', {}),
        "h": (many + '<meta property="product:price:amount" content="7.00"><meta property="product:price:currency" '
              'content="BHD">', {"product:price:amount": "7.00", "product:price:currency": "BHD"}),
    }
    out = {letter: (OG_HEAD + text + OG_TAIL, want) for letter, (text, want) in tags.items()}
    out["i"] = (R.page_ok, R.og_ok)
    return out


# ---------------------------------------------------------------------------
# k01: the census of the polite fetcher's callers (spec 2.7) and the base get
# ---------------------------------------------------------------------------

CENSUS_FOLDERS = (".qa-bh-sourcing", ".qa-bias-rerun", "app", "backend", "docs", "scripts", "tests")
CENSUS_SKIP_PARTS = frozenset({"__pycache__", ".venv", "venv", "node_modules", "site-packages"})
CENSUS = frozenset({
    ("scripts/cron_feed_walker.py", "_run", "CONSTRUCT"),
    ("scripts/cron_feed_walker.py", "walk_host", "GET"),
    ("scripts/cron_feed_walker.py", "_probe_currency", "GET"),
    ("scripts/cron_feed_walker.py", "_check_meta", "GET"),
    ("scripts/cron_kb_enrich.py", "EnrichRun.__init__", "CONSTRUCT"),
    ("scripts/cron_kb_enrich.py", "EnrichRun.fetch", "GET"),
    ("scripts/cron_pdp_discovery.py", "_run", "CONSTRUCT"),
    ("scripts/cron_pdp_discovery.py", "discover_host", "GET"),
    ("scripts/cron_pdp_discovery.py", "discover_host._fetch", "GET"),
    ("scripts/cron_pdp_discovery.py", "_cdx", "GET"),
    ("scripts/seed_kb_brands_wikidata.py", "_run", "CONSTRUCT"),
    ("scripts/seed_kb_brands_wikidata.py", "_run", "GET"),
    ("scripts/feed_reader_zid.py", "walk.get", "GET"),
    ("scripts/feed_reader_salla.py", "walk.get", "GET"),
    ("tests/test_s81_d09_feed_walker.py", "Rig.__init__._pf", "CONSTRUCT"),
    ("tests/test_s81_d09_feed_walker.py", "Rig.__init__", "REPLACE"),
    ("tests/test_s81_d11_pdp_discovery.py", "Rig.__init__._pf", "CONSTRUCT"),
    ("tests/test_s81_d11_pdp_discovery.py", "Rig.__init__", "REPLACE"),
    ("tests/test_s81_s16_kb_seed.py", "Rig.__init__._pf", "CONSTRUCT"),
    ("tests/test_s81_s16_kb_seed.py", "Rig.__init__", "REPLACE"),
    ("tests/test_s81_s19_gap_queue.py", "_run", "REPLACE"),
})
READER_FILES = ("scripts/feed_reader_zid.py", "scripts/feed_reader_salla.py")
#: PoliteFetcher.get at base (scripts/kb_seed_common.py:326-327): name, kind, default
BASE_GET = (("self", inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.empty),
            ("url", inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.empty),
            ("row", inspect.Parameter.POSITIONAL_OR_KEYWORD, None),
            ("now", inspect.Parameter.POSITIONAL_OR_KEYWORD, None),
            ("gate", inspect.Parameter.KEYWORD_ONLY, True),
            ("timeout", inspect.Parameter.KEYWORD_ONLY, 20.0),
            ("delay", inspect.Parameter.KEYWORD_ONLY, None))
FETCH_FIELDS = ("status", "headers", "body", "url", "refused", "gate")


def _named(node, name):
    return ((isinstance(node, ast.Name) and node.id == name)
            or (isinstance(node, ast.Attribute) and node.attr == name))


def _census_hits(rel, tree):
    """(triples, GET hits) of one file by the frozen RULE of spec 2.7."""
    aliases = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and _named(node.value, "PoliteFetcher"):
            aliases.update(t.id for t in node.targets if isinstance(t, ast.Name))
    triples, gets = set(), []

    def visit(node, chain):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visit(child, chain + [child.name])
                continue
            if isinstance(child, ast.Call):
                func = child.func
                where = ".".join(chain) or "<module>"
                if _named(func, "PoliteFetcher") or (isinstance(func, ast.Name) and func.id in aliases):
                    triples.add((rel, where, "CONSTRUCT"))
                if (isinstance(func, ast.Attribute) and func.attr == "setattr" and len(child.args) >= 2
                        and isinstance(child.args[1], ast.Constant) and child.args[1].value == "PoliteFetcher"):
                    triples.add((rel, where, "REPLACE"))
                if isinstance(func, ast.Attribute) and func.attr == "get":
                    recv = func.value
                    name = recv.id if isinstance(recv, ast.Name) else (
                        recv.attr if isinstance(recv, ast.Attribute) else "")
                    if name.lower().endswith("fetcher"):
                        triples.add((rel, where, "GET"))
                        kws = [k.arg for k in child.keywords]
                        gets.append((rel, child.lineno, frozenset(k for k in kws if k), None in kws))
            visit(child, chain)

    visit(tree, [])
    return triples, gets


def census_scan():
    """The census re-taken at run time: every .py file of CENSUS_FOLDERS and of the root whose
    text holds "fetcher" in any case, by spec 2.7's RULE (this file itself skipped)."""
    paths = set()
    for folder in CENSUS_FOLDERS:
        base = ROOT / folder
        if base.is_dir():
            paths.update(base.rglob("*.py"))
    paths.update(ROOT.glob("*.py"))
    triples, gets = set(), []
    for path in sorted(paths):
        parts = path.relative_to(ROOT).parts
        rel = "/".join(parts)
        if CENSUS_SKIP_PARTS & set(parts) or rel == THIS or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "fetcher" not in text.lower():
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            try:
                tree = ast.parse(text)
            except SyntaxError:
                tree = None
        assert tree is not None, "census: %s does not parse" % rel
        hits, more = _census_hits(rel, tree)
        triples |= hits
        gets.extend(more)
    return triples, gets


async def _base_get(self, url, row=None, now=None, *, gate=True, timeout=20.0, delay=None):
    """PoliteFetcher.get as at BASE 4de002ed (scripts/kb_seed_common.py:326-340): the
    reference of row k01's clause (5)."""
    common = importlib.import_module("scripts.kb_seed_common")
    may = None
    if gate:
        reason = common.url_gate(row, url, now, require_tos=self.require_tos)
        if reason is not None:
            return common.FetchResult(None, {}, "", url, "gate", reason)
        may = self._may(row, now)
    if delay is None and isinstance(row, dict):
        delay = self._rr._stored_crawl_delay(row)
    self.requests += 1
    res = await self._rr._fetch_following(url, self._fetch, self._validate, self._polite, delay,
                                          timeout, may_fetch=may)
    body = res.body[:common.MAX_BODY_CHARS] if isinstance(res.body, str) else ""
    return common.FetchResult(res.status, res.headers, body, res.url, res.refused, None)


def pf_rig(monkeypatch, cls, routes):
    """A polite fetcher built directly over a D09 rig (as the rig's own seam builds it), for the
    row z.zid_row() and the clock d09.NOW; ``cls`` is the class taken before the first rig."""
    common = importlib.import_module("scripts.kb_seed_common")
    rig = d09.Rig(monkeypatch, common, merchants=[], routes=routes)
    return rig, cls(fetch=rig.fetch, validate=rig.validate, sleep=rig.sleep, require_tos=True)


def _k01_run(rc, rig, rep):
    return {"rc": rc, "fetches": [dict(f) for f in rig.fetches], "sleeps": list(rig.sleeps),
            "report": rep.read_bytes() if rep.exists() else None}


def _same_runs(part, built, base):
    """The built get and the base get gave the same runs (never prints a URL or a body)."""
    assert len(built) == len(base), "%s: %d runs built, %d at base" % (part, len(built), len(base))
    for run, (one, two) in enumerate(zip(built, base)):
        assert one["rc"] == two["rc"], "%s run %d: field rc" % (part, run)
        n_one, n_two = len(one["fetches"]), len(two["fetches"])
        assert n_one == n_two, "%s run %d: %d fetches built, %d at base" % (part, run, n_one, n_two)
        for i, (f, g) in enumerate(zip(one["fetches"], two["fetches"])):
            for field in sorted(set(f) | set(g)):
                same = f.get(field) == g.get(field)
                assert same, "%s run %d: fetch %d field %s" % (part, run, i, field)
        same = one["sleeps"] == two["sleeps"]
        assert same, "%s run %d: field sleeps" % (part, run)
        same = one["report"] == two["report"]
        assert same, "%s run %d: field report" % (part, run)


def _k01_core(monkeypatch, cls):
    # (3) THE SIGNATURE
    params = list(inspect.signature(cls.get).parameters.values())
    base_names = [name for name, _, _ in BASE_GET]
    kept = [p for p in params if p.name in base_names]
    assert [p.name for p in kept] == base_names, "core (3): a parameter of base was renamed, lost or moved"
    for p, (name, kind, default) in zip(kept, BASE_GET):
        assert p.kind == kind, "core (3): parameter %s kind" % name
        if default is inspect.Parameter.empty:
            assert p.default is inspect.Parameter.empty, "core (3): parameter %s gained a default" % name
        else:
            same = p.default == default and type(p.default) is type(default)
            assert same, "core (3): parameter %s default" % name
    for p in params:
        if p.name not in base_names:
            assert p.kind == inspect.Parameter.KEYWORD_ONLY, "core (3): parameter %s is not keyword-only" % p.name
            assert p.default is None, "core (3): parameter %s default is not None" % p.name
    triples, gets = census_scan()
    # (2) THE KEYWORD
    bad = sorted("%s:%d" % (rel, line) for rel, line, kws, star in gets
                 if rel not in READER_FILES and ("also" in kws or star))
    assert bad == [], "core (2): a fetcher get outside the two readers passes also or **: %s" % bad
    # (1) THE CENSUS
    appeared = sorted("%s %s %s" % t for t in triples - CENSUS)
    gone = sorted("%s %s %s" % t for t in CENSUS - triples)
    assert not appeared and not gone, "core (1): the census changed (the next unit re-checks): appeared %s; gone %s" % (
        appeared, gone)
    # (4) the default path over pf_rig, as frozen at the gate
    from app.services import robots_eval

    headers = {"User-Agent": robots_eval.QARENBOT_UA, "Accept": "*/*"}
    a, b, refused = z.ORIGIN + "/k01/a", z.ORIGIN + "/k01/b", z.ORIGIN + "/private/k01"
    stored = z.zid_row(robots=d09._robots(z.ORIGIN, body="User-agent: *\nDisallow: /private/\n"))
    cases = (
        ("a", {a: (200, z.HTML, "k01 a")}, z.zid_row(), (200, z.HTML, "k01 a", a, None, None), [a]),
        ("b", {a: (301, {"location": b}, ""), b: (200, z.HTML, "k01 b")}, z.zid_row(),
         (200, z.HTML, "k01 b", b, None, None), [a, b]),
        ("c", {a: (301, {"location": refused}, "")}, stored, (None, {}, "", refused, "robots", None), [a]),
    )
    for label, routes, row, want, fetched in cases:
        rig, fetcher = pf_rig(monkeypatch, cls, routes)
        res = asyncio.run(fetcher.get(a, row, d09.NOW))
        for field, value in zip(FETCH_FIELDS, want):
            same = getattr(res, field) == value
            assert same, "core (4) case %s: field %s" % (label, field)
        urls_ok = [f["url"] for f in rig.fetches] == fetched
        assert urls_ok, "core (4) case %s: %d fetches" % (label, len(rig.fetches))
        for i, f in enumerate(rig.fetches):
            same = f["headers"] == headers
            assert same, "core (4) case %s: fetch %d field headers" % (label, i)
            assert f["allow_redirects"] is False, "core (4) case %s: fetch %d field allow_redirects" % (label, i)


def _k01_walker(monkeypatch, tmp_path, cls):
    common, fw = d09._mods()

    def scenario(tag):
        runs = []
        for strict in (None, "true"):
            d09._set(monkeypatch, STRICT_FLAG, strict)
            rig = d09.Rig(monkeypatch, common, merchants=[d09._merchant(z.SHOP)], routes=z.SHOP_ROUTES)
            rep = Path(tmp_path) / ("k01_walker_%s_%s.json" % (tag, "strict" if strict else "plain"))
            rc = d09._run(fw, "true", monkeypatch, ["--report", str(rep)])
            runs.append(_k01_run(rc, rig, rep))
        return runs

    built = scenario("built")
    monkeypatch.setattr(cls, "get", _base_get)
    _same_runs("walker", built, scenario("base"))


def _k01_pdp_discovery(monkeypatch, tmp_path, cls):
    monkeypatch.setenv("ENABLE_CC_CDX", "true")
    monkeypatch.setenv("KB_CC_INDEX", d11.INDEX)
    for name in ("PDP_DISCOVERY_MAX_HOSTS", "PDP_DISCOVERY_MAX_JUICES", "PDP_DISCOVERY_MAX_CHILDREN"):
        monkeypatch.delenv(name, raising=False)
    common, pd = d11._mods()

    def scenario(tag):
        rig = d11.Rig(monkeypatch, common, merchants=[d11._merchant(d11.HOST)], routes=d11._std_routes())
        rep = Path(tmp_path) / ("k01_pdp_%s.json" % tag)
        rc = d11._run(pd, "true", monkeypatch, ["--report", str(rep)])
        return [_k01_run(rc, rig, rep)]

    built = scenario("built")
    monkeypatch.setattr(cls, "get", _base_get)
    _same_runs("pdp_discovery", built, scenario("base"))


def _k01_brands_seed(monkeypatch, tmp_path, caplog, cls):
    for name in s16c.UNIT_ENV:
        monkeypatch.delenv(name, raising=False)

    def scenario(tag):
        run_dir = Path(tmp_path) / ("k01_brands_" + tag)
        run_dir.mkdir()
        rc, rig, rep, _infos = s16c._go(monkeypatch, run_dir, caplog,
                                        [(200, {}, s16c.ALLOWED), (429, {}, s16c.RETRY_BODY), s16c._bindings()])
        return [_k01_run(rc, rig, rep)]

    built = scenario("built")
    monkeypatch.setattr(cls, "get", _base_get)
    _same_runs("brands_seed", built, scenario("base"))


# ---------------------------------------------------------------------------
# M4 RED rows
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r01_m4_fresh_page_disallow_dropped(monkeypatch, tmp_path, caplog, R):
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    routes_ = fresh(R, "User-agent: *\nDisallow: " + _path(R.second) + "\n")
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], routes_)
    h = R.t._host(rep, R.host)
    want = [u for u in R.expected if u != R.second]
    assert rig.urls() == want, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))
    assert h["reason"] == "ok", "%s: reason %s" % (R.p, h["reason"])
    n = h["counts"].get(R.p + "_fresh_disallowed")
    assert n == 1, "%s: %s_fresh_disallowed %s" % (R.p, R.p, n)
    mine = _reader_lines(caplog.records[start:], R)
    assert len(mine) == 1, "%s: %d reader lines for the host" % (R.p, len(mine))
    assert "requests=4 " in mine[0].getMessage(), "%s: the requests count of the reader line" % R.p


R02_BODIES = (("a", "User-agent: QarenBot\nDisallow: %s\n\nUser-agent: *\nAllow: /\n"),
              ("b", "User-agent: QarenBot\nAllow: /\n\nUser-agent: *\nDisallow: %s\n"))


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r02_m4_named_and_star_lists_both_judge(monkeypatch, tmp_path, R):
    for label, text in R02_BODIES:
        rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], fresh(R, text % _path(R.first)),
                             name="r02_%s.json" % label)
        h = R.t._host(rep, R.host)
        assert R.first not in rig.urls(), "%s (%s): %s was requested" % (R.p, label, _path(R.first))
        assert h["reason"] == "ok", "%s (%s): reason %s" % (R.p, label, h["reason"])
        n = h["counts"].get(R.p + "_fresh_disallowed")
        assert n == 1, "%s (%s): %s_fresh_disallowed %s" % (R.p, label, R.p, n)


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r03_m4_sitemap_and_child_judged(monkeypatch, tmp_path, R):
    routes_a = fresh(R, "User-agent: *\nDisallow: " + _path(R.child) + "\n")
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], routes_a, name="r03_a.json")
    h = R.t._host(rep, R.host)
    assert rig.urls() == R.expected[:2], "%s (a): requests %s" % (R.p, R.t._paths(rig.urls()))
    assert h["reason"] == "no_product_urls", "%s (a): reason %s" % (R.p, h["reason"])
    n = h["counts"].get(R.p + "_fresh_disallowed")
    assert n == 1, "%s (a): %s_fresh_disallowed %s" % (R.p, R.p, n)
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], fresh(R, "User-agent: *\nDisallow: /sitemap.xml\n"),
                         name="r03_b.json")
    h = R.t._host(rep, R.host)
    assert rig.urls() == R.expected[:1], "%s (b): requests %s" % (R.p, R.t._paths(rig.urls()))
    assert h["reason"] == "robots_fresh_disallow", "%s (b): reason %s" % (R.p, h["reason"])


def _r04_routes(R, robots_rules):
    """Two declared sitemaps: sm-a.xml an index of six empty product children, sm-b.xml an
    index of one product child listing 30 pages (one prefix route answers every page)."""
    o = R.origin
    declared = "Sitemap: " + o + "/sm-a.xml\nSitemap: " + o + "/sm-b.xml\n"
    out = {o + "/robots.txt": (200, z.TEXT, robots_rules + declared),
           o + "/sm-a.xml": (200, z.XML, z._index([o + "/sm-a-products-%d.xml" % i for i in range(1, 7)]))}
    for i in range(1, 7):
        out[o + "/sm-a-products-%d.xml" % i] = (200, z.XML, z._urlset([]))
    out[o + "/sm-b.xml"] = (200, z.XML, z._index([o + "/sm-b-products-1.xml"]))
    out[o + "/sm-b-products-1.xml"] = (200, z.XML, z._urlset([o + R.page_path(i) for i in range(1, 31)]))
    out[o + R.page_prefix] = (200, z.HTML, R.page_nold)
    return out


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r04_m4_dropped_sitemap_closes_children(monkeypatch, tmp_path, R):
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], _r04_routes(R, "User-agent: *\nAllow: /\n"),
                         name="r04_t.json")
    assert len(rig.urls()) == 9, "%s run T: %d requests" % (R.p, len(rig.urls()))
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], _r04_routes(R, "User-agent: *\nDisallow: /sm-a.xml\n"),
                         name="r04_n.json")
    h = R.t._host(rep, R.host)
    want = [R.origin + "/robots.txt", R.origin + "/sm-b.xml"]
    assert rig.urls() == want, "%s run N: requests %s" % (R.p, R.t._paths(rig.urls()))
    assert h["reason"] == "no_product_urls", "%s run N: reason %s" % (R.p, h["reason"])


R05_BODIES = (("star_slash", "User-agent: *\nDisallow: /\n"),
              ("named_slash", "User-agent: QarenBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"),
              ("star_any_end", "User-agent: *\nDisallow: /*$\n"))


@pytest.mark.parametrize("body", [b for _, b in R05_BODIES], ids=[k for k, _ in R05_BODIES])
@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r05_m4_whole_site_disallow_ends_host(monkeypatch, tmp_path, caplog, R, body):
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], fresh(R, body), switch="apply", walker="apply")
    h = R.t._host(rep, R.host)
    assert h["reason"] == "robots_fresh_disallow", "%s: reason %s" % (R.p, h["reason"])
    assert rig.urls() == [R.origin + "/robots.txt"], "%s: requests %s" % (R.p, R.t._paths(rig.urls()))
    # LANE_WORD_1 F2: the whole-site end comes before any per-address judgement
    n = h["counts"].get(R.p + "_fresh_disallowed", 0)
    assert n == 0, "%s: %s_fresh_disallowed %s" % (R.p, R.p, n)
    _no_upsert(R, rig)
    lines = _walker_lines(caplog.records[start:], R.host)
    assert len(lines) == 1, "%s: %d walker host lines" % (R.p, len(lines))
    assert "reason=robots_fresh_disallow " in lines[0].getMessage(), "%s: the walker host line's reason" % R.p


R06_BODIES = (("rules_201", "User-agent: *\n" + "".join("Disallow: /x%d/\n" % i for i in range(1, 202))),
              ("over_512000", "# pad\n" * 90000 + "User-agent: *\nAllow: /\n"))


@pytest.mark.parametrize("body", [b for _, b in R06_BODIES], ids=[k for k, _ in R06_BODIES])
@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r06_m4_unreadable_fresh_body_ends_host(monkeypatch, tmp_path, R, body):
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], fresh(R, body))
    h = R.t._host(rep, R.host)
    assert h["reason"] == "robots_fresh_unreadable", "%s: reason %s" % (R.p, h["reason"])
    assert rig.urls() == [R.origin + "/robots.txt"], "%s: requests %s" % (R.p, R.t._paths(rig.urls()))


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r07_m4_fresh_refused_hop_never_requested(monkeypatch, tmp_path, R):
    o = R.origin
    rt = fresh(R, "User-agent: *\nDisallow: /private/\nAllow: /\n")
    rt[R.second] = (301, {"location": o + "/private/hop"}, "")
    rt[o + "/private/hop"] = (301, {"location": o + "/ok/end"}, "")
    rt[o + "/ok/end"] = (200, z.HTML, R.page_ok)
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], rt, switch="apply", walker="apply")
    h = R.t._host(rep, R.host)
    assert h["reason"] == "robots_fresh_hop", "%s: reason %s" % (R.p, h["reason"])
    assert o + "/private/hop" not in rig.urls(), "%s: the refused hop /private/hop was requested" % R.p
    assert rig.urls()[-1:] == [R.second], "%s: requests %s" % (R.p, R.t._paths(rig.urls()))
    _no_upsert(R, rig)


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r13_m4_every_declared_sitemap_dropped_ends_host(monkeypatch, tmp_path, caplog, R):
    o = R.origin
    rt_b = R.routes()
    rt_b[o + "/robots.txt"] = (200, z.TEXT, "User-agent: *\nDisallow: /sm-a.xml\nDisallow: /sm-b.xml\nSitemap: "
                               + o + "/sm-a.xml\nSitemap: " + o + "/sm-b.xml\n")
    cases = (("a", fresh(R, "User-agent: *\nDisallow: /\nAllow: /ads.txt\n"), 1), ("b", rt_b, 2))
    caplog.set_level(logging.INFO)
    for label, routes_, dropped in cases:
        start = len(caplog.records)
        rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], routes_, switch="apply", walker="apply",
                             name="r13_%s.json" % label)
        h = R.t._host(rep, R.host)
        assert h["reason"] == "robots_fresh_disallow", "%s (%s): reason %s" % (R.p, label, h["reason"])
        assert rig.urls() == [o + "/robots.txt"], "%s (%s): requests %s" % (R.p, label, R.t._paths(rig.urls()))
        n = h["counts"].get(R.p + "_fresh_disallowed")
        assert n == dropped, "%s (%s): %s_fresh_disallowed %s" % (R.p, label, R.p, n)
        _no_upsert(R, rig)
        lines = _walker_lines(caplog.records[start:], R.host)
        assert len(lines) == 1, "%s (%s): %d walker host lines" % (R.p, label, len(lines))
        assert "reason=robots_fresh_disallow " in lines[0].getMessage(), "%s (%s): the walker host line's reason" % (
            R.p, label)


# ---------------------------------------------------------------------------
# M4 CONTROL rows
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c01_m4_stored_refusal_stands(monkeypatch, tmp_path, R):
    o = R.origin
    row = R.row(robots=d09._robots(o, body="User-agent: *\nDisallow: " + _path(R.first) + "\n"))
    rig, rep = R.t._walk(monkeypatch, tmp_path, [row], R.routes(), name="c01_a.json")
    assert R.first not in rig.urls(), "%s (a): %s was requested against the stored rules" % (R.p, _path(R.first))
    row = R.row(robots=d09._robots(o, body="User-agent: *\nDisallow: /private/\n"))
    rt = R.routes()
    rt[R.second] = (301, {"location": o + "/private/x"}, "")
    rig, rep = R.t._walk(monkeypatch, tmp_path, [row], rt, name="c01_b.json")
    h = R.t._host(rep, R.host)
    assert h["reason"] == "robots", "%s (b): reason %s" % (R.p, h["reason"])
    assert o + "/private/x" not in rig.urls(), "%s (b): /private/x was requested" % R.p
    row = R.row(robots=d09._robots(o, body="User-agent: *\nDisallow: /\n"))
    rig, rep = R.t._walk(monkeypatch, tmp_path, [row], R.routes(), name="c01_c.json")
    h = R.t._host(rep, R.host)
    n = len(rig.fetches)
    assert n == 0, "%s (c): %d fetches" % (R.p, n)
    assert h["reason"] == "robots", "%s (c): reason %s" % (R.p, h["reason"])


C02_BODIES = (("empty_disallow", "User-agent: *\nDisallow:\n"),
              ("other_agent", "User-agent: OtherBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"),
              ("comment_delay", "# note\nUser-agent: *\nCrawl-delay: 1\nAllow: /\n"))


@pytest.mark.parametrize("body", [b for _, b in C02_BODIES], ids=[k for k, _ in C02_BODIES])
@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c02_m4_fresh_allow_all_is_todays_walk(monkeypatch, tmp_path, R, body):
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], fresh(R, body), name="c02_fresh.json")
    assert rig.urls() == R.expected, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))
    rig_t, rep_t = R.t._walk(monkeypatch, tmp_path, [R.row()], R.routes(), name="c02_today.json")
    same = R.t._host(rep, R.host) == R.t._host(rep_t, R.host)
    assert same, "%s: the host's report entry differs from the run with the fixture's robots file" % R.p


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c08_m4_home_page_only_is_not_whole_site(monkeypatch, tmp_path, R):
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], fresh(R, "User-agent: *\nDisallow: /$\n"))
    h = R.t._host(rep, R.host)
    assert rig.urls() == R.expected, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))
    assert h["reason"] == "ok", "%s: reason %s" % (R.p, h["reason"])


# ---------------------------------------------------------------------------
# c03: a structural row, RED at base (LANE_WORD_1 F1): each reader holds one
# fetcher.get call there and two with the build; the assertion is the SPEC's
# ---------------------------------------------------------------------------

def _docstring_ids(tree):
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                ids.add(id(first.value))
    return ids


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c03_m4_fetch_sites_and_one_robots_read(R):
    rel = R.module.replace(".", "/") + ".py"
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "get" and isinstance(n.func.value, ast.Name) and n.func.value.id == "fetcher"]
    keywords = [{k.arg for k in c.keywords} for c in calls]
    assert len(calls) == 2, "%s: %d fetcher.get calls" % (rel, len(calls))
    assert sorted("also" in k for k in keywords) == [False, True], "%s: the keyword also on the two calls" % rel
    assert not [k for k in keywords if "gate" in k], "%s: a fetcher.get call passes gate" % rel
    docs = _docstring_ids(tree)
    consts = [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    exact = [n.lineno for n in consts if n.value == "/robots.txt"]
    assert len(exact) == 1, "%s: %d constants equal /robots.txt" % (rel, len(exact))
    other = [n.lineno for n in consts if "robots.txt" in n.value and n.value != "/robots.txt" and id(n) not in docs]
    assert other == [], "%s: other robots.txt constants at lines %s" % (rel, other)


# ---------------------------------------------------------------------------
# M2 and M3
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r08_m2_child_marker_on_path_not_host(monkeypatch, tmp_path, R):
    host = R.moved_host
    origin = "https://" + host
    rt = moved(R, host)
    rt[origin + R.pages_child] = (200, z.XML, R.pages_body(origin))
    rig, rep = R.t._walk(monkeypatch, tmp_path, [row_at(R, host)], rt)
    want = [u.replace(R.host, host) for u in R.expected]
    assert rig.urls() == want, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c04_m2_path_named_child_still_chosen(monkeypatch, tmp_path, R):
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], R.routes())
    assert rig.urls() == R.expected, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))


#: c10 (FIX_ORDER_1 2.e): an index of the Salla reader naming its two children only in their
#: query (invented addresses); the children's keys come before the index's own key, because
#: the D09 rig answers an address by the first key it starts with
C10_PRODUCTS = s.ORIGIN + "/sitemap.xml?type=products"
C10_PAGES = s.ORIGIN + "/sitemap.xml?type=pages"


def _tail(url):
    """A fixture address without its invented origin (the path and the query), for messages."""
    return url.replace(s.ORIGIN, "") if isinstance(url, str) else "?"


def test_rdr_robots_c10_m2_query_named_child_still_chosen(monkeypatch, tmp_path):
    o = s.ORIGIN
    rt = {o + "/robots.txt": (200, s.TEXT, s.ROBOTS_BODY),
          C10_PRODUCTS: (200, s.XML, s._urlset(s.PRODUCT_LOCS)),
          C10_PAGES: (200, s.XML, s._urlset([o + "/en/field-notes"])),
          o + "/sitemap.xml": (200, s.XML, s._index([C10_PRODUCTS, C10_PAGES])),
          s.FERN_URL: (200, s.HTML, s.PAGE_FERN),
          s.PEBBLE_URL: (200, s.HTML, s.PAGE_PEBBLE)}
    rig, rep = s._walk(monkeypatch, tmp_path, [s.salla_row()], rt)
    h = s._salla_host(rep)
    assert C10_PAGES not in rig.urls(), "salla: the pages child %s was requested" % _tail(C10_PAGES)
    want = [o + "/robots.txt", o + "/sitemap.xml", C10_PRODUCTS, s.FERN_URL, s.PEBBLE_URL]
    assert rig.urls() == want, "salla: requests %s" % [_tail(u) for u in rig.urls()]
    assert h["reason"] == "ok", "salla: reason %s" % h["reason"]


def _urlset_image(locs, img):
    """A urlset whose first entry also holds an image entry (an invented name space)."""
    parts = []
    for i, url in enumerate(locs):
        extra = "<image:image><image:loc>%s</image:loc></image:image>" % img if i == 0 else ""
        parts.append("<url><loc>%s</loc>%s</url>" % (url, extra))
    return '<urlset xmlns:image="%s">' % NS_IMAGE + "".join(parts) + "</urlset>"


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r09_m3_image_entry_never_requested(monkeypatch, tmp_path, R):
    rt = R.routes()
    rt[R.child] = (200, z.XML, _urlset_image(R.t.PRODUCT_LOCS, R.img))
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], rt)
    assert R.img not in rig.urls(), "%s: the image entry %s was requested" % (R.p, _path(R.img))
    assert rig.urls() == R.expected, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r10_m3_file_entry_never_requested(monkeypatch, tmp_path, R):
    rt = R.routes()
    rt[R.child] = (200, z.XML, R.t._urlset(R.t.PRODUCT_LOCS + [R.file_url]))
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], rt)
    assert R.file_url not in rig.urls(), "%s: the file entry %s was requested" % (R.p, _path(R.file_url))
    assert rig.urls() == R.expected, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))
    got = R.t._reader().product_urls([R.loc_item(R.file_url)], R.row(), d09.NOW, R.host)
    assert R.file_url not in got, "%s: product_urls kept %s" % (R.p, _path(R.file_url))


def _ns(xml):
    """The same sitemap with a default XML name space (invented)."""
    for root in ("<sitemapindex>", "<urlset>"):
        xml = xml.replace(root, root[:-1] + ' xmlns="%s">' % NS_SITEMAP)
    return xml


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c05_m3_namespaced_entries_still_read(monkeypatch, tmp_path, R):
    rt = {key: (status, headers, _ns(body)) for key, (status, headers, body) in R.routes().items()}
    rig, rep = R.t._walk(monkeypatch, tmp_path, [R.row()], rt)
    assert rig.urls() == R.expected, "%s: requests %s" % (R.p, R.t._paths(rig.urls()))


# ---------------------------------------------------------------------------
# M6
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r11_m6_same_cut_and_count_bound(R):
    mod = R.t._reader()
    assert _need(mod, "MAX_LD_BLOCKS") == 32, "%s: MAX_LD_BLOCKS" % R.p
    pages = dict(CORNERS(R))
    forty = "".join(LD_OPEN + '{"@type": "Thing", "n": %d}</script>' % i for i in range(40))
    pages["forty"] = OG_HEAD + forty + OG_TAIL
    for key, page in pages.items():
        same = mod._ld_blocks(page) == OLD_LD.findall(page)[:32]
        assert same, "%s: page %s is cut differently than by the base pattern" % (R.p, key)
    crumb = LD_OPEN + '{"@type": "BreadcrumbList"}</script>'
    product = LD_OPEN + R.ld(R.node) + "</script>"
    over = mod.parse_product_page(OG_HEAD + crumb * 32 + product + OG_TAIL)
    assert over is None, "%s: a block after the 32nd was read" % R.p
    got = mod.parse_product_page(OG_HEAD + crumb * 31 + product + OG_TAIL)
    assert isinstance(got, dict) and got.get("name") == R.node["name"], "%s: the 32nd block was not read" % R.p


R12_PAGES = (("ld_openers", LD_OPEN * 3000), ("bare_openers", "<script " * 9400))


@pytest.mark.parametrize("page", [p for _, p in R12_PAGES], ids=[k for k, _ in R12_PAGES])
@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r12_m6_hostile_page_is_linear(R, page):
    mod = R.t._reader()
    started = time.perf_counter()
    got = mod.parse_product_page(page)
    elapsed = time.perf_counter() - started
    assert got is None, "%s: a product was parsed from a hostile page" % R.p
    assert elapsed < 0.5, "%s: parse_product_page took %.0f ms on %d characters" % (R.p, elapsed * 1000, len(page))


R14_PAGES = (("meta_openers", "<meta " * 30000), ("unclosed_quote", '<meta a="' + "x" * 24000 + ">"))


@pytest.mark.parametrize("page", [p for _, p in R14_PAGES], ids=[k for k, _ in R14_PAGES])
@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_r14_m6_hostile_price_tags_are_linear(R, page):
    mod = R.t._reader()
    started = time.perf_counter()
    got = mod.og_prices(page)
    elapsed = time.perf_counter() - started
    assert got == {}, "%s: price tags were read from a hostile page" % R.p
    assert elapsed < 0.5, "%s: og_prices took %.0f ms on %d characters" % (R.p, elapsed * 1000, len(page))


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c06_m6_corner_pages_read_as_today(R):
    mod = R.t._reader()
    want = {"name": R.node["name"], "brand": R.node["brand"]["name"], "price": R.node["offers"]["price"],
            "currency": R.node["offers"]["priceCurrency"]}
    for key, page in CORNERS(R).items():
        got = mod.parse_product_page(page)
        assert isinstance(got, dict), "%s: corner %s parsed no product" % (R.p, key)
        for field, value in want.items():
            assert got.get(field) == value, "%s: corner %s field %s" % (R.p, key, field)
        assert got.get("multi") is False, "%s: corner %s field multi" % (R.p, key)


@pytest.mark.parametrize("R", READERS, ids=IDS)
def test_rdr_robots_c09_m6_price_tags_read_as_today(R):
    mod = R.t._reader()
    for letter, (page, want) in OG_CORNERS(R).items():
        got = mod.og_prices(page)
        for key in sorted(set(got) | set(want)):
            same = got.get(key) == want.get(key)
            assert same, "%s: corner %s key %s" % (R.p, letter, key)


# ---------------------------------------------------------------------------
# the seam, and the polite fetcher (letter B)
# ---------------------------------------------------------------------------

def test_rdr_robots_c07_switches_unset_both_readers_untouched(monkeypatch, tmp_path):
    for name in (ZID.module, SALLA.module):
        monkeypatch.delitem(sys.modules, name, raising=False)
    common, fw = d09._mods()
    routes_b = dict(z.SHOP_ROUTES)
    routes_b.update(z.routes())
    routes_b.update(s.routes())
    rig_a = d09.Rig(monkeypatch, common, merchants=[d09._merchant(z.SHOP)], routes=dict(z.SHOP_ROUTES))
    rep_a = Path(tmp_path) / "c07_a.json"
    assert d09._run(fw, "true", monkeypatch, ["--report", str(rep_a)]) == 0, "run A: main did not return 0"
    rig_b = d09.Rig(monkeypatch, common, merchants=[d09._merchant(z.SHOP), z.zid_row(), s.salla_row()],
                    routes=routes_b)
    rep_b = Path(tmp_path) / "c07_b.json"
    assert d09._run(fw, "true", monkeypatch, ["--report", str(rep_b)]) == 0, "run B: main did not return 0"
    same = d09._report(rep_b) == d09._report(rep_a)
    assert same, "report B differs from report A (both switches unset)"
    hit = [u for u in rig_b.urls() if urlsplit(u).hostname in (z.HOST, s.HOST)]
    assert hit == [], "%d requests to a reader host" % len(hit)
    for name in (ZID.module, SALLA.module):
        assert name not in sys.modules, "%s was imported" % name


@pytest.mark.parametrize("part", ["core", "walker", "pdp_discovery", "brands_seed"])
def test_rdr_robots_k01_fetcher_unset_predicate_is_todays(monkeypatch, tmp_path, caplog, part):
    cls = importlib.import_module("scripts.kb_seed_common").PoliteFetcher
    if part == "core":
        _k01_core(monkeypatch, cls)
    elif part == "walker":
        _k01_walker(monkeypatch, tmp_path, cls)
    elif part == "pdp_discovery":
        _k01_pdp_discovery(monkeypatch, tmp_path, cls)
    else:
        _k01_brands_seed(monkeypatch, tmp_path, caplog, cls)


def test_rdr_robots_k02_fetcher_predicate_on_first_url_and_every_hop(monkeypatch):
    cls = importlib.import_module("scripts.kb_seed_common").PoliteFetcher
    has_also = "also" in inspect.signature(cls.get).parameters
    assert has_also, "PoliteFetcher.get has no keyword also (RDR-ROBOTS not built)"
    a, b, c = z.ORIGIN + "/k02/a", z.ORIGIN + "/k02/b", z.ORIGIN + "/k02/c"

    def boom(url):
        raise RuntimeError("invented predicate failure")

    def run(routes, also):
        rig, fetcher = pf_rig(monkeypatch, cls, routes)
        return rig, asyncio.run(fetcher.get(a, z.zid_row(), d09.NOW, also=also))

    # (a) the predicate refuses the first URL; (d) the predicate raises
    for label, also in (("a", lambda u: False), ("d", boom)):
        rig, res = run({a: (200, z.HTML, "k02")}, also)
        assert res.gate == "robots", "(%s) field gate %s" % (label, res.gate)
        n = len(rig.fetches)
        assert n == 0, "(%s) %d fetches" % (label, n)
    # (b) A answers 301 to B, the predicate refuses B
    rig, res = run({a: (301, {"location": b}, ""), b: (200, z.HTML, "k02")}, lambda u: u != b)
    assert res.refused == "robots", "(b) field refused %s" % res.refused
    assert res.url == b, "(b) field url %s" % _path(res.url)
    assert rig.urls() == [a], "(b) requests %s" % [_path(u) for u in rig.urls()]
    # (c) A -> 301 B -> 301 C, the predicate refuses C only
    rig, res = run({a: (301, {"location": b}, ""), b: (301, {"location": c}, ""), c: (200, z.HTML, "k02")},
                   lambda u: u != c)
    assert rig.urls() == [a, b], "(c) requests %s" % [_path(u) for u in rig.urls()]
    assert res.refused == "robots", "(c) field refused %s" % res.refused
    assert res.url == c, "(c) field url %s" % _path(res.url)
