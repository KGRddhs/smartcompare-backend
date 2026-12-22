"""RDR-COPY rows: the nightly reader does not store a product that its shop marks as a copy of another brand's perfume
under that brand (off by default).

The words live in one module, scripts/copy_marks.py: families of marks matched as whole normalised words in the
title, each kind (type, tags, categories) and the last part of the address, a stop list for ordinary uses, genuine
lines named with such a word, and "<house> type". A mark in the title or the address, or "<house> type", gives the
outcome copy; a mark that stands only in a kind gives the outcome noted (counted and sampled, never dropped); a host
of the operator's own-brand setting is read for its own-brand products only. The switch is off unless set; dry
counts and samples; apply drops a copy before any row.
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
#: the word families of version 1 in order: (family, ((form, places, needs an object), ...)); "<house> type" is the
#: eighteenth family, brand_type, and has no form of its own
FAMILIES = (
    ("inspired", (("inspired", ALL, False),)),
    ("inspiration", (("inspiration of", ALL, False), ("inspiration from", ALL, False), ("our inspiration", ALL, False),
                     ("inspiration", ALL, False))),
    ("impression", (("impression of", ALL, False), ("our impression", ALL, False), ("impression", ALL, False))),
    ("matching", (("matching", ALL, False),)),
    ("dupe", (("dupe", ALL, False), ("dupes", ALL, False))),
    ("clone", (("clone", ALL, False), ("clones", ALL, False))),
    ("replica", (("replica", ALL, False),)),
    ("copy_words", (("imitation", ALL, False), ("imitations", ALL, False), ("copy", TK, False),
                    ("copycat", ALL, False), ("knockoff", ALL, False), ("knock off", ALL, False),
                    ("lookalike", ALL, False), ("look alike", ALL, False), ("fake", ALL, False),
                    ("homage", ALL, False))),
    ("alternative", (("alternative to", ALL, True), ("alternative", KA, False), ("alternatives", KA, False))),
    ("version_of", (("version of", ALL, True), ("our version", ALL, False))),
    ("ar_inspired", (("\u0645\u0633\u062a\u0648\u062d\u0649", ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627\u0629", ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627", ALL, False))),
    ("ar_substitute", (("\u0628\u062f\u064a\u0644", ALL, False), ("\u0628\u062f\u064a\u0644\u0629", ALL, False),
                       ("\u0643\u0628\u062f\u064a\u0644", ALL, False), ("\u0628\u062f\u0627\u0626\u0644", ALL, False))),
    ("ar_lookalike", (("\u0634\u0628\u064a\u0647", ALL, False), ("\u0634\u0628\u064a\u0647\u0629", ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647", ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647\u0629", ALL, False))),
    ("ar_imitation", (("\u062a\u0642\u0644\u064a\u062f", ALL, False), ("\u0645\u0642\u0644\u062f", ALL, False))),
    ("ar_copy", (("\u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644", ALL, False),
                 ("\u0646\u0633\u062e\u0629 \u0645\u0646", ALL, True), ("\u0643\u0648\u0628\u064a", ALL, False))),
    ("ar_replica", (("\u0631\u064a\u0628\u0644\u064a\u0643\u0627", ALL, False),)),
    ("ar_matching", (("\u0645\u0637\u0627\u0628\u0642", ALL, False), ("\u0645\u0637\u0627\u0628\u0642\u0629", ALL, False))),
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
#: the size units: a number with one of them glued to it, or with one of two characters or more as its next word, is a
#: size
UNITS = ("ml", "cl", "l", "ltr", "g", "gm", "gr", "kg", "mg", "oz", "fl", "\u0645\u0644", "\u0645\u0644\u064a",
         "\u062c\u0645", "\u063a", "\u063a\u0631\u0627\u0645", "\u0644\u062a\u0631")
LOG_KEYS = ("copy", "title", "kind", "address", "brand_type", "listed", "noted", "stopped", "genuine", "error")
SAMPLE_CAPS = {"copy": 12, "noted": 4, "held": 4}
LIST_FMT = "%s copy_list mode=%s hosts=%d version=%d"
LIST_SKIPPED_FMT = "%s copy_list_skipped (%s)"
HOST_FMT = ("%s copy host=%s perf=%s copy=%d title=%d kind=%d address=%d brand_type=%d listed=%d noted=%d stopped=%d "
            "genuine=%d error=%d")
SAMPLE_FMT = "%s copy_sample host=%s outcome=%s place=%s word=%s brand=%s title=%s seen=%s"
SKIPPED_FMT = "%s copy_skipped host=%s (%s)"
TOTAL_FMT = ("%s copy_total mode=%s hosts=%d copy=%d title=%d kind=%d address=%d brand_type=%d listed=%d noted=%d "
             "stopped=%d genuine=%d error=%d")
LINES_SKIPPED_FMT = "%s copy_lines_skipped (%s)"
UNIT_CALLS = ((" copy_list mode=", "info", LIST_FMT), (" copy_list_skipped ", "warning", LIST_SKIPPED_FMT),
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
    out = [(INFO, LIST_FMT % (PREFIX, mode, 0, 1)),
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
    out.append((INFO, TOTAL_FMT % (PREFIX, mode, 4, 7, 4, 3, 2, 1, 0, 3, 1, 0, 0)))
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
    assert cm.COPY_MARKS_VERSION == 1, "r01: COPY_MARKS_VERSION"
    assert cm.MARK_FAMILIES == FAMILIES, "r01: MARK_FAMILIES"
    for name, want in (("MATCHING_STOP_ITEMS", MATCHING_STOP), ("MATCHING_PERFUME_ITEMS", MATCHING_PERFUME),
                       ("VERSION_STOP_BEFORE", VERSION_STOP), ("ALT_STOP_NEXT", ALT_STOP),
                       ("TYPE_STOP_BEFORE", TYPE_BEFORE), ("TYPE_STOP_NEXT", TYPE_NEXT),
                       ("ORDINARY_HOUSE_WORDS", ORDINARY)):
        assert tuple(getattr(cm, name)) == want, "r01: %s" % name
    assert tuple(cm.SIZE_UNITS) == UNITS, "r01: SIZE_UNITS"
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
    ("inspiration", "our inspiration"): "Our Inspiration Velvet Night",
    ("inspiration", "inspiration"): "Quorvelle Velvet Inspiration",
    ("impression", "impression of"): "Impression Of Velvet Night",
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
    ("copy_words", "knockoff"): "Velvet Knockoff",
    ("copy_words", "knock off"): "Velvet Knock Off 50ml",
    ("copy_words", "lookalike"): "Velvet Lookalike",
    ("copy_words", "look alike"): "Velvet Look Alike",
    ("copy_words", "fake"): "Velvet Fake 50ml",
    ("copy_words", "homage"): "Velvet Homage 50ml",
    ("alternative", "alternative to"): "Alternative To Velvet Night 50ml",
    ("version_of", "version of"): "Velvet Version Of Quorvelle Oud",
    ("version_of", "our version"): "Our Version Velvet Night",
    ("ar_inspired", "\u0645\u0633\u062a\u0648\u062d\u0649"): "\u0645\u0633\u062a\u0648\u062d\u0649 \u0645\u0646 Quorvelle",
    ("ar_inspired", "\u0645\u0633\u062a\u0648\u062d\u0627\u0629"):
        "\u0645\u0633\u062a\u0648\u062d\u0627\u0629 \u0645\u0646 Quorvelle",
    ("ar_inspired", "\u0645\u0633\u062a\u0648\u062d\u0627"): "\u0645\u0633\u062a\u0648\u062d\u0627 \u0645\u0646 Quorvelle",
    ("ar_substitute", "\u0628\u062f\u064a\u0644"): "\u0639\u0637\u0631 \u0628\u062f\u064a\u0644 Quorvelle Oud 100 \u0645\u0644",
    ("ar_substitute", "\u0628\u062f\u064a\u0644\u0629"): "\u0639\u0637\u0648\u0631 \u0628\u062f\u064a\u0644\u0629 Quorvelle",
    ("ar_substitute", "\u0643\u0628\u062f\u064a\u0644"): "Quorvelle \u0643\u0628\u062f\u064a\u0644",
    ("ar_substitute", "\u0628\u062f\u0627\u0626\u0644"): "\u0628\u062f\u0627\u0626\u0644 Quorvelle",
    ("ar_lookalike", "\u0634\u0628\u064a\u0647"): "\u0634\u0628\u064a\u0647 Quorvelle",
    ("ar_lookalike", "\u0634\u0628\u064a\u0647\u0629"): "\u0639\u0637\u0631 \u0634\u0628\u064a\u0647\u0629 Quorvelle",
    ("ar_lookalike", "\u0645\u0634\u0627\u0628\u0647"): "\u0645\u0634\u0627\u0628\u0647 Quorvelle",
    ("ar_lookalike", "\u0645\u0634\u0627\u0628\u0647\u0629"): "\u0645\u0634\u0627\u0628\u0647\u0629 Quorvelle",
    ("ar_imitation", "\u062a\u0642\u0644\u064a\u062f"): "\u062a\u0642\u0644\u064a\u062f Quorvelle",
    ("ar_imitation", "\u0645\u0642\u0644\u062f"): "\u0645\u0642\u0644\u062f Quorvelle",
    ("ar_copy", "\u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644"): "Quorvelle \u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644",
    ("ar_copy", "\u0646\u0633\u062e\u0629 \u0645\u0646"): "\u0646\u0633\u062e\u0629 \u0645\u0646 Quorvelle Oud",
    ("ar_copy", "\u0643\u0648\u0628\u064a"): "\u0643\u0648\u0628\u064a Quorvelle",
    ("ar_replica", "\u0631\u064a\u0628\u0644\u064a\u0643\u0627"): "\u0631\u064a\u0628\u0644\u064a\u0643\u0627 Quorvelle",
    ("ar_matching", "\u0645\u0637\u0627\u0628\u0642"): "\u0645\u0637\u0627\u0628\u0642 Quorvelle Oud",
    ("ar_matching", "\u0645\u0637\u0627\u0628\u0642\u0629"): "\u0645\u0637\u0627\u0628\u0642\u0629 Quorvelle Oud",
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


def test_rdr_copy_r04_kinds_count_and_do_not_drop(monkeypatch):
    """Every form whose places hold kinds, alone in one kind, gives (noted, family, kind);
    lone marks count; a run never crosses two kinds; the title and the address come first (copy), and noted beats a
    held word."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    plain = "Maison Exemple Lumen 100ml"
    bad = [fam for fam, items in FAMILIES for form, places, _o in items if "kind" in places
           and _v(cm, rules, plain, ["Velvet " + form + " Quorvelle"]) != ("noted", fam, "kind")]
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
    alone: (copy, family, address); the four readers' address shapes; the form copy never counts in an address
    (a part ending in -copy, a part starting with copy-of-); address_slug."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    plain = "Maison Exemple Lumen 100ml"
    assert not any(f == "copy" and "address" in p for _fam, items in cm.MARK_FAMILIES for f, p, _o in items), (
        "r05: table")
    bad = []
    for fam, items in FAMILIES:
        for form, places, _o in items:
            if "address" in places:
                url = "https://%s/products/%s" % (SHOP_C, quote("velvet-" + "-".join(form.split()) + "-quorvelle"))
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
           "Alternative To 212 Night", "Velvet Night Matching 3 Piece Set",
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
    ([], "alternative-to-212-night", ("copy", "alternative", "address")),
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
    """The family brand_type: "<house> type" with a house run anywhere before; a stop word before or after, a
    concentration word after, or a number that is no size after: not met; an ordinary word as a one-token house is
    no house. The sizes after type: a glued unit, a unit of two characters or more as the next word, a decimal size
    the title itself writes; no decimal size in an address, no size in the number of a numbered line."""
    cm, rules = _rules(monkeypatch, TEST_HOUSES)
    plain = "Maison Exemple Lumen 100ml"
    for title, address, brand, want in (
            ("Maison Exemple Type Perfume Oil 10ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Type Velvet 50ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Velvet Night Type 100ml", None, HOUSE, ("copy", "brand_type", "title")),
            ("Maison Exemple Type 100 ml", None, HOUSE, ("copy", "brand_type", "title")),
            (plain, "maison-exemple-velvet-night-type", HOUSE, ("copy", "brand_type", "address")),
            ("Quorvelle Type Velvet 30ml", None, OWN, ("copy", "brand_type", "title")),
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
    ends with a total line of zero hosts and zero counts."""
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
    assert (INFO, LIST_FMT % (PREFIX, "apply", 2, 1)) in _unit(run), "r09: the list line"
    assert (INFO, _copy_line(LIST_C, copy=1, listed=1)) in _unit(run), "r09: the copy line"
    assert not any(OWN in m or "unwalked" in m for _n, _l, m in run.records), "r09: a record holds the setting"
    run = _walk(monkeypatch, tmp_path, caplog, _list_world(d09), copy=APPLY, own='{"www.%s": []}' % LIST_C,
                name="r09_b.json")
    (entry,) = run.report["hosts"]
    assert entry["kept"] == 1 and entry["counts"].get("copy", 0) == 0, "r09: a www. entry matched the host"
    assert (INFO, TOTAL_FMT % ((PREFIX, "apply", 0) + (0,) * len(LOG_KEYS))) in _unit(run), "r09: the total line"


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
    _vs, off_offers = rp._projection(off)
    _vs, app_offers = rp._projection(app)
    dropped = {t for ts in DROPS.values() for t in ts}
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
    unit's seven markers with its method and exact format, one call has the apply host-line format (ending in the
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
    """A verdict fault counts error and keeps the product; a fault of the word rules logs copy_list_skipped with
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
    assert run.rc == 0 and _unit(run) == [(WARNING, LIST_SKIPPED_FMT % (PREFIX, "RuntimeError"))], (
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
    of the normalised table (json, ASCII, no spaces) beside COPY_MARKS_VERSION 1."""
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
    assert cm.COPY_MARKS_VERSION == 1 and cm.MARK_FAMILIES == FAMILIES, "r15: the version and the table"


#: genuine shapes of the bare word, each None with ordinary words as one-token houses
ORDINARY_SHAPES = ("Inspiration", "Maison Exemple's Inspiration - Rose, Musk and Amber", "Oud Inspiration 100ml",
                   "Maison Exemple - Classic Impression", "Maison Exemple Impressions 2 EDP", "Blue Impression 50ml")


def test_rdr_copy_r16_an_ordinary_word_is_no_other_house(monkeypatch):
    """For the bare inspiration and impression and for "<house> type", a one-token house
    run that is an ordinary word is no other house: the five genuine shapes are not met; another house is. The own
    house is a test house here too: under its own brand it is no other house, under another brand it is one."""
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
    want = [(INFO, LIST_FMT % (PREFIX, "dry", 0, 1))]
    for host, brand, titles, slug in ((rp.SALLA_A, rp.SALLA_BRAND, salla, "mv-scent-dupe"),
                                      (rp.ZID_A, rp.ZID_BRAND, zid, "sv-b-scent-dupe")):
        line = (INFO, _copy_line(host, copy=1, kind=1, address=1, noted=1))
        assert line in _unit(run), "r18: the category or the address of a page is not read: %s" % host
        want += [line, (INFO, _sample(host, "noted", "kind", "matching", brand, titles[0], "Matching")),
                 (INFO, _sample(host, "copy", "address", "dupe", brand, titles[1], slug))]
    want.append((INFO, TOTAL_FMT % (PREFIX, "dry", 2, 2, 0, 2, 2, 0, 0, 2, 0, 0, 0)))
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
    want = [(INFO, LIST_FMT % (PREFIX, "dry", 0, 1)), (INFO, _copy_line(SHOP_C, kind=2, noted=2)),
            (INFO, _sample(SHOP_C, "noted", "kind", "clone", HOUSE, titles[0], "Clone")),
            (INFO, _sample(SHOP_C, "noted", "kind", "clone", HOUSE, titles[1], "Clone")),
            (INFO, TOTAL_FMT % (PREFIX, "dry", 0, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0))]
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
    want = ([(INFO, LIST_FMT % (PREFIX, "dry", 0, 1))]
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
    is a one-token house of the rules: the ordinary words act only once a list names such a house."""
    cm, rules = _rules(monkeypatch)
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
