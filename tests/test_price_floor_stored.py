"""PRICE-FLOOR: a stored shop price under today's fragrance floor, at its house's own limit.

The rule (_stored_price_floor_passes in app/services/price_service.py) is asked by the one
display check, is_price_showable. ENABLE_SHOP_PAGE_PRICE_FLOOR: absent is today, "dry" only
counts, "apply" shows. The rule is closed: the title and the address must each say exactly
the asked perfume, beside a short list of plain words. Every hidden row is a shown row with
ONE thing changed, and the count line must name that thing.

Perfumes and shops are invented. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import copy
import importlib
import logging
from datetime import datetime, timezone

import pytest

import app.services.price_service as ps

SWITCH = "ENABLE_SHOP_PAGE_PRICE_FLOOR"
SHOP = "shop-a.example"
SLUG = "burberry-quiet-harbour"
BARE = "Burberry Quiet Harbour"
ASK = f"{BARE} EDP 100ml"
SILENT = f"{BARE} 100ml"
WOMEN = f"{BARE} for Women 100ml"
SMALL = f"{BARE} EDP 75ml"
BUDGET = "Lattafa Burberry Harbour EDP 100ml"
ARABIC = "\u0639\u0637\u0631"
BOXED = "".join(chr(0x1D400 + ord(c) - ord("A")) for c in "TESTER")
LIMITS = {
    "burberry": 10.0,
    "versace": 10.0,
    "calvin klein": 10.0,
    "paco rabanne": 10.0,
    "givenchy": 10.0,
    "carolina herrera": 10.0,
    "ferragamo": 10.0,
    "bentley": 10.0,
    "dunhill": 10.0,
    "mancera": 20.0,
    "montale": 20.0,
    "tom ford": 35.0,
}
MEN = "men man mens homme him gents m".split()
LADIES = "women woman womens femme her ladies w".split()
# These state one too and are part of a name.
NAMED = {
    "m": "uomo herren hommes lhomme gentleman gentlemen male masculine masculin lui",
    "w": "donna damen femmes lady female feminine feminin elle",
}
PLAIN = [*MEN, *LADIES, "u", "unisex", "edp", "edt", "edc", "parfum", "extrait"]
PLAIN += "perfume perfumes natural spray sp ml by for pour the of and".split()
PLAIN += ["product", "products", "ck", "salvatore"]


def _price(amount=13.0, title=ASK, slug=SLUG, size="100ml", **more):
    """The price as the stored step hands it over (stored_price_fallback._shape)."""
    out = {
        "amount": amount,
        "currency": "BHD",
        "retailer": SHOP,
        "url": f"https://{SHOP}/products/{slug}",
        "source_method": "page_scrape",
        "estimated": False,
        "title": title,
        "size": size,
        "in_stock": True,
        "as_of": "2026-12-12T06:00:00Z",
        "_cached": True,
        "_cache_source": "kb",
    }
    out.update(more)
    return out


def _of(name, amount=13.0):
    """The price of a page whose title and address say exactly ``name``."""
    return _price(amount, name, name.lower().replace(" ", "-"))


def _seam():
    """The faked store and compare of the stored step's own test file."""
    return importlib.import_module("tests.test_sv0_seam")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: it loads the .env file)

    for name in (SWITCH, *_seam().CLEARED_ENV, *_seam().SEAM_CLEARED_ENV):
        monkeypatch.delenv(name, raising=False)


def _ask(mp, caplog, name, price, value="apply", strict=False):
    """(shown, the lines this rule wrote). Without ``strict`` only the floors judge, and
    nothing may be written into the price."""
    if value is None:
        mp.delenv(SWITCH, raising=False)
    else:
        mp.setenv(SWITCH, value)
    caplog.set_level(logging.INFO)
    caplog.clear()
    given = copy.deepcopy(price)
    shown = ps.is_price_showable(name, given, "fragrances", enforce_correctness=strict)
    assert strict or given == price
    lines = [r.getMessage() for r in caplog.records]
    return shown, [line for line in lines if line.startswith("price_floor")]


def _word(lines):
    assert len(lines) == 1, lines
    return lines[0].split(" result=")[1].split(" ")[0]


# --- shown -----------------------------------------------------------------------
SHOWN = {
    "75 ml": (SMALL, _price(7.5, SMALL, size="75ml")),
    "title without a size": (ASK, _price(title=f"{BARE} EDP")),
    "no size asked": (f"{BARE} EDP", _price()),
    "all in the address": (ASK, _price(slug=f"{SLUG}-eau-de-parfum-100ml/")),
    "women, silent address": (WOMEN, _price(title=WOMEN)),
    "women, for both": (WOMEN, _price(title=f"{BARE} Men & Women")),
    "women's": (WOMEN, _price(title=f"{BARE} Women's 100ml", slug=f"{SLUG}-womens")),
    "house left out": (
        ASK,
        _price(title="Quiet Harbour EDP", slug="quiet-harbour-by-burberry"),
    ),
    "plain words": (
        ASK,
        _price(
            title="Quiet Harbour (U) Eau de Parfum Natural Spray 100 ML by Burberry"
        ),
    ),
    "signs": (
        ASK,
        _price(title="\u201cQuiet Harbour\u201d &#8211; Eau de Parfum\u2122 100ml"),
    ),
    "apostrophes": (
        "Burberry L'Harbour EDP 100ml",
        _price(title="Burberry L\u2019Harbour EDP", slug="burberry-l-harbour"),
    ),
    "a number": ("Burberry Harbour 2.0 EDP 100ml", _of("Burberry Harbour 2.0 EDP")),
    "a number, address": (
        "Burberry Harbour 2.0 EDP 100ml",
        _price(title="Burberry Harbour 2.0", slug="burberry-harbour-2-0"),
    ),
    "a house inside a word": (
        "Burberry Diorite EDP 100ml",
        _of("Burberry Diorite EDP 100ml"),
    ),
    "accents": (
        "Burberry Harbour D\u00e9cid\u00e9 EDP 100ml",
        _price(title="Burberry Harbour Decide EDP", slug="burberry-harbour-decide"),
    ),
}


@pytest.mark.parametrize("strict", [True, False], ids=["answer", "page"])
@pytest.mark.parametrize("row", SHOWN)
def test_shown_with_apply(monkeypatch, caplog, row, strict):
    name, price = SHOWN[row]
    shown, lines = _ask(monkeypatch, caplog, name, price, strict=strict)
    assert shown is True and _word(lines) == "pass", (row, lines)


@pytest.mark.parametrize("house", LIMITS)
def test_each_house_at_its_own_limit(monkeypatch, caplog, house):
    """\"Silver\": today's floor reads its letters lv as a luxury house. By their own
    names it knows neither Ferragamo nor Bentley nor Dunhill, and does not judge them.
    """
    name = f"{house.title()} Silver Harbour EDP 100ml"
    for amount, want in (
        (LIMITS[house], (True, "pass")),
        (LIMITS[house] - 0.01, (False, "too_low")),
    ):
        shown, lines = _ask(monkeypatch, caplog, name, _of(name, amount), strict=True)
        assert (shown, _word(lines)) == want, lines


@pytest.mark.parametrize(
    "words", ["Golden Edition", "Free", "Refillable", "Signature Collection", "Body"]
)
def test_words_of_bottle_names_do_not_hide(monkeypatch, caplog, words):
    name = f"{BARE} {words} EDP 100ml"
    shown, lines = _ask(monkeypatch, caplog, name, _of(name))
    assert shown is True and _word(lines) == "pass", lines


@pytest.mark.parametrize(
    "check",
    [
        "is_implausible_low_haircare_price",
        "is_implausible_high_value_price",
        "_is_sample_or_decant_listing",
        "backstop_identity_verdict",
    ],
)
def test_a_yes_of_the_rule_skips_no_later_check(monkeypatch, caplog, check):
    monkeypatch.setattr(ps, check, lambda *_a, **_k: (False, "refused"))
    shown, lines = _ask(monkeypatch, caplog, ASK, _price(), strict=True)
    assert shown is False and _word(lines) == "pass", lines


# --- hidden, each by the one condition that the line names -------------------------
HIM = "Mancera Him EDP 100ml"
BOTH = f"{BARE} for Men and Women EDP 100ml"
HIDDEN = [
    ("too_low", ASK, _price(9.99)),
    ("too_low", SMALL, _price(7.49, SMALL, size="75ml")),
    ("name", HIM, _of(HIM, 25.0)),
    ("name", "Burberry EDP 100ml", _of("Burberry EDP 100ml")),
    ("currency", ASK, _price(currency="SAR")),
    ("currency", ASK, _price(currency=None)),
    ("stock", ASK, _price(in_stock=None)),
    ("stock", ASK, _price(in_stock=False)),
    ("stock", ASK, _price(in_stock="yes")),
    ("address", ASK, _price(url=None)),
    ("address", ASK, _price(url=" ")),
    ("address", ASK, _price(url=f"https://{SHOP}/search?q={SLUG}")),
    ("size_unknown", ASK, _price(size=None)),
    ("size_unknown", ASK, _price(size="100ml or 200ml")),
    ("small", f"{BARE} EDP 74ml", _price(title=f"{BARE} EDP", size="74ml")),
    ("small", f"{BARE} EDP 50ml", _price(6.0, f"{BARE} EDP", size="50ml")),
    ("other_size", ASK, _price(title=f"{BARE} EDP", size="90ml")),
    ("title_unread", ASK, _price(title=None)),
    ("title_unread", ASK, _price(title="")),
    ("title_unread", ASK, _price(title=f"{ASK} {ARABIC}")),
    ("title_unread", ASK, _price(title=f"{BARE}\u200b 100ml")),
    ("title_unread", ASK, _price(title=f"{ASK} {BOXED}")),
    ("title_words", f"{BARE} EDP", _price(title=f"{BARE} EDP 90ml")),
    ("address_unread", ASK, _price(url=f"https://{SHOP}/")),
    ("address_unread", ASK, _price(url=f"{SHOP}/products/{SLUG}")),
    ("address_unread", ASK, _price(slug="%D8%B9%D8%B7%D8%B1-100ml")),
    ("title_gender", ASK, _price(title=WOMEN)),
    ("title_gender", BOTH, _price(title=WOMEN)),
    ("address_gender", BOTH, _price(title=BOTH, slug=f"{SLUG}-m")),
    ("strength", ASK, _price(title=f"{BARE} EDT 100ml")),
    ("strength", ASK, _price(title=f"{BARE} Eau de Toilette 100ml")),
    ("strength", ASK, _price(title=f"{BARE} Parfum 100ml")),
    ("strength", ASK, _price(slug=f"{SLUG}-eau-de-toilette-100ml")),
    ("strength", SILENT, _price(title=f"{BARE} EDT", slug=f"{SLUG}-edp")),
]
# At 10 BHD: today's floor goes by the smaller size there.
HIDDEN += [("title_words", ASK, _price(10.0, f"{ASK}, 50ml"))]
HIDDEN += [
    ("house", name, _of(name))
    for name in (
        "Chanel Quiet Harbour EDP 100ml",
        "Creed Burberry Harbour EDP 100ml",
        "Mancera Burberry Harbour EDP 100ml",
    )
]
HIDDEN += [
    ("other_goods", f"{BARE} {word} 100ml", _of(f"{BARE} {word} 100ml"))
    for word in "Deodorant|Oil|Gift Set|Refill|Tester|Replica|Travel".split("|")
]
# A title or an address that says more than the asked name, or less.
HIDDEN += [
    ("title_words", ASK, _price(title=title))
    for title in (
        "Burberry Quiet EDP 100ml",
        "Burberry EDP 100ml",
        f"{BARE} 100mltester",
        f"{ASK} | matching",
        f"{ASK} :: matching",
        f"{ASK} \u00bb matching",
        f"{ASK}&#32;&#109;atching",
        f"{ASK} x 2",
        f"{ASK} (T)",
        f"{ASK} W/O Box",
        f"{BARE} Elixir 100ml",
        f"{BARE} Cologne 100ml",
        f"{BARE} Eau de Perfume 100ml",
    )
]
HIDDEN += [
    ("address_words", ASK, _price(slug=slug))
    for slug in (
        "burberry-quiet-edp-100ml",
        "burberry",
        f"{SLUG}-100mltester",
        f"{SLUG}-50ml",
        f"{SLUG}-2",
        f"{SLUG}-65788753000",
        f"{SLUG}.html",
        f"{SLUG}%20matching",
        f"{SLUG}?attribute_size=50+ML",
        f"{SLUG}#matching",
        f"matching/{SLUG}",
    )
]


@pytest.mark.parametrize(
    "why,name,price", HIDDEN, ids=[f"{i}-{row[0]}" for i, row in enumerate(HIDDEN)]
)
def test_hidden_by_one_condition(monkeypatch, caplog, why, name, price):
    shown, lines = _ask(monkeypatch, caplog, name, price)
    assert shown is False and _word(lines) == why, lines


GOODS = """all over|body|mist|splash|deo|hair|diffuser|room|home|incense|bakhoor|purse
pocket|pack|pcs|pieces|attar|oil|minis|duo|trio|kit|rollerball|stick|powder|talc|solid|car
recharge|refill|unboxed|without box|damaged|partial|empty|dummy|pre-owned|clone|copy|type
version|impression|inspired|gift|giftset|set|deostick|tester|decant|travel|sample"""


def test_every_other_word_hides_in_the_title_and_in_the_address(monkeypatch, caplog):
    missed = []
    for word in GOODS.replace("\n", "|").split("|"):
        for why, price in (
            ("title_words", _price(title=f"{BARE} {word} 100ml")),
            ("address_words", _price(slug=f"{SLUG}-{word.replace(' ', '-')}")),
        ):
            shown, lines = _ask(monkeypatch, caplog, ASK, price)
            if shown or _word(lines) != why:
                missed.append((word, lines))
    assert missed == []


@pytest.mark.parametrize(
    "asked,own", [(SILENT, ()), (f"{BARE} for Men 100ml", MEN), (WOMEN, LADIES)]
)
def test_a_page_may_not_state_another_gender(monkeypatch, caplog, asked, own):
    """A silent question too: a perfume of one name may exist for both."""
    for word in (*MEN, *LADIES):
        for where, price in (
            ("title", _price(title=f"{BARE} {word}")),
            ("address", _price(title=BARE, slug=f"{SLUG}-{word}")),
        ):
            shown, lines = _ask(monkeypatch, caplog, asked, price)
            want = (True, "pass") if word in own else (False, f"{where}_gender")
            assert (shown, _word(lines)) == want, (word, where, lines)


@pytest.mark.parametrize("letter", NAMED)
def test_a_name_that_states_a_gender(monkeypatch, caplog, letter):
    for word in NAMED[letter].split():
        name = f"{BARE} {word} EDP 100ml"
        price = _price(title=f"{name} ({letter})", slug=f"{SLUG}-{word}-{letter}")
        shown, lines = _ask(monkeypatch, caplog, name, price)
        assert shown is True and _word(lines) == "pass", (word, lines)


# --- the switches ------------------------------------------------------------------
@pytest.mark.parametrize(
    "why,name,env",
    [
        ("gate_off", ASK, {"ENABLE_EXACT_PRICE_GATE": "false"}),
        ("card_road", ASK, {"ENABLE_KB_FIRST_SERVE": "true"}),
        ("budget_house", BUDGET, {"ENABLE_BUDGET_FRAGRANCE_FLOOR": "false"}),
    ],
)
def test_hidden_by_another_switch(monkeypatch, caplog, why, name, env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    shown, lines = _ask(monkeypatch, caplog, name, _of(name))
    assert shown is False and _word(lines) == why, lines


def test_the_card_switch_is_read_as_the_card_reads_it(monkeypatch, caplog):
    from app.services import kb_serve

    for value in ("true", "1", "yes", "on", " TRUE ", "false", "0", "off", "", "x"):
        monkeypatch.setenv("ENABLE_KB_FIRST_SERVE", value)
        shown, lines = _ask(monkeypatch, caplog, ASK, _price())
        on = kb_serve.kb_first_serve_enabled()
        assert (shown, _word(lines)) == ((False, "card_road") if on else (True, "pass"))


@pytest.mark.parametrize(
    "value", [None, "", "false", "0", "off", "no", "applied", "enforce"]
)
def test_switch_off_is_today(monkeypatch, caplog, value):
    for strict in (True, False):
        assert _ask(monkeypatch, caplog, ASK, _price(), value, strict) == (False, [])


@pytest.mark.parametrize("value", ["dry", "true", "1", "yes", "on", " Dry "])
def test_dry_counts_and_shows_nothing(monkeypatch, caplog, value):
    shown, lines = _ask(monkeypatch, caplog, ASK, _price(), value)
    assert shown is False and _word(lines) == "pass"


@pytest.mark.parametrize("value", ["apply", " APPLY "])
def test_apply_shows(monkeypatch, caplog, value):
    assert _ask(monkeypatch, caplog, ASK, _price(), value)[0] is True


# --- live prices and the loose path ------------------------------------------------
@pytest.mark.parametrize("source", [None, "redis", "memory", "KB", True])
def test_a_price_that_is_not_the_stored_steps_is_only_counted(
    monkeypatch, caplog, source
):
    price = _price(_cache_source=source)
    if source is None:
        del price["_cache_source"]
    shown, lines = _ask(monkeypatch, caplog, ASK, price)
    assert shown is False
    assert lines == [
        "price_floor check=page house=designer source=live result=pass pct=52"
    ]


def test_the_floor_itself_and_the_live_winner_step_are_as_before(monkeypatch, caplog):
    monkeypatch.setenv(SWITCH, "apply")
    caplog.set_level(logging.INFO)
    assert ps.is_implausible_low_fragrance_price(ASK, 13.0, title=ASK) is True
    assert ps._passes_price_floors(ASK, _price()) is False
    assert "price_floor" not in caplog.text


def test_not_asked_where_today_shows_the_price(monkeypatch, caplog):
    lattafa = "Lattafa Quiet Harbour EDP 100ml"
    for name, price in ((ASK, _price(25.0)), (lattafa, _of(lattafa, 12.0))):
        assert _ask(monkeypatch, caplog, name, price) == (True, [])


# --- the count line ----------------------------------------------------------------
def test_the_line_holds_fixed_words_only(monkeypatch, caplog):
    niche = "Montale Quiet Harbour EDP 100ml"
    lines = _ask(monkeypatch, caplog, ASK, _price(), "dry", True)[1]
    lines += _ask(monkeypatch, caplog, niche, _of(niche, 30.0), "dry")[1]
    monkeypatch.setenv("ENABLE_BUDGET_FRAGRANCE_FLOOR", "false")
    lines += _ask(monkeypatch, caplog, BUDGET, _of(BUDGET), "dry")[1]
    assert lines == [
        "price_floor check=answer house=designer source=stored result=pass pct=52",
        "price_floor check=page house=niche source=stored result=pass pct=60",
        "price_floor check=page house=budget source=stored result=budget_house pct=52",
    ]


@pytest.mark.parametrize(
    "name",
    [
        ASK,
        BARE,
        SMALL,
        f"{BARE} 10ml",
        "Mancera Quiet Harbour 60ml",
        "Tom Ford Quiet Harbour EDP 100ml",
    ],
)
def test_the_line_counts_against_todays_floor(monkeypatch, caplog, name):
    low, high = 0.01, 500.0  # find the amount at which today's floor turns
    for _ in range(60):
        middle = (low + high) / 2
        if ps.is_implausible_low_fragrance_price(name, middle, title=name):
            low = middle
        else:
            high = middle
    for share, pct in ((0.995, 99), (0.505, 50)):
        lines = _ask(monkeypatch, caplog, name, _price(low * share, name), "dry")[1]
        assert lines and lines[0].endswith(f" pct={pct}"), lines


def test_a_fault_leaves_todays_answer(monkeypatch, caplog):
    def _broken(*_a):
        raise RuntimeError("quiet harbour")

    monkeypatch.setattr(ps, "_stored_floor_reason", _broken)
    shown, lines = _ask(monkeypatch, caplog, ASK, _price())
    assert shown is False and lines == ["price_floor fault=RuntimeError"]


# --- the lists ---------------------------------------------------------------------
def test_the_lists_are_closed():
    assert ps._STORED_FLOOR_HOUSES == LIMITS and ps._STORED_FLOOR_MIN_ML == 75
    assert sorted(ps._STORED_FLOOR_PLAIN_WORDS) == sorted(PLAIN)
    assert ps._STORED_FLOOR_MEN <= {*MEN, *NAMED["m"].split()}
    assert ps._STORED_FLOOR_WOMEN <= {*LADIES, *NAMED["w"].split()}


# --- the stored step, end to end -----------------------------------------------------
def test_the_rows_use_the_shape_of_the_stored_step():
    step = importlib.import_module("app.services.stored_price_fallback")
    offer = {
        "amount": 13,
        "host": SHOP,
        "url": f"https://{SHOP}/products/{SLUG}",
        "seen": datetime(2026, 12, 12, 6, tzinfo=timezone.utc),
    }
    assert step._shape(offer, {"name": ASK}, 100) == _price()


@pytest.mark.parametrize("kind", ["rest", "stream"])
@pytest.mark.parametrize("value,amount", [(None, None), ("dry", None), ("apply", 13.0)])
def test_from_the_store_into_the_answer(monkeypatch, caplog, kind, value, amount):
    seam = _seam()
    store = seam.Store()
    store.item(
        "Burberry",
        "Burberry Ember Nine Eau de Parfum 100ml",
        pid="fragrances|burberry|ember-nine|EDP",
        url=f"https://{SHOP}/products/burberry-ember-nine-edp-100ml",
        amount=13.0,
    )
    parsed = seam._parsed_pair()
    parsed["products"][0].update(
        brand="Burberry", search_query="Burberry Ember Nine Eau de Parfum 100ml"
    )
    if value is not None:
        monkeypatch.setenv(SWITCH, value)
    state = {"prices": [None, seam.KEEP], "parsed": parsed}
    step = importlib.import_module(seam.MOD)
    seam._seam_on(monkeypatch, step, state, store=store)
    got = seam._compare(
        monkeypatch,
        kind,
        state=state,
        query="Burberry Ember Nine EDP 100ml vs Testhouse Beta Quiet Harbour EDP 100ml",
    )
    answer = got if kind == "rest" else seam._complete(got)
    price = answer["products"][0]["price"]
    assert (price or {}).get("amount") == amount, price
    other = answer["products"][1]["price"]
    assert other["amount"] == seam.LIVE1["amount"]
