"""RDR-WHY: the reader's host line says why products were dropped (log only, no switch).

The walker's per-host line (the host line) keeps its eight fields and gains fourteen, fixed words and integers
only, in this order: no_jsonld, multi_offer, non_fragrance, counterfeit, accessory, variable_spread, no_identity,
refused_product (with no_brand, why a product read was not kept: products = kept + these nine), no_variant,
no_price, price_disagrees, off_host, refused_row (why a kept product has no offer, per variant or offer attempt)
and page_cap (1 when the Shopify or Woo page loop stopped at the page cap after a full page; 0 for Salla and
Zid). No count key, no new line, no request and no row changes.

Rows of spec RDR-WHY section 4 (6 RED rows, 5 CONTROL rows; each names a mutant of the walker that turns it red):
  R01  DROP_LOG_KEYS holds the fourteen names in order; exactly one walker logger call has a constant format
       that is today's eight fields followed by " name=%d" for each name; %s and %d only, no keyword; no
       f-string, no operator and no str, repr, format, join or dumps call inside it; its ten positional
       arguments end in one starred call of _drop_counts.
  R02  one Shopify host: each pre-kept drop once, one product row refused, two kept products (the second
       without a size, which keeps its offer).
  R03  a Woo host (a spread price, no amount, an address on another host) and a Shopify host without a country
       (an over-long title; its offer rows are refused).
  R04  the Salla and Zid readers, their switches dry: no JSON-LD, two prices and (Salla) a price equal to neither
       OG price.
  R05  the page cap: full Shopify pages under a cap of two, a short second page, one full Woo page under a cap
       of one, a Salla host.
  R06  one dry run of R02 to R05's hosts: for every host not ended error_*, products = kept + the nine pre-kept
       fields, and no host's counts hold currency_unknown (the product-level count).
  C01  HR-a's P1 snapshot (strict switch unset), each host line cut back after its no_brand field, digests to
       TODAY_P1, today's P1: only the line's tail moved.
  C02  D09's seed rows plus R02's host, every switch but the walker's own unset: exactly one record names each
       walked host; no record holds a word of another per-host line.
  C03  R02 to R05's reports: each host entry has today's nine keys and the counts its invented world gives.
  C04  R05's capped Shopify host in apply mode: reason ok, its rows written, the totals line counts it ok.
  C05  R02's world with a marker word in every title and an invented price: no walker record holds the marker,
       the brand, the price or a product address.

Rules of this file. The module imports the standard library only: the walker and the precedent test modules
(D09, HR-a, RDR-SALLA, RDR-ZID, WB) are imported inside the rows. Every ENABLE_* variable and every knob is
removed first (HR-a's belt and the two readers' knobs), and every row sets the switches and knobs it needs
itself. A new walker name is read through D09's _attr and every new field through _need, so the file collects
at base and every RED row fails there on an AssertionError. Hermetic: the D09 rig (fake fetch, validator,
sleep, clock and in-memory client) and the two readers' rigs; no socket. Every host, title, brand and price
below is INVENTED (hosts under the reserved name example.test; the readers' own invented pages). A failure
message names a row, a field, a label or a count, never a host, a title or a page; helpers that assert take
no host or text argument.
"""
import ast
import importlib
import logging
import re
from pathlib import Path

import app.main  # noqa: F401  (FIRST, as D09's autouse _env does: the dotenv-override hazard; the app's own log
#                 set-up then runs at import, so no row that first imports the app loses its log capture)

#: the fourteen fields, in line order (spec 2.1)
FOURTEEN = ("no_jsonld", "multi_offer", "non_fragrance", "counterfeit", "accessory", "variable_spread", "no_identity",
            "refused_product", "no_variant", "no_price", "price_disagrees", "off_host", "refused_row", "page_cap")
#: the nine fields that, with kept, add up to products (spec 2.1)
PRE_KEPT = ("no_brand", "no_jsonld", "multi_offer", "non_fragrance", "counterfeit", "accessory", "variable_spread",
            "no_identity", "refused_product")
#: the host line's format today, up to no_brand
TODAY_FORMAT = "%s host=%s reason=%s pages=%d products=%d kept=%d offers=%d no_brand=%d"
#: HR-a's walk digest P1 as recorded at base (tests/test_hra_reader_shop_rows.py, BASE_DIGEST_P1 before this
#: unit); it moves only if the walk itself moves
TODAY_P1 = "db5d743785fd612e1cf3ed50b8e291de1179c6667584830afc775904835c2232"
#: today's host line up to its no_brand field, and whatever follows it
HOST_LINE_HEAD = re.compile(r"^(\S+ host=\S+ reason=\S+ pages=\d+ products=\d+ kept=\d+ offers=\d+ no_brand=\d+)"
                            r"( .*)?$")
#: the keys of one host entry of the report today
ENTRY_KEYS = ("counts", "host", "kept", "notes", "offers", "pages", "products", "reason", "samples")
#: words of the other per-host and per-run lines (strict, WB, CK2a, the reader lists): never logged with every
#: switch unset
OTHER_LINE_WORDS = ("size_collision", "attr", "clean host=", "reader_only", "reader_list", "salla_list", "zid_list")

MAIN = "ENABLE_FEED_WALKER"
#: the walker's main switch: a word of the house truthy set is the dry run, the word apply writes
DRY = "true"
APPLY = "apply"
SALLA = "ENABLE_FEED_WALKER_SALLA"
ZID = "ENABLE_FEED_WALKER_ZID"
#: a reader switch at a word of the house truthy set: the reader walks dry
READER_DRY = "true"
PAGES_KNOB = "FEED_WALKER_MAX_PAGES"
PROBES_KNOB = "FEED_WALKER_CURRENCY_PROBES"
NO_PROBES = "0"
READER_KNOBS = ("FEED_WALKER_SALLA_DELAY_SECONDS", "FEED_WALKER_SALLA_MAX_REQUESTS", "FEED_WALKER_ZID_DELAY_SECONDS",
                "FEED_WALKER_ZID_MAX_REQUESTS")
TABLES = ("kb_products", "kb_variants", "kb_offers")

#: invented hosts, one per world label (the readers' worlds use their rigs' own invented hosts)
HOSTS = {
    "r02": "why-shop-a.example.test",
    "r03_woo": "why-woo-b.example.test",
    "r03_nc": "why-shop-c.example.test",
    "r05_cap": "why-shop-d.example.test",
    "r05_short": "why-shop-e.example.test",
    "r05_woo": "why-woo-f.example.test",
}
OFF_HOST = "why-other-g.example.test"
LABELS_ALL = ("r02", "r03_woo", "r03_nc", "salla", "zid", "r05_cap", "r05_short", "r05_woo")

#: D09 r13's three guard titles and its non-fragrance product type
TITLE_NO_SIGNAL = "Leather Wallet"
TITLE_ACCESSORY = "Perfume Atomizer Travel Case"
TITLE_COPY = "Replica Night Oud Eau de Parfum 100ml"
TYPE_NO_SIGNAL = "Accessories"
#: an invented title of 300 characters that passes the guards (the builder takes names of 1..256)
LONG_TITLE = ("Night Oud Eau de Parfum 100ml" + " Vellumor Quissa" * 20)[:300]
#: an invented title and variant title that name no size
SIZELESS_TITLE = "Night Oud Hollow Fen Eau de Parfum"
SIZELESS_VARIANT = "Default Title"
WOO_NO_AMOUNT = "Cobalt Wren Eau de Toilette 75ml"
WOO_OFF_HOST = "Dusk Heron Eau de Toilette 75ml"
WOO_KEPT = "Ember Finch Eau de Toilette 75ml"
SALLA_DISAGREE = "Pale Moth Eau de Parfum 100ml"
#: a JSON-LD price equal to neither OG price of the Salla rig's page (its OG list and sale prices differ from it)
SALLA_DISAGREE_PRICE = "175.00"
#: C05: a title word and a price no log record may carry
MARKER = "Qel" + "vorth"
PRICE = "61.2" + "57"

#: R02 (one dry run of its world): the host line's fields; today's fields first, then the new ones
R02_WANT = {"products": 8, "kept": 2, "offers": 2, "no_brand": 1, "non_fragrance": 1, "counterfeit": 1,
            "accessory": 1, "no_identity": 1, "refused_product": 1, "no_variant": 0}
#: R03: the Woo host and the Shopify host without a country (one kept product, one offer attempt, refused)
R03_WANT = {
    "r03_woo": {"products": 3, "kept": 2, "offers": 0, "variable_spread": 1, "no_price": 1, "off_host": 1},
    "r03_nc": {"products": 2, "kept": 1, "offers": 0, "refused_product": 1, "refused_row": 1},
}
#: R04: the two readers' hosts
R04_WANT = {
    "salla": {"products": 4, "kept": 2, "no_jsonld": 1, "multi_offer": 1, "price_disagrees": 1},
    "zid": {"products": 3, "kept": 1, "no_jsonld": 1, "multi_offer": 1, "price_disagrees": 0},
}
#: R05: a cap of two (three full Shopify pages, a short second page, a Salla host), then a cap of one (a full Woo page)
R05_WANT_TWO = {"r05_cap": {"pages": 2, "page_cap": 1}, "r05_short": {"pages": 2, "page_cap": 0},
                "salla": {"page_cap": 0}}
R05_WANT_ONE = {"r05_woo": {"pages": 1, "page_cap": 1}}
#: C03: each host's report counts, the run of LABELS_ALL under a cap of two (the Woo cap host reads its one page
#: twice), then the Woo cap host alone under a cap of one
C03_WANT_TWO = {
    "r02": {"non_fragrance": 1, "accessory": 1, "counterfeit": 1, "no_brand": 1, "no_identity": 1,
            "refused_by_builder": 1},
    "r03_woo": {"variable_spread": 1, "no_price": 1, "off_host": 1},
    "r03_nc": {"refused_by_builder": 2},
    "salla": {"salla_no_jsonld": 1, "salla_multi_offer": 1, "salla_price_disagrees": 1, "salla_unread": 0,
              "dry_products": 2, "dry_variants": 2, "dry_offers": 2},
    "zid": {"zid_no_jsonld": 1, "zid_multi_offer": 1, "dry_products": 1, "dry_variants": 1, "dry_offers": 2},
    "r05_cap": {"non_fragrance": 498},
    "r05_short": {"non_fragrance": 251},
    "r05_woo": {"non_fragrance": 198},
}
C03_WANT_ONE = {"r05_woo": {"non_fragrance": 99}}


# ------------------------------------------------------------------------------------------------------------------
# the precedent modules (imported when a row needs them) and the belt
# ------------------------------------------------------------------------------------------------------------------

def _d09():
    """The D09 rows' module (the rig, the fixture products, _attr, _set, _run, the seed rows)."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _hra():
    """The HR-a rows' module (the belt, the walker's logger calls, the P1 snapshot and its digest)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _sal():
    """The RDR-SALLA rows' module (its invented Salla host, row, routes and pages)."""
    return importlib.import_module("tests.test_rdr_salla_reader")


def _zid():
    """The RDR-ZID rows' module (its invented Zid host, row, routes and pages)."""
    return importlib.import_module("tests.test_rdr_zid_reader")


def _wb():
    """The WB rows' module (_names_host)."""
    return importlib.import_module("tests.test_wb_woo_brand_attr")


def _belt(monkeypatch):
    """HR-a's belt (every ENABLE_* variable and every knob of its list removed, the rig's synthetic database
    names set), then the two readers' knobs removed, as the RDR-SALLA and RDR-ZID rows do."""
    _hra()._clean_env(monkeypatch)
    for name in READER_KNOBS:
        monkeypatch.delenv(name, raising=False)


# ------------------------------------------------------------------------------------------------------------------
# the invented worlds, one per label
# ------------------------------------------------------------------------------------------------------------------

def _r02_products(d09, marker="", price=None):
    """R02's Shopify page: D09 r13's three guard titles, r14's empty and placeholder vendors, the over-long title,
    a kept product and a kept product without a size. ``marker`` goes in front of every title, ``price`` into
    every variant (C05)."""
    sizeless = {"available": True, "barcode": "", "compare_at_price": None, "id": 7001, "price": "45.000",
                "sku": "WHY-7", "title": SIZELESS_VARIANT}
    products = [
        d09._shop_product(0, title=TITLE_NO_SIGNAL, product_type=TYPE_NO_SIGNAL, tags=[]),
        d09._shop_product(1, title=TITLE_ACCESSORY),
        d09._shop_product(2, title=TITLE_COPY),
        d09._shop_product(3, vendor=""),
        d09._shop_product(4, vendor="Unknown"),
        d09._shop_product(5, title=LONG_TITLE),
        d09._shop_product(6),
        d09._shop_product(7, title=SIZELESS_TITLE, variants=[sizeless]),
    ]
    for p in products:
        if marker:
            p["title"] = marker + " " + p["title"]
        if price is not None:
            for v in p["variants"]:
                v["price"] = price
    return products


def _w_r02(d09, marker="", price=None):
    host = HOSTS["r02"]
    return ([d09._merchant(host, rank=1)],
            {"https://" + host + "/products.json": d09._shop_page(_r02_products(d09, marker, price))})


def _w_r03_woo(d09):
    host = HOSTS["r03_woo"]
    products = [
        d09._woo_product(id=6001, sku="WHY-W1", permalink="https://%s/product/amber-veil/" % host,
                         prices=d09.R11[4][1]),
        d09._woo_product(id=6002, name=WOO_NO_AMOUNT, sku="WHY-W2", permalink="https://%s/product/cobalt-wren/" % host,
                         prices={"price": None, "regular_price": None, "sale_price": None}),
        d09._woo_product(id=6003, name=WOO_OFF_HOST, sku="WHY-W3",
                         permalink="https://%s/product/dusk-heron/" % OFF_HOST),
    ]
    return ([d09._merchant(host, mechanism="woo_store_json", rank=2)],
            {"https://" + host + "/wp-json": d09._woo_page(products)})


def _w_r03_nc(d09):
    host = HOSTS["r03_nc"]
    products = [d09._shop_product(8, title=LONG_TITLE), d09._shop_product(9)]
    return ([d09._merchant(host, rank=3, country=None)],
            {"https://" + host + "/products.json": d09._shop_page(products)})


def _shop_filler(d09):
    """D09 r13's product that names no fragrance: counted non_fragrance, nothing else of it is read."""
    return d09._shop_product(0, title=TITLE_NO_SIGNAL, product_type=TYPE_NO_SIGNAL, tags=[])


def _pages_route(d09, pages):
    """D09 r08's paging route: page n of ``pages``, an empty page past the last."""
    def route(url):
        n = int(url.rsplit("page=", 1)[1])
        return d09._shop_page(pages.get(n, []))
    return route


def _w_r05_cap(d09):
    host = HOSTS["r05_cap"]
    filler = _shop_filler(d09)
    pages = {1: [filler] * 249 + [d09._shop_product(20)], 2: [filler] * 249 + [d09._shop_product(21)],
             3: [filler] * 250}
    return [d09._merchant(host, rank=4)], {"https://" + host + "/products.json": _pages_route(d09, pages)}


def _w_r05_short(d09):
    host = HOSTS["r05_short"]
    filler = _shop_filler(d09)
    pages = {1: [filler] * 249 + [d09._shop_product(22)], 2: [d09._shop_product(23), filler, filler]}
    return [d09._merchant(host, rank=5)], {"https://" + host + "/products.json": _pages_route(d09, pages)}


def _w_r05_woo(d09):
    host = HOSTS["r05_woo"]
    filler = d09._woo_product(id=6009, name=TITLE_NO_SIGNAL, sku="WHY-W9", categories=[{"name": TYPE_NO_SIGNAL}])
    kept = d09._woo_product(id=6010, name=WOO_KEPT, sku="WHY-W10", permalink="https://%s/product/ember-finch/" % host)
    page = [filler] * 99 + [kept]
    return ([d09._merchant(host, mechanism="woo_store_json", rank=6)],
            {"https://" + host + "/wp-json": d09._woo_page(page)})


def _w_salla(sal):
    """The RDR-SALLA rig's host, its product sitemap listing two more invented pages: two prices, and a JSON-LD
    price equal to neither OG price."""
    routes = sal.routes()
    multi = sal.ORIGIN + "/dim-lark/p1007"
    disagree = sal.ORIGIN + "/pale-moth/p1008"
    routes[sal.PRODUCTS_CHILD] = (200, sal.XML, sal._urlset(list(sal.PRODUCT_LOCS) + [multi, disagree]))
    routes[multi] = (200, sal.HTML, sal._two_prices_page())
    node = dict(sal.FERN_NODE, name=SALLA_DISAGREE)
    node["offers"] = dict(sal.FERN_NODE["offers"], price=SALLA_DISAGREE_PRICE)
    page = sal._page(ld={"@context": "https://schema.org", "@graph": [sal.SITE_NODE, node]})
    routes[disagree] = (200, sal.HTML, page)
    return [sal.salla_row()], routes


def _w_zid(zid):
    """The RDR-ZID rig's host, its product sitemap listing one more invented page with two prices."""
    routes = zid.routes()
    multi = zid.ORIGIN + "/products/dim-lark"
    routes[zid.ORIGIN + "/sitemaps/products-1.xml"] = (200, zid.XML, zid._urlset(list(zid.PRODUCT_LOCS) + [multi]))
    routes[multi] = (200, zid.HTML, zid._two_prices_page())
    return [zid.zid_row()], routes


WORLDS = {"r03_woo": _w_r03_woo, "r03_nc": _w_r03_nc, "r05_cap": _w_r05_cap, "r05_short": _w_r05_short,
          "r05_woo": _w_r05_woo}


def _world(labels, marker="", price=None):
    """(merchants, routes, reader switches) of the worlds of ``labels``."""
    d09 = _d09()
    merchants, routes, readers = [], {}, []
    for label in labels:
        if label == "salla":
            m, r = _w_salla(_sal())
            readers.append(SALLA)
        elif label == "zid":
            m, r = _w_zid(_zid())
            readers.append(ZID)
        elif label == "r02":
            m, r = _w_r02(d09, marker, price)
        else:
            m, r = WORLDS[label](d09)
        merchants.extend(m)
        routes.update(r)
    return merchants, routes, readers


def _host_of(label):
    if label == "salla":
        return _sal().HOST
    if label == "zid":
        return _zid().HOST
    return HOSTS[label]


# ------------------------------------------------------------------------------------------------------------------
# the run and the readers of its log and report (none of them asserts)
# ------------------------------------------------------------------------------------------------------------------

def _walk(monkeypatch, tmp_path, caplog, labels, cap=None, mode=DRY, name="why.json", marker="", price=None,
          level=logging.INFO):
    """One full walker run (``main``) over the worlds of ``labels``, every switch and knob set here: the main
    switch at ``mode``, the page cap at ``cap`` (None: unset), no currency probe, each reader's switch dry when its
    host is walked (else unset). Returns (main's value, the report or None, the walker's records, the rig)."""
    d09 = _d09()
    common, fw = d09._mods()
    merchants, routes, readers = _world(labels, marker, price)
    d09._set(monkeypatch, PAGES_KNOB, cap)
    monkeypatch.setenv(PROBES_KNOB, NO_PROBES)
    for flag in (SALLA, ZID):
        d09._set(monkeypatch, flag, READER_DRY if flag in readers else None)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    caplog.set_level(level)
    start = len(caplog.records)
    rep = Path(tmp_path) / name
    rc = d09._run(fw, mode, monkeypatch, ["--report", str(rep)])
    records = [r for r in caplog.records[start:] if r.name in d09.G2_LOGGERS]
    report = d09._report(rep) if rep.is_file() else None
    return rc, report, records, rig


def _fields(msg):
    """The name=<integer> fields of a host line (the first of each name) and its reason word."""
    ints = {}
    for name, value in re.findall(r"(?<!\S)([a-z_]+)=(\d+)(?!\S)", msg):
        ints.setdefault(name, int(value))
    m = re.search(r"(?<!\S)reason=(\S+)", msg)
    return ints, (m.group(1) if m else None)


def _one(records, label):
    """(fields, reason word, number of host lines) of the host of ``label``: its host line is the record that
    holds "host=<host> reason="."""
    needle = "host=%s reason=" % _host_of(label)
    lines = [r.getMessage() for r in records if needle in r.getMessage()]
    if len(lines) != 1:
        return {}, None, len(lines)
    ints, reason = _fields(lines[0])
    return ints, reason, 1


def _entries(report, label):
    host = _host_of(label)
    return [h for h in (report or {}).get("hosts", []) if h.get("host") == host]


def _need(fields, name, row):
    """The field ``name`` of a host line; an AssertionError naming the row and the field when it is missing."""
    assert name in fields, "%s: the host line has no field %s" % (row, name)
    return fields[name]


def _check(fields, want, row):
    """Every field of ``want`` is on the line with its value (a missing field fails on _need first)."""
    for name, value in want.items():
        got = _need(fields, name, row)
        assert got == value, "%s: %s is %d, not %d" % (row, name, got, value)


def _cut_back(msg):
    """A host line cut back after its no_brand field; any other record as it is."""
    m = HOST_LINE_HEAD.match(msg)
    return m.group(1) if m else msg


# ------------------------------------------------------------------------------------------------------------------
# RED rows (fail at base on an AssertionError)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_why_r01_drop_log_keys_and_one_host_line_call():
    d09, hra = _d09(), _hra()
    _common, fw = d09._mods()
    keys = tuple(d09._attr(fw, "DROP_LOG_KEYS"))
    assert keys == FOURTEEN, "r01: DROP_LOG_KEYS is not the fourteen names in line order"
    want = TODAY_FORMAT + "".join(" %s=%%d" % name for name in FOURTEEN)
    calls = [c for f, c in hra._logger_calls() if isinstance(f, ast.Constant) and f.value == want]
    n = len(calls)
    assert n == 1, "r01: %d walker logger calls carry the host line's constant format" % n
    call = calls[0]
    directives = set(re.findall(r"%.", call.args[0].value.replace("%%", "")))
    assert directives <= {"%s", "%d"}, "r01: the host line's format holds a directive other than %s and %d"
    assert not call.keywords, "r01: the host-line call passes a keyword"
    nodes = list(ast.walk(call))
    n = sum(1 for x in nodes if isinstance(x, ast.JoinedStr))
    assert n == 0, "r01: %d f-strings inside the host-line call" % n
    n = sum(1 for x in nodes if isinstance(x, ast.BinOp))
    assert n == 0, "r01: %d operators inside the host-line call" % n
    n = sum(1 for x in nodes if isinstance(x, ast.Call) and (
        (isinstance(x.func, ast.Name) and x.func.id in ("str", "repr", "format"))
        or (isinstance(x.func, ast.Attribute) and x.func.attr in ("format", "join", "dumps"))))
    assert n == 0, "r01: %d str, repr, format, join or dumps calls inside the host-line call" % n
    n = len(call.args)
    assert n == 10, "r01: the host-line call has %d positional arguments (want the format, eight, one starred)" % n
    starred = [x for x in call.args if isinstance(x, ast.Starred)]
    last = call.args[-1]
    ok = (len(starred) == 1 and last is starred[0] and isinstance(last.value, ast.Call)
          and isinstance(last.value.func, ast.Name) and last.value.func.id == "_drop_counts")
    assert ok, "r01: the host-line call does not end in one starred call of _drop_counts"


def test_rdr_why_r02_shopify_host_drop_fields(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    rc, _report, records, _rig = _walk(monkeypatch, tmp_path, caplog, ("r02",), name="r02.json")
    assert rc == 0, "r02: the walker's main returned %r" % (rc,)
    fields, reason, n = _one(records, "r02")
    assert n == 1, "r02: %d host lines" % n
    assert reason == "ok", "r02: reason %s" % reason
    _check(fields, R02_WANT, "r02")


def test_rdr_why_r03_woo_and_countryless_host_fields(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    rc, _report, records, _rig = _walk(monkeypatch, tmp_path, caplog, ("r03_woo", "r03_nc"), name="r03.json")
    assert rc == 0, "r03: the walker's main returned %r" % (rc,)
    for label, want in R03_WANT.items():
        fields, reason, n = _one(records, label)
        assert n == 1, "r03: %s: %d host lines" % (label, n)
        assert reason == "ok", "r03: %s: reason %s" % (label, reason)
        _check(fields, want, "r03 " + label)


def test_rdr_why_r04_salla_and_zid_reader_fields(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    rc, _report, records, _rig = _walk(monkeypatch, tmp_path, caplog, ("salla", "zid"), name="r04.json")
    assert rc == 0, "r04: the walker's main returned %r" % (rc,)
    for label, want in R04_WANT.items():
        fields, reason, n = _one(records, label)
        assert n == 1, "r04: %s: %d host lines" % (label, n)
        assert reason == "ok", "r04: %s: reason %s" % (label, reason)
        _check(fields, want, "r04 " + label)


def test_rdr_why_r05_page_cap(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    for cap, labels, wants in (("2", ("r05_cap", "r05_short", "salla"), R05_WANT_TWO),
                               ("1", ("r05_woo",), R05_WANT_ONE)):
        rc, _report, records, _rig = _walk(monkeypatch, tmp_path, caplog, labels, cap=cap, name="r05_%s.json" % cap)
        assert rc == 0, "r05: cap %s: the walker's main returned %r" % (cap, rc)
        for label, want in wants.items():
            fields, reason, n = _one(records, label)
            assert n == 1, "r05: %s: %d host lines" % (label, n)
            assert reason == "ok", "r05: %s: reason %s" % (label, reason)
            _check(fields, want, "r05 " + label)


def test_rdr_why_r06_products_add_up(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    rc, report, records, _rig = _walk(monkeypatch, tmp_path, caplog, LABELS_ALL, cap="2", name="r06.json")
    assert rc == 0 and report is not None, "r06: the walker's main returned %r or wrote no report" % (rc,)
    checked = 0
    for label in LABELS_ALL:
        fields, reason, n = _one(records, label)
        assert n == 1, "r06: %s: %d host lines" % (label, n)
        entries = _entries(report, label)
        n = len(entries)
        assert n == 1, "r06: %s: %d report entries" % (label, n)
        product_level = "currency_unknown" in entries[0]["counts"]
        assert not product_level, "r06: %s: the counts hold currency_unknown" % label
        if reason is None or reason.startswith("error_"):
            continue
        products = _need(fields, "products", "r06 " + label)
        kept = _need(fields, "kept", "r06 " + label)
        dropped = 0
        for name in PRE_KEPT:
            dropped += _need(fields, name, "r06 " + label)
        assert products == kept + dropped, "r06: %s: products %d, kept %d plus the nine pre-kept fields %d" % (
            label, products, kept, dropped)
        checked += 1
    assert checked == len(LABELS_ALL), "r06: %d hosts checked" % checked


# ------------------------------------------------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_why_c01_p1_snapshot_cut_back_is_today(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    hra = _hra()
    snap = hra._p1_snapshot(monkeypatch, tmp_path, caplog, None)
    lines = 0
    for run in snap.values():
        run["logs"] = [[name, level, _cut_back(msg)] for name, level, msg in run["logs"]]
        lines += sum(1 for _name, _level, msg in run["logs"] if HOST_LINE_HEAD.match(msg))
    assert lines > 0, "c01: premise: the P1 snapshot holds no host line"
    same = hra._digest(snap) == TODAY_P1
    assert same, "c01: the P1 snapshot with each host line cut back after no_brand is not today's (TODAY_P1)"


def test_rdr_why_c02_one_record_per_walked_host(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    d09, wb = _d09(), _wb()
    common, fw = d09._mods()
    merchants, routes, _readers = _world(("r02",))
    rows = d09._seed_rows() + merchants
    monkeypatch.setenv(PROBES_KNOB, NO_PROBES)
    rig = d09.Rig(monkeypatch, common, merchants=rows, routes=routes)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rep = Path(tmp_path) / "c02.json"
    rc = d09._run(fw, DRY, monkeypatch, ["--report", str(rep)])
    assert rc == 0 and rep.is_file(), "c02: the walker's main returned %r or wrote no report" % (rc,)
    hosts = [h["host"] for h in d09._report(rep)["hosts"]]
    msgs = [r.getMessage() for r in caplog.records[start:] if r.name in d09.G2_LOGGERS]
    mine = HOSTS["r02"] in hosts
    assert mine and len(hosts) > 1, "c02: premise: R02's host and the seed's hosts walked (%d hosts)" % len(hosts)
    off = 0
    for host in hosts:
        named = sum(1 for m in msgs if wb._names_host(m, host))
        spaced = sum(1 for m in msgs if ("host=%s " % host) in m)
        off += (named != 1) + (spaced != 1)
    assert off == 0, "c02: %d counts of records naming a walked host are not exactly one" % off
    words = 0
    for m in msgs:
        bare = re.sub(r"(?<!\S)host=\S+", "host=", m)
        words += sum(1 for w in OTHER_LINE_WORDS if w in bare)
    assert words == 0, "c02: %d records hold a word of another per-host line" % words
    assert rig.fetches, "c02: premise: no request was made"


def test_rdr_why_c03_reports_unchanged(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    bad = []
    for cap, labels, wants in (("2", LABELS_ALL, C03_WANT_TWO), ("1", ("r05_woo",), C03_WANT_ONE)):
        rc, report, _records, _rig = _walk(monkeypatch, tmp_path, caplog, labels, cap=cap, name="c03_%s.json" % cap)
        assert rc == 0 and report is not None, "c03: cap %s: no report" % cap
        for label, want in wants.items():
            entries = _entries(report, label)
            if len(entries) != 1:
                bad.append("%s (%d entries)" % (label, len(entries)))
                continue
            entry = entries[0]
            if tuple(sorted(entry)) != ENTRY_KEYS:
                bad.append("%s keys" % label)
            if entry["counts"] != want:
                bad.append("%s counts" % label)
    assert bad == [], "c03: report entries differ from today's: %s" % ", ".join(bad)


def test_rdr_why_c04_capped_host_applies_as_today(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    rc, report, records, rig = _walk(monkeypatch, tmp_path, caplog, ("r05_cap",), cap="2", mode=APPLY,
                                     name="c04.json")
    assert rc == 0 and report is not None, "c04: the walker's main returned %r or wrote no report" % (rc,)
    entries = _entries(report, "r05_cap")
    n = len(entries)
    assert n == 1, "c04: %d report entries" % n
    reason = entries[0]["reason"]
    assert reason == "ok", "c04: reason %s" % reason
    rows = {t: len(rig.client.rows(t)) for t in TABLES}
    assert rows == {"kb_products": 2, "kb_variants": 2, "kb_offers": 2}, "c04: rows written %r" % (rows,)
    totals = [r.getMessage() for r in records if " totals " in r.getMessage()]
    n = len(totals)
    assert n == 1, "c04: %d totals lines" % n
    counts = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", totals[0])}
    assert counts.get("ok") == 1, "c04: the totals line counts %r" % (counts,)


def test_rdr_why_c05_no_product_text_in_the_log(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    d09 = _d09()
    rc, report, records, _rig = _walk(monkeypatch, tmp_path, caplog, ("r02",), name="c05.json", marker=MARKER,
                                      price=PRICE, level=logging.DEBUG)
    assert rc == 0 and report is not None, "c05: the walker's main returned %r or wrote no report" % (rc,)
    products = _r02_products(d09, MARKER, PRICE)
    brand = d09._fx()["shopify_product"]["vendor"]
    hidden = [MARKER, brand, PRICE] + ["/products/" + p["handle"] for p in products]
    entries = _entries(report, "r02")
    kept = entries[0]["kept"] if len(entries) == 1 else None
    assert kept == 2, "c05: premise: the marked world keeps %r products" % (kept,)
    named = sum(1 for r in records for text in hidden if text in r.getMessage())
    assert named == 0, "c05: %d walker records hold a title word, the brand, the price or a product address" % named
