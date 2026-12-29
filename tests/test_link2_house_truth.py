"""LINK-2: the house of a link product is not guessed from a piece of a word.

A page without a brand field: normalize_product_data takes a house from a list of maker
names. ENABLE_LINK_HOUSE_TRUTH off (the default): the first of them that stands anywhere
in the title, also inside a word. On: only a name the title begins with, as a whole word;
else the product has no house. The page's own brand field wins, on and off.

RED rows fail before the change on an assertion; CONTROL rows pass before and after it.
No network, no model. The names are invented, save the makers of the list itself. The
file is plain ASCII.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os

import pytest

from app.services import url_extraction_service as ues

SWITCH = "ENABLE_LINK_HOUSE_TRUTH"
ON = ("true", "1", "yes", "on", " TRUE ")
OFF = (None, "", "false", "0", "off", "no", "maybe")
CLEARED = (
    SWITCH,
    "ENABLE_LIVE_ROBOTS",
    "ENABLE_PRICE_PARSE_OFFLOAD",
    "ENABLE_URL_LINK_RESULT",
    "ENABLE_URL_MODE_V2",
)
RETAILER = {"name": "Example Shop", "currency": "BHD", "key": "generic"}
URL = "https://shop.example.test/products/quiet-harbour"
TYPOGRAPHIC = chr(0x2019)
HOUSE = "Velgora"
PAGE_NAME = HOUSE + " Quiet Harbour Eau de Parfum 100ml"

# (the title of a page without a brand field, the house before, the house with the switch)
INSIDE_A_WORD = (
    (PAGE_NAME, "LG", None),
    ("Acerola Night Serum 30ml", "Acer", None),
    ("Applewood Smoke Eau de Parfum", "Apple", None),
    ("Veskora Vivora Body Cream", "Vivo", None),
    ("Sonyara Rose Water", "Sony", None),
)
LATER_IN_THE_TITLE = (
    ("Veskora Green Apple Body Mist", "Apple", None),
    ("Acqua dell'Isola Vesko 50ml", "Dell", None),
    ("Acqua dell" + TYPOGRAPHIC + "Isola Vesko 50ml", "Dell", None),
    ("Charger for a Samsung phone", "Samsung", None),
    ("Samsung charger for an Apple phone", "Apple", "Samsung"),
)
PART_OF_THE_FIRST_WORD = (
    ("Dell'Isola Vesko 50ml", "Dell", None),
    ("Dell" + TYPOGRAPHIC + "Isola Vesko 50ml", "Dell", None),
    ("Dell" + chr(0x2018) + "Isola Vesko 50ml", "Dell", None),
    ("Dell" + chr(0xB4) + "Isola Vesko 50ml", "Dell", None),
    ("Dell&#039;Isola Vesko 50ml", "Dell", None),
    ("Dell" + chr(0xE9) + "ra Night Cream", "Dell", None),
    ("Apple-Blossom Hand Cream", "Apple", None),
    ("Apple" + chr(0x2010) + "Blossom Hand Cream", "Apple", None),
    ("Apple" + chr(0x2013) + "Blossom Hand Cream", "Apple", None),
    ("Apple&Pear Body Mist", "Apple", None),
    ("Puma2 Night Cream", "Puma", None),
)
IN_FRONT = (
    ("Apple Phone 15 128GB", "Apple", "Apple"),
    ("  samsung tablet 10", "Samsung", "Samsung"),
    ("\tNike shoes", "Nike", "Nike"),
    ("NIKE", "Nike", "Nike"),
    ("Sony, headphones", "Sony", "Sony"),
    ("HP: laptop 15", "HP", "HP"),
    ("Adidas (men) body spray", "Adidas", "Adidas"),
)
NO_LISTED_NAME = (
    ("Veskora Night Cream 50ml", None, None),
    ("Solune Rose Eau de Toilette", None, None),
    ("", None, None),
)
# every name of the list
LISTED = (
    "Apple",
    "Samsung",
    "Google",
    "Sony",
    "LG",
    "Huawei",
    "Xiaomi",
    "OnePlus",
    "OPPO",
    "Vivo",
    "Nokia",
    "Motorola",
    "Dell",
    "HP",
    "Lenovo",
    "ASUS",
    "Acer",
    "Microsoft",
    "Nike",
    "Adidas",
    "Puma",
)
WRONG_BEFORE = INSIDE_A_WORD + LATER_IN_THE_TITLE + PART_OF_THE_FIRST_WORD
EVERY = WRONG_BEFORE + IN_FRONT + NO_LISTED_NAME


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in CLEARED:
        monkeypatch.delenv(name, raising=False)


def _switch(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)


def _shape(title, v2=False, **fields):
    raw = {"title": title, "price": 10.0, "currency": "BHD"}
    raw.update(fields)
    return ues.normalize_product_data(
        raw, dict(RETAILER), URL, url_mode_v2=v2, final_url=URL if v2 else None
    )


# ---------------------------------------------------------------------------
# the one step that shapes a page
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", OFF, ids=repr)
def test_off_the_house_is_guessed_as_before(monkeypatch, value):
    """CONTROL: the whole table, both ways of reading."""
    _switch(monkeypatch, value)
    for v2 in (False, True):
        got = [_shape(title, v2)["brand"] for title, _before, _now in EVERY]
        assert got == [before for _title, before, _now in EVERY], v2


@pytest.mark.parametrize("value", ON, ids=repr)
def test_on_every_spelling(monkeypatch, value):
    """RED: the whole table, both ways of reading."""
    _switch(monkeypatch, value)
    for v2 in (False, True):
        got = [_shape(title, v2)["brand"] for title, _before, _now in EVERY]
        assert got == [now for _title, _before, now in EVERY], v2


@pytest.mark.parametrize("title, before, now", WRONG_BEFORE)
def test_on_no_house_from_a_piece_or_a_later_word(monkeypatch, title, before, now):
    """RED: only the house changes; the name and the title are not touched."""
    off = _shape(title)
    _switch(monkeypatch, "true")
    on = _shape(title)
    assert (off["brand"], on["brand"]) == (before, now)
    assert on["name"] == on["full_name"] == title
    assert {**on, "brand": before} == off


@pytest.mark.parametrize("title, before, now", IN_FRONT + NO_LISTED_NAME)
def test_on_every_other_title_is_equal(monkeypatch, title, before, now):
    """CONTROL: the only listed name stands in front, or there is none: the same product."""
    off = _shape(title)
    _switch(monkeypatch, "true")
    assert _shape(title) == off
    assert off["brand"] == before == now


@pytest.mark.parametrize("value", (None, "true"), ids=repr)
def test_every_name_of_the_list_in_front(monkeypatch, value):
    """CONTROL."""
    _switch(monkeypatch, value)
    got = [_shape(name.upper() + " model 5")["brand"] for name in LISTED]
    assert got == list(LISTED)


@pytest.mark.parametrize("value", (None, "true"), ids=repr)
@pytest.mark.parametrize("empty", (None, ""), ids=repr)
def test_an_empty_house_stays_as_the_page_gave_it(monkeypatch, value, empty):
    """CONTROL: no listed name: the page's own empty value stands."""
    _switch(monkeypatch, value)
    assert _shape("Veskora Night Cream 50ml", brand=empty)["brand"] == empty


@pytest.mark.parametrize("value", (None, "true"), ids=repr)
def test_the_page_brand_wins_and_the_switch_is_not_read(monkeypatch, value):
    """CONTROL."""
    _switch(monkeypatch, value)
    seen = []
    real = os.getenv

    def _spy(name, *args, **kwargs):
        seen.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(os, "getenv", _spy)
    got = _shape("Apple Phone 15 for Samsung users", brand="Veskora")
    assert got["brand"] == "Veskora" and SWITCH not in seen


# ---------------------------------------------------------------------------
# the four ways a link is read
# ---------------------------------------------------------------------------

NODE = {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": PAGE_NAME,
    "image": "https://shop.example.test/img/1.jpg",
    "offers": {"@type": "Offer", "price": "40.0", "priceCurrency": "BHD"},
}
HTML = (
    "<html><head><title>%s</title>"
    '<script type="application/ld+json">%s</script></head><body></body></html>'
) % (PAGE_NAME, json.dumps(NODE))


def _read(monkeypatch, v2, link_result):
    async def _page(url):
        return HTML

    async def _page_v2(url, **_kw):
        return {"outcome": "ok", "status": 200, "text": HTML, "final_url": URL}

    async def _page_link(url):
        return {"html": HTML, "status": 200, "final_url": URL}

    async def _no_model(*_a, **_k):
        raise AssertionError("a page with a title and a price asks no model")

    monkeypatch.setattr(ues, "fetch_page", _page)
    monkeypatch.setattr(ues, "_fetch_page_v2", _page_v2)
    monkeypatch.setattr(ues, "_link_fetch", _page_link)
    monkeypatch.setattr(ues, "extract_with_ai", _no_model)
    got = asyncio.run(ues.extract_from_url(URL, v2, link_result=link_result))
    assert got["success"] is True, got
    return copy.deepcopy(got)


@pytest.mark.parametrize("link_result", (False, True), ids=("plain", "link_result"))
@pytest.mark.parametrize("v2", (False, True), ids=("v1", "v2"))
def test_every_way_of_reading_a_link(monkeypatch, v2, link_result):
    """RED: a page without a brand field: before, a house that is a piece of a word of its
    name; with the switch none, and the name is not touched."""
    before = _read(monkeypatch, v2, link_result)["product"]
    _switch(monkeypatch, "true")
    now = _read(monkeypatch, v2, link_result)["product"]
    assert before["brand"] == "LG" and now["brand"] is None
    assert now["name"] == before["name"] == PAGE_NAME
