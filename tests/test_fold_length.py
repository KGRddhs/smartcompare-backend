"""FOLD-LENGTH: the length of a text is bounded before it is folded.

The two folds of a product's name, price_service._fold_identity and zyte_service._fold,
read the first 1,024 characters of a text, as many as the link compare keeps of a page's
name. response_builder._rt_fold and search_normalizer._prefold read the first 4,096, as
category_gate.normalize does. What reaches the fold of a text of at most that many
characters is what reached it before. The texts are those of
tests/test_link_bound_text_length.py.

Every name here is invented; no network; the file is plain ASCII.
"""

from __future__ import annotations

import unicodedata

import pytest

from app.services import category_gate as gate
from app.services import price_service as ps
from app.services import response_builder as rb
from app.services import search_normalizer as sn
from app.services import url_extraction_service as ues
from app.services import zyte_service as zs
from tests.test_link_bound_text_length import (
    ACUTE,
    AR_AMBER,
    FOLD_MAX,
    LIGATURE,
    LONG_UNITS,
    PAGE_MAX,
    _invented_texts,
    _lexicon_texts,
    _numbered,
    _seeded_texts,
)

SIGNS = "".join(chr(code) for code in (0x2122, 0x00AE, 0x00A9))


def _identity_input(text):
    """What _fold_identity hands to its fold: no trade signs, "+" as a word, small letters."""
    for sign in SIGNS:
        text = text.replace(sign, "")
    return text.replace("+", " plus ").lower()


# name -> (module, function, what the function hands to its fold, characters it reads)
FOLDS = {
    "price": (ps, "_fold_identity", _identity_input, PAGE_MAX),
    "render": (zs, "_fold", str.lower, PAGE_MAX),
    "result": (rb, "_rt_fold", str, FOLD_MAX),
    "search": (sn, "_prefold", str, FOLD_MAX),
}


@pytest.fixture(params=sorted(FOLDS))
def fold(request, monkeypatch):
    """(the function, what it hands to its fold, its bound, what its fold received)."""
    module, name, handed_over, bound = FOLDS[request.param]
    seen = []

    class Recording:
        def __getattr__(self, name):
            return getattr(unicodedata, name)

        def normalize(self, form, value):
            seen.append(value)
            return unicodedata.normalize(form, value)

    monkeypatch.setattr(module, "unicodedata", Recording())
    return getattr(module, name), handed_over, bound, seen


def test_the_bounds():
    names = [
        ues._PAGE_TEXT_MAX_CHARS,
        getattr(ps, "_FOLD_TEXT_MAX_CHARS", None),
        getattr(zs, "_FOLD_TEXT_MAX_CHARS", None),
    ]
    others = [gate.MAX_TEXT_CHARS, getattr(rb, "_RT_FOLD_MAX_CHARS", None)]
    assert (names, others) == ([PAGE_MAX] * 3, [FOLD_MAX] * 2)


@pytest.mark.parametrize("texts", [_lexicon_texts, _invented_texts, _seeded_texts])
def test_a_text_up_to_the_bound_reaches_the_fold_as_before(fold, texts):
    function, handed_over, bound, seen = fold
    for text in texts():
        text = text[:bound]
        function(text)
        assert seen.pop() == handed_over(text), ascii(text[:80])
        assert seen == []


@pytest.mark.parametrize("extra", [1, 2, 300])
@pytest.mark.parametrize("unit", sorted(LONG_UNITS) + ["dotted", "numbered", "signs"])
def test_a_longer_text_folds_as_its_first_characters(fold, unit, extra):
    function, handed_over, bound, seen = fold
    size = bound + extra
    units = dict(LONG_UNITS, signs="a+" + SIGNS, dotted=chr(0x0130) + "a")
    text = _numbered(size) if unit == "numbered" else (units[unit] * size)[:size]
    got = function(text)
    assert seen == [handed_over(text[:bound])]
    assert got == function(text[:bound])


def test_the_last_character_up_to_the_bound_is_read_and_the_next_is_not(fold):
    function, _handed_over, bound, _seen = fold
    whole = "a" * (bound - 1) + "b"
    assert function(whole) == function(whole + "c") == whole


def test_a_text_of_ligatures_is_read_to_its_end(fold):
    function, _handed_over, bound, _seen = fold
    assert function(LIGATURE * (bound - 1) + "b").endswith("b")


def test_a_cut_among_the_accents_of_a_letter_keeps_the_letter(fold):
    function, _handed_over, bound, _seen = fold
    text = "amber " * (bound // 6) + "e" + ACUTE * 6 + " rose"
    assert text[bound - 1] == text[bound] == ACUTE, "the bound is among them"
    assert function(text) == function(text[:bound])
    assert "rose" not in function(text)


@pytest.mark.parametrize("value", ["", None])
def test_no_text_folds_to_nothing(value):
    assert ps._fold_identity(value) == zs._fold(value) == rb._rt_fold(value) == ""
    assert sn.search_tokens(value) == []


@pytest.mark.parametrize("value", [7, 7.5, True, b"amber", ["amber"]])
def test_a_value_that_is_no_text_folds_to_nothing_where_it_did(value):
    assert rb._rt_fold(value) == ""
    assert sn.search_tokens(value) == []


# ---------------------------------------------------------------------------
# through the functions that read the fold
# ---------------------------------------------------------------------------
HOUSE = "verlanne"
FAR = "x1 " * 1500


@pytest.fixture
def known_house(monkeypatch):
    monkeypatch.setattr(ps, "exact_gate_enabled", lambda: True)
    monkeypatch.setattr(ps, "_MANUFACTURER_NOISE", {HOUSE})
    monkeypatch.setattr(ps, "_category_padding", lambda category: {HOUSE})


@pytest.mark.parametrize("place", ["brand", "title"])
def test_the_house_of_a_text_counts_up_to_the_bound(known_house, place):
    def ok(text):
        brand, title = (text, "") if place == "brand" else ("", text)
        return ps._brand_evidence_ok(
            "Verlanne Noir", title, candidate_brand=brand, category="fashion"
        )

    assert ok("Verlanne " + "word " * 900) is True
    assert len(FAR) > FOLD_MAX
    assert ok(FAR + "Verlanne") is False


# eight characters each: both bounds fall between two words
AMBERED = "ambered "
VERLANE = "Verlane "


def test_the_words_of_a_name_count_up_to_the_bound():
    assert zs._identity_tokens(AMBERED * 600 + "noir") == {"ambered"}
    assert zs._identity_tokens("noir    " + AMBERED * 600) == {"ambered", "noir"}
    assert zs._name_is_brand_string(VERLANE * 600 + "Noir", "Verlane") is True
    assert zs._name_is_brand_string("Noir    " + VERLANE * 600, "Verlane") is False


def test_the_words_of_a_result_text_count_up_to_the_bound():
    assert rb._rt_words(AMBERED * 600 + "noir") == {"ambered"}
    assert rb._rt_words(AR_AMBER + "    " + AMBERED * 600 + "noir") == {
        AR_AMBER,
        "ambered",
    }


def test_the_search_words_of_a_text_count_up_to_the_bound():
    dropped = chr(0x0621)
    assert sn.search_tokens(dropped * FOLD_MAX + "amber") == []
    assert sn.search_tokens(dropped * (FOLD_MAX - 5) + "amber") == ["amber"]
