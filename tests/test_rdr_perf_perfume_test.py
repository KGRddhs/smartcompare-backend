"""RDR-PERF rows: the nightly reader's perfume test reads Arabic words and a reviewed shop list (off by default).

The relay's TELL of 18 Dec is the spec; the orchestrator's reading R1 to R15 pins its details. RED rows
(test_rdr_perf_rNN_*) fail at base on an AssertionError inside their body; CONTROL rows (test_rdr_perf_cNN_*) pass
at base and after the build. Every host, brand and product word here is invented (hosts under the reserved name
example.test); the D09 rig answers every request and records every client call, so no request leaves the test.
Every switch and knob is set inside the row that needs it. The shop list of a world run is a file under tmp_path;
the committed list is read by one row only (r18), through the walker's own loader. Failure messages name fields
and counts only, never a host or a product text. Arabic text is written with escapes (the file stays ASCII).
"""
import app.main  # noqa: F401  (FIRST, as D09's autouse _env: the dotenv-override hazard)

import ast
import importlib
import json
import logging
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "[FEED_WALKER]"
UNIT = PREFIX + " perf"
WALKER_LOGGER = "cron_feed_walker"
COMMON_LOGGER = "kb_seed_common"
LOGGERS = (WALKER_LOGGER, COMMON_LOGGER)
INFO = logging.INFO
WARNING = logging.WARNING

PERF_FLAG = "ENABLE_FEED_WALKER_PERFUME_TEST"
SALLA_FLAG = "ENABLE_FEED_WALKER_SALLA"
ZID_FLAG = "ENABLE_FEED_WALKER_ZID"
CAT_FLAG = "ENABLE_FEED_WALKER_CATEGORY_COUNT"
STRICT_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
PAGES_KNOB = "FEED_WALKER_MAX_PAGES"
PROBES_KNOB = "FEED_WALKER_CURRENCY_PROBES"
READER_KNOBS = ("FEED_WALKER_SALLA_DELAY_SECONDS", "FEED_WALKER_SALLA_MAX_REQUESTS",
                "FEED_WALKER_ZID_DELAY_SECONDS", "FEED_WALKER_ZID_MAX_REQUESTS")
LEXICON_KNOB = "FRAGRANCE_LEXICON_PATH"
NO_PROBES = "0"
DRY = "true"
APPLY = "apply"
#: run_mode's table (scripts/kb_seed_common.py): exactly apply, a truthy word, anything else
MODE_TABLE = ((None, "off"), ("", "off"), ("false", "off"), ("0", "off"), ("no", "off"), ("dry", "off"),
              ("garbage", "off"), (" OFF ", "off"), ("true", "dry"), ("1", "dry"), ("yes", "dry"), ("on", "dry"),
              (" TRUE ", "dry"), ("apply", "apply"), (" Apply ", "apply"))
TABLES = ("kb_products", "kb_variants", "kb_offers")

LOG_KEYS = ("words", "shop", "no_size", "excluded", "other_category", "ar_size", "error")
SAMPLE_CAPS = {"shop": 6, "words": 6, "no_size": 2, "excluded": 2}
LIST_FMT = ("%s perf_list mode=%s hosts=%d hosts_pinned=%d rules_off=%d rules_off_pinned=%d exclude_words=%d "
            "exclude_words_pinned=%d")
LIST_SKIPPED_FMT = "%s perf_list_skipped (%s)"
HOST_FMT = "%s perf host=%s words=%d shop=%d no_size=%d excluded=%d other_category=%d ar_size=%d error=%d"
SAMPLE_FMT = "%s perf_sample host=%s rule=%s title=%s"
SKIPPED_FMT = "%s perf_skipped host=%s (%s)"
TOTAL_FMT = "%s perf_total words=%d shop=%d no_size=%d excluded=%d other_category=%d ar_size=%d error=%d"
LINES_SKIPPED_FMT = "%s perf_lines_skipped (%s)"
#: (marker, logger method, exact format) of the unit's seven logger calls
UNIT_CALLS = ((" perf_list ", "info", LIST_FMT), (" perf_list_skipped ", "warning", LIST_SKIPPED_FMT),
              (" perf host=", "info", HOST_FMT), (" perf_sample ", "info", SAMPLE_FMT),
              (" perf_skipped ", "warning", SKIPPED_FMT), (" perf_total ", "info", TOTAL_FMT),
              (" perf_lines_skipped ", "warning", LINES_SKIPPED_FMT))
#: words other units' censuses count, the host line's own text and the category count's markers: never in a
#: format of this unit
MARKERS = ("clean host=", " reader_list ", "reader_only", "salla_list", "zid_list", "wb2_", "size_collision",
           "from_attr", "throttle", "reason=", "attr", " cat host=", " cat_total ", " cat_kind ", " cat_skipped ",
           " cat_lines_skipped ")
#: the host line's format at base (RDR-WHY)
HOST_LINE_FMT = ("%s host=%s reason=%s pages=%d products=%d kept=%d offers=%d no_brand=%d no_jsonld=%d "
                 "multi_offer=%d non_fragrance=%d counterfeit=%d accessory=%d variable_spread=%d no_identity=%d "
                 "refused_product=%d no_variant=%d no_price=%d price_disagrees=%d off_host=%d refused_row=%d "
                 "page_cap=%d")
SALLA_LINE_FMT = ("%s salla host=%s requests=%d sitemaps=%d urls=%d read=%d gone=%d no_jsonld=%d multi_offer=%d "
                  "price_disagrees=%d offers=%d unread=%d budget_spent=%d")
ZID_LINE_FMT = ("%s zid host=%s requests=%d sitemaps=%d urls=%d read=%d gone=%d no_jsonld=%d multi_offer=%d "
                "offers=%d unread=%d budget_spent=%d")
#: the deploy file's watch list at base, in its order
BASE_WATCH = ["scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "scripts/feed_reader_salla.py",
              "data/shopify_reader_only.json", "data/salla_reader_list.json", "data/zid_reader_list.json",
              "scripts/feed_reader_zid.py", "app/services/kb_text_clean.py", "data/feed_walker_brand_spellings.json",
              "railway.feedwalker.json"]

# The Arabic unit (two spellings), Arabic-Indic and extended digits, and an Arabic form word of the lexicon,
# all as escapes. "Quenvara", "Torlisse", "Mirovane", "Saltavel" and the perf-* host labels were searched in the
# repository at base: no hit.
ML_SHORT = "\u0645\u0644"
ML_LONG = "\u0645\u0644\u064a"
AI_100 = "\u0661\u0660\u0660"
EAI_30 = "\u06f3\u06f0"
EAI_50 = "\u06f5\u06f0"
AR_ITR = "\u0639\u0637\u0631"
AR_SHAMPOO = "\u0634\u0627\u0645\u0628\u0648"
AR_BOX = "\u0628\u0648\u0643\u0633"
AR_INCENSE = "\u0628\u062e\u0648\u0631"

SHOP_A = "perf-shop-a.example.test"
WOO_A = "perf-woo-a.example.test"
SALLA_A = "perf-salla-a.example.test"
ZID_A = "perf-zid-a.example.test"
SHOP_R = "perf-shop-r.example.test"
SHOP_S = "perf-shop-s.example.test"
OTHER_HOST = "perf-none.example.test"
SHOP_BRAND = "Maison Example"  # the D09 fixture's vendor
WOO_BRAND = "Brand Bee"  # the D09 fixture's brand
SALLA_BRAND = "Zuvenka House"  # no word of it stands in a title: the store's identity rule drops a brand's words
ZID_BRAND = "Tarquelle House"  # from the title, and a title left with no word of its own has no identity
#: the world's exclusion entries (an entry of two words; an Arabic one)
WORLD_EXCLUDE = ["candle", "gift set", AR_INCENSE]

# the main world's titles, by the verdict each meets (in walk order)
S0 = "Quenvara Eau de Parfum 100ml"            # the signal: kept in every mode
S1 = "Quenvara Velvet Scent"                   # words (no size)
S2 = "Quenvara Dusk 100ml"                     # shop (Latin size)
S3 = "Quenvara Dune 50 " + ML_SHORT            # shop (Arabic unit only): ar_size
S4 = "Quenvara Candle 200ml"                   # excluded
S5 = "Quenvara Harbor"                         # no_size
S6 = "Quenvara Shampoo 250ml"                  # other_category
S7 = "Replica Quenvara Scent"                  # words, then the counterfeit guard
S8 = "Quenvara Scent Travel Case"              # words (the third of its host), then the accessory guard
W0 = "Torlisse Eau de Toilette 75ml"           # the signal
W1 = "Torlisse Scent"                          # words
W2 = "Torlisse Mirage 75 " + ML_LONG           # shop (Arabic unit only)
A0 = "Mirovane Eau de Parfum 100ml"            # the signal
A1 = "Mirovane Scent"                          # words
A2 = "Mirovane Sahar " + AI_100 + " " + ML_SHORT  # shop (Arabic-Indic digits, Arabic unit)
Z0 = "Saltavel Eau de Parfum 100ml"            # the signal
Z1 = "Saltavel Scent"                          # words
Z2 = "Saltavel Rimal " + EAI_30 + ML_SHORT     # shop (extended digits glued to the unit)
R0 = "Quenvara Scent"                          # rules_off host: no rule, nothing counted
R2 = "Quenvara Ember Eau de Parfum 50 " + ML_SHORT  # rules_off host, the signal: sized by the Arabic unit in apply
WORLD_TITLES = (S0, S1, S2, S3, S4, S5, S6, S7, S8, W0, W1, W2, A0, A1, A2, Z0, Z1, Z2, R0, R2)
TITLE_WORDS = ("quenvara", "torlisse", "mirovane", "saltavel")


# ------------------------------------------------------------------------------------------------------------------
# the precedent modules, the belt, the names
# ------------------------------------------------------------------------------------------------------------------

def _d09():
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _hra():
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _ts():
    """The Salla reader rows' module (its page, index and urlset builders)."""
    return importlib.import_module("tests.test_rdr_salla_reader")


def _tz():
    """The Zid reader rows' module (its page, index and urlset builders)."""
    return importlib.import_module("tests.test_rdr_zid_reader")


def _cg():
    return importlib.import_module("app.services.category_gate")


def _mods():
    return _d09()._mods()


def _belt(monkeypatch):
    """HR-a's belt (every ENABLE_* variable and every knob of its list removed), the readers' knobs and the
    lexicon path removed (the gate reads the lexicon as base holds it)."""
    _hra()._clean_env(monkeypatch)
    for name in READER_KNOBS + (LEXICON_KNOB,):
        monkeypatch.delenv(name, raising=False)


def _need(mod, name):
    """A new name of the walker; an AssertionError (never an AttributeError) when it is missing."""
    assert hasattr(mod, name), "the walker has no %s" % name
    return getattr(mod, name)


NEW_NAMES = ("PERFUME_TEST_FLAG", "PERFUME_SHOPS_FILE", "PERFUME_SHOPS_HOSTS", "PERFUME_SHOPS_RULES_OFF",
             "PERFUME_SHOPS_EXCLUDE_WORDS", "PERF_LOG_KEYS", "PERF_SIZE_MIN", "PERF_SIZE_MAX", "PERF_SAMPLE_CAPS",
             "PERF_TITLE_CUT", "perfume_test_mode", "PerfumeShops", "perfume_shops", "_perf_verdict", "_perf_note",
             "_perf_rule_size", "_arabic_ml", "_size_ml", "_perf_title", "_log_perf")


def _unit_names(fw):
    for name in NEW_NAMES:
        _need(fw, name)


def _shops(fw, hosts=(), rules_off=(), exclude=()):
    """A stand-in list: the walker's own PerfumeShops with invented hosts and token tuples."""
    return _need(fw, "PerfumeShops")(hosts=frozenset(hosts), rules_off=frozenset(rules_off),
                                     exclude=tuple(tuple(e) for e in exclude))


def _hw(fw, host, mode="off", shops=None, cat_on=False):
    """A HostWalk of the walker (its constructor reads only row["host"]) with the unit's attributes set."""
    walk = fw.HostWalk({"host": host}, {})
    assert hasattr(walk, "perf_mode"), "HostWalk has no perf_mode"
    walk.perf_mode = mode
    walk.perf_shops = shops
    walk.cat_on = cat_on
    return walk


# ------------------------------------------------------------------------------------------------------------------
# stand-ins
# ------------------------------------------------------------------------------------------------------------------

class _Res:
    def __init__(self, fragrance_type, pairs):
        self.fragrance_type = fragrance_type
        self.non_fragrance = tuple(pairs)


#: the stand-in gate's words: a type word, and words of another category (word -> group)
TYPE_WORDS = ("scent", "elixir")
OTHER_WORDS = {"shampoo": "haircare", "lipstick": "makeup"}


class _Gate:
    """Stand-ins for category_gate.scan and category_gate.normalize: whole lower-case words split on spaces;
    every call recorded (scan: the list of texts; normalize: the text)."""

    def __init__(self):
        self.scans = []
        self.norms = []

    def scan(self, texts):
        texts = list(texts or ())
        self.scans.append(texts)
        tokens = [w for t in texts for w in str(t).casefold().split()]
        pairs = [(OTHER_WORDS[w], w) for w in tokens if w in OTHER_WORDS]
        return _Res(any(w in TYPE_WORDS for w in tokens), pairs)

    def normalize(self, text):
        self.norms.append(text)
        return [w for w in str(text).casefold().replace("-", " ").split() if w]


def _gate(monkeypatch):
    gate = _Gate()
    monkeypatch.setattr(_cg(), "scan", gate.scan)
    monkeypatch.setattr(_cg(), "normalize", gate.normalize)
    return gate


class _Bad:
    """Every read of it raises LookupError."""

    def __getattr__(self, name):
        raise LookupError("invented")

    def __iter__(self):
        raise LookupError("invented")

    def __getitem__(self, key):
        raise LookupError("invented")

    def __len__(self):
        raise LookupError("invented")


# ------------------------------------------------------------------------------------------------------------------
# the invented world, in the walker's order: one Shopify host, one Woo host, one Shopify host of rules_off (the
# Bahrain tier, by rank), then one Salla host and one Zid host (the Gulf tier)
# ------------------------------------------------------------------------------------------------------------------

def _variant(i, title="Default Title"):
    return {"available": True, "barcode": "", "compare_at_price": None, "id": 9000 + i, "price": "45.000",
            "sku": "PERF-%d" % i, "title": title}


def _shop(d09, i, title, variants=None):
    return d09._shop_product(i, title=title, product_type="", tags=[],
                             variants=variants if variants is not None else [_variant(i)])


def _woo(d09, i, name, cats=()):
    return d09._woo_product(id=8000 + i, name=name, sku="PERFW-%d" % i, categories=[{"name": c} for c in cats],
                            permalink="https://%s/product/perf-%d/" % (WOO_A, i))


def _shop_host(d09, host, products, rank):
    return [d09._merchant(host, rank=rank)], {"https://" + host + "/products.json": d09._shop_page(products)}


def _woo_host(d09, host, products, rank):
    return ([d09._merchant(host, mechanism="woo_store_json", rank=rank)],
            {"https://" + host + "/wp-json": d09._woo_page(products)})


TEXT = {"content-type": "text/plain"}
XML = {"content-type": "application/xml"}
HTML = {"content-type": "text/html"}


def _robots(origin):
    return 200, TEXT, "User-agent: *\nAllow: /\nSitemap: " + origin + "/sitemap.xml\n"


def salla_urls():
    origin = "https://" + SALLA_A
    return [origin + "/mv-%s/p%d" % (slug, 3001 + i) for i, slug in enumerate(("base", "scent", "sahar"))]


def zid_urls():
    origin = "https://" + ZID_A
    return [origin + "/products/sv-%s" % slug for slug in ("a-base", "b-scent", "c-rimal")]


def _salla_host(d09, names, rank):
    ts = _ts()
    origin = "https://" + SALLA_A
    child = origin + "/sitemap_products_1.xml"
    routes = {origin + "/robots.txt": _robots(origin),
              origin + "/sitemap.xml": (200, XML, ts._index([child])),
              child: (200, XML, ts._urlset(salla_urls()))}
    for url, name in zip(salla_urls(), names):
        node = dict(ts.FERN_NODE, name=name, brand={"@type": "Brand", "name": SALLA_BRAND})
        ld = dict(ts.FERN_LD)
        ld["@graph"] = [ts.SITE_NODE, node]
        routes[url] = (200, HTML, ts._page(ld=ld))
    row = d09._merchant(SALLA_A, mechanism="salla_pages", currency_hint="SAR", entry_currency="SAR", country="SA",
                        tier="gcc", rank=rank)
    return [row], routes


def _zid_host(d09, names, rank):
    tz = _tz()
    origin = "https://" + ZID_A
    child = origin + "/sitemaps/products-1.xml"
    routes = {origin + "/robots.txt": _robots(origin),
              origin + "/sitemap.xml": (200, XML, tz._index([child])),
              child: (200, XML, tz._urlset(zid_urls()))}
    for url, name in zip(zid_urls(), names):
        node = dict(tz.CEDAR_NODE, name=name, brand={"@type": "Brand", "name": ZID_BRAND})
        routes[url] = (200, HTML, tz._page(node=node))
    row = d09._merchant(ZID_A, mechanism="zid", currency_hint="SAR", entry_currency="SAR", country="SA", tier="gcc",
                        rank=rank)
    return [row], routes


def _join(*parts):
    merchants, routes = [], {}
    for m, r in parts:
        merchants.extend(m)
        routes.update(r)
    return merchants, routes


def _world(d09):
    shop = [_shop(d09, i, t) for i, t in enumerate((S0, S1, S2, S3, S4, S5, S6, S7, S8))]
    woo = [_woo(d09, 0, W0, ["Perfume"]), _woo(d09, 1, W1), _woo(d09, 2, W2)]
    rules_off = [_shop(d09, 20, R0), _shop(d09, 22, R2)]
    return _join(_shop_host(d09, SHOP_A, shop, 1), _woo_host(d09, WOO_A, woo, 2),
                 _salla_host(d09, (A0, A1, A2), 3), _zid_host(d09, (Z0, Z1, Z2), 4),
                 _shop_host(d09, SHOP_R, rules_off, 5))


def _small_world(d09):
    """One Shopify host of the list: the signal, a words product and an Arabic-sized shop product."""
    return _join(_shop_host(d09, SHOP_A, [_shop(d09, 0, S0), _shop(d09, 1, S1), _shop(d09, 3, S3)], 1))


def _shops_json(hosts=(SHOP_A, WOO_A, SALLA_A, ZID_A), rules_off=(SHOP_R,), exclude=tuple(WORLD_EXCLUDE)):
    return {"about": "Invented list for a test.", "hosts": list(hosts), "rules_off": list(rules_off),
            "exclude_words": list(exclude)}


# ------------------------------------------------------------------------------------------------------------------
# the run and its readers (none of them asserts)
# ------------------------------------------------------------------------------------------------------------------

class _Run:
    def __init__(self, rc, report, records, rig, written_after):
        self.rc, self.report, self.records, self.rig = rc, report, records, rig
        self.written_after = written_after
        # copies taken when the run ends: a later run under the same monkeypatch wraps the polite client once
        # more, and the earlier rig's own lists then grow with the later run's construction arguments
        self.snap = {"requests": list(rig.urls()), "events": list(rig.events), "sleeps": list(rig.sleeps),
                     "pf_kwargs": list(rig.pf_kwargs)}

    def unit(self):
        return [(lv, msg) for name, lv, msg in self.records if msg.startswith(UNIT)]

    def rest(self):
        return [r for r in self.records if not r[2].startswith(UNIT)]

    def rows(self):
        return [self.rig.client.rows(t) for t in TABLES]

    def urls(self):
        return self.snap["requests"]


def _walk(monkeypatch, tmp_path, caplog, world, perf=None, main=APPLY, name="perf.json", shops=None, raw=None,
          extra=(), reads=None):
    """One full walker run (``main``) over ``world``: the main switch at ``main``, both extra readers at apply, the
    unit's switch at ``perf`` (None: unset), no page cap, no currency probe. ``shops`` (a dict, written as JSON) or
    ``raw`` (text) is the shop list file the walker is pointed at (only through its own PERFUME_SHOPS_FILE name);
    neither: the walker is not pointed anywhere. ``extra``: (name, value) pairs of other switches."""
    d09 = _d09()
    common, fw = d09._mods()
    merchants, routes = world
    _belt(monkeypatch)
    d09._set(monkeypatch, PAGES_KNOB, None)
    d09._set(monkeypatch, PROBES_KNOB, NO_PROBES)
    d09._set(monkeypatch, SALLA_FLAG, APPLY)
    d09._set(monkeypatch, ZID_FLAG, APPLY)
    d09._set(monkeypatch, PERF_FLAG, perf)
    for flag, value in extra:
        d09._set(monkeypatch, flag, value)
    if shops is not None or raw is not None:
        _need(fw, "PERFUME_SHOPS_FILE")
        path = Path(tmp_path) / ("shops_" + name)
        if raw is not None:
            path.write_text(raw, encoding="utf-8")
        elif shops != "missing":
            path.write_text(json.dumps(shops), encoding="utf-8")
        monkeypatch.setattr(fw, "PERFUME_SHOPS_FILE", str(path))
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    caplog.set_level(INFO)
    start = len(caplog.records)
    at_write = []
    real_write = common.write_report

    def write_spy(path, report):
        at_write.append(len(caplog.records))
        return real_write(path, report)

    monkeypatch.setattr(common, "write_report", write_spy)
    rep = Path(tmp_path) / name
    if reads is not None:
        del reads[:]
    rc = d09._run(fw, main, monkeypatch, ["--report", str(rep)])
    raw_records = caplog.records[start:]
    records = [(r.name, r.levelno, r.getMessage()) for r in raw_records if r.name in LOGGERS]
    written = None
    if at_write:
        written = sum(1 for r in caplog.records[start:at_write[0]] if r.name in LOGGERS)
    report = d09._report(rep) if rep.is_file() else None
    return _Run(rc, report, records, rig, written)


def _same_rig(a, b):
    """Every request, every client event, every sleep and the polite client's construction arguments of two
    runs, and their rows: (field, equal) pairs."""
    return [(field, a.snap[field] == b.snap[field]) for field in ("requests", "events", "sleeps", "pf_kwargs")] + [
        ("rows", a.rows() == b.rows())]


def _host_line(host, pages, products, kept, offers, nf, counterfeit=0, accessory=0):
    return HOST_LINE_FMT % (PREFIX, host, "ok", pages, products, kept, offers, 0, 0, 0, nf, counterfeit,
                            accessory, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def _perf_line(host, words=0, shop=0, no_size=0, excluded=0, other_category=0, ar_size=0, error=0):
    return HOST_FMT % (PREFIX, host, words, shop, no_size, excluded, other_category, ar_size, error)


def _sample(host, rule, title):
    return SAMPLE_FMT % (PREFIX, host, rule, title)


def _projection(run):
    """The rows as (merchant, brand, name, size) per offer, and (brand, name, size) per variant: sorted."""
    products, variants, offers = run.rows()
    names = {p["id"]: (p["brand"], p["name"]) for p in products}
    by_vid = {v["id"]: v for v in variants}
    vs = sorted((names.get(v["product_id"], ("?", "?")) + (v["size_ml"],) for v in variants), key=repr)
    os_ = sorted(((o["merchant_id"],) + names.get(by_vid.get(o["variant_id"], {}).get("product_id"), ("?", "?"))
                  + (o["size_ml"], o["list_vs_sale"]) for o in offers), key=repr)
    return vs, os_


# ------------------------------------------------------------------------------------------------------------------
# literals derived from base's code by reading (the off run of the world)
# ------------------------------------------------------------------------------------------------------------------

def _off_records(main_word):
    """Every record of the world's run with the unit's switch off (main switch dry: no write): the mode line;
    per host its line (each extra reader's own line before its host line); the totals (kb_seed_common)."""
    return [
        (WALKER_LOGGER, INFO, "%s mode=%s" % (PREFIX, main_word)),
        (WALKER_LOGGER, INFO, _host_line(SHOP_A, 1, 9, 1, 1, 8)),
        (WALKER_LOGGER, INFO, _host_line(WOO_A, 1, 3, 1, 1, 2)),
        (WALKER_LOGGER, INFO, _host_line(SHOP_R, 1, 2, 1, 1, 1)),
        (WALKER_LOGGER, INFO, SALLA_LINE_FMT % (PREFIX, SALLA_A, 6, 2, 3, 3, 0, 0, 0, 0, 2, 0, 0)),
        (WALKER_LOGGER, INFO, _host_line(SALLA_A, 3, 3, 1, 2, 2)),
        (WALKER_LOGGER, INFO, ZID_LINE_FMT % (PREFIX, ZID_A, 6, 2, 3, 3, 0, 0, 0, 2, 0, 0)),
        (WALKER_LOGGER, INFO, _host_line(ZID_A, 3, 3, 1, 2, 2)),
        (COMMON_LOGGER, INFO, "%s totals juices=5 multi_merchant=0 ok=5" % PREFIX),
    ]


#: (brand, name, size) of every variant row of the off run (apply), sorted as _projection sorts
OFF_VARIANTS = sorted([(SHOP_BRAND, S0, 100), (WOO_BRAND, W0, 75), (SALLA_BRAND, A0, 100), (ZID_BRAND, Z0, 100),
                       (SHOP_BRAND, R2, None)], key=repr)
#: (merchant, brand, name, size, kind) of every offer row of the off run (apply)
OFF_OFFERS = sorted([(SHOP_A, SHOP_BRAND, S0, 100, "unknown"), (WOO_A, WOO_BRAND, W0, 75, "unknown"),
                     (SALLA_A, SALLA_BRAND, A0, 100, "sale"), (SALLA_A, SALLA_BRAND, A0, 100, "list"),
                     (ZID_A, ZID_BRAND, Z0, 100, "sale"), (ZID_A, ZID_BRAND, Z0, 100, "list"),
                     (SHOP_R, SHOP_BRAND, R2, None, "unknown")], key=repr)
#: the same for the apply run of the unit: the off rows, the accepted products, the Arabic sizes
APPLY_VARIANTS = sorted([(SHOP_BRAND, S0, 100), (SHOP_BRAND, S1, None), (SHOP_BRAND, S2, 100), (SHOP_BRAND, S3, 50),
                         (WOO_BRAND, W0, 75), (WOO_BRAND, W1, None), (WOO_BRAND, W2, 75),
                         (SALLA_BRAND, A0, 100), (SALLA_BRAND, A1, None), (SALLA_BRAND, A2, 100),
                         (ZID_BRAND, Z0, 100), (ZID_BRAND, Z1, None), (ZID_BRAND, Z2, 30),
                         (SHOP_BRAND, R2, 50)], key=repr)
APPLY_OFFERS = sorted([(SHOP_A, SHOP_BRAND, t, ml, "unknown") for t, ml in ((S0, 100), (S1, None), (S2, 100),
                                                                            (S3, 50))]
                      + [(WOO_A, WOO_BRAND, t, ml, "unknown") for t, ml in ((W0, 75), (W1, None), (W2, 75))]
                      + [(SALLA_A, SALLA_BRAND, t, ml, k) for t, ml in ((A0, 100), (A1, None), (A2, 100))
                         for k in ("sale", "list")]
                      + [(ZID_A, ZID_BRAND, t, ml, k) for t, ml in ((Z0, 100), (Z1, None), (Z2, 30))
                         for k in ("sale", "list")]
                      + [(SHOP_R, SHOP_BRAND, R2, 50, "unknown")], key=repr)


def _off_entry(entry):
    """The report entry fields the rows pin (the readers' own count keys are compared between runs, not here)."""
    return (entry["host"], entry["reason"], entry["pages"], entry["products"], entry["kept"], entry["offers"],
            entry["counts"].get("non_fragrance", 0), entry["counts"].get("counterfeit", 0),
            entry["counts"].get("accessory", 0), [s["title"] for s in entry["samples"]])


OFF_ENTRIES = [(SHOP_A, "ok", 1, 9, 1, 1, 8, 0, 0, [S0]), (WOO_A, "ok", 1, 3, 1, 1, 2, 0, 0, [W0]),
               (SHOP_R, "ok", 1, 2, 1, 1, 1, 0, 0, [R2]),
               (SALLA_A, "ok", 3, 3, 1, 2, 2, 0, 0, [A0]), (ZID_A, "ok", 3, 3, 1, 2, 2, 0, 0, [Z0])]

#: the dry run's unit records (after the list line), in order
DRY_HOST_RECORDS = [
    (INFO, _perf_line(SHOP_A, words=3, shop=2, no_size=1, excluded=1, other_category=1, ar_size=1)),
    (INFO, _sample(SHOP_A, "words", S1)), (INFO, _sample(SHOP_A, "shop", S2)), (INFO, _sample(SHOP_A, "shop", S3)),
    (INFO, _sample(SHOP_A, "excluded", S4)), (INFO, _sample(SHOP_A, "no_size", S5)),
    (INFO, _sample(SHOP_A, "words", S7)), (INFO, _sample(SHOP_A, "words", S8)),
    (INFO, _perf_line(WOO_A, words=1, shop=1, ar_size=1)),
    (INFO, _sample(WOO_A, "words", W1)), (INFO, _sample(WOO_A, "shop", W2)),
    (INFO, _perf_line(SHOP_R)),
    (INFO, _perf_line(SALLA_A, words=1, shop=1, ar_size=1)),
    (INFO, _sample(SALLA_A, "words", A1)), (INFO, _sample(SALLA_A, "shop", A2)),
    (INFO, _perf_line(ZID_A, words=1, shop=1, ar_size=1)),
    (INFO, _sample(ZID_A, "words", Z1)), (INFO, _sample(ZID_A, "shop", Z2)),
]
DRY_TOTAL = (INFO, TOTAL_FMT % (PREFIX, 6, 5, 1, 1, 1, 4, 0))


def _list_record(fw, mode, hosts=4, rules_off=1, exclude=3):
    return (INFO, LIST_FMT % (PREFIX, mode, hosts, fw.PERFUME_SHOPS_HOSTS, rules_off, fw.PERFUME_SHOPS_RULES_OFF,
                              exclude, fw.PERFUME_SHOPS_EXCLUDE_WORDS))


# ------------------------------------------------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_perf_c01_switch_off_is_base(monkeypatch, tmp_path, caplog):
    """Point 10 (i): the switch unset on one run of a Shopify host, a Woo host, a second Shopify host (rules_off),
    a Salla host and a Zid host (the walker's order: the Bahrain tier by rank, then the Gulf tier): every record
    (main switch dry, nothing written), the readers' requests, the report's pinned fields, and (main switch apply)
    every row, equal the literals derived from base's code."""
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), main=DRY, name="c01_dry.json")
    assert run.rc == 0, "c01: main returned %s" % run.rc
    assert run.records == _off_records("dry"), "c01: the records differ from base's (%d records)" % len(
        run.records)
    salla_paths = [u for u in run.urls() if SALLA_A in u]
    want = ["https://%s/robots.txt" % SALLA_A, "https://%s/sitemap.xml" % SALLA_A,
            "https://%s/sitemap_products_1.xml" % SALLA_A] + salla_urls()
    assert salla_paths == want, "c01: the Salla requests differ (%d)" % len(salla_paths)
    zid_paths = [u for u in run.urls() if ZID_A in u]
    want = ["https://%s/robots.txt" % ZID_A, "https://%s/sitemap.xml" % ZID_A,
            "https://%s/sitemaps/products-1.xml" % ZID_A] + zid_urls()
    assert zid_paths == want, "c01: the Zid requests differ (%d)" % len(zid_paths)
    entries = [_off_entry(e) for e in run.report["hosts"]]
    assert entries == OFF_ENTRIES, "c01: the report's host entries differ"
    assert all(sorted(e) == ["counts", "host", "kept", "notes", "offers", "pages", "products", "reason", "samples"]
               for e in run.report["hosts"]), "c01: a report entry has other keys"
    assert run.rows() == [[], [], []], "c01: the dry run wrote rows"
    rows = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), main=APPLY, name="c01_apply.json")
    vs, os_ = _projection(rows)
    assert vs == OFF_VARIANTS, "c01: the variant rows differ (%d)" % len(vs)
    assert os_ == OFF_OFFERS, "c01: the offer rows differ (%d)" % len(os_)
    assert [r for r in rows.records if r[2].startswith(UNIT)] == [], "c01: a record of the unit"


def test_rdr_perf_c02_off_spellings_equal_unset(monkeypatch, tmp_path, caplog):
    """R2: blank, false, 0, the word dry and garbage are off: the run equals the unset run in every record,
    request, client event, sleep, row and the report."""
    base = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), name="c02_unset.json")
    for n, value in enumerate(("", "false", "0", "dry", "garbage", " OFF ")):
        run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=value, name="c02_%d.json" % n)
        assert run.records == base.records, "c02: spelling %d: the records differ" % n
        bad = [field for field, same in _same_rig(run, base) if not same]
        assert bad == [], "c02: spelling %d differs in %s" % (n, bad)
        assert run.report == base.report and run.rc == 0, "c02: spelling %d: the report differs" % n


# ------------------------------------------------------------------------------------------------------------------
# RED rows: the relay's point 10
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_perf_r01_names_and_values():
    """R1: every new name of the walker and its value; HostWalk's four attributes and their start values."""
    common, fw = _mods()
    _unit_names(fw)
    assert fw.PERFUME_TEST_FLAG == PERF_FLAG, "r01: PERFUME_TEST_FLAG"
    assert fw.PERFUME_SHOPS_FILE == "data/perfume_shops.json", "r01: PERFUME_SHOPS_FILE"
    assert fw.PERFUME_SHOPS_HOSTS == 50, "r01: PERFUME_SHOPS_HOSTS"
    assert fw.PERFUME_SHOPS_RULES_OFF == 2, "r01: PERFUME_SHOPS_RULES_OFF"
    pin = fw.PERFUME_SHOPS_EXCLUDE_WORDS
    assert isinstance(pin, int) and not isinstance(pin, bool) and pin >= 51, "r01: PERFUME_SHOPS_EXCLUDE_WORDS"
    assert fw.PERF_LOG_KEYS == LOG_KEYS, "r01: PERF_LOG_KEYS"
    assert (fw.PERF_SIZE_MIN, fw.PERF_SIZE_MAX) == (5, 150), "r01: PERF_SIZE_MIN, PERF_SIZE_MAX"
    assert fw.PERF_SAMPLE_CAPS == SAMPLE_CAPS and sum(SAMPLE_CAPS.values()) == 16, "r01: PERF_SAMPLE_CAPS"
    assert fw.PERF_TITLE_CUT == 80, "r01: PERF_TITLE_CUT"
    import dataclasses

    assert dataclasses.is_dataclass(fw.PerfumeShops), "r01: PerfumeShops is not a dataclass"
    fields = [f.name for f in dataclasses.fields(fw.PerfumeShops)]
    assert fields == ["hosts", "rules_off", "exclude"], "r01: PerfumeShops fields %s" % fields
    shops = _shops(fw, hosts=[SHOP_A])
    frozen = False
    try:
        shops.hosts = frozenset()
    except dataclasses.FrozenInstanceError:
        frozen = True
    assert frozen, "r01: PerfumeShops is not frozen"
    walk = fw.HostWalk({"host": SHOP_A}, {})
    for name, want in (("perf_mode", common.MODE_OFF), ("perf_shops", None), ("perf", {}), ("perf_samples", [])):
        assert hasattr(walk, name), "r01: HostWalk has no %s" % name
        assert getattr(walk, name) == want, "r01: HostWalk.%s starts as %r" % (name, getattr(walk, name))
    other = fw.HostWalk({"host": SHOP_A}, {})
    assert other.perf is not walk.perf and other.perf_samples is not walk.perf_samples, "r01: shared containers"


def test_rdr_perf_r02_one_switch_read_per_run_and_mode_table(monkeypatch, tmp_path, caplog):
    """R2: perfume_test_mode() is common.run_mode of the switch (the mode table); one run reads the switch once,
    whatever its value and the number of hosts and products (a recorder of lookups, as CAT-1's r14)."""
    common, fw = _mods()
    _unit_names(fw)
    for value, want in MODE_TABLE:
        _d09()._set(monkeypatch, PERF_FLAG, value)
        got = fw.perfume_test_mode()
        assert got == want, "r02: mode of spelling %r is %s" % (value, got)
    env_class = type(os.environ)
    real = env_class.__getitem__
    seen = []

    def getitem(self, name):
        if name == PERF_FLAG:
            seen.append(name)
        return real(self, name)

    monkeypatch.setattr(env_class, "__getitem__", getitem)
    os.getenv(PERF_FLAG)
    assert len(seen) == 1, "r02: the recorder does not see os.getenv (%d)" % len(seen)
    for n, value in enumerate((None, DRY, APPLY, "garbage")):
        shops = _shops_json() if value in (DRY, APPLY) else None
        _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=value, name="r02_%d.json" % n, shops=shops,
              reads=seen)
        assert len(seen) == 1, "r02: value %d: %d lookups of the switch in one run, want 1" % (n, len(seen))


def test_rdr_perf_r03_off_opens_no_file_and_calls_no_gate(monkeypatch, tmp_path, caplog):
    """R2, off: the loader is never called, the gate's scan and normalize are never called by the unit, and
    _arabic_ml never runs; the same world in dry calls each."""
    common, fw = _mods()
    _unit_names(fw)
    calls = {"loader": 0, "arabic": 0}
    real_loader, real_arabic = fw.perfume_shops, fw._arabic_ml

    def loader():
        calls["loader"] += 1
        return real_loader()

    def arabic(text):
        calls["arabic"] += 1
        return real_arabic(text)

    monkeypatch.setattr(fw, "perfume_shops", loader)
    monkeypatch.setattr(fw, "_arabic_ml", arabic)
    gate = _Gate()
    real_scan, real_norm = _cg().scan, _cg().normalize
    monkeypatch.setattr(_cg(), "scan", lambda texts: (gate.scans.append(list(texts)), real_scan(texts))[1])
    monkeypatch.setattr(_cg(), "normalize", lambda text: (gate.norms.append(text), real_norm(text))[1])
    _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf="garbage", name="r03_off.json",
          shops=_shops_json())
    assert calls == {"loader": 0, "arabic": 0}, "r03: off: loader %d, arabic %d" % (calls["loader"],
                                                                                   calls["arabic"])
    assert gate.scans == [] and gate.norms == [], "r03: off: %d scans, %d normalize calls" % (
        len(gate.scans), len(gate.norms))
    _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=DRY, name="r03_dry.json", shops=_shops_json())
    assert calls["loader"] == 1, "r03: dry: %d loader calls, want 1" % calls["loader"]
    assert gate.scans and gate.norms, "r03: dry: the gate was not asked"


def test_rdr_perf_r04_dry_differs_only_by_the_unit_records(monkeypatch, tmp_path, caplog):
    """Point 10 (ii): the dry mode on the world equals the off run but for the unit's records (requests, client
    events, sleeps, rows, the report, every other record); the unit's records are the list line, a line per host
    with its integers, the samples within their bounds and the total line."""
    common, fw = _mods()
    _unit_names(fw)
    off = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), name="r04_off.json")
    dry = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=DRY, name="r04_dry.json", shops=_shops_json())
    assert dry.rc == 0, "r04: main returned %s" % dry.rc
    assert dry.rest() == off.records, "r04: a record other than the unit's differs"
    bad = [field for field, same in _same_rig(dry, off) if not same]
    assert bad == [], "r04: the dry run differs in %s" % bad
    assert dry.report == off.report, "r04: the report differs"
    want = [_list_record(fw, "dry")] + DRY_HOST_RECORDS + [DRY_TOTAL]
    assert dry.unit() == want, "r04: the unit's records differ (%d, want %d)" % (len(dry.unit()), len(want))
    per_host = {}
    for lv, msg in dry.unit():
        if msg.startswith(PREFIX + " perf_sample "):
            host = msg.split(" host=", 1)[1].split(" ", 1)[0]
            per_host[host] = per_host.get(host, 0) + 1
    assert all(n <= 12 for n in per_host.values()), "r04: more than 12 samples on a host"


def test_rdr_perf_r05_apply_rows_guards_and_counts(monkeypatch, tmp_path, caplog):
    """Point 10 (iii): apply. A product of rule words and one of rule shop reach the rows with brand, size and
    offer on each mapper; the excluded one, the one with no size, the one with a word of another category and the
    one of the rules_off host do not; accepted products the counterfeit and the accessory guard refuse are counted
    there; each host line's non_fragrance is the off run's minus words plus shop; no sample line."""
    common, fw = _mods()
    _unit_names(fw)
    off = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), name="r05_off.json")
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=APPLY, name="r05_apply.json",
                shops=_shops_json())
    assert run.rc == 0, "r05: main returned %s" % run.rc
    vs, os_ = _projection(run)
    assert vs == APPLY_VARIANTS, "r05: the variant rows differ (%d, want %d)" % (len(vs), len(APPLY_VARIANTS))
    assert os_ == APPLY_OFFERS, "r05: the offer rows differ (%d, want %d)" % (len(os_), len(APPLY_OFFERS))
    names = [p["name"] for p in run.rig.client.rows("kb_products")]
    for title in (S4, S5, S6, S7, S8, R0):
        assert title not in names, "r05: a refused product reached the rows"
    entries = {e["host"]: e for e in run.report["hosts"]}
    shop = entries[SHOP_A]["counts"]
    assert (shop.get("non_fragrance"), shop.get("counterfeit"), shop.get("accessory")) == (3, 1, 1), (
        "r05: the Shopify host's counts differ")
    perf = {SHOP_A: 5, WOO_A: 2, SALLA_A: 2, ZID_A: 2, SHOP_R: 0}
    for e in off.report["hosts"]:
        got = entries[e["host"]]["counts"].get("non_fragrance", 0)
        assert got == e["counts"].get("non_fragrance", 0) - perf[e["host"]], "r05: a host's non_fragrance"
        assert not any(k in entries[e["host"]]["counts"] for k in LOG_KEYS), "r05: a unit count in the report"
    unit = run.unit()
    assert unit[0] == _list_record(fw, "apply"), "r05: the list line"
    assert not [m for lv, m in unit if m.startswith(PREFIX + " perf_sample ")], "r05: a sample line in apply"
    assert (INFO, _perf_line(SHOP_A, words=3, shop=2, no_size=1, excluded=1, other_category=1, ar_size=1)) in unit, (
        "r05: the Shopify host's perf line")
    assert unit[-1] == DRY_TOTAL, "r05: the total line"


def test_rdr_perf_r06_arabic_unit_table():
    """R8: _arabic_ml as a table: both spellings, the three digit sets, glued, a space, a hyphen, the smallest of
    several, not inside a longer word, no decimal, no fifth digit, a non-str."""
    common, fw = _mods()
    f = _need(fw, "_arabic_ml")
    table = [
        ("Quenvara 100 " + ML_SHORT, 100), ("Quenvara 100" + ML_SHORT, 100), ("Quenvara 100 " + ML_LONG, 100),
        ("Quenvara 100" + ML_LONG, 100), ("100-" + ML_SHORT, 100), ("100 - " + ML_LONG, 100),
        (AI_100 + " " + ML_SHORT, 100), (EAI_50 + ML_LONG, 50), ("\u06f1\u06f2\u06f5 " + ML_SHORT, 125),
        ("30 " + ML_SHORT + " 100 " + ML_LONG, 30), ("100 " + ML_SHORT + " " + EAI_50 + " " + ML_SHORT, 50),
        ("100 " + ML_SHORT + "x", 100), ("x100 " + ML_SHORT, 100), ("0 " + ML_SHORT, 0), ("9999 " + ML_SHORT, 9999),
        ("100 " + ML_SHORT + "\u0627", None), ("100 " + ML_LONG + "\u0648\u0646", None),
        ("100 " + ML_SHORT + "\u060c", 100), ("30 " + ML_SHORT + "\u060c 50 " + ML_SHORT + "\u06d4", 30),
        ("100 " + ML_SHORT + "\u0661", None),
        ("2.5 " + ML_SHORT, None), ("2\u066b5 " + ML_SHORT, None), ("2\u060c5 " + ML_SHORT, None),
        ("1,000 " + ML_SHORT, None),
        ("1\u066c000 " + ML_SHORT, None), ("12345 " + ML_SHORT, None), (ML_SHORT + " 100", None),
        ("100ml", None), ("Quenvara", None), ("", None), (None, None), (100, None),
    ]
    for n, (text, want) in enumerate(table):
        got = f(text)
        assert got == want and (want is None or type(got) is int), "r06: case %d gives %r, want %r" % (n, got, want)


def test_rdr_perf_r07_size_helper_over_the_modes(monkeypatch):
    """R9: _size_ml: off and dry return today's value and never call _arabic_ml; apply returns today's value where
    it exists, else the Arabic reading; a walk of None is today's call; a fault of the Arabic reading is counted
    error and gives None. _strict_sizes takes the walk as a third, optional parameter."""
    common, fw = _mods()
    _unit_names(fw)
    from app.services import price_service as ps

    real = fw._arabic_ml
    calls = []

    def counted(text):
        calls.append(text)
        return real(text)

    monkeypatch.setattr(fw, "_arabic_ml", counted)
    texts = ("Quenvara 100ml", "Quenvara 50 " + ML_SHORT, "Quenvara 3.4 oz", "Quenvara", "", None,
             "Quenvara 30ml 50 " + ML_SHORT)
    for mode in ("off", "dry"):
        walk = _hw(fw, SHOP_A, mode)
        for n, text in enumerate(texts):
            got = fw._size_ml(walk, text)
            assert got == ps.extract_size_ml_any(text), "r07: %s case %d differs from today's" % (mode, n)
        assert calls == [], "r07: %s called the Arabic reading %d times" % (mode, len(calls))
    for n, text in enumerate(texts):
        assert fw._size_ml(None, text) == ps.extract_size_ml_any(text), "r07: no walk, case %d" % n
    assert calls == [], "r07: a walk of None called the Arabic reading"
    walk = _hw(fw, SHOP_A, "apply")
    want = (100, 50, ps.extract_size_ml_any("Quenvara 3.4 oz"), None, None, None, 30)
    for n, (text, w) in enumerate(zip(texts, want)):
        assert fw._size_ml(walk, text) == w, "r07: apply case %d" % n
    assert len(calls) == 4, "r07: apply called the Arabic reading %d times, want 4" % len(calls)
    assert walk.perf == {}, "r07: apply counted %s" % walk.perf

    def broken(text):
        raise RuntimeError("invented")

    monkeypatch.setattr(fw, "_arabic_ml", broken)
    assert fw._size_ml(walk, "Quenvara 50 " + ML_SHORT) is None, "r07: a fault gave a size"
    assert walk.perf == {"error": 1}, "r07: a fault counted %s" % walk.perf
    import inspect

    params = inspect.signature(fw._strict_sizes).parameters
    assert list(params) == ["title", "variants", "walk"], "r07: _strict_sizes parameters %s" % list(params)
    assert params["walk"].default is None, "r07: _strict_sizes walk default"
    monkeypatch.setattr(fw, "_arabic_ml", real)
    variants = [{"title": "30 " + ML_SHORT}, {"title": "50 " + ML_LONG}]
    assert fw._strict_sizes("Quenvara", variants) == [None, None], "r07: two arguments differ from base"
    assert fw._strict_sizes("Quenvara", variants, _hw(fw, SHOP_A, "dry")) == [None, None], "r07: dry strict"
    assert fw._strict_sizes("Quenvara", variants, _hw(fw, SHOP_A, "apply")) == [30, 50], "r07: apply strict"
    one = [{"title": "Default Title"}]
    assert fw._strict_sizes("Quenvara 75 " + ML_SHORT, one, _hw(fw, SHOP_A, "apply")) == [75], (
        "r07: apply strict, the title of a one-variant product")


def test_rdr_perf_r08_apply_arabic_size_reaches_the_rows(monkeypatch, tmp_path, caplog):
    """Point 10 (iv): apply: a product whose size is written only with the Arabic unit gets that size in its
    variant and offer rows on the Shopify mapper (not strict, r05's world; strict here), the Woo mapper and both
    extra readers (r05's world); the off run of the strict world leaves those sizes empty."""
    common, fw = _mods()
    _unit_names(fw)
    d09 = _d09()
    strict_products = [_shop(d09, 0, "Quenvara Eau de Parfum", [_variant(0, "30 " + ML_SHORT),
                                                                _variant(1, "50 " + ML_LONG)]),
                       _shop(d09, 2, "Quenvara Extrait 75 " + ML_SHORT, [_variant(2)])]
    world = _join(_shop_host(d09, SHOP_S, strict_products, 1))
    world[1]["https://" + SHOP_S + "/meta.json"] = _hra()._meta()  # the strict mode's one meta read
    extra = ((STRICT_FLAG, DRY),)
    off = _walk(monkeypatch, tmp_path, caplog, world, name="r08_off.json", extra=extra,
                shops=_shops_json(hosts=(SHOP_S,), rules_off=()))
    run = _walk(monkeypatch, tmp_path, caplog, world, perf=APPLY, name="r08_apply.json", extra=extra,
                shops=_shops_json(hosts=(SHOP_S,), rules_off=()))
    sizes_off = sorted(repr(v["size_ml"]) for v in off.rig.client.rows("kb_variants"))
    sizes_on = sorted(v["size_ml"] for v in run.rig.client.rows("kb_variants"))
    assert sizes_off == ["None"], "r08: strict off sizes %s" % sizes_off
    assert sizes_on == [30, 50, 75], "r08: strict apply sizes %s" % sizes_on
    offer_sizes = sorted(o["size_ml"] for o in run.rig.client.rows("kb_offers"))
    assert offer_sizes == [30, 50, 75], "r08: strict apply offer sizes %s" % offer_sizes
    world = _walk(monkeypatch, tmp_path, caplog, _world(d09), perf=APPLY, name="r08_world.json",
                  shops=_shops_json())
    vs, os_ = _projection(world)
    for brand, title, ml in ((SHOP_BRAND, S3, 50), (WOO_BRAND, W2, 75), (SALLA_BRAND, A2, 100),
                             (ZID_BRAND, Z2, 30), (SHOP_BRAND, R2, 50)):
        assert (brand, title, ml) in vs, "r08: an Arabic-sized variant row is missing"
        assert any(o[1:4] == (brand, title, ml) for o in os_), "r08: an Arabic-sized offer row is missing"


@pytest.mark.parametrize("case", ["missing", "broken", "top_list", "hosts_not_list", "blank_host", "rules_off_int",
                                  "no_exclude", "exclude_empty_tokens"])
def test_rdr_perf_r09_file_faults(monkeypatch, tmp_path, caplog, case):
    """Point 10 (v), R3: a missing file, broken JSON, each wrong shape: ONE perf_list_skipped WARNING with the
    exception's type name, and the run equals the off run in every other record, request, row and the report."""
    common, fw = _mods()
    _unit_names(fw)
    good = _shops_json(hosts=(SHOP_A,), rules_off=())
    shapes = {
        "missing": ("missing", None, "FileNotFoundError"),
        "broken": (None, "{\"hosts\": [", "JSONDecodeError"),
        "top_list": ([SHOP_A], None, "ValueError"),
        "hosts_not_list": (dict(good, hosts=SHOP_A), None, "ValueError"),
        "blank_host": (dict(good, hosts=[SHOP_A, "  "]), None, "ValueError"),
        "rules_off_int": (dict(good, rules_off=[7]), None, "ValueError"),
        "no_exclude": ({k: v for k, v in good.items() if k != "exclude_words"}, None, "ValueError"),
        "exclude_empty_tokens": (dict(good, exclude_words=["candle", "-- //"]), None, "ValueError"),
    }
    shops, raw, type_name = shapes[case]
    off = _walk(monkeypatch, tmp_path, caplog, _small_world(_d09()), name="r09_off_%s.json" % case)
    run = _walk(monkeypatch, tmp_path, caplog, _small_world(_d09()), perf=APPLY, name="r09_%s.json" % case,
                shops=shops, raw=raw)
    assert run.unit() == [(WARNING, LIST_SKIPPED_FMT % (PREFIX, type_name))], "r09: %s: the unit's records" % case
    assert run.rest() == off.records, "r09: %s: another record differs" % case
    bad = [field for field, same in _same_rig(run, off) if not same]
    assert bad == [], "r09: %s: the run differs in %s" % (case, bad)
    assert run.report == off.report and run.rc == 0, "r09: %s: the report differs" % case


def test_rdr_perf_r23_empty_lexicon_runs_as_off(monkeypatch, tmp_path, caplog):
    """R3 (added after a review finding): the category gate answers an unreadable lexicon with an empty one and no
    exception, and both rules read another category's words from it; so the loader refuses an empty lexicon: ONE
    perf_list_skipped WARNING (ValueError) and the run equals the off run, in the dry and in the apply mode."""
    common, fw = _mods()
    _unit_names(fw)
    good = _shops_json(hosts=(SHOP_A,), rules_off=())
    nowhere = str(Path(tmp_path) / "no_lexicon.json")
    off = _walk(monkeypatch, tmp_path, caplog, _small_world(_d09()), name="r23_off.json")
    for mode in (DRY, APPLY):
        run = _walk(monkeypatch, tmp_path, caplog, _small_world(_d09()), perf=mode, name="r23_%s.json" % mode,
                    shops=good, extra=((LEXICON_KNOB, nowhere),))
        assert run.unit() == [(WARNING, LIST_SKIPPED_FMT % (PREFIX, "ValueError"))], "r23: %s: the records" % mode
        assert run.rest() == off.records, "r23: %s: another record differs" % mode
        bad = [field for field, same in _same_rig(run, off) if not same]
        assert bad == [], "r23: %s: the run differs in %s" % (mode, bad)
        assert run.report == off.report and run.rc == 0, "r23: %s: the report differs" % mode


# ------------------------------------------------------------------------------------------------------------------
# RED rows: the reading's points, one by one
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_perf_r10_guards_hook(monkeypatch):
    """R4: _perf_note runs only when today's signal is missing and the mode is not off; its answer decides the
    non_fragrance bump and the category count's note; an accepted product meets the counterfeit and the accessory
    guard."""
    common, fw = _mods()
    _unit_names(fw)
    asked = []
    answer = {"value": False}

    def note(walk, title, surface, product, kinds):
        asked.append((title, surface, product, kinds))
        return answer["value"]

    cat_notes = []
    monkeypatch.setattr(fw, "_perf_note", note)
    monkeypatch.setattr(fw, "_cat_note", lambda walk, why, *a: cat_notes.append(why))
    product = {"title": "x"}
    # off: never asked; the product dropped as today
    walk = _hw(fw, SHOP_A, "off")
    assert fw._guards(walk, "Quenvara Scent", "Quenvara Scent ", product=product, kinds=[""]) is False, "r10: off"
    assert asked == [] and walk.counts == {"non_fragrance": 1}, "r10: off asked %d, counts %s" % (len(asked),
                                                                                                  walk.counts)
    # the signal: never asked, in any mode
    for mode in ("off", "dry", "apply"):
        walk = _hw(fw, SHOP_A, mode)
        assert fw._guards(walk, S0, S0 + " ", product=product, kinds=[""]) is True, "r10: signal %s" % mode
    assert asked == [], "r10: the signal product was asked"
    # dry and apply: the answer decides
    for mode, value, want, counts in (("dry", False, False, {"non_fragrance": 1}),
                                      ("apply", False, False, {"non_fragrance": 1}),
                                      ("apply", True, True, {})):
        answer["value"] = value
        del asked[:]
        walk = _hw(fw, SHOP_A, mode)
        got = fw._guards(walk, "Quenvara Scent", "Quenvara Scent Gifts", product=product, kinds=["Gifts"])
        assert got is want and walk.counts == counts, "r10: %s answer %s gives %s %s" % (mode, value, got,
                                                                                          walk.counts)
        assert asked == [("Quenvara Scent", "Quenvara Scent Gifts", product, ["Gifts"])], "r10: the call's args"
    answer["value"] = True
    walk = _hw(fw, SHOP_A, "apply")
    assert fw._guards(walk, S7, S7 + " ") is False and walk.counts == {"counterfeit": 1}, "r10: counterfeit"
    walk = _hw(fw, SHOP_A, "apply")
    assert fw._guards(walk, S8, S8 + " ") is False and walk.counts == {"accessory": 1}, "r10: accessory"
    # the category count's note: none for an accepted product; one for a refused one
    del cat_notes[:]
    walk = _hw(fw, SHOP_A, "apply", cat_on=True)
    fw._guards(walk, "Quenvara Scent", "Quenvara Scent ")
    assert cat_notes == [], "r10: an accepted product got a category note"
    answer["value"] = False
    walk = _hw(fw, SHOP_A, "dry", cat_on=True)
    fw._guards(walk, "Quenvara Scent", "Quenvara Scent ")
    assert cat_notes == ["non_fragrance"], "r10: a refused product's category note %s" % cat_notes


def test_rdr_perf_r11_perf_note_counts_and_never_raises(monkeypatch):
    """R5: _perf_note counts the verdict (and ar_size for an Arabic shop size), returns True only in apply for
    words and shop, and never raises: a fault counts error, returns False and counts nothing else."""
    common, fw = _mods()
    _unit_names(fw)
    verdict = {"value": ("shop", True)}

    def stand_in(walk, title, surface, product, kinds):
        if isinstance(verdict["value"], Exception):
            raise verdict["value"]
        return verdict["value"]

    monkeypatch.setattr(fw, "_perf_verdict", stand_in)
    table = [
        ("dry", ("shop", True), False, {"shop": 1, "ar_size": 1}),
        ("apply", ("shop", True), True, {"shop": 1, "ar_size": 1}),
        ("apply", ("shop", False), True, {"shop": 1}),
        ("apply", ("words", False), True, {"words": 1}),
        ("dry", ("words", False), False, {"words": 1}),
        ("apply", ("no_size", False), False, {"no_size": 1}),
        ("apply", ("excluded", False), False, {"excluded": 1}),
        ("apply", ("other_category", False), False, {"other_category": 1}),
        ("apply", (None, False), False, {}),
        ("dry", (None, False), False, {}),
        ("apply", RuntimeError("invented"), False, {"error": 1}),
        ("dry", LookupError("invented"), False, {"error": 1}),
    ]
    for n, (mode, value, want, counts) in enumerate(table):
        verdict["value"] = value
        walk = _hw(fw, SHOP_A, mode, _shops(fw))
        got = fw._perf_note(walk, "Quenvara Scent", "Quenvara Scent ", None, None)
        assert got is want, "r11: case %d returns %r" % (n, got)
        assert walk.perf == counts, "r11: case %d counts %s" % (n, walk.perf)
        assert walk.counts == {}, "r11: case %d touched the host's counts" % n
        if mode == "apply":
            assert walk.perf_samples == [], "r11: case %d took a sample in apply" % n


def test_rdr_perf_r12_verdict_table(monkeypatch):
    """R6 on a stand-in gate: every branch (a) to (h) in its order; the two scans in their order; a rules_off host
    makes no scan and no normalize; the kinds of a three-argument call; an entry of several words; an entry inside
    a longer token or across two texts does not match."""
    common, fw = _mods()
    _unit_names(fw)
    gate = _gate(monkeypatch)
    shops = _shops(fw, hosts=[SHOP_A], rules_off=[SHOP_R], exclude=[("candle",), ("gift", "set")])

    def verdict(host, title, surface, product=None, kinds=None):
        del gate.scans[:]
        del gate.norms[:]
        walk = _hw(fw, host, "dry", shops)
        return fw._perf_verdict(walk, title, surface, product, kinds)

    # (a) rules_off: nothing else runs
    assert verdict(SHOP_R, "Quenvara Scent", "Quenvara Scent ") == (None, False), "r12: (a)"
    assert gate.scans == [] and gate.norms == [], "r12: (a) asked the gate"
    assert verdict(" PERF-SHOP-R.Example.Test ", "Quenvara Scent", "") == (None, False), "r12: (a) host fold"
    # (b) the kinds of a three-argument call: the surface after the title; else one empty kind
    assert verdict(OTHER_HOST, "Quenvara", "Quenvara Scent") == ("words", False), "r12: (b) kind from surface"
    assert gate.scans == [["Quenvara", "Scent"], ["Quenvara"]], "r12: (b) %d scans" % len(gate.scans)
    assert verdict(OTHER_HOST, "Quenvara", "Other Scent") == (None, False), "r12: (b) surface not after title"
    assert gate.scans == [["Quenvara", ""], ["Quenvara"]], "r12: (b) %d scans" % len(gate.scans)
    # (c) excluded: in the title, in one kind; several words; before any scan
    assert verdict(SHOP_A, "Quenvara Candle Scent", "", kinds=[]) == ("excluded", False), "r12: (c) title"
    assert gate.scans == [], "r12: (c) scanned before the exclusion"
    assert verdict(SHOP_A, "Quenvara Scent", "", kinds=["Big Gift Set"]) == ("excluded", False), "r12: (c) kind"
    assert verdict(SHOP_A, "Quenvara Gift", "", kinds=["Set Scent"]) == ("words", False), "r12: (c) across texts"
    assert verdict(SHOP_A, "Quenvara Gift Sunset Scent", "", kinds=[]) == ("words", False), "r12: (c) in a token"
    assert verdict(SHOP_A, "Quenvara Set Gift Scent", "", kinds=[]) == ("words", False), "r12: (c) order"
    # (d) two scans, title and str kinds then the title alone, always both
    assert verdict(OTHER_HOST, "Quenvara", "", kinds=["Scent", 7, None, "Gifts"]) == ("words", False), "r12: (d)"
    assert gate.scans == [["Quenvara", "Scent", "Gifts"], ["Quenvara"]], "r12: (d) %d scans" % len(gate.scans)
    # (e) words: a type word in the title or a kind; another category's word only in a kind does not stop it
    assert verdict(OTHER_HOST, "Quenvara Elixir", "", kinds=["Shampoo"]) == ("words", False), "r12: (e) kind word"
    assert verdict(SHOP_A, "Quenvara Scent 100ml", "", kinds=[]) == ("words", False), "r12: (e) before shop"
    # (g) the words test met and stopped by the title's own word of another category
    assert verdict(OTHER_HOST, "Quenvara Scent Shampoo", "", kinds=[]) == ("other_category", False), "r12: (g) a"
    # (f) shop: the size decides; Arabic flag
    assert verdict(SHOP_A, "Quenvara 100ml", "", kinds=[]) == ("shop", False), "r12: (f) Latin"
    assert verdict(SHOP_A, "Quenvara 50 " + ML_SHORT, "", kinds=[]) == ("shop", True), "r12: (f) Arabic"
    assert verdict(SHOP_A, "Quenvara", "", kinds=[]) == ("no_size", False), "r12: (f) no size"
    assert verdict(SHOP_A, "Quenvara 300ml", "", kinds=[]) == ("no_size", False), "r12: (f) out of range"
    product = {"variants": [{"title": "30ml"}]}
    assert verdict(SHOP_A, "Quenvara", "", product=product, kinds=[]) == ("shop", False), "r12: (f) variant"
    assert verdict(" Perf-Shop-A.EXAMPLE.test ", "Quenvara 100ml", "", kinds=[]) == ("shop", False), (
        "r12: (f) host fold")
    # (g) a shop host and another category's word in a kind
    assert verdict(SHOP_A, "Quenvara 100ml", "", kinds=["Lipstick"]) == ("other_category", False), "r12: (g) b"
    # (h) nothing
    assert verdict(OTHER_HOST, "Quenvara 100ml", "", kinds=[]) == (None, False), "r12: (h)"
    assert verdict(OTHER_HOST, "Quenvara Shampoo", "", kinds=[]) == (None, False), "r12: (h) other word only"
    assert gate.scans == [["Quenvara Shampoo"], ["Quenvara Shampoo"]], "r12: (h) %d scans" % len(gate.scans)


def test_rdr_perf_r13_verdict_with_the_real_gate(monkeypatch):
    """R6 with the gate's real scan and normalize and the lexicon as base holds it: an Arabic form word of the
    lexicon (today's signal misses it) is rule words; the same with an Arabic word of another category in the title
    is other_category; an Arabic exclusion entry matches."""
    common, fw = _mods()
    _unit_names(fw)
    monkeypatch.delenv(LEXICON_KNOB, raising=False)
    from scripts import seed_spec_spine as ssp

    title = "Quenvara " + AR_ITR
    assert not ssp._has_fragrance_signal(title), "r13: today's signal reads the Arabic word"
    cg = _cg()
    shops = _shops(fw, hosts=[SHOP_A], exclude=[tuple(cg.normalize(AR_INCENSE))])
    walk = _hw(fw, OTHER_HOST, "dry", shops)
    assert fw._perf_verdict(walk, title, title + " ", None, None) == ("words", False), "r13: the form word"
    walk = _hw(fw, OTHER_HOST, "dry", shops)
    got = fw._perf_verdict(walk, title + " " + AR_SHAMPOO, title + " " + AR_SHAMPOO, None, None)
    assert got == ("other_category", False), "r13: another category's word gives %s" % (got,)
    walk = _hw(fw, SHOP_A, "dry", shops)
    got = fw._perf_verdict(walk, title + " " + AR_INCENSE, "", None, [])
    assert got == ("excluded", False), "r13: the Arabic exclusion gives %s" % (got,)


def test_rdr_perf_r14_rule_size():
    """R7: the candidates (the title, then each variant title), the first in 5..150 decides, both ends in, the
    Arabic flag only for a size read by the Arabic unit alone."""
    common, fw = _mods()
    f = _need(fw, "_perf_rule_size")
    v = lambda *titles: {"variants": [{"title": t} for t in titles]}  # noqa: E731
    table = [
        (("Quenvara 100ml", None), (100, False)),
        (("Quenvara 50 " + ML_SHORT, None), (50, True)),
        (("Quenvara " + AI_100 + "ml", None), (100, False)),
        (("Quenvara 4ml", None), (None, False)), (("Quenvara 5ml", None), (5, False)),
        (("Quenvara 250ml", None), (None, False)), (("Quenvara 251ml", None), (None, False)),
        (("Quenvara 150ml", None), (150, False)), (("Quenvara 151ml", None), (None, False)),
        (("Quenvara 4 " + ML_SHORT, None), (None, False)), (("Quenvara 151 " + ML_SHORT, None), (None, False)),
        (("Quenvara 150 " + ML_SHORT, None), (150, True)),
        (("Quenvara 300ml", v("50ml")), (50, False)),
        (("Quenvara", v("30ml", "50ml")), (30, False)),
        (("Quenvara", v("Default Title", "30 " + ML_LONG)), (30, True)),
        (("Quenvara 300ml", v("2ml", "75 " + ML_SHORT, "100ml")), (75, True)),
        (("Quenvara 2ml 50 " + ML_SHORT, None), (None, False)),
        (("Quenvara 100ml 50 " + ML_SHORT, None), (100, False)),
        (("Quenvara", {"variants": [7, {"title": 9}, {"name": "30ml"}, {"title": "40ml"}]}), (40, False)),
        (("Quenvara", {"variants": "30ml"}), (None, False)),
        (("Quenvara", ["30ml"]), (None, False)),
        (("Quenvara 100ml", {"variants": [{"title": "30ml"}]}), (100, False)),
    ]
    for n, ((title, product), want) in enumerate(table):
        got = f(title, product)
        assert got == want, "r14: case %d gives %r, want %r" % (n, got, want)


def test_rdr_perf_r15_samples_and_title(monkeypatch):
    """R10: the caps per rule, first come in the walk's order, other_category never; none in apply; the title
    folded to one line (line breaks and tab a space, control and format characters dropped, one space per run),
    cut at 80 with a space at the end of the cut dropped; an empty result is written -."""
    common, fw = _mods()
    _unit_names(fw)
    t = fw._perf_title
    long_title = "x" * 79 + " " + "y" * 9
    table = [
        ("A\nB", "A B"), ("A\r\nB", "A B"), ("A\tB", "A B"), ("A\x0bB\x0cC", "A B C"), ("A\u0085B", "A B"),
        ("A\u2028B\u2029C", "A B C"), ("A\x00B\x1cC\x7f", "ABC"), ("A\u200bB\u200fC\ufeff", "ABC"),
        ("  A   B  ", "A B"), ("A \n\t B", "A B"), ("", "-"), ("\n\t\x00", "-"), (long_title, "x" * 79),
        ("z" * 85, "z" * 80), ("Quenvara " + AR_ITR, "Quenvara " + AR_ITR),
    ]
    for n, (title, want) in enumerate(table):
        assert t(title) == want, "r15: title case %d differs" % n
    seq = (["shop"] * 8 + ["words"] * 3 + ["no_size"] * 3 + ["excluded"] * 3 + ["other_category"] * 3)
    order = [seq[i] for i in (0, 8, 11, 14, 17, 1, 9, 12, 15, 18, 2, 10, 13, 16, 19, 3, 4, 5, 6, 7)]
    queue = list(order)
    monkeypatch.setattr(fw, "_perf_verdict", lambda *a: (queue.pop(0), False))
    walk = _hw(fw, SHOP_A, "dry", _shops(fw))
    for n in range(len(order)):
        fw._perf_note(walk, "T%02d\n" % n, "", None, None)
    want = [(rule, "T%02d" % n) for n, rule in enumerate(order)]
    kept, seen = [], {}
    for rule, title in want:
        if rule in SAMPLE_CAPS and seen.get(rule, 0) < SAMPLE_CAPS[rule]:
            seen[rule] = seen.get(rule, 0) + 1
            kept.append((rule, title))
    assert walk.perf_samples == kept, "r15: the samples differ (%d)" % len(walk.perf_samples)
    assert len(kept) == 13, "r15: the model keeps %d" % len(kept)
    queue[:] = list(order)
    walk = _hw(fw, SHOP_A, "apply", _shops(fw))
    for n in range(len(order)):
        fw._perf_note(walk, "T%02d" % n, "", None, None)
    assert walk.perf_samples == [], "r15: apply took %d samples" % len(walk.perf_samples)


def test_rdr_perf_r16_places_of_the_lines(monkeypatch, tmp_path, caplog):
    """R11: with the category count on, the record after each host's cat line is its perf line; with it off, the
    record after each host line; the samples right after; perf_total the last record, after the cat lines and
    before the report is written; the two fault lines (a fault of the per-host block, of the last line)."""
    common, fw = _mods()
    _unit_names(fw)
    for cat in (None, DRY):
        run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=DRY, name="r16_%s.json" % bool(cat),
                    shops=_shops_json(), extra=((CAT_FLAG, cat),))
        msgs = [m for _, _, m in run.records]
        for host in (SHOP_A, WOO_A, SALLA_A, ZID_A, SHOP_R):
            anchor = (PREFIX + " cat host=%s " % host) if cat else (PREFIX + " host=%s reason=" % host)
            at = [i for i, m in enumerate(msgs) if m.startswith(anchor)]
            assert len(at) == 1, "r16: cat %s: %d anchors for a host" % (bool(cat), len(at))
            after = msgs[at[0] + 1] if at[0] + 1 < len(msgs) else ""
            assert after.startswith(PREFIX + " perf host=%s " % host), "r16: cat %s: the perf line's place" % bool(
                cat)
            n = 2
            while at[0] + n < len(msgs) and msgs[at[0] + n].startswith(PREFIX + " perf_sample host=%s " % host):
                n += 1
            assert n - 2 == sum(1 for m in msgs if m.startswith(PREFIX + " perf_sample host=%s " % host)), (
                "r16: a sample stands apart from its host's line")
        assert msgs[-1].startswith(PREFIX + " perf_total "), "r16: cat %s: perf_total is not the last" % bool(cat)
        assert run.written_after == len(msgs), "r16: cat %s: a record after the report write" % bool(cat)
        if cat:
            last_cat = max(i for i, m in enumerate(msgs) if m.startswith((PREFIX + " cat_total ",
                                                                         PREFIX + " cat_kind ")))
            assert last_cat == len(msgs) - 2, "r16: perf_total does not follow the cat lines"
        else:
            assert msgs[-2].startswith(PREFIX + " totals "), "r16: perf_total does not follow the totals"
    # the faults: the per-host block and the last line
    monkeypatch.setattr(fw, "PERF_LOG_KEYS", _Bad())
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=DRY, name="r16_bad.json", shops=_shops_json())
    unit = run.unit()
    want = ([_list_record(fw, "dry")] + [(WARNING, SKIPPED_FMT % (PREFIX, h, "LookupError"))
                                         for h in (SHOP_A, WOO_A, SHOP_R, SALLA_A, ZID_A)]
            + [(WARNING, LINES_SKIPPED_FMT % (PREFIX, "LookupError"))])
    assert unit == want, "r16: the fault records differ (%d)" % len(unit)
    assert run.rc == 0 and run.report is not None, "r16: a fault ended the run"


def _walker_tree():
    return ast.parse((ROOT / "scripts" / "cron_feed_walker.py").read_text(encoding="utf-8"))


def _fmt(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def test_rdr_perf_r17_hygiene_census():
    """R11's hygiene, by ast over the walker: exactly one logger call carries each of the seven markers, with its
    method and exact format; no format of the unit holds another unit's marker; every logger call has a constant
    format, %s and %d only, no keyword, no f-string, no operator and no str/repr/format/join/dumps call among its
    arguments; the gate is imported inside functions only, never at module level."""
    tree = _walker_tree()
    calls = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger" and node.args):
            calls.append(node)
    for marker, method, fmt in UNIT_CALLS:
        hits = [c for c in calls if _fmt(c.args[0]) is not None and marker in _fmt(c.args[0])]
        assert len(hits) == 1, "r17: %d logger calls carry %r" % (len(hits), marker)
        assert hits[0].func.attr == method and _fmt(hits[0].args[0]) == fmt, "r17: the call of %r" % marker
        for word in MARKERS:
            assert word not in fmt, "r17: a format of the unit holds %r" % word
    for c in calls:
        f = _fmt(c.args[0])
        assert f is not None, "r17: a logger call's format is not a constant"
        assert not c.keywords, "r17: a logger call has a keyword"
        rest = f.replace("%s", "").replace("%d", "")
        assert "%" not in rest, "r17: a format holds another directive"
        for arg in c.args[1:]:
            for sub in ast.walk(arg):
                assert not isinstance(sub, (ast.JoinedStr, ast.BinOp)), "r17: an operator in a logger call"
                if isinstance(sub, ast.Call):
                    name = sub.func.id if isinstance(sub.func, ast.Name) else getattr(sub.func, "attr", "")
                    assert name not in ("str", "repr", "format", "join", "dumps"), "r17: %s() in a logger call" % name
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names]
            assert "category_gate" not in names and not any("category_gate" in n for n in names) and (
                not (isinstance(node, ast.ImportFrom) and node.module and "category_gate" in node.module)), (
                "r17: the gate imported at module level")
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for name in ("_perf_verdict", "perfume_shops"):
        assert name in funcs, "r17: no function %s" % name
        holds = [n for n in ast.walk(funcs[name]) if isinstance(n, ast.ImportFrom) and n.module == "app.services"
                 and any(a.name == "category_gate" for a in n.names)]
        assert len(holds) == 1, "r17: %s imports the gate %d times" % (name, len(holds))
    for name in ("perfume_test_mode", "_perf_note", "_size_ml", "_arabic_ml", "_perf_title", "_log_perf",
                 "_perf_rule_size", "_guards", "_run"):
        assert name in funcs, "r17: no function %s" % name
        holds = [n for n in ast.walk(funcs[name]) if isinstance(n, (ast.Import, ast.ImportFrom))
                 and any("category_gate" in a.name for a in n.names)]
        assert holds == [], "r17: %s imports the gate" % name


def test_rdr_perf_r18_the_committed_list_through_the_loader(monkeypatch):
    """R12 and R3, the one row that reads the committed list, through the walker's loader only: its three counts
    equal the pins; distinct hosts, none of them in rules_off; every exclusion entry a non-empty token tuple, no two
    alike; the plain words set and box stand as entries."""
    common, fw = _mods()
    _unit_names(fw)
    monkeypatch.delenv(LEXICON_KNOB, raising=False)
    shops = fw.perfume_shops()
    assert isinstance(shops, fw.PerfumeShops), "r18: the loader's result type"
    hosts, rules_off = len(shops.hosts), len(shops.rules_off)
    assert hosts == fw.PERFUME_SHOPS_HOSTS == 50, "r18: %d hosts" % hosts
    assert rules_off == fw.PERFUME_SHOPS_RULES_OFF == 2, "r18: %d rules_off" % rules_off
    assert len(shops.exclude) == fw.PERFUME_SHOPS_EXCLUDE_WORDS, "r18: %d exclusion entries, pin %d" % (
        len(shops.exclude), fw.PERFUME_SHOPS_EXCLUDE_WORDS)
    assert not (shops.hosts & shops.rules_off), "r18: a host stands in rules_off"
    assert all(h == h.strip().lower() and h for h in shops.hosts | shops.rules_off), "r18: a host not folded"
    assert all(isinstance(e, tuple) and e and all(isinstance(t, str) and t for t in e) for e in shops.exclude), (
        "r18: an empty exclusion entry")
    assert len(set(shops.exclude)) == len(shops.exclude), "r18: two exclusion entries alike"
    cg = _cg()
    for word in ("set", "box", "gift set", "candle", AR_BOX, AR_INCENSE):
        assert tuple(cg.normalize(word)) in shops.exclude, "r18: an expected exclusion entry is missing"


#: the 53 starting words of the accepted spec, in its order (Arabic as escapes)
RELAY_WORDS = (
    "bakhoor", "bukhoor", "bakhour", "incense", "agarwood", "dukhoon", "dakhoon", "mabkhara", "burner",
    "charcoal", "candle", "diffuser", "freshener", "room spray", "linen spray", "gift set", "gift box",
    "gift card", "set", "bundle", "sample", "samples", "vial", "decant", "tester", "tray", "shower gel",
    "body wash", "deodorant", "sanitizer", "beard", "\u0628\u062e\u0648\u0631",
    "\u0645\u0628\u062e\u0631\u0629", "\u0645\u0628\u0627\u062e\u0631", "\u0641\u062d\u0645",
    "\u0634\u0645\u0639\u0629", "\u0634\u0645\u0648\u0639", "\u0641\u0648\u0627\u062d\u0629",
    "\u0645\u0639\u0637\u0631 \u062c\u0648", "\u0645\u0639\u0637\u0631 \u0645\u0641\u0627\u0631\u0634",
    "\u062f\u062e\u0648\u0646", "\u0645\u0639\u0645\u0648\u0644", "\u0637\u0642\u0645",
    "\u0645\u062c\u0645\u0648\u0639\u0629", "\u0628\u0643\u062c", "\u0628\u0648\u0643\u0633",
    "\u0647\u062f\u064a\u0629", "\u0647\u062f\u0627\u064a\u0627", "\u0639\u064a\u0646\u0629",
    "\u0639\u064a\u0646\u0627\u062a", "\u0635\u0627\u0628\u0648\u0646", "\u0645\u0632\u064a\u0644",
    "\u063a\u0633\u0648\u0644",
)


def test_rdr_perf_r24_committed_exclusion_entries_are_words():
    """R12 (added at the relay's review): every committed exclusion entry is a word or a short phrase (one to
    three tokens, no full stop, no colon, no digit), and each of the 53 starting words of the accepted spec stands
    in the list as an entry of its own. The file is read through json, never by its bytes."""
    common, fw = _mods()
    name = _need(fw, "PERFUME_SHOPS_FILE")
    entries = json.loads((ROOT / name).read_text(encoding="utf-8"))["exclude_words"]
    cg = _cg()
    bad = [n for n, e in enumerate(entries) if not 1 <= len(cg.normalize(e)) <= 3 or "." in e or ":" in e
           or any(ch.isdigit() for ch in e)]
    assert bad == [], "r24: %d entries are not a word or a short phrase (the first at index %d)" % (len(bad), bad[0])
    missing = [n for n, word in enumerate(RELAY_WORDS) if word not in entries]
    assert len(RELAY_WORDS) == 53 and missing == [], "r24: %d starting words are not entries of their own" % len(
        missing)


def test_rdr_perf_r19_deploy_file_watches_the_list():
    """R13, through json: the watch list is base's with data/perfume_shops.json right after the brand spellings
    file, then the host list (D03b), the three modules of RDR-TEXT, scripts/copy_marks.py and three modules of the
    app, the plain names with the three modules they read with (RDR-PLAIN), and before the deploy
    file's own name; the start command unchanged."""
    data = json.loads((ROOT / "railway.feedwalker.json").read_text(encoding="utf-8"))
    watch = data["build"]["watchPatterns"]
    added = ["data/perfume_shops.json", "app/services/deny_hosts.py", "scripts/feed_row_rules.py"]
    # LIST-STRENGTH: its module stands beside the text read, whose list step it uses
    added += ["scripts/feed_text_read.py", "scripts/feed_list_strength.py", "scripts/feed_shop_words.py"]
    added.append("scripts/copy_marks.py")
    added.append("app/services/robots_eval.py")
    added.append("app/services/robots_registry.py")
    added.append("app/services/stored_price_fallback.py")
    want = BASE_WATCH[:9] + added + BASE_WATCH[9:]
    # CK2b-P2-5: the filing rule, what it stands on and its list; RDR-PLAIN: the plain names, which read with the
    # same three. They stand in front of the deploy file's own name
    want[-1:-1] = ["app/services/kb_key_join.py", "app/services/kb_store_key.py", "app/services/kb_parse.py",
                   "data/feed_walker_title_houses.json", "scripts/feed_plain_names.py"]
    assert watch == want, "r19: the watch list (%d entries)" % len(watch)
    assert data["deploy"]["startCommand"] == "python -m scripts.cron_feed_walker", "r19: the start command"


def _reader_tree(name):
    return ast.parse((ROOT / "scripts" / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["feed_reader_salla.py", "feed_reader_zid.py"])
def test_rdr_perf_r20_readers_cap_and_size_call(name):
    """R14 and R9, through ast: GONE_CAP is 10; the one size call is fw._size_ml(hw, name); no call of
    extract_size_ml_any is left in the reader."""
    tree = _reader_tree(name)
    caps = [n.value for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "GONE_CAP"]
    assert len(caps) == 1 and isinstance(caps[0], ast.Constant) and caps[0].value == 10, "r20: GONE_CAP"
    sized = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "_size_ml"]
    assert len(sized) == 1, "r20: %d _size_ml calls" % len(sized)
    call = sized[0]
    shape = (getattr(call.func.value, "id", None), [getattr(a, "id", None) for a in call.args], call.keywords)
    assert shape == ("fw", ["hw", "name"], []), "r20: the size call's shape"
    old = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
           and n.func.attr == "extract_size_ml_any"]
    assert old == [], "r20: %d extract_size_ml_any calls left" % len(old)


def test_rdr_perf_r21_walker_size_calls_go_through_the_helper():
    """R9, through ast: every extract_size_ml_any call of the walker stands in _size_ml (one), and the size calls
    of _strict_sizes (two), map_shopify (one, and one for the option rule's counts) and map_woo (one) are _size_ml
    calls with the walk and today's argument."""
    tree = _walker_tree()
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    for name in ("_size_ml", "_strict_sizes", "map_shopify", "map_woo"):
        assert name in funcs, "r21: no function %s" % name
    old = [f for f, node in funcs.items() for n in ast.walk(node) if isinstance(n, ast.Call)
           and isinstance(n.func, ast.Attribute) and n.func.attr == "extract_size_ml_any"]
    assert old == ["_size_ml"], "r21: extract_size_ml_any is called in %s" % old

    def sized(fn):
        out = []
        for n in ast.walk(funcs[fn]):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_size_ml":
                out.append((getattr(n.args[0], "id", None), ast.unparse(n.args[1])))
        return sorted(out)

    assert sized("_strict_sizes") == [("walk", "title"), ("walk", "vtitle")], "r21: _strict_sizes"
    assert sized("map_shopify") == [("walk", "text"), ("walk", "title + ' ' + vtitle")], "r21: map_shopify"
    assert sized("map_woo") == [("walk", "name")], "r21: map_woo"
    strict_calls = [n for n in ast.walk(funcs["_map_variants_strict"]) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name) and n.func.id == "_strict_sizes"]
    assert len(strict_calls) == 1 and len(strict_calls[0].args) + len(strict_calls[0].keywords) == 3, (
        "r21: the strict mapper does not pass the walk")


def test_rdr_perf_r22_no_title_in_a_record_but_the_samples(monkeypatch, tmp_path, caplog):
    """R11: in the dry and the apply run of the world, no record but a perf_sample line holds a word of a title."""
    common, fw = _mods()
    _unit_names(fw)
    for mode in (DRY, APPLY):
        run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), perf=mode, name="r22_%s.json" % mode,
                    shops=_shops_json())
        assert run.unit(), "r22: %s: no record of the unit" % mode
        named = [m for _, _, m in run.records if not m.startswith(PREFIX + " perf_sample ")
                 and any(w in m.casefold() for w in TITLE_WORDS)]
        assert named == [], "r22: %s: %d records name a title word" % (mode, len(named))
