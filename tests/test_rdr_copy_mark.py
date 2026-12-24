"""RDR-COPY rows: the nightly reader does not store a product whose title, brand field, option text or address marks it
as a copy of another brand's perfume (off by default).

The words live in one module, scripts/copy_marks.py: families of marks matched as normalised words in the title, the
brand field, each option text, each kind (type, tags, categories) and the last part of the address, a stop list for
ordinary uses, genuine lines named with such a word, "<house> type", a maker at the title's end and another house in a
bracket of the title. A mark anywhere but in a kind gives the outcome copy; a mark that stands only in a kind gives
the outcome noted (counted and sampled, never dropped); a host of the operator's own-brand setting is read for its
own-brand products only. The switch is off unless set; dry counts and samples; apply drops a copy before any row.
RED rows (test_rdr_copy_rNN_*) fail at base on an AssertionError inside their body (the module and every new name
come through `_cm` and `_need`); CONTROL rows (test_rdr_copy_cNN_*) pass at base and after the build. Every title,
brand and host here is invented (houses "Maison Exemple" and "Quorvelle", the own brand "Exemple Copies", hosts under
the reserved name example.test); the one real house stands only in r07, which checks the committed genuine-line
entry by value. The D09 rig answers every request and records every client call, so no request leaves the test.
Failure messages name fields and counts only. Arabic text is written with escapes (the file stays ASCII).
"""
import ast
import dataclasses
import hashlib
import importlib
import importlib.util
import inspect
import json
import logging
import os
import re
from urllib.parse import quote

import pytest

PREFIX = "[FEED_WALKER]"
UNIT = PREFIX + " copy"
COMMON_LOGGER = "kb_seed_common"
INFO = logging.INFO
WARNING = logging.WARNING

COPY_FLAG = "ENABLE_FEED_WALKER_COPY_MARK"
OWN_SETTING = "FEED_WALKER_OWN_BRAND_HOSTS"
DRY = "true"
APPLY = "apply"
OFF_VALUES = ("", "false", "0", "no", "off", "dry", "garbage", " OFF ")
MODE_TABLE = ((None, "off"), ("", "off"), ("false", "off"), ("0", "off"), ("no", "off"), ("off", "off"),
              ("dry", "off"), ("garbage", "off"), (" OFF ", "off"), ("true", "dry"), ("1", "dry"), ("yes", "dry"),
              ("on", "dry"), (" TRUE ", "dry"), ("apply", "apply"), (" Apply ", "apply"))

HOUSE = "Maison Exemple"
OWN = "Exemple Copies"
SHOP_C = "copy-shop.example.test"
WOO_C = "copy-woo.example.test"
LIST_C = "copy-list.example.test"
PERF_C = "copy-perf.example.test"

#: the places a form is read in
ALL = ("title", "kind", "address")
KA = ("kind", "address")
TK = ("title", "kind")
#: the version of the list
VERSION = 3
#: the word families in order: (family, ((form, places, needs an object), ...)); "<house> type" (brand_type), a maker at
#: the title's end (maker) and a house in a bracket of the title (bracket) are families without a form of their own
FAMILIES = (
    ("inspired", (("inspired", ALL, False),)),
    ("inspiration", (("inspiration of", ALL, False), ("inspiration from", ALL, False), ("inspirations of", ALL, False),
                     ("our inspiration", ALL, False), ("inspiration", ALL, False))),
    ("impression", (("impression of", ALL, False), ("impressions of", ALL, False), ("our impression", ALL, False),
                    ("impression", ALL, False))),
    ("matching", (("matching", ALL, False),)),
    ("dupe", (("dupe", ALL, False), ("dupes", ALL, False))),
    ("clone", (("clone", ALL, False), ("clones", ALL, False))),
    ("replica", (("replica", ALL, False),)),
    ("copy_words", (("imitation", ALL, False), ("imitations", ALL, False), ("copy", TK, False),
                    ("copycat", ALL, False), ("copycats", ALL, False), ("knockoff", ALL, False),
                    ("knockoffs", ALL, False), ("knock off", ALL, False), ("knock offs", ALL, False),
                    ("lookalike", ALL, False), ("lookalikes", ALL, False), ("look alike", ALL, False),
                    ("look alikes", ALL, False), ("fake", ALL, False), ("fakes", ALL, False), ("replicas", ALL, False),
                    ("homage", ALL, False))),
    ("alternative", (("alternative to", ALL, True), ("alternative", KA, False), ("alternatives", KA, False))),
    ("version_of", (("version of", ALL, True), ("our version", ALL, False), ("our versions", ALL, False))),
    ("ar_inspired", (("\u0645\u0633\u062a\u0648\u062d\u0649", ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627\u0629", ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627", ALL, False))),
    ("ar_substitute", (("\u0628\u062f\u064a\u0644", ALL, False), ("\u0628\u062f\u064a\u0644\u0629", ALL, False),
                       ("\u0643\u0628\u062f\u064a\u0644", ALL, False), ("\u0628\u062f\u0627\u0626\u0644", ALL, False),
                       ("\u0628\u062f\u0627\u064a\u0644", ALL, False),
                       ("\u0628\u062f\u064a\u0644\u0627\u062a", ALL, False))),
    ("ar_lookalike", (("\u0634\u0628\u064a\u0647", ALL, False), ("\u0634\u0628\u064a\u0647\u0629", ALL, False),
                      ("\u0634\u0628\u064a\u0647\u0627\u062a", ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647", ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647\u0629", ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647\u0627\u062a", ALL, False))),
    ("ar_imitation", (("\u062a\u0642\u0644\u064a\u062f", ALL, False), ("\u0645\u0642\u0644\u062f", ALL, False),
                      ("\u0645\u0642\u0644\u062f\u0629", ALL, False),
                      ("\u0645\u0642\u0644\u062f\u0627\u062a", ALL, False),
                      ("\u0645\u0642\u0644\u062f\u064a\u0646", ALL, False))),
    ("ar_copy", (("\u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644", ALL, False),
                 ("\u0646\u0633\u062e\u0629 \u0645\u0646", ALL, True), ("\u0646\u0633\u062e \u0645\u0646", ALL, True),
                 ("\u0643\u0648\u0628\u064a", ALL, False))),
    ("ar_replica", (("\u0631\u064a\u0628\u0644\u064a\u0643\u0627", ALL, False),)),
    ("ar_matching", (("\u0645\u0637\u0627\u0628\u0642", ALL, False),
                     ("\u0645\u0637\u0627\u0628\u0642\u0629", ALL, False),
                     ("\u0645\u0637\u0627\u0628\u0642\u0627\u062a", ALL, False))),
)
MATCHING_STOP = ("pair", "pairs", "set", "sets", "lotion", "lotions", "gel", "cream", "deodorant", "deo", "balm", "soap",
                 "candle", "bag", "pouch", "outfit", "accessories")
MATCHING_PERFUME = ("oil", "mist", "spray", "edp", "edt", "edc", "parfum", "perfume", "cologne", "attar")
VERSION_STOP = ("new", "latest", "updated", "travel", "mini", "limited", "special", "anniversary", "refill", "pocket",
                "intense", "feminine", "masculine", "men", "women", "original")
ALT_STOP = ("alcohol", "plastic", "aerosol")
TYPE_BEFORE = ("skin", "hair", "bottle", "blood", "body")
TYPE_NEXT = ("edp", "edt", "edc", "eau", "skin", "hair", "bottle")
#: the operator's ordinary words (a material, a colour, a mood): a one-token house of these is no other house
ORDINARY = ("oud", "rose", "musk", "amber", "blue", "black", "love", "mind", "classic")
#: the words of the denials, of type as an attribute label and of a maker's name
NEW_WORDS = (
    ("DENIED_FAMILIES", ("dupe", "clone", "replica", "copy_words", "ar_imitation", "ar_copy", "ar_replica")),
    ("DENIAL_WORDS", ("not", "non", "no", "without", "\u063a\u064a\u0631", "\u0644\u064a\u0633",
                      "\u0644\u064a\u0633\u062a", "\u0644\u0627", "\u0628\u062f\u0648\u0646", "\u0628\u0644\u0627")),
    ("ORIGINAL_WORDS", ("original", "authentic", "genuine", "\u0623\u0635\u0644\u064a",
                        "\u0623\u0635\u0644\u064a\u0629")),
    ("CONCENTRATION_WORDS", ("edp", "edt", "edc", "parfum", "extrait", "cologne")),
    ("TYPE_LABEL_NEXT", ("parfum", "extrait", "cologne")),
    ("TYPE_LABEL_BEFORE", ("fragrance", "perfume", "scent")),
    ("TYPE_LABEL_SCENTS", ("woody", "floral", "oriental", "fresh", "citrus", "spicy", "fruity", "aromatic", "aquatic",
                           "gourmand")),
    ("TYPE_LABEL_OIL", ("oil", "oils", "attar", "attars", "roll", "rollon", "roller", "rollerball", "rollerballs",
                        "mist", "mists", "\u0632\u064a\u062a", "\u0632\u064a\u0648\u062a", "\u0632\u064a\u062a\u064a",
                        "\u062f\u0647\u0646", "\u0631\u0648\u0644", "\u0631\u0648\u0644\u0631",
                        "\u0631\u0648\u0644\u0648\u0646", "\u0645\u064a\u0633\u062a", "\u0645\u0633\u062a")),
    ("MAKER_WORD", "by"),
    ("MAKER_STEP_WORDS", ("edp", "edt", "edc", "eau", "parfum", "extrait", "cologne", "elixir", "perfume", "fragrance",
                          "oil", "attar", "spray", "mist", "roll", "tester", "for", "men", "women", "man", "woman",
                          "unisex", "him", "her")),
    ("MAKER_NAME_WORDS", ("perfumes", "parfums", "fragrances", "perfumery", "parfumerie", "attars")))
#: the size units: a number with one of them glued to it, or with one of two characters or more as its next word, is a
#: size
UNITS = ("ml", "cl", "l", "ltr", "g", "gm", "gr", "kg", "mg", "oz", "fl", "\u0645\u0644", "\u0645\u0644\u064a",
         "\u062c\u0645", "\u063a", "\u063a\u0631\u0627\u0645", "\u0644\u062a\u0631")
LOG_KEYS = ("copy", "title", "kind", "address", "brand", "option", "brand_type", "listed", "noted", "stopped",
            "genuine", "error")
SAMPLE_CAPS = {"copy": 12, "noted": 4, "held": 4}
LIST_FMT = "%s copy_list mode=%s hosts=%d version=%d"
LIST_SKIPPED_FMT = "%s copy_list_skipped (%s)"
RULES_SKIPPED_FMT = "%s copy_rules_skipped (%s)"
HOST_FMT = ("%s copy host=%s perf=%s copy=%d title=%d kind=%d address=%d brand=%d option=%d brand_type=%d listed=%d "
            "noted=%d stopped=%d genuine=%d error=%d")
SAMPLE_FMT = "%s copy_sample host=%s outcome=%s place=%s word=%s brand=%s title=%s seen=%s"
SKIPPED_FMT = "%s copy_skipped host=%s (%s)"
TOTAL_FMT = ("%s copy_total mode=%s hosts=%d copy=%d title=%d kind=%d address=%d brand=%d option=%d brand_type=%d "
             "listed=%d noted=%d stopped=%d genuine=%d error=%d")
LINES_SKIPPED_FMT = "%s copy_lines_skipped (%s)"
UNIT_CALLS = ((" copy_list mode=", "info", LIST_FMT), (" copy_list_skipped ", "warning", LIST_SKIPPED_FMT),
              (" copy_rules_skipped ", "warning", RULES_SKIPPED_FMT),
              (" copy host=", "info", HOST_FMT), (" copy_sample ", "info", SAMPLE_FMT),
              (" copy_skipped ", "warning", SKIPPED_FMT), (" copy_total ", "info", TOTAL_FMT),
              (" copy_lines_skipped ", "warning", LINES_SKIPPED_FMT))
#: the host line at the copy mark's apply: today's format with one count more, written out whole
HOST_LINE_APPLY_FMT = ("%s host=%s reason=%s pages=%d products=%d kept=%d offers=%d no_brand=%d no_jsonld=%d "
                       "multi_offer=%d non_fragrance=%d counterfeit=%d accessory=%d variable_spread=%d no_identity=%d "
                       "refused_product=%d no_variant=%d no_price=%d price_disagrees=%d off_host=%d refused_row=%d "
                       "page_cap=%d copy=%d")
#: the nine pre-kept drop fields of the host line
PRE_KEPT = ("no_brand", "no_jsonld", "multi_offer", "non_fragrance", "counterfeit", "accessory", "variable_spread",
            "no_identity", "refused_product")

WALKER_NAMES = ("COPY_MARK_FLAG", "OWN_BRAND_HOSTS_SETTING", "COPY_LOG_KEYS", "COPY_SAMPLE_CAPS", "copy_mark_mode",
                "own_brand_hosts", "_copy_note")
MODULE_NAMES = ("COPY_MARKS_VERSION", "MARK_FAMILIES", "MATCHING_STOP_ITEMS", "MATCHING_PERFUME_ITEMS",
                "VERSION_STOP_BEFORE", "ALT_STOP_NEXT", "AR_SUBSTITUTE_STOP", "AR_MATCHING_STOP", "TYPE_STOP_BEFORE",
                "TYPE_STOP_NEXT", "GENUINE_LINES", "OWN_LINE_FORMS", "ORDINARY_HOUSE_WORDS", "TABLE_SHA256",
                "SIZE_UNITS", "PLACE_CHARS",
                "PLACE_TOKENS", "CopyRules", "CopyVerdict", "rules", "prefold", "address_slug", "verdict")
#: the bound of a place: its first characters and its first words are read, nothing behind them (the values that two
#: rows read)
BOUNDS = (("PLACE_CHARS", 4000), ("PLACE_TOKENS", 200))


@pytest.fixture(autouse=True)
def _app_loaded():
    """The app is loaded (its logging set-up) before every row, as the perfume test's rows have it."""
    importlib.import_module("app.main")
    yield


# ---------------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------------

def _d09():
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _rp():
    """RDR-PERF's rows: its belt, world builders, full-run helper, census helpers and off literals."""
    return importlib.import_module("tests.test_rdr_perf_perfume_test")


def _cg():
    return importlib.import_module("app.services.category_gate")


def _mods():
    return _d09()._mods()


def _need(mod, name):
    """A new name; an AssertionError (never an AttributeError) when it is missing."""
    assert hasattr(mod, name), "no %s" % name
    return getattr(mod, name)


def _cm():
    """The new module; an AssertionError (never an ImportError) when it is missing."""
    found = importlib.util.find_spec("scripts.copy_marks") is not None
    assert found, "no module scripts.copy_marks"
    cm = importlib.import_module("scripts.copy_marks")
    for name in MODULE_NAMES:
        _need(cm, name)
    return cm


def _walker():
    common, fw = _mods()
    for name in WALKER_NAMES:
        _need(fw, name)
    return common, fw


def _norm(text):
    return tuple(_cg().normalize(_cm().prefold(text)))


def _rules(monkeypatch, houses=()):
    """The committed rules (the belt on: the lexicon as base holds it), with test-only houses added."""
    _rp()._belt(monkeypatch)
    cm = _cm()
    rules = cm.rules()
    if houses:
        rules = dataclasses.replace(rules, houses=frozenset(rules.houses) | frozenset(houses))
    return cm, rules


#: test-only houses: an invented house and the ordinary words as one-token houses
TEST_HOUSES = (("quorvelle",),) + tuple((w,) for w in ORDINARY)


def _v(cm, rules, title="", kinds=None, address=None, brand=HOUSE, own=None):
    got = cm.verdict(rules, title, kinds, address, brand, own_brands=own)
    return (got.outcome, got.family, got.place)


def _with_options(cm, rules, title, options, address=None, brand=HOUSE):
    """The verdict of a product with option texts; an AssertionError (never a TypeError) when they are not read."""
    assert "options" in inspect.signature(cm.verdict).parameters, "the verdict reads no option text"
    got = cm.verdict(rules, title, None, address, brand, options=options)
    return (got.outcome, got.family, got.place)


#: an invented house's second spelling and its name in the other script
MEX = "Mex"
AR_MEX = "\u0645\u0643\u0633\u064a\u0633"


def _spelled(rules):
    """The rules with the invented house as a house of the lists, under its name, its second spelling and its name in
    the other script, all three known as one house (rules that know no spellings: the houses alone)."""
    names = (("maison", "exemple"), ("mex",), _norm(AR_MEX))
    more = {"houses": frozenset(rules.houses) | frozenset(names)}
    if "same_house" in {f.name for f in dataclasses.fields(rules)}:
        more["same_house"] = tuple(rules.same_house) + (frozenset(t for name in names for t in name),)
    return dataclasses.replace(rules, **more)


def _wrong(cm, rules, cases, brand=HOUSE):
    """The numbers of the cases whose verdict is another one: (title, address or None, the verdict's triple)."""
    return [n for n, (title, address, want) in enumerate(cases) if _v(cm, rules, title, None, address, brand) != want]


def _walk(monkeypatch, tmp_path, caplog, world, copy=None, own=None, main=APPLY, name="copy.json", perf=None,
          shops=None, reads=None):
    """One full walker run through RDR-PERF's helper: the copy mark at ``copy`` and the own-brand setting at ``own``
    (None: unset)."""
    return _rp()._walk(monkeypatch, tmp_path, caplog, world, perf=perf, main=main, name=name, shops=shops,
                       extra=((COPY_FLAG, copy), (OWN_SETTING, own)), reads=reads)


def _fields(line):
    return {k: int(v) for k, v in re.findall(r" (\w+)=(\d+)", line)}


def _host_records(run):
    return [r for r in run.records if r[2].startswith(PREFIX + " host=")]


def _unit(run):
    return [(lv, msg) for name, lv, msg in run.records if msg.startswith(UNIT)]


def _rest(run):
    return [r for r in run.records if not r[2].startswith(UNIT)]


# ---------------------------------------------------------------------------------------------------------------
# the copy world: a Shopify host, a Woo host, a Salla host and a Zid host (RDR-PERF's builders)
# ---------------------------------------------------------------------------------------------------------------

#: (title, handle, product type, tags) of the Shopify host; every title carries the fragrance signal
SHOP_ITEMS = (
    ("Maison Exemple Lumen EDP 100ml", "lumen-edp", "", []),
    ("Velvet Night Matching EDP 100ml", "velvet-night-edp", "", []),
    ("Quorvelle Oud Clone EDP 50ml", "oud-edp", "", []),
    ("Maison Exemple Dusk EDP 100ml", "dusk-edp-dupe", "", []),
    ("Maison Exemple Harbor EDP 100ml", "harbor-edp", "", ["Clone"]),
    ("Maison Exemple Ember EDP 100ml", "ember-edp-copy", "", []),
    ("Maison Exemple Type Velvet EDP 50ml", "type-velvet-edp", "", []),
    ("Quorvelle Oud New Version Of The Classic EDP 100ml", "oud-classic-edp", "", []),
    ("Maison Exemple Cove EDP 100ml", "copy-of-cove-edp", "", []),
)
#: (name, category names, tags, permalink slug) of the Woo host
WOO_ITEMS = (
    ("Maison Exemple Velvet Rain EDP 75ml", [], [], "velvet-rain"),
    ("Maison Exemple Sand EDP 75ml", [], [], "sand-edp-clone"),
    ("Maison Exemple Iris EDP 75ml", ["Dupes"], [], "iris-edp"),
    ("Maison Exemple Noir EDP 75ml", [], [{"name": "Matching"}], "noir-edp"),
    ("Maison Exemple Grove EDP 75ml", [], ["matching", "clone"], "grove-edp"),
    ("Maison Exemple Sable EDP 75ml", [], None, "sable-edp"),
)
SALLA_NAMES = ("Maison Exemple Sahar EDP 100ml", "\u0639\u0637\u0631 \u0628\u062f\u064a\u0644 Quorvelle Oud EDP 100ml",
               "Maison Exemple Amber EDP 100ml")
ZID_NAMES = ("Maison Exemple Rimal EDP 100ml", "Quorvelle Rimal Version Of Velvet Night EDP 100ml",
             "Maison Exemple Tide EDP 100ml")
#: the titles the apply run drops, per host
DROPS = {SHOP_C: (SHOP_ITEMS[1][0], SHOP_ITEMS[2][0], SHOP_ITEMS[3][0], SHOP_ITEMS[6][0]), WOO_C: (WOO_ITEMS[1][0],),
         "salla": (SALLA_NAMES[1],), "zid": (ZID_NAMES[1],)}


def _shop_c(d09, i, title, handle, ptype, tags, vendor=HOUSE):
    return d09._shop_product(200 + i, title=title, vendor=vendor, product_type=ptype, tags=list(tags), handle=handle,
                             variants=[_rp()._variant(200 + i)])


def _woo_c(d09, i, name, cats, tags, slug):
    return d09._woo_product(id=8200 + i, name=name, sku="COPYW-%d" % i, categories=[{"name": c} for c in cats],
                            tags=tags, permalink="https://%s/product/%s/" % (WOO_C, slug), brands=[{"name": HOUSE}])


def _copy_world(d09):
    rp = _rp()
    shop = [_shop_c(d09, i, *item) for i, item in enumerate(SHOP_ITEMS)]
    woo = [_woo_c(d09, i, *item) for i, item in enumerate(WOO_ITEMS)]
    return rp._join(rp._shop_host(d09, SHOP_C, shop, 1), rp._woo_host(d09, WOO_C, woo, 2),
                    rp._salla_host(d09, SALLA_NAMES, 3), rp._zid_host(d09, ZID_NAMES, 4))


def _copy_line(host, perf="off", **kw):
    vals = [kw.get(k, 0) for k in LOG_KEYS]
    return HOST_FMT % ((PREFIX, host, perf) + tuple(vals))


def _sample(host, outcome, place, word, brand, title, seen):
    return SAMPLE_FMT % (PREFIX, host, outcome, place, word, brand, title, seen)


def _dry_unit(mode="dry", samples=True):
    """The unit's records of the copy world's run (no own-brand host), in order."""
    rp = _rp()
    s = SHOP_ITEMS
    w = WOO_ITEMS
    out = [(INFO, LIST_FMT % (PREFIX, mode, 0, VERSION)),
           (INFO, _copy_line(SHOP_C, copy=4, title=2, kind=1, address=1, brand_type=1, noted=1, stopped=1))]
    if samples:
        out += [(INFO, _sample(SHOP_C, "copy", "title", "matching", HOUSE, s[1][0], s[1][0])),
                (INFO, _sample(SHOP_C, "copy", "title", "clone", HOUSE, s[2][0], s[2][0])),
                (INFO, _sample(SHOP_C, "copy", "address", "dupe", HOUSE, s[3][0], s[3][1])),
                (INFO, _sample(SHOP_C, "noted", "kind", "clone", HOUSE, s[4][0], "Clone")),
                (INFO, _sample(SHOP_C, "copy", "title", "brand_type", HOUSE, s[6][0], s[6][0])),
                (INFO, _sample(SHOP_C, "stopped", "title", "version_of", HOUSE, s[7][0], s[7][0]))]
    out.append((INFO, _copy_line(WOO_C, copy=1, kind=2, address=1, noted=2)))
    if samples:
        out += [(INFO, _sample(WOO_C, "copy", "address", "clone", HOUSE, w[1][0], w[1][3])),
                (INFO, _sample(WOO_C, "noted", "kind", "dupe", HOUSE, w[2][0], "Dupes")),
                (INFO, _sample(WOO_C, "noted", "kind", "matching", HOUSE, w[3][0], "Matching"))]
    out.append((INFO, _copy_line(rp.SALLA_A, copy=1, title=1)))
    if samples:
        out.append((INFO, _sample(rp.SALLA_A, "copy", "title", "ar_substitute", rp.SALLA_BRAND, SALLA_NAMES[1],
                                  SALLA_NAMES[1])))
    out.append((INFO, _copy_line(rp.ZID_A, copy=1, title=1)))
    if samples:
        out.append((INFO, _sample(rp.ZID_A, "copy", "title", "version_of", rp.ZID_BRAND, ZID_NAMES[1],
                                  ZID_NAMES[1])))
    out.append((INFO, TOTAL_FMT % (PREFIX, mode, 4, 7, 4, 3, 2, 0, 0, 1, 0, 3, 1, 0, 0)))
    return out


# ---------------------------------------------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------------------------------------------

def test_rdr_copy_c01_switch_off_is_base(monkeypatch, tmp_path, caplog):
    """Off: (a) RDR-PERF's world with this switch unset equals the literals read off base (records, report
    entries, rows); (b) the copy world unset: no record of the unit, every host line in today's format, and every
    marked title is stored (a Woo product whose tags are texts or missing runs as any other); (c) a Woo product
    whose tags are a number: main returns 0 and its host ends ok."""
    rp = _rp()
    run = _walk(monkeypatch, tmp_path, caplog, rp._world(_d09()), main=DRY, name="c01_dry.json")
    assert run.rc == 0, "c01: main returned %s" % run.rc
    assert run.records == rp._off_records("dry"), "c01: the records differ from base's (%d)" % len(run.records)
    assert [rp._off_entry(e) for e in run.report["hosts"]] == rp.OFF_ENTRIES, "c01: the report's host entries differ"
    rows = _walk(monkeypatch, tmp_path, caplog, rp._world(_d09()), main=APPLY, name="c01_apply.json")
    vs, os_ = rp._projection(rows)
    assert vs == rp.OFF_VARIANTS and os_ == rp.OFF_OFFERS, "c01: the rows differ (%d, %d)" % (len(vs), len(os_))
    world = _walk(monkeypatch, tmp_path, caplog, _copy_world(_d09()), main=APPLY, name="c01_world.json")
    assert world.rc == 0 and _unit(world) == [], "c01: a record of the unit"
    lines = _host_records(world)
    assert len(lines) == 4 and all(re.search(r" page_cap=\d+$", m) for _n, _l, m in lines), "c01: a host line"
    names = {p["name"] for p in world.rows()[0]}
    want = {t for t, *_x in SHOP_ITEMS} | {t for t, *_x in WOO_ITEMS} | set(SALLA_NAMES) | set(ZID_NAMES)
    assert names == want, "c01: %d stored names, want %d" % (len(names), len(want))
    woo = [_woo_c(_d09(), 9, "Maison Exemple Sable EDP 75ml", [], 5, "sable-edp")]
    tags = _walk(monkeypatch, tmp_path, caplog, rp._join(rp._woo_host(_d09(), WOO_C, woo, 1)), main=APPLY,
                 name="c01_tags.json")
    assert tags.rc == 0, "c01: main returned %s on number tags" % tags.rc
    assert [h["reason"] for h in tags.report["hosts"]] == ["ok"], "c01: the host with number tags"


def test_rdr_copy_c02_off_spellings_equal_unset(monkeypatch, tmp_path, caplog):
    """Blank, false, 0, no, off, the word dry, garbage and " OFF " are off, with the own-brand setting set or not:
    every record, request, client event, sleep, row and the report equal the unset run's."""
    rp = _rp()
    base = _walk(monkeypatch, tmp_path, caplog, _copy_world(_d09()), name="c02_unset.json")
    for n, value in enumerate(OFF_VALUES):
        own = '{"%s": []}' % SHOP_C if n % 2 else None
        run = _walk(monkeypatch, tmp_path, caplog, _copy_world(_d09()), copy=value, own=own, name="c02_%d.json" % n)
        assert run.records == base.records, "c02: spelling %d: the records differ" % n
        bad = [field for field, same in rp._same_rig(run, base) if not same]
        assert bad == [], "c02: spelling %d differs in %s" % (n, bad)
        assert run.report == base.report and run.rc == 0, "c02: spelling %d: the report differs" % n


#: the operator's control shapes: (title, handle); the form copy only in the handle (ending in
#: -copy, starting with copy-of-) and the bare word in its five genuine shapes (the whole name; behind a possessive
#: with notes after a dash; behind one material word; behind the house, a hyphen and an adjective; the plural with a
#: number); every title with the fragrance signal
CONTROL_ITEMS = (
    ("Maison Exemple Ember EDP 100ml", "ember-edp-copy"),
    ("Maison Exemple Cove EDP 100ml", "copy-of-cove-edp"),
    ("Inspiration EDP 100ml", "shape-1-edp"),
    ("Maison Exemple's Inspiration - Rose, Musk and Amber EDP 100ml", "shape-2-edp"),
    ("Oud Inspiration EDP 100ml", "shape-3-edp"),
    ("Maison Exemple - Classic Impression EDP 100ml", "shape-4-edp"),
    ("Maison Exemple Impressions 2 EDP 100ml", "shape-5-edp"),
)


def test_rdr_copy_c03_operator_control_shapes_stored(monkeypatch, tmp_path, caplog):
    """One run with the switch at apply over a Shopify host whose products hold the
    form copy only in the address or the bare word in its five genuine shapes: main returns 0, every product is
    stored and the report keeps every product."""
    d09 = _d09()
    rp = _rp()
    shop = [_shop_c(d09, 60 + i, title, handle, "", []) for i, (title, handle) in enumerate(CONTROL_ITEMS)]
    run = _walk(monkeypatch, tmp_path, caplog, rp._join(rp._shop_host(d09, SHOP_C, shop, 1)), copy=APPLY,
                name="c03.json")
    assert run.rc == 0, "c03: main returned %s" % run.rc
    names = {p["name"] for p in run.rows()[0]}
    assert names == {t for t, _h in CONTROL_ITEMS}, "c03: %d stored names, want %d" % (len(names), len(CONTROL_ITEMS))
    (entry,) = run.report["hosts"]
    assert entry["kept"] == entry["products"], "c03: kept %d of %d products" % (entry["kept"], entry["products"])


#: the two tables of the price service that hold the spellings of one house
ALIAS_TABLES = ("_BRAND_ALIAS_GROUPS", "_M1B_EXTRA_ALIAS_GROUPS")


def test_rdr_copy_c04_the_alias_tables_of_the_price_service():
    """The price service holds two tables of alias groups under exactly these names: each a tuple of groups, each group
    a set of two texts or more. The module reads no other private name of that service, so a rename there or here turns
    this row red."""
    ps = importlib.import_module("app.services.price_service")
    for name in ALIAS_TABLES:
        table = _need(ps, name)
        assert isinstance(table, tuple) and table, "c04: %s is no filled tuple" % name
        assert all(isinstance(group, (set, frozenset)) and len(group) >= 2 for group in table), (
            "c04: a group of %s" % name)
        assert all(isinstance(t, str) and t.strip() for group in table for t in group), "c04: a text of %s" % name
    spec = importlib.util.find_spec("scripts.copy_marks")
    read = set()
    if spec is not None:
        with open(spec.origin, encoding="ascii") as fh:
            tree = ast.parse(fh.read())
        read = {n.args[1].value for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                and n.func.id == "getattr" and isinstance(n.args[0], ast.Name) and n.args[0].id == "ps"}
    assert read <= set(ALIAS_TABLES), "c04: %d other names are read" % len(read - set(ALIAS_TABLES))


# ---------------------------------------------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------------------------------------------

def test_rdr_copy_r01_names_and_values(monkeypatch):
    """Every new name and its value: the switch and the setting's names, the log keys, the sample caps, the module's
    version, families, stop tables, own-line forms, ordinary words, the two frozen dataclasses; HostWalk's five
    attributes and their start values; no list file and no list pin; the size units by value; the bound of a place
    (4,000 characters and 200 words)."""
    common, fw = _walker()
    cm = _cm()
    assert fw.COPY_MARK_FLAG == COPY_FLAG and fw.OWN_BRAND_HOSTS_SETTING == OWN_SETTING, "r01: the two names"
    assert tuple(fw.COPY_LOG_KEYS) == LOG_KEYS, "r01: COPY_LOG_KEYS"
    assert dict(fw.COPY_SAMPLE_CAPS) == SAMPLE_CAPS, "r01: COPY_SAMPLE_CAPS"
    assert cm.COPY_MARKS_VERSION == VERSION, "r01: COPY_MARKS_VERSION"
    assert cm.MARK_FAMILIES == FAMILIES, "r01: MARK_FAMILIES"
    for name, want in (("MATCHING_STOP_ITEMS", MATCHING_STOP), ("MATCHING_PERFUME_ITEMS", MATCHING_PERFUME),
                       ("VERSION_STOP_BEFORE", VERSION_STOP), ("ALT_STOP_NEXT", ALT_STOP),
                       ("TYPE_STOP_BEFORE", TYPE_BEFORE), ("TYPE_STOP_NEXT", TYPE_NEXT),
                       ("ORDINARY_HOUSE_WORDS", ORDINARY)):
        assert tuple(getattr(cm, name)) == want, "r01: %s" % name
    assert tuple(cm.SIZE_UNITS) == UNITS, "r01: SIZE_UNITS"
    for name, want in NEW_WORDS:
        assert _need(cm, name) == want, "r01: %s" % name
    _rp()._belt(monkeypatch)
    sub = tuple(t for w in cm.AR_SUBSTITUTE_STOP for t in _norm(w))
    assert sub == ("\u0639\u0628\u0648\u0647",), "r01: AR_SUBSTITUTE_STOP"
    mat = tuple(t for w in cm.AR_MATCHING_STOP for t in _norm(w))
    assert mat == ("\u0645\u0648\u0627\u0635\u0641\u0627\u062a", "\u0645\u0639\u0627\u064a\u064a\u0631"), (
        "r01: AR_MATCHING_STOP")
    assert tuple(cm.OWN_LINE_FORMS) == ("homage",), "r01: OWN_LINE_FORMS"
    assert [f for f, _p in cm.GENUINE_LINES] == ["replica", "ar_replica"], "r01: GENUINE_LINES families"
    for cls, fields in ((cm.CopyRules, {"families", "stops", "genuine", "houses", "ordinary"}),
                        (cm.CopyVerdict, None)):
        assert dataclasses.is_dataclass(cls) and cls.__dataclass_params__.frozen, "r01: %s" % cls.__name__
        names = [f.name for f in dataclasses.fields(cls)]
        if fields is None:
            assert names == ["outcome", "family", "place", "seen"], "r01: CopyVerdict fields %s" % names
        else:
            assert fields <= set(names), "r01: CopyRules fields %s" % names
    rules = cm.rules()
    assert rules.ordinary == frozenset(ORDINARY), "r01: the rules' ordinary words"
    assert all(isinstance(h, tuple) and 1 <= len(h) <= 4 for h in rules.houses), "r01: a house run's shape"
    walk = fw.HostWalk({"host": SHOP_C}, {})
    for name, want in (("copy_mode", common.MODE_OFF), ("copy_rules", None), ("copy_own", None), ("copy", {}),
                       ("copy_samples", [])):
        assert hasattr(walk, name), "r01: HostWalk has no %s" % name
        assert getattr(walk, name) == want, "r01: HostWalk.%s starts as %r" % (name, getattr(walk, name))
    other = fw.HostWalk({"host": SHOP_C}, {})
    assert other.copy is not walk.copy and other.copy_samples is not walk.copy_samples, "r01: shared containers"
    for gone in ("OWN_BRAND_ONLY_HOSTS", "OWN_BRAND_ONLY_FILE", "COPY_SAMPLE_CAP"):
        assert not hasattr(fw, gone) and not hasattr(cm, gone), "r01: %s stands" % gone
    root = _rp().ROOT
    assert not (root / "data" / "own_brand_only_hosts.json").exists(), "r01: a list file stands"
    for name, want in BOUNDS:
        assert _need(cm, name) == want, "r01: %s" % name


def test_rdr_copy_r02_off_calls_nothing_and_one_read(monkeypatch, tmp_path, caplog):
    """copy_mark_mode() is run_mode of the switch; one run reads the switch once; with the switch off (unset or
    the word dry) no rule is built, the setting is never read (even when set), and _copy_note, verdict, rules and
    own_brand_hosts are never called; in dry the setting is read once and the rules built once."""
    common, fw = _walker()
    cm = _cm()
    d09 = _d09()
    for value, want in MODE_TABLE:
        d09._set(monkeypatch, COPY_FLAG, value)
        assert fw.copy_mark_mode() == want, "r02: mode of spelling %r" % (value,)
    calls = {"note": 0, "verdict": 0, "rules": 0, "hosts": 0}
    real = {"note": fw._copy_note, "verdict": cm.verdict, "rules": cm.rules, "hosts": fw.own_brand_hosts}

    def wrap(key):
        def inner(*a, **k):
            calls[key] += 1
            return real[key](*a, **k)
        return inner

    monkeypatch.setattr(fw, "_copy_note", wrap("note"))
    monkeypatch.setattr(cm, "verdict", wrap("verdict"))
    monkeypatch.setattr(cm, "rules", wrap("rules"))
    monkeypatch.setattr(fw, "own_brand_hosts", wrap("hosts"))
    env_class = type(os.environ)
    real_get = env_class.__getitem__
    seen = []

    def getitem(self, name):
        if name in (COPY_FLAG, OWN_SETTING):
            seen.append(name)
        return real_get(self, name)

    monkeypatch.setattr(env_class, "__getitem__", getitem)
    own = '{"%s": []}' % LIST_C
    for n, value in enumerate((None, "dry")):
        _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), copy=value, own=own, name="r02_%d.json" % n, reads=seen)
        assert seen.count(COPY_FLAG) == 1 and seen.count(OWN_SETTING) == 0, "r02: off value %d: lookups %d, %d" % (
            n, seen.count(COPY_FLAG), seen.count(OWN_SETTING))
        assert calls == {"note": 0, "verdict": 0, "rules": 0, "hosts": 0}, "r02: off value %d calls %s" % (n, calls)
    _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), copy=DRY, own=own, name="r02_dry.json", reads=seen)
    assert seen.count(COPY_FLAG) == 1 and seen.count(OWN_SETTING) == 1, "r02: dry lookups %d, %d" % (
        seen.count(COPY_FLAG), seen.count(OWN_SETTING))
    assert calls["rules"] == 1 and calls["hosts"] == 1 and calls["note"] >= 10, "r02: dry calls %s" % calls


#: (family, form) -> a title that gives (copy, family, title) under the own brand, with the test-only houses; the
#: titles of the two-word inspiration forms hold no house, so that each of the two forms is met on its own
FORMS_TITLE = {
    ("inspired", "inspired"): "Velvet Night Inspired By Quorvelle",
    ("inspiration", "inspiration of"): "Velvet Night Inspiration Of Lumen Dusk",
    ("inspiration", "inspiration from"): "Velvet Night Inspiration From Lumen Dusk",
    ("inspiration", "inspirations of"): "Velvet Night Inspirations Of Lumen Dusk",
    ("inspiration", "our inspiration"): "Our Inspiration Velvet Night",
    ("inspiration", "inspiration"): "Quorvelle Velvet Inspiration",
    ("impression", "impression of"): "Impression Of Velvet Night",
    ("impression", "impressions of"): "Velvet Night Impressions Of Lumen Dusk",
    ("impression", "our impression"): "Velvet Night Our Impression",
    ("impression", "impression"): "Quorvelle Velvet Impression",
    ("matching", "matching"): "Velvet Night Matching Maison Exemple 100ml EDP",
    ("dupe", "dupe"): "Velvet Night Dupe 50ml",
    ("dupe", "dupes"): "Velvet Night Dupes",
    ("clone", "clone"): "Quorvelle Oud Clone 50ml Perfume",
    ("clone", "clones"): "Velvet Clones 30ml",
    ("replica", "replica"): "Velvet Night Replica 100ml",
    ("copy_words", "imitation"): "Velvet Imitation 50ml",
    ("copy_words", "imitations"): "Velvet Imitations",
    ("copy_words", "copy"): "Velvet Night Copy 50ml",
    ("copy_words", "copycat"): "Velvet Copycat",
    ("copy_words", "copycats"): "Velvet Copycats",
    ("copy_words", "knockoff"): "Velvet Knockoff",
    ("copy_words", "knockoffs"): "Velvet Knockoffs",
    ("copy_words", "knock off"): "Velvet Knock Off 50ml",
    ("copy_words", "knock offs"): "Velvet Knock Offs",
    ("copy_words", "lookalike"): "Velvet Lookalike",
    ("copy_words", "lookalikes"): "Velvet Lookalikes",
    ("copy_words", "look alike"): "Velvet Look Alike",
    ("copy_words", "look alikes"): "Velvet Look Alikes",
    ("copy_words", "fake"): "Velvet Fake 50ml",
    ("copy_words", "fakes"): "Velvet Fakes",
    ("copy_words", "replicas"): "Velvet Replicas",
    ("copy_words", "homage"): "Velvet Homage 50ml",
    ("alternative", "alternative to"): "Alternative To Velvet Night 50ml",
    ("version_of", "version of"): "Velvet Version Of Quorvelle Oud",
    ("version_of", "our version"): "Our Version Velvet Night",
    ("version_of", "our versions"): "Our Versions Velvet Night",
    ("ar_inspired", "\u0645\u0633\u062a\u0648\u062d\u0649"): "\u0645\u0633\u062a\u0648\u062d\u0649 \u0645\u0646 Quorvelle",
    ("ar_inspired", "\u0645\u0633\u062a\u0648\u062d\u0627\u0629"):
        "\u0645\u0633\u062a\u0648\u062d\u0627\u0629 \u0645\u0646 Quorvelle",
    ("ar_inspired", "\u0645\u0633\u062a\u0648\u062d\u0627"): "\u0645\u0633\u062a\u0648\u062d\u0627 \u0645\u0646 Quorvelle",
    ("ar_substitute", "\u0628\u062f\u064a\u0644"): "\u0639\u0637\u0631 \u0628\u062f\u064a\u0644 Quorvelle Oud 100 \u0645\u0644",
    ("ar_substitute", "\u0628\u062f\u064a\u0644\u0629"): "\u0639\u0637\u0648\u0631 \u0628\u062f\u064a\u0644\u0629 Quorvelle",
    ("ar_substitute", "\u0643\u0628\u062f\u064a\u0644"): "Quorvelle \u0643\u0628\u062f\u064a\u0644",
    ("ar_substitute", "\u0628\u062f\u0627\u0626\u0644"): "\u0628\u062f\u0627\u0626\u0644 Quorvelle",
    ("ar_substitute", "\u0628\u062f\u0627\u064a\u0644"): "\u0628\u062f\u0627\u064a\u0644 Quorvelle",
    ("ar_substitute", "\u0628\u062f\u064a\u0644\u0627\u062a"): "\u0628\u062f\u064a\u0644\u0627\u062a Quorvelle",
    ("ar_lookalike", "\u0634\u0628\u064a\u0647"): "\u0634\u0628\u064a\u0647 Quorvelle",
    ("ar_lookalike", "\u0634\u0628\u064a\u0647\u0629"): "\u0639\u0637\u0631 \u0634\u0628\u064a\u0647\u0629 Quorvelle",
    ("ar_lookalike", "\u0634\u0628\u064a\u0647\u0627\u062a"): "\u0634\u0628\u064a\u0647\u0627\u062a Quorvelle",
    ("ar_lookalike", "\u0645\u0634\u0627\u0628\u0647\u0627\u062a"):
        "\u0645\u0634\u0627\u0628\u0647\u0627\u062a Quorvelle",
    ("ar_lookalike", "\u0645\u0634\u0627\u0628\u0647"): "\u0645\u0634\u0627\u0628\u0647 Quorvelle",
    ("ar_lookalike", "\u0645\u0634\u0627\u0628\u0647\u0629"): "\u0645\u0634\u0627\u0628\u0647\u0629 Quorvelle",
    ("ar_imitation", "\u062a\u0642\u0644\u064a\u062f"): "\u062a\u0642\u0644\u064a\u062f Quorvelle",
    ("ar_imitation", "\u0645\u0642\u0644\u062f"): "\u0645\u0642\u0644\u062f Quorvelle",
    ("ar_imitation", "\u0645\u0642\u0644\u062f\u0629"):
        "\u0646\u0633\u062e\u0629 \u0645\u0642\u0644\u062f\u0629 Quorvelle",
    ("ar_imitation", "\u0645\u0642\u0644\u062f\u0627\u062a"): "\u0645\u0642\u0644\u062f\u0627\u062a Quorvelle",
    ("ar_imitation", "\u0645\u0642\u0644\u062f\u064a\u0646"): "\u0645\u0642\u0644\u062f\u064a\u0646 Quorvelle",
    ("ar_copy", "\u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644"): "Quorvelle \u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644",
    ("ar_copy", "\u0646\u0633\u062e\u0629 \u0645\u0646"): "\u0646\u0633\u062e\u0629 \u0645\u0646 Quorvelle Oud",
    ("ar_copy", "\u0646\u0633\u062e \u0645\u0646"): "\u0646\u0633\u062e \u0645\u0646 Quorvelle Oud",
    ("ar_copy", "\u0643\u0648\u0628\u064a"): "\u0643\u0648\u0628\u064a Quorvelle",
    ("ar_replica", "\u0631\u064a\u0628\u0644\u064a\u0643\u0627"): "\u0631\u064a\u0628\u0644\u064a\u0643\u0627 Quorvelle",
    ("ar_matching", "\u0645\u0637\u0627\u0628\u0642"): "\u0645\u0637\u0627\u0628\u0642 Quorvelle Oud",
    ("ar_matching", "\u0645\u0637\u0627\u0628\u0642\u0629"): "\u0645\u0637\u0627\u0628\u0642\u0629 Quorvelle Oud",
    ("ar_matching", "\u0645\u0637\u0627\u0628\u0642\u0627\u062a"):
        "\u0645\u0637\u0627\u0628\u0642\u0627\u062a Quorvelle Oud",
}
#: spellings the prefold and the glued waw must read: (title, family)
SPELLINGS = (("\u0648\u0645\u0633\u062a\u0648\u062d\u0649 Quorvelle", "ar_inspired"),
             ("Velvet Insp\u00adired", "inspired"), ("Velvet Mat\u200bching", "matching"),
             ("\u0634\u0628\u06cc\u0647 Quorvelle", "ar_lookalike"), ("\u06a9\u0648\u0628\u064a Quorvelle", "ar_copy"))


def test_rdr_copy_r03_every_form_in_the_title(monkeypatch):
    """Every form whose places hold the title, in a title alone: (copy, family, title); the table
    holds every title form; the prefold (Cf dropped, Persian yeh and keheh folded) and the glued waw."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    forms = {(fam, form) for fam, items in FAMILIES for form, places, _o in items if "title" in places}
    assert set(FORMS_TITLE) == forms, "r03: the table and the title forms differ (%d, %d)" % (len(FORMS_TITLE),
                                                                                             len(forms))
    bad = [key[0] for key, title in sorted(FORMS_TITLE.items())
           if _v(cm, rules, title, brand=OWN) != ("copy", key[0], "title")]
    assert bad == [], "r03: %d forms not met in the title (first family %s)" % (len(bad), bad[:1])
    bad = [fam for title, fam in SPELLINGS if _v(cm, rules, title, brand=OWN) != ("copy", fam, "title")]
    assert bad == [], "r03: spellings not read: %s" % bad


def _beside(fam, form):
    """The word behind a form in a kind or an address: a house, but none behind a form of two words of the families
    whose bare word counts only beside a house, so that the two words are met on their own."""
    return "Lumen" if fam in ("inspiration", "impression") and " " in form else "Quorvelle"


def test_rdr_copy_r04_kinds_count_and_do_not_drop(monkeypatch):
    """Every form whose places hold kinds, alone in one kind, gives (noted, family, kind) ("alternative to" cannot be
    told from the bare alternative there); lone marks count; a run never crosses two kinds; the title and the address
    come first (copy), and noted beats a held word. A held word in the title hides no mark of the address, and "<house>
    type" is asked before the kinds."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    plain = "Maison Exemple Lumen 100ml"
    bad = [fam for fam, items in FAMILIES for form, places, _o in items if "kind" in places
           and _v(cm, rules, plain, ["Velvet %s %s" % (form, _beside(fam, form))]) != ("noted", fam, "kind")]
    assert bad == [], "r04: forms not noted in a kind: %s" % bad
    for kinds, want in ((["Matching"], ("noted", "matching", "kind")),
                        (["", "Lookalike Perfumes"], ("noted", "copy_words", "kind")),
                        (["Imitation"], ("noted", "copy_words", "kind")),
                        (["\u0639\u0637\u0648\u0631 \u0628\u062f\u064a\u0644\u0629"], ("noted", "ar_substitute", "kind")),
                        (["\u0628\u062f\u0627\u0626\u0644 \u0627\u0644\u0639\u0637\u0648\u0631"],
                         ("noted", "ar_substitute", "kind")),
                        (["Matching", "Pair"], ("noted", "matching", "kind")),
                        (["Matching Pair"], ("stopped", "matching", "kind")),
                        (["Copy"], ("noted", "copy_words", "kind"))):
        got = _v(cm, rules, plain, kinds)
        assert got == want, "r04: kinds case %r gives %s" % (want, got[0])
    assert _v(cm, rules, "Velvet Night Matching EDP", ["Clone"]) == ("copy", "matching", "title"), "r04: title first"
    assert _v(cm, rules, plain, ["Clone"], "velvet-dupe") == ("copy", "dupe", "address"), "r04: address before kinds"
    assert _v(cm, rules, "Velvet Body Lotion Matching", ["Clone"]) == ("noted", "clone", "kind"), "r04: noted first"
    got = cm.verdict(rules, plain, ["Velvet", "Clone"], None, HOUSE)
    assert got.seen == "Clone", "r04: the seen text of a kind"
    assert _v(cm, rules, "Velvet Night Clone", [], "velvet-night-dupe") == ("copy", "clone", "title"), (
        "r04: the title before the address")
    assert _v(cm, rules, "Maison Exemple Type Velvet", [], "velvet-dupe") == ("copy", "dupe", "address"), (
        "r04: a mark in the address before the house and type")
    assert _v(cm, rules, "Velvet Body Lotion Matching", [], "velvet-dupe") == ("copy", "dupe", "address"), (
        "r04: a held word in the title hides the address")
    assert _v(cm, rules, "Maison Exemple Type Velvet", ["Clone"]) == ("copy", "brand_type", "title"), (
        "r04: the house and type before the kinds")


#: (address, family or None) beside the generated cases
ADDRESSES = (
    ("velvet-night-inspired-by-maison-exemple", "inspired"), ("velvet-night-matching", "matching"),
    ("velvet-night-alternative", "alternative"), ("https://%s/product/velvet-night-dupe/" % WOO_C, "dupe"),
    ("https://copy-salla.example.test/velvet-night-dupe/p123", "dupe"),
    ("https://copy-zid.example.test/products/velvet-night-clone", "clone"),
    ("https://copy-salla.example.test/" + quote("\u0639\u0637\u0631-\u0628\u062f\u064a\u0644") + "/p77",
     "ar_substitute"),
    ("velvet-night-copy", None), ("copy-of-velvet-night", None),
    ("https://%s/product/copy-of-velvet-night/" % WOO_C, None),
)
#: address_slug: (address, slug text)
SLUGS = (("velvet-night-dupe", "velvet-night-dupe"), ("https://%s/product/velvet-night-dupe/" % WOO_C, "velvet-night-dupe"),
         ("https://copy-salla.example.test/velvet-night-dupe/p123", "velvet-night-dupe"),
         ("https://copy-salla.example.test/p123", "p123"),
         ("https://copy-zid.example.test/products/" + quote("\u0628\u062f\u064a\u0644"), "\u0628\u062f\u064a\u0644"),
         ("", ""), (None, ""))


def test_rdr_copy_r05_every_form_in_the_address(monkeypatch):
    """Every form whose places hold the address, in a percent-encoded last part
    alone: (copy, family, address) ("alternative to" cannot be told from the bare alternative there); the four
    readers' address shapes; the form copy never counts in an address
    (a part ending in -copy, a part starting with copy-of-); address_slug."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    plain = "Maison Exemple Lumen 100ml"
    assert not any(f == "copy" and "address" in p for _fam, items in cm.MARK_FAMILIES for f, p, _o in items), (
        "r05: table")
    bad = []
    for fam, items in FAMILIES:
        for form, places, _o in items:
            if "address" in places:
                slug = "velvet-%s-%s" % ("-".join(form.split()), _beside(fam, form).lower())
                url = "https://%s/products/%s" % (SHOP_C, quote(slug))
                if _v(cm, rules, plain, [], url) != ("copy", fam, "address"):
                    bad.append(fam)
    assert bad == [], "r05: forms not met in the address: %s" % bad
    for address, fam in ADDRESSES:
        got = _v(cm, rules, plain, [], address)
        want = ("copy", fam, "address") if fam else (None, None, None)
        assert got == want, "r05: address case %s gives %s" % (fam, got[0])
    for address, want in SLUGS:
        assert cm.address_slug(address) == want, "r05: address_slug of case %d" % SLUGS.index((address, want))


STOPPED = ("Quorvelle Matching Body Lotion 200ml", "Quorvelle Velvet Matching Pair Gift Set",
           "Maison Exemple Velvet Night EDP Gift Set with Matching Velvet Night Body Lotion",
           "Velvet Night Body Lotion Matching", "Quorvelle Oud New Version Of The Classic 100ml EDP",
           "Quorvelle Oud Intense Version Of The Classic", "Quorvelle Oud 2024 Version Of The Classic",
           "Quorvelle Alternative To Alcohol Mist", "Alternative To 100 ml", "Alternative To 100ml", "Alternative To",
           "Alternative To 407 Night", "Velvet Night Matching 3 Piece Set",
           "\u0639\u0628\u0648\u0629 \u0628\u062f\u064a\u0644\u0629",
           "\u0645\u0637\u0627\u0628\u0642 \u0644\u0644\u0645\u0648\u0627\u0635\u0641\u0627\u062a")
NOT_MET = ("\u0646\u0633\u062e\u0629 \u0645\u062d\u062f\u0648\u062f\u0629", "Skin Type", "Version 2", "Travel Version",
           "Maison Exemple Limited Edition", "Maison Exemple Velvet 100ml")
STOP_COPIES = ("Velvet Night Matching Oil 12ml", "Velvet Night Matching Body Mist", "Velvet Night Matching Travel Spray",
               "Velvet Night Matching Collection 3 x 30ml", "Maison Exemple Velvet Night Matching",
               "Velvet Night Matching Oil Gift Set")


#: the alternative before "to": (kinds, address, the verdict's triple). The two-word form is stopped by a stop word
#: after it, and so is the bare word (singular or plural) before "to" and a stop word; before "to" and anything else
#: the bare word counts where it is read (a kind, the address), also where the two-word form there is stopped
ALT_TO = (
    ([], "quorvelle-alternative-to-alcohol-mist", ("stopped", "alternative", "address")),
    (["Alternative To Alcohol"], None, ("stopped", "alternative", "kind")),
    (["Alternatives To Alcohol"], None, ("stopped", "alternative", "kind")),
    ([], "alternatives-to-plastic-bottles", ("stopped", "alternative", "address")),
    ([], "alternative-to-100ml", ("copy", "alternative", "address")),
    ([], "alternative-to-407-night", ("copy", "alternative", "address")),
)


def test_rdr_copy_r06_the_stop_list(monkeypatch):
    """Each ordinary use is stopped (a met form) or not met at all, never copy; the
    copies the stop list must not save are copies (oil, mist, spray, travel, collection; a perfume item word between
    matching and a stop item lifts the stop). The first family in order names a title of two marks; "our version"
    counts after any word. A bare alternative before "to" and a stop word is stopped; before "to" and anything else
    it counts in a kind or an address."""
    cm, rules = _rules(monkeypatch)
    bad = [n for n, t in enumerate(STOPPED) if _v(cm, rules, t)[0] != "stopped"]
    assert bad == [], "r06: stopped titles not stopped: %s" % bad
    bad = [n for n, t in enumerate(NOT_MET) if _v(cm, rules, t) != (None, None, None)]
    assert bad == [], "r06: titles met: %s" % bad
    bad = [n for n, t in enumerate(STOP_COPIES) if _v(cm, rules, t) != ("copy", "matching", "title")]
    assert bad == [], "r06: copies saved by the stop list: %s" % bad
    more = ("\u0628\u062f\u064a\u0644 \u0639\u0628\u0648\u0629", "\u0645\u0637\u0627\u0628\u0642 Velvet \u0644\u0644\u0645\u0648\u0627\u0635\u0641\u0627\u062a")
    bad = [n for n, t in enumerate(more) if _v(cm, rules, t)[0] != "stopped"]
    assert bad == [], "r06: stop words after the form not read: %s" % bad
    got = _v(cm, rules, "Velvet Night Matching Quorvelle Velvet Night Rain Set")
    assert got == ("copy", "matching", "title"), "r06: a stop item beyond four tokens saved a copy"
    for title, want in (("Quorvelle New Our Version Velvet", ("copy", "version_of", "title")),
                        ("Quorvelle Matching Set Velvet Night Rain Dusk Matching Oud",
                         ("copy", "matching", "title")),
                        ("Velvet Dupe Clone", ("copy", "dupe", "title"))):
        got = _v(cm, rules, title)
        assert got == want, "r06: a title of the family %s gives %s/%s" % (want[1], got[0], got[1])
    plain = "Maison Exemple Lumen 100ml"
    bad = [n for n, (kinds, address, want) in enumerate(ALT_TO) if _v(cm, rules, plain, kinds, address) != want]
    assert bad == [], "r06: the alternative before to: cases %s" % bad


def test_rdr_copy_r07_genuine_lines(monkeypatch):
    """With an invented entry ("replica", exemple) the word is
    genuine at the place's start or right after exactly one house phrase (the entry's or the stored brand's
    tokens); anywhere else, another mark, or another brand: copy. homage: at the place's start or after the
    stored brand's tokens alone. The entry's phrase may stand in the title while the brand holds none of it. The
    committed entries by value."""
    cm, rules = _rules(monkeypatch)
    test = dataclasses.replace(rules, genuine=(("replica", (("exemple",),)),))
    plain = "Maison Exemple Lumen 100ml"
    for title, kinds, address, brand, want in (
            ("Maison Exemple Replica Velvet 100ml EDT", None, None, HOUSE, ("genuine", "replica", "title")),
            ("Replica Velvet 100ml", None, None, HOUSE, ("genuine", "replica", "title")),
            ("Exemple Replica Velvet 100ml", None, None, HOUSE, ("genuine", "replica", "title")),
            (plain, None, "maison-exemple-replica-velvet", HOUSE, ("genuine", "replica", "address")),
            (plain, ["Replica"], None, HOUSE, ("genuine", "replica", "kind")),
            ("Velvet Night Replica 100ml", None, None, HOUSE, ("copy", "replica", "title")),
            (plain, None, "velvet-night-replica", HOUSE, ("copy", "replica", "address")),
            ("Maison Exemple Replica Velvet Matching", None, None, HOUSE, ("copy", "matching", "title")),
            ("Maison Exemple Clone Velvet 50ml", None, None, HOUSE, ("copy", "clone", "title")),
            ("Velvet Night by Maison Exemple Replica", None, None, HOUSE, ("copy", "replica", "title")),
            ("Velvet Night Replica", None, None, OWN, ("copy", "replica", "title")),
            ("Exemple Replica Velvet 100ml", None, None, "Quorvelle", ("genuine", "replica", "title")),
            ("Replica Velvet 100ml", None, None, "Quorvelle", ("copy", "replica", "title"))):
        got = _v(cm, test, title, kinds, address, brand)
        assert got == want, "r07: case %s/%s gives %s" % (want[0], want[2], got[0])
    assert _v(cm, rules, "Maison Exemple Homage 100ml") == ("genuine", "copy_words", "title"), "r07: homage genuine"
    assert _v(cm, rules, "Velvet Homage 100ml") == ("copy", "copy_words", "title"), "r07: homage copy"
    assert _v(cm, rules, "Homage Velvet 100ml") == ("genuine", "copy_words", "title"), "r07: homage at the start"
    phrases = {"margiela", "martin margiela", "maison margiela", "maison martin margiela"}
    phrases |= {p + " paris" for p in phrases}
    assert {fam: set(p) for fam, p in cm.GENUINE_LINES} == {"replica": phrases, "ar_replica": phrases}, (
        "r07: the committed entries")
    want = {fam: {_norm(p) for p in ps} for fam, ps in cm.GENUINE_LINES}
    assert {fam: set(ps) for fam, ps in rules.genuine} == want, "r07: the rules' entries"


#: a number after type: (title, address, the verdict's triple). A size is a number with its unit glued to it or as
#: its next word (a unit of two characters or more); a decimal size is read only where the title itself writes the
#: two numbers with a full stop or a comma between them, never in an address; the number of a numbered line is no size;
#: Arabic-Indic digits are read as the digits 0 to 9
TYPE_SIZES = (
    ("Maison Exemple Velvet Night Type 3.4 oz", None, ("copy", "brand_type", "title")),
    ("Maison Exemple Velvet Night Type 3,4 oz", None, ("copy", "brand_type", "title")),
    ("Maison Exemple Velvet Night Type 2.5ml", None, ("copy", "brand_type", "title")),
    ("Maison Exemple Velvet Night Type 5g", None, ("copy", "brand_type", "title")),
    ("Maison Exemple Numbers Type 1 2.5ml", None, (None, None, None)),
    ("Maison Exemple Numbers Type 1 100ml", None, (None, None, None)),
    ("Maison Exemple Numbers Type 1 100 ml", None, (None, None, None)),
    ("Maison Exemple Numbers Type 2 50ml EDP", None, (None, None, None)),
    ("Maison Exemple Lumen 100ml", "maison-exemple-numbers-type-1-100ml", (None, None, None)),
    ("Maison Exemple Lumen 100ml", "maison-exemple-velvet-type-3-50ml-edt", (None, None, None)),
    ("Maison Exemple Lumen 100ml", "maison-exemple-velvet-type-3-4-oz", (None, None, None)),
    ("Maison Exemple Numbers Type 1 L'Eau EDT 100ml", None, (None, None, None)),
    ("Maison Exemple Numbers Type 1 G Edition", None, (None, None, None)),
    ("Maison Exemple Numbers Type 1 100ml 2.5 oz", None, (None, None, None)),
    ("Maison Exemple Lumen 100ml", "maison-exemple-velvet-type-3.4-oz", (None, None, None)),
    ("Maison Exemple Lumen 3.4 oz", "maison-exemple-velvet-type-3-4-oz", (None, None, None)),
    ("Maison Exemple Velvet Night Type \u0663.\u0664 oz", None, ("copy", "brand_type", "title")),
)


def test_rdr_copy_r08_brand_type(monkeypatch):
    """The family brand_type: "<house> type" with a house run anywhere before; EDP, EDT, EDC or Eau after, a word such
    as skin, hair or bottle beside it, or a number that is no size after: not met; an ordinary word as a one-token
    house is no house; a stopped first type hides no second one. The sizes after type: a glued unit, a unit of two
    characters or more as the next word, a decimal size the title itself writes; no decimal size in an address, no
    size in the number of a numbered line."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    plain = "Maison Exemple Lumen 100ml"
    for title, address, brand, want in (
            ("Maison Exemple Type Perfume Oil 10ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Type Velvet 50ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Velvet Night Type 100ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Type 100 ml", None, HOUSE, ("copy", "brand_type", "title")),
            (plain, "maison-exemple-velvet-night-type", HOUSE, ("copy", "brand_type", "address")),
            ("Quorvelle Type Velvet 30ml", None, OWN, ("copy", "brand_type", "title")),
            ("Skin Type Maison Exemple Type Velvet", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Type Parfum 100ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Perfume Type 50ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Velvet Type: EDP 100ml", None, HOUSE, (None, None, None)),
            ("Maison Exemple Type EDP", None, HOUSE, (None, None, None)),
            ("Skin Type Lotion", None, HOUSE, (None, None, None)),
            ("Maison Exemple Body Type Lotion", None, HOUSE, (None, None, None)),
            ("Maison Exemple Numbers Type 1 Bergamot EDT 100ml", None, HOUSE, (None, None, None)),
            (plain, "maison-exemple-numbers-type-1-bergamot-edt-100ml", HOUSE, (None, None, None)),
            ("Oud Type Velvet 30ml", None, OWN, (None, None, None)),
            ("Velvet Type 50ml", None, OWN, (None, None, None))):
        got = _v(cm, rules, title, None, address, brand)
        assert got == want, "r08: case %s/%s gives %s" % (want[0], want[2], got[0])
    bad = [n for n, (title, address, want) in enumerate(TYPE_SIZES) if _v(cm, rules, title, None, address) != want]
    assert bad == [], "r08: a number after type: cases %s" % bad
    assert _v(cm, rules, plain, ["Maison Exemple Type Velvet"]) == (None, None, None), "r08: type read in a kind"


def _list_world(d09, vendor=HOUSE):
    rp = _rp()
    shop = [_shop_c(d09, 30, "Maison Exemple Lumen EDP 100ml", "lumen-edp", "", [], vendor=vendor)]
    return rp._join(rp._shop_host(d09, LIST_C, shop, 1))


def test_rdr_copy_r09_the_own_brand_setting(monkeypatch, tmp_path, caplog):
    """The setting is JSON text of an object host -> brand texts, read by own_brand_hosts():
    unset or blank: none; hosts folded by strip and lower; a bad value raises. In verdict a listed host's product
    under another brand is (copy, listed, listed), its own brand (normalised) is not, an empty list lists every
    product. In a run the host matches exactly after strip and lower ("www." is another host), no record holds a
    brand of the setting or an unwalked host of it, and the list line holds the count only. A run with no copy
    ends with a total line of zero hosts and zero counts. A listed host keeps its own-brand product."""
    common, fw = _walker()
    cm, rules = _rules(monkeypatch)
    d09 = _d09()
    for value in (None, "", "   "):
        d09._set(monkeypatch, OWN_SETTING, value)
        assert fw.own_brand_hosts() == {}, "r09: unset or blank is not empty"
    d09._set(monkeypatch, OWN_SETTING, '{" COPY-LIST.Example.Test ": ["%s"], "other.example.test": []}' % OWN)
    got = {k: tuple(v) for k, v in fw.own_brand_hosts().items()}
    assert got == {LIST_C: (OWN,), "other.example.test": ()}, "r09: the setting read"
    for bad in ("{not json", "[]", '{"a.example.test": "x"}', '{"a.example.test": [1]}', "7"):
        d09._set(monkeypatch, OWN_SETTING, bad)
        raised = False
        try:
            fw.own_brand_hosts()
        except Exception:  # noqa: BLE001
            raised = True
        assert raised, "r09: a bad value %d is read" % len(bad)
    plain = "Maison Exemple Lumen 100ml"
    assert _v(cm, rules, plain, own=(OWN,)) == ("copy", "listed", "listed"), "r09: another brand not listed"
    assert _v(cm, rules, plain, brand=OWN, own=(OWN,)) == (None, None, None), "r09: the own brand listed"
    assert _v(cm, rules, plain, brand=" exemple  COPIES ", own=(OWN,)) == (None, None, None), "r09: not normalised"
    assert _v(cm, rules, "Matching Velvet Night", brand=OWN, own=(OWN,)) == ("copy", "matching", "title"), (
        "r09: an own-brand copy")
    assert _v(cm, rules, plain, brand=OWN, own=()) == ("copy", "listed", "listed"), "r09: an empty list"
    setting = '{" COPY-LIST.Example.Test ": ["%s"], "unwalked.example.test": []}' % OWN
    run = _walk(monkeypatch, tmp_path, caplog, _list_world(d09), copy=APPLY, own=setting, name="r09_a.json")
    (entry,) = run.report["hosts"]
    assert entry["kept"] == 0 and entry["counts"].get("copy") == 1, "r09: the listed product is kept"
    assert (INFO, LIST_FMT % (PREFIX, "apply", 2, VERSION)) in _unit(run), "r09: the list line"
    assert (INFO, _copy_line(LIST_C, copy=1, listed=1)) in _unit(run), "r09: the copy line"
    assert not any(OWN in m or "unwalked" in m for _n, _l, m in run.records), "r09: a record holds the setting"
    run = _walk(monkeypatch, tmp_path, caplog, _list_world(d09), copy=APPLY, own='{"www.%s": []}' % LIST_C,
                name="r09_b.json")
    (entry,) = run.report["hosts"]
    assert entry["kept"] == 1 and entry["counts"].get("copy", 0) == 0, "r09: a www. entry matched the host"
    assert (INFO, TOTAL_FMT % ((PREFIX, "apply", 0) + (0,) * len(LOG_KEYS))) in _unit(run), "r09: the total line"
    run = _walk(monkeypatch, tmp_path, caplog, _list_world(d09, vendor=OWN), copy=APPLY, own=setting, name="r09_c.json")
    (entry,) = run.report["hosts"]
    assert entry["kept"] == 1 and entry["counts"].get("copy", 0) == 0, "r09: the own-brand product is not kept"
    assert [p["brand"] for p in run.rows()[0]] == [OWN], "r09: the own-brand product is not stored"


def test_rdr_copy_r10_the_three_modes(monkeypatch, tmp_path, caplog):
    """DRY equals OFF but for the unit's records (requests, rows, report, host lines in today's
    format, totals); the unit's records literally, in their places. APPLY: each copy has no row (a noted product is
    stored), the host line by the second format with kept, offers and copy moved, products == kept + the nine +
    copy, the report's counts and the totals hold copy, no sample. With RDR-PERF at apply: a words product marked in
    its handle only counts perf words and copy; a no-signal product whose kind holds matching is excluded there
    and never reaches the mark."""
    rp = _rp()
    common, fw = _walker()
    _cm()
    d09 = _d09()
    off = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), name="r10_off.json")
    dry = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), copy=DRY, name="r10_dry.json")
    assert dry.rc == 0 and _rest(dry) == off.records, "r10: dry differs from off beyond the unit"
    assert [f for f, same in rp._same_rig(dry, off) if not same] == [], "r10: dry differs in the rig"
    assert dry.report == off.report, "r10: dry differs in the report"
    assert _unit(dry) == _dry_unit(), "r10: the dry records (%d)" % len(_unit(dry))
    msgs = [m for _n, _l, m in dry.records]
    assert msgs[1].startswith(UNIT + "_list "), "r10: the list line's place"
    for _n, _l, m in _host_records(dry):
        i = msgs.index(m)
        assert msgs[i + 1].startswith(UNIT + " host="), "r10: a copy line not right after its host line"
    totals = [i for i, m in enumerate(msgs) if m.startswith(PREFIX + " totals ")]
    assert len(totals) == 1 and msgs[totals[0] + 1].startswith(UNIT + "_total "), "r10: the total line's place"
    app = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), copy=APPLY, name="r10_apply.json")
    assert app.rc == 0 and _unit(app) == _dry_unit("apply", samples=False), "r10: the apply records"
    off_variants, off_offers = rp._projection(off)
    app_variants, app_offers = rp._projection(app)
    dropped = {t for ts in DROPS.values() for t in ts}
    assert app_variants == [v for v in off_variants if v[1] not in dropped], "r10: the apply variants"
    assert app_offers == [o for o in off_offers if o[2] not in dropped], "r10: the apply offers"
    off_names = {p["name"] for p in off.rows()[0]}
    assert {p["name"] for p in app.rows()[0]} == off_names - dropped, "r10: the apply products"
    hosts = {SHOP_C: SHOP_C, WOO_C: WOO_C, "salla": rp.SALLA_A, "zid": rp.ZID_A}
    off_lines = {m.split(" ")[1][5:]: m for _n, _l, m in _host_records(off)}
    app_lines = {m.split(" ")[1][5:]: m for _n, _l, m in _host_records(app)}
    for key, host in hosts.items():
        n = len(DROPS[key])
        f = _fields(off_lines[host])
        offers = sum(1 for o in app_offers if o[0] == host)
        want = re.sub(r" kept=\d+ ", " kept=%d " % (f["kept"] - n), off_lines[host], count=1)
        want = re.sub(r" offers=\d+ ", " offers=%d " % offers, want, count=1) + " copy=%d" % n
        assert app_lines[host] == want, "r10: the apply host line of %s" % key
        g = _fields(app_lines[host])
        assert g["products"] == g["kept"] + sum(g[k] for k in PRE_KEPT) + g["copy"], "r10: the sum of %s" % key
        (entry,) = [e for e in app.report["hosts"] if e["host"] == host]
        assert entry["counts"].get("copy") == n, "r10: the report's copy of %s" % key
    (tot,) = [m for _n, _l, m in off.records if m.startswith(PREFIX + " totals ")]
    pairs = dict(p.split("=") for p in tot.split(" ")[2:])
    pairs["juices"] = str(int(pairs["juices"]) - 7)
    pairs["copy"] = "7"
    want = PREFIX + " totals " + " ".join("%s=%s" % (k, pairs[k]) for k in sorted(pairs))
    assert (COMMON_LOGGER, INFO, want) in app.records, "r10: the apply totals line"
    shops = {"about": "Invented list for a test.", "hosts": [PERF_C], "rules_off": [], "exclude_words": ["matching"]}
    items = [_shop_c(d09, 40, "Quenvara Velvet Scent", "velvet-night-clone", "", []),
             _shop_c(d09, 41, "Quenvara Dune Scent", "dune-scent", "Matching", [])]
    world = rp._join(rp._shop_host(d09, PERF_C, items, 1))
    run = _walk(monkeypatch, tmp_path, caplog, world, copy=APPLY, perf=APPLY, shops=shops, name="r10_perf.json")
    (entry,) = run.report["hosts"]
    assert entry["kept"] == 0 and entry["counts"].get("copy") == 1, "r10: the perf words product"
    assert entry["counts"].get("non_fragrance") == 1, "r10: the excluded product"
    perf = [m for _n, _l, m in run.records if m.startswith(PREFIX + " perf host=")]
    assert len(perf) == 1 and " words=1 " in perf[0] and " excluded=1 " in perf[0], "r10: the perf line"
    assert (INFO, _copy_line(PERF_C, perf="apply", copy=1, address=1)) in _unit(run), "r10: the copy line"


def test_rdr_copy_r11_lines_census_and_samples(monkeypatch):
    """By ast over the walker, exactly one logger call carries each of the
    unit's eight markers with its method and exact format, one call has the apply host-line format (ending in the
    starred drop counts and one count, no operator); every logger call keeps a constant format, %s and %d only.
    The samples: dry only, at most 12 copy, 4 noted, 4 stopped and genuine together per host, each sample
    (outcome, place, word, brand, title, seen), the title and seen cut as a perf sample's title is (80), the brand
    folded to one line the same way.
    """
    rp = _rp()
    common, fw = _walker()
    cm, rules = _rules(monkeypatch)
    tree = rp._walker_tree()
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger" and n.args]
    for marker, method, fmt in UNIT_CALLS:
        hits = [c for c in calls if rp._fmt(c.args[0]) is not None and marker in rp._fmt(c.args[0])]
        assert len(hits) == 1, "r11: %d logger calls carry %r" % (len(hits), marker)
        assert hits[0].func.attr == method and rp._fmt(hits[0].args[0]) == fmt, "r11: the call of %r" % marker
        for word in rp.MARKERS + (" perf host=", " neg_total "):
            assert word not in fmt, "r11: a format of the unit holds %r" % word
    hits = [c for c in calls if rp._fmt(c.args[0]) == HOST_LINE_APPLY_FMT]
    assert len(hits) == 1, "r11: %d calls with the apply host-line format" % len(hits)
    args = hits[0].args
    assert len(args) == 11 and isinstance(args[9], ast.Starred), "r11: the apply host-line call's arguments"
    assert not any(isinstance(x, (ast.BinOp, ast.JoinedStr)) for x in ast.walk(hits[0])), "r11: an operator"
    for c in calls:
        f = rp._fmt(c.args[0])
        assert f is not None and "%" not in f.replace("%s", "").replace("%d", ""), "r11: a logger call's format"
    walk = fw.HostWalk({"host": SHOP_C}, {})
    walk.copy_mode, walk.copy_rules = common.MODE_DRY, rules
    note = fw._copy_note
    for i in range(15):
        assert note(walk, "Velvet Matching %d" % i, [], "", HOUSE) is False, "r11: dry dropped a copy"
    for i in range(6):
        note(walk, "Maison Exemple Lumen %d" % i, ["Clone"], "", HOUSE)
    for i in range(3):
        note(walk, "New Version Of Velvet %d" % i, [], "", HOUSE)
    for i in range(3):
        note(walk, "Maison Exemple Homage %d" % i, [], "", HOUSE)
    want = {"copy": 15, "title": 15, "noted": 6, "kind": 6, "stopped": 3, "genuine": 3}
    assert {k: v for k, v in walk.copy.items() if v} == want, "r11: the dry counts"
    outcomes = [s[0] for s in walk.copy_samples]
    assert outcomes == ["copy"] * 12 + ["noted"] * 4 + ["stopped"] * 3 + ["genuine"], "r11: the samples kept"
    assert walk.copy_samples[0] == ("copy", "title", "matching", HOUSE, "Velvet Matching 0", "Velvet Matching 0"), (
        "r11: a sample's fields")
    long_title = "Velvet Matching " + "x" * 90
    long_kind = "Clone " + "y" * 90
    walk = fw.HostWalk({"host": SHOP_C}, {})
    walk.copy_mode, walk.copy_rules = common.MODE_DRY, rules
    note(walk, long_title, [], "", HOUSE)
    note(walk, "Maison Exemple Lumen 1", [long_kind], "", HOUSE)
    got = [(s[0], s[4], s[5]) for s in walk.copy_samples]
    want = [("copy", fw._perf_title(long_title), fw._perf_title(long_title)),
            ("noted", fw._perf_title("Maison Exemple Lumen 1"), fw._perf_title(long_kind))]
    assert got == want, "r11: a sample's title or seen not cut"
    assert all(len(s[4]) <= 80 and len(s[5]) <= 80 for s in walk.copy_samples), "r11: a sample over 80 characters"
    walk = fw.HostWalk({"host": SHOP_C}, {})
    walk.copy_mode, walk.copy_rules = common.MODE_DRY, rules
    note(walk, "Velvet Matching 7", [], "", "Maison\nExemple\u200b")
    assert [s[3] for s in walk.copy_samples] == [HOUSE], "r11: a sample's brand not folded to one line"
    walk = fw.HostWalk({"host": SHOP_C}, {})
    walk.copy_mode, walk.copy_rules = common.MODE_APPLY, rules
    assert note(walk, "Velvet Matching 1", [], "", HOUSE) is True, "r11: apply kept a copy"
    assert note(walk, "Maison Exemple Lumen 1", ["Clone"], "", HOUSE) is False, "r11: apply dropped a noted product"
    assert walk.copy_samples == [] and walk.copy.get("copy") == 1, "r11: apply samples or counts"


def test_rdr_copy_r12_never_raises(monkeypatch, tmp_path, caplog):
    """A verdict fault counts error and keeps the product; a fault of the word rules logs copy_rules_skipped with
    the type's name and runs as off; a bad setting (bad JSON or a wrong shape) logs copy_list_skipped with the
    type's name only (never the value), the list is empty and the marks still act; rc 0 each time."""
    common, fw = _walker()
    cm, rules = _rules(monkeypatch)
    d09 = _d09()

    def boom(*a, **k):
        raise RuntimeError("invented")

    walk = fw.HostWalk({"host": SHOP_C}, {})
    walk.copy_mode, walk.copy_rules = common.MODE_APPLY, rules
    monkeypatch.setattr(cm, "verdict", boom)
    assert fw._copy_note(walk, "Velvet Matching", [], "", HOUSE) is False, "r12: a fault dropped the product"
    assert walk.copy.get("error") == 1, "r12: the fault not counted"
    monkeypatch.undo()
    off = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), name="r12_off.json")
    monkeypatch.setattr(cm, "rules", boom)
    run = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), copy=DRY, name="r12_rules.json")
    assert run.rc == 0 and _unit(run) == [(WARNING, RULES_SKIPPED_FMT % (PREFIX, "RuntimeError"))], (
        "r12: the rules fault records")
    assert _rest(run) == off.records and run.report == off.report, "r12: the rules fault is not off"
    monkeypatch.undo()
    for n, bad in enumerate(("{not json", '{"%s": "x"}' % SHOP_C)):
        run = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), copy=DRY, own=bad, name="r12_list_%d.json" % n)
        unit = _unit(run)
        assert run.rc == 0 and unit and unit[0][0] == WARNING and re.fullmatch(
            r"\[FEED_WALKER\] copy_list_skipped \([A-Za-z_][A-Za-z0-9_]*\)", unit[0][1]), (
            "r12: the list fault %d's warning" % n)
        assert not any(bad in m for _x, _l, m in run.records), "r12: the list fault %d's value logged" % n
        assert unit[1:] == _dry_unit(), "r12: the list fault %d's records" % n


def test_rdr_copy_r14_the_module_is_the_one_source(monkeypatch):
    """The walker imports scripts.copy_marks inside functions only, never at module level; no string
    constant of the walker equals a form or its normalised tokens (the outcome and count words aside)."""
    rp = _rp()
    _walker()
    cm, rules = _rules(monkeypatch)
    tree = rp._walker_tree()

    def imports(nodes):
        return [n for n in nodes if (isinstance(n, ast.ImportFrom) and (n.module == "scripts.copy_marks" or (
            n.module == "scripts" and any(a.name == "copy_marks" for a in n.names)))) or (
            isinstance(n, ast.Import) and any(a.name == "scripts.copy_marks" for a in n.names))]

    assert imports(tree.body) == [], "r14: the module imported at module level"
    assert len(imports(list(ast.walk(tree)))) >= 1, "r14: the module never imported"
    texts = set()
    for _fam, items in FAMILIES:
        for form, _p, _o in items:
            texts.add(form.casefold())
            texts.add(" ".join(_norm(form)))
    texts -= set(LOG_KEYS) | {"noted"}
    consts = [n.value.strip().casefold() for n in ast.walk(tree) if isinstance(n, ast.Constant)
              and isinstance(n.value, str)]
    hits = sorted(c for c in consts if c in texts)
    assert hits == [], "r14: %d string constants of the walker are forms" % len(hits)


def _table():
    """The normalised table as r15 digests it."""
    return [[fam, [[list(_norm(form)), list(places), o] for form, places, o in items]] for fam, items in FAMILIES]


def test_rdr_copy_r15_rule_shape(monkeypatch):
    """Every form 1..3 normalised tokens, no normalised form in two families, TABLE_SHA256 the sha256
    of the normalised table (json, ASCII, no spaces) beside the version."""
    _rp()._belt(monkeypatch)
    cm = _cm()
    seen = {}
    for fam, items in FAMILIES:
        for form, _p, _o in items:
            toks = _norm(form)
            assert 1 <= len(toks) <= 3, "r15: a form of %s has %d tokens" % (fam, len(toks))
            assert seen.setdefault(toks, fam) == fam, "r15: a form stands in %s and %s" % (seen[toks], fam)
    text = json.dumps(_table(), ensure_ascii=True, separators=(",", ":"))
    assert cm.TABLE_SHA256 == hashlib.sha256(text.encode("ascii")).hexdigest(), "r15: TABLE_SHA256"
    assert cm.COPY_MARKS_VERSION == VERSION and cm.MARK_FAMILIES == FAMILIES, "r15: the version and the table"


#: genuine shapes of the bare word, each None with ordinary words as one-token houses
ORDINARY_SHAPES = ("Inspiration", "Maison Exemple's Inspiration - Rose, Musk and Amber", "Oud Inspiration 100ml",
                   "Maison Exemple - Classic Impression", "Maison Exemple Impressions 2 EDP", "Blue Impression 50ml")


def test_rdr_copy_r16_an_ordinary_word_is_no_other_house(monkeypatch):
    """For the bare inspiration and impression and for "<house> type", a one-token house
    run that is an ordinary word is no other house: the five genuine shapes are not met; another house is. The own
    house is a test house here too: under its own brand it is no other house, under another brand it is one. A house
    that is a part of the stored brand, or that holds it, is no other house."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES + (("maison", "exemple"),))
    assert tuple(cm.ORDINARY_HOUSE_WORDS) == ORDINARY and rules.ordinary == frozenset(ORDINARY), "r16: the words"
    bad = [n for n, t in enumerate(ORDINARY_SHAPES) if _v(cm, rules, t) != (None, None, None)]
    assert bad == [], "r16: genuine shapes met: %s" % bad
    assert _v(cm, rules, "Quorvelle Velvet Inspiration", brand=OWN) == ("copy", "inspiration", "title"), "r16: house"
    assert _v(cm, rules, "Rose Quorvelle Impression", brand=OWN) == ("copy", "impression", "title"), "r16: house"
    assert _v(cm, rules, "Oud Type Velvet 30ml", brand=OWN) == (None, None, None), "r16: type after an ordinary word"
    assert _v(cm, rules, "Maison Exemple Inspiration", brand=HOUSE) == (None, None, None), "r16: the own brand"
    assert _v(cm, rules, "Maison Exemple Inspiration", brand=OWN) == ("copy", "inspiration", "title"), (
        "r16: the house under another brand")
    rules = dataclasses.replace(rules, houses=rules.houses | {("quorvelle", "paris")})
    for title, brand in (("Quorvelle Velvet Inspiration", "Quorvelle Paris"),
                         ("Quorvelle Paris Velvet Inspiration", "Quorvelle")):
        assert _v(cm, rules, title, brand=brand) == (None, None, None), "r16: a part of the brand is another house"


def test_rdr_copy_r17_a_place_is_read_up_to_a_bound(monkeypatch):
    """A place is read up to its first 4,000 characters and its first 200 words: a mark at word 150 or 200 of a title
    or of a kind is met, a mark behind 200 words is not (in a kind: not noted); a mark behind nine words that fill
    3,600 characters is met, behind ten that fill 4,000 it is not; a mark whose last letter is character 4,000 is met,
    one letter further it is not. The seen text of a verdict stays the whole text.
    A title of 5,000 repeats of the bare word inspiration asks for another house at most 200 times."""
    cm, rules = _rules(monkeypatch)
    chars, words = BOUNDS[0][1], BOUNDS[1][1]
    plain = "Maison Exemple Lumen 100ml"

    def behind(n):
        return " ".join(["Velvet"] * n + ["Dupe"])

    wide = "v" * (chars // 10 - 1) + " "
    cases = ((behind(149), None, ("copy", "dupe", "title")),
             (behind(words - 1), None, ("copy", "dupe", "title")),
             (wide * 9 + "Dupe", None, ("copy", "dupe", "title")),
             (plain, [behind(149)], ("noted", "dupe", "kind")),
             (plain, [behind(words - 1)], ("noted", "dupe", "kind")),
             (behind(words), None, (None, None, None)),
             (wide * 10 + "Dupe", None, (None, None, None)),
             (plain, [behind(words)], (None, None, None)),
             ("v" * (chars - 5) + " Dupe", None, ("copy", "dupe", "title")),
             ("v" * (chars - 4) + " Dupe", None, (None, None, None)))
    bad = [n for n, (title, kinds, want) in enumerate(cases) if _v(cm, rules, title, kinds) != want]
    assert bad == [], "r17: the bound of a place: cases %s" % bad
    whole = "Velvet Dupe " + "velvet " * (chars // 6)
    got = cm.verdict(rules, whole, None, None, HOUSE)
    assert got.outcome == "copy" and got.seen == whole, "r17: the seen text of a long title is not the whole text"
    assert (_need(cm, "PLACE_CHARS"), _need(cm, "PLACE_TOKENS")) == (chars, words), "r17: the bound's two values"
    real = _need(cm, "_other_house")
    calls = [0]

    def counted(*a, **k):
        calls[0] += 1
        assert calls[0] <= words, "r17: another house is asked for more than %d times" % words
        return real(*a, **k)

    monkeypatch.setattr(cm, "_other_house", counted)
    got = _v(cm, rules, " ".join(["Inspiration"] * 5000))
    assert got == (None, None, None) and 0 < calls[0] <= words, "r17: asked %d times, outcome %s" % (calls[0], got[0])


def _marked_pages(host, urls, marked, category):
    """A host of a further reader as RDR-PERF builds it, extended here: the product node of its first page gets
    ``category`` (the builder gives none) and its second page stands at the address ``marked``, in the sitemap too."""
    merchants, routes = host
    out = {}
    for url, (status, headers, body) in routes.items():
        if url == urls[0]:
            body = body.replace('"@type": "Product", ', '"@type": "Product", "category": "%s", ' % category, 1)
        out[marked if url == urls[1] else url] = (status, headers, body.replace(urls[1], marked))
    return merchants, out


def test_rdr_copy_r18_the_further_readers_pass_category_and_address(monkeypatch, tmp_path, caplog):
    """One dry run over a Salla host and a Zid host of three pages each, no title with a mark. The page whose category
    alone holds a mark is noted (kind and noted on that host's copy line); the page whose address alone holds one (the
    part before p<digits> for Salla, the part after /products/ for Zid) is a copy counted under address; the third
    page counts nothing. Every product is stored."""
    rp = _rp()
    _walker()
    d09 = _d09()
    salla = ("Maison Exemple Sahar EDP 100ml", "Maison Exemple Amber EDP 100ml", "Maison Exemple Harbor EDP 100ml")
    zid = ("Maison Exemple Rimal EDP 100ml", "Maison Exemple Tide EDP 100ml", "Maison Exemple Pier EDP 100ml")
    world = rp._join(
        _marked_pages(rp._salla_host(d09, salla, 1), rp.salla_urls(), "https://%s/mv-scent-dupe/p3002" % rp.SALLA_A,
                      "Matching"),
        _marked_pages(rp._zid_host(d09, zid, 2), rp.zid_urls(), "https://%s/products/sv-b-scent-dupe" % rp.ZID_A,
                      "Matching"))
    run = _walk(monkeypatch, tmp_path, caplog, world, copy=DRY, name="r18.json")
    assert run.rc == 0, "r18: main returned %s" % run.rc
    want = [(INFO, LIST_FMT % (PREFIX, "dry", 0, VERSION))]
    for host, brand, titles, slug in ((rp.SALLA_A, rp.SALLA_BRAND, salla, "mv-scent-dupe"),
                                      (rp.ZID_A, rp.ZID_BRAND, zid, "sv-b-scent-dupe")):
        line = (INFO, _copy_line(host, copy=1, kind=1, address=1, noted=1))
        assert line in _unit(run), "r18: the category or the address of a page is not read: %s" % host
        want += [line, (INFO, _sample(host, "noted", "kind", "matching", brand, titles[0], "Matching")),
                 (INFO, _sample(host, "copy", "address", "dupe", brand, titles[1], slug))]
    want.append((INFO, TOTAL_FMT % (PREFIX, "dry", 2, 2, 0, 2, 2, 0, 0, 0, 0, 2, 0, 0, 0)))
    assert _unit(run) == want, "r18: the records of the two hosts (%d)" % len(_unit(run))
    names = {p["name"] for p in run.rows()[0]}
    assert names == set(salla + zid), "r18: %d stored names, want %d" % (len(names), len(salla + zid))


def test_rdr_copy_r19_shop_kinds_and_number_tags(monkeypatch, tmp_path, caplog):
    """In a dry run a Shopify product whose product type alone holds a mark, and one whose tags are one text with a
    mark behind a comma, are each noted under kind: counted, sampled and stored. A WooCommerce product whose tags are
    a number, in a dry run: main returns 0, its host ends ok and its copy line holds no count."""
    rp = _rp()
    _walker()
    d09 = _d09()
    titles = ("Maison Exemple Quay EDP 100ml", "Maison Exemple Pier EDP 100ml")
    typed = _shop_c(d09, 70, titles[0], "quay-edp", "Clone", [])
    texted = _shop_c(d09, 71, titles[1], "pier-edp", "", [])
    texted["tags"] = "x, Clone"
    run = _walk(monkeypatch, tmp_path, caplog, rp._join(rp._shop_host(d09, SHOP_C, [typed, texted], 1)), copy=DRY,
                name="r19_shop.json")
    want = [(INFO, LIST_FMT % (PREFIX, "dry", 0, VERSION)), (INFO, _copy_line(SHOP_C, kind=2, noted=2)),
            (INFO, _sample(SHOP_C, "noted", "kind", "clone", HOUSE, titles[0], "Clone")),
            (INFO, _sample(SHOP_C, "noted", "kind", "clone", HOUSE, titles[1], "Clone")),
            (INFO, TOTAL_FMT % (PREFIX, "dry", 0, 0, 0, 2, 0, 0, 0, 0, 0, 2, 0, 0, 0))]
    assert run.rc == 0 and _unit(run) == want, "r19: the records of the two kinds (%d)" % len(_unit(run))
    names = {p["name"] for p in run.rows()[0]}
    assert names == set(titles), "r19: %d stored names, want %d" % (len(names), len(titles))
    woo = [_woo_c(d09, 9, "Maison Exemple Sable EDP 75ml", [], 5, "sable-edp")]
    tags = _walk(monkeypatch, tmp_path, caplog, rp._join(rp._woo_host(d09, WOO_C, woo, 1)), copy=DRY,
                 name="r19_tags.json")
    assert tags.rc == 0, "r19: main returned %s on number tags" % tags.rc
    assert [h["reason"] for h in tags.report["hosts"]] == ["ok"], "r19: the host with number tags"
    assert (INFO, _copy_line(WOO_C)) in _unit(tags), "r19: the copy line of the host with number tags"


class _Raising:
    """A stand-in for a table of names: every read of it raises."""

    def __iter__(self):
        raise RuntimeError("invented")

    def __len__(self):
        raise RuntimeError("invented")

    def __getitem__(self, key):
        raise RuntimeError("invented")


def test_rdr_copy_r20_line_faults_and_the_places_of_the_lines(monkeypatch, tmp_path, caplog):
    """A fault while a host's copy line is written is one copy_skipped warning for that host, a fault at the total
    line one copy_lines_skipped warning, each with the type's name only: main returns 0, the report is written and
    the rest of the run is the off run's. With the perfume test and the scent denial also dry: each copy line stands
    right after its host line, the copy total line right after the scent denial's total line and before the perfume
    test's."""
    rp = _rp()
    common, fw = _walker()
    d09 = _d09()
    off = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), name="r20_off.json")
    monkeypatch.setattr(fw, "COPY_LOG_KEYS", _Raising())
    run = _walk(monkeypatch, tmp_path, caplog, _copy_world(d09), copy=DRY, name="r20_fault.json")
    hosts = (SHOP_C, WOO_C, rp.SALLA_A, rp.ZID_A)
    want = ([(INFO, LIST_FMT % (PREFIX, "dry", 0, VERSION))]
            + [(WARNING, SKIPPED_FMT % (PREFIX, host, "RuntimeError")) for host in hosts]
            + [(WARNING, LINES_SKIPPED_FMT % (PREFIX, "RuntimeError"))])
    assert run.rc == 0 and _unit(run) == want, "r20: the records of the two faults (%d)" % len(_unit(run))
    assert run.report is not None and run.report == off.report, "r20: the report of the run with the faults"
    assert _rest(run) == off.records, "r20: the run with the faults differs from off beyond the unit"
    monkeypatch.undo()
    scent = _need(fw, "SCENT_DENIAL_FLAG")
    run = rp._walk(monkeypatch, tmp_path, caplog, _copy_world(d09), perf=DRY, name="r20_places.json",
                   shops=rp._shops_json(), extra=((COPY_FLAG, DRY), (OWN_SETTING, None), (scent, DRY)))
    msgs = [m for _n, _l, m in run.records]
    lines = [m for _n, _l, m in _host_records(run)]
    assert run.rc == 0 and len(lines) == 4, "r20: main returned %s with %d host lines" % (run.rc, len(lines))
    assert all(msgs[msgs.index(m) + 1].startswith(UNIT + " host=") for m in lines), (
        "r20: a copy line not right after its host line")
    totals = [i for i, m in enumerate(msgs) if m.startswith(PREFIX + " totals ")]
    assert len(totals) == 1 and len(msgs) > totals[0] + 2, "r20: %d totals lines" % len(totals)
    after = [m.split(" ")[1] for m in msgs[totals[0] + 1:totals[0] + 3]]
    assert after == ["neg_total", "copy_total"], "r20: the two lines after the totals line are %s" % after
    perf = [i for i, m in enumerate(msgs) if m.startswith(PREFIX + " perf_total ")]
    assert len(perf) == 1 and perf[0] > totals[0] + 2, "r20: the perfume test's total line (%d found)" % len(perf)


def test_rdr_copy_r21_no_ordinary_word_is_a_committed_house(monkeypatch):
    """With the committed lists (the fragrance lexicon's houses and the price service's brand list) no ordinary word
    is a one-token house of the rules: the ordinary words act only once a list names such a house. Both lists are
    loaded: a house that only the lexicon holds and one that only the brand list holds, each picked here by code, are
    met before type under another brand."""
    cm, rules = _rules(monkeypatch)
    ps = importlib.import_module("app.services.price_service")
    lexicon = {tuple(term.tokens) for term in _cg().load_lexicon().terms
               if (term.section, term.group) == ("fragrance", "houses")}
    listed = {_norm(name) for name in ps.FRAGRANCE_BRAND_KEYWORDS}
    assert rules.houses, "r21: the rules hold no house"
    for name, only in (("lexicon", lexicon - listed), ("brand list", listed - lexicon)):
        picked = sorted(h for h in only if h in rules.houses and all(t.isascii() for t in h))
        assert picked, "r21: no house that only the %s holds" % name
        got = _v(cm, rules, " ".join(picked[0]) + " Type Velvet", brand=OWN)
        assert got == ("copy", "brand_type", "title"), "r21: a house that only the %s holds gives %s" % (name, got[0])
    hits = sorted(w for w in cm.ORDINARY_HOUSE_WORDS if (w,) in rules.houses)
    assert hits == [], "r21: %d ordinary words are one-token houses of the committed lists" % len(hits)


def test_rdr_copy_r22_other_types_and_a_form_of_four_words(monkeypatch):
    """The verdict never raises on inputs of other types (a title that is None or a number, kinds that are one text or
    hold no text, an address that is a number, a brand that is None): nothing is met. rules() builds with a form of
    three words and raises ValueError with a form of four."""
    cm, rules = _rules(monkeypatch)
    nothing = cm.CopyVerdict(None, None, None, None)
    cases = ((None, "Clone", 7, HOUSE), (7, "Velvet Dupe", 7.5, None), (None, [None, 7], None, HOUSE))
    try:
        got = [cm.verdict(rules, *case) for case in cases]
    except Exception as exc:  # noqa: BLE001
        got = type(exc).__name__
    assert got == [nothing] * len(cases), "r22: inputs of other types give %s" % (
        got if isinstance(got, str) else [g.outcome for g in got])
    for form, want in (("velvet night dupe", "built"), ("velvet night dupe clone", "ValueError")):
        monkeypatch.setattr(cm, "MARK_FAMILIES", (("dupe", ((form, ALL, False),)),))
        try:
            cm.rules()
            got = "built"
        except Exception as exc:  # noqa: BLE001
            got = type(exc).__name__
        assert got == want, "r22: rules() with a form of %d words: %s" % (len(form.split()), got)


NOT_MARKED = (None, None, None)
TYPE_TITLE = ("copy", "brand_type", "title")


def test_rdr_copy_r23_the_stored_brand_stands_before_type(monkeypatch):
    """A stored brand that is a listed house is the house before type, in the title and in the address, also where
    neither writes it; under the shop's own brand the same title is not met; every stop of type holds."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES + (("maison", "exemple"),))
    plain = "Velvet Lumen 100ml"
    cases = (("Velvet Night Type 100ml", None, TYPE_TITLE), ("Type 100 ml", None, TYPE_TITLE),
             ("Velvet Night Type Parfum 100ml", None, TYPE_TITLE), ("Velvet Type", None, TYPE_TITLE),
             (plain, "velvet-night-type-100ml", ("copy", "brand_type", "address")),
             ("Velvet Numbers Type 1 100ml", None, NOT_MARKED), ("Velvet Type EDP 100ml", None, NOT_MARKED),
             ("Velvet Skin Type Mist", None, NOT_MARKED), (plain, "velvet-numbers-type-1-100ml", NOT_MARKED))
    assert _wrong(cm, rules, cases) == [], "r23: cases %s" % _wrong(cm, rules, cases)
    assert _wrong(cm, rules, cases, "Maison Exemple Paris") == [], "r23: a brand that holds the house"
    assert _v(cm, rules, "Velvet Night Type 100ml", brand=OWN) == NOT_MARKED, "r23: the shop's own brand"


def test_rdr_copy_r24_a_mark_in_the_brand_field(monkeypatch, tmp_path, caplog):
    """The brand field is a place of its own, read with the forms of a title and of a kind: a mark there is a copy,
    counted under brand with the brand's text as the seen text; the genuine-line rule holds there. At apply the
    product is not stored."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES + (("maison", "exemple"),))
    test = dataclasses.replace(rules, genuine=(("replica", (("exemple",), ("maison", "exemple"))),))
    title = "Velvet Night EDP 100ml"
    for brand, want in (("Inspired by Maison Exemple", ("copy", "inspired", "brand")),
                        ("Maison Exemple Dupe", ("copy", "dupe", "brand")),
                        ("Impression Maison Exemple", ("copy", "impression", "brand")),
                        ("Alternative Maison Exemple", ("copy", "alternative", "brand")),
                        ("Maison Exemple Type", ("copy", "brand_type", "brand")),
                        ("\u0628\u062f\u064a\u0644 Maison Exemple", ("copy", "ar_substitute", "brand")),
                        ("Maison Exemple Replica", ("genuine", "replica", "brand")),
                        ("Velvet Replica", ("copy", "replica", "brand")),
                        ("Maison Exemple", NOT_MARKED), (OWN, NOT_MARKED)):
        got = _v(cm, test, title, brand=brand)
        assert got == want, "r24: case %s/%s gives %s" % (want[0], want[1], got[0])
    assert _v(cm, test, "Exemple Velvet 100ml", brand="Replica") == ("genuine", "replica", "brand"), "r24: the line"
    vendor = "Inspired by " + HOUSE
    shop = [_shop_c(_d09(), 80, title, "velvet-night-edp", "", [], vendor=vendor),
            _shop_c(_d09(), 81, "Maison Exemple Lumen EDP 100ml", "lumen-edp", "", [])]
    for mode, kept in ((APPLY, 1), (DRY, 2)):
        run = _walk(monkeypatch, tmp_path, caplog, _rp()._join(_rp()._shop_host(_d09(), SHOP_C, shop, 1)), copy=mode,
                    name="r24_%s.json" % mode)
        assert run.report["hosts"][0]["kept"] == kept, "r24: the marked product at %s" % mode
        assert (INFO, _copy_line(SHOP_C, copy=1, brand=1)) in _unit(run), "r24: the copy line at %s" % mode
    assert (INFO, _sample(SHOP_C, "copy", "brand", "inspired", vendor, title, vendor)) in _unit(run), "r24: the sample"


def test_rdr_copy_r25_one_marked_option_marks_the_product(monkeypatch, tmp_path, caplog):
    """The option texts of a Shopify product are read, each on its own: one marked option and the whole product is a
    copy, counted under option with the option's text as the seen text; at apply no row of it is stored. An option
    that names an ordinary use or a size marks nothing."""
    rp, d09 = _rp(), _d09()
    texts = (("Original / 100ml", "Clone / 50ml"), ("50ml", "100ml"), ("Matching Set / 100ml", "100ml"))
    names = ("Maison Exemple Velvet Night EDP", "Maison Exemple Lumen EDP", "Maison Exemple Dusk EDP")
    shop = []
    for n, (name, options) in enumerate(zip(names, texts)):
        shop.append(_shop_c(d09, 90 + n, name, "option-%d-edp" % n, "", []))
        shop[-1]["variants"] = [rp._variant(900 + 10 * n + i, text) for i, text in enumerate(options)]
    for mode, stored in ((APPLY, names[1:]), (DRY, names)):
        run = _walk(monkeypatch, tmp_path, caplog, rp._join(rp._shop_host(d09, SHOP_C, shop, 1)), copy=mode,
                    name="r25_%s.json" % mode)
        got = {p["name"] for p in run.rows()[0]}
        assert got == set(stored), "r25: %d stored products at %s, want %d" % (len(got), mode, len(stored))
        assert (INFO, _copy_line(SHOP_C, copy=1, option=1, stopped=1)) in _unit(run), "r25: the copy line at %s" % mode
    want = _sample(SHOP_C, "copy", "option", "clone", HOUSE, names[0], texts[0][1])
    assert (INFO, want) in _unit(run), "r25: the sample"
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    for options, want in ((["Alternative"], ("copy", "alternative")),
                          (["Quorvelle Type / 50ml"], ("copy", "brand_type")),
                          (["Default Title", None, 7], (None, None)), ("Clone", (None, None)), (None, (None, None))):
        got = cm.verdict(rules, names[1], None, None, HOUSE, options=options)
        assert (got.outcome, got.family) == want, "r25: options of the case %s give %s" % (want[0], got.outcome)


#: Arabic forms with one glued particle (waw, kaf, lam, ba), and the waw before a form of two words: (text, family)
AR_GLUED = (("\u0644\u0628\u062f\u064a\u0644", "ar_substitute"),
            ("\u0643\u0645\u0633\u062a\u0648\u062d\u0649", "ar_inspired"),
            ("\u0643\u0634\u0628\u064a\u0647", "ar_lookalike"),
            ("\u0628\u062a\u0642\u0644\u064a\u062f", "ar_imitation"),
            ("\u0648\u0645\u0642\u0644\u062f\u0629", "ar_imitation"),
            ("\u0643\u0645\u0637\u0627\u0628\u0642", "ar_matching"),
            ("\u0648\u0646\u0633\u062e\u0629 \u0645\u0646", "ar_copy"),
            ("\u0648\u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644", "ar_copy"),
            ("\u0628\u0627\u0644\u0645\u0642\u0644\u062f\u0629", "ar_imitation"))


def test_rdr_copy_r26_arabic_particles(monkeypatch):
    """A one-token Arabic form is met with one glued waw, kaf, lam or ba before it, a form of two words with a glued
    waw, in the title, in a kind and in a percent-encoded address; the bare Arabic word for edition, the adjective for
    traditional and a word that only ends in a form are not met."""
    cm, rules = _rules(monkeypatch)
    plain = "Maison Exemple Lumen 100ml"
    for n, (text, fam) in enumerate(AR_GLUED):
        assert _v(cm, rules, "Velvet %s Quorvelle" % text) == ("copy", fam, "title"), "r26: case %d in a title" % n
        assert _v(cm, rules, plain, ["%s Quorvelle" % text]) == ("noted", fam, "kind"), "r26: case %d in a kind" % n
        got = _v(cm, rules, plain, None, quote("velvet-%s-quorvelle" % text.replace(" ", "-")))
        assert got == ("copy", fam, "address"), "r26: case %d in an address" % n
    for n, text in enumerate(("\u0646\u0633\u062e\u0629 \u0645\u062d\u062f\u0648\u062f\u0629",
                              "\u062a\u0642\u0644\u064a\u062f\u064a", "\u0645\u062a\u0628\u062f\u064a\u0644")):
        assert _v(cm, rules, "Velvet %s 100ml" % text) == NOT_MARKED, "r26: the ordinary word %d" % n


def test_rdr_copy_r27_a_mark_glued_to_a_size_or_a_sign(monkeypatch):
    """A word ends at a digit, at a letter of another script, at a trade mark, service mark or registered sign and at
    an HTML entity: a mark there is met. A form inside a longer word of its own script is not. A mark with something
    glued before it does not stand at the start of its place."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    test = dataclasses.replace(rules, genuine=(("replica", (("exemple",),)), ("ar_replica", (("exemple",),))))
    plain = "Maison Exemple Lumen 100ml"
    cases = (("Velvet Night Clone100ml EDP", None, ("copy", "clone", "title")),
             ("Velvet Night 100Clone", None, ("copy", "clone", "title")),
             ("Velvet Night \u0628\u062f\u064a\u0644EDP 100ml", None, ("copy", "ar_substitute", "title")),
             ("Velvet\u0628\u062f\u064a\u0644 100ml", None, ("copy", "ar_substitute", "title")),
             ("Velvet Night Look Alike100ml", None, ("copy", "copy_words", "title")),
             ("Velvet Night Matching\u2122 100ml", None, ("copy", "matching", "title")),
             ("Clone\u2120 Of Velvet Night", None, ("copy", "clone", "title")),
             ("Velvet\u00aeClone 100ml", None, ("copy", "clone", "title")),
             ("Velvet Version&nbsp;Of Quorvelle Oud", None, ("copy", "version_of", "title")),
             ("Velvet Cl&#111;ne 100ml", None, ("copy", "clone", "title")),
             ("Velvet Version&amp;nbsp;Of Quorvelle Oud", None, ("copy", "version_of", "title")),
             ("Quorvelle\u2122 Type\u2122 100ml", None, TYPE_TITLE),
             ("Velvet Night &copycat; 100ml", None, ("copy", "copy_words", "title")),
             (plain, "velvet-night-clone100ml", ("copy", "clone", "address")),
             (plain, "velvet-version-of100ml", ("stopped", "version_of", "address")),
             ("Velvet\u0631\u064a\u0628\u0644\u064a\u0643\u0627 Exemple", None, ("copy", "ar_replica", "title")),
             ("Velvet Cyclones 100ml", None, NOT_MARKED), ("Velvet Copyright 100ml", None, NOT_MARKED),
             ("Velvet \u0628\u062f\u064a\u0644\u0648\u0646 100ml", None, NOT_MARKED))
    assert _wrong(cm, test, cases) == [], "r27: cases %s" % _wrong(cm, test, cases)


def test_rdr_copy_r28_a_maker_at_the_titles_end(monkeypatch):
    """A title that names a listed house behind its last "by" while the brand field holds another name is a copy of
    the family maker, sizes and concentration words stepped over, a size glued to the house too. The stored brand's
    own name there, a part of it, a name that holds it and another listed spelling or script of it are no other maker;
    a name that holds no listed house and no maker word is none; a title with nothing but sizes behind "by" names
    none."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    rules = _spelled(rules)
    rules = dataclasses.replace(rules, houses=rules.houses | {("lumen8",)})
    met = ("copy", "maker", "title")
    cases = [(title, None, met) for title in (
        "Velvet Night Oil by Quorvelle", "Velvet Night by Quorvelle 100ml", "Velvet Night Oil By Quorvelle EDP 100 ml",
        "Velvet Night by Quorvelle Dusk Eau de Parfum for Women", "Velvet Night (by Quorvelle)",
        "Velvet Night 10ml by Perfume House Quorvelle", "Velvet by Maison Exemple Oil by Quorvelle",
        "Velvet Night by Maison Quorvelle", "Velvet Night by Quorvelle for Maison Exemple",
        "Velvet Night by Quorvelle100ml", "Velvet Night by Lumen8 100ml")]
    cases += [(title, None, NOT_MARKED) for title in (
        "Velvet Night by Lumen Dusk Eau de Parfum for Women", "Velvet Night 10ml by Perfume House Lumen",
        "Velvet Night by Maison Exemple100ml",
        "Velvet Night by Maison Exemple", "Velvet Night EDP by Maison Exemple 100ml", "Velvet Night by Exemple",
        "Velvet Night by Maison Exemple Paris", "Velvet Night by Mex 100ml", "Velvet Night by %s 100ml" % AR_MEX,
        "Velvet Night by MaisonExemple", "Velvet Night by 100ml", "Velvet Night by", "Velvet Baby Night 100ml")]
    assert _wrong(cm, rules, cases) == [], "r28: cases %s" % _wrong(cm, rules, cases)
    assert _v(cm, rules, "Velvet Night by Maison Exemple", brand=OWN) == met, "r28: a house under the own brand"
    assert _v(cm, rules, "Velvet Night by Exemple Copies", brand=OWN) == NOT_MARKED, "r28: the own brand"
    assert _v(cm, rules, "Velvet Night by Quorvelle", ["Clone"]) == met, "r28: the maker before the kinds"


def test_rdr_copy_r29_another_house_in_a_bracket(monkeypatch):
    """A round or square bracket of the title that names a house of the lists other than the stored brand is a copy of
    the family bracket. A bracket with the product's own house (in another listed spelling or script too), a size, an
    audience, a concentration or an ordinary word is none; a house outside a bracket is none; an address has none."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    rules = _spelled(rules)
    met = ("copy", "bracket", "title")
    cases = [(title, None, met) for title in (
        "Lumen Dusk (Quorvelle Velvet Night)", "Lumen Dusk [Quorvelle] 100ml", "Lumen (100ml) (Quorvelle Oud)",
        "Lumen Dusk \uff08Quorvelle Velvet\uff09", "Lumen Dusk &#40;Quorvelle&#41;", "Lumen Dusk (Quorvelle Velvet",
        "Lumen Dusk (Velvet [Night] Quorvelle)", "(Quorvelle) Lumen Dusk")]
    cases += [(title, None, NOT_MARKED) for title in (
        "Velvet Night (Maison Exemple) 100ml", "Velvet Night (Mex)", "Velvet Night (%s)" % AR_MEX,
        "Velvet Night (Maison Exemple Lumen)", "Velvet Night (100ml)", "Velvet Night (For Men)", "Velvet Night [EDP]",
        "Velvet Night (Oud)", "Velvet Night (Lumen) Quorvelle", "Quorvelle Velvet Night (100ml)")]
    cases.append(("Maison Exemple Lumen", "lumen-dusk-(quorvelle)", NOT_MARKED))
    assert _wrong(cm, rules, cases) == [], "r29: cases %s" % _wrong(cm, rules, cases)
    assert _v(cm, rules, "Lumen Dusk (Maison Exemple Velvet Night)", brand=OWN) == met, "r29: under the own brand"


#: a product that says it is no copy, and the copy that looks most like it: (title, address, the verdict's triple)
_ORIGINAL = "\u0623\u0635\u0644\u064a"
_NOT = "\u063a\u064a\u0631"
_IS_NOT = "\u0648\u0644\u064a\u0633"
_MADE = "\u0645\u0642\u0644\u062f"
_FAKED = "\u062a\u0642\u0644\u064a\u062f"
_HV = "Maison Exemple Velvet Night 100ml EDP "
DENIED = (
    (_HV + "%s %s %s" % (_ORIGINAL, _NOT, _MADE), None, "ar_imitation"),
    (_HV + "%s %s %s" % (_ORIGINAL, _IS_NOT, _FAKED), None, "ar_imitation"),
    (_HV + "- %s %s%s" % (_ORIGINAL, "\u0648", _NOT + " " + _MADE), None, "ar_imitation"),
    (_HV + "Original Not Clone", None, "clone"), (_HV + "(Original, not a clone)", None, "clone"),
    (_HV + "Original - Not An Imitation", None, "copy_words"), (_HV + "Non-Replica", None, "replica"),
    ("Maison Exemple Velvet Night, not a clone", None, "clone"),
    ("Maison Exemple Velvet Night (not a clone)", None, "clone"),
    ("Maison Exemple Velvet Night - Not A Replica", None, "replica"),
    ("Maison Exemple Velvet Night. Not a clone", None, "clone"),
    ("Maison Exemple Velvet Night 100 ml Not Clone", None, "clone"),
    ("Maison Exemple Velvet Night 100ml No Clone", None, "clone"),
    ("Maison Exemple Velvet Night Extrait Not A Clone", None, "clone"),
    (_HV + "Original No Imitation", None, "copy_words"), (_HV + "Genuine Without Imitation", None, "copy_words"),
    (_HV + "%s %s %s" % (_ORIGINAL, "\u0628\u062f\u0648\u0646", _FAKED), None, "ar_imitation"),
    (_HV + "%s %s %s" % (_ORIGINAL, "\u0644\u0627", _FAKED), None, "ar_imitation"),
    ("Maison Exemple Velvet Night", "velvet-night-100-ml-no-clone", "clone"),
    ("Maison Exemple Velvet Night", "velvet-night-original-not-fake", "copy_words"),
    ("Maison Exemple Velvet Night", "velvet-night-authentic-not-replica", "replica"),
    ("Maison Exemple Velvet Night", quote("velvet-%s-%s-%s" % (_ORIGINAL, _NOT, _MADE)), "ar_imitation"),
)
NOT_DENIED = (
    ("Velvet No 5 Clone 100ml", None, "clone"), ("Velvet No. 5 Clone", None, "clone"),
    ("Velvet N\u00b05 Clone", None, "clone"), ("Velvet No Clone 100ml", None, "clone"),
    ("%s %s %s Velvet" % (_NOT, _ORIGINAL, _FAKED), None, "ar_imitation"),
    ("%s %s %s Velvet" % (_MADE, _NOT, _ORIGINAL), None, "ar_imitation"),
    ("Not Original, Clone Of Quorvelle Oud", None, "clone"), ("Original? Not. Clone Of Quorvelle", None, "clone"),
    ("Not A Clone, Inspired By Quorvelle", None, "inspired"), ("Not A Clone, Dupe Of Quorvelle", None, "dupe"),
    ("Not Just A Clone Of Quorvelle", None, "clone"), ("Velvet Night Not Matching Quorvelle", None, "matching"),
    ("Velvet Night Original Not 100Clone", None, "clone"), ("Velvet 100ml No 5 Clone", None, "clone"),
    ("Original Not A Dupe Clone", None, "clone"),
    ("Velvet Night Not Inspired By Quorvelle", None, "inspired"), ("Velvet Knot Clone", None, "clone"),
    ("Maison Exemple Velvet", "velvet-no-5-clone", "clone"),
    ("Maison Exemple Velvet", "not-original-clone-of-quorvelle", "clone"),
    ("Maison Exemple Velvet", "velvet-not-a-clone-inspired-by-quorvelle", "inspired"),
)


def test_rdr_copy_r30_a_product_that_says_it_is_no_copy(monkeypatch):
    """A denial word right before a mark that states a copy outright (one English article may stand between, no mark of
    a sentence) makes that mark an ordinary use, in the title and in the address, where the denial itself stands behind
    a word that says original, a size, a concentration word or a mark that ends a sentence: an original that says it is
    no imitation is stopped, and stored at apply. Every other mark of the product still counts; a number label, a
    denial of the word original, a denial one word further away and one before a glued mark deny nothing."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    for table, outcome in ((DENIED, "stopped"), (NOT_DENIED, "copy")):
        cases = [(title, address, (outcome, fam, "address" if address else "title")) for title, address, fam in table]
        bad = _wrong(cm, rules, cases)
        assert bad == [], "r30: cases that are not %s: %s" % (outcome, bad)
    assert _v(cm, rules, DENIED[0][0], ["Clone"]) == ("noted", "clone", "kind"), "r30: a mark in a kind"


#: type as an attribute label, and the copies that look most like it: (title, address)
LABELS = (("Maison Exemple Velvet Night 100ml - Type: Parfum", None),
          ("Maison Exemple Velvet Night Type: Extrait de Parfum 50ml", None),
          ("Maison Exemple Velvet Night 100ml Type : Cologne", None), ("Velvet Night 100ml Type: Parfum", None),
          ("Maison Exemple Velvet Night EDP Fragrance Type: Woody", None),
          ("Maison Exemple Velvet Night 100ml - Type: Parfum", "maison-exemple-velvet-night-100ml-type-parfum"),
          ("Maison Exemple Velvet Night Fragrance Type: Parfum", "velvet-night-fragrance-type-parfum"),
          ("Maison Exemple Velvet Type: EDP", None), ("Maison Exemple Velvet Type: Eau De Parfum", None))
NO_LABELS = (("Maison Exemple Type Parfum 100ml", None), ("Maison Exemple Velvet Night Type Parfum Oil 10ml", None),
             ("Maison Exemple Velvet Night Type Parfum 100ml", None), ("Maison Exemple Type: Parfum 100ml", None),
             ("Maison Exemple Velvet Night Type: Parfum Oil 10ml", None),
             ("Maison Exemple Perfume Type 50ml", None), ("Maison Exemple Perfume Type: Velvet Night", None),
             ("Maison Exemple Fragrance Type: Woody", None), ("Maison Exemple Velvet Type: Woody", None),
             ("Maison Exemple Velvet Night Type: Velvet", None), ("Type: Parfum 100ml", None),
             ("Quorvelle Velvet Night Type: Parfum 100ml", None),
             ("Maison Exemple Velvet Night Type: Parfum, Type Lumen", None),
             ("Maison Exemple Lumen 100ml", "maison-exemple-velvet-night-type-parfum"),
             ("Maison Exemple Velvet 100ml - Type: Parfum", "maison-exemple-type-parfum"),
             ("Maison Exemple Velvet 100ml - Type: Parfum", "quorvelle-velvet-100ml-type-parfum"))


def test_rdr_copy_r31_type_as_an_attribute_label(monkeypatch):
    """Type with a colon behind it in the title's own text is a label, no "<house> type": before Parfum, Extrait or
    Cologne, or as fragrance type before a scent word, where a name stands between the house and the label, and in an
    address that repeats the title's label. Without the colon, right behind the house, beside an oil word or beside
    another house it is met."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES + (("maison", "exemple"),))
    bad = _wrong(cm, rules, [(title, address, NOT_MARKED) for title, address in LABELS])
    assert bad == [], "r31: labels that are met: %s" % bad
    got = [_v(cm, rules, title, None, address)[:2] for title, address in NO_LABELS]
    bad = [n for n, pair in enumerate(got) if pair != ("copy", "brand_type")]
    assert bad == [], "r31: copies that are not met: %s" % bad


def test_rdr_copy_r32_the_own_house_in_another_spelling(monkeypatch):
    """For the bare inspiration and impression the stored brand's house in another listed spelling, in the other
    script, in one word or with the word and between its words is no other house; a true second house in the same
    title is, and so are two houses that share one word."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES + (("velvet", "lumen"), ("maison", "quorvelle")))
    rules = _spelled(rules)
    own = ((HOUSE, "Mex Velvet Inspiration"), (HOUSE, "%s Velvet Impression" % AR_MEX),
           (MEX, "Maison Exemple Inspiration"),
           (HOUSE, "Mex Velvet Inspiration %s" % AR_MEX), ("Velvet and Lumen", "Velvet & Lumen Dusk Impression"),
           ("VelvetLumen", "Velvet Lumen Impression"), ("Mex Parfums", "Maison Exemple Dusk Inspiration"))
    bad = [n for n, (brand, title) in enumerate(own) if _v(cm, rules, title, brand=brand) != NOT_MARKED]
    assert bad == [], "r32: own spellings that are another house: %s" % bad
    other = ((HOUSE, "Mex Velvet Inspiration Quorvelle", "inspiration"), (OWN, "Mex Velvet Inspiration", "inspiration"),
             (HOUSE, "%s Quorvelle Velvet Impression" % AR_MEX, "impression"),
             (HOUSE, "Maison Quorvelle Dusk Inspiration", "inspiration"),
             ("Velvet and Quorvelle", "Velvet & Lumen Dusk Impression", "impression"))
    bad = [n for n, (brand, title, fam) in enumerate(other)
           if _v(cm, rules, title, brand=brand) != ("copy", fam, "title")]
    assert bad == [], "r32: another house that is not met: %s" % bad


def test_rdr_copy_r33_a_genuine_line_with_a_sign(monkeypatch):
    """With an invented entry: a trade mark, service mark or registered sign or a space entity behind the house or the
    line's word leaves the genuine line genuine; the same signs in a title whose word stands elsewhere, or under
    another mark, leave it a copy. The stored brand with a sign is the own-brand setting's brand without it."""
    cm, rules = _rules(monkeypatch)
    test = dataclasses.replace(rules, genuine=(("replica", (("exemple",),)),))
    for n, sign in enumerate(("\u2122", "\u2120", "\u00ae", "&trade;", "&nbsp;")):
        for title, want in (("Maison Exemple%s Replica Velvet 100ml EDT", "genuine"),
                            ("Replica%s Velvet 100ml", "genuine"), ("Exemple%s Replica Velvet 100ml", "genuine"),
                            ("Velvet Night%s Replica 100ml", "copy"), ("Quorvelle%s Replica Velvet", "copy"),
                            ("Velvet%s Night by Maison Exemple Replica", "copy")):
            got = _v(cm, test, title % sign)
            assert got == (want, "replica", "title"), "r33: sign %d in a title that is %s gives %s" % (n, want, got[0])
        got = _v(cm, test, "Maison Exemple%s Replica Velvet Matching" % sign)
        assert got == ("copy", "matching", "title"), "r33: sign %d beside another mark" % n
        got = [_v(cm, test, "Lumen 100ml", brand=brand + sign, own=(OWN,))[0] for brand in (OWN, HOUSE)]
        assert got == [None, "copy"], "r33: the own brand and another brand with sign %d give %s" % (n, got)


def test_rdr_copy_r34_the_listed_spellings_of_one_house(monkeypatch):
    """With the committed lists: at least eight listed Arabic houses are, for the bare inspiration, no other house
    under exactly one listed Latin house, and another house under every other one. In a bracket and behind "by" such a
    name, and each listed house of one alias group of the price service, is no other house under the one brand and is
    one under the shop's own."""
    cm, rules = _rules(monkeypatch)
    arabic = {h for h in rules.houses if not all(t.isascii() for t in h)}
    pairs = []
    for house in sorted(arabic):
        title = " ".join(house) + " Velvet Inspiration"
        brands = [h for h in sorted(rules.houses - arabic) if _v(cm, rules, title, brand=" ".join(h)) == NOT_MARKED]
        assert len(brands) <= 1, "r34: an Arabic house is no other house under %d Latin ones" % len(brands)
        pairs += [(house, h) for h in brands]
    assert len(pairs) >= 8, "r34: %d Arabic houses are joined to a Latin one" % len(pairs)
    joined = len(pairs)
    for words in _need(rules, "same_house"):
        inside = sorted(h for h in rules.houses - arabic if words.issuperset(h))
        pairs += [(one, two) for one in inside for two in inside if one != two]
    assert len(pairs) > joined, "r34: no alias group joins two houses"
    for one, two in pairs + [(two, one) for one, two in pairs]:
        for title, fam in (("Velvet Night (%s)" % " ".join(one), "bracket"),
                           ("Velvet Night by %s" % " ".join(one), "maker")):
            assert _v(cm, rules, title, brand=" ".join(two)) == NOT_MARKED, "r34: one house is another (%s)" % fam
            assert _v(cm, rules, title, brand=OWN) == ("copy", fam, "title"), "r34: %s not met" % fam


class _Reads(dict):
    """A product that counts the reads of its fields."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.seen = {}

    def get(self, key, default=None):
        self.seen[key] = self.seen.get(key, 0) + 1
        return super().get(key, default)


def test_rdr_copy_r35_off_reads_no_more_of_a_product(monkeypatch):
    """With the switch off the two mappers read the fields of a product that base reads, each as often as base does;
    with the switch dry the tags of a WooCommerce product are read too."""
    d09 = _d09()
    common, fw = _mods()
    _rp()._belt(monkeypatch)
    shop = _shop_c(d09, 95, "Maison Exemple Lumen EDP 100ml", "lumen-edp", "", [])
    woo = _woo_c(d09, 9, "Maison Exemple Sable EDP 75ml", [], [], "sable-edp")
    seen = {}
    for key, product in (("shop", _Reads(shop)), ("woo", _Reads(woo))):
        walk = fw.HostWalk({"host": SHOP_C if key == "shop" else WOO_C}, {})
        if key == "shop":
            fw.map_shopify(walk, "https://" + SHOP_C, product, "BHD", d09.NOW)
        else:
            fw.map_woo(walk, product, "BHD", d09.NOW)
        assert walk.kept == 1, "r35: the %s product is not kept" % key
        seen[key] = product.seen
    assert seen["shop"] == {"title": 2, "tags": 1, "product_type": 2, "variants": 1, "vendor": 2, "handle": 2}, (
        "r35: the reads of a Shopify product: %s" % sorted(seen["shop"].items()))
    assert seen["woo"] == {"name": 2, "categories": 1, "prices": 2, "brands": 1, "sku": 1, "permalink": 1,
                           "is_in_stock": 1}, "r35: the reads of a Woo product: %s" % sorted(seen["woo"].items())


def test_rdr_copy_r36_guards_first_and_the_places_of_a_run(monkeypatch, tmp_path, caplog):
    """An address that does not split is read whole. At apply a marked product that has no brand, or whose title the
    counterfeit guard holds, is counted there and never as copy. A page that is redirected is read with the address it
    ends at. The total line stands before the term lines."""
    cm, rules = _rules(monkeypatch)
    assert _v(cm, rules, "Maison Exemple Lumen", None, "https://[velvet/velvet-dupe") == ("copy", "dupe", "address"), (
        "r36: an address that does not split")
    rp, d09 = _rp(), _d09()
    shop = [_shop_c(d09, 96, "Velvet Night Matching EDP 100ml", "velvet-1", "", [], vendor=" "),
            _shop_c(d09, 97, "Velvet Night Fake Matching EDP 100ml", "velvet-2", "", [])]
    run = _walk(monkeypatch, tmp_path, caplog, rp._join(rp._shop_host(d09, SHOP_C, shop, 1)), copy=APPLY,
                name="r36_guards.json")
    counts = run.report["hosts"][0]["counts"]
    got = tuple(counts.get(k, 0) for k in ("no_brand", "counterfeit", "copy"))
    assert got == (1, 1, 0) and run.report["hosts"][0]["kept"] == 0, "r36: no_brand, counterfeit, copy are %s" % (got,)
    merchants, routes = rp._salla_host(d09, ("Maison Exemple Sahar EDP 100ml",) * 3, 1)
    first, moved = rp.salla_urls()[0], "https://%s/mv-moved-dupe/p3001" % rp.SALLA_A
    routes = dict(routes, **{moved: routes[first], first: (301, {"location": moved}, "")})
    run = _walk(monkeypatch, tmp_path, caplog, (merchants, routes), copy=DRY, name="r36_moved.json")
    assert (INFO, _copy_line(rp.SALLA_A, copy=1, address=1)) in _unit(run), "r36: the address a page ends at"
    woo = _woo_c(d09, 9, "Lumen Sable EDP 75ml", [], [], "sable-edp")
    woo["brands"] = []
    woo["attributes"] = [{"id": 1, "name": "Brand", "taxonomy": "pa_brand", "has_variations": False,
                          "terms": [{"id": 1, "name": "Velvetine", "slug": "velvetine"}]}]
    run = rp._walk(monkeypatch, tmp_path, caplog, rp._join(rp._woo_host(d09, WOO_C, [woo], 1)), name="r36_terms.json",
                   extra=((COPY_FLAG, DRY), (OWN_SETTING, None), ("ENABLE_FEED_WALKER_WOO_BRAND_ATTR", DRY),
                          ("ENABLE_FEED_WALKER_BRAND_SPELLINGS", DRY)))
    words = [m.split(" ")[1] for _n, _l, m in run.records]
    assert words.count("wb2_term") == 1, "r36: %d term lines" % words.count("wb2_term")
    assert words.index("copy_total") < words.index("wb2_term"), "r36: the total line behind the term lines"


def test_rdr_copy_r37_an_entity_of_no_width_parts_two_words(monkeypatch):
    """An HTML entity of a sign without a width (a zero-width space or joiner, a soft hyphen, a byte-order mark, a
    variation selector), written as a name, as a number or twice over, stands for a space: the mark behind it or before
    it is met in the title, in the brand field and in an option text. The bare sign inside a word is still dropped."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    signs = ("&#8203;", "&zwnj;", "&ZeroWidthSpace;", "&shy;", "&#173;", "&zwj;", "&#x200B;", "&#65279;", "&amp;#8203;",
             "&#847;", "&#65039;", "&#12644;")
    for n, sign in enumerate(signs):
        for text, fam in (("Velvet Night%sInspired By EDP", "inspired"), ("Velvet Night Dupe%sLumen EDP", "dupe"),
                          ("Velvet Night%s\u0628\u062f\u064a\u0644 EDP", "ar_substitute")):
            assert _v(cm, rules, text % sign) == ("copy", fam, "title"), "r37: sign %d beside %s in a title" % (n, fam)
        got = _v(cm, rules, "Velvet EDP", brand="Maison Exemple%sDupe" % sign)
        assert got == ("copy", "dupe", "brand"), "r37: sign %d in a brand" % n
        got = _with_options(cm, rules, "Velvet EDP", ["100ml%sClone" % sign])
        assert got == ("copy", "clone", "option"), "r37: sign %d in an option" % n
    assert _v(cm, rules, "Velvet Cl\u200bone 100ml") == ("copy", "clone", "title"), "r37: the bare sign in a word"


#: a denial word that ends a line's own name, or that stands behind any other word: (title, address, the family)
LINE_NAMES = (
    ("Maison Exemple Forget Me Not Clone", None, "clone"), ("Maison Exemple Forget Me Not Dupe EDP", None, "dupe"),
    ("Maison Exemple Why Not Dupe", None, "dupe"), ("Maison Exemple Sine Qua Non Dupe 100ml", None, "dupe"),
    ("Maison Exemple Forget-Me-Not Dupe", None, "dupe"), ("Maison Exemple Forget_Me_Not Dupe", None, "dupe"),
    ("Maison Exemple Forget\u2011Me\u2011Not Dupe", None, "dupe"), ("Maison Exemple Forget.Me.Not Dupe", None, "dupe"),
    ("Maison Exemple Why/Not Dupe", None, "dupe"), ("Maison Exemple Forget (Me) Not Dupe", None, "dupe"),
    ("Maison Exemple Dr. No Clone", None, "clone"), ("Maison Exemple Never Without Clone", None, "clone"),
    ("Maison Exemple 100ml Why Not Dupe", None, "dupe"), ("Maison Exemple 100 ml Why Not Dupe", None, "dupe"),
    ("Maison Exemple %s %s %s EDP" % ("\u0634\u064a\u0621", _NOT, _FAKED), None, "ar_imitation"),
    ("Maison Exemple Lumen", "maison-exemple-forget-me-not-dupe", "dupe"),
    ("Maison Exemple Lumen", "maison-exemple-why-not-clone-100ml", "clone"),
    ("Maison Exemple Lumen", "maison-exemple-sine-qua-non-dupe", "dupe"),
    ("Maison Exemple Lumen", "maison-exemple-dr-no-clone", "clone"),
    ("Maison Exemple Lumen", quote("maison-exemple-%s-%s-%s" % ("\u0634\u064a\u0621", _NOT, _FAKED)), "ar_imitation"),
    ("Maison Exemple Velvet Night not a clone", None, "clone"), ("Not A Clone Velvet Night", None, "clone"),
    ("(Not A Clone) Velvet Night", None, "clone"),
    ("Velvet Night Not Original Not Clone", None, "clone"), ("Velvet Night, Not An Original, Not Clone", None, "clone"),
    ("%s %s %s %s Velvet" % (_NOT, _ORIGINAL, _NOT, _FAKED), None, "ar_imitation"),
)


def test_rdr_copy_r38_a_line_named_with_a_denial_word(monkeypatch):
    """A denial word right behind the line's own name, behind any word that is no size, no concentration word and does
    not say original, at the place's start or behind an original that is itself denied denies nothing: the mark behind
    it is a copy, in the title, in the address and in an option text."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    cases = [(title, address, ("copy", fam, "address" if address else "title")) for title, address, fam in LINE_NAMES]
    assert _wrong(cm, rules, cases) == [], "r38: cases %s" % _wrong(cm, rules, cases)
    got = _with_options(cm, rules, "Maison Exemple EDP", ["100ml", "Forget Me Not Dupe"])
    assert got == ("copy", "dupe", "option"), "r38: an option text"


#: a title with the label, and an oil, a roll-on or a mist named on the product: (title, address, brand, options)
_LABEL = "Maison Exemple Velvet Night Type: Parfum"
OILS = (
    (_LABEL + " 10ml", "maison-exemple-velvet-night-type-parfum-oil-10ml", HOUSE, None),
    (_LABEL + " 10ml", "maison-exemple-velvet-night-type-parfum-roll-on-10ml", HOUSE, None),
    (_LABEL + " 10ml", quote("maison-exemple-velvet-night-\u0632\u064a\u062a"), HOUSE, None),
    (_LABEL + " \u0632\u064a\u062a 12ml", None, HOUSE, None), (_LABEL + " \u062f\u0647\u0646 12ml", None, HOUSE, None),
    (_LABEL + " \u0628\u0632\u064a\u062a 12ml", None, HOUSE, None),
    (_LABEL + " \u0631\u0648\u0644 \u0627\u0648\u0646 10ml", None, HOUSE, None),
    (_LABEL + " \u0645\u064a\u0633\u062a", None, HOUSE, None),
    (_LABEL + " Roll On 10ml", None, HOUSE, None), (_LABEL + " Roll-On", None, HOUSE, None),
    (_LABEL + " Rollerball", None, HOUSE, None), (_LABEL + " Body Mist", None, HOUSE, None),
    (_LABEL + " Oil10ml", None, HOUSE, None), (_LABEL, None, HOUSE, ["100ml", "Oil 10ml"]),
    (_LABEL, None, HOUSE, ["\u0632\u064a\u062a / 10ml"]), (_LABEL, None, "Maison Exemple Oils", None),
)


def test_rdr_copy_r39_a_label_beside_an_oil(monkeypatch):
    """Type with a colon is no label where an oil word, a roll-on, a rollerball or a mist, in English or in Arabic, also
    glued to a size or a particle, stands in the title, the address, an option text or the brand field; without one the
    same title, address and options are not met."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES + (("maison", "exemple"),))
    bad = []
    for n, (title, address, brand, options) in enumerate(OILS):
        if _with_options(cm, rules, title, options, address, brand) != TYPE_TITLE:
            bad.append(n)
    assert bad == [], "r39: cases %s" % bad
    got = _with_options(cm, rules, _LABEL + " 100ml", ["100ml", "50ml / Tester"],
                        "maison-exemple-velvet-night-type-parfum-100ml")
    assert got == NOT_MARKED, "r39: the plain label gives %s" % got[0]


#: the kind texts (a product type, a tag, a category) of a product that is an oil, a roll-on or a mist
OIL_KINDS = (["Perfume Oil"], ["Perfume", "Oils"], ["Men", "Roll-On"], ["Rollerball"], ["Body Mist"], ["Oil10ml"],
             ["Attar"],
             ["\u0632\u064a\u062a \u0639\u0637\u0631\u064a"],
             ["\u0639\u0637\u0648\u0631", "\u062f\u0647\u0646 \u0627\u0644\u0639\u0648\u062f"],
             ["\u0631\u0648\u0644 \u0627\u0648\u0646"], ["\u0645\u064a\u0633\u062a"], [None, "Oil"])


def test_rdr_copy_r40_a_label_beside_an_oil_in_a_kind(monkeypatch, tmp_path, caplog):
    """Type with a colon is no label where a kind text (the product type, a tag, a category) names an oil, a roll-on, a
    rollerball or a mist, in English or in Arabic; other kinds and kinds that are no text leave the label one. At apply
    a Shopify product with the word in its type or in a tag, and a WooCommerce product with it in a category or in a
    tag, are not stored; the same products without it are."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES + (("maison", "exemple"),))
    bad = [n for n, kinds in enumerate(OIL_KINDS) if _v(cm, rules, _LABEL + " 10ml", kinds) != TYPE_TITLE]
    assert bad == [], "r40: cases %s" % bad
    for kinds in (["Perfume", "Men"], [], None, [None, 7], ["Boiled", "Foil"]):
        assert _v(cm, rules, _LABEL + " 100ml", kinds) == NOT_MARKED, "r40: kinds of no oil"
    d09, rp = _d09(), _rp()
    lines = ["Maison Exemple %s Type: Parfum 100ml" % n for n in ("Lumen", "Dusk", "Ember", "Cove", "Sand", "Iris")]
    shop = [_shop_c(d09, 110, lines[0], "lumen", "Roll-On", []),
            _shop_c(d09, 111, lines[1], "dusk", "", ["Men", "Roll-On"]),
            _shop_c(d09, 112, lines[2], "ember", "Perfume", ["Men"])]
    woo = [_woo_c(d09, 31, lines[3], ["Roll-On"], [], "cove"),
           _woo_c(d09, 32, lines[4], [], [{"name": "Roll-On"}], "sand"),
           _woo_c(d09, 33, lines[5], ["Perfume"], [], "iris")]
    world = rp._join(rp._shop_host(d09, SHOP_C, shop, 1), rp._woo_host(d09, WOO_C, woo, 2))
    run = _walk(monkeypatch, tmp_path, caplog, world, copy=APPLY, name="r40.json")
    names = {p["name"] for p in run.rows()[0]}
    assert run.rc == 0 and names == {lines[2], lines[5]}, "r40: %d stored products, want 2" % len(names)
    for host in (SHOP_C, WOO_C):
        assert (INFO, _copy_line(host, copy=2, brand_type=2)) in _unit(run), "r40: the copy line of %s" % host


#: genuine lines whose own name holds "by" and more words (all invented)
BY_LINES = ("Velvet by Night", "Touched by the Quiet Sea", "Kissed by Ember", "Day by Day", "Stand by Your Moon",
            "Led by a Slow Blue Lantern", "Woven by Oud and Rose")


def test_rdr_copy_r41_a_line_whose_own_name_holds_by(monkeypatch):
    """A genuine perfume whose own name holds "by" and more words is no copy by the family maker, under its right
    house and under another house in the brand field: the words behind "by" hold no listed house (an ordinary word is
    none) and no word that says a maker of perfumes. A perfumer's name behind "by" is no maker of copies either."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    rules = _spelled(rules)
    names = BY_LINES + ("Velvet Night by Jean Velour",)
    cases = [(form % name, None, NOT_MARKED) for name in names for form in (
        "Maison Exemple %s EDP 100ml", "%s 100ml", "%s Eau de Parfum for Women", "Maison Exemple %s")]
    for brand in (HOUSE, "Quorvelle", "Lumen House"):
        assert _wrong(cm, rules, cases, brand) == [], "r41: under %s cases %s" % (
            brand, _wrong(cm, rules, cases, brand))
    assert _v(cm, rules, "Velvet by Night Dupe") == ("copy", "dupe", "title"), "r41: another family still acts"
    assert _v(cm, rules, "Velvet (Quorvelle) by Night") == ("copy", "bracket", "title"), "r41: a bracket still acts"


def test_rdr_copy_r42_a_maker_named_with_a_maker_word(monkeypatch):
    """An oil "by" a maker that no list holds is a copy of the family maker when the maker's name holds a word that
    says a maker of perfumes: each word of the list, also with a size glued to it or behind a sign. The stored brand's
    own name with such a word is no other maker; such a word before "by" or behind a size names none."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    rules = _spelled(rules)
    met = ("copy", "maker", "title")
    each = [("Velvet Night Oil by Lumen %s" % word, None, met) for word in (
        "Perfumes", "Parfums", "Fragrances", "Perfumery", "Parfumerie", "Attars")]
    assert _wrong(cm, rules, each) == [], "r42: words %s" % _wrong(cm, rules, each)
    cases = [(title, None, met) for title in (
        "Velvet Night Oil by Lumen Perfumes 10ml", "Velvet Night Oil by Lumen Perfumes10ml",
        "Velvet Night Oil (by Lumen Perfumes)", "Velvet Night Oil by Lumen-Perfumes 10ml",
        "Velvet Night Oil By: Lumen Perfumes(10ml)", "Velvet Night Oil by Lumen &amp; Dusk Fragrances",
        "Velvet Night Oil by Lumen Parfums\u2122 10ml", "Velvet Night Oil by 10ml Lumen Perfumery",
        "Velvet by Night Oil by Lumen Attars")]
    cases += [(title, None, NOT_MARKED) for title in (
        "Velvet Night by Maison Exemple Perfumes", "Velvet Night by Mex Parfums 100ml", "Perfumes Velvet by Night",
        "Velvet by Night 100ml Perfumes", "Velvet Night Oil by Lumen")]
    assert _wrong(cm, rules, cases) == [], "r42: cases %s" % _wrong(cm, rules, cases)
    assert _v(cm, rules, "Velvet Night by Lumen Perfumes", brand="Lumen") == NOT_MARKED, "r42: its own maker"


def test_rdr_copy_r43_the_own_house_with_another_maker_word(monkeypatch):
    """The stored brand's own name behind "by" with another maker word (or with one where the brand has none) is the
    same house: the maker words are left out of both names, one with a size glued to it too, and what is left must be
    the same name, written in one word or in several, or two listed spellings of one house. A name that only holds the
    other, another name beside a maker word, a word of a listed spelling alone, and a name or a brand of maker words
    alone are not the same house. With the committed lists: every two listed spellings of one house are one."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    for words in _need(rules, "same_house"):
        inside = sorted(h for h in rules.houses if words.issuperset(h))
        for one, two in ((one, two) for one in inside for two in inside):
            assert _v(cm, rules, "Velvet Night by %s Parfums" % " ".join(one), brand="%s Perfumes" % " ".join(two)) == (
                NOT_MARKED), "r43: two listed spellings of one house"
    rules = _spelled(rules)
    rules = dataclasses.replace(rules, houses=rules.houses | {("dvl",)},
                                same_house=rules.same_house + (frozenset({"dusk", "velour", "dvl"}),))
    met = ("copy", "maker", "title")
    for title, brand, want in (
            ("Velvet Night by Lumen Parfums", "Lumen Perfumes", NOT_MARKED),
            ("Velvet Night by Lumen Perfumes", "Lumen Parfums", NOT_MARKED),
            ("Velvet Night by Lumen Perfumes10ml", "Lumen Parfums", NOT_MARKED),
            ("Velvet Night by MaisonLumen Parfums", "Maison Lumen Perfumes", NOT_MARKED),
            ("Velvet Night by Orlen Parfums", "Lumen Perfumes", met),
            ("Velvet Night by Orlen Perfumes", "Lumen Perfumes", met),
            ("Velvet Night by Lumen Fragrances", "Lumen House", met),
            ("Velvet Night by House Perfumes", "Lumen House", met),
            ("Velvet Night by The Lumen Parfums", "Lumen Perfumes", met),
            ("Velvet Night by The Parfums", "The Perfumes", NOT_MARKED),
            ("Velvet Night by The Lumen Parfums", "The Perfumes", met),
            ("Velvet Night by Quorvelle Parfums", "Quorvelle Perfumes", NOT_MARKED),
            ("Velvet Night by Quorvelle Parfums", "Lumen Perfumes", met),
            ("Velvet Night by Mex Parfums 100ml", "Maison Exemple Perfumes", NOT_MARKED),
            ("Velvet Night by %s Parfums" % AR_MEX, "Maison Exemple Perfumes", NOT_MARKED),
            ("Velvet Night by Maison Parfums", "Mex Perfumes", met),
            ("Velvet Night by Dusk Velour Parfums", "DVL Perfumes", NOT_MARKED),
            ("Velvet Night by DVL Parfums", "Dusk Velour Perfumes", NOT_MARKED),
            ("Velvet Night by Dusk Parfums", "DVL Perfumes", met),
            ("Velvet Night by Dusk Velour Orlen Parfums", "DVL Perfumes", met),
            ("Velvet Night by Perfumes", "Lumen Perfumes", NOT_MARKED),
            ("Velvet Night by Parfums", "Lumen Perfumes", met),
            ("Velvet Night by Lumen Parfums", "Perfumes", met)):
        assert _v(cm, rules, title, brand=brand) == want, "r43: %s under %s" % (title, brand)
