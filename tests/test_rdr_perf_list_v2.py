"""RDR-PERF2 rows: the nightly reader's reviewed perfume list, version 2 (the switch is not touched).

A review of a count-only run named nine shapes that the two added rules of the perfume test still keep
although they are no single perfume. Version 2 answers them with 35 more exclusion words, two patterns of the
walker read on the title only (a free-gift line, a multi-pack) and a smaller size bound for rule shop (5 to 150 ml).
RED rows (test_rdr_perf_vNN_*) fail at base on an AssertionError inside their body; CONTROL rows
(test_rdr_perf_kNN_*) pass at base and after the build. Every verdict row reads the real path: the gate's real
normalize and scan with the lexicon as base holds it, the walker's own _perf_verdict, and the exclusion entries the
walker's own loader returns for the committed list (the file is read only through the loader or through json,
never by its bytes, but in v17, which digests its text with line ends folded). Every host, brand and title written
here is invented (hosts under the reserved name example.test; "Quorvelle" was searched in the repository at base:
no hit); the rows of the last section also read hosts of the committed list, known only by a digest and never
named. Failure messages name cases, verdicts, counts and digests only, never a host or a title. Arabic text is
written with escapes (the file stays ASCII).
"""
import app.main  # noqa: F401  (FIRST, as D09's autouse _env: the dotenv-override hazard)

import hashlib
import importlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: an invented host of the list, an invented host of rules_off, an invented host that is neither
LISTED = "perf2-a.example.test"
RULES_OFF_HOST = "perf2-r.example.test"
OTHER_HOST = "perf2-o.example.test"

ML_SHORT = "\u0645\u0644"
GIFT_SIGN = "\U0001F381"
AR_ITR = "\u0639\u0637\u0631"  # perfume
AR_ITOOR = "\u0639\u0637\u0648\u0631"  # perfumes
AR_MARASH = "\u0645\u0631\u0634"  # sprinkler
AR_BOX = "\u0639\u0644\u0628\u0629"  # box
AR_OUD_OIL = "\u062f\u0647\u0646 \u0627\u0644\u0639\u0648\u062f"  # oud oil
AR_POWDER = "\u0628\u0648\u062f\u0631\u0629"  # powder
AR_COLLECTION = "\u0643\u0648\u0644\u0643\u0634\u0646"  # the borrowed word collection
AR_COLLECTION_2 = "\u0643\u0648\u0644\u064a\u0643\u0634\u0646"  # its second spelling
AR_ASSORTMENT = "\u062a\u0634\u0643\u064a\u0644\u0629"  # an assortment
AR_HOUSE = "\u0627\u0644\u0628\u064a\u062a"  # the house
AR_HOME = "\u0627\u0644\u0645\u0646\u0632\u0644"  # the home

#: the 35 entries version 2 appends after the 141 of version 1, in file order (Arabic as escapes)
V2_ENTRIES = (
    "deo", "deos", "anti perspirant", "matching", "trio", "trios", "duo", "duos", "assorted", "scent collection",
    "mist collection", "mini collection", "free gift",
    "\u062f\u064a\u0648\u062f\u0631\u0646\u062a",
    "\u062f\u064a\u0648\u062f\u0648\u0631\u0627\u0646\u062a",
    "\u0645\u0636\u0627\u062f \u0644\u0644\u062a\u0639\u0631\u0642",
    "\u062a\u0648\u0632\u064a\u0639\u0629",
    "\u062a\u0648\u0632\u064a\u0639\u0627\u062a",
    "\u0643\u0648\u0644\u0643\u0634\u0646 \u0639\u0637\u0648\u0631",
    "\u0643\u0648\u0644\u064a\u0643\u0634\u0646 \u0639\u0637\u0648\u0631",
    "\u062a\u0634\u0643\u064a\u0644\u0629 \u0639\u0637\u0648\u0631",
    "\u0645\u0646\u0648\u0639\u0629",
    "\u062d\u0628\u0627\u062a",
    "\u0645\u0631\u0634",
    "\u0645\u0631\u0634\u0629",
    "\u0645\u0631\u0634\u0627\u062a",
    "\u0639\u0637\u0631 \u0627\u0644\u0628\u064a\u062a",
    "\u0639\u0637\u0648\u0631 \u0627\u0644\u0628\u064a\u062a",
    "\u0645\u0639\u0637\u0631 \u0627\u0644\u0628\u064a\u062a",
    "\u0639\u0637\u0631 \u0627\u0644\u0645\u0646\u0632\u0644",
    "\u0639\u0637\u0648\u0631 \u0627\u0644\u0645\u0646\u0632\u0644",
    "\u0645\u0639\u0637\u0631 \u0627\u0644\u0645\u0646\u0632\u0644",
    "\u0645\u0646\u0632\u0644\u064a",
    "\u0645\u0646\u0632\u0644\u064a\u0629",
    "\u0628\u0648\u062f\u0631\u0629 \u062f\u0647\u0646",
)
#: words the list does not take: bare words a shop's own line names use, entries no title could reach, the short
#: Arabic spelling of deo (also two scent names), the Arabic powder of the oud (a perfume's name), bare tokens
NOT_TAKEN = (
    "collection", "gift", "pc", "pcs", "pieces", "powder", "off", "perfume collection", "fragrance collection",
    AR_COLLECTION, AR_COLLECTION_2, AR_ASSORTMENT, "\u062f\u064a\u0648",
    "\u0628\u0648\u062f\u0631\u0629 \u0627\u0644\u0639\u0648\u062f", AR_POWDER, AR_BOX,
)
LIST_COUNT = 176
V1_COUNT = 141
SIZE_BOUND = (5, 150)

#: the two patterns of the walker, as their compiled source
FREE_LINE_SRC = r"\(\s*100\s*%\s*off\s*\)\s*$"
PACK_SRC = (r"(?:\bx\s*(?:[2-9]|[1-9]\d{1,2})\s*(?:pcs?|pieces?)\b"
            r"|\b(?:[2-9]|[1-9]\d{1,2})\s*(?:pcs|pieces)\b)")
FREE_LINE_YES = ("Quorvelle Velvet 10ml (100% off)", GIFT_SIGN + " Quorvelle Velvet (100% off)",
                 "Quorvelle Velvet (100% OFF)", "Quorvelle Velvet ( 100 % off ) ", "Quorvelle Velvet (100%off)")
FREE_LINE_NO = ("Quorvelle Velvet 10ml (50% off)", "Quorvelle Velvet (100% off) 10ml", "Quorvelle Velvet 100% off",
                "Quorvelle Velvet (1000% off)", "Quorvelle Velvet (100% offer)", "Quorvelle Velvet 10ml")
PACK_YES = ("Quorvelle Velvet 10 ML OIL x 3 PC", "Quorvelle Velvet 10ML X 3 PC", "Quorvelle Velvet 3pcs",
            "Quorvelle Velvet x3pcs", "Quorvelle Velvet 4 pieces", "Quorvelle Velvet x 2 pieces",
            "Quorvelle Velvet 10ml x 12 pc", "Quorvelle Velvet 24 PCS", "Quorvelle Velvet x 3 piece")
PACK_NO = ("Quorvelle Velvet 10ml x 1 pc", "Quorvelle Velvet 1 pcs", "Quorvelle Velvet 1pcs",
           "Quorvelle Velvet 3 pc", "Quorvelle Velvet 10ml")

#: the walker's values at base, for the off run's comparison (a pattern that never matches stands for none)
NEVER = re.compile(r"(?!)")
BASE_VALUES = (("PERF_SIZE_MIN", 5), ("PERF_SIZE_MAX", 250), ("PERFUME_SHOPS_EXCLUDE_WORDS", V1_COUNT),
               ("_PERF_FREE_LINE", NEVER), ("_PERF_PACK", NEVER))

EXCLUDED = ("excluded", False)
NO_SIZE = ("no_size", False)
SHOP = ("shop", False)
WORDS = ("words", False)


# ------------------------------------------------------------------------------------------------------------------
# the version 1 rows' module (its belt, stand-ins and full-run helper) and the real path
# ------------------------------------------------------------------------------------------------------------------

def _rp():
    """The version 1 rows' module: its belt, stand-in gate, world builders and full-run helper."""
    return importlib.import_module("tests.test_rdr_perf_perfume_test")


def _need(mod, name):
    """A new name of the walker; an AssertionError (never an AttributeError) when it is missing."""
    assert hasattr(mod, name), "the walker has no %s" % name
    return getattr(mod, name)


def _committed(monkeypatch):
    """The walker modules and the committed list as the walker's own loader returns it (the belt first: every
    switch, knob and the lexicon path removed, so the gate reads the lexicon as base holds it)."""
    rp = _rp()
    common, fw = rp._mods()
    rp._unit_names(fw)
    rp._belt(monkeypatch)
    return common, fw, fw.perfume_shops()


def _check(key, table, monkeypatch):
    """Every (title, kinds, product, want) of ``table`` meets its verdict at the invented listed host, read through
    the walker's own PerfumeShops (the committed exclusion entries), _perf_verdict and the gate's real normalize and
    scan."""
    rp = _rp()
    common, fw, committed = _committed(monkeypatch)
    shops = rp._shops(fw, hosts=[LISTED], exclude=committed.exclude)
    for n, (title, kinds, product, want) in enumerate(table):
        walk = rp._hw(fw, LISTED, common.MODE_DRY, shops)
        have = fw._perf_verdict(walk, title, title, product, list(kinds))
        assert have == want, "%s: case %d gives %s, want %s" % (key, n, have, want)


# ------------------------------------------------------------------------------------------------------------------
# RED rows: one per shape of the operator's reading, each a pair (must not be kept / must still be kept)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_perf_v01_shape1_deodorant_spray(monkeypatch):
    """Shape 1: a line name with the bare token deo (also deos, anti perspirant and the two Arabic deodorant
    spellings, the Arabic anti-perspirant run) is excluded, whatever rule would keep it; the same line with a size
    and no such token, an elixir of the line and a token that only holds the letters stay kept."""
    _check("v01", [
        ("Quorvelle Pink Deo", [], None, EXCLUDED),
        ("Quorvelle Elixir Deo", [], None, EXCLUDED),
        ("Quorvelle Night Deo 150ml", [], None, EXCLUDED),
        ("Quorvelle Deos 100ml", [], None, EXCLUDED),
        ("Quorvelle Anti-Perspirant 100ml", [], None, EXCLUDED),
        ("Quorvelle \u062f\u064a\u0648\u062f\u0631\u0646\u062a 100ml", [], None, EXCLUDED),
        ("\u062f\u064a\u0648\u062f\u0648\u0631\u0627\u0646\u062a Quorvelle 100ml", [], None, EXCLUDED),
        ("Quorvelle \u0645\u0636\u0627\u062f \u0644\u0644\u062a\u0639\u0631\u0642 100ml", [], None, EXCLUDED),
        ("Quorvelle Pink 100ml", [], None, SHOP),
        ("Quorvelle Elixir", [], None, WORDS),
        ("Quorvelle Odeon Pink 100ml", [], None, SHOP),
    ], monkeypatch)


def test_rdr_perf_v02_shape2_copy_by_the_original_name(monkeypatch):
    """Shape 2: a title whose word matching names the original is excluded, sized or not; the same title without
    the word stays kept."""
    _check("v02", [
        ("Matching Quorvelle Velvet 100ml", [], None, EXCLUDED),
        ("Matching Quorvelle Velvet", [], None, EXCLUDED),
        ("Quorvelle Velvet 100ml", [], None, SHOP),
    ], monkeypatch)


def test_rdr_perf_v03_shape3_sets_collections_and_give_aways(monkeypatch):
    """Shape 3: a trio, a duo (and their plurals), the scent, mist and mini collection runs, assorted, free gift,
    the Arabic give-away words, the Arabic collection-of-perfumes runs, the Arabic assorted and pieces words are
    excluded; a single bottle of a line whose name holds the bare word collection (in English and in Arabic
    letters) or the bare Arabic assortment word stays kept."""
    _check("v03", [
        ("Quorvelle Velvet Trio", [], None, EXCLUDED),
        ("Quorvelle Amber Duo", [], None, EXCLUDED),
        ("Quorvelle Trios 50ml", [], None, EXCLUDED),
        ("Quorvelle Duos 50ml", [], None, EXCLUDED),
        ("Quorvelle Grand Scent Collection", [], None, EXCLUDED),
        ("Quorvelle Silk Hair Mist Collection", [], None, EXCLUDED),
        ("Quorvelle Mini Collection 5ml", [], None, EXCLUDED),
        ("Quorvelle Assorted 50ml", [], None, EXCLUDED),
        ("Quorvelle Free Gift 10ml", [], None, EXCLUDED),
        ("\u062a\u0648\u0632\u064a\u0639\u0629 Quorvelle 10ml", [], None, EXCLUDED),
        ("\u062a\u0648\u0632\u064a\u0639\u0627\u062a Quorvelle 10ml", [], None, EXCLUDED),
        (AR_COLLECTION + " " + AR_ITOOR + " Quorvelle", [], None, EXCLUDED),
        (AR_COLLECTION_2 + " " + AR_ITOOR + " Quorvelle", [], None, EXCLUDED),
        (AR_ASSORTMENT + " " + AR_ITOOR + " Quorvelle", [], None, EXCLUDED),
        (AR_ITOOR + " \u0645\u0646\u0648\u0639\u0629 Quorvelle", [], None, EXCLUDED),
        ("Quorvelle 3 \u062d\u0628\u0627\u062a 10ml", [], None, EXCLUDED),
        ("Quorvelle Collection Noir 100ml", [], None, SHOP),
        ("Quorvelle " + AR_COLLECTION + " 100ml", [], None, SHOP),
        (AR_ITR + " " + AR_COLLECTION_2 + " Quorvelle", [], None, WORDS),
        (AR_ASSORTMENT + " Quorvelle 100ml", [], None, SHOP),
    ], monkeypatch)


def test_rdr_perf_v04_shape4_free_gift_line(monkeypatch):
    """Shape 4: a title that ends in "(100% off)" (a gift sign in front, any case, spaces inside and after) is
    excluded; a real discount "(50% off)" at the end, "(100% off)" in the middle and a kind that ends in it stay
    kept."""
    _check("v04", [
        (GIFT_SIGN + " Quorvelle Velvet 10ml (100% off)", [], None, EXCLUDED),
        ("Quorvelle Velvet 10ml (100% OFF) ", [], None, EXCLUDED),
        ("Quorvelle Velvet 10ml ( 100 % off )", [], None, EXCLUDED),
        (GIFT_SIGN + " Quorvelle Velvet (100% off)", [], None, EXCLUDED),
        ("Quorvelle Velvet 10ml (50% off)", [], None, SHOP),
        ("Quorvelle Velvet (100% off) 10ml", [], None, SHOP),
        ("Quorvelle Velvet 10ml", ["Gifts (100% off)"], None, SHOP),
    ], monkeypatch)


def test_rdr_perf_v05_shape5_multi_pack(monkeypatch):
    """Shape 5, through the committed list: "10 ML OIL x 3 PC", "10ML X 3 PC", "3pcs", "x3pcs", "3 pcs",
    "4 pieces", "12pcs" and "x 12 pc" (a count of two or more) are excluded by the pattern; a single bottle
    written "x 1 pc", "1pcs", "1 pcs" or "1 pieces" (a count of one), a single bottle and a kind with a pack mark
    (glued or spaced) stay kept: the patterns read the title only."""
    _check("v05", [
        ("Quorvelle Velvet 10 ML OIL x 3 PC", [], None, EXCLUDED),
        ("Quorvelle Velvet 10ML X 3 PC", [], None, EXCLUDED),
        ("Quorvelle Velvet 3pcs", [], None, EXCLUDED),
        ("Quorvelle Velvet x3pcs 10ml", [], None, EXCLUDED),
        ("Quorvelle Velvet 4 pieces 10ml", [], None, EXCLUDED),
        ("Quorvelle Velvet 12pcs 10ml", [], None, EXCLUDED),
        ("Quorvelle Velvet 10ml x 12 pc", [], None, EXCLUDED),
        ("Quorvelle Velvet 10ml x 1 pc", [], None, SHOP),
        ("Quorvelle Velvet 1pcs 10ml", [], None, SHOP),
        ("Quorvelle Velvet 10ml", [], None, SHOP),
        ("Quorvelle Velvet 10ml", ["Velvet x3pcs"], None, SHOP),
        ("Quorvelle Velvet 3 pcs 10ml", [], None, EXCLUDED),
        ("Quorvelle Velvet 1 pcs 10ml", [], None, SHOP),
        ("Quorvelle Velvet 1 pieces 10ml", [], None, SHOP),
        ("Quorvelle Velvet 10ml", ["Velvet x 3 pcs"], None, SHOP),
    ], monkeypatch)


def test_rdr_perf_v06_shape6_home_scent(monkeypatch):
    """Shape 6: the Arabic sprinkler word (singular, its second singular, plural; sized by the Arabic unit or by
    "3*250 ml"), the house-perfume and home-perfume runs and the home adjectives are excluded; the Arabic word
    perfume before a name stays kept."""
    _check("v06", [
        (AR_MARASH + " Quorvelle \u2013 150 " + ML_SHORT, [], None, EXCLUDED),
        ("\u0645\u0631\u0634\u0629 Quorvelle", [], None, EXCLUDED),
        ("\u0645\u0631\u0634\u0627\u062a Quorvelle 3*250 ml", [], None, EXCLUDED),
        (AR_ITR + " " + AR_HOUSE + " Quorvelle", [], None, EXCLUDED),
        (AR_ITOOR + " " + AR_HOUSE + " Quorvelle", [], None, EXCLUDED),
        ("\u0645\u0639\u0637\u0631 " + AR_HOUSE + " Quorvelle 100ml", [], None, EXCLUDED),
        (AR_ITR + " " + AR_HOME + " Quorvelle", [], None, EXCLUDED),
        (AR_ITOOR + " " + AR_HOME + " Quorvelle", [], None, EXCLUDED),
        ("\u0645\u0639\u0637\u0631 " + AR_HOME + " Quorvelle 100ml", [], None, EXCLUDED),
        (AR_ITR + " \u0645\u0646\u0632\u0644\u064a Quorvelle", [], None, EXCLUDED),
        ("\u0645\u0639\u0637\u0631 \u0645\u0646\u0632\u0644\u064a\u0629 Quorvelle 100ml", [], None, EXCLUDED),
        (AR_ITR + " Quorvelle", [], None, WORDS),
        (AR_ITR + " Quorvelle 100ml", [], None, WORDS),
    ], monkeypatch)


def test_rdr_perf_v07_shape7_empty_container(monkeypatch):
    """Shape 7: the Arabic box word before the sprinkler word is excluded, sized or not; a single perfume of the
    line stays kept."""
    _check("v07", [
        (AR_BOX + " " + AR_MARASH + " Quorvelle", [], None, EXCLUDED),
        (AR_BOX + " " + AR_MARASH + " Quorvelle 100ml", [], None, EXCLUDED),
        ("Quorvelle Velvet 50ml", [], None, SHOP),
    ], monkeypatch)


def test_rdr_perf_v08_shape8_powder(monkeypatch):
    """Shape 8: the Arabic powder word before oud oil is excluded; Arabic oud oil by the tola and an English oud
    oil by the tola stay kept."""
    _check("v08", [
        (AR_POWDER + " " + AR_OUD_OIL + " Quorvelle", [], None, EXCLUDED),
        (AR_OUD_OIL + " Quorvelle \u062a\u0648\u0644\u0629", [], None, WORDS),
        ("Quorvelle Oud Oil 1 Tola", [], None, WORDS),
    ], monkeypatch)


def test_rdr_perf_v09_shape9_body_spray_by_size(monkeypatch):
    """Shape 9: rule shop's size bound is 5 to 150 ml: a bare line name with 200, 250 or 151 ml reads no_size; the
    same with 100 or 150 ml is kept; a 250 ml title whose variant holds 100 ml is kept by the variant (the first
    candidate inside the bound decides); a concentration word keeps any size through rule words."""
    common, fw = _rp()._mods()
    assert (fw.PERF_SIZE_MIN, fw.PERF_SIZE_MAX) == SIZE_BOUND, "v09: the size bound"
    _check("v09", [
        ("Quorvelle Velvet Woman 200ml", [], None, NO_SIZE),
        ("Quorvelle Velvet Woman 250ml", [], None, NO_SIZE),
        ("Quorvelle Velvet Woman 151ml", [], None, NO_SIZE),
        ("Quorvelle Velvet Woman 100ml", [], None, SHOP),
        ("Quorvelle Velvet Woman 150ml", [], None, SHOP),
        ("Quorvelle Velvet Woman 250ml", [], {"variants": [{"title": "100ml"}]}, SHOP),
        ("Quorvelle Velvet Woman Elixir 250ml", [], None, WORDS),
    ], monkeypatch)
    f = fw._perf_rule_size
    for n, (title, product, want) in enumerate((
            ("Quorvelle 150ml", None, (150, False)), ("Quorvelle 151ml", None, (None, False)),
            ("Quorvelle 200 " + ML_SHORT, None, (None, False)), ("Quorvelle 150 " + ML_SHORT, None, (150, True)),
            ("Quorvelle 250ml", {"variants": [{"title": "100ml"}]}, (100, False)))):
        got = f(title, product)
        assert got == want, "v09: size case %d gives %r, want %r" % (n, got, want)


# ------------------------------------------------------------------------------------------------------------------
# what is right and stays
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_perf_k01_what_is_right_stays(monkeypatch):
    """CONTROL: with the committed list, an elixir title, a hair mist, a hair perfume (English and Arabic), the
    Arabic word perfume before a name, a body spray named as such, oud oil by the tola and a line whose name holds
    the word collection are each kept (words or shop)."""
    _check("k01", [
        ("Quorvelle Velvet Elixir", [], None, WORDS),
        ("Quorvelle Hair Mist", [], None, WORDS),
        ("Quorvelle Hair Perfume", [], None, WORDS),
        ("\u0645\u0639\u0637\u0631 \u0634\u0639\u0631 Quorvelle", [], None, WORDS),
        (AR_ITR + " Quorvelle Velvet", [], None, WORDS),
        ("Quorvelle Body Spray", [], None, WORDS),
        ("Quorvelle Oud Oil 1 Tola", [], None, WORDS),
        ("Quorvelle Collection Noir 100ml", [], None, SHOP),
    ], monkeypatch)


# ------------------------------------------------------------------------------------------------------------------
# the list itself and its about text
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_perf_v10_the_list_through_the_loader(monkeypatch):
    """Through the walker's loader: 176 entries and the pin equal to it; each of the 35 new entries is
    an entry (as normalized tokens); no two entries alike; none of the words the list does not take is an entry."""
    common, fw, shops = _committed(monkeypatch)
    assert len(shops.exclude) == LIST_COUNT, "v10: %d exclusion entries" % len(shops.exclude)
    assert fw.PERFUME_SHOPS_EXCLUDE_WORDS == LIST_COUNT, "v10: the pin is %d" % fw.PERFUME_SHOPS_EXCLUDE_WORDS
    cg = _rp()._cg()
    missing = [n for n, word in enumerate(V2_ENTRIES) if tuple(cg.normalize(word)) not in shops.exclude]
    assert len(V2_ENTRIES) == 35 and missing == [], "v10: %d new entries are missing" % len(missing)
    assert len(set(shops.exclude)) == len(shops.exclude), "v10: two exclusion entries alike"
    taken = [n for n, word in enumerate(NOT_TAKEN) if tuple(cg.normalize(word)) in shops.exclude]
    assert taken == [], "v10: %d words the list does not take are entries" % len(taken)


def test_rdr_perf_v11_the_new_entries_follow_version_one():
    """Through json: the file's exclusion list is 176 texts and its last 35 are the new entries in their
    order, after the 141 of version 1."""
    common, fw = _rp()._mods()
    entries = json.loads((ROOT / fw.PERFUME_SHOPS_FILE).read_text(encoding="utf-8"))["exclude_words"]
    assert len(entries) == LIST_COUNT, "v11: %d entries" % len(entries)
    assert tuple(entries[V1_COUNT:]) == V2_ENTRIES, "v11: the entries after the first 141 differ"


def test_rdr_perf_k02_version_one_stands(monkeypatch):
    """CONTROL: through the loader, the hosts' and rules_off's counts equal their pins (50 and 2); through json,
    each of the 53 starting words of version 1 is still an entry of its own."""
    rp = _rp()
    common, fw, shops = _committed(monkeypatch)
    hosts, rules_off = len(shops.hosts), len(shops.rules_off)
    assert hosts == fw.PERFUME_SHOPS_HOSTS == 50, "k02: %d hosts" % hosts
    assert rules_off == fw.PERFUME_SHOPS_RULES_OFF == 2, "k02: %d rules_off" % rules_off
    entries = json.loads((ROOT / fw.PERFUME_SHOPS_FILE).read_text(encoding="utf-8"))["exclude_words"]
    missing = [n for n, word in enumerate(rp.RELAY_WORDS) if word not in entries]
    assert len(rp.RELAY_WORDS) == 53 and missing == [], "k02: %d starting words are not entries" % len(missing)


def test_rdr_perf_v12_about_text_names_the_new_bound():
    """Through json: the list's about text says 5 to 150 ml and holds no 250."""
    common, fw = _rp()._mods()
    about = json.loads((ROOT / fw.PERFUME_SHOPS_FILE).read_text(encoding="utf-8"))["about"]
    assert "5 to 150 ml" in about, "v12: the about text does not say 5 to 150 ml"
    assert "250" not in about, "v12: the about text still holds 250"


# ------------------------------------------------------------------------------------------------------------------
# the walker's two patterns (shapes 4 and 5)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_perf_v13_the_two_patterns():
    """The two compiled patterns: their source and flags; every title stopped and every title not stopped."""
    common, fw = _rp()._mods()
    free = _need(fw, "_PERF_FREE_LINE")
    pack = _need(fw, "_PERF_PACK")
    assert isinstance(free, re.Pattern) and isinstance(pack, re.Pattern), "v13: not compiled patterns"
    assert free.pattern == FREE_LINE_SRC, "v13: the free-gift pattern's source"
    assert pack.pattern == PACK_SRC, "v13: the multi-pack pattern's source"
    assert free.flags & re.IGNORECASE and pack.flags & re.IGNORECASE, "v13: a pattern is not case-blind"
    assert free.pattern.isascii() and pack.pattern.isascii(), "v13: a pattern is not ASCII"
    for n, title in enumerate(FREE_LINE_YES):
        assert free.search(title), "v13: free-gift case %d is not stopped" % n
    for n, title in enumerate(FREE_LINE_NO):
        assert not free.search(title), "v13: free-gift case %d is stopped" % n
    for n, title in enumerate(PACK_YES):
        assert pack.search(title), "v13: multi-pack case %d is not stopped" % n
    for n, title in enumerate(PACK_NO):
        assert not pack.search(title), "v13: multi-pack case %d is stopped" % n


def test_rdr_perf_v14_patterns_in_the_verdict(monkeypatch):
    """In _perf_verdict on the counting stand-in gate and an empty exclusion list: a title a pattern stops (a
    free-gift end, a pack count of two or more) is excluded before any normalize or scan, at a listed host and at
    another; a title no pattern stops (a pack count of one among them) goes on; a kind is never read by the
    patterns; a host of rules_off is asked nothing; the dry note counts and samples it as
    excluded, exactly like a list word."""
    rp = _rp()
    common, fw = rp._mods()
    rp._unit_names(fw)
    _need(fw, "_PERF_FREE_LINE")
    _need(fw, "_PERF_PACK")
    gate = rp._gate(monkeypatch)
    shops = rp._shops(fw, hosts=[LISTED], rules_off=[RULES_OFF_HOST])

    def verdict(host, title, kinds=()):
        del gate.scans[:]
        del gate.norms[:]
        walk = rp._hw(fw, host, common.MODE_DRY, shops)
        return fw._perf_verdict(walk, title, title, None, list(kinds))

    for n, title in enumerate(FREE_LINE_YES + PACK_YES):
        for host in (LISTED, OTHER_HOST):
            assert verdict(host, title) == EXCLUDED, "v14: stopped case %d is not excluded" % n
            assert gate.scans == [] and gate.norms == [], "v14: stopped case %d asked the gate" % n
    for n, title in enumerate(FREE_LINE_NO + PACK_NO):
        got = verdict(LISTED, title)
        assert got in (SHOP, NO_SIZE), "v14: case %d gives %s" % (n, got)
        assert gate.scans, "v14: case %d was not scanned" % n
    assert verdict(LISTED, "Quorvelle Velvet 10ml", ["Gifts (100% off)"]) == SHOP, "v14: a kind's free-gift end"
    assert verdict(LISTED, "Quorvelle Velvet 10ml", ["Velvet x 3 pcs"]) == SHOP, "v14: a kind's pack mark"
    assert verdict(RULES_OFF_HOST, PACK_YES[0]) == (None, False), "v14: a rules_off host"
    assert gate.scans == [] and gate.norms == [], "v14: a rules_off host asked the gate"
    walk = rp._hw(fw, LISTED, common.MODE_DRY, shops)
    title = FREE_LINE_YES[1]
    assert fw._perf_note(walk, title, title, None, []) is False, "v14: the dry note keeps"
    assert walk.perf == {"excluded": 1}, "v14: the dry note counts %s" % sorted(walk.perf)
    assert walk.perf_samples == [("excluded", fw._perf_title(title))], "v14: the dry note's sample"


def test_rdr_perf_v15_patterns_on_long_titles():
    """The bound, without a timer: neither pattern quantifies a group (no nested quantifier, so a failed start
    gives back one run of spaces only); titles of about 10,000 characters built to make a pattern step back are
    answered (and each answer is the right one). The wall time is not pinned here."""
    common, fw = _rp()._mods()
    free = _need(fw, "_PERF_FREE_LINE")
    pack = _need(fw, "_PERF_PACK")
    for n, pattern in enumerate((free, pack)):
        assert re.search(r"\)[*+?{]", pattern.pattern) is None, "v15: pattern %d quantifies a group" % n
    spaces = " " * 9990
    for n, (title, stopped) in enumerate((
            ("Quorvelle x" + spaces + "1 pcs", False),
            ("Quorvelle (" + spaces + "100 % off", False),
            ("(100% off)" + spaces + ".", False),
            ("3" * 10000, False),
            ("x 3 " * 2500, False),
            ("Quorvelle x" + spaces + "3 pcs", True),
            ("Quorvelle" + spaces + "(100% off)" + spaces, True))):
        got = bool(free.search(title) or pack.search(title))
        assert got is stopped, "v15: long case %d gives %s" % (n, got)


# ------------------------------------------------------------------------------------------------------------------
# the switch off
# ------------------------------------------------------------------------------------------------------------------

def _off_world(rp, d09):
    """One Shopify host of the invented world: today's signal, one title of each shape, then four titles of
    these shapes that also carry today's fragrance words (kept by that signal with the switch off)."""
    titles = (rp.S0, "Quorvelle Pink Deo", "Matching Quorvelle Velvet 100ml", "Quorvelle Velvet Trio",
              GIFT_SIGN + " Quorvelle Velvet 10ml (100% off)", "Quorvelle Velvet 10ML X 3 PC",
              AR_MARASH + " Quorvelle \u2013 150 " + ML_SHORT, AR_BOX + " " + AR_MARASH + " Quorvelle",
              AR_POWDER + " " + AR_OUD_OIL + " Quorvelle", "Quorvelle Velvet Woman 200ml",
              "Quorvelle Eau de Parfum 10ML X 3 PC", GIFT_SIGN + " Quorvelle Eau de Parfum 10ml (100% off)",
              "Quorvelle Eau de Parfum 200ml", "Quorvelle Eau de Parfum Deo 100ml")
    products = [rp._shop(d09, i, t) for i, t in enumerate(titles)]
    return rp._join(rp._shop_host(d09, rp.SHOP_A, products, 1))


def test_rdr_perf_k03_switch_off_is_base(monkeypatch, tmp_path, caplog):
    """CONTROL: the switch unset over a host with a product of every shape, the walker pointed at a list file
    that does not exist: the verdict is never asked and no record of the unit is logged; every record, request,
    client event, sleep, row and the report equal the same run with base's values (the bound 5 to 250, the pin
    141, no pattern)."""
    rp = _rp()
    d09 = rp._d09()
    common, fw = d09._mods()
    rp._unit_names(fw)
    asked = []
    real = fw._perf_verdict

    def spy(*args, **kwargs):
        asked.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(fw, "_perf_verdict", spy)
    now = rp._walk(monkeypatch, tmp_path, caplog, _off_world(rp, d09), name="k03_now.json", shops="missing")
    for name, value in BASE_VALUES:
        monkeypatch.setattr(fw, name, value, raising=False)
    then = rp._walk(monkeypatch, tmp_path, caplog, _off_world(rp, d09), name="k03_base.json", shops="missing")
    assert now.rc == 0 and then.rc == 0, "k03: main returned %s and %s" % (now.rc, then.rc)
    assert asked == [], "k03: the verdict was asked %d times" % len(asked)
    assert now.unit() == [] and then.unit() == [], "k03: a record of the unit"
    assert now.records == then.records, "k03: the records differ (%d, %d)" % (len(now.records), len(then.records))
    bad = [field for field, same in rp._same_rig(now, then) if not same]
    assert bad == [], "k03: the runs differ in %s" % bad
    assert now.report == then.report, "k03: the reports differ"


# ------------------------------------------------------------------------------------------------------------------
# one more host under rules_off: a host of the list moves to rules_off. No host of the list is named here: a host
# is known only by the first 16 hex digits of the sha256 of its text, and every failure message names counts,
# cases, verdicts or digests only.
# ------------------------------------------------------------------------------------------------------------------

#: rules_off as committed, in file order, by digest: the entry of version 1, then the host that moves to it
RULES_OFF_DIGESTS = ("89442ff65aea03d0", "ca51d5f40932cc90")
MOVED_DIGEST = RULES_OFF_DIGESTS[1]
#: the two host counts after the move (the walker's pins equal them)
HOSTS_AFTER, RULES_OFF_AFTER = 50, 2
#: digests after the move: the hosts joined by newlines in file order (base's hosts without the moved one), the
#: exclusion entries joined so (base's), the about text (base's), and the whole file with its line ends folded to
#: LF (base's bytes with the one line moved)
HOSTS_JOINED_DIGEST = "ecf612c3650cc300"
EXCLUDE_JOINED_DIGEST = "3265aed77075e0a8"
ABOUT_DIGEST = "8c78c9d50c92ba91"
LIST_FILE_DIGEST = "2e48f3d4e732d11b"
LIST_KEYS = ["about", "hosts", "rules_off", "exclude_words"]
#: a sized single bottle (shop at a listed host), an elixir (words) and a multi-pack (excluded)
MOVED_TITLES = ("Quorvelle Velvet 10ml", "Quorvelle Velvet Elixir", "Quorvelle Velvet 3pcs")


def _d16(data):
    """The first 16 hex digits of the sha256 of a text (as UTF-8) or of bytes."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:16]


def test_rdr_perf_v16_rules_off_takes_the_moved_host(monkeypatch):
    """Through the walker's loader: rules_off holds two hosts whose digests are the two of RULES_OFF_DIGESTS; the
    hosts list holds 50 and none of them has the moved host's digest; both pins equal the counts; no host stands
    in both lists."""
    common, fw, shops = _committed(monkeypatch)
    n_off, n_hosts = len(shops.rules_off), len(shops.hosts)
    pin_off, pin_hosts = fw.PERFUME_SHOPS_RULES_OFF, fw.PERFUME_SHOPS_HOSTS
    assert n_off == pin_off == RULES_OFF_AFTER, "v16: %d rules_off, pin %d" % (n_off, pin_off)
    off = sorted(_d16(h) for h in shops.rules_off)
    assert off == sorted(RULES_OFF_DIGESTS), "v16: the rules_off digests %s" % off
    still = sum(1 for h in shops.hosts if _d16(h) == MOVED_DIGEST)
    assert still == 0, "v16: the moved host still stands in the hosts list"
    assert n_hosts == pin_hosts == HOSTS_AFTER, "v16: %d hosts, pin %d" % (n_hosts, pin_hosts)
    both = len(shops.hosts & shops.rules_off)
    assert both == 0, "v16: %d hosts stand in both lists" % both


def test_rdr_perf_v17_the_list_file_moves_one_line():
    """Through json and the file's text (line ends folded to LF): the four keys in their order; rules_off in file
    order is the entry of version 1, then the moved host; the hosts list is base's without the moved host, in
    base's order; the exclusion entries and the about text are base's; no host text stands twice over the two
    lists; the whole file is base's with the one line moved."""
    common, fw = _rp()._mods()
    raw = (ROOT / fw.PERFUME_SHOPS_FILE).read_bytes().replace(b"\r\n", b"\n")
    data = json.loads(raw.decode("utf-8"))
    keys = list(data)
    assert keys == LIST_KEYS, "v17: the keys %s" % keys
    off = [_d16(h) for h in data["rules_off"]]
    assert off == list(RULES_OFF_DIGESTS), "v17: rules_off in file order %s" % off
    hosts_d = _d16("\n".join(data["hosts"]))
    assert hosts_d == HOSTS_JOINED_DIGEST, "v17: the hosts list is not base's without the moved host"
    exclude_d = _d16("\n".join(data["exclude_words"]))
    assert exclude_d == EXCLUDE_JOINED_DIGEST, "v17: the exclusion entries changed"
    about_d = _d16(data["about"])
    assert about_d == ABOUT_DIGEST, "v17: the about text changed"
    texts = [h.strip().lower() for h in data["hosts"] + data["rules_off"]]
    twice = len(texts) - len(set(texts))
    assert twice == 0, "v17: %d host texts stand twice" % twice
    file_d = _d16(raw)
    assert file_d == LIST_FILE_DIGEST, "v17: the file is not base's with the one line moved"


def test_rdr_perf_v18_the_moved_host_gets_the_rules_off_verdict(monkeypatch):
    """The walker's own _perf_verdict and _perf_note on the committed list and the category module's real normalize
    and scan, at the host of rules_off taken from the list by its digest: a sized single bottle, an elixir and a
    multi-pack each give (None, False); the dry note keeps nothing, counts nothing and samples nothing (at a host
    of the hosts list the same titles give shop, words and excluded: k04)."""
    rp = _rp()
    common, fw, shops = _committed(monkeypatch)
    moved = [h for h in shops.rules_off if _d16(h) == MOVED_DIGEST]
    found = len(moved)
    assert found == 1, "v18: the moved host stands %d times in rules_off" % found
    for n, title in enumerate(MOVED_TITLES):
        walk = rp._hw(fw, moved[0], common.MODE_DRY, shops)
        got = fw._perf_verdict(walk, title, title, None, [])
        assert got == (None, False), "v18: case %d gives %s" % (n, got)
        kept = fw._perf_note(walk, title, title, None, [])
        counts, samples = dict(walk.perf), list(walk.perf_samples)
        assert kept is False and counts == {} and samples == [], "v18: case %d was counted or kept" % n


def test_rdr_perf_k04_other_hosts_are_judged_as_before(monkeypatch):
    """CONTROL: on the committed list and the real normalize and scan, a host in neither list gives nothing for a
    sized single bottle, words for an elixir and excluded for a multi-pack; every host of the hosts list (read from
    the file, none named) gives shop, words and excluded for the same three titles."""
    rp = _rp()
    common, fw, shops = _committed(monkeypatch)
    want_other = ((None, False), WORDS, EXCLUDED)
    want_listed = (SHOP, WORDS, EXCLUDED)
    for n, title in enumerate(MOVED_TITLES):
        walk = rp._hw(fw, OTHER_HOST, common.MODE_DRY, shops)
        got = fw._perf_verdict(walk, title, title, None, [])
        assert got == want_other[n], "k04: case %d at a host in neither list gives %s" % (n, got)
    listed = sorted(shops.hosts)
    n_listed = len(listed)
    judged = 0
    for k, host in enumerate(listed):
        for n, title in enumerate(MOVED_TITLES):
            walk = rp._hw(fw, host, common.MODE_DRY, shops)
            got = fw._perf_verdict(walk, title, title, None, [])
            assert got == want_listed[n], "k04: listed host %d, case %d gives %s" % (k, n, got)
        judged += 1
    assert judged == n_listed and judged > 0, "k04: %d of %d hosts judged" % (judged, n_listed)
