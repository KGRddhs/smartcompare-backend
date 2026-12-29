"""LINK-BOUND: the length of a text is bounded before it is folded.

category_gate.normalize folds the first MAX_TEXT_CHARS characters of a text. The link
compare keeps the first _PAGE_TEXT_MAX_CHARS characters of a page's title, name and brand
(of a longer one, after its outer blanks).
A text of at most that many characters gives what it gave before: the earlier body of
normalize stands below as the reference (_earlier_normalize; it changes together with the
folding rules), and the shaping step hands such a value on as the same object.

Every name here is invented; no network; the file is plain ASCII.
"""

from __future__ import annotations

import asyncio
import json
import random
import unicodedata
from pathlib import Path

import pytest

from app.services import category_gate as gate
from app.services import url_extraction_service as ues

FOLD_MAX = 4096
PAGE_MAX = 1024
ROOT = Path(__file__).resolve().parents[1]
RETAILER = {"name": "Example Shop", "currency": "BHD", "key": "generic"}
URL = "https://shop.example.test/products/verlanne-noir"


def _cps(*codes):
    return "".join(chr(code) for code in codes)


ACUTE = chr(0x0301)
AR_THE_SCENT = _cps(0x0627, 0x0644, 0x0639, 0x0637, 0x0631)
AR_AMBER = _cps(0x0639, 0x0646, 0x0628, 0x0631)
LIGATURE = chr(0xFDFA)


def _earlier_normalize(text):
    """The body of normalize before the length of its text was bounded."""
    if not isinstance(text, str) or not text:
        return []
    folded = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    folded = "".join(ch for ch in folded if not 0x0300 <= ord(ch) <= 0x036F)
    folded = unicodedata.normalize("NFKC", folded).casefold()
    chars = []
    for ch in folded:
        cp = ord(ch)
        if cp in gate._AR_DROP:
            continue
        cp = gate._AR_FOLD.get(cp, cp)
        cp = gate._DIGIT_FOLD.get(cp, cp)
        ch = chr(cp)
        kind = unicodedata.category(ch)[0]
        if kind in ("L", "N"):
            chars.append(ch)
        elif kind == "M":
            continue
        else:
            chars.append(" ")
    return [gate._strip_article(token) for token in "".join(chars).split()]


def _numbered(length):
    """A plain text of exactly ``length`` characters in which every place reads differently."""
    parts, size, index = [], 0, 0
    while size < length:
        part = f"word{index} "
        parts.append(part)
        size += len(part)
        index += 1
    text = "".join(parts)[:length]
    return text[:-1] + "x" if text.endswith(" ") else text


def _arabic(length):
    """An Arabic text of exactly ``length`` characters, no blank at its ends."""
    text = ((AR_THE_SCENT + " " + AR_AMBER + " ") * length)[:length]
    return text[:-1] + AR_AMBER[-1] if text.endswith(" ") else text


# ---------------------------------------------------------------------------
# normalize: a longer text
# ---------------------------------------------------------------------------
LONG_UNITS = {
    "words": "amber7 rose ",
    "arabic": AR_THE_SCENT + " " + AR_AMBER + " ",
    "accents": "e" + ACUTE,
    "ligatures": LIGATURE,
}


def test_the_bound_of_a_folded_text():
    assert getattr(gate, "MAX_TEXT_CHARS", None) == FOLD_MAX


@pytest.mark.parametrize("extra", [2, 6000])
@pytest.mark.parametrize("unit", sorted(LONG_UNITS))
def test_a_longer_text_folds_as_its_first_characters(unit, extra):
    size = FOLD_MAX + extra
    text = (LONG_UNITS[unit] * size)[:size]
    assert gate.normalize(text) == _earlier_normalize(text[:FOLD_MAX])


def test_the_bound_counts_the_characters_of_the_text_itself(monkeypatch):
    seen = []

    class Recording:
        def __getattr__(self, name):
            return getattr(unicodedata, name)

        def normalize(self, form, value):
            seen.append(value)
            return unicodedata.normalize(form, value)

    monkeypatch.setattr(gate, "unicodedata", Recording())
    text = _numbered(FOLD_MAX * 3)
    gate.normalize(text)
    assert seen, "normalize no longer folds through unicodedata.normalize"
    assert seen[0] == text[:FOLD_MAX]


# ---------------------------------------------------------------------------
# normalize: a text up to the bound
# ---------------------------------------------------------------------------
def _lexicon_texts():
    found = []

    def walk(node):
        if isinstance(node, str):
            found.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(
        json.loads(
            (ROOT / "data" / "fragrance_lexicon.json").read_text(encoding="utf-8")
        )
    )
    return found


def _invented_texts():
    e_acute, fatha, tatweel = chr(0x00E9), chr(0x064E), chr(0x0640)
    return [
        "Verlanne Noir Eau de Parfum 100ml",
        "VERLANNE  noir - eau de toilette (50 ml)",
        "Maison Ostr" + e_acute + "lle Ambre Fum" + e_acute,
        "Maison Ostre" + ACUTE + "lle Ambre Fume" + ACUTE,
        "Talvique" + chr(0x2122) + " No. 7 " + chr(0x00BD) + " oz",
        "Ros" + e_acute + "e d" + chr(0x2019) + "Hiver " + chr(0xFB01) + "ne",
        AR_THE_SCENT + " " + AR_AMBER + " " + _cps(0x0661, 0x0660, 0x0660),
        AR_THE_SCENT[:3] + fatha + AR_THE_SCENT[3:] + tatweel * 3,
        _cps(0x0623, 0x0625, 0x0622, 0x0671, 0x0629, 0x0649, 0x0670)
        + " "
        + _cps(0x06F1, 0x06F0),
        LIGATURE + " " + AR_AMBER,
        _cps(0x0648, 0x0627, 0x0644) + AR_AMBER,
        " ",
        ACUTE,
        "a" + ACUTE * 3 + chr(0x0316) * 3 + "b",
    ]


def _seeded_texts():
    rng = random.Random(20261223)
    letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    arabic = "".join(chr(code) for code in range(0x0621, 0x0653))
    marks = _cps(0x0300, 0x0301, 0x0308, 0x0316, 0x0327, 0x064B, 0x0651, 0x0670)
    others = " -.,'/()&+" + _cps(
        0x00E9, 0x00DF, 0x0130, 0x2122, 0x00BD, 0xFB01, 0xFDFA, 0x0661
    )
    pool = letters * 3 + arabic * 2 + marks + others * 3
    sizes = [rng.randint(1, 90) for _ in range(300)] + [
        FOLD_MAX - 1,
        FOLD_MAX,
        FOLD_MAX,
    ]
    return ["".join(rng.choice(pool) for _ in range(size)) for size in sizes]


@pytest.mark.parametrize("texts", [_lexicon_texts, _invented_texts, _seeded_texts])
def test_a_text_up_to_the_bound_folds_as_before(texts):
    for text in texts():
        assert len(text) <= FOLD_MAX
        assert gate.normalize(text) == _earlier_normalize(text), ascii(text[:80])


@pytest.mark.parametrize("unit", sorted(LONG_UNITS))
def test_a_text_of_exactly_the_bound_is_read_whole(unit):
    text = (LONG_UNITS[unit] * FOLD_MAX)[:FOLD_MAX]
    assert gate.normalize(text) == _earlier_normalize(text)


def test_the_first_character_past_the_bound_is_not_read():
    assert gate.normalize("a" * FOLD_MAX + "b") == ["a" * FOLD_MAX]


def test_a_cut_among_the_accents_of_a_letter_keeps_the_letter():
    text = "amber " * 682 + "e" + ACUTE * 6 + " rose"
    assert text[FOLD_MAX - 1] == text[FOLD_MAX] == ACUTE, "the bound is among them"
    assert gate.normalize(text) == _earlier_normalize(text[:FOLD_MAX])
    assert gate.normalize(text)[-2:] == ["amber", "e"]


@pytest.mark.parametrize(
    "value", [None, "", 7, 7.5, True, b"amber", ["amber"], {"name": "amber"}]
)
def test_a_value_that_is_no_text_folds_to_nothing(value):
    assert gate.normalize(value) == []


# ---------------------------------------------------------------------------
# scan: which words of a longer text are read
# ---------------------------------------------------------------------------
@pytest.fixture
def small_lexicon(monkeypatch, tmp_path):
    body = {
        "version": 1,
        "fragrance": {
            "concentrations": ["eau de parfum"],
            "forms": ["attar"],
            "houses": ["verlanne"],
            "notes": ["amber"],
        },
        "non_fragrance": {
            "electronics": ["phone"],
            "grocery": ["rice"],
            "supplements": ["vitamin"],
            "makeup": ["lipstick"],
            "skincare": ["serum"],
            "haircare": ["shampoo"],
            "fashion": ["handbag"],
        },
    }
    path = tmp_path / "small_lexicon.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    monkeypatch.setenv(gate.LEXICON_ENV, str(path))
    gate._reset_lexicon_cache()
    yield
    gate._reset_lexicon_cache()


def test_scan_reads_the_words_up_to_the_bound(small_lexicon):
    before = "x " * ((FOLD_MAX - len("attar")) // 2) + "attar"
    behind = "x " * (FOLD_MAX // 2) + "attar"
    assert len(before) <= FOLD_MAX < len(behind)
    assert gate.scan([before]).fragrance_type is True
    assert gate.scan([behind]).fragrance_type is False


def test_each_text_of_a_scan_has_its_own_bound(small_lexicon):
    assert gate.scan(["x " * FOLD_MAX, "attar"]).fragrance_type is True


# ---------------------------------------------------------------------------
# the link compare: a page's title, name and brand
# ---------------------------------------------------------------------------
class _Text(str):
    """A str subclass, as the page parser hands out."""


def _shape(raw, v2):
    return ues.normalize_product_data(
        raw, dict(RETAILER), URL, url_mode_v2=v2, final_url=URL if v2 else None
    )


def _raw(**fields):
    raw = {
        "title": "Verlanne Noir 100ml",
        "name": "Noir",
        "brand": "Verlanne",
        "price": 10.0,
        "currency": "BHD",
    }
    raw.update(fields)
    return {key: value for key, value in raw.items() if value is not None}


def test_the_bound_of_a_page_text():
    assert getattr(ues, "_PAGE_TEXT_MAX_CHARS", None) == PAGE_MAX


@pytest.mark.parametrize("v2", [False, True], ids=["base", "v2"])
@pytest.mark.parametrize("make", [_numbered, _arabic], ids=["latin", "arabic"])
@pytest.mark.parametrize(
    "fields, key",
    [
        ({"title": "long"}, "full_name"),
        ({"title": None, "full_title": "long"}, "full_name"),
        ({"title": "long", "name": None}, "name"),
        ({"name": "long"}, "name"),
        ({"brand": "long"}, "brand"),
    ],
    ids=["title", "full_title", "title_as_name", "name", "brand"],
)
def test_a_longer_page_text_keeps_its_first_characters(fields, key, make, v2):
    for extra in (1, 5000):
        text = make(PAGE_MAX + extra)
        raw = _raw(
            **{
                field: text if value == "long" else value
                for field, value in fields.items()
            }
        )
        assert _shape(raw, v2)[key] == text[:PAGE_MAX]


@pytest.mark.parametrize("v2", [False, True], ids=["base", "v2"])
def test_a_longer_page_text_is_cut_after_its_outer_blanks(v2):
    blanks = " \n\t" * PAGE_MAX
    product = _shape(_raw(title=blanks + "Verlanne Noir" + blanks, name=None), v2)
    assert product["full_name"] == "Verlanne Noir"
    assert product["name"] == "Verlanne Noir"
    text = "x" * (PAGE_MAX - 1) + " Noir Intense"
    assert _shape(_raw(name=text), v2)["name"] == "x" * (PAGE_MAX - 1) + " "


@pytest.mark.parametrize("v2", [False, True], ids=["base", "v2"])
def test_a_longer_page_text_of_blanks_counts_as_missing(v2):
    blanks = " " * (PAGE_MAX + 1)
    product = _shape(_raw(title=blanks, full_title="Verlanne Noir", name=blanks), v2)
    assert (product["full_name"], product["name"]) == ("Verlanne Noir", "Verlanne Noir")
    product = _shape(_raw(title=blanks, name=None), v2)
    assert product["name"] == ("" if v2 else "Unknown Product")


@pytest.mark.parametrize("v2", [False, True], ids=["base", "v2"])
@pytest.mark.parametrize(
    "value",
    [
        " Noir ",
        _numbered(PAGE_MAX),
        _arabic(PAGE_MAX),
        _Text("Noir Intense"),
        ["Noir", "Blanc"],
        ["Noir"] * (PAGE_MAX + 1),
        {"@value": "Noir"},
        7,
    ],
    ids=[
        "outer_blanks",
        "exact",
        "exact_arabic",
        "subclass",
        "list",
        "longer_list",
        "dict",
        "number",
    ],
)
def test_any_other_page_value_is_handed_on_as_it_came(value, v2):
    product = _shape(_raw(title=value, name=value, brand=value), v2)
    assert product["full_name"] is value
    assert product["name"] is value
    assert product["brand"] is value


def test_a_shaped_product_is_folded_whole():
    product = _shape(
        _raw(name=_numbered(PAGE_MAX * 3), brand=_numbered(PAGE_MAX * 3)), True
    )
    (text,) = gate.vision_texts([product])
    assert len(text) == 2 * PAGE_MAX + 1
    assert len(text) <= FOLD_MAX


def _page(source, text):
    node = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": text if source == "node" else None,
        "brand": {"@type": "Brand", "name": "Verlanne"},
        "offers": {"@type": "Offer", "price": "10.000", "priceCurrency": "BHD"},
    }
    head = ""
    if source == "node":
        head += '<script type="application/ld+json">' + json.dumps(node) + "</script>"
    if source == "og":
        head += '<meta property="og:title" content="' + text + '">'
    if source == "title":
        head += "<title>" + text + "</title>"
    head += '<meta property="product:price:amount" content="10.000">'
    head += '<meta property="product:price:currency" content="BHD">'
    return "<html><head>" + head + "</head><body></body></html>"


LINK_PATHS = {
    "v1": {},
    "v2": {"url_mode_v2": True},
    "link_v1": {"link_result": True},
    "link_v2": {"url_mode_v2": True, "link_result": True},
}


@pytest.mark.parametrize("source", ["node", "og", "title"])
@pytest.mark.parametrize("path", sorted(LINK_PATHS))
def test_every_link_path_keeps_the_first_characters_of_a_page_title(
    monkeypatch, path, source
):
    text = _numbered(PAGE_MAX * 2)
    html = _page(source, text)

    async def page(url):
        return html

    async def page_v2(url, **_kwargs):
        return {"outcome": "ok", "status": 200, "text": html, "final_url": URL}

    async def no_model(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(ues.live_robots, "live_robots_enabled", lambda: False)
    monkeypatch.setattr(ues, "_price_parse_offload_enabled", lambda: False)
    monkeypatch.setattr(ues, "fetch_page", page)
    monkeypatch.setattr(ues, "_fetch_page_v2", page_v2)
    monkeypatch.setattr(ues, "extract_with_ai", no_model)
    result = asyncio.run(ues.extract_from_url(URL, **LINK_PATHS[path]))
    assert result["success"] is True, result
    assert result["product"]["name"] == text[:PAGE_MAX]
    assert result["product"]["full_name"] == text[:PAGE_MAX]
