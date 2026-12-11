"""The feed walker's Woo brand attribute: the other-house test also reads printed spellings, and a
term carrying an invisible mark waits (frozen rows: two fail before the change, the pins pass before
and after it).

Contract, with ENABLE_FEED_WALKER_WOO_BRAND_ATTR on (the house idiom, read once per Woo host walk):
  * a brand attribute term that resolves waits ``brand_attr_conflict`` when the title names another
    house only in a printed spelling: an accent, an ampersand, an HTML entity as the Store API sends
    it, or an Arabic-script spelling. The title and every house of the lexicon (its Arabic-script
    spellings included) and of the price service's fragrance brand keywords are compared in one
    broad form: entities unescaped, Latin accents stripped, ``&`` read as ``and``, casefolded, every
    run of punctuation or whitespace as one space, the word ``and`` dropped. A house found there as
    whole words that is not the term's own house (the same broad form, or contained in it, or
    containing it) is another house. Today's other-house test stays as it is: either test makes the
    product wait;
  * a term holding a format or control character (Unicode category Cf or Cc) anywhere waits
    ``brand_attr_unresolved`` before it is resolved;
  * both changes only narrow: a term resolves as today, every product that waits today still waits
    with the same reason, and no product that waits today is accepted;
  * with the switch off the walk is today's walk.
Today each product of the two failing rows is stored under its term, so each fails on its count
assertion. Hermetic: the walker rig, the synthetic example.com hosts, the folds and the readers of
the frozen brand attribute rows, reused by import; every non-ASCII character is built with chr().
"""
import html
import json
import logging
import re
import unicodedata
from pathlib import Path

import pytest

from tests import test_s81_d09_feed_walker as d09
from tests import test_wb_woo_brand_attr as rows

ROOT = Path(__file__).resolve().parents[1]
WOO_A = rows.WOO_A
T = rows.T
ARABIC_BLOCKS = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
E_ACUTE, E_GRAVE, O_CIRCUMFLEX = chr(0xE9), chr(0xE8), chr(0xF4)
#: Chanel as data/fragrance_lexicon.json spells it in Arabic script
CHANEL_AR = "".join(chr(c) for c in (0x0634, 0x0627, 0x0646, 0x064A, 0x0644))
#: invisible marks: left-to-right mark, zero width space, byte order mark, soft hyphen (Cf); bell (Cc)
LRM, ZWSP, BOM, SHY, BEL = chr(0x200E), chr(0x200B), chr(0xFEFF), chr(0x00AD), chr(0x07)

#: (term, title): each term resolves today; each title names ANOTHER house only in a printed spelling
#: (the lexicon writes chloe, dolce gabbana and viktor rolf; the last title names Chanel in Arabic script)
PRINTED = (
    ("Dior", "Chlo" + E_ACUTE + " Nomade Eau de Parfum 75ml"),
    ("Versace", "Dolce & Gabbana Light Blue Eau de Toilette 100ml"),
    ("Lancome", "Viktor &amp; Rolf Flowerbomb Eau de Parfum 100ml"),
    ("Armani", "Dolce &amp; Gabbana The One Eau de Parfum 100ml"),
    ("Kayali", CHANEL_AR + " Amber Veil Eau de Toilette 75ml"),
)
#: (term, title): each term resolves today and carries one Cf or Cc character (at an end, or between words)
MARKED = (
    (LRM + "Dior", T["cedar"]),
    ("Lattafa" + ZWSP, T["iris"]),
    (BOM + "Rasasi", T["saffron"]),
    ("Tom" + SHY + "Ford", T["oud"]),
    ("Kayali" + BEL, T["musk"]),
)
#: (term, title): the title names a different house of the list that shares a word with the term's house
SHARED_WORD = (
    ("Swiss Arabian", "Arabian Oud Amber Veil Eau de Parfum 100ml"),
    ("Maison Francis Kurkdjian", "Maison Margiela Jazz Club Eau de Toilette 100ml"),
    ("Abdul Samad Al Qurashi", "Al Haramain Amber Oud Eau de Parfum 100ml"),
)
#: (term, title): a keywords-only term under a title naming a lexicon-only house, and the reverse
TWO_SOURCES = (
    ("Armani", "Kayali Vanilla Amber Eau de Parfum 100ml"),
    ("Kayali", rows.T_ARMANI),
)
#: (term, title, reason): products that wait today and must keep that reason
STAY = (
    ("Hermes", "Herm" + E_GRAVE + "s Un Jardin Eau de Toilette 100ml", "conflict"),
    ("Lancome", "Lanc" + O_CIRCUMFLEX + "me Idole Eau de Parfum 50ml", "conflict"),
    ("Dolce &amp; Gabbana", T["plum"], "unresolved"),
    ("Dolce & Gabbana", T["jasmine"], "unresolved"),
    ("Chlo" + E_ACUTE, T["ivory"], "unresolved"),
    ("Christian Dior", T["golden"], "unresolved"),
)
TITLES = tuple(title for group in (PRINTED, MARKED, SHARED_WORD, TWO_SOURCES) for _term, title in group) + tuple(
    title for _term, title, _reason in STAY)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    rows._clean_env(monkeypatch)
    yield


def _arabic(text):
    return any(lo <= ord(ch) <= hi for ch in text for lo, hi in ARABIC_BLOCKS)


def _broad(text):
    """The broad form: entities unescaped, Latin combining marks stripped (NFKC, NFKD, U+0300..U+036F
    dropped, NFKC), ``&`` read as ``and``, casefolded, every run of punctuation or whitespace one
    space, the word ``and`` dropped."""
    text = html.unescape(text)
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    text = unicodedata.normalize("NFKC", "".join(ch for ch in text if not 0x0300 <= ord(ch) <= 0x036F))
    text = re.sub(r"[\W_]+", " ", text.casefold().replace("&", " and "))
    return " ".join(word for word in text.split() if word != "and")


def _run_in(words, parts):
    n = len(parts)
    return n > 0 and any(words[i:i + n] == parts for i in range(len(words) - n + 1))


def _others(term, title, wide):
    """The houses of ``wide`` the broad title names as whole words that are not the term's own house."""
    own = _broad(term).split()
    words = _broad(title).split()
    return {h for h in wide if _run_in(words, h.split()) and not _run_in(h.split(), own)
            and not _run_in(own, h.split())}


def _products(pairs):
    """One Store API product per (term, title), brands field empty, the term in a pa_brand taxonomy
    attribute (odd numbers) or in a local attribute named Brand (even numbers)."""
    out = []
    for n, (term, title) in enumerate(pairs, 1):
        attr = rows._pa_brand(term) if n % 2 else rows._att("Brand", [term])
        out.append(rows._woo(WOO_A, n, title, attributes=[attr]))
    return out


def _all_pairs():
    return list(PRINTED + MARKED + SHARED_WORD + TWO_SOURCES) + [(term, title) for term, title, _r in STAY]


# ---------------------------------------------------------------------------
# rows that fail before the change (2 ids)
# ---------------------------------------------------------------------------

def test_attr_r1_printed_spelling_of_another_house_waits_conflict(monkeypatch, tmp_path):
    """Each title names another house only in a printed spelling (an accent, an ampersand, an HTML
    entity, an Arabic-script spelling): each product waits as a conflict and nothing is stored.
    Today each is stored under its term (no house of today's scan is named)."""
    rig, rep, _ = rows._walk(monkeypatch, tmp_path, *rows._one_woo(WOO_A, _products(PRINTED)))
    rows._waited(rep, rig, WOO_A, "conflict", len(PRINTED))


def test_attr_r2_invisible_mark_in_the_term_waits_unresolved(monkeypatch, tmp_path):
    """A term with a left-to-right mark, a zero width space, a byte order mark, a soft hyphen or a
    control character waits unresolved and nothing is stored. Today each term resolves (the fold
    reads the mark as a separator) and the product is stored under the marked text."""
    rig, rep, _ = rows._walk(monkeypatch, tmp_path, *rows._one_woo(WOO_A, _products(MARKED)))
    rows._waited(rep, rig, WOO_A, "unresolved", len(MARKED))


# ---------------------------------------------------------------------------
# pins (pass before and after the change)
# ---------------------------------------------------------------------------

def test_attr_p1_word_sharing_houses_wait_conflict(monkeypatch, tmp_path):
    """A title naming a different house of the list that shares a word with the term's house (Arabian
    Oud under Swiss Arabian, Maison Margiela under Maison Francis Kurkdjian, Al Haramain under Abdul
    Samad Al Qurashi) waits as a conflict: sharing a word is not containment."""
    rig, rep, _ = rows._walk(monkeypatch, tmp_path, *rows._one_woo(WOO_A, _products(SHARED_WORD)))
    rows._waited(rep, rig, WOO_A, "conflict", len(SHARED_WORD))


def test_attr_p2_both_house_sources_are_scanned(monkeypatch, tmp_path):
    """The other-house scan reads both sources: a lexicon-only house in the title under a keywords-only
    term, and a keywords-only house in the title under a lexicon-only term, each wait as a conflict."""
    rig, rep, _ = rows._walk(monkeypatch, tmp_path, *rows._one_woo(WOO_A, _products(TWO_SOURCES)))
    rows._waited(rep, rig, WOO_A, "conflict", len(TWO_SOURCES))


def test_attr_p3_todays_waits_stay_waits(monkeypatch, tmp_path):
    """Products that wait today keep their reason: a term under a title spelling the same house with an
    accent the list also holds (Hermes under Herm-e-grave-s, Lancome under Lanc-o-circumflex-me) stays a
    conflict; an escaped, an ampersand, an accented and a longer spelling of a house stay unresolved
    (a term resolves as today). Nothing is stored."""
    pairs = [(term, title) for term, title, _reason in STAY]
    rig, rep, _ = rows._walk(monkeypatch, tmp_path, *rows._one_woo(WOO_A, _products(pairs)))
    h = rows._host(rep, WOO_A)
    want = {"conflict": sum(1 for s in STAY if s[2] == "conflict"),
            "unresolved": sum(1 for s in STAY if s[2] == "unresolved")}
    assert h["reason"] == "ok"
    assert rows._attr_counts(h["counts"]) == rows._want(wait=len(STAY), **want), h["counts"]
    assert h["counts"].get("no_brand") == len(STAY)
    assert (h["kept"], h["offers"]) == (0, 0)
    assert rows._kb_writes(rig) == [], "a waiting product was stored"


def test_attr_p4_off_identity_with_these_inputs(monkeypatch, tmp_path, caplog):
    """Switch unset, every product of this file in one Woo host walk: today's walk exactly (each product
    counted no_brand, nothing stored, today's per-host line, no line of the brand attribute)."""
    _common, fw = d09._mods()
    prefix = d09._attr(fw, "PREFIX")
    pairs = _all_pairs()
    n = len(pairs)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep, _ = rows._walk(monkeypatch, tmp_path, *rows._one_woo(WOO_A, _products(pairs)), switch=None)
    h = rows._host(rep, WOO_A)
    assert (h["reason"], h["pages"], h["products"], h["kept"], h["offers"], h["counts"], h["samples"]) == (
        "ok", 1, n, 0, 0, {"no_brand": n}, [])
    assert rows._kb_writes(rig) == []
    msgs = [r.getMessage() for r in caplog.records[start:] if r.name in rows.G2_LOGGERS]
    assert not [m for m in msgs if "attr" in m or rows._six(m) is not None]
    assert [m for m in msgs if rows._names_host(m, WOO_A)] == [
        "%s host=%s reason=ok pages=1 products=%d kept=0 offers=0 no_brand=%d no_jsonld=0 multi_offer=0 non_fragrance=0 counterfeit=0 accessory=0 variable_spread=0 no_identity=0 refused_product=0 no_variant=0 no_price=0 price_disagrees=0 off_host=0 refused_row=0 page_cap=0" % (prefix, WOO_A, n, n)]


def test_attr_p5_premises():
    """The premises of the rows over the house list (the lexicon's houses and the fragrance brand
    keywords): today's fold and scan, the broad form, the marks' categories and the guards."""
    from app.services import price_service as ps
    from scripts import seed_spec_spine as ssp

    raw = json.loads((ROOT / "data" / "fragrance_lexicon.json").read_text(encoding="utf-8"))["fragrance"]["houses"]
    lex, kw = rows._sources()
    narrow = {h for h in lex | kw if h and not _arabic(h)}
    wide = {_broad(h) for h in list(raw) + list(ps.FRAGRANCE_BRAND_KEYWORDS)} - {""}
    assert _broad(CHANEL_AR) in wide and CHANEL_AR in raw
    for term, title in PRINTED:
        assert rows._fold(term) in narrow, "a printed-spelling row's term does not resolve today: %r" % term
        assert rows._named(title, narrow) == set(), "today's scan already names a house: %s" % ascii(title)
        assert _others(term, title, wide), "the broad form names no other house: %s" % ascii(title)
    for term, title in MARKED:
        marks = [ch for ch in term if unicodedata.category(ch) in ("Cf", "Cc")]
        assert len(marks) == 1 and rows._fold(term) in narrow, ascii(term)
        assert rows._named(title, narrow) == set(), title
    for term, title in SHARED_WORD:
        own = rows._fold(term)
        (other,) = rows._named(title, narrow)
        assert own in narrow and other != own and set(own.split()) & set(other.split()), (term, other)
        assert not _run_in(own.split(), other.split()) and not _run_in(other.split(), own.split()), term
    assert "kayali" in lex and "kayali" not in kw and "armani" in kw and "armani" not in lex
    for term, title in TWO_SOURCES:
        (other,) = rows._named(title, narrow)
        assert rows._fold(term) in narrow and other != rows._fold(term), term
    for term, title, reason in STAY:
        if reason == "conflict":
            (other,) = rows._named(title, narrow)
            assert rows._fold(term) in narrow and other != rows._fold(term), term
            assert _broad(other) == _broad(term), "the broad form alone would not see this conflict: %s" % term
        else:
            assert rows._fold(term) not in narrow, "a term expected to wait unresolved resolves: %s" % ascii(term)
    for title in TITLES:
        assert ssp._has_fragrance_signal(title), ascii(title)
        assert not ps.is_counterfeit_listing(title), ascii(title)
        assert not ps.is_accessory_for_category(title, "fragrances"), ascii(title)
