"""CK2b-P2-2: rows z01 to z04 of SPEC_CK2b-P2-2 (CONTROL rows that pin the relay's rulings on the parser: no
house fold, the title only, no Arabic key).

z01: the brand keeps its whole house in the key, also when it holds a connector or a padding word, and the
key prefix holds the house and the core. z02: parse_listing, store_product_key and store_key_prefix take no
stored value (their parameter lists). z03: no audience is read from the brand. z04: a letter of the Arabic
Supplement or Extended-A block gives no key.

Every row first removes the ENABLE_* variables as CK2b's _clean does, then imports app.services.kb_parse
INSIDE the test through _kp() (CK2a's LW1). Each row is a CONTROL row: it holds at the base and fails under a
change to the parser that would reverse a ruling. Fixtures are invented (the brands "Testhouse", "Parfums de
Testhouse", "Testhouse Perfumes", "Testhouse Homme"; the name "Ember Nine") and hold no word of a real house
or shop. Every assert checks a precomputed boolean and its message is the row and the assertion's number
only, so a failure prints no value.
"""
import importlib
import importlib.util
import inspect
import os

MODULE = "app.services.kb_parse"
TH = "Testhouse"  # invented brand
PARAMS = ["brand", "title", "variant_text", "variant_count", "copy_text"]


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


def _p(kp, brand, title):
    return kp.parse_listing(brand, title)


def _key(kp, brand, title):
    return kp.store_product_key(kp.parse_listing(brand, title))


def test_ck2b_z01_brand_keeps_its_whole_house(monkeypatch):
    """CONTROL (no house fold): a brand with a connector word or a padding word keeps every word in its house
    part; the key prefix is the category, the house and the core."""
    _clean(monkeypatch)
    kp = _kp()
    ok = _key(kp, "Parfums de Testhouse", "Testhouse Ember Nine EDP") == "fragrances|de+parfums+testhouse|ember-nine|EDP|-"
    assert ok, "z01.1"
    ok = _key(kp, "Testhouse Perfumes", "Ember Nine EDP") == "fragrances|perfumes+testhouse|ember-nine|EDP|-"
    assert ok, "z01.2"
    ok = kp.store_key_prefix(_p(kp, "Parfums de Testhouse", "Testhouse Ember Nine EDP")) == "fragrances|de+parfums+testhouse|ember-nine"
    assert ok, "z01.3"


def test_ck2b_z02_parser_takes_no_stored_value(monkeypatch):
    """CONTROL (the title only): the parser and the two key helpers take no stored value."""
    _clean(monkeypatch)
    kp = _kp()
    ok = list(inspect.signature(kp.parse_listing).parameters) == PARAMS
    assert ok, "z02.1"
    ok = list(inspect.signature(kp.store_product_key).parameters) == ["parsed"]
    assert ok, "z02.2"
    ok = list(inspect.signature(kp.store_key_prefix).parameters) == ["parsed"]
    assert ok, "z02.3"


def test_ck2b_z03_no_audience_from_the_brand(monkeypatch):
    """CONTROL (the title only): an audience word in the brand gives no audience; it stays in the house."""
    _clean(monkeypatch)
    kp = _kp()
    p = _p(kp, "Testhouse Homme", "Ember Nine EDP")
    ok = p.audience is None and "audience_unknown" in p.review
    assert ok, "z03.1"
    ok = kp.store_product_key(p) == "fragrances|homme+testhouse|ember-nine|EDP|-"
    assert ok, "z03.2"


def test_ck2b_z04_arabic_supplement_letters_give_no_key(monkeypatch):
    """CONTROL (no Arabic key): letters of the Arabic Supplement and Extended-A blocks, in the title or in the
    brand, give no key, with the reason non_latin_title."""
    _clean(monkeypatch)
    kp = _kp()
    for n, (brand, title) in enumerate(((TH, "\U00000750\U00000767 Nine EDP"),
                                        (TH + " \U000008a8\U000008a9", "Ember Nine EDP"))):
        p = _p(kp, brand, title)
        ok = not p.ok and p.reason == "non_latin_title"
        assert ok, "z04.%d" % (n + 1)
