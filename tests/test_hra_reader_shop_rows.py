"""HR-a READER-SHOP-ROWS: the frozen RED file (17 RED rows, 10 PIN rows).

Contract (unit spec, sections 2 and 6). The three literal Shopify rows of the
Bahrain tier that carry fragrances get their reader fields (mechanism
"shopify", currency "BHD") and the seed gives exactly those rows the country
"BH". Behind ENABLE_FEED_WALKER_SHOPIFY_STRICT (default off, read once per
Shopify host walk) the feed walker:
  * needs an ISO-2 row country (else ``country_unknown``, no request);
  * reads the shop's /meta.json ONCE before page 1 and makes no per-handle
    probe; an unreadable answer ends the host ``meta_unreadable``, a currency
    or a country other than the row's ends it ``currency_disagrees`` /
    ``country_disagrees``, a refusal ends it with the walker's own reason;
  * takes each variant's size from its own text (the product title only for a
    one-variant product) and refuses every variant whose size is shared with
    another variant of the same product (counts ``size_collision`` and
    ``size_collision_variants``);
  * waits at least FEED_WALKER_SHOPIFY_DELAY_SECONDS (default 10, clamped
    2..60) before each Shopify request (a larger stored crawl delay wins);
  * logs one INFO line per Shopify host (constant format; the host, constant
    words and integers only).
Switch off = today's walk, request for request and row for row (P1).

Rules of this file. R rows fail at base on an AssertionError only: the one new
reader name is read through ``d09._attr`` and every other change is observed
through the walker's ``main``, the seed builders or the registry readers. P
rows are green at base. The base digests of P1, P2, P3, P4 and P9 were recorded
at base by the RED probe, which calls the helpers of this file. Hermetic: the
D09 rig (fetch, SSRF validator, sleep and clock recorders, the in-memory
client), synthetic ``*.example.com`` hosts and synthetic meta bodies for every
walker row; the three real rows are chosen by their predicate, never by name.
Every ENABLE_* variable and every knob a row reads is removed first, so no
local environment file can move a digest.
"""
import ast
import copy
import dataclasses
import hashlib
import importlib
import json
import logging
import os
import re
from decimal import Decimal
from pathlib import Path

import pytest

from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
STRICT = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
KNOB = "FEED_WALKER_SHOPIFY_DELAY_SECONDS"
G2_LOGGERS = d09.G2_LOGGERS
OFF_SPELLINGS = [None, "", "false", "0", "no", " OFF ", "garbage"]
KNOBS = (
    "FEED_WALKER_MAX_PAGES", "FEED_WALKER_CURRENCY_PROBES", KNOB, "BH_GCC_FANOUT_K", "SCRAPEDO_SUPER",
    "MERCHANT_REGISTRY_MEMO_SECONDS", "MERCHANT_REGISTRY_READ_TIMEOUT_SECONDS",
    "MERCHANT_REGISTRY_MAX_STALE_SECONDS", "ROBOTS_CRON_MAX_HOSTS", "ROBOTS_CHALLENGE_PARK_DAYS",
    "ROBOTS_DUE_SLACK_SECONDS",
)
#: (ENABLE_DATA_GUARDS_V2, ENABLE_LONGEST_HOST_MATCH)
STATES = (("off", "off"), ("off", "on"), ("on", "off"), ("on", "on"))
SHOP_A = "shop-a.example.com"
SHOP_B = "shop-b.example.com"
SHOP_C = "shop-c.example.com"
SHOP_D = "shop-d.example.com"
SHOP_E = "shop-e.example.com"
WOO_A = "woo-a.example.com"
WOO_B = "woo-b.example.com"
JSON_HEADERS = {"content-type": "application/json"}
WALL_PAGE = ("<html><head><title>Just a moment...</title></head>"
             "<body>Verify you are human</body></html>")

#: sha256 digests recorded at base by the RED probe over the helpers below (``_digest``).
BASE_DIGEST_P1 = "2b547008b97e2dc698c7484b9bf7726b6d5e3429467d228b5bb295438ae28a5a"
#: D03c: two values of P2 are taken again: a selection holds no row on a banned host.
#: P2_NO_LIST is their value at base; test_hra_p02b names the whole difference.
P2_NO_LIST = "be83e0948867ee5f2cf0e89f72dbee86f64850d9ae512e229fe783017c0da17e"
BASE_DIGEST_P2 = {
    ("off", "off"): "025e2a0daef9320e5cea9bfdebeef8d9d4df186a594dfa595e11d0b9276d1159",
    ("off", "on"): "025e2a0daef9320e5cea9bfdebeef8d9d4df186a594dfa595e11d0b9276d1159",
    ("on", "off"): "aca1ad7e0a1ca55444e34de5f1bbc144f51fcb55c62a9e24b10f3f9cdf9e5893",
    ("on", "on"): "aca1ad7e0a1ca55444e34de5f1bbc144f51fcb55c62a9e24b10f3f9cdf9e5893",
}
BASE_DIGEST_P3 = "f10aaa004de677dcc47a09a93ee6a9740c22fc710869a2e075d1942aad173a68"
BASE_DIGEST_P4 = "e04c8fb25a05c41a948e55b6bf31d0a3ba4afe7051792d0ae970e685d603e98d"
BASE_DIGEST_P9 = {
    ("off", "off"): "b8537d1cf237cba54db2361790813470dba69852d99ed270df5d42a6a4b334f8",
    ("off", "on"): "f1a333266040f3ab49600a7c49b6afc28e97305683e73e152e68ebe77a1d2a5d",
    ("on", "off"): "44d8b8b9eab8711b51af218f0fe1267cc9ee4f9b3b16c6d11f0c75ac338082ee",
    ("on", "on"): "19c171ed6120551de04ad1dbf9fa2927214b5c2e6045d8afcbdd9d13cf2f19b6",
}


# ---------------------------------------------------------------------------
# environment, digests, registry
# ---------------------------------------------------------------------------

def _clean_env(monkeypatch):
    """Every ENABLE_* variable and every knob a row can read is removed, then the
    rig's synthetic database names are set (the D09 belt)."""
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    for name in sorted(os.environ):
        if name.startswith("ENABLE_") or name in KNOBS:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://" + "hra-rows-test" + ".invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "svc" + "-" + "h" * 10)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    _clean_env(monkeypatch)
    yield


def _digest(obj):
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _registry(monkeypatch, catalog):
    """SOURCE_REGISTRY as production assembles it (the literals, plus the catalog
    rows when ``catalog``), with the router's memos cleared."""
    import app.services.source_router as sr
    from app.services import structured_comparison_service as scs

    if catalog:
        monkeypatch.setenv("ENABLE_BH_GCC_CATALOG_SOURCES", "true")
        reg = list(sr._LITERAL_ROWS) + sr._load_catalog_rows()
    else:
        monkeypatch.delenv("ENABLE_BH_GCC_CATALOG_SOURCES", raising=False)
        reg = list(sr._LITERAL_ROWS)
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", reg)
    monkeypatch.setattr(sr, "_ROUTABLE_MEMO", None)
    monkeypatch.setattr(sr, "_LOOKUP_MEMO", None)
    monkeypatch.setattr(scs, "_BH_LOCALE_KNOWN_DOMAINS", None)
    return reg


def _set_state(monkeypatch, d03, lhm):
    d09._set(monkeypatch, "ENABLE_DATA_GUARDS_V2", "true" if d03 == "on" else None)
    d09._set(monkeypatch, "ENABLE_LONGEST_HOST_MATCH", "true" if lhm == "on" else None)


# ---------------------------------------------------------------------------
# the three rows (by predicate) and the seed
# ---------------------------------------------------------------------------

def _is_target(src):
    """The predicate of the three rows: a literal Shopify row of the Bahrain tier
    that carries fragrances."""
    return bool(src.is_shopify) and src.tier == "bahrain" and "fragrances" in tuple(src.categories)


def _targets():
    import app.services.source_router as sr

    rows = [s for s in sr._LITERAL_ROWS if _is_target(s)]
    assert len(rows) == 3, "the predicate must select exactly three literal rows (got %d)" % len(rows)
    return rows


def _target_hosts():
    from app.services import deny_hosts

    return [deny_hosts.normalize_host(s.domain) for s in _targets()]


def _json_rows():
    return json.loads((ROOT / "data" / "bh_gcc_sources.json").read_text(encoding="utf-8"))


def _seed(literals=None):
    import app.services.source_router as sr
    from app.services import merchant_registry as mr

    lits = list(sr._LITERAL_ROWS) if literals is None else literals
    return mr.build_seed_rows(lits, _json_rows(), d09.NOW)


def _base_shaped_literals():
    """The literal rows as they stood before this unit: the three without their
    two reader fields."""
    import app.services.source_router as sr

    return [dataclasses.replace(s, mechanism="", currency="") if _is_target(s) else s for s in sr._LITERAL_ROWS]


def _by_host(rows):
    return {r["host"]: r for r in rows}


def _production_write(row):
    """A stored row after the production row write of the unit (country, currency
    hint, the entry's mechanism and currency; platform only where it was NULL)."""
    r = copy.deepcopy(row)
    r["country"] = "BH"
    r["currency_hint"] = "BHD"
    r["registry"][0]["mechanism"] = "shopify"
    r["registry"][0]["currency"] = "BHD"
    if r.get("platform") is None:
        r["platform"], r["platform_confidence"] = "shopify", "mechanism"
    return r


# ---------------------------------------------------------------------------
# the walker rig (D09) and synthetic shop answers
# ---------------------------------------------------------------------------

def _meta(currency="BHD", country="BH"):
    return 200, dict(JSON_HEADERS), json.dumps({"currency": currency, "country": country})


def _probe_answer(code):
    return 200, {}, json.dumps({"product": {"variants": [{"price_currency": code}]}})


def _product(i, size_text, variants):
    """The D09 fixture product ``i`` with ``size_text`` in its title and the given
    (variant title, price) list."""
    p = d09._shop_product(i)
    p["title"] = p["title"].replace("100ml", size_text)
    p["variants"] = [
        {"available": True, "barcode": "", "compare_at_price": None, "id": 1000 * (i + 1) + n,
         "price": price, "sku": "HRA-%d-%d" % (i, n), "title": title}
        for n, (title, price) in enumerate(variants)
    ]
    return p


def _woo(host):
    return d09._woo_product(permalink="https://" + host + "/product/amber-veil/")


def _walk(monkeypatch, tmp_path, merchants, routes, mode="apply", strict="true", name="r.json"):
    """One full walker run (``main``) over the rig: (rig, report)."""
    common, fw = d09._mods()
    d09._set(monkeypatch, STRICT, strict)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    rep = Path(tmp_path) / name
    assert d09._run(fw, mode, monkeypatch, ["--report", str(rep)]) == 0
    assert rep.is_file(), "the walker wrote no report"
    return rig, d09._report(rep)


def _host(report, host):
    hits = [h for h in report["hosts"] if h["host"] == host]
    assert len(hits) == 1, "a host was not walked exactly once (%d)" % len(hits)
    return hits[0]


def _kb_writes(rig):
    return [(q.table, q.kind()) for q in rig.client.executed if q.table != "kb_merchants"]


def _db_calls(rig):
    return [[q.table, [[n, list(a), k] for n, a, k in q.ops]] for q in rig.client.executed]


def _pid(product):
    from app.services import kb_service as kb

    return kb.kb_product_id(product["vendor"], product["title"])


def _offers_of(rig, product):
    tail = "/" + product["handle"]
    return [o for o in rig.client.rows("kb_offers") if o["canonical_url"].endswith(tail)]


def _variants_of(rig, product):
    pid = _pid(product)
    return [v for v in rig.client.rows("kb_variants") if v["product_id"] == pid]


def _size_prices(offers):
    return {o["size_ml"]: Decimal(o["amount"]) for o in offers}


def _one_shop(host=SHOP_A, products=None, meta=None, extra=None):
    o = "https://" + host
    routes = {o + "/meta.json": meta or _meta(),
              o + "/products.json": d09._shop_page(products if products is not None else [d09._shop_product(0)])}
    routes.update(extra or {})
    return routes


def _logger_calls():
    """Every ``logger.<level>(...)`` call of the walker module: (format node, call node)."""
    tree = ast.parse((ROOT / "scripts" / "cron_feed_walker.py").read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger" and node.args):
            out.append((node.args[0], node))
    return out


# ---------------------------------------------------------------------------
# PIN helpers shared with the RED probe (the digests are computed only here)
# ---------------------------------------------------------------------------

def _p1_world():
    """Five Shopify hosts and one Woo host that exercise every rule the switch
    changes: multi-size, colliding, size-less and one-variant products, a host
    without a country, a disagreeing handle probe, a throttled host, a host
    without a ToS verdict; every Shopify host answers /meta.json."""
    a, b, c, d, e = ("https://" + h for h in (SHOP_A, SHOP_B, SHOP_C, SHOP_D, SHOP_E))
    products = [
        _product(0, "30ml", [("30ml", "10.000"), ("50ml", "20.000"), ("100ml", "30.000")]),
        _product(1, "100ml", [("100ml", "45.000"), ("100 ml Tester", "30.000")]),
        _product(2, "100ml", [("Tester", "30.000"), ("50ml", "25.000")]),
        _product(3, "100ml", [("Classic", "41.000"), ("Limited", "42.000")]),
        _product(4, "100ml", [("Default Title", "45.000")]),
    ]
    merchants = [
        d09._merchant(SHOP_A, rank=1),
        d09._merchant(SHOP_B, rank=2, country=None),
        d09._merchant(SHOP_C, rank=3, robots=d09._robots(c, crawl_delay=3)),
        d09._merchant(SHOP_D, rank=4),
        d09._merchant(SHOP_E, rank=5, tos=None),
        d09._merchant(WOO_A, mechanism="woo_store_json", rank=6),
    ]
    single = {n: d09._shop_page([_product(n, "100ml", [("100ml", "45.000")])]) for n in (5, 6, 7)}
    routes = {
        a + "/meta.json": _meta(), a + "/products.json": d09._shop_page(products),
        a + "/products/": _probe_answer("BHD"),
        b + "/meta.json": _meta(), b + "/products.json": single[5],
        c + "/meta.json": _meta(), c + "/products.json": single[6], c + "/products/": _probe_answer("AED"),
        d + "/meta.json": _meta(), d + "/products.json": (429, {}, ""),
        e + "/meta.json": _meta(), e + "/products.json": single[7],
        "https://" + WOO_A + "/wp-json": d09._woo_page([_woo(WOO_A)]),
    }
    return merchants, routes


def _p1_snapshot(monkeypatch, tmp_path, caplog, value):
    """The switch at ``value``: a dry run and an apply run of the P1 world (knob 5,
    two handle probes), recorded whole: requests, waits, client calls, report and
    the job's log records but one: the refused shop's own line (RDR-REFUSAL-NOTE),
    which is counted and left out, so that the digests stay those of base."""
    tmp_path = Path(tmp_path)
    tmp_path.mkdir(parents=True, exist_ok=True)
    caplog.set_level(logging.INFO)
    monkeypatch.setenv(KNOB, "5")
    monkeypatch.setenv("FEED_WALKER_CURRENCY_PROBES", "2")
    out = {}
    for mode in ("true", "apply"):
        merchants, routes = _p1_world()
        start = len(caplog.records)
        rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, mode=mode, strict=value,
                         name="p1_%s.json" % mode)
        logs = [[r.name, r.levelno, r.getMessage()] for r in caplog.records[start:] if r.name in G2_LOGGERS]
        others = [rec for rec in logs if " refusal host=" not in rec[2]]
        assert len(logs) - len(others) == 1, "p1: %d lines of a refusal, want 1" % (len(logs) - len(others))
        # copies taken now: a later rig chains through this rig's PoliteFetcher seam
        out[mode] = {
            "fetches": [dict(f) for f in rig.fetches], "sleeps": list(rig.sleeps), "events": list(rig.events),
            "pf": [dict(k) for k in rig.pf_kwargs], "db": _db_calls(rig), "report": rep,
            "logs": others,
        }
    return out


def _p2_digests(monkeypatch):
    """The S81-15 consumer snapshot over the catalog-on registry, one digest per state."""
    s15 = importlib.import_module("tests.test_s81_s15_registry_robots")
    out = {}
    for d03, lhm in STATES:
        _registry(monkeypatch, True)
        _set_state(monkeypatch, d03, lhm)
        out[(d03, lhm)] = _digest(s15._consumer_snapshot())
    return out


def _strip(row):
    """A target seed row without the fields the unit sets."""
    r = copy.deepcopy(row)
    for col in ("country", "currency_hint", "platform", "platform_confidence"):
        r[col] = None
    for entry in r["registry"]:
        entry["mechanism"], entry["currency"] = "", ""
    return r


def _p3_snapshot():
    rows = _seed()
    targets = set(_target_hosts())
    return {"count": len(rows),
            "others": [r for r in rows if r["host"] not in targets],
            "targets_stripped": [_strip(r) for r in rows if r["host"] in targets]}


def _p4_snapshot():
    from app.services import merchant_registry as mr

    rows = _seed()
    hosts = list(mr.RESIDENTIAL_READ_HOSTS)
    return {"hosts": hosts,
            "records": {r["host"]: r["robots"] for r in rows if r["host"] in hosts},
            "others_with_record": sorted(r["host"] for r in rows if r["host"] not in hosts and r.get("robots"))}


def _p9_digests(monkeypatch):
    """The two live readers of the registry currency over every other registry
    domain (catalog on), one digest per state."""
    from app.services import magento_graphql_service as mg
    from app.services import shopify_pdp_service as sps

    targets = set(_target_hosts())
    out = {}
    for d03, lhm in STATES:
        reg = _registry(monkeypatch, True)
        _set_state(monkeypatch, d03, lhm)
        table = {}
        for src in reg:
            dom = (src.domain or "").lower()
            if dom in targets:
                continue
            apex = dom[4:] if dom.startswith("www.") else dom
            table[dom] = [sps._registry_currency_for_host(dom), mg._expected_currency_for(apex)]
        out[(d03, lhm)] = _digest(table)
    return out


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------

def test_hra_r01_rows_reach_feed_entry():
    common, fw = d09._mods()
    feed_entry = d09._attr(fw, "_feed_entry")
    for n, src in enumerate(_targets()):
        assert (src.mechanism, src.currency) == ("shopify", "BHD"), "target %d lacks its reader fields" % n
    rows = _by_host(_seed())
    for n, host in enumerate(_target_hosts()):
        assert host in rows, "target %d has no seed row" % n
        row = rows[host]
        entry = feed_entry(row)
        assert entry is not None, "target %d: the seed row has no feed entry" % n
        assert entry == row["registry"][0] and len(row["registry"]) == 1
        assert (entry["origin"], entry["mechanism"], entry["currency"]) == ("literal", "shopify", "BHD")


def test_hra_r02_seed_country_currency_platform():
    rows = _by_host(_seed())
    for n, host in enumerate(_target_hosts()):
        r = rows[host]
        assert (r["country"], r["currency_hint"]) == ("BH", "BHD"), "target %d" % n
        assert (r["platform"], r["platform_confidence"]) == ("shopify", "mechanism"), "target %d" % n
        assert len(r["registry"]) == 1
        e = r["registry"][0]
        assert (e["origin"], e["mechanism"], e["currency"], e["tier"]) == ("literal", "shopify", "BHD", "bahrain")


def test_hra_r03_reseed_keeps_the_write():
    from app.services import merchant_registry as mr

    hosts = _target_hosts()
    before = _by_host(_seed(_base_shaped_literals()))
    stored = {h: _production_write(before[h]) for h in hosts}
    _inserts, updates = mr.plan_seed(_seed(), stored)
    payloads = dict(updates)
    for n, host in enumerate(hosts):
        assert host in payloads, "target %d: no update planned" % n
        payload = payloads[host]
        for col in mr.SEED_OWNED_COLUMNS:
            if col == "updated_at":
                continue
            assert payload[col] == stored[host][col], "target %d: a re-seed rewrites %s" % (n, col)
        assert payload["country"] == "BH"
        assert "platform" not in payload and "platform_confidence" not in payload


def test_hra_r04_walk_selects_the_three(monkeypatch, tmp_path):
    common, fw = d09._mods()
    rows = d09._seed_rows()
    hosts = _target_hosts()
    picked = d09._attr(fw, "select_hosts")(rows)
    order = [r["host"] for r, _ in picked]
    assert set(hosts) <= set(order), "the three rows are not selected by the walker"
    tiers = [0 if e.get("tier") == "bahrain" else 1 for _, e in picked]
    assert tiers == sorted(tiers)
    mine = [(e.get("priority_rank") if isinstance(e.get("priority_rank"), int) else 100, r["host"], e)
            for r, e in picked if r["host"] in hosts]
    assert [(k, h) for k, h, _ in mine] == sorted((k, h) for k, h, _ in mine)
    for _, _, e in mine:
        assert (e.get("tier"), e.get("mechanism"), e.get("origin")) == ("bahrain", "shopify", "literal")
    first = _by_host(rows)[mine[0][1]]
    origin = first["robots"]["origin"]
    routes = {origin + "/meta.json": _meta(), origin + "/products.json": d09._shop_page([d09._shop_product(0)])}
    rig, rep = _walk(monkeypatch, tmp_path, [first], routes, mode="apply")
    assert _host(rep, first["host"])["reason"] == "ok"
    assert rig.urls()[0] == origin + "/meta.json"
    offers = rig.client.rows("kb_offers")
    assert offers
    assert {(o["market"], o["observed_currency"], o["evidence_rung"]) for o in offers} == {
        ("BH", "BHD", "expected_missing")}


def test_hra_r05_registry_currency_fallback(monkeypatch):
    from app.services import shopify_pdp_service as sps

    reader = d09._attr(sps, "_registry_currency_for_host")
    hosts = _target_hosts()
    for catalog in (False, True):
        _registry(monkeypatch, catalog)
        for lhm in (None, "true"):
            d09._set(monkeypatch, "ENABLE_LONGEST_HOST_MATCH", lhm)
            got = [reader(h) for h in hosts]
            assert got == ["BHD"] * 3, "catalog=%s longest=%s: %r" % (catalog, lhm, got)


STRICT_ON = ("true", "1", "yes", "on", " TRUE ", "On", " yes ", "1 ")
STRICT_OFF = (None, "", "false", "0", "no", "off", " OFF ", "garbage", "apply", "dry")


def test_hra_r06_strict_reader_idiom(monkeypatch):
    common, fw = d09._mods()
    reader = d09._attr(fw, "shopify_strict_enabled")
    for value, want in [(v, True) for v in STRICT_ON] + [(v, False) for v in STRICT_OFF]:
        d09._set(monkeypatch, STRICT, value)
        assert reader() is want, "switch value %r" % (value,)
        monkeypatch.setenv(STRICT, "false" if want else "true")
        assert reader() is (not want), "the switch is not read per call (after %r)" % (value,)


def test_hra_r07_meta_first_no_handle_probe(monkeypatch, tmp_path):
    from app.services import robots_registry as rr

    o = "https://" + SHOP_A
    page1 = [d09._shop_product(i) for i in range(250)]
    page2 = [d09._shop_product(250)]

    def pages(url):
        return d09._shop_page(page1 if url.endswith("page=1") else page2)
    routes = {o + "/meta.json": _meta(), o + "/products.json": pages, o + "/products/": _probe_answer("BHD")}
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], routes, mode="true")
    urls = rig.urls()
    assert urls and urls[0] == o + "/meta.json", "the first request of a strict Shopify host is not /meta.json"
    assert urls[1:] == ["%s/products.json?limit=250&page=%d" % (o, n) for n in (1, 2)]
    assert not [u for u in urls if "/products/" in u], "a per-handle probe was made"
    h = _host(rep, SHOP_A)
    assert h["reason"] == "ok" and h["pages"] == 2
    assert len(urls) == 1 + h["pages"]
    assert all(f["headers"] == rr._REQUEST_HEADERS and f["allow_redirects"] is False for f in rig.fetches)
    assert rig.validates == urls


def test_hra_r08_meta_currency_disagrees(monkeypatch, tmp_path):
    o = "https://" + SHOP_A
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(meta=_meta(currency="AED")))
    assert _host(rep, SHOP_A)["reason"] == "currency_disagrees"
    assert rig.urls() == [o + "/meta.json"]
    assert _kb_writes(rig) == []


def test_hra_r09_meta_country_disagrees(monkeypatch, tmp_path):
    o = "https://" + SHOP_A
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(meta=_meta(country="AE")))
    h = _host(rep, SHOP_A)
    assert h["reason"] == "ok" and h["counts"].get("country_disagrees") == 1
    assert rig.urls() == [o + "/meta.json", o + "/products.json?limit=250&page=1"]
    assert {x["market"] for x in rig.client.rows("kb_offers")} == {"BH"}
    # the answer is compared after strip + upper: a padded lower-case answer agrees
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(meta=_meta("bhd", " bh ")),
                     name="r09b.json")
    assert _host(rep, SHOP_A)["reason"] == "ok" and "country_disagrees" not in _host(rep, SHOP_A)["counts"]
    assert rig.urls()[0] == o + "/meta.json" and rig.client.rows("kb_offers")


R10_CASES = (
    ("404", (404, {}, ""), "bad_feed"),
    ("not json", (200, dict(JSON_HEADERS), "not json"), "meta_unreadable"),
    ("a list", (200, dict(JSON_HEADERS), json.dumps([{"currency": "BHD", "country": "BH"}])), "meta_unreadable"),
    ("no currency", (200, dict(JSON_HEADERS), json.dumps({"country": "BH"})), "meta_unreadable"),
    ("a country name", (200, dict(JSON_HEADERS), json.dumps({"currency": "BHD", "country": "Bahrain"})),
     "meta_unreadable"),
)


def test_hra_r10_meta_unreadable(monkeypatch, tmp_path):
    o = "https://" + SHOP_A
    for n, (case, answer, reason) in enumerate(R10_CASES):
        rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(meta=answer),
                         name="r10_%d.json" % n)
        assert _host(rep, SHOP_A)["reason"] == reason, case
        assert rig.urls() == [o + "/meta.json"], case
        assert _kb_writes(rig) == [], case


R11_CASES = (
    ("429", (429, {}, ""), None, "throttled", 1),
    ("503", (503, {}, ""), None, "throttled", 1),
    ("challenge header", (200, {"cf-mitigated": "challenge", "content-type": "text/html"}, "<html>wait</html>"),
     None, "challenge", 1),
    ("walled page", (200, {"content-type": "text/html"}, WALL_PAGE), None, "challenge", 1),
    ("robots", _meta(), "User-agent: *\nDisallow: /meta.json\n", "robots", 0),
)


def test_hra_r11_meta_refusals_end_host(monkeypatch, tmp_path):
    o = "https://" + SHOP_A
    for n, (case, answer, robots_body, reason, requests) in enumerate(R11_CASES):
        robots = d09._robots(o, robots_body) if robots_body else None
        rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A, robots=robots)], _one_shop(meta=answer),
                         name="r11_%d.json" % n)
        assert _host(rep, SHOP_A)["reason"] == reason, case
        assert rig.urls() == [o + "/meta.json"] * requests, case
        assert _kb_writes(rig) == [], case


def test_hra_r12_country_unknown(monkeypatch, tmp_path):
    for n, country in enumerate((None, "BHR")):
        rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A, country=country)], _one_shop(),
                         name="r12_%d.json" % n)
        assert _host(rep, SHOP_A)["reason"] == "country_unknown", "country %r" % (country,)
        assert rig.fetches == [], "country %r" % (country,)
        assert _kb_writes(rig) == []
    # the base host gates stay first: a row without a ToS verdict still ends at tos
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A, country=None, tos=None)], _one_shop(),
                     name="r12_tos.json")
    assert _host(rep, SHOP_A)["reason"] == "tos" and rig.fetches == []


def test_hra_r13_size_from_variant_text(monkeypatch, tmp_path):
    p = _product(0, "30ml", [("30ml", "10.000"), ("50ml", "20.000"), ("100ml", "30.000")])
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(products=[p]))
    assert _host(rep, SHOP_A)["reason"] == "ok"
    assert sorted(v["size_ml"] for v in _variants_of(rig, p)) == [30, 50, 100]
    offers = _offers_of(rig, p)
    assert len(offers) == 3
    assert _size_prices(offers) == {30: Decimal("10"), 50: Decimal("20"), 100: Decimal("30")}


def test_hra_r14_title_only_for_one_variant(monkeypatch, tmp_path):
    p = _product(0, "100ml", [("Tester", "30.000"), ("50ml", "25.000")])
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(products=[p]))
    assert _host(rep, SHOP_A)["reason"] == "ok"
    assert {v["size_ml"] for v in _variants_of(rig, p)} == {None, 50}
    offers = _offers_of(rig, p)
    assert len(offers) == 2
    assert _size_prices(offers) == {None: Decimal("30"), 50: Decimal("25")}


R15_CASES = (
    ("one size twice", [("100ml", "45.000"), ("100 ml Tester", "30.000")]),
    ("no size twice", [("Classic", "45.000"), ("Limited", "30.000")]),
)


def test_hra_r15_two_variants_one_size_refused(monkeypatch, tmp_path):
    for n, (case, variants) in enumerate(R15_CASES):
        bad = _product(1, "100ml", variants)
        clean = _product(2, "100ml", [("100ml", "50.000")])
        rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(products=[bad, clean]),
                         name="r15_%d.json" % n)
        h = _host(rep, SHOP_A)
        assert h["reason"] == "ok", case
        assert h["counts"].get("size_collision") == 1, case
        assert h["counts"].get("size_collision_variants") == 2, case
        assert _offers_of(rig, bad) == [] and _variants_of(rig, bad) == [], case
        assert _pid(bad) in {r["id"] for r in rig.client.rows("kb_products")}, case
        assert _size_prices(_offers_of(rig, clean)) == {100: Decimal("50")}, case
        assert len(_offers_of(rig, clean)) == 1, case


def test_hra_r16_per_host_strict_line(monkeypatch, tmp_path, caplog):
    common, fw = d09._mods()
    prefix = d09._attr(fw, "PREFIX")
    word = "Qorv" + "hane"
    price = "66.6" + "61"
    bad = _product(1, "100ml", [("100ml", "45.000"), ("100 ml Tester", "30.000")])
    clean = _product(2, "100ml", [("100ml", price)])
    clean["title"] = clean["title"].replace("Night Oud", "Night Oud " + word)
    a, b = "https://" + SHOP_A, "https://" + SHOP_B
    merchants = [d09._merchant(SHOP_A, rank=1), d09._merchant(SHOP_B, rank=2),
                 d09._merchant(WOO_A, mechanism="woo_store_json", rank=3)]
    routes = {a + "/meta.json": _meta(), a + "/products.json": d09._shop_page([bad, clean]),
              b + "/meta.json": _meta(country="AE"), b + "/products.json": d09._shop_page([d09._shop_product(3)]),
              "https://" + WOO_A + "/wp-json": d09._woo_page([_woo(WOO_A)])}
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, mode="true", name="r16_on.json")
    recs = [r for r in caplog.records[start:] if r.name in G2_LOGGERS]
    strict = [r for r in recs if "size_collision" in r.getMessage()]
    for host in (SHOP_A, SHOP_B):
        mine = [r for r in strict if re.search(r"\bhost=%s(\s|$)" % re.escape(host), r.getMessage())]
        assert len(mine) == 1, "one strict line per Shopify host (got %d)" % len(mine)
    assert len(strict) == 2 and not [r for r in strict if WOO_A in r.getMessage()]
    formats = {r.msg for r in strict}
    assert len(formats) == 1, "the strict line has no constant format"
    fmt = formats.pop()
    assert isinstance(fmt, str) and SHOP_A not in fmt and SHOP_B not in fmt
    for r in strict:
        assert r.levelno == logging.INFO
        assert isinstance(r.args, tuple) and r.args
        for arg in r.args:
            word_like = isinstance(arg, str) and re.fullmatch(r"[a-z][a-z_]{0,31}", arg) is not None
            ok = (isinstance(arg, int) and not isinstance(arg, bool)) or word_like or arg in (prefix, SHOP_A, SHOP_B)
            assert ok, "the strict line carries a value that is not the host, a constant word or an int"
    line_a = [r.getMessage() for r in strict if ("host=" + SHOP_A) in r.getMessage()][0]
    line_b = [r.getMessage() for r in strict if ("host=" + SHOP_B) in r.getMessage()][0]
    assert "meta=ok" in line_a and "size_collision=1" in line_a and "size_collision_variants=2" in line_a
    assert "meta=country_disagrees" in line_b
    for r in recs:
        msg = r.getMessage()
        assert word not in msg and price not in msg, "a title word or a price reached the log"
    counts = _host(rep, SHOP_A)["counts"]
    assert counts.get("size_collision") == 1 and counts.get("size_collision_variants") == 2
    assert _host(rep, SHOP_B)["reason"] == "ok" and _host(rep, SHOP_B)["counts"].get("country_disagrees") == 1
    calls = _logger_calls()
    assert all(isinstance(f, ast.Constant) and isinstance(f.value, str) for f, _ in calls)
    lines = [c for f, c in calls if "size_collision" in f.value]
    assert lines, "no logger call of the walker carries the strict line"
    for call in lines:
        assert set(re.findall(r"%.", call.args[0].value.replace("%%", ""))) <= {"%s", "%d"}
        assert not call.keywords
        for node in ast.walk(call):
            assert not isinstance(node, ast.JoinedStr)
            assert not (isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("str", "repr", "format")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("format", "join", "dumps")
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, mode="true", strict=None, name="r16_off.json")
    off = [r for r in caplog.records[start:] if r.name in G2_LOGGERS and "size_collision" in r.getMessage()]
    assert off == [], "a strict line was logged with the switch off"
    assert "size_collision" not in _host(rep, SHOP_A)["counts"]


R17_TABLE = (  # (knob, stored crawl delay of the Shopify host, wait before its page 1)
    (None, None, 10.0), ("garbage", None, 10.0), ("0", None, 10.0), ("1", None, 2.0),
    ("99", None, 60.0), (" 15 ", None, 15.0), (None, 30, 30.0), ("15", 5, 15.0),
)


def test_hra_r17_shopify_delay_floor(monkeypatch, tmp_path):
    o = "https://" + SHOP_A
    monkeypatch.setenv("FEED_WALKER_CURRENCY_PROBES", "0")
    for n, (knob, delay, want) in enumerate(R17_TABLE):
        d09._set(monkeypatch, KNOB, knob)
        robots = d09._robots(o) if delay is None else d09._robots(o, crawl_delay=delay)
        merchants = [d09._merchant(SHOP_A, robots=robots, rank=1),
                     d09._merchant(WOO_A, mechanism="woo_store_json", rank=2)]
        routes = _one_shop(extra={"https://" + WOO_A + "/wp-json": d09._woo_page([_woo(WOO_A)])})
        rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, mode="true", name="r17_%d.json" % n)
        assert _host(rep, SHOP_A)["reason"] == "ok" and _host(rep, WOO_A)["reason"] == "ok"
        assert rig.urls()[0] == o + "/meta.json"
        assert rig.sleeps == [want, 2.0], "knob %r, stored delay %r: waits %r" % (knob, delay, rig.sleeps)


# ---------------------------------------------------------------------------
# PIN rows (green at base)
# ---------------------------------------------------------------------------

def test_hra_p01_off_identity_full_run(monkeypatch, tmp_path, caplog):
    for n, value in enumerate(OFF_SPELLINGS):
        snap = _p1_snapshot(monkeypatch, tmp_path / ("p1_%d" % n), caplog, value)
        for mode, s in snap.items():
            assert not [f for f in s["fetches"] if f["url"].endswith("/meta.json")], (value, mode)
            assert all("size_collision" not in h["counts"] for h in s["report"]["hosts"]), (value, mode)
        assert _digest(snap) == BASE_DIGEST_P1, "switch %r: the walk moved" % (value,)


def test_hra_p02_routing_digest_catalog_on(monkeypatch):
    got = _p2_digests(monkeypatch)
    for state in STATES:
        assert got[state] == BASE_DIGEST_P2[state], "consumer snapshot moved in state %r" % (state,)


def test_hra_p02b_the_banned_list_takes_only_banned_rows_out(monkeypatch):
    """D03c: with the catalog on, a router that asks no list gives the base digest, and the list takes the
    banned rows out and moves no other shop."""
    import app.services.source_router as sr

    s15 = importlib.import_module("tests.test_s81_s15_registry_robots")
    _registry(monkeypatch, True)
    with monkeypatch.context() as m:
        m.setattr(sr, "is_denied_host", lambda host: False)
        before = s15._consumer_snapshot()
    assert _digest(before) == P2_NO_LIST
    monkeypatch.setattr(sr, "_ROUTABLE_MEMO", None)
    assert s15._consumer_snapshot() == s15._expected_with_the_list(before)


def test_hra_p03_other_seed_rows_identical():
    snap = _p3_snapshot()
    assert snap["count"] == 435 and len(snap["others"]) == 432 and len(snap["targets_stripped"]) == 3
    assert _digest(snap) == BASE_DIGEST_P3


def test_hra_p04_residential_hosts_unchanged():
    snap = _p4_snapshot()
    assert snap["others_with_record"] == []
    assert sorted(snap["records"]) == sorted(snap["hosts"]) and len(snap["hosts"]) == 3
    assert _digest(snap) == BASE_DIGEST_P4


def test_hra_p05_oman_row_untouched():
    common, fw = d09._mods()
    hosts = _target_hosts()
    apexes = {".".join(h.split(".")[-2:]) for h in hosts}
    rows = d09._seed_rows()
    sib = [r for r in rows if r["host"] not in hosts and r.get("country") == "OM"
           and ".".join(r["host"].split(".")[-2:]) in apexes]
    assert len(sib) == 1, "expected one catalog row sharing an apex with the three, country OM"
    row = sib[0]
    assert (row["country"], row["currency_hint"]) == ("OM", "OMR")
    assert len(row["registry"]) == 1
    e = row["registry"][0]
    assert (e["origin"], e["mechanism"], e["is_shopify"]) == ("catalog", "", False)
    picked = {r["host"] for r, _ in d09._attr(fw, "select_hosts")(rows)}
    assert row["host"] not in picked


def test_hra_p06_bahrain_only_shopify_rule(monkeypatch, tmp_path):
    reg = _registry(monkeypatch, True)
    shop = [s for s in reg if s.is_shopify]
    assert shop and all(s.tier == "bahrain" for s in shop)
    bsrd = importlib.import_module("scripts.build_source_registry_data")
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps([
        {"domain": "gcc-shop.example.com", "mechanism": "shopify_products_json", "currency": "AED",
         "country": "AE", "categories": ["perfume"]},
        {"domain": "bh-shop.example.com", "mechanism": "shopify_products_json", "currency": "BHD",
         "country": "BH", "categories": ["perfume"]},
    ]), encoding="ascii")
    monkeypatch.setattr(bsrd, "_CATALOGS", [catalog])
    monkeypatch.setattr(bsrd, "_load_search_descriptors", lambda: {})
    built = {r["domain"]: r for r in bsrd.consolidate()}
    gcc, bh = built.get("gcc-shop.example.com"), built.get("bh-shop.example.com")
    assert gcc is not None and bh is not None
    assert (gcc["tier"], gcc["mechanism"], gcc["is_shopify"]) == ("gcc", "", False)
    assert (bh["tier"], bh["mechanism"], bh["is_shopify"]) == ("bahrain", "shopify", True)


def test_hra_p07_one_variant_title_size(monkeypatch, tmp_path):
    p = _product(0, "100ml", [("Default Title", "45.000")])
    for n, strict in enumerate((None, "true")):
        rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _one_shop(products=[p]),
                         strict=strict, name="p07_%d.json" % n)
        assert _host(rep, SHOP_A)["reason"] == "ok", strict
        assert [v["size_ml"] for v in _variants_of(rig, p)] == [100], strict
        assert _size_prices(_offers_of(rig, p)) == {100: Decimal("45")}, strict


def test_hra_p08_woo_unchanged_on(monkeypatch, tmp_path):
    merchants = [d09._merchant(WOO_A, mechanism="woo_store_json", rank=1),
                 d09._merchant(WOO_B, mechanism="woo_store_json", rank=2,
                               robots=d09._robots("https://" + WOO_B, crawl_delay=5))]
    routes = {"https://" + WOO_A + "/wp-json": d09._woo_page([_woo(WOO_A)]),
              "https://" + WOO_B + "/wp-json": d09._woo_page([_woo(WOO_B)])}
    monkeypatch.setenv(KNOB, "15")
    snaps = {}
    for n, strict in enumerate((None, "true")):
        rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, strict=strict, name="p08_%d.json" % n)
        snaps[strict] = {"fetches": [dict(f) for f in rig.fetches], "sleeps": list(rig.sleeps),
                         "db": _db_calls(rig), "report": rep}
    assert snaps["true"] == snaps[None]
    assert snaps["true"]["sleeps"] == [5.0]
    assert [h["reason"] for h in snaps["true"]["report"]["hosts"]] == ["ok", "ok"]


def test_hra_p09_other_live_currency_unchanged(monkeypatch):
    got = _p9_digests(monkeypatch)
    for state in STATES:
        assert got[state] == BASE_DIGEST_P9[state], "a live currency moved in state %r" % (state,)


def test_hra_p10_probe_plan_unchanged():
    from app.services import robots_registry as rr

    rows = _by_host(_seed())
    for n, host in enumerate(_target_hosts()):
        plan = rr.probe_plan(rows[host])
        origin = "https://" + host
        assert (plan.origin, plan.robots_url) == (origin, origin + "/robots.txt"), "target %d" % n
        assert plan.probe_urls == [origin + "/", origin + "/products.json"], "target %d" % n
        assert plan.mechanism == "shopify" and plan.other_origins == [], "target %d" % n
