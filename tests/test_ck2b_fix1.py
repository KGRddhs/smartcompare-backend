"""CK2b-FIX1: rows x01 to x09 of SPEC_CK2b-FIX1 section 5 (three defects of the store key).

F3, false joins: N8 keeps every short word but a frozen filler list (x01 to x03), and N5 removes an audience
word or run only as a suffix (x04, x05). F4: a comma inside a number before ml, oz or fl belongs to the
number (x06, x07). F5: the plural tester and sample words join their singular (x08, x09).

Every row first removes the ENABLE_* variables as CK2b's _clean does, then imports app.services.kb_parse
INSIDE the test through _kp() (CK2a's LW1). The module exists at the base, so this file collects there, each
RED row (x01, x02, x04, x06, x08) fails there on its own first assertion, and each CONTROL row (x03, x05,
x07, x09) holds before and after. Fixtures are invented (the brand "Testhouse"; the names "Lantern", "Ember
Nine", "Quiet Harbour"; the codes "ZR", "TQ") and hold no word of a real house or shop. Every assert checks
a precomputed boolean and its message is the row and the assertion's number only, so a failure prints no
value.
"""
import importlib
import importlib.util
import os

MODULE = "app.services.kb_parse"
TH = "Testhouse"  # invented brand
QH_MEN_KEY = "fragrances|testhouse|quiet-harbour|EDT|men"


def _kp():
    """The module, imported inside the row (LW1): a missing module is an AssertionError naming it;
    every other error goes through."""
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "app/services/kb_parse.py is missing (CK2b not built)"
    return importlib.import_module(MODULE)


def _clean(monkeypatch):
    """Every ENABLE_* variable removed for this row (monkeypatch restores them after it)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _p(kp, title):
    return kp.parse_listing(TH, title)


def _key(kp, title):
    return kp.store_product_key(kp.parse_listing(TH, title))


def _apart(*keys):
    """True when every key is a str and no two of them are equal."""
    return all(isinstance(k, str) for k in keys) and len(set(keys)) == len(keys)


# ---------------------------------------------------------------------------
# F3a: N8 drops only the words of the frozen filler list
# ---------------------------------------------------------------------------


def test_ck2b_x01_two_letter_codes_stay_in_the_core(monkeypatch):
    """RED: a two-letter code is no filler word, so it keeps its listing apart from the plain name."""
    _clean(monkeypatch)
    kp = _kp()
    ok = _apart(_key(kp, "Lantern ZR EDP"), _key(kp, "Lantern EDP"))
    assert ok, "x01.1"
    ok = _p(kp, "Lantern ZR EDP").name_core == ("lantern", "zr")
    assert ok, "x01.2"
    ok = _apart(_key(kp, "Lantern TQ Intense EDT"), _key(kp, "Lantern Intense EDT"))
    assert ok, "x01.3"
    ok = _p(kp, "Lantern TQ Intense EDT").name_core == ("lantern", "tq", "intense")
    assert ok, "x01.4"


def test_ck2b_x02_single_letters_stay_in_the_core(monkeypatch):
    """RED: a single letter outside the filler list stays; "i" now keys apart from "ii" and from none."""
    _clean(monkeypatch)
    kp = _kp()
    ok = _apart(_key(kp, "Lantern Q Intense EDT"), _key(kp, "Lantern Intense EDT"))
    assert ok, "x02.1"
    ok = _p(kp, "Lantern Q Intense EDT").name_core == ("lantern", "q", "intense")
    assert ok, "x02.2"
    ok = _apart(_key(kp, "Lantern I EDT"), _key(kp, "Lantern II EDT"), _key(kp, "Lantern EDT"))
    assert ok, "x02.3"


def test_ck2b_x03_filler_words_still_leave(monkeypatch):
    """CONTROL: the filler words still leave the core; digits, kept short words and numerals stay."""
    _clean(monkeypatch)
    kp = _kp()
    want = (
        ("Ember Nine by Night", ("ember", "nine", "night")),
        ("A Lantern in Bloom EDP", ("lantern", "bloom")),
        ("Lantern to Remember EDT", ("lantern", "remember")),
        ("Lantern EDT M", ("lantern",)),
        ("Lantern EDP 3 pc Set", ("lantern", "3", "set")),
        ("Lantern Nine 2 x 50ml", ("lantern", "nine", "2")),
        ("Lantern No 3 Le Soir IX", ("lantern", "no", "3", "le", "soir", "ix")),
    )
    for n, (title, core) in enumerate(want, 1):
        ok = _p(kp, title).name_core == core
        assert ok, "x03.%d" % n


# ---------------------------------------------------------------------------
# F3b: N5 removes an audience word or run only as a suffix
# ---------------------------------------------------------------------------


def test_ck2b_x04_an_audience_word_before_a_name_word_stays(monkeypatch):
    """RED: an audience word or run followed by a name word stays in the core (a run without "pour")."""
    _clean(monkeypatch)
    kp = _kp()
    a = _p(kp, "Lantern Homme Intense EDT")
    ok = a.name_core == ("lantern", "homme", "intense") and a.audience == "men"
    assert ok, "x04.1"
    b = _p(kp, "Lantern Intense for Men EDT")
    ok = b.name_core == ("lantern", "intense") and b.audience == "men"
    assert ok, "x04.2"
    ok = _apart(kp.store_product_key(a), kp.store_product_key(b))
    assert ok, "x04.3"
    c, d = _p(kp, "Testhouse Homme Intense EDT"), _p(kp, "Testhouse Intense for Men EDT")
    ok = (c.name_core == ("homme", "intense") and d.name_core == ("intense",)
          and _apart(kp.store_product_key(c), kp.store_product_key(d)))
    assert ok, "x04.4"
    e, f = _p(kp, "Lantern Femme Nuit EDP"), _p(kp, "Lantern Nuit for Women EDP")
    ok = (e.audience == "women" and f.audience == "women"
          and _apart(kp.store_product_key(e), kp.store_product_key(f)))
    assert ok, "x04.5"
    g = _p(kp, "Lantern Pour Homme Intense EDT")
    ok = g.name_core == ("lantern", "homme", "intense") and g.audience == "men"
    assert ok, "x04.6"


def test_ck2b_x05_an_audience_suffix_still_leaves(monkeypatch):
    """CONTROL: an audience suffix still leaves; a kept run drops its "pour" (one key with the plain word)."""
    _clean(monkeypatch)
    kp = _kp()
    titles = ("Quiet Harbour Homme EDT", "Quiet Harbour EDT for Men", "Quiet Harbour Pour Homme EDT Spray",
              "Quiet Harbour EDT (M)", "Quiet Harbour Men EDT Tester")
    ok = all(_key(kp, title) == QH_MEN_KEY for title in titles)
    assert ok, "x05.1"
    ok = _p(kp, "Testhouse Pour Homme EDT").name_core == ("homme",)
    assert ok, "x05.2"
    h = _p(kp, "Quiet Harbour Homme - Limited Edition EDT")
    ok = h.name_core == ("quiet", "harbour", "limited", "edition") and h.audience == "men"
    assert ok, "x05.3"
    one = _key(kp, "Lantern Pour Homme Intense EDT")
    ok = one is not None and one == _key(kp, "Lantern Homme Intense EDT")
    assert ok, "x05.4"


# ---------------------------------------------------------------------------
# F4: a comma inside a number before ml, oz or fl belongs to the number
# ---------------------------------------------------------------------------


def test_ck2b_x06_a_decimal_or_thousands_comma_before_a_unit(monkeypatch):
    """RED: the comma is read into the number, so the size is right and no digit stays in the core."""
    _clean(monkeypatch)
    kp = _kp()
    core = ("ember", "nine")
    a, b = _p(kp, "Ember Nine EDP 3,4 oz"), _p(kp, "Ember Nine EDP 3.4 oz")
    ka, kb = kp.store_product_key(a), kp.store_product_key(b)
    ok = (a.size_ml == 100 and a.name_core == core and ka is not None and ka == kb
          and kp.store_variant_key(ka, a) == kp.store_variant_key(kb, b))
    assert ok, "x06.1"
    c = _p(kp, "Ember Nine EDP 1,7oz")
    ok = c.size_ml == 50 and c.name_core == core
    assert ok, "x06.2"
    d = _p(kp, "Ember Nine EDP 7,5 ml")
    ok = d.size_ml is None and "size_decimal" in d.review and d.name_core == core
    assert ok, "x06.3"
    e = _p(kp, "Ember Nine EDP 3,4 fl oz")
    ok = e.size_ml == 100 and e.name_core == core
    assert ok, "x06.4"
    f = _p(kp, "Ember Nine EDP 1,000 ml")
    ok = f.size_ml == 1000 and f.name_core == core
    assert ok, "x06.5"


def test_ck2b_x07_other_commas_stay_separators(monkeypatch):
    """CONTROL: a comma with no unit after its number, outside a number, or after two digits stays."""
    _clean(monkeypatch)
    kp = _kp()
    ok = _p(kp, "Lantern 2,5 EDP").name_core == ("lantern", "2", "5")
    assert ok, "x07.1"
    a = _p(kp, "Ember Nine EDP, 100ml")
    ok = a.size_ml == 100 and a.name_core == ("ember", "nine")
    assert ok, "x07.2"
    b = _p(kp, "Ember Nine EDP 50ml,100ml")
    ok = b.size_ml is None and "size_many" in b.review
    assert ok, "x07.3"
    c = _p(kp, "Ember Nine EDP 50,100ml")
    ok = c.size_ml == 100 and c.name_core == ("ember", "nine", "50")
    assert ok, "x07.4"


# ---------------------------------------------------------------------------
# F5: the plurals of the tester and sample words join their singular
# ---------------------------------------------------------------------------


def test_ck2b_x08_plural_tester_and_sample_words(monkeypatch):
    """RED: testers, vials, decants, miniatures and minis give their singular's pack kind and leave the core."""
    _clean(monkeypatch)
    kp = _kp()
    core = ("ember", "nine")
    a = _p(kp, "Ember Nine EDP Testers")
    ok = a.pack_kind == "tester" and a.name_core == core
    assert ok, "x08.1"
    ka = kp.store_product_key(a)
    ok = ka is not None and ka == _key(kp, "Ember Nine EDP")
    assert ok, "x08.2"
    ok = kp.store_variant_key(ka, a) is None and "pack_waits" in a.review
    assert ok, "x08.3"
    ok = all(_p(kp, t).pack_kind == "decant_sample" and _p(kp, t).name_core == core
             for t in ("Ember Nine EDP Vials", "Ember Nine Decants"))
    assert ok, "x08.4"
    ok = all(_p(kp, t).pack_kind == "decant_sample" and _p(kp, t).name_core == core
             for t in ("Ember Nine EDP Miniatures", "Ember Nine Minis"))
    assert ok, "x08.5"


def test_ck2b_x09_singular_tester_sample_and_set_words(monkeypatch):
    """CONTROL: the singular tester, the sample words and the set words read as before."""
    _clean(monkeypatch)
    kp = _kp()
    a = _p(kp, "Ember Nine EDP Tester")
    ok = a.pack_kind == "tester" and a.name_core == ("ember", "nine")
    assert ok, "x09.1"
    ok = _p(kp, "Ember Nine EDP Samples").pack_kind == "decant_sample"
    assert ok, "x09.2"
    b = _p(kp, "Ember Nine Gift Set")
    ok = b.pack_kind == "set" and b.name_core == ("ember", "nine", "gift", "set")
    assert ok, "x09.3"
