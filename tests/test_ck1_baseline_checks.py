"""CK1 BASELINE CHECKS, the pure rows (spec CK1 section 4): the sixteen log-only counts of
``scripts/kb_baseline.py`` over seeded in-memory rows, and the CONTROL rows that pin the
module's copies of other modules' constants and its source hygiene.

RED rows here: R1 (the sourced checks), R2 (C12), R3 (C14), R8 (C10 market_unknown), R9 (the
AST scan), R12 (the proposal checks). CONTROL rows here: K3, K4, K6, K7. K5 (the existing
pins and the source-scanning fences of scripts/ stay green) is met by running those real
fences in the order run and the pins run, not by a copy of their words in this file.

The module is reached through ``_mod()`` (find_spec + an assertion), never imported at module
top, so every RED row fails at base on an AssertionError only.

Rule P: every brand, line name and host below is invented. Brands start with "Testhouse" or
"Testoil"; hosts end in ``.example`` or ``.test``, except the C5b two-letter case, which uses
the ending ``.zz`` (a user-assigned code that is no country's: not a real ending). No clock,
no network, no environment read except the names this file clears itself.

Hygiene: pure ASCII, LF; bounded runner only.
"""
from __future__ import annotations

import ast
import asyncio
import importlib
import importlib.util
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MOD = "scripts.kb_baseline"
SOURCE = ROOT / "scripts" / "kb_baseline.py"
NOW = datetime(2026, 11, 2, 6, 0, tzinfo=timezone.utc)
#: Invented Arabic-script strings, spelled by code point (the file stays pure ASCII).
AR_WORD = "".join(chr(c) for c in (0x0639, 0x0637, 0x0631))
AR_TEST = "".join(chr(c) for c in (0x062A, 0x0633, 0x062A))
SWITCHES = ("ENABLE_KB_BASELINE_CHECKS", "ENABLE_FEED_WALKER_SHOPIFY_STRICT", "ENABLE_FEED_WALKER_WOO_BRAND_ATTR")


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod():
    assert _present(MOD), "scripts/kb_baseline.py does not exist (CK1 not implemented)"
    return importlib.import_module(MOD)


def _attr(mod, name):
    assert hasattr(mod, name), "%s.%s is missing (CK1 not implemented)" % (mod.__name__, name)
    return getattr(mod, name)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in SWITCHES:
        monkeypatch.delenv(name, raising=False)
    yield


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _as_dict(triples):
    out = {}
    for name, value, n in triples:
        assert name not in out, ("a check name twice", name)
        out[name] = (value, n)
    return out


def _check(name, *args):
    return _as_dict(_attr(_mod(), name)(*args))


def _product(pid, brand, name, concentration=None, line=None, audience=None):
    return {"id": pid, "brand": brand, "name": name, "line": line, "concentration": concentration,
            "audience": audience}


# ---------------------------------------------------------------------------
# R1: the sourced pure checks equal hand-computed literals
# ---------------------------------------------------------------------------

def r1_expect(got, want):
    """R1 helper: every wanted (value, n) is exactly what the check returned."""
    for name, pair in want.items():
        assert name in got, (name, sorted(got))
        assert got[name] == pair, (name, got[name], pair)


def test_r1_c2_brand_groups():
    """C2 (T4 rule 2): a spacing and case group of three spellings is one group; a case pair
    is a second; a lone brand is none. n = distinct brand strings."""
    products = [
        _product("fragrances|a|1|-", "Testhouse Alpha", "Slate Meadow"),
        _product("fragrances|a|2|-", "TESTHOUSE ALPHA", "Slate Dune"),
        _product("fragrances|a|3|-", "Testhousealpha", "Paper Lantern"),
        _product("fragrances|b|1|-", "Testoil Beta", "Amber Road"),
        _product("fragrances|b|2|-", "TESTOIL BETA", "Quiet Harbour"),
        _product("fragrances|g|1|-", "Testhouse Gamma", "Quiet Harbour"),
        _product("fragrances|g|2|-", "Testhouse Gamma", "Paper Lantern"),
    ]
    r1_expect(_check("check_brand_groups", products), {"dup.brand_groups": (2, 6)})


SHOP_PRODUCTS = [
    _product("fragrances|a|1|-", "Testhouse Alpha", "Slate Meadow"),
    _product("fragrances|b|1|-", "Testoil Beta", "Amber Road"),
    _product("fragrances|g|1|-", "Testhouse Gamma", "Quiet Harbour"),
    _product("fragrances|d|1|-", "Testhouse Delta", "Paper Lantern"),
    _product("fragrances|e|1|-", "Testhouse Epsilon", "Paper Lantern"),
]
#: ``.zz`` is a user-assigned two-letter code that is no country's: not a real ending. It
#: reaches reg_label's branch for a generic second level under a two-letter top label.
SHOP_MERCHANTS = [
    {"host": "testhousealpha.example"},
    {"host": "bh.testhousegamma.example"},
    {"host": "testhouse-delta.test"},
    {"host": "shop-one.example"},
    {"host": "bh.testhouseepsilon.com.zz"},
]


def test_r1_c5a_shop_name_brands_first_label():
    """C5a (T4 rule 3, as written): the squeezed brand equals the FIRST host label: the shop
    testhousealpha.example counts its brand; three- and four-label hosts (first label "bh")
    and a hyphenated label do not; a brand with no shop does not."""
    r1_expect(_check("check_shop_first", SHOP_PRODUCTS, SHOP_MERCHANTS), {"house.shop_name_brands": (1, 5)})


def test_r1_c6_dirty_names():
    """C6 (T4 rules 5 and 6, with the review's brackets): an entity, a line break, a double
    space, a leading space, a size tail, a "by <brand>" tail, a "by <brand>" tail whose brand
    holds a regular-expression metacharacter, a clean name. n = products."""
    brand = "Testhouse Alpha"
    products = [
        _product("fragrances|a|1|-", brand, "Slate &#8211; Meadow"),
        _product("fragrances|a|2|-", brand, "Slate\nMeadow"),
        _product("fragrances|a|3|-", brand, "Slate  Meadow"),
        _product("fragrances|a|4|-", brand, " Slate Meadow"),
        _product("fragrances|a|5|-", brand, "Slate Meadow 100ml"),
        _product("fragrances|a|6|-", brand, "Slate Meadow by Testhouse Alpha"),
        _product("fragrances|p|1|-", "Testhouse A+B", "Slate by Testhouse A+B"),
        _product("fragrances|a|7|-", brand, "Slate Meadow"),
    ]
    r1_expect(_check("check_names", products), {
        "name.entity": (1, 8), "name.control": (1, 8), "name.double_space": (1, 8),
        "name.untrimmed": (1, 8), "name.size_tail": (1, 8), "name.by_brand_tail": (2, 8),
    })


def test_r1_c7_null_rates_without_any_mark_column():
    """C7 (T4 rule 18): null counts over products, variants and latest rows; no output name
    names a mark column that does not exist before CK4a."""
    products = [
        _product("fragrances|a|1|edp", "Testhouse Alpha", "Slate Meadow", "EDP", None, "men"),
        _product("fragrances|a|2|-", "Testhouse Alpha", "Slate Dune", None, None, "women"),
        _product("fragrances|b|1|-", "Testoil Beta", "Amber Road", None, None, None),
        _product("fragrances|b|2|edt", "Testoil Beta", "Quiet Harbour", "EDT", None, "unisex"),
    ]
    variants = [
        {"id": "fragrances|a|1|edp|100", "product_id": "fragrances|a|1|edp", "size_ml": 100, "gtin": "0000000000017"},
        {"id": "fragrances|a|2|-|-", "product_id": "fragrances|a|2|-", "size_ml": None, "gtin": None},
        {"id": "fragrances|b|1|-|50", "product_id": "fragrances|b|1|-", "size_ml": 50, "gtin": None},
    ]
    latest = [{"id": "o1", "in_stock": True}, {"id": "o2", "in_stock": None}]
    got = {}
    got.update(_check("check_null_products", products))
    got.update(_check("check_null_variants", variants))
    got.update(_check("check_null_latest", latest))
    r1_expect(got, {
        "null.product_concentration": (2, 4), "null.product_audience": (1, 4), "null.product_line": (4, 4),
        "null.variant_size": (1, 3), "null.variant_gtin": (2, 3), "null.offer_in_stock": (1, 2),
    })
    assert not [k for k in got if "doub" + "t" in k.lower()], sorted(got)


def test_r1_c8_offers_without_size_raw():
    """C8: raw kb_offers rows with no size_ml. n = raw rows."""
    offers = [{"id": "o%d" % i, "size_ml": s} for i, s in enumerate((100, None, 50, None, 30))]
    r1_expect(_check("check_without_size", offers), {"offer.without_size": (2, 5)})


def test_r1_c10_currency_against_market():
    """C10 (T4 rule 16, R0's four stored pairs): one mismatch (KW priced in BHD), one market
    outside the table (UAE) counted market_unknown. n = latest rows."""
    latest = [
        {"market": "BH", "observed_currency": "BHD"}, {"market": "QA", "observed_currency": "QAR"},
        {"market": "KW", "observed_currency": "BHD"}, {"market": "OM", "observed_currency": "OMR"},
        {"market": "UAE", "observed_currency": "AED"},
    ]
    r1_expect(_check("check_currency", latest), {"currency.mismatch": (1, 5), "currency.market_unknown": (1, 5)})


def test_r1_c11_bad_decimals():
    """C11: a QAR amount with three decimals counts; a BHD one does not (three-decimal
    currency); two-decimal QAR amounts do not. n = rows outside THREE_DECIMAL."""
    latest = [
        {"observed_currency": "QAR", "amount": 12.345}, {"observed_currency": "BHD", "amount": 12.345},
        {"observed_currency": "QAR", "amount": 12.5}, {"observed_currency": "QAR", "amount": "10.10"},
    ]
    r1_expect(_check("check_decimals", latest), {"currency.bad_decimals": (1, 3)})


def test_r1_c13_barcode_on_two_products():
    """C13 (T4 rule 9): one gtin on two products counts; one gtin on two variants of ONE
    product does not; null gtins are ignored. n = distinct gtins."""
    variants = [
        {"id": "p1|50", "product_id": "p1", "gtin": "0000000000017"},
        {"id": "p2|50", "product_id": "p2", "gtin": "0000000000017"},
        {"id": "p1|100", "product_id": "p1", "gtin": "0000000000024"},
        {"id": "p1|30", "product_id": "p1", "gtin": "0000000000024"},
        {"id": "p3|30", "product_id": "p3", "gtin": None},
    ]
    r1_expect(_check("check_barcode", variants), {"barcode.on_two_products": (1, 2)})


def test_r1_c15_arabic_script_names():
    """C15: names holding an Arabic-script letter (the base block and a presentation form)."""
    products = [
        _product("fragrances|a|1|-", "Testhouse Alpha", "Slate Meadow"),
        _product("fragrances|a|2|-", "Testhouse Alpha", AR_WORD + " Testhouse"),
        _product("fragrances|a|3|-", "Testhouse Alpha", "Testhouse " + chr(0xFE8D)),
    ]
    r1_expect(_check("check_arabic", products), {"name.arabic_script": (2, 3)})


# ---------------------------------------------------------------------------
# R2: C12 price outliers (modified z-score)
# ---------------------------------------------------------------------------

def test_r2_c12_price_outliers():
    """C12 (T4 rule 21): a group of four rows with one far amount counts 1 (median 11.5, MAD
    1.0, z(100) = 59.7); a group of two rows is not scored; a group with MAD 0 is skipped; a
    group of four whose far row scores 0.6745 * 4.5 = 3.035 is NOT an outlier (without the
    scale constant it would be 4.5); a group of exactly three rows IS scored (median 11, MAD 1,
    z(40) = 19.56). n = rows in scored groups (4 + 4 + 3)."""
    mod = _mod()
    assert _attr(mod, "MAD_SCALE") == 0.6745 and _attr(mod, "OUTLIER_Z") == 3.5
    assert _attr(mod, "OUTLIER_MIN_ROWS") == 3
    latest = [{"variant_id": "v1", "observed_currency": "QAR", "amount": a} for a in (10, 11, 12, 100)]
    latest += [{"variant_id": "v2", "observed_currency": "QAR", "amount": a} for a in (50, 51)]
    latest += [{"variant_id": "v3", "observed_currency": "BHD", "amount": a} for a in (20, 20, 20, 50)]
    latest += [{"variant_id": "v4", "observed_currency": "QAR", "amount": a} for a in (10, 11, 12, 16)]
    latest += [{"variant_id": "v5", "observed_currency": "QAR", "amount": a} for a in (10, 11, 40)]
    assert _check("check_outliers", latest) == {"price.outliers": (2, 11)}


# ---------------------------------------------------------------------------
# R3: C14 walked shops silent for 36 hours
# ---------------------------------------------------------------------------

DENIED_HOST = "r-denylist.test"


def _shop(host, **over):
    row = {"host": host, "status": "live", "deny": False,
           "registry": [{"order": 1, "mechanism": "woo_store_json", "categories": ["fragrances"],
                         "currency": "QAR"}],
           "tos": {"verdict": "allowed"}, "currency_hint": "QAR", "robots": {"origin": "https://" + host},
           "country": "QA", "challenge": None, "platform": None}
    row.update(over)
    return row


SHOPIFY = [{"order": 1, "mechanism": "shopify", "categories": [], "currency": "QAR"}]


def c14_merchants():
    return [
        _shop("r-candidate.test", status="candidate"),
        _shop("r-rowdeny.test", deny=True),
        _shop(DENIED_HOST),
        _shop("r-nofragrance.test", registry=[{"order": 1, "mechanism": "woo_store_json",
                                               "categories": ["makeup"], "currency": "QAR"}]),
        _shop("r-noreader.test", registry=[{"order": 1, "mechanism": "magento_graphql", "currency": "QAR"},
                                           {"order": 2, "mechanism": "shopify", "currency": "QAR"}]),
        _shop("r-tos.test", tos={"verdict": "unknown"}),
        _shop("r-nocurrency.test", currency_hint=None,
              registry=[{"order": 1, "mechanism": "woo_store_json", "categories": ["fragrances"]}]),
        _shop("r-norobots.test", robots={}),
        _shop("w-old.test"),
        _shop("w-fresh.test", registry=SHOPIFY),
        _shop("w-uncertain.test", registry=SHOPIFY, country="UAE"),
        _shop("w-none.test"),
    ]


def c14_offers():
    return [
        {"id": "o1", "merchant_id": "w-old.test", "last_seen": _iso(NOW - timedelta(hours=40))},
        {"id": "o2", "merchant_id": "w-old.test", "last_seen": _iso(NOW - timedelta(hours=37))},
        {"id": "o3", "merchant_id": "w-fresh.test", "last_seen": _iso(NOW - timedelta(hours=2))},
    ]


def _deny_one(monkeypatch):
    from app.services import deny_hosts as dh

    monkeypatch.setattr(dh, "DENY_HOSTS", tuple(dh.DENY_HOSTS) + (DENIED_HOST,))
    assert dh.is_denied_host(DENIED_HOST)
    return dh


def test_r3_c14_walked_silent(monkeypatch):
    """C14 (T4 rule 17, limited to walked shops): eight hosts refused at each gate, each with
    no offer, are never counted; a walked host whose newest offer is 37 hours old and a
    walked host with no offer are silent (the second also no_offer); a walked Shopify host
    with the non-ISO-2 country UAE counts only strict_uncertain."""
    _deny_one(monkeypatch)
    walked, uncertain = _attr(_mod(), "walked_hosts")(c14_merchants())
    assert walked == {"w-old.test", "w-fresh.test", "w-uncertain.test", "w-none.test"}, sorted(walked)
    assert uncertain == {"w-uncertain.test"}, sorted(uncertain)
    assert _check("check_silent", c14_merchants(), c14_offers(), NOW) == {
        "shop.walked_silent_36h": (2, 3), "shop.walked_no_offer": (1, 3), "shop.walked_strict_uncertain": (1, 4),
    }


# ---------------------------------------------------------------------------
# R8: C10, a market outside the table is market_unknown, never a mismatch
# ---------------------------------------------------------------------------

def test_r8_c10_unknown_market_never_mismatch():
    mod = _mod()
    assert _attr(mod, "MARKET_CURRENCY") == {"BH": "BHD", "QA": "QAR", "KW": "KWD", "OM": "OMR"}
    latest = [{"market": "UAE", "observed_currency": "AED"}, {"market": "KSA", "observed_currency": "QAR"},
              {"market": None, "observed_currency": "BHD"}]
    assert _check("check_currency", latest) == {"currency.mismatch": (0, 3), "currency.market_unknown": (3, 3)}


# ---------------------------------------------------------------------------
# R9: the AST scan of the module (no write call, no network import, no mark column)
# ---------------------------------------------------------------------------

WRITE_CALLS = frozenset({"insert", "upsert", "update", "delete", "rpc"})
NETWORK_TOPS = frozenset({"socket", "http", "urllib", "urllib3", "requests", "httpx", "aiohttp", "ssl",
                          "ftplib", "smtplib", "asyncio", "websockets"})


def r9_offences(text):
    """R9 helper: the offences of one module source (empty = clean)."""
    out = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in WRITE_CALLS:
            out.append("call .%s( at %d" % (node.func.attr, node.lineno))
        elif isinstance(node, ast.Import):
            out += ["import %s at %d" % (a.name, node.lineno) for a in node.names
                    if a.name.split(".")[0] in NETWORK_TOPS]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in NETWORK_TOPS:
            out.append("from %s at %d" % (node.module, node.lineno))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "doub" + "t" in node.value.lower():
            out.append("mark column word at %d" % node.lineno)
    return out


def test_r9_module_source_scan():
    _mod()
    assert r9_offences(SOURCE.read_text(encoding="ascii")) == []


# ---------------------------------------------------------------------------
# R12: the PROPOSAL definitions (frozen at the build gate as written)
# ---------------------------------------------------------------------------

DUP_PRODUCTS = [
    _product("fragrances|testhouse alpha|slate meadow|edp", "TESTHOUSE ALPHA",
             "Slate Meadow de Testhouse for Men, edP 100ml", "EDP"),
    _product("fragrances|testhouse alpha|slate meadow|edt", "Testhouse Alpha",
             "Slate Meadow de Testhouse for Men, EDT 100ml", "EDT"),
    _product("fragrances|testoil beta|amber road|edp", "Testoil Beta", "Amber Road EDP", "EDP"),
    _product("fragrances|testoil beta|amber road eau de parfum|edp", "TESTOIL BETA", "Amber Road Eau de Parfum",
             "EDP"),
    _product("fragrances|testhouse gamma|quiet harbour|-", "Testhouse Gamma", "Quiet Harbour", None),
]


def test_r12_crude_key_shape():
    """C1's key (INPUTS 3): the words of brand and name, lower case, the concentration words
    removed, sorted, duplicate words kept."""
    key = _attr(_mod(), "crude_key")
    want = "100ml alpha for meadow men slate testhouse testhouse"
    assert key("TESTHOUSE ALPHA", "Slate Meadow de Testhouse for Men, edP 100ml") == want
    assert key("Testhouse Alpha", "Slate Meadow de Testhouse for Men, EDT 100ml") == want
    assert key("Testoil Beta", "Amber Road Eau de Parfum") == "amber beta road testoil"


def test_r12_c1_crude_groups():
    """C1: the two case spellings of one line form one group (two concentrations); the two
    spellings of another form a one-concentration group; a lone product none."""
    assert _check("check_crude", DUP_PRODUCTS, set()) == {
        "dup.crude_groups": (2, 5), "dup.crude_products": (4, 5),
        "dup.crude_groups_one_concentration": (1, 2), "dup.redirected_skipped": (0, 5),
    }


def _mint_table():
    p = DUP_PRODUCTS
    return {(p[0]["brand"], p[0]["name"]): p[0]["id"], (p[1]["brand"], p[1]["name"]): p[0]["id"],
            (p[2]["brand"], p[2]["name"]): p[2]["id"], (p[3]["brand"], p[3]["name"]): p[3]["id"]}


def _fake_mint(brand, name):
    return _mint_table().get((brand, name))


def test_r12_c3_code_groups_and_drift():
    """C3: a recomputed key shared by two stored ids is one code group; a stored id whose
    recomputed key differs, or is None, is drift."""
    assert _check("check_code", DUP_PRODUCTS, set(), _fake_mint) == {
        "dup.code_groups": (1, 5), "dup.code_drift": (2, 5),
    }


def test_r12_c4_unresolved_houses():
    """C4: a brand resolves when its squeezed form equals a kb_brands label (English or
    Arabic) squeezed; n = products and distinct squeezed brands."""
    brands = [{"qid": "Q1", "label_en": "Testhouse Alpha", "label_ar": None},
              {"qid": "Q2", "label_en": "Testoil", "label_ar": AR_TEST}]
    products = DUP_PRODUCTS + [_product("fragrances|x|1|-", AR_TEST, "Slate Meadow")]
    assert _check("check_unresolved", products, brands) == {
        "house.unresolved_products": (3, 6), "house.unresolved_brands": (2, 4),
    }


def test_r12_c5b_registrable_label():
    """C5b: the registrable label, hyphens removed: bh.testhousegamma.example ->
    testhousegamma, testhouse-delta.test -> testhousedelta, and under the two-letter ending
    .zz (not a real ending) with the generic second level com: bh.testhouseepsilon.com.zz ->
    testhouseepsilon."""
    mod = _mod()
    assert _attr(mod, "reg_label")("bh.testhousegamma.example") == "testhousegamma"
    assert _attr(mod, "reg_label")("testhouse-delta.test") == "testhousedelta"
    assert _attr(mod, "reg_label")("bh.testhouseepsilon.com.zz") == "testhouseepsilon"
    assert _attr(mod, "reg_label")("testhouse-zeta.zz") == "testhousezeta"
    assert _attr(mod, "first_label")("bh.testhousegamma.example") == "bh"
    assert _check("check_shop_reg", SHOP_PRODUCTS, SHOP_MERCHANTS) == {"house.shop_name_brands_reg": (4, 5)}


def test_r12_c9_sale_not_below_list():
    """C9 (rule 19 with the review's fix): a sale and a list row of one key 10 minutes apart
    with sale >= list counts; a pair 30 hours apart is not a pair; a pair with sale < list is
    a pair, not counted. n = pairs within one read."""
    t = NOW - timedelta(hours=3)
    key = {"merchant_id": "shop-one.example", "market": "QA", "observed_currency": "QAR"}

    def row(i, vid, kind, amount, moment):
        return dict(key, id="o%d" % i, variant_id=vid, list_vs_sale=kind, amount=amount, last_seen=_iso(moment))
    offers = [
        row(1, "v1", "sale", 20, t), row(2, "v1", "list", 18, t + timedelta(minutes=10)),
        row(3, "v2", "sale", 20, t), row(4, "v2", "list", 15, t - timedelta(hours=30)),
        row(5, "v3", "sale", 10, t), row(6, "v3", "list", 12, t + timedelta(minutes=5)),
        row(7, "v3", "unknown", 9, t),
        row(8, "v4", "sale", 15, t), row(9, "v4", "list", 15, t + timedelta(minutes=10)),
    ]
    assert _check("check_sale_list", offers) == {"offer.sale_not_below_list": (2, 3)}


def test_r12_c16_one_price_two_sizes():
    """C16: latest rows of one merchant, one product and one currency with one amount on two
    sizes is one group; two sizes at two amounts are not. n = (merchant, product, currency,
    amount) groups with a size."""
    m = "shop-one.example"

    def row(vid, ml, amount):
        return {"variant_id": vid, "merchant_id": m, "observed_currency": "QAR", "amount": amount, "size_ml": ml}
    latest = [row("pa|50", 50, 30), row("pa|100", 100, 30.0), row("pb|50", 50, 30), row("pb|100", 100, 45),
              row("pc|-", None, 30)]
    assert _check("check_one_price", latest) == {"offer.one_price_two_sizes": (1, 3)}


# ---------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------

def test_k3_copied_constants_equal_their_sources():
    """K3: FEED_MECHANISMS, READERS and the ISO-2 pattern equal the walker's; THREE_DECIMAL
    equals price_service._THREE_DECIMAL_CURRENCIES."""
    mod = _mod()
    walker = importlib.import_module("scripts.cron_feed_walker")
    from app.services import price_service as ps

    assert tuple(_attr(mod, "FEED_MECHANISMS")) == tuple(walker.FEED_MECHANISMS)
    assert tuple(_attr(mod, "READERS")) == tuple(walker.READERS)
    assert _attr(mod, "_ISO2").pattern == walker._ISO2.pattern
    assert frozenset(_attr(mod, "THREE_DECIMAL")) == frozenset(ps._THREE_DECIMAL_CURRENCIES)


def k4_offences(raw):
    """K4 helper: CR bytes and non-ASCII bytes of one file."""
    out = []
    if b"\r" in raw:
        out.append("CR byte")
    if not all(b < 128 for b in raw):
        out.append("non-ASCII byte")
    return out


def test_k4_module_lf_and_ascii():
    assert SOURCE.is_file(), "scripts/kb_baseline.py does not exist (CK1 not implemented)"
    assert k4_offences(SOURCE.read_bytes()) == []


class _Sentinel(Exception):
    pass


class _SentinelFetcher:
    async def get(self, *args, **kwargs):
        raise _Sentinel()


def _walker_set(rows):
    walker = importlib.import_module("scripts.cron_feed_walker")
    reached = set()
    for row, entry in walker.select_hosts(rows):
        walk = walker.HostWalk(row, entry)
        try:
            asyncio.run(walker.walk_host(walk, _SentinelFetcher(), NOW))
        except _Sentinel:
            reached.add(walk.host)
    return reached


def test_k6_walked_set_equals_the_walkers(monkeypatch):
    """K6: C14's host set equals the walker's on the same rows (select_hosts, then walk_host
    up to a sentinel fetcher; the strict switch unset)."""
    _deny_one(monkeypatch)
    rows = c14_merchants()
    walked, _uncertain = _attr(_mod(), "walked_hosts")(rows)
    theirs = _walker_set(rows)
    assert walked == theirs, (sorted(walked), sorted(theirs))
    assert len(theirs) == 4, sorted(theirs)


K7_HOSTS = ("testhousealpha.example", "bh.testhousegamma.example", "testhouse-delta.test",
            "WWW.Shop-One.Example.", "www.testhousealpha.example:8443", "a.b.c.testoil.test", "single", "",
            # .zz: a user-assigned code that is no country's (not a real ending).
            "bh.testhouseepsilon.com.zz", "shop.testoil-beta.co.zz", "testhouse-zeta.zz", "com.zz")


def test_k7_registrable_label_agrees_with_deny_hosts():
    """K7: reg_label equals deny_hosts' registrable label of the normalized host (hyphens
    aside); the generic second levels are the same set."""
    from app.services import deny_hosts as dh

    mod = _mod()
    assert frozenset(_attr(mod, "GENERIC_SECOND_LEVELS")) == frozenset(dh._GENERIC_SECOND_LEVELS)
    for host in K7_HOSTS:
        want = dh._registrable_label(dh.normalize_host(host)).replace("-", "")
        assert _attr(mod, "reg_label")(host) == want, (host, want)
