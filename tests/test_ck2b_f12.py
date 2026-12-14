"""CK2b-F12: rows y01 to y07 of SPEC_CK2b-F12 section 5.1 (the parser's fix round F1 and F2, ruling 108).

F2: the house's short run (the brand's words with padding, city and trade words trimmed from its two ends,
and one connector word next to a trimmed end) leaves the title only at its start or directly after "by"
(y01; controls y06, y07). F1: a maker that is the short run or the house by initials is no copy (y02, y03), and
the doubt test reads the short run (y02); "replica" or "homage" directly after the house at the title's start
is the house's own line (y04); every other copy word, and a maker that is not the house, stays a copy (y05).

Every row first removes the ENABLE_* variables as CK2b's _clean does, then imports app.services.kb_parse
INSIDE the test through _kp() (CK2a's LW1). The module exists at the base, so this file collects there, each
RED row (y01 to y04) fails there on its own first assertion, and each CONTROL row (y05 to y07) holds before
and after. Fixtures are invented (the brands "Testhouse", "Testhouse Paris", "Maison Testhouse", "Parfums de
Testhouse", "TQ", "Testhouse Quarry", "Testhouse Quarry Paris", "Testhouse Oud", "Maison Paris", "Zq Paris",
"Testnoir Paris", "Homage Testhouse", "Tqxyz", "Maison Testmusk"; the makers "Testoil Works", "T",
"Testhouse Quarry Xeno Yarrow Zinc", "Testoil Testmusk" and "Testmusk Testoil"; the names "Ember Nine",
"Ondrel", "Noir") and hold no word of a real house or shop. Every assert checks a precomputed boolean and
its message is the row and the assertion's number only, so a failure prints no value.
"""
import importlib
import importlib.util
import os

MODULE = "app.services.kb_parse"
TH = "Testhouse"  # invented brand
TP = "Testhouse Paris"  # invented brand with a city word at its end
EN_DASH = "\U00002013"
EN_KEY = "fragrances|paris+testhouse|ember-nine|EDP|-"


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


def _by(name, maker):
    """A title whose maker stands after a strong separator: "<name>" + EN_DASH + " by <maker>"."""
    return name + EN_DASH + " by " + maker


# ---------------------------------------------------------------------------
# RED rows (each fails at the base on its own first assertion)
# ---------------------------------------------------------------------------


def test_ck2b_y01_short_run_leaves_at_the_start_and_after_by(monkeypatch):
    """RED F2: the house's short run leaves the title at its start and after "by", so the three titles of
    one product give one key under a brand with a city or trade word; after a "by" and its short run
    leave, the kept tokens are marks only again, so a second short run there leaves too (y01.6)."""
    _clean(monkeypatch)
    kp = _kp()
    ok = _p(kp, TP, "Testhouse Ember Nine EDP").name_core == ("ember", "nine")
    assert ok, "y01.1"
    ok = _p(kp, TP, "Ember Nine EDP by Testhouse").name_core == ("ember", "nine")
    assert ok, "y01.2"
    keys = [_key(kp, TP, t) for t in ("Testhouse Ember Nine EDP", "Ember Nine EDP by Testhouse", "Ember Nine EDP")]
    ok = keys == [EN_KEY, EN_KEY, EN_KEY]
    assert ok, "y01.3"
    ok = _key(kp, "Maison Testhouse", "Testhouse Ember Nine EDP") == "fragrances|maison+testhouse|ember-nine|EDP|-"
    assert ok, "y01.4"
    ok = _p(kp, "Parfums de Testhouse", "Testhouse Ember Nine EDP").name_core == ("ember", "nine")
    assert ok, "y01.5"
    f = _p(kp, TP, "(by Testhouse) Testhouse Ember EDP")
    ok = f.copy_signal is None and f.name_core == ("ember",)
    assert ok, "y01.6"


def test_ck2b_y02_short_run_is_a_house_phrase_for_n2(monkeypatch):
    """RED F1: a maker that is the house's short run is no copy, in the title and in copy_text, also with
    a concentration and size tail after it (y02.9); a "by" elsewhere in a title that names the house by
    its short run gives copy_doubt."""
    _clean(monkeypatch)
    kp = _kp()
    a = _p(kp, TP, _by("Ember Nine EDP", "Testhouse"))
    ok = a.copy_signal is None
    assert ok, "y02.1"
    ok = a.copy_maker is None
    assert ok, "y02.2"
    ok = kp.store_product_key(a) == EN_KEY
    assert ok, "y02.3"
    ok = "copy_waits" not in a.review
    assert ok, "y02.4"
    d = _p(kp, TP, "Ember Nine by Night EDP by Testhouse")
    ok = d.copy_signal is None
    assert ok, "y02.5"
    ok = "copy_doubt" in d.review
    assert ok, "y02.6"
    ok = kp.store_product_key(d) == "fragrances|paris+testhouse|ember-nine-night|EDP|-"
    assert ok, "y02.7"
    e = kp.parse_listing(TP, "Ember Nine EDP", copy_text=_by("Ember Nine EDP", "Testhouse"))
    ok = e.copy_signal is None and kp.store_product_key(e) == EN_KEY
    assert ok, "y02.8"
    f = _p(kp, TP, _by("Ember Nine", "Testhouse EDP 100ml"))
    ok = f.copy_signal is None and kp.store_product_key(f) == EN_KEY
    assert ok, "y02.9"


def test_ck2b_y03_maker_by_initials_is_the_house(monkeypatch):
    """RED F1: a maker that is the house by initials (one word of two to four letters against two or more
    words, the maker's trim, concentration, unit, number and size tail cut) is no copy; the long name stays
    in the core (L3)."""
    _clean(monkeypatch)
    kp = _kp()
    a = _p(kp, "TQ", _by("Ember Nine EDP", "Testhouse Quarry"))
    ok = a.copy_signal is None
    assert ok, "y03.1"
    ok = kp.store_product_key(a) is not None
    assert ok, "y03.2"
    ok = a.name_core == ("ember", "nine", "testhouse", "quarry")
    assert ok, "y03.3"
    b = _p(kp, "TQ", _by("Ember Nine", "Testhouse Quarry EDP 100ml"))
    ok = b.copy_signal is None
    assert ok, "y03.4"
    ok = kp.store_product_key(b) is not None
    assert ok, "y03.5"
    ok = _p(kp, "TQ", _by("Ember Nine", "Testhouse Quarry Parfums")).copy_signal is None
    assert ok, "y03.6"
    c = _p(kp, "Testhouse Quarry", _by("Ember Nine EDP", "TQ"))
    ok = c.copy_signal is None
    assert ok, "y03.7"
    ok = c.name_core == ("ember", "nine", "tq")
    assert ok, "y03.8"
    ok = _p(kp, "Testhouse Quarry Paris", _by("Ember Nine EDP", "TQ")).copy_signal is None
    assert ok, "y03.9"


def test_ck2b_y04_replica_or_homage_after_the_house_is_its_own_line(monkeypatch):
    """RED F1: "replica" or "homage" directly after the house at the title's start names the house's own
    line: no copy signal, and the word stays in the core."""
    _clean(monkeypatch)
    kp = _kp()
    a = _p(kp, TH, "Testhouse Replica Ondrel EDT")
    ok = a.copy_signal is None
    assert ok, "y04.1"
    ok = kp.store_product_key(a) == "fragrances|testhouse|replica-ondrel|EDT|-"
    assert ok, "y04.2"
    b = _p(kp, TH, "Testhouse Homage Noir EDP")
    ok = b.copy_signal is None
    assert ok, "y04.3"
    ok = b.name_core == ("homage", "noir")
    assert ok, "y04.4"
    c = _p(kp, TP, "Testhouse Replica Ondrel EDT")
    ok = c.copy_signal is None
    assert ok, "y04.5"
    ok = c.name_core == ("replica", "ondrel")
    assert ok, "y04.6"


# ---------------------------------------------------------------------------
# CONTROL rows (green at the base and after the build)
# ---------------------------------------------------------------------------


def test_ck2b_y05_other_makers_and_copy_words_stay_copies(monkeypatch):
    """CONTROL F1: a maker that is not the house, a copy word not directly after the house at the start,
    "homage" inside a name (Q3), every other copy word after the house, a one-letter maker, a house whose
    own name holds a copy word (Q10), an own-line word standing twice, a five-letter maker against five
    words (the upper end of the initials bound), and a maker that holds the house's short run beside a word
    of its own (y05.18, y05.19) stay copies."""
    _clean(monkeypatch)
    kp = _kp()
    for n, brand in enumerate((TP, "TQ")):
        p = _p(kp, brand, _by("Ember Nine EDP", "Testoil Works"))
        ok = p.copy_signal == "maker" and p.copy_maker == "testoil works"
        assert ok, "y05.%d" % (1 + 3 * n)
        ok = kp.store_product_key(p) is None
        assert ok, "y05.%d" % (2 + 3 * n)
        ok = "copy_waits" in p.review
        assert ok, "y05.%d" % (3 + 3 * n)
    titles = ("Ember Nine Replica EDT", "Testhouse Ember Nine Replica EDT", "Ember Homage EDP",
              "Testhouse Inspired Ember Nine EDP", "Testhouse Dupe Ember Nine EDP")
    for n, title in enumerate(titles):
        ok = _p(kp, TH, title).copy_signal == "words"
        assert ok, "y05.%d" % (7 + n)
    t = _p(kp, "TQ", _by("Ember Nine EDP", "T"))
    ok = t.copy_signal == "maker" and t.copy_maker == "t"
    assert ok, "y05.12"
    ok = kp.store_product_key(t) is None
    assert ok, "y05.13"
    h = _p(kp, "Homage Testhouse", "Homage Testhouse Ember EDP")
    ok = h.copy_signal == "words"
    assert ok, "y05.14"
    ok = kp.store_product_key(h) is None
    assert ok, "y05.15"
    ok = _p(kp, TH, "Testhouse Replica Ondrel Replica EDT").copy_signal == "words"
    assert ok, "y05.16"
    u = _p(kp, "Tqxyz", _by("Ember Nine EDP", "Testhouse Quarry Xeno Yarrow Zinc"))
    ok = u.copy_signal == "maker"
    assert ok, "y05.17"
    for n, maker in enumerate(("Testoil Testmusk", "Testmusk Testoil")):
        ok = _p(kp, "Maison Testmusk", _by("Ember Nine EDP", maker)).copy_signal == "maker"
        assert ok, "y05.%d" % (18 + n)


def test_ck2b_y06_brand_words_that_are_no_short_run_stay(monkeypatch):
    """CONTROL F2: a brand word standing alone that is not the short run, a city word written in the title, a
    brand trimmed to nothing and a short run under three letters stay in the core; the house part is
    unchanged."""
    _clean(monkeypatch)
    kp = _kp()
    ok = _p(kp, "Testhouse Oud", "Oud Ember EDP").name_core == ("oud", "ember")
    assert ok, "y06.1"
    ok = _p(kp, TP, "Ember Nine Paris EDP").name_core == ("ember", "nine", "paris")
    assert ok, "y06.2"
    ok = _p(kp, "Maison Paris", "Paris Ember EDP").name_core == ("paris", "ember")
    assert ok, "y06.3"
    ok = _p(kp, "Zq Paris", "Zq Ember EDP").name_core == ("zq", "ember")
    assert ok, "y06.4"
    ok = _p(kp, TP, "Ember Nine EDP").house_key == "paris+testhouse"
    assert ok, "y06.5"


def test_ck2b_y07_short_run_in_the_middle_stays(monkeypatch):
    """CONTROL F2: the short run in the middle of a title, and after a separator without "by" (L11), stays in
    the core (A4), so two products do not join."""
    _clean(monkeypatch)
    kp = _kp()
    ok = _p(kp, "Testnoir Paris", "Ember Testnoir EDP").name_core == ("ember", "testnoir")
    assert ok, "y07.1"
    ok = _p(kp, "Testnoir Paris", "Ember EDP").name_core == ("ember",)
    assert ok, "y07.2"
    a, b = _key(kp, "Testnoir Paris", "Ember Testnoir EDP"), _key(kp, "Testnoir Paris", "Ember EDP")
    ok = isinstance(a, str) and isinstance(b, str) and a != b
    assert ok, "y07.3"
    ok = _p(kp, TP, "Ember Nine" + EN_DASH + " Testhouse EDP").name_core == ("ember", "nine", "testhouse")
    assert ok, "y07.4"
