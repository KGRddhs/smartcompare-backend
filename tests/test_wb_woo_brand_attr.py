"""WB WOO-BRAND-ATTR: the frozen RED file (24 RED ids, 13 PIN ids).

Contract (unit spec WB, sections 2, 4 and 6; ruling ORCH-WB-B). Behind
ENABLE_FEED_WALKER_WOO_BRAND_ATTR (default off; the house idiom of
ENABLE_FEED_WALKER_SHOPIFY_STRICT: true / 1 / yes / on -> ON, anything else ->
OFF; read ONCE at the top of each Woo host walk, never memoised, never for a
Shopify or other host walk) the feed walker's Woo map takes the brand of a
product whose ``brands`` field is empty or absent from ONE Store API attribute:
  * the live service's name test (woocommerce_service.py:203-207): ``taxonomy``
    (strip + casefold) is ``pa_brand``, or ``name`` (strip + casefold) is ``brand``;
  * exactly one attribute passes it, with exactly one term (a dict whose ``name``
    is a non-empty str), whose folded text equals a house of list A
    (data/fragrance_lexicon.json fragrance.houses UNION
    price_service.FRAGRANCE_BRAND_KEYWORDS; fold = casefold, & -> and, every run
    of punctuation or whitespace -> one space, strip; whole-value equality, never
    a substring);
  * the title names, as whole words, no other house of list A whose folded words
    neither equal, contain nor are contained in the term's house words;
  * accepted: the row is built as for a brands-field brand (brand = the term as
    written, stripped; id = kb_product_id(<term>, title)), counted
    ``brand_from_attr``, never ``no_brand``;
  * waiting: nothing stored, ``no_brand`` as today, ``brand_attr_wait`` and exactly
    one of ``brand_attr_missing`` / ``brand_attr_ambiguous`` /
    ``brand_attr_unresolved`` / ``brand_attr_conflict``;
  * never read, under any switch value: categories, tags, the title as a source,
    descriptions, other attributes, images, ``extensions``; the guards run first
    and unchanged; a non-empty ``brands`` field wins;
  * ONE extra INFO line per Woo host walk when ON, after today's per-host line:
    the prefix, ``host=<host>`` and the six integers (names and integers only: no
    title, term or attribute text in any log line).
Switch off = today's walk, request for request and row for row, plus the one
environment read per Woo host walk.

Rules of this file. R rows fail at base on an AssertionError only: no new name
is imported or read; the change is observed through the walker's ``main``
(report counts, stored rows, log records) and an os.environ read recorder. P
rows are green at base and stay green. Hermetic: the D09 rig (fetch, SSRF
validator, sleep and clock recorders, the in-memory client), synthetic hosts
under the reserved example.com, synthetic Store API products; no blocked
network attempt may name a host of this file. Every ENABLE_* variable and every
knob a row reads is removed first, so no local environment file moves a row.
"""
import ast
import json
import logging
import os
import re
from pathlib import Path

import pytest

from tests import _netguard as ng
from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
WB = "ENABLE_FEED_WALKER_WOO_BRAND_ATTR"
G2_LOGGERS = d09.G2_LOGGERS
KNOBS = (
    "FEED_WALKER_MAX_PAGES", "FEED_WALKER_CURRENCY_PROBES", "FEED_WALKER_SHOPIFY_DELAY_SECONDS", "BH_GCC_FANOUT_K",
    "SCRAPEDO_SUPER", "MERCHANT_REGISTRY_MEMO_SECONDS", "MERCHANT_REGISTRY_READ_TIMEOUT_SECONDS",
    "MERCHANT_REGISTRY_MAX_STALE_SECONDS", "ROBOTS_CRON_MAX_HOSTS", "ROBOTS_CHALLENGE_PARK_DAYS",
    "ROBOTS_DUE_SLACK_SECONDS",
)
WOO_A = "wb-woo-a.example.com"
WOO_B = "wb-woo-b.example.com"
SHOP_C = "wb-shop-c.example.com"
SHOP_D = "wb-shop-d.example.com"
OTHER_E = "wb-other-e.example.com"
HOSTS = (WOO_A, WOO_B, SHOP_C, SHOP_D, OTHER_E)
#: a shop's own names, as a shop writes them in its brand attribute (the second
#: carries a house as a whole word: whole-value equality, never a substring)
SHOP_NAME_A = "WB Woo A Perfumes"
SHOP_NAME_HOUSE = "WB Lattafa Corner"
ON_VALUES = ("true", "1", "yes", "on")
OFF_VALUES = (None, "", "false", "0", " OFF ", "garbage", "apply")
OFF_IDS = ("unset", "empty", "false", "zero", "padded-off", "garbage", "apply")
#: the six integers of the ON line, by count name; the line may name each by its
#: count name or by its short name (``from_attr``, ``wait``, ...), once
COUNT_NAMES = ("brand_from_attr", "brand_attr_wait", "brand_attr_missing", "brand_attr_ambiguous",
               "brand_attr_unresolved", "brand_attr_conflict")
SHORT_NAMES = ("from_attr", "wait", "missing", "ambiguous", "unresolved", "conflict")
TABLES = ("kb_products", "kb_variants", "kb_offers")
PER_HOST_LINE = re.compile(r"^\S+ host=\S+ reason=\S+ pages=\d+ products=\d+ kept=\d+ offers=\d+ no_brand=\d+ no_jsonld=\d+ multi_offer=\d+ non_fragrance=\d+ counterfeit=\d+ accessory=\d+ variable_spread=\d+ no_identity=\d+ refused_product=\d+ no_variant=\d+ no_price=\d+ price_disagrees=\d+ off_host=\d+ refused_row=\d+ page_cap=\d+$")
#: two Arabic-script terms, built from code points (the file stays ASCII): the
#: lexicon's own spelling of Dior (the brief's example of a term that waits
#: unresolved) and Tom Ford (absent from list A in any script)
DIOR_AR = "".join(chr(c) for c in (0x062F, 0x064A, 0x0648, 0x0631))
TOM_FORD_AR = " ".join("".join(chr(c) for c in word)
                       for word in ((0x062A, 0x0648, 0x0645), (0x0641, 0x0648, 0x0631, 0x062F)))

#: titles that name no house of list A as whole words (P07 checks it)
T = {
    "amber": "Amber Veil Eau de Toilette 75ml",
    "cedar": "Cedar Bloom Eau de Parfum 100ml",
    "iris": "Iris Harbour Eau de Parfum 50ml",
    "saffron": "Saffron Tide Eau de Toilette 100ml",
    "rose": "Rose Ember Eau de Parfum 100ml",
    "oud": "Oud Lantern Eau de Parfum 100ml",
    "musk": "Musk Orchard Eau de Parfum 90ml",
    "fig": "Fig Meadow Eau de Toilette 50ml",
    "pearl": "Pearl Haze Eau de Parfum 100ml",
    "lotus": "Lotus Drift Eau de Toilette 100ml",
    "coral": "Coral Mist Eau de Parfum 100ml",
    "birch": "Birch Hollow Eau de Toilette 75ml",
    "plum": "Plum Garden Eau de Parfum 100ml",
    "jasmine": "Jasmine Court Eau de Parfum 100ml",
    "ivory": "Ivory Smoke Eau de Parfum 100ml",
    "golden": "Golden Dune Eau de Parfum 100ml",
    "mint": "Mint Grove Eau de Toilette 100ml",
    "night": "Night Cedar Eau de Parfum 100ml",
    "teak": "Teak Ember Eau de Parfum 75ml",
    "sand": "Sand Lily Eau de Parfum 75ml",
    "moss": "Moss Bay Eau de Toilette 75ml",
    "tide": "Tide Lantern Eau de Parfum 100ml",
    "silk": "Silk Dune Eau de Parfum 100ml",
}
T_CHANEL = "Chanel Amber Veil Eau de Toilette 75ml"
T_CHANEL_OUD = "Chanel Oud Lantern Eau de Parfum 100ml"
T_CHANEL_SAFFRON = "Chanel Saffron Tide Eau de Toilette 100ml"
T_RASASI = "Rasasi Fig Meadow Eau de Toilette 50ml"
T_TOM_FORD = "Tom Ford Coral Mist Eau de Parfum 100ml"
T_DIOR = "Dior Fig Meadow Eau de Toilette 50ml"
T_ARMANI = "Armani Code Eau de Toilette 75ml"
T_INSPIRED = "Inspired by Amber Veil Eau de Toilette 75ml"
T_INSPIRED_ROSE = "Inspired by Rose Ember Eau de Parfum 100ml"
T_REPLICA = "Cedar Bloom Replica Eau de Parfum 100ml"
VEX = "Vex" + "qorn"  # a title word no log line may carry (R20)
T_VEX = {
    "kept": VEX + " Amber Eau de Parfum 100ml",
    "unknown": VEX + " Cedar Eau de Parfum 50ml",
    "arabic": VEX + " Iris Eau de Parfum 75ml",
    "conflict": "Tom Ford " + VEX + " Eau de Parfum 100ml",
    "missing": VEX + " Rose Eau de Toilette 100ml",
}
#: titles that name houses of list A as whole words, and which (P07)
NAMED = {
    T_CHANEL: {"chanel"}, T_CHANEL_OUD: {"chanel"}, T_CHANEL_SAFFRON: {"chanel"}, T_RASASI: {"rasasi"},
    T_TOM_FORD: {"tom ford"}, T_DIOR: {"dior"}, T_ARMANI: {"armani"}, T_VEX["conflict"]: {"tom ford"},
}
COUNTERFEIT_TITLES = (T_INSPIRED, T_INSPIRED_ROSE, T_REPLICA)
#: the attribute terms the rows expect to resolve to a house, and those expected
#: to resolve to none (DIOR_AR is left out: the lexicon carries that spelling,
#: and the rows expect it to wait, see R16)
ACCEPTED_TERMS = ("Dior", "Lattafa", "Rasasi", "Kayali", "Armani", "Jean-Paul Gaultier", "Giorgio Armani", "Creed")
UNRESOLVED_TERMS = ("Qelvora Parfums", "Marly", SHOP_NAME_A, SHOP_NAME_HOUSE, "Generic", "Other", "N/A", TOM_FORD_AR)


# ---------------------------------------------------------------------------
# environment, recorders, folds
# ---------------------------------------------------------------------------

def _clean_env(monkeypatch):
    """Every ENABLE_* variable and every knob a row can read is removed, then the
    rig's synthetic database names are set (the D09 belt)."""
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    for name in sorted(os.environ):
        if name.startswith("ENABLE_") or name in KNOBS:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://" + "wb-rows-test" + ".invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "svc" + "-" + "w" * 10)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    _clean_env(monkeypatch)
    yield


def _switch_reads(monkeypatch):
    """A recorder of every lookup of the switch's name in os.environ: os.getenv,
    os.environ.get, ``in`` and os.environ[...] each reach os._Environ.__getitem__
    exactly once (proven live here, before any walk). monkeypatch restores it."""
    env_class = type(os.environ)
    real = env_class.__getitem__
    seen = []

    def _getitem(self, name):
        if name == WB:
            seen.append(name)
        return real(self, name)

    monkeypatch.setattr(env_class, "__getitem__", _getitem)
    os.getenv(WB)
    os.environ.get(WB)
    _ = WB in os.environ
    assert len(seen) == 3, "the read recorder does not see os.getenv, .get and in (%d)" % len(seen)
    del seen[:]
    return seen


def _fold(text):
    """The rule's fold: casefold, & -> and, every run of punctuation or whitespace
    -> one space, strip."""
    return re.sub(r"[\W_]+", " ", text.casefold().replace("&", " and ")).strip()


def _sources():
    """(the lexicon's houses, FRAGRANCE_BRAND_KEYWORDS), each folded."""
    from app.services import price_service as ps

    lex = json.loads((ROOT / "data" / "fragrance_lexicon.json").read_text(encoding="utf-8"))
    return {_fold(h) for h in lex["fragrance"]["houses"]}, {_fold(h) for h in ps.FRAGRANCE_BRAND_KEYWORDS}


def _named(title, houses):
    """The houses of ``houses`` that ``title`` names as whole words."""
    words = _fold(title).split()
    out = set()
    for house in houses:
        parts = house.split()
        if parts and any(words[i:i + len(parts)] == parts for i in range(len(words) - len(parts) + 1)):
            out.add(house)
    return out


# ---------------------------------------------------------------------------
# synthetic Store API products, the walker rig (D09), report and log readers
# ---------------------------------------------------------------------------

_ABSENT = object()


def _ref(i, name):
    """A Store API taxonomy reference (a category or a tag)."""
    return {"id": i, "name": name, "slug": _fold(name).replace(" ", "-")}


def _att(name, terms, taxonomy=None, aid=0):
    """A Store API product attribute (``taxonomy`` None: a local attribute)."""
    return {"id": aid, "name": name, "taxonomy": taxonomy, "has_variations": False,
            "terms": [{"id": 900 + n, "name": t, "slug": "term-%d" % n} for n, t in enumerate(terms)]}


def _pa_brand(*terms):
    """The global brand attribute, taxonomy pa_brand, under a name that is not "brand"."""
    return _att("Perfume House", list(terms), taxonomy="pa_brand", aid=3)


def _woo(host, n, title, brands=(), attributes=_ABSENT, **extra):
    """The D09 Store API product with ``title``, a permalink on ``host``, the
    ``brands`` field given (empty by default, absent for None), the attributes
    given (absent by default) and any other field in ``extra``."""
    p = d09._woo_product()
    p.update({"id": 5000 + n, "name": title, "sku": "WB-%d" % n,
              "permalink": "https://%s/product/wb-%d/" % (host, n)})
    if brands is None:
        del p["brands"]
    else:
        p["brands"] = [{"id": 700 + i, "name": b, "slug": "brand-%d" % i} for i, b in enumerate(brands)]
    if attributes is not _ABSENT:
        p["attributes"] = list(attributes)
    p.update(extra)
    return p


def _probe(code="BHD"):
    return 200, {}, json.dumps({"product": {"variants": [{"price_currency": code}]}})


def _woo_routes(host, products):
    return {"https://" + host + "/wp-json": d09._woo_page(products)}


def _shop_routes(host, products):
    o = "https://" + host
    return {o + "/products.json": d09._shop_page(products), o + "/products/": _probe()}


def _merge(*parts):
    out = {}
    for part in parts:
        out.update(part)
    return out


def _woo_row(host, rank):
    return d09._merchant(host, mechanism="woo_store_json", rank=rank)


def _one_woo(host, products):
    return [_woo_row(host, 1)], _woo_routes(host, products)


def _escaped(before):
    """Blocked network attempts recorded since ``before`` that name a host of this file."""
    return [r for r in ng.blocked_records()[before:] if any(h in str(r[2]) for h in HOSTS)]


def _walk(monkeypatch, tmp_path, merchants, routes, mode="apply", switch="true", name="r.json", reads=None):
    """One full walker run (``main``) over the D09 rig with the switch at
    ``switch``: (rig, report, the switch reads of the run, or None)."""
    common, fw = d09._mods()
    d09._set(monkeypatch, WB, switch)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    rep = Path(tmp_path) / name
    blocked = len(ng.blocked_records())
    mark = len(reads) if reads is not None else 0
    assert d09._run(fw, mode, monkeypatch, ["--report", str(rep)]) == 0
    count = len(reads) - mark if reads is not None else None
    assert rep.is_file(), "the walker wrote no report"
    assert _escaped(blocked) == [], "a network attempt named a host of this file"
    return rig, d09._report(rep), count


def _host(report, host):
    hits = [h for h in report["hosts"] if h["host"] == host]
    assert len(hits) == 1, "a host was not walked exactly once (%d)" % len(hits)
    return hits[0]


def _kb_writes(rig):
    return [(q.table, q.kind()) for q in rig.client.executed if q.table != "kb_merchants"]


def _db_calls(rig):
    return [[q.table, [[n, list(a), k] for n, a, k in q.ops]] for q in rig.client.executed]


def _products(rig):
    return {p["id"]: p for p in rig.client.rows("kb_products")}


def _attr_counts(counts):
    """The six counts of the unit, 0 when absent, in COUNT_NAMES order."""
    return {k: counts.get(k, 0) for k in COUNT_NAMES}


def _want(**short):
    """COUNT_NAMES -> 0, except the short names given."""
    out = dict.fromkeys(COUNT_NAMES, 0)
    for name, value in short.items():
        out[COUNT_NAMES[SHORT_NAMES.index(name)]] = value
    return out


def _kept(rep, rig, host, brand, title):
    """The host's product ``title`` was kept from its attribute: counted
    ``brand_from_attr`` (no ``no_brand``, no wait) and stored under
    kb_product_id(brand, title) with ``brand`` as written. (pid, host report)."""
    from app.services import kb_service as kb

    pid = kb.kb_product_id(brand, title)
    assert pid is not None, "no juice id for the expected brand and title"
    h = _host(rep, host)
    assert h["reason"] == "ok"
    assert h["counts"].get("brand_from_attr") == 1, "the attribute's brand was not taken: %r" % (h["counts"],)
    assert h["counts"].get("no_brand", 0) == 0 and h["counts"].get("brand_attr_wait", 0) == 0
    prods = _products(rig)
    assert pid in prods, "no product row under kb_product_id(<term stripped>, title)"
    assert prods[pid]["brand"] == brand, "the stored brand is not the term as written, stripped"
    return pid, h


def _waited(rep, rig, host, reason, n):
    """The host's ``n`` products all waited as ``reason``: nothing stored,
    ``no_brand`` counted as today, ``brand_attr_wait`` and exactly that reason."""
    h = _host(rep, host)
    assert h["reason"] == "ok"
    assert _attr_counts(h["counts"]) == _want(wait=n, **{reason: n}), (
        "the products did not wait as %s: %r" % (reason, h["counts"]))
    assert h["counts"].get("no_brand") == n, "no_brand is not counted as today"
    assert (h["kept"], h["offers"]) == (0, 0)
    assert _kb_writes(rig) == [], "a waiting product was stored"
    return h


def _six(msg):
    """The six integers of an ON line (from_attr, wait, missing, ambiguous,
    unresolved, conflict), each named once by its count name or its short name;
    None for any other line."""
    out = []
    for count, short in zip(COUNT_NAMES, SHORT_NAMES, strict=True):
        hits = re.findall(r"(?<![A-Za-z0-9_])(?:%s|%s)=(\d+)(?![0-9])" % (count, short), msg)
        if len(hits) != 1:
            return None
        out.append(int(hits[0]))
    return tuple(out)


def _names_host(msg, host):
    return re.search(r"(^|\s)host=%s(\s|$)" % re.escape(host), msg) is not None


def _logger_calls():
    """Every ``logger.<level>(...)`` call of the walker module: (format node, call node)."""
    tree = ast.parse((ROOT / "scripts" / "cron_feed_walker.py").read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger" and node.args):
            out.append((node.args[0], node))
    return out


def _snap(monkeypatch, tmp_path, caplog, world, switch, tag):
    """A dry run and an apply run of ``world`` with the switch at ``switch``,
    recorded whole: requests, waits, events, client calls, stored ids, report and
    the job's log records."""
    out = {}
    for mode in ("true", "apply"):
        merchants, routes = world()
        start = len(caplog.records)
        rig, rep, _ = _walk(monkeypatch, tmp_path, merchants, routes, mode=mode, switch=switch,
                            name="%s_%s.json" % (tag, mode))
        # copies taken now: a later rig chains through this rig's PoliteFetcher seam
        out[mode] = {"fetches": [dict(f) for f in rig.fetches], "sleeps": list(rig.sleeps),
                     "events": [list(e) for e in rig.events], "pf": [dict(k) for k in rig.pf_kwargs],
                     "db": _db_calls(rig), "products": sorted(_products(rig)), "report": rep,
                     "logs": [[r.name, r.levelno, r.getMessage()] for r in caplog.records[start:]
                              if r.name in G2_LOGGERS]}
    return out


# ---------------------------------------------------------------------------
# worlds
# ---------------------------------------------------------------------------

def _w1():
    """Two Woo hosts whose brand-less products carry brand attributes of every
    kind (a resolving pa_brand, a category house, two terms, a placeholder, a
    conflicting title, a counterfeit title, an Arabic term) next to a branded
    product, and one Shopify host (P01, P04)."""
    a = [
        _woo(WOO_A, 1, T["amber"], attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 2, T["cedar"], brands=("Brand Bee",), attributes=[_att("Brand", ["Chanel"])]),
        _woo(WOO_A, 3, T["iris"], categories=[_ref(15, "Dior"), _ref(16, "Perfume")]),
        _woo(WOO_A, 4, T["saffron"], attributes=[_pa_brand("Dior", "Chanel")]),
        _woo(WOO_A, 5, T["rose"], attributes=[_pa_brand("Generic")]),
        _woo(WOO_A, 6, T_CHANEL_OUD, attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 7, T_INSPIRED, attributes=[_pa_brand("Dior")]),
    ]
    b = [
        _woo(WOO_B, 1, T["musk"], brands=None, attributes=[_att("Brand", ["Lattafa"])]),
        _woo(WOO_B, 2, T["fig"], attributes=[_pa_brand(DIOR_AR)]),
    ]
    merchants = [_woo_row(WOO_A, 1), _woo_row(WOO_B, 2), d09._merchant(SHOP_C, rank=3)]
    routes = _merge(_woo_routes(WOO_A, a), _woo_routes(WOO_B, b), _shop_routes(SHOP_C, [d09._shop_product(0)]))
    return merchants, routes


def _w1_anchor(snap):
    """The W1 walk as today's reader walks it: every brand-less product counted
    no_brand, nothing stored for it, no line or count of the unit."""
    from app.services import kb_service as kb

    shop = d09._shop_product(0)
    stored = {kb.kb_product_id("Brand Bee", T["cedar"]), kb.kb_product_id(shop["vendor"], shop["title"])}
    assert None not in stored
    for mode, s in snap.items():
        hosts = s["report"]["hosts"]
        assert [h["host"] for h in hosts] == [WOO_A, WOO_B, SHOP_C], mode
        a, b, c = hosts
        assert (a["reason"], a["products"], a["kept"], a["offers"], a["counts"]) == (
            "ok", 7, 1, 1, {"no_brand": 5, "counterfeit": 1}), mode
        assert (b["reason"], b["products"], b["kept"], b["offers"], b["counts"]) == (
            "ok", 2, 0, 0, {"no_brand": 2}), mode
        assert (c["reason"], c["products"], c["kept"], c["offers"], c["counts"]) == ("ok", 1, 1, 1, {}), mode
        assert not [m for _n, _l, m in s["logs"] if "attr" in m or _six(m) is not None], mode
    assert set(snap["apply"]["products"]) == stored
    assert snap["true"]["products"] == []


def _shop_world():
    """Two Shopify hosts (a product without a vendor, one whose tags name a house)."""
    merchants = [d09._merchant(SHOP_C, rank=1), d09._merchant(SHOP_D, rank=2)]
    c = [d09._shop_product(0), d09._shop_product(1, vendor=""),
         d09._shop_product(2, vendor="", tags=["Dior", "fragrance"])]
    routes = _merge(_shop_routes(SHOP_C, c), _shop_routes(SHOP_D, [d09._shop_product(3)]))
    return merchants, routes


def _r19_world():
    """Woo A: four kept (pa_brand, name Brand, a cased taxonomy, a lower-case
    name with another taxonomy; houses of the lexicon only and of the keywords
    only among them), one ambiguous, two unresolved, three conflicts. Woo B: one
    kept, two missing. One Shopify host."""
    a = [
        _woo(WOO_A, 1, T["amber"], attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 2, T["cedar"], attributes=[_att("Brand", ["Lattafa"])]),
        _woo(WOO_A, 3, T["iris"], attributes=[_att("House", ["Kayali"], taxonomy=" PA_BRAND ", aid=7)]),
        _woo(WOO_A, 4, T["pearl"], attributes=[_att("brand", ["Armani"], taxonomy="pa_designer", aid=8)]),
        _woo(WOO_A, 5, T["plum"], attributes=[_pa_brand("Dior", "Chanel")]),
        _woo(WOO_A, 6, T["teak"], attributes=[_pa_brand("Generic")]),
        _woo(WOO_A, 7, T["mint"], attributes=[_pa_brand("Qelvora Parfums")]),
        _woo(WOO_A, 8, T_CHANEL_OUD, attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 9, T_RASASI, attributes=[_pa_brand("Lattafa")]),
        _woo(WOO_A, 10, T_TOM_FORD, attributes=[_pa_brand("Creed")]),
    ]
    b = [
        _woo(WOO_B, 1, T["lotus"], attributes=[_att(" BRAND ", ["Rasasi"])]),
        _woo(WOO_B, 2, T["birch"]),
        _woo(WOO_B, 3, T["jasmine"], attributes=[_att("Designer", ["Dior"], taxonomy="pa_designer", aid=5)]),
    ]
    merchants = [_woo_row(WOO_A, 1), _woo_row(WOO_B, 2), d09._merchant(SHOP_C, rank=3)]
    routes = _merge(_woo_routes(WOO_A, a), _woo_routes(WOO_B, b), _shop_routes(SHOP_C, [d09._shop_product(0)]))
    return merchants, routes


def _r21_world():
    """Two Woo hosts of several products each, one Shopify host, one host of
    another mechanism (no reader)."""
    a = [
        _woo(WOO_A, 1, T["amber"], attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 2, T["iris"]),
        _woo(WOO_A, 3, T["cedar"], brands=("Brand Bee",)),
    ]
    b = [
        _woo(WOO_B, 1, T["musk"], attributes=[_att("Brand", ["Lattafa"])]),
        _woo(WOO_B, 2, T["rose"], attributes=[_pa_brand("Generic")]),
    ]
    merchants = [_woo_row(WOO_A, 1), _woo_row(WOO_B, 2), d09._merchant(SHOP_C, rank=3),
                 d09._merchant(OTHER_E, mechanism="magento_graphql", rank=4)]
    routes = _merge(_woo_routes(WOO_A, a), _woo_routes(WOO_B, b), _shop_routes(SHOP_C, [d09._shop_product(0)]))
    return merchants, routes


# ---------------------------------------------------------------------------
# RED rows (24 ids)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", ON_VALUES, ids=list(ON_VALUES))
def test_wb_r01_on_values_take_pa_brand_term(monkeypatch, tmp_path, value):
    """Each ON spelling takes the term of a pa_brand taxonomy attribute whose
    name is not "brand" (the taxonomy half of the name test)."""
    p = _woo(WOO_A, 1, T["amber"], attributes=[_pa_brand("Dior")])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]), switch=value)
    pid, h = _kept(rep, rig, WOO_A, "Dior", T["amber"])
    assert list(_products(rig)) == [pid]
    assert (h["products"], h["kept"], h["offers"]) == (1, 1, 1)


def test_wb_r02_keep_by_attribute_named_brand(monkeypatch, tmp_path):
    p = _woo(WOO_A, 1, T["cedar"], attributes=[_att("Brand", ["Lattafa"])])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]))
    _kept(rep, rig, WOO_A, "Lattafa", T["cedar"])


def test_wb_r03_keep_by_attribute_named_brand_any_case(monkeypatch, tmp_path):
    """The name is stripped and casefolded; the attribute carries no taxonomy key."""
    attr = _att(" BRAND ", ["Rasasi"])
    del attr["taxonomy"]
    p = _woo(WOO_A, 1, T["iris"], attributes=[attr])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]))
    _kept(rep, rig, WOO_A, "Rasasi", T["iris"])


def test_wb_r04_kept_brand_text_and_id(monkeypatch, tmp_path):
    """The stored brand is the term as the shop wrote it, stripped (never the
    folded house); the id is kb_product_id(<term stripped>, title)."""
    from app.services import kb_service as kb

    written = "Jean-Paul Gaultier"
    p = _woo(WOO_A, 1, T["saffron"], attributes=[_pa_brand("  " + written + " ")])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]))
    pid, _h = _kept(rep, rig, WOO_A, written, T["saffron"])
    assert pid == kb.kb_product_id(written, T["saffron"])
    rows = list(_products(rig).values())
    assert len(rows) == 1
    assert (rows[0]["id"], rows[0]["brand"], rows[0]["name"], rows[0]["identity_confidence"]) == (
        pid, written, T["saffron"], "medium")


def test_wb_r05_kept_rows_built_as_for_a_branded_product(monkeypatch, tmp_path):
    """The product, variant and offer rows (and the host's report line) of a
    product kept from its attribute equal those of its twin whose brands field
    names the same brand, walked today."""
    runs = {}
    for label, product, value in (
            ("field", _woo(WOO_A, 1, T["rose"], brands=("Dior",)), None),
            ("attr", _woo(WOO_A, 1, T["rose"], attributes=[_pa_brand("Dior")]), "true")):
        rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [product]), switch=value,
                            name="r05_%s.json" % label)
        h = _host(rep, WOO_A)
        runs[label] = {"rows": {t: rig.client.rows(t) for t in TABLES}, "writes": _kb_writes(rig),
                       "host": {k: h[k] for k in ("reason", "pages", "products", "kept", "offers", "samples",
                                                  "notes")},
                       "counts": h["counts"]}
    field, attr = runs["field"], runs["attr"]
    assert all(field["rows"][t] for t in TABLES), "the branded twin is not stored today"
    assert field["counts"] == {}
    assert attr["counts"].get("brand_from_attr") == 1, "the attribute's brand was not taken: %r" % (attr["counts"],)
    assert attr["rows"] == field["rows"], "the kept product's rows are not the branded twin's"
    assert attr["writes"] == field["writes"]
    assert attr["host"] == field["host"]
    assert _attr_counts(attr["counts"]) == _want(from_attr=1)


def test_wb_r06_missing_no_attribute(monkeypatch, tmp_path):
    """No attribute at all: whatever else names a house (the description, the
    images, ``extensions``, the title) is never a source."""
    products = [
        _woo(WOO_A, 1, T["oud"]),
        _woo(WOO_A, 2, T["musk"], brands=None, attributes=[],
             description="<p>A Dior fragrance.</p>", short_description="<p>Dior</p>",
             images=[{"id": 31, "src": "https://%s/img/wb-2.jpg" % WOO_A, "name": "Dior", "alt": "Dior"}],
             extensions={"brand": {"name": "Dior"}}),
        _woo(WOO_A, 3, T_DIOR),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    _waited(rep, rig, WOO_A, "missing", 3)


def test_wb_r07_missing_inspired_by_only(monkeypatch, tmp_path):
    """Only attributes that fail the name test ("Inspired By", "Designer",
    "Collection"), each naming a house."""
    products = [
        _woo(WOO_A, 1, T["pearl"], attributes=[_att("Inspired By", ["Dior"], taxonomy="pa_inspired-by", aid=4)]),
        _woo(WOO_A, 2, T["lotus"], attributes=[_att("Designer", ["Chanel"], taxonomy="pa_designer", aid=5),
                                               _att("Collection", ["Kayali"], taxonomy="pa_collection", aid=6)]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    _waited(rep, rig, WOO_A, "missing", 2)


def test_wb_r08_missing_category_only(monkeypatch, tmp_path):
    p = _woo(WOO_A, 1, T["coral"], categories=[_ref(15, "Dior"), _ref(16, "Eau de Parfum")])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]))
    _waited(rep, rig, WOO_A, "missing", 1)


def test_wb_r09_missing_tag_only(monkeypatch, tmp_path):
    p = _woo(WOO_A, 1, T["birch"], tags=[_ref(21, "Dior")])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]))
    _waited(rep, rig, WOO_A, "missing", 1)


def test_wb_r10_ambiguous_two_terms(monkeypatch, tmp_path):
    p = _woo(WOO_A, 1, T["plum"], attributes=[_pa_brand("Dior", "Chanel")])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]))
    _waited(rep, rig, WOO_A, "ambiguous", 1)


def test_wb_r11_ambiguous_two_attributes(monkeypatch, tmp_path):
    """Two attributes pass the name test: ambiguous, whether their terms differ or agree."""
    products = [
        _woo(WOO_A, 1, T["jasmine"], attributes=[_att("Brand", ["Dior"]), _pa_brand("Chanel")]),
        _woo(WOO_A, 2, T["ivory"], attributes=[_att("Brand", ["Dior"]), _pa_brand("Dior")]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    _waited(rep, rig, WOO_A, "ambiguous", 2)


def test_wb_r12_ambiguous_zero_terms(monkeypatch, tmp_path):
    p = _woo(WOO_A, 1, T["golden"], attributes=[_pa_brand()])
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, [p]))
    _waited(rep, rig, WOO_A, "ambiguous", 1)


def test_wb_r13_unresolved_unknown_house(monkeypatch, tmp_path):
    """A house list A lacks, and a part of a house's name (whole-value equality)."""
    products = [
        _woo(WOO_A, 1, T["mint"], attributes=[_pa_brand("Qelvora Parfums")]),
        _woo(WOO_A, 2, T["sand"], attributes=[_pa_brand("Marly")]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    _waited(rep, rig, WOO_A, "unresolved", 2)


def test_wb_r14_unresolved_shop_own_name(monkeypatch, tmp_path):
    """The shop's own name, also when it carries a house as a whole word (never a substring)."""
    products = [
        _woo(WOO_A, 1, T["night"], attributes=[_pa_brand(SHOP_NAME_A)]),
        _woo(WOO_A, 2, T["moss"], attributes=[_att("Brand", [SHOP_NAME_HOUSE])]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    _waited(rep, rig, WOO_A, "unresolved", 2)


def test_wb_r15_unresolved_placeholder(monkeypatch, tmp_path):
    products = [
        _woo(WOO_A, 1, T["teak"], attributes=[_pa_brand("Generic")]),
        _woo(WOO_A, 2, T["sand"], attributes=[_pa_brand("Other")]),
        _woo(WOO_A, 3, T["moss"], attributes=[_pa_brand("N/A")]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    _waited(rep, rig, WOO_A, "unresolved", 3)


def test_wb_r16_unresolved_arabic_term(monkeypatch, tmp_path):
    """Arabic-script terms wait unresolved: DIOR_AR (ruling ORCH-WB-B's own
    example) and TOM_FORD_AR. data/fragrance_lexicon.json lists DIOR_AR among its
    houses, so this row holds only when an Arabic-script term resolves to no
    house of list A (the spec: the list is Latin until CK3a and CK2c)."""
    products = [
        _woo(WOO_A, 1, T["tide"], attributes=[_pa_brand(DIOR_AR)]),
        _woo(WOO_A, 2, T["silk"], attributes=[_att("Brand", [TOM_FORD_AR])]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    _waited(rep, rig, WOO_A, "unresolved", 2)


def test_wb_r17_conflict_title_names_another_house(monkeypatch, tmp_path):
    """The term resolves (Dior) but the title names another house (Chanel): it
    waits. A title naming a house contained in the term's house (Armani inside
    Giorgio Armani) is no conflict: that product is kept."""
    from app.services import kb_service as kb

    products = [
        _woo(WOO_A, 1, T_CHANEL, attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 2, T_ARMANI, attributes=[_pa_brand("Giorgio Armani")]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    h = _host(rep, WOO_A)
    assert _attr_counts(h["counts"]) == _want(from_attr=1, wait=1, conflict=1), h["counts"]
    assert h["counts"].get("no_brand") == 1
    pid = kb.kb_product_id("Giorgio Armani", T_ARMANI)
    prods = _products(rig)
    assert pid is not None and list(prods) == [pid]
    assert prods[pid]["brand"] == "Giorgio Armani"


def test_wb_r18_wait_is_the_sum_of_reasons(monkeypatch, tmp_path):
    """One host of every outcome: the wait count equals the sum of the four
    reasons and equals no_brand; the kept-from-attribute product is not no_brand."""
    from app.services import kb_service as kb

    products = [
        _woo(WOO_A, 1, T["amber"], attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 2, T["cedar"], brands=("Brand Bee",)),
        _woo(WOO_A, 3, T["iris"]),
        _woo(WOO_A, 4, T["pearl"], attributes=[_att("Inspired By", ["Dior"], taxonomy="pa_inspired-by", aid=4)]),
        _woo(WOO_A, 5, T["golden"], attributes=[_pa_brand()]),
        _woo(WOO_A, 6, T["teak"], attributes=[_pa_brand("Generic")]),
        _woo(WOO_A, 7, T["mint"], attributes=[_pa_brand("Qelvora Parfums")]),
        _woo(WOO_A, 8, T["night"], attributes=[_pa_brand(SHOP_NAME_A)]),
        _woo(WOO_A, 9, T_CHANEL_OUD, attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 10, T_INSPIRED_ROSE, attributes=[_pa_brand("Dior")]),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    h = _host(rep, WOO_A)
    c = h["counts"]
    assert _attr_counts(c) == _want(from_attr=1, wait=7, missing=2, ambiguous=1, unresolved=3, conflict=1), c
    assert c.get("brand_attr_wait") == sum(c.get(k, 0) for k in COUNT_NAMES[2:]) == c.get("no_brand")
    assert c.get("counterfeit") == 1
    assert (h["products"], h["kept"], h["offers"]) == (10, 2, 2)
    assert set(_products(rig)) == {kb.kb_product_id("Dior", T["amber"]), kb.kb_product_id("Brand Bee", T["cedar"])}


def test_wb_r19_on_line_six_integers_per_woo_host(monkeypatch, tmp_path, caplog):
    """ONE extra INFO line per Woo host walk, after today's per-host line, with
    the prefix, host=<host> and the host's six counts; none for a Shopify host."""
    common, fw = d09._mods()
    prefix = d09._attr(fw, "PREFIX")
    merchants, routes = _r19_world()
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep, _ = _walk(monkeypatch, tmp_path, merchants, routes, mode="true", name="r19.json")
    recs = [r for r in caplog.records[start:] if r.name in G2_LOGGERS]
    msgs = [r.getMessage() for r in recs]
    lines = [i for i, m in enumerate(msgs) if _six(m) is not None]
    assert len(lines) == 2, "one ON line per Woo host walk, none for the Shopify host (got %d)" % len(lines)
    want = {WOO_A: (4, 6, 0, 1, 2, 3), WOO_B: (1, 2, 2, 0, 0, 0)}
    for host, six in want.items():
        mine = [i for i in lines if _names_host(msgs[i], host)]
        assert len(mine) == 1, "host %s: %d ON lines" % (host, len(mine))
        i = mine[0]
        assert recs[i].levelno == logging.INFO and prefix in msgs[i]
        assert _six(msgs[i]) == six, "host %s: %r" % (host, msgs[i])
        today = [j for j, m in enumerate(msgs) if _names_host(m, host) and PER_HOST_LINE.match(m)]
        assert len(today) == 1 and today[0] < i, "host %s: the ON line does not follow today's line" % host
        assert tuple(_attr_counts(_host(rep, host)["counts"]).values()) == six
    assert not [i for i in lines if _names_host(msgs[i], SHOP_C)]
    assert _host(rep, SHOP_C)["reason"] == "ok"


def test_wb_r20_on_logs_names_and_integers_only(monkeypatch, tmp_path, caplog):
    """With the switch ON no log record carries a title, a term or an attribute
    text; the ON line has a constant format, %s / %d only, and its arguments are
    the prefix, the host, constant words and integers."""
    common, fw = d09._mods()
    prefix = d09._attr(fw, "PREFIX")
    products = [
        _woo(WOO_A, 1, T_VEX["kept"], attributes=[_pa_brand("Kayali")]),
        _woo(WOO_A, 2, T_VEX["unknown"], attributes=[_pa_brand("Qelvora Parfums")]),
        _woo(WOO_A, 3, T_VEX["arabic"], attributes=[_pa_brand(TOM_FORD_AR)]),
        _woo(WOO_A, 4, T_VEX["conflict"], attributes=[_pa_brand("Creed")]),
        _woo(WOO_A, 5, T_VEX["missing"], attributes=[_att("Inspired By", ["Zandrilux"], taxonomy="pa_inspired-by")]),
    ]
    hidden = [VEX, "Kayali", "Qelvora", TOM_FORD_AR, "Creed", "Tom Ford", "Zandrilux", "Perfume House",
              "Inspired By"] + list(T_VEX.values())
    caplog.set_level(logging.DEBUG)
    start = len(caplog.records)
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products), name="r20.json")
    recs = caplog.records[start:]
    lines = [r for r in recs if r.name in G2_LOGGERS and _six(r.getMessage()) is not None]
    assert len(lines) == 1, "one ON line for the Woo host walk (got %d)" % len(lines)
    line = lines[0]
    assert line.levelno == logging.INFO and _names_host(line.getMessage(), WOO_A)
    assert _six(line.getMessage()) == (1, 4, 1, 0, 2, 1)
    assert isinstance(line.msg, str) and WOO_A not in line.msg, "the ON line has no constant format"
    assert isinstance(line.args, tuple) and line.args
    for arg in line.args:
        word_like = isinstance(arg, str) and re.fullmatch(r"[a-z][a-z_]{0,31}", arg) is not None
        ok = (isinstance(arg, int) and not isinstance(arg, bool)) or word_like or arg in (prefix, WOO_A)
        assert ok, "the ON line carries a value that is not the host, a constant word or an int"
    for rec in recs:
        msg = rec.getMessage().casefold()
        for text in hidden:
            assert text.casefold() not in msg, "a title, term or attribute text reached the log"
    calls = _logger_calls()
    assert all(isinstance(f, ast.Constant) and isinstance(f.value, str) for f, _ in calls)
    mine = [c for f, c in calls if "from_attr" in f.value]
    assert mine, "no logger call of the walker carries the ON line"
    for call in mine:
        assert set(re.findall(r"%.", call.args[0].value.replace("%%", ""))) <= {"%s", "%d"}
        assert not call.keywords
        for node in ast.walk(call):
            assert not isinstance(node, ast.JoinedStr)
            assert not (isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("str", "repr", "format")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("format", "join", "dumps")


def test_wb_r21_one_switch_read_per_woo_host_walk(monkeypatch, tmp_path):
    """ON or OFF, the switch is read once per Woo host walk (two here, several
    products each), never per product, never for the Shopify or the other host."""
    reads = _switch_reads(monkeypatch)
    for n, value in enumerate(("true", None, "false")):
        merchants, routes = _r21_world()
        rig, rep, got = _walk(monkeypatch, tmp_path, merchants, routes, mode="true", switch=value,
                              name="r21_%d.json" % n, reads=reads)
        assert [(h["host"], h["reason"]) for h in rep["hosts"]] == [
            (WOO_A, "ok"), (WOO_B, "ok"), (SHOP_C, "ok"), (OTHER_E, "no_reader")]
        assert got == 2, "switch %r: %d reads of the switch for two Woo host walks" % (value, got)


# ---------------------------------------------------------------------------
# PIN rows (green at base, green at GREEN)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", OFF_VALUES, ids=list(OFF_IDS))
def test_wb_p01_off_identity(monkeypatch, tmp_path, caplog, value):
    """Switch OFF (unset, empty, false, 0, padded off, garbage, apply): the W1
    walk equals the walk with the variable removed, request for request, row for
    row, count for count and log line for log line, and it is today's walk."""
    caplog.set_level(logging.INFO)
    ref = _snap(monkeypatch, tmp_path, caplog, _w1, None, "ref")
    got = _snap(monkeypatch, tmp_path, caplog, _w1, value, "got")
    assert got == ref, "switch %r: the walk moved" % (value,)
    _w1_anchor(got)


def test_wb_p02_brands_field_wins(monkeypatch, tmp_path):
    """ON, a non-empty brands field wins over every attribute shape (a resolving
    term, two brand attributes, a placeholder, another house): rows and counts
    equal the OFF walk; no count of the unit."""
    products = [
        _woo(WOO_A, 1, T["amber"], brands=("Brand Bee",), attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 2, T["cedar"], brands=("Lattafa",), attributes=[_att("Brand", ["Dior"]), _pa_brand("Chanel")]),
        _woo(WOO_A, 3, T["iris"], brands=("Rasasi",), attributes=[_pa_brand("Generic")]),
        _woo(WOO_A, 4, T_CHANEL_SAFFRON, brands=("Chanel",), attributes=[_pa_brand("Dior")]),
    ]
    runs = {}
    for label, value in (("off", None), ("on", "true")):
        rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products), switch=value,
                            name="p02_%s.json" % label)
        h = _host(rep, WOO_A)
        runs[label] = {"rows": {t: rig.client.rows(t) for t in TABLES},
                       "host": {k: h[k] for k in ("reason", "products", "kept", "offers", "samples")},
                       "counts": {k: v for k, v in h["counts"].items() if v}}
    assert runs["on"] == runs["off"], "a non-empty brands field did not win"
    assert runs["on"]["counts"] == {}
    assert runs["on"]["host"]["kept"] == 4
    assert sorted(p["brand"] for p in runs["on"]["rows"]["kb_products"]) == ["Brand Bee", "Chanel", "Lattafa",
                                                                             "Rasasi"]


def test_wb_p03_guards_run_first(monkeypatch, tmp_path):
    """ON, a counterfeit title with a resolving brand attribute ends counterfeit:
    no count of the unit, no no_brand, nothing stored for it."""
    from app.services import kb_service as kb

    products = [
        _woo(WOO_A, 1, T_INSPIRED, attributes=[_pa_brand("Dior")]),
        _woo(WOO_A, 2, T_REPLICA, attributes=[_att("Brand", ["Lattafa"])]),
        _woo(WOO_A, 3, T["iris"], brands=("Brand Bee",)),
    ]
    rig, rep, _ = _walk(monkeypatch, tmp_path, *_one_woo(WOO_A, products))
    h = _host(rep, WOO_A)
    assert {k: v for k, v in h["counts"].items() if v} == {"counterfeit": 2}
    assert list(_products(rig)) == [kb.kb_product_id("Brand Bee", T["iris"])]
    assert (h["products"], h["kept"], h["offers"]) == (3, 1, 1)


def test_wb_p04_off_no_new_line_and_today_per_host_lines(monkeypatch, tmp_path, caplog):
    """Switch OFF: no line of the unit, and each host's per-host line is today's, byte for byte."""
    common, fw = d09._mods()
    prefix = d09._attr(fw, "PREFIX")
    want = {
        WOO_A: "%s host=%s reason=ok pages=1 products=7 kept=1 offers=1 no_brand=5 no_jsonld=0 multi_offer=0 non_fragrance=0 counterfeit=1 accessory=0 variable_spread=0 no_identity=0 refused_product=0 no_variant=0 no_price=0 price_disagrees=0 off_host=0 refused_row=0 page_cap=0" % (prefix, WOO_A),
        WOO_B: "%s host=%s reason=ok pages=1 products=2 kept=0 offers=0 no_brand=2 no_jsonld=0 multi_offer=0 non_fragrance=0 counterfeit=0 accessory=0 variable_spread=0 no_identity=0 refused_product=0 no_variant=0 no_price=0 price_disagrees=0 off_host=0 refused_row=0 page_cap=0" % (prefix, WOO_B),
        SHOP_C: "%s host=%s reason=ok pages=1 products=1 kept=1 offers=1 no_brand=0 no_jsonld=0 multi_offer=0 non_fragrance=0 counterfeit=0 accessory=0 variable_spread=0 no_identity=0 refused_product=0 no_variant=0 no_price=0 price_disagrees=0 off_host=0 refused_row=0 page_cap=0" % (prefix, SHOP_C),
    }
    caplog.set_level(logging.INFO)
    for n, value in enumerate((None, "false", "garbage")):
        merchants, routes = _w1()
        start = len(caplog.records)
        _walk(monkeypatch, tmp_path, merchants, routes, mode="true", switch=value, name="p04_%d.json" % n)
        msgs = [r.getMessage() for r in caplog.records[start:] if r.name in G2_LOGGERS]
        assert not [m for m in msgs if "attr" in m or _six(m) is not None], "a line of the unit, switch %r" % (value,)
        for host, line in want.items():
            assert [m for m in msgs if _names_host(m, host)] == [line], (value, host)


def test_wb_p05_switch_never_read_for_shopify_or_other_hosts(monkeypatch, tmp_path):
    reads = _switch_reads(monkeypatch)
    for n, value in enumerate(("true", None)):
        merchants = [d09._merchant(SHOP_C, rank=1), d09._merchant(SHOP_D, rank=2),
                     d09._merchant(OTHER_E, mechanism="magento_graphql", rank=3)]
        routes = _merge(_shop_routes(SHOP_C, [d09._shop_product(0)]), _shop_routes(SHOP_D, [d09._shop_product(1)]))
        rig, rep, got = _walk(monkeypatch, tmp_path, merchants, routes, mode="true", switch=value,
                              name="p05_%d.json" % n, reads=reads)
        assert [(h["host"], h["reason"]) for h in rep["hosts"]] == [
            (SHOP_C, "ok"), (SHOP_D, "ok"), (OTHER_E, "no_reader")]
        assert got == 0, "switch %r: the switch was read %d times for Shopify and other host walks" % (value, got)


def test_wb_p06_shopify_walk_unchanged_with_switch_on(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    off = _snap(monkeypatch, tmp_path, caplog, _shop_world, None, "p06_off")
    on = _snap(monkeypatch, tmp_path, caplog, _shop_world, "true", "p06_on")
    assert on == off, "the Shopify walk moved with the switch on"
    hosts = on["apply"]["report"]["hosts"]
    assert [(h["host"], h["reason"], h["kept"]) for h in hosts] == [(SHOP_C, "ok", 1), (SHOP_D, "ok", 1)]
    assert hosts[0]["counts"] == {"no_brand": 2}


def test_wb_p07_house_list_premises():
    """The premises of the rows over the two sources of list A: the terms that
    must resolve do, the terms that must not do not (DIOR_AR apart, see R16),
    the union is needed (one house of the lexicon only, one of the keywords
    only), and every title passes the guards and names exactly the houses the
    rows assume."""
    from app.services import price_service as ps
    from scripts import seed_spec_spine as ssp

    lex, kw = _sources()
    houses = (lex | kw) - {""}
    for term in ACCEPTED_TERMS:
        assert _fold(term) in houses, "a term the rows keep is not a house of list A: %r" % term
    for term in UNRESOLVED_TERMS:
        assert _fold(term) not in houses, "a term the rows expect unresolved is a house of list A: %r" % term
    assert "kayali" in lex and "kayali" not in kw
    assert "armani" in kw and "armani" not in lex
    plain = list(T.values()) + [T_VEX[k] for k in ("kept", "unknown", "arabic", "missing")]
    for title in plain + list(NAMED):
        assert _named(title, houses) == NAMED.get(title, set()), title
        assert ssp._has_fragrance_signal(title), title
        assert not ps.is_counterfeit_listing(title), title
        assert not ps.is_accessory_for_category(title, "fragrances"), title
    for title in COUNTERFEIT_TITLES:
        assert ssp._has_fragrance_signal(title) and ps.is_counterfeit_listing(title), title
