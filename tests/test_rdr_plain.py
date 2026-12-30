"""RDR-PLAIN: an id for a perfume whose name today's product id cannot hold.

"<House> Pour Homme", "<House> Y" or "My <House>" leave no name today, so the reader has
no id for them and drops them (no_identity). scripts/feed_plain_names.py makes the id
from what the store key reads. Switch ENABLE_FEED_WALKER_PLAIN_NAMES: absent is off,
"true" counts and samples, "apply" stores.

Hermetic: the D09 rig (fake fetch, clock and in-memory client). Every perfume, shop and
listing is invented, and every house: where a row needs one that the app's own tables
know, it takes it from the table.
"""

import ast
import importlib
import json
import logging
import re
import string
import sys
import unicodedata
from pathlib import Path

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
SWITCH = "ENABLE_FEED_WALKER_PLAIN_NAMES"
RULE = "scripts.feed_plain_names"
RULE_FILE = "scripts/feed_plain_names.py"
TABLES = ("kb_products", "kb_variants", "kb_offers")
WOO, SHOP = "plain-woo.example.test", "plain-shop.example.test"
HOUSE = "Maison Veyra"
KINDS = (
    "named no_house tail gender_lost nameless goods not_bottle two_genders option"
    " refused error"
).split()


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    hra._clean_env(monkeypatch)
    monkeypatch.setenv("FEED_WALKER_CURRENCY_PROBES", "0")
    _forget_answers()
    yield
    _forget_answers()


def _forget_answers():
    """The rule keeps what today's rule said of a word. A row may put another house or
    another rule in, so none of these answers passes from row to row."""
    keeps = getattr(sys.modules.get(RULE), "_keeps", None)
    if keeps is not None:
        keeps.cache_clear()


def _plain(title, brand=HOUSE):
    return importlib.import_module(RULE).plain_id(brand, title)


def _today(title, brand=HOUSE):
    from app.services import kb_service as kb

    return kb.kb_product_id(brand, title)


def _id(name, strength, gender="", short=""):
    mark = "~%s~bottle" % gender if gender else ""
    end = "~" + short if short else ""
    return "fragrances|maisonveyra|%s%s%s|%s" % (name, mark, end, strength)


# ---------------------------------------------------------------------------
# the rule
# ---------------------------------------------------------------------------

NAMED = [
    # a gender word that opens the title is the name
    ("Maison Veyra Pour Homme EDT 100ml", _id("homme", "EDT")),
    ("Pour Homme Eau de Toilette 100 ml by Maison Veyra", _id("homme", "EDT")),
    ("MAISON VEYRA POUR HOMME (M) EDT 100ML", _id("homme", "EDT")),
    ("Maison Veyra Pour Homme 100ml Perfume", _id("homme", "-")),
    ("Maison Veyra Man EDT 100ml", _id("man", "EDT")),
    ("Maison Veyra Her for Women, edP 100ml by Maison Veyra", _id("her", "EDP")),
    ("Maison Veyra Uomo EDT 100ml", _id("uomo", "EDT")),
    # a word of one or two letters, a word that every shop adds
    ("Maison Veyra Y EDP 100ml", _id("y", "EDP")),
    ("My Maison Veyra (W) EDP 90ml", _id("my", "EDP", "women", "my")),
    ("Maison Veyra Si EDP 100ml", _id("si", "EDP")),
    ("Maison Veyra Man Eau Fraiche EDT 100ml", _id("eau-fraiche", "EDT", "men")),
    ("Maison Veyra Le Parfum EDP 90ml", _id("leparfum", "EDP")),
    # a gender beside the name stands in the id
    ("Maison Veyra Y (M) EDP 100ml", _id("y", "EDP", "men", "y")),
    ("Maison Veyra Y for Women EDP 80ml", _id("y", "EDP", "women", "y")),
    # "unisex" states neither, as in the filing step
    ("Maison Veyra Y (U) EDP 80ml", _id("y", "EDP")),
    ("Maison Veyra K (M) EDT 100ml", _id("k", "EDT", "men", "k")),
    ("Maison Veyra Zo For Her EDP 100ml", _id("zo", "EDP", "women")),
    # praise as part of the name, and a body perfume
    ("Maison Veyra Homme Original EDT 100ml", _id("homme-original", "EDT", "men")),
    ("Maison Veyra Pour Homme Original EDT", _id("homme-original", "EDT", "men")),
    # a gender behind the name says whom it is for
    ("Maison Veyra Pour Homme for Him EDT 100ml", _id("homme", "EDT")),
    ("Maison Veyra Pour Homme EDT 100ml Men", _id("homme", "EDT")),
    ("Maison Veyra Man EDT 100ml (For Men)", _id("man", "EDT")),
    ("Maison Veyra Body (W) EDP 85ml", _id("body", "EDP", "women")),
]


@pytest.mark.parametrize("title, want", NAMED, ids=[title for title, _ in NAMED])
def test_rdr_plain_n01_a_name_that_todays_id_cannot_hold(title, want):
    """R01 to R04, R06, R10, R38, R39."""
    assert _today(title) is None
    assert _plain(title) == (want, "named")


UNNAMED = {
    "tail": [  # today's id stops there, the store key reads on
        "Pour Homme EDT 100ml | Oriental Woody Perfume for Men",
        "Man EDT 100ml | Oriental Woody Perfume for Men",
        "for Men EDT 100ml | Oriental Woody Perfume for Men",
        "Pour Homme EDT 100ml :: The Corner Shop",
        "Pour Homme EDT 100ml \N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK} The Shop",
        "Pour Homme EDT 100ml \N{FULLWIDTH VERTICAL LINE} The Corner Shop",
        "Y EDP 100ml |",
        "Pour Homme EDT 100ml" + " " * 600,  # after 512 characters
        "Pour Homme EDT" + " " * 470 + "Amber Woods",
    ],
    "gender_lost": [  # "Homme" and "Man" may be two perfumes
        "Pour Homme Be It EDT 100ml",
        "Man Be It EDT 100ml",
        "EDT 100ml Man Be It",
        "New Pour Homme Y EDT 100ml",
        "for Men Y EDT 100ml",
        "EDT 100ml for Men Y",
        "Men's Y EDT 100ml",
        "(For Him) Y EDT 100ml",
        "Men Pour Homme EDT 100ml",  # "Men" the name, or the shop's shelf?
        "Men Man EDT 100ml",
        "(Men) Pour Homme EDT 100ml",
        "Men EDT 100ml Pour Homme",
        "Women Femme EDP 100ml",
        "Him Homme Y EDT 100ml",
        # wherever such a word stands: what is in front may be no name at all
        "Veyra Pour Homme EDT 100ml",
        "La Femme EDP 100ml",
        "Y Pour Homme EDT 100ml",
        "Y EDT 100ml Homme",
    ],
    "nameless": [
        "EDP 75ml",
        "L Eau de Parfum 75ml",
        "L\u2019Eau de Parfum 75ml",
        "for Men EDT 100ml",
        "For Her EDP 100ml",
        "(W) EDP 75ml",
        "Mens EDT 100ml",
        "Unisex EDP 100ml",
        "EDP 75ml Sealed",
        "Homme Sealed EDT 100ml",
        "Full Size EDP 75ml",
        "Gift Set EDP 100ml",
        "Pour Homme EDT 100ml Travel Spray",
        "Original EDT 100ml",
        "EDP 75ml 100% Original",
        "EDP 75ml 100% Authentic",
        "Pour Homme EDT 100ml Original",
        "Original New EDP 75ml",
        "for Men Original EDT 100ml",
        "for Him Original EDT 100ml",
        "Men Original EDT 100ml",
        "Authentic EDT 100ml",
        "Authentic Man EDT 100ml",
        "Pour Homme EDT 100ml Original Scent",
        "Man EDT 100ml Original Scent",
        "The Scent New EDP 100ml",
        "The Scent EDP 100ml",  # a perfume of two houses only (n11)
        "Scent for Men EDT 100ml",
        "Man Authentic EDT 100ml",
        # a shop's sign, and the house's own letters
        "EDP 100ml T",
        "EDP 75ml NS",
        "EDP 75ml (EU)",
        "EDP 75ml XL",
        "Pour Homme EDT 100ml TS",
        "Pour Homme EDT 100ml NB",
        "(MV) for Women EDP 100ml",
        "MV EDP 100ml",
        "XL Man EDT 100ml",
        "UK Pour Homme EDT 100ml",
        "The Scent Woman EDP 100ml",
        "a Perfume for Women 75ml",
        "Vaporiser EDP 100ml",
        "Pour Homme Vaporiser EDT 100ml",
    ],
    "goods": [
        "Pour Homme Deodorant 150ml",
        "Pour Homme Hair Mist 100ml",
        "Y Perfume Oil 100ml",
        "for Men Body Perfume 150ml",
        "for Men Body EDP 150ml",
        "Y Body EDP 100ml",
        "Hair EDP 100ml",
        "Shower 200ml",
        "Pour Homme SG 250ml",  # shower gel, body lotion, body spray, deodorant
        "Her BL 200ml",
        "Y BS 150ml",
        "Pour Homme DS 75ml",
    ],
    "not_bottle": [
        "Pour Homme EDT 100ml Refill",
        "Pour Homme EDT 100ml Gift Set",
        "Pour Homme Pack EDT 100ml",
        "Y EDP 100ml 2 pcs",
        "Y EDP Miniature 5ml",
    ],
    "two_genders": ["Pour Femme (M) EDP 100ml"],
    "refused": [
        "Pour Homme EDT 100ml and 10ml",  # two sizes
        "Pour Homme EDT 3.4 oz and 0.3 oz",
        "Pour Homme EDP Parfum 100ml",  # two strengths
        "W EDP 75ml",  # a lone letter of a gender
        "Pour Homme M EDT 100ml",
        "Y \u2642 EDP 100ml",  # the key does not read the sign
        "Y EDP 100ml \u2640",
        "K L Eau de Parfum 100ml",  # the letter may be a part of the name
        "K L (M) Eau de Parfum 100ml",
        "Her L Eau de Toilette 50ml",
        "Homme L\u2019Eau de Toilette 100ml",  # a sign that both rules take out
        "K L\u2018EDP 100ml",
        "Y L`EDT 100ml",
        "(L) EDP 100ml",  # a shop's sign
        "EDP 100ml S",
        "Pour Homme EDT 100ml S",
        "Pour Homme S EDT 100ml",
        "EDT 100ml (M) (T)",
        "Y (Version) EDP 100ml",
        "by Maison Veyra Y EDP 100ml",  # the house twice: may be another perfume
        "Pour Homme EDT 100ml - by Qo",  # another maker
        "Pour Homme 75g",  # a number that is no size: a weight, a count, a sun factor
        "Pour Homme 0.1 kg",
        "Pour Homme 30 Capsules",
        "Pour Homme SPF 50 100ml",
        "Y Pour Homme 1Year EDT",
        "Veyra (M) EDT 100ml",  # a word of the house is no name
        "Y Vaporiser EDP 100ml",  # today's id keeps it as "Vapori-ser" (n38)
        "Le Parfum Vaporiser EDP 100ml",
    ],
}
ROWS = [(kind, title) for kind, titles in UNNAMED.items() for title in titles]


@pytest.mark.parametrize("kind, title", ROWS, ids=[title for _, title in ROWS])
def test_rdr_plain_n02_a_title_without_a_name_keeps_none(kind, title):
    """R05 to R13, R15, R16, R21 to R33, R42 to R47."""
    title = "%s %s" % (HOUSE, title)
    assert _today(title) is None
    assert _plain(title) == (None, kind)


@pytest.mark.parametrize(
    "brand, title",
    [
        (HOUSE, "Pour Homme EDT 100ml"),
        (HOUSE, "Y EDP 100ml"),
        (HOUSE, "Veyra Pour Homme EDT 100ml"),  # the house in short
        (HOUSE, "Veyra EDP 100ml"),
        ("Invented Corner Shop", "Pour Homme EDT 100ml"),
        ("Perfumes", "Pour Homme EDT 100ml"),
        # a common word is no house, whatever the title says
        ("Perfume", "Perfume Pour Homme EDT 100ml"),
        ("Oud", "Oud Pour Homme EDP 100ml"),
        ("Original", "Original Pour Homme EDP 100ml"),
        ("New", "New Pour Homme EDP 100ml"),
        ("Body", "Body Pour Homme EDP 100ml"),
        ("Musk Perfumes", "Musk Perfumes Pour Homme EDP 100ml"),
        ("Testers", "Testers Pour Homme EDP 100ml"),
        ("Eau de Parfum", "Eau de Parfum Pour Homme 100ml"),
        ("Arabic Perfumes", "Arabic Perfumes Pour Homme EDP 100ml"),
    ],
)
def test_rdr_plain_n03_the_title_itself_names_the_house(brand, title):
    """R14, R34 to R36. Beside such a name the house alone tells two perfumes apart."""
    assert _today(title, brand) is None
    assert _plain(title, brand) == (None, "no_house")


def test_rdr_plain_n04_a_title_with_an_id_today_gets_none_here():
    """R18."""
    for title in (
        "Amber Night EDP 100ml",
        "Homme Intense EDT 100ml",
        "Y Zest EDP 50ml",
    ):
        title = "%s %s" % (HOUSE, title)
        assert _today(title) is not None, title
        assert _plain(title) == (None, "refused"), title


@pytest.mark.parametrize("brand", [None, 5, "", "  ", "Brand", "Unknown", "N/A"])
def test_rdr_plain_n05_no_house_no_id(brand):
    """What today's id refuses for its house stays refused."""
    title = "%s Pour Homme EDT 100ml" % brand
    assert _today(title, brand) is None
    assert _plain(title, brand) == (None, "refused")
    assert _plain(None, HOUSE) == (None, "refused")


def test_rdr_plain_n06_copies_testers_and_sets_stay_out():
    """R16, R19."""
    for title in (
        "Inspired by Maison Veyra Pour Homme EDT 100ml",
        "Maison Veyra Y Tester EDP 100ml",
        "Maison Veyra Pour Homme EDT 100ml + 10ml Gift Set",
        "Maison Veyra Pour Homme EDT 3 x 20ml",
    ):
        assert _plain(title)[0] is None, title


def test_rdr_plain_n07_two_houses_never_share_an_id():
    """R01. Today's house part is one group for all houses that share a word of it."""
    from app.services import price_service, spec_spine_service

    words = sorted(set().union(*price_service._BRAND_ALIAS_GROUPS))
    assert len(words) > 20
    for word in words:
        pairs = [
            (house, "%s Zo EDP 100ml" % house)
            for house in ("%s Halden" % word, "%s Veyra" % word)
        ]
        today = {spec_spine_service.spine_key(*pair).split("|")[1] for pair in pairs}
        ids = [_plain(title, house) for house, title in pairs]
        assert len(today) == 1, word
        assert [kind for _, kind in ids] == ["named", "named"], word
        assert ids[0][0] != ids[1][0], word


def test_rdr_plain_n08_one_id_for_one_perfume():
    """R02, R03."""
    apart = ["Y EDP", "Y (M) EDP", "Y (W) EDP", "Y EDT", "Y Le Parfum", "Man EDT"]
    apart += ["Pour Homme EDT", "Pour Homme EDP", "Pour Femme EDP", "Si EDP", "My EDP"]
    ids = [_plain("%s %s 100ml" % (HOUSE, title))[0] for title in apart]
    assert None not in ids and len(set(ids)) == len(apart), ids
    spelt = [
        "Maison Veyra Pour Homme EDT 100ml",
        "Maison Veyra pour Homme for Men, edT 50ml by Maison Veyra",
        "Pour Homme Maison Veyra Eau de Toilette Natural Spray 100 ML",
        "POUR HOMME (M) EDT 100ML MAISON VEYRA",
    ]
    assert {_plain(title)[0] for title in spelt} == {_id("homme", "EDT")}


OPENINGS = "Pour Homme,Man,for Men,Him,Uomo,Pour Femme,Woman,for Women,Her,Donna"
RESTS = [
    "EDT 100ml",
    "Y EDT 100ml",
    "EDT 100ml Y",
    "Be It EDT 100ml",
    "EDT 100ml Be It",
    "Original EDT 100ml",
    "EDT 100ml Original Scent",
    "New Y EDT 100ml",
    "Y Original EDT 100ml",
    "The Scent EDT 100ml",
    "EDT 100ml - Oriental Woody Perfume",
    "EDT 100ml | Oriental Woody Perfume",
    "EDT 100ml 75g",
]


@pytest.mark.parametrize("rest", RESTS)
@pytest.mark.parametrize(
    "front",
    ["%s", "New %s", "Men %s", "Women %s", "EDT %s", "100ml Maison Veyra %s"]
    + ["S. %s", "XL %s", "Veyra %s", "The Scent %s", "La %s", "Y %s"],
)
def test_rdr_plain_n10_two_perfumes_never_share_an_id(front, rest):
    """R21 to R33. A gender word may be all that tells them apart."""
    ids = [
        _plain("%s %s %s" % (HOUSE, front % word, rest))[0]
        for word in OPENINGS.split(",")
    ]
    ids = [pid for pid in ids if pid]
    assert len(set(ids)) == len(ids), ids


def test_rdr_plain_n11_a_word_may_be_a_perfume_of_one_house():
    """R27, R28, R43, R45. These words are praise, or a sign, at every other house."""
    table = importlib.import_module(RULE)._OF_ONE_HOUSE
    assert sorted(table) == ["a", "authentic", "scent"]
    for word, houses in table.items():
        sign = "~" + word if len(word) == 1 else ""
        for front in ("%s ", "The %s ") if word == "scent" else ("%s ",):
            for house in houses:
                for behind, mark in (
                    ("", ""),
                    ("Men ", "~men~bottle" + sign),
                    ("for Her ", "~women~bottle" + sign),
                ):
                    title = "%s %s%sEDT 100ml" % (house, front % word, behind)
                    want = "fragrances|%s|%s%s|EDT" % (house, word, mark)
                    assert _plain(title, house) == (want, "named"), title
        assert _plain("%s %s EDT 100ml" % (HOUSE, word))[0] is None, word
    (house,) = table["authentic"]
    man = "fragrances|%s|authentic~men~bottle|EDT" % house
    assert _plain("%s Authentic Man EDT 100ml" % house, house) == (man, "named")
    for title in ("%s Original EDT 100ml", "%s for Men Authentic EDT 100ml"):
        assert _plain(title % house, house) == (None, "nameless")


def test_rdr_plain_n15_letters_that_are_a_perfume_all_the_same():
    """R45. "CH" is one, and a house's first letter in front of its name."""
    for house, title, want in (
        ("Cassia Halden", "%s CH EDT 100ml", "cassiahalden|ch"),
        ("Zephira", "Z %s EDT 100ml", "zephira|z"),
    ):
        assert _plain(title % house, house) == ("fragrances|%s|EDT" % want, "named")
    assert _plain("Cassia Veyra CV EDT 100ml", "Cassia Veyra") == (None, "nameless")


def test_rdr_plain_n13_a_house_may_hold_a_common_word():
    """R37, R45. The one letter of a house may be its perfume."""
    assert _plain("Veyra V EDP 100ml", "Veyra")[0] == "fragrances|veyra|v|EDP"
    for house in ("Oud Veyra", "Vy Perfumes", "House of Musk"):
        pid, kind = _plain("%s Pour Homme EDP 100ml" % house, house)
        assert kind == "named" and pid.endswith("|homme|EDP"), house


def _with_house(patch, house, *others):
    """An invented house in the store key's table, with its other spellings."""
    key = importlib.import_module("app.services.kb_store_key")
    patch.setitem(key._HOUSES, house, others)
    for other in others:
        patch.setitem(key._HOUSE_OF, other, house)


@pytest.mark.parametrize(
    "table, brand, short",
    [
        (("nerohalden", "halden"), "Nero Halden", "N. Halden"),
        (("halden", "nerohalden"), "Nero Halden", "N. Halden"),
        (
            ("ysannehalden", "halden"),
            "Ysanne Halden",
            "Y. Halden",
        ),  # not the perfume "Y"
        ((), "Veyra", "S. Veyra"),  # a house that the store key does not know
        ((), "Veyra", "Z Veyra"),
        (("nerohalden", "halden"), "Nero Halden", "NH Nero Halden"),
    ],
)
def test_rdr_plain_n14_the_house_in_letters_is_no_name(table, brand, short):
    """R40, R41, R45."""
    with pytest.MonkeyPatch.context() as patch:
        if table:
            _with_house(patch, *table)
        for rest in ("EDT", "for Men EDT", "Uomo EDT", "(W) EDP"):
            title = "%s %s 100ml" % (short, rest)
            assert _today(title, brand) is None, title
            assert _plain(title, brand)[0] is None, title


def test_rdr_plain_n16_here_the_letter_is_the_perfume():
    """R40."""
    house = "Ysanne Halden"
    with pytest.MonkeyPatch.context() as patch:
        _with_house(patch, "ysannehalden", "halden")
        want = "fragrances|ysannehalden|y|EDP"
        assert _plain("Y %s EDP 100ml" % house, house) == (want, "named")


def test_rdr_plain_n17_a_third_word_of_the_house_is_no_name():
    """R45. The app's table knows one house with "Emporio"."""
    from app.services import price_service

    (group,) = [g for g in price_service._BRAND_ALIAS_GROUPS if "emporio" in g]
    house = " ".join(sorted(group - {"emporio"}, reverse=True))
    for rest in ("EDT", "for Men EDT", "Uomo EDT", "(W) EDP"):
        title = "Emporio %s %s 100ml" % (house.split()[-1], rest)
        assert _today(title, house) is None, title
        assert _plain(title, house)[0] is None, title


def test_rdr_plain_n12_a_bar_in_the_house_field_is_a_tail_too():
    """R21. Today's id reads the house field and the title as one text."""
    brand = "Maison Veyra | Paris"
    title = "Maison Veyra Paris Amber Woods EDP 100ml"
    assert _today(title, brand) is None
    assert _plain(title, brand) == (None, "tail")


def test_rdr_plain_n09_the_rule_reads_nothing_but_its_two_words():
    """No file, network, setting, log or clock; plain ASCII with LF."""
    raw = (ROOT / RULE_FILE).read_bytes()
    assert b"\r" not in raw and all(b < 128 for b in raw)
    tree = ast.parse(raw)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {"%s.%s" % (node.module, alias.name) for alias in node.names}
    assert {name.split(".")[0] for name in names} == {
        "__future__",
        "functools",
        "re",
        "typing",
        "unicodedata",
        "urllib",
        "app",
    }
    assert [n for n in names if n.startswith("url")] == ["urllib.parse.unquote"]
    # it keeps answers on single words, and only so many
    assert [n for n in names if n.startswith("func")] == ["functools.lru_cache"]
    assert importlib.import_module(RULE)._keeps.cache_info().maxsize == 4096
    called = {
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    assert not called & {"open", "eval", "exec", "print", "__import__"}


#: a title, the options of its page, and the words that say more than the title
PAGES = [
    ("Pour Homme EDT", ["Default Title"], ""),
    ("Pour Homme EDT", ["100ml", "50 ML / 1.7 oz", "100 \u0645\u0644", "50-ml"], ""),
    ("Pour Homme EDT 100ml", ["50ml", "EDT 75ml", "Pour Homme"], ""),
    ("Pour Homme EDT 100ml", ["100ml Spray"], "?"),
    ("Y EDP", ["Default title", "75 ml", "Unisex / 50ml", "100-%d9%85%d9%84"], ""),
    ("Man Eau Fraiche EDT", ["Man EDT 100ml"], ""),
    ("Pour Homme EDT 3.4 oz", ["1.7 oz", "3.4 oz"], ""),
    ("Y Extrait de Parfum", ["Extrait 50ml"], ""),
    ("Pour Homme EDT", ["Gold / 100ml", "Silver / 50ml"], "gold"),
    ("Pour Homme EDT", ["EDT 100ml", "Silver / 50ml"], "silver"),
    ("Pour Homme EDT", ["100ml", "Intense 50ml"], "intense"),
    ("Pour Homme EDT", ["Pour Femme 100ml"], "pour femme"),
    ("Pour Homme EDT", ["EDP 100ml"], "edp"),
    ("Pour Homme", ["EDT 100ml"], "edt"),
    ("Y EDP", ["Y Cedar 60ml"], "y cedar"),
    ("Y EDP", ["For Men"], "for men"),
    ("Y / My EDP", ["My", "Y"], "my"),
    ("Y EDP", ["1 / 100ml", "2 / 100ml"], "1"),
    (
        "Y EDP",
        ["\u0644\u0644\u0631\u062c\u0627\u0644"],
        "\u0644\u0644\u0631\u062c\u0627\u0644",
    ),
    # the title names both, or neither, and each option is one of them
    ("Y for Men & Women EDP", ["Men / 100ml", "Women / 80ml"], "men"),
    ("Y Unisex EDP", ["50ml", "For Her 50ml"], "for her"),
    ("Le Parfum Extrait", ["Extrait 50ml", "Parfum 50ml"], "parfum"),
    # an option that does not say clearly what it is
    ("Pour Homme EDT", ["100ml", "100ml + 10ml"], "?"),
    ("Pour Homme EDT", ["100ml & 10ml"], "?"),
    ("Pour Homme EDT", ["100ml + Spray"], "?"),
    ("Pour Homme EDT", ["100ml, 100ml"], "?"),
    ("Pour Homme EDT", ["100 \u0645\u0644 50 \u0645\u0644"], "?"),
    ("Pour Homme EDT", ["3.4 oz (1.7 oz)"], "?"),
    ("Y EDP", ["\u2642 100ml", "\u2640 100ml"], "?"),
    ("Y EDP", ["100ml", "%f0%9f%94%b4 100ml"], "?"),
    ("Y EDP", ["EDP " * 75 + "EDP"], "?"),
    ("Y EDP", ["100ml", " "], "?"),
    ("Y EDP", [None], "?"),
    ("Y EDP", [5], "?"),
]


@pytest.mark.parametrize("title, options, more", PAGES)
@pytest.mark.parametrize("shop", ["shopify", "woocommerce"])
def test_rdr_plain_n18_an_option_with_a_name_of_its_own_gets_no_id(
    shop, title, options, more
):
    """Such a title does not tell which perfume the option "Gold" is. Each option has to
    say nothing more than the title, or the page keeps today's result."""
    title = "%s %s" % (HOUSE, title)
    sold_as = [{"title": text} for text in options]
    if shop == "woocommerce":
        parts = [str(x).split(" / ") if str(x) == x else [x] for x in options]
        sold_as = [{"attributes": [{"value": part} for part in one]} for one in parts]
    alone, _kind = _plain(title)
    want = (None, "option", " + " + more) if more else (alone, "named", "")
    assert (
        alone and importlib.import_module(RULE).page_id(HOUSE, title, sold_as) == want
    )


@pytest.mark.parametrize("sold_as", [None, []])
def test_rdr_plain_n19_a_page_without_options_is_its_title(sold_as):
    page_id = importlib.import_module(RULE).page_id
    assert page_id(HOUSE, "Maison Veyra Y EDP", sold_as) == (
        _id("y", "EDP"),
        "named",
        "",
    )
    assert page_id(HOUSE, "Maison Veyra EDP", sold_as) == (None, "nameless", "")


@pytest.mark.parametrize(
    "option",
    [
        None,
        123,
        {},
        {"title": ["100ml"]},
        {"attributes": "x"},
        {"title": "100ml", "attributes": []},
        {"title": "100ml", "attributes": [None]},
        {"attributes": [{"value": "100ml"}, {"name": "Scent", "value": None}]},
        {"attributes": [{"value": "100ml"}, {"name": "Scent", "value": ""}]},
    ],
)
def test_rdr_plain_n20_an_option_that_says_nothing_is_not_known(option):
    """WooCommerce writes no value where any of the page's scents may be meant."""
    page_id = importlib.import_module(RULE).page_id
    for sold_as in ([option], [{"title": "50ml"}, option]):
        want = (None, "option", " + ?")
        assert page_id(HOUSE, "Maison Veyra Y EDP", sold_as) == want


# A house of one word: only there do both rules write the house alike, so only there
# can an id of the one be an id of the other.
SOLE = "Veyra"


def _sole(name, strength="EDP"):
    return "fragrances|veyra|%s|%s" % (name, strength)


@pytest.mark.parametrize(
    "parted, written, name",
    [
        ("El An EDP", "Elan EDP", "el-an"),
        ("Be It EDP", "Be-It EDP", "be-it"),
        ("It Be EDP", "Itbe EDP", "it-be"),
        ("El An Go EDP", "Elango EDP", "el-an-go"),
        ("El An Go EDP", "El-An-Go EDP", "el-an-go"),
        ("Y My EDP", "Ymy EDP", "y-my"),
        ("Man Go EDP", "Mango EDP", "man-go~men~bottle"),
    ],
)
def test_rdr_plain_n21_a_name_in_short_words_is_not_the_one_word(parted, written, name):
    """ "El An" and "Elan" are two perfumes. The words keep the order of the title."""
    other = _today("%s %s" % (SOLE, written), SOLE)
    pid, kind = _plain("%s %s" % (SOLE, parted), SOLE)
    assert other is not None and pid != other, "one id for two perfumes: %s" % pid
    assert (pid, kind) == (_sole(name), "named")


#: thirty words that today's id drops, each by itself or in one of the two tails
SHORT = (
    "y my be it el an si go pi la oh so xo homme man eau fraiche parfum original"
    " intense men uomo femme pour l'homme l'eau scent le ma zo"
).split()
#: a name of these words alone is one perfume in both ids
SAME = {"leparfum", "lhomme", "eau", "fraiche", "intense"}


@pytest.mark.parametrize("tail", ["EDP 100ml", "for Men EDT 100ml"])
def test_rdr_plain_n22_no_id_is_one_that_todays_rule_gives(tail):
    assert len(set(SHORT)) == 30
    ids, shared = set(), {}
    for one in SHORT:
        for two in SHORT:
            pid = _plain("%s %s %s %s" % (SOLE, one, two, tail), SOLE)[0]
            if pid is None:
                continue
            ids.add(pid)
            name = pid.split("|")[2].partition("~")[0]
            if set(name.split("-")) <= SAME:
                continue
            for text in (one + two, "%s-%s" % (one, two), "%s %s" % (one, two)):
                if _today("%s %s %s" % (SOLE, text, tail), SOLE) == pid:
                    shared[pid] = text
    # today's id writes a house of several words with a plus, this rule never does
    for one in SHORT:
        ids.add(_plain("%s %s %s" % (HOUSE, one, tail))[0])
    houses = {pid.split("|")[1] for pid in ids if pid}
    assert houses == {"veyra", "maisonveyra"}, houses
    first = sorted(shared.items())[:3]
    assert len(ids) > 150, len(ids)
    assert not shared, "%d ids of %d are today's: %s" % (len(shared), len(ids), first)


def test_rdr_plain_n23_the_mark_of_the_filing_step_names_the_house_too():
    """CONTROL. "Le Parfum" and "Leparfum" have one name in both ids. With a gender the
    mark alone tells an id of this rule from one that the filing step makes."""
    from app.services import kb_key_join as filing

    title = "Veyra Leparfum for Men EDP"
    apart = filing.own_id(_today(title, SOLE), filing.read(SOLE, title))
    pid = _plain("Veyra Le Parfum for Men EDP", SOLE)[0]
    assert apart == _sole("leparfum~veyra~men~bottle")
    assert pid == _sole("leparfum~men~bottle") != apart


@pytest.mark.parametrize(
    "house, title",
    [
        # a sign in front counts as nothing
        ("Veyra", "Veyra - Veyra by Veyra Y EDP"),
        ("Veyra", "Veyra (Veyra) by Veyra Y EDP"),
        ("Veyra", "Veyra - by Veyra Y EDP"),
        (HOUSE, "Maison Veyra - Maison Veyra by Maison Veyra Y EDP"),
        (HOUSE, "Maison Veyra (Maison Veyra) by Maison Veyra Y EDP"),
        # whatever comes before the house
        ("Veyra", "My Veyra by Veyra EDP"),
        ("Veyra", "Pour Homme Veyra by Veyra EDT 100ml"),
        (HOUSE, "My Maison Veyra by Maison Veyra EDP"),
        (HOUSE, "Pour Homme Maison Veyra by Maison Veyra EDT 100ml"),
        # a sign between the house and "by" counts as nothing too
        ("Veyra", "My (Veyra) by Veyra EDP"),
        ("Veyra", "My Veyra - by Veyra EDP"),
        (HOUSE, "Pour Homme (Maison Veyra) by Maison Veyra EDT 100ml"),
        # and so does one behind it
        ("Veyra", "My Veyra by - Veyra EDP"),
        ("Veyra", "My by Veyra by Veyra EDP"),
        # nothing in front of "by" but the house and words that name no perfume
        ("Veyra", "Veyra Perfume by Veyra My EDP"),
        ("Veyra", "Veyra for Her by Veyra My EDP"),
        # the house is compared as the store key writes it
        ("Veyra 1.5", "My Veyra 1.5 by Veyra 1.5 EDP"),
    ],
)
def test_rdr_plain_n24_the_house_on_both_sides_of_by(house, title):
    """ "Veyra by Veyra Y" may be another perfume than "Veyra Y"."""
    assert _today(title, house) is None
    assert _plain(title, house) == (None, "refused")


@pytest.mark.parametrize(
    "house, title, kind",
    [
        ("Veyra", "Veyra by Veyra Y EDP", "refused"),
        ("Veyra", "Veyra EDP by Veyra Y", "refused"),
        (HOUSE, "Maison Veyra EDP by Maison Veyra Y", "refused"),
        # nothing but the house in front, and the house somewhere behind
        ("Veyra", "Veyra by the Veyra Y EDP", "refused"),
        ("Veyra", "Veyra Y by Veyra", "named"),
        ("Veyra", "Veyra Y by Veyra EDP", "named"),
        ("Veyra", "Y EDP by Veyra", "named"),
        # the house stands on one side alone
        ("Veyra", "Perfume by Veyra My EDP", "named"),
        ("Veyra", "Veyra by Si EDP", "named"),
        ("Veyra", "My Veyra by Si EDP", "named"),
        ("Veyra", "Pour Homme EDT 100ml by Veyra", "named"),
        (HOUSE, "Maison Veyra Y by Maison Veyra EDP", "named"),
        (HOUSE, "Pour Homme EDT 100ml by Maison Veyra", "named"),
        # a part of the house is not the house, but it is no name either
        (HOUSE, "My Veyra by Maison Veyra EDP", "refused"),
    ],
)
def test_rdr_plain_n33_by_the_house_as_shops_write_it(house, title, kind):
    """CONTROL."""
    assert _plain(title, house)[1] == kind


GOLD = {"title": "Gold"}
NO_LISTS = [{}, GOLD, {"1": GOLD}, "x", "", 5, 0, False, (), (GOLD,)]


@pytest.mark.parametrize("sold_as", NO_LISTS, ids=[repr(x) for x in NO_LISTS])
def test_rdr_plain_n25_options_that_are_no_list_are_not_known(sold_as):
    page_id = importlib.import_module(RULE).page_id
    assert page_id(HOUSE, "Maison Veyra Y EDP", sold_as) == (None, "option", " + ?")


@pytest.mark.parametrize(
    "title",
    [
        "Veyra Y E D T 100ml",
        "Veyra Y E. D. T. 100ml",
        "Veyra Y E D P 100ml",
        "Veyra Y E. D. P. 100ml",
        "Veyra Pour Homme E D T 100ml",
        # today's id reads "Eau Fraiche" in both
        "Veyra Y E D T Eau Fraiche 100ml",
        "Veyra Y E D P Eau Fraiche 100ml",
    ],
)
def test_rdr_plain_n26_a_strength_that_todays_id_does_not_read(title):
    """Else "E D T" and "E D P" are one product without a strength, or with another."""
    assert _today(title, SOLE) is None
    assert _plain(title, SOLE) == (None, "refused")


SIGNS = ["\N{MAN}", "\N{WOMAN}", "\N{WHITE MEDIUM STAR}", "\N{BLACK STAR}"]
SIGNS += ["\N{DEGREE SIGN}", "\N{EIGHTH NOTE}", "\N{SERVICE MARK}"]


@pytest.mark.parametrize("sign", SIGNS, ids=[ascii(x) for x in SIGNS])
def test_rdr_plain_n27_a_picture_in_the_title_is_not_read(sign):
    """ "Y" with a man's picture and "Y" with a woman's are two perfumes. A service mark
    would be read as two letters of the name."""
    title = "Veyra Y %s EDP 100ml" % sign
    assert _today(title, SOLE) is None
    assert _plain(title, SOLE) == (None, "refused")


@pytest.mark.parametrize(
    "title",
    [
        "Veyra EDP BH",
        "Veyra EDP 100ml BH",
        "Veyra Pour Homme EDT 100ml BH",
        "Veyra Si (W) EDP 100ml BH",
        # so are these, though the word may be the name
        "Veyra EDP My 100ml",
        "100ml Veyra My EDP",
        "EDP Veyra Be It",
        # and the same word in front of the strength does not change it
        "Veyra My EDP My",
        "Veyra Be It EDP 100ml It",
    ],
)
def test_rdr_plain_n28_two_letters_behind_the_strength_or_size(title):
    """There they are a shop's code."""
    assert _today(title, SOLE) is None
    assert _plain(title, SOLE) == (None, "refused")


@pytest.mark.parametrize(
    "title",
    [
        "Veyra Body",
        "Veyra Body 200ml",
        "Veyra Body (W) 200ml",
        "Veyra BM 250ml",
        "Veyra BW 250ml",
        "Veyra HM 100ml",
        "Veyra Pour Homme AS 100ml",
        "Veyra Pour Homme EDT AS",
    ],
)
def test_rdr_plain_n29_other_goods_in_a_shops_letters(title):
    """ "Body" is one without a strength."""
    assert _today(title, SOLE) is None
    assert _plain(title, SOLE) == (None, "goods")


@pytest.mark.parametrize(
    "title, want",
    [
        # no strength is stated
        ("Veyra Y 100ml", _sole("y", "-")),
        ("Veyra Pour Homme 100ml Perfume", _sole("homme", "-")),
        # today's id says more of the strength than the store key
        ("Veyra Y Parfum Intense 100ml", _sole("y-intense", "Parfum Intense")),
        # a sign of another kind is no picture
        ("Veyra Y EDP = 100ml", _sole("y")),
        # nor is a trademark
        ("Veyra Y\N{TRADE MARK SIGN} EDP", _sole("y")),
        ("Veyra Y\N{REGISTERED SIGN} EDP", _sole("y")),
        ("Veyra Y \N{COPYRIGHT SIGN} EDP", _sole("y")),
        ("Veyra My EDP 100ml", _sole("my")),
        ("Veyra Body EDP 100ml", _sole("body")),
        ("Veyra Body (W) EDP 85ml", _sole("body~women~bottle")),
        # a name of short words in front of the strength
        ("Veyra Be It EDP", None),
        ("Veyra El An EDP", None),
        ("Veyra Y My EDP 100ml", None),
        ("Veyra Man Go EDP", None),
    ],
)
def test_rdr_plain_n34_these_stay_named(title, want):
    """CONTROL."""
    pid, kind = _plain(title, SOLE)
    assert kind == "named" and pid is not None and want in (None, pid), (pid, kind)


def _options(shop, option):
    """A page's one option as each kind of shop writes it."""
    if shop == "shopify":
        return [{"title": option}]
    return [{"attributes": [{"value": part} for part in option.split(" / ")]}]


@pytest.mark.parametrize(
    "option",
    [
        "-",
        "*",
        "100ml Spray",
        "Spray / 150ml",
        "Perfume / 100ml",
        "Natural Spray",
        "Vaporiser / 100ml",
        "New / 100ml",
        "Oil / 100ml",
        "Tester",
    ],
)
@pytest.mark.parametrize("shop", ["shopify", "woocommerce"])
def test_rdr_plain_n30_an_option_of_shop_words_says_nothing(shop, option):
    """It does not say that it is the perfume of the title."""
    page_id = importlib.import_module(RULE).page_id
    want = (None, "option", " + ?")
    for title in ("Maison Veyra Pour Homme EDT", "Maison Veyra Y EDP"):
        assert page_id(HOUSE, title, _options(shop, option)) == want, title


@pytest.mark.parametrize(
    "option, homme, y",
    [
        ("Default Title", "", ""),
        ("100ml", "", ""),
        ("50 ML / 1.7 oz", "", ""),
        ("50ml / -", "", ""),
        ("Unisex / 50ml", "unisex", ""),
        ("Unisex", "unisex", ""),
        ("Men", "", "men"),
        ("Mens / 50ml", "", "mens"),
        ("Pour Homme", "", "pour homme"),
        ("Male", "male", "male"),
        ("EDT 75ml", "", "edt"),
        ("EDP 75ml", "edp", ""),
        ("Eau de Parfum", "eau de parfum", ""),
        ("Parfum", "parfum", "parfum"),
    ],
)
@pytest.mark.parametrize("shop", ["shopify", "woocommerce"])
def test_rdr_plain_n35_a_size_a_strength_or_a_gender_says_something(
    shop, option, homme, y
):
    """CONTROL. homme, y: what the option says beyond each of the two titles."""
    page_id = importlib.import_module(RULE).page_id
    for title, pid, more in (
        ("Maison Veyra Pour Homme EDT", _id("homme", "EDT"), homme),
        ("Maison Veyra Y EDP", _id("y", "EDP"), y),
    ):
        want = (None, "option", " + " + more) if more else (pid, "named", "")
        assert page_id(HOUSE, title, _options(shop, option)) == want, title


def _ours(brand, product_id):
    """Whether the rule's file calls an id one that this rule alone gives."""
    ours = getattr(importlib.import_module(RULE), "ours", None)
    assert ours is not None, "the rule has no function ours(brand, product_id)"
    return ours(brand, product_id)


@pytest.mark.parametrize(
    "house, title, name",
    [
        ("Veyra", "Veyra El An EDP", "el-an"),
        ("Veyra", "Veyra Be It (W) EDP", "be-it~women~bottle"),
        ("Veyra", "Veyra Man Go EDP", "man-go~men~bottle"),
        ("Veyra", "Veyra Homme Original EDP", "homme-original~men~bottle"),
        ("Veyra", "Veyra K Si (M) EDP", "k-si~men~bottle~k~si"),
        ("Veyra", "Veyra Y My (M) EDP", "y-my~men~bottle~my-y"),
        ("Veyra", "Veyra Y Le Parfum EDP", "y-leparfum"),
        ("Veyra", "Veyra Y Eau Fraiche EDP", "y-eau-fraiche"),
        (HOUSE, "Maison Veyra El An EDP", "el-an"),
    ],
)
def test_rdr_plain_n31_an_id_of_this_rule_is_known(house, title, name):
    """The product's id and each size's, and also by the house as the id writes it."""
    pid = _plain(title, house)[0]
    written = house.replace(" ", "").lower()
    assert pid == "fragrances|%s|%s|EDP" % (written, name)
    for brand in (house, written):
        for its_id in (pid, pid + "|100", pid + "|-"):
            assert _ours(brand, its_id), (brand, its_id)


#: ids of today's rule, and those that the filing step makes of them
ORDINARY = [
    ("Testhouse", "fragrances|testhouse|ember-nine|EDP"),
    ("Testhouse", "fragrances|testhouse|ember-nine~testhouse~men~bottle|EDP"),
    ("Testhouse", "fragrances|testhouse|ember-nine~testhouse~men~set~100+10|EDP"),
    # with a word of the shop that today's rule drops
    ("Testhouse", "fragrances|testhouse|ember-nine-perfume-spray|EDP"),
    ("Veyra", "fragrances|veyra|elan-perfume-spray|EDP"),
    ("Veyra", "fragrances|veyra|elan~veyra~men~bottle|EDP"),
    ("Velmora", "fragrances|velmora|night-1|EDP"),
    ("Maison Veyra", "fragrances|maisonveyra|packaging|EDT"),
    ("Maison Veyra", "fragrances|maison+veyra|amber-night|EDP"),
    ("maison+veyra", "fragrances|maison+veyra|amber-night|EDP"),
    # a plus in the house's part is a no at once, whatever brand is asked with it
    ("maison+veyra", "fragrances|maison+veyra|plus|EDP"),
    ("Maison Veyra", "fragrances|maison+veyra|el-an|EDP"),
    ("Veyra", "fragrances|maison+veyra|el-an|EDP"),
    # both rules give these: no id of this rule alone
    ("Veyra", "fragrances|veyra|leparfum|EDP"),
    ("Veyra", "fragrances|veyra|leparfum~men~bottle|EDP"),
    ("Veyra", "fragrances|veyra|eau-fraiche|EDT"),
    # words that the store key drops too, beside a word of both rules
    ("Veyra", "fragrances|veyra|leparfum-perfume-spray|EDP"),
    # asked with a house that is not the id's
    ("Amber Dusk", "fragrances|veyra|amber|EDP"),
    ("Dusk", "fragrances|veyra|veyra|EDP"),
    # another shop may write this house as one word
    ("Maison Veyra", "fragrances|maisonveyra|veyra|EDP"),
]
#: Today's rule takes sizes, counts and strengths out of a title before it takes the
#: hyphens out of a word, and it reads a house's number and a word behind it as a count:
#: a house, a title and its id today
HIDDEN = [
    ("Veyra", "Veyra Homme EDP 100-ml", "100ml|EDP"),
    ("Veyra", "Veyra Homme Eau de Perfume 100-ml", "100ml-eau|-"),
    ("Veyra", "Veyra Homme EDP 3.4-oz", "3.4oz|EDP"),
    ("Veyra", "Veyra Homme EDP 100ml 1-Year Warranty", "1year|EDP"),
    ("Veyra", "Veyra Homme E-D-P 100ml", "edp|-"),
    ("Veyra", "Veyra Y~Ember EDP", "y~ember|EDP"),
    ("Veyra", "Veyra SPF-50 EDP", "spf50|EDP"),
    ("1907", "1907 The Count EDC", "count|EDC"),
    # the word that the rule puts beside each word that it asks
    ("Veyra", "Veyra Last-Word EDP", "lastword|EDP"),
    # today's rule reads these two in another way when they stand in a title again
    ("Veyra", "Veyra Homme Par-fum! 100ml", "parfum!|-"),
    ("Veyra", "Veyra Homme El:-:Me EDP", "el::me|EDP"),
]
#: every pair of these is a title: names, numbers, short words and words of the shop
PLAIN_WORDS = (
    "amber night cedar red vip 30 5 no my x spray bottle gift body oud".split()
)


def test_rdr_plain_n32_an_id_that_todays_rule_can_give_is_not_this_rules():
    """No ordinary product may be taken for one of this rule, whatever its name holds."""
    assert _plain("Veyra El An EDP", SOLE)[0] == _sole("el-an")
    assert _ours(SOLE, _sole("el-an"))
    ids = list(ORDINARY)
    for one in ("Elan", "Be-It", "5", "Red", "Amber Cedar Night", "Night 30 Vip"):
        ids.append((SOLE, _today("Veyra %s EDP" % one, SOLE)))
    for one in PLAIN_WORDS:
        for two in PLAIN_WORDS:
            pid = _today("Veyra %s %s EDP 100ml" % (one, two), SOLE)
            ids += [(SOLE, pid)] if pid else []
    ids += [(house, _today(title, house)) for house, title, _ in HIDDEN]
    assert len(ids) > 150 and None not in [pid for _brand, pid in ids]
    wrong = [pid for brand, pid in ids if _ours(brand, pid)]
    wrong += [pid for brand, pid in ids if _ours(brand, pid + "|100")]
    assert wrong == [], wrong


@pytest.mark.parametrize("house, title, name", HIDDEN, ids=[x[1] for x in HIDDEN])
def test_rdr_plain_n37_a_word_that_hides_in_a_title_of_today(house, title, name):
    """Asked by itself, today's rule drops such a word; in this title it keeps it."""
    pid = _today(title, house)
    assert pid == "fragrances|%s|%s" % (house.lower(), name)
    for brand in (house, house.lower()):
        for its_id in (pid, pid + "|100"):
            assert not _ours(brand, its_id), "called this rule's: %s" % its_id


LE_PARFUM = "%s Le Parfum Vaporiser EDP"


@pytest.mark.parametrize(
    "house, title, other, its_title",
    [
        # a word of the house, which another shop writes as one word
        (HOUSE, "%s Veyra EDP", "MaisonVeyra", "%s Veyra My EDP"),
        (HOUSE, "%s Veyra (M) EDP", "MaisonVeyra", "%s Veyra~men~bottle EDP"),
        ("Zoe Halden", "%s Zoe EDP", "ZoeHalden", "%s The Zoe EDP"),
        # a number of the house in front of a word that counts
        ("1907", "%s Count EDC", "1907", "%s The Count EDC"),
        # a count or a dose in one word
        ("Veyra", "%s 1Year EDP", "Veyra", "%s Homme 1-Year EDP"),
        ("Veyra", "%s 30Capsules EDP", "Veyra", "%s Homme 30-Capsules EDP"),
        ("Veyra", "%s SPF50 EDP", "Veyra", "%s Homme SPF-50 EDP"),
        # a word that today's id drops as it stands, and keeps with a sign inside
        ("Veyra", LE_PARFUM, "Veyra", "%s My Leparfum EDP Vapori-ser"),
        ("Veyra", LE_PARFUM, "Veyra", "%s My Leparfum EDP Vapori'ser"),
        ("Veyra", LE_PARFUM, "Veyra", "%s My Leparfum EDP Vapori\u2019ser"),
        ("Veyra", LE_PARFUM, "Veyra", "%s My Leparfum EDP Vapori\uff0bser"),
        ("Veyra", LE_PARFUM, "Veyra", "%s My Leparfum EDP V-aporis-er"),
    ],
)
def test_rdr_plain_n38_no_id_that_a_title_has_today(house, title, other, its_title):
    """However the other shop writes the house or the word."""
    today, title = _today(its_title % other, other), title % house
    assert today is not None and _today(title, house) is None
    pid, kind = _plain(title, house)
    assert pid != today, "one id for two titles: %s" % pid
    assert (pid, kind) == (None, "refused")


#: the signs that today's id takes out of a word without parting it
INSIDE = [
    "-",
    "'",
    "\u2018",
    "\u2019",
    "\uff0b",
    "\u2122",
    "\u00ae",
    "\u00a9",
    "\u0301",
]


@pytest.mark.parametrize("sign", INSIDE, ids=[ascii(x) for x in INSIDE])
def test_rdr_plain_n40_a_word_is_asked_with_each_sign_inside(monkeypatch, sign):
    """A title may write a word like this, and today's id then holds the word. If today's
    rule keeps a word in one of these spellings, it is no name here."""
    assert _today("Veyra Am%sber EDP" % sign, SOLE) == _sole("amber")
    rule = importlib.import_module(RULE)
    for word in ("body", "si"):
        title = "Veyra %s EDP 100ml" % word.title()
        assert _plain(title, SOLE) == (_sole(word), "named")
    today, got = rule._today, {}
    for hidden in ("body", "b_ody", "bo_dy", "bod_y", "b_o_d_y", "si", "s_i"):
        word = hidden.replace("_", "")
        title = "Veyra %s EDP 100ml" % word.title()
        written = "lastword " + hidden.replace("_", sign)

        def keeps_it(brand, text, written=written, word=word):
            parts = today(brand, text)
            return [*parts[:2], word, *parts[3:]] if written in text else parts

        with monkeypatch.context() as patch:
            patch.setattr(rule, "_today", keeps_it)
            _forget_answers()
            got[hidden] = _plain(title, SOLE)
    named = {word: said for word, said in got.items() if said != (None, "refused")}
    assert named == {} and len(got) == 7, named


def test_rdr_plain_n41_a_word_of_more_than_24_letters_is_kept_without_a_question(
    monkeypatch,
):
    """Such a word is no name here, and the rule asks today's rule nothing about it. A
    word of 24 letters is asked as it stands and with each sign inside it."""
    rule = importlib.import_module(RULE)
    today, asked, got = rule._today, [], {}

    def counts_it(brand, text):
        asked.append(text.startswith("lastword "))
        return today(brand, text)

    monkeypatch.setattr(rule, "_today", counts_it)
    for letters in (24, 25, 130):
        word = ("velmor" * 22)[:letters]
        _forget_answers()
        asked.clear()
        # today's rule drops a word of the house in every spelling
        kind = _plain("%s Pour Homme EDP 100ml" % word, "%s Veyra" % word)
        got[letters] = kind, sum(asked)
    want = {24: ((None, "no_house"), 1 + len(INSIDE) * 24)}
    want |= {letters: ((None, "refused"), 0) for letters in (25, 130)}
    assert got == want, got


def test_rdr_plain_n42_a_name_of_more_than_eight_words_gets_no_id_without_a_question(
    monkeypatch,
):
    """No word of such a name is asked, of a title or of an id. A name of eight words is
    asked as before, and a word of both rules is not counted."""
    rule = importlib.import_module(RULE)
    today, asked, got = rule._today, [], {}

    def counts_it(brand, text):
        asked.append(text.startswith("lastword "))
        return today(brand, text)

    monkeypatch.setattr(rule, "_today", counts_it)
    eight = "Y My Be It El An Si Go"
    beside, nine = eight + " Le Parfum", eight + " Zo"
    # a word of two letters has one place for a sign; each word is asked with both
    # spellings of the house
    number = 2 * (1 + 7 * (1 + len(INSIDE)))
    want = {
        eight: ((_sole("y-my-be-it-el-an-si-go"), "named"), number),
        beside: ((_sole("y-my-be-it-el-an-si-go-leparfum"), "named"), number),
        nine: ((None, "refused"), 0),
    }
    for name in want:
        _forget_answers()
        asked.clear()
        got[name] = _plain("Veyra %s EDP 100ml" % name, SOLE), sum(asked)
    assert got == want, got
    for name, is_ours, questions in (
        ("y-my-be-it-el-an-si-go", True, number),
        ("y-my-be-it-el-an-si-go-leparfum", True, number),
        ("y-my-be-it-el-an-si-go-zo", False, 0),
    ):
        _forget_answers()
        asked.clear()
        answer = _ours(SOLE, _sole(name)), sum(asked)
        assert answer == (is_ours, questions), "%s: %s" % (name, answer)


#: every ASCII sign, the dashes and the apostrophes
SIGNS = string.punctuation + (
    "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"
    "\u2018\u2019\u201a\u201b\u02b9\u02bb\u02bc\u00b4\u2032\uff07"
)


def test_rdr_plain_n43_the_signs_that_todays_id_takes_out_are_the_rules_signs():
    """Today's id itself is asked which signs it takes out of a word: the rule must ask
    each of them. A wide sign that today's id reads as a plain one counts as it."""
    asked = getattr(importlib.import_module(RULE), "_INSIDE", "")
    amber = _sole("amber")
    assert _today("Veyra Amber EDP", SOLE) == amber
    out = [x for x in SIGNS if _today("Veyra Am%sber EDP" % x, SOLE) == amber]
    assert {"-", "'", "\u2018", "\u2019"} <= set(out), ascii(out)
    plain = {sign: unicodedata.normalize("NFKD", sign) for sign in out}
    new = [
        x for x in out if x not in asked and (plain[x] == x or plain[x] not in asked)
    ]
    assert new == [], "not asked by the rule: %s" % ascii(new)


def test_rdr_plain_n36_an_odd_id_is_not_this_rules():
    """It is no fault, and in doubt the answer is no."""
    assert _plain("Veyra Y My EDP", SOLE)[0] == _sole("y-my")
    assert _ours(SOLE, _sole("y-my"))
    for brand in (None, 5, [], "", "  ", "|", "Veyra | Paris"):
        assert not _ours(brand, _sole("y-my")), brand
    for pid in (
        None,
        5,
        [],
        "",
        "|",
        "|||",
        "fragrances",
        "fragrances|",
        "fragrances|veyra",
        "fragrances|veyra|y",  # too few parts
        "skincare|veyra|y|EDP",
        "fragrances|veyra||EDP",
        "fragrances|veyra|-|EDP",
        "fragrances|veyra|y-perfume-spray|EDP",
        "fragrances|veyra|~men~bottle|EDP",
        "fragrances|veyra|~men~bottle~y|EDP",
        "fragrances|veyra|y|",  # an empty part
        "fragrances|veyra|y|EDP|",
        "fragrances||y|EDP",
        "fragrances|veyra|y|EDP|100|x",  # too many parts
        # marks that this rule does not write
        "fragrances|veyra|y~men|EDP",
        "fragrances|veyra|y~veyra~men~bottle|EDP",
        "fragrances|veyra|y~men~tester|EDP",
        "fragrances|veyra|y~men~bottle~z|EDP",
        "fragrances|veyra|y~men~bottle~|EDP",
    ):
        assert not _ours(SOLE, pid), pid


@pytest.mark.parametrize(
    "name", ["Y", "EL-AN", "\u00e9l-an", "y!", "be-it.", "K~men~bottle"]
)
def test_rdr_plain_n39_a_word_that_the_store_key_writes_otherwise(name):
    """This rule writes each word as the store key reads it: in small letters, without
    an accent, with no sign at its end."""
    assert _plain("Veyra El An EDP", SOLE)[0] == _sole("el-an")
    assert _ours(SOLE, _sole("el-an")) and _ours(SOLE, _sole("k~men~bottle"))
    assert not _ours(SOLE, _sole(name)), "called this rule's: %s" % ascii(name)


# ---------------------------------------------------------------------------
# the reader
# ---------------------------------------------------------------------------

#: seven named titles, one with an id today, and one of six other kinds
FEED = [
    "Pour Homme EDT 100ml",
    "Amber Night EDP 100ml",
    "Y EDP 100ml",
    "Man EDT 100ml",
    "EDP 75ml",
    "Uomo EDT 100ml",
    "Si EDP 100ml",
    "Pour Homme Deodorant 150ml",
    "Zo EDP 100ml",
    "Pour Femme (M) EDP 100ml",
    "My EDP 100ml",
    "W EDP 75ml",
    "Pour Homme EDT 100ml | The Corner Shop",
    "Man Be It EDT 100ml",
]
OWN = [
    _id(*pair)
    for pair in (
        ("homme", "EDT"),
        ("y", "EDP"),
        ("man", "EDT"),
        ("uomo", "EDT"),
        ("si", "EDP"),
    )
]
OWN += [_id("zo", "EDP"), _id("my", "EDP")]


def _woo(titles, host=WOO, house=HOUSE):
    listed = [
        d09._woo_product(
            id=n,
            name="%s %s" % (house, title),
            sku="S%d" % n,
            brands=[{"name": house}],
            permalink="https://%s/product/p-%d/" % (host, n),
        )
        for n, title in enumerate(titles, 1)
    ]
    return "woo_store_json", "/wp-json", d09._woo_page(listed)


def _shopify(titles):
    listed = [
        d09._shop_product(
            n, title="%s %s" % (HOUSE, title), vendor=HOUSE, handle="p-%d" % n
        )
        for n, title in enumerate(titles, 1)
    ]
    return "shopify", "/products.json", d09._shop_page(listed)


def _run(monkeypatch, tmp_path, caplog, shops, plain=None, mode="apply"):
    """One run of the reader over shops: host -> (mechanism, path, answer)."""
    common, fw = d09._mods()
    d09._set(monkeypatch, SWITCH, plain)
    merchants, routes = [], {}
    for rank, (host, (mechanism, path, answer)) in enumerate(shops.items(), 1):
        merchants.append(d09._merchant(host, mechanism=mechanism, rank=rank))
        routes["https://%s%s" % (host, path)] = answer
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    path = tmp_path / "report.json"
    assert d09._run(fw, mode, monkeypatch, ["--report", str(path)]) == 0
    lines = [r.getMessage() for r in caplog.records[start:] if r.name in d09.G2_LOGGERS]
    rig.plain = [line.split("] ", 1)[1] for line in lines if "] plain" in line]
    rig.lines = [line for line in lines if "] plain" not in line]
    rig.report = d09._report(path)
    return rig


def _seen(rig):
    """All that a run leaves, but for the unit's own lines."""
    rows = {table: rig.client.rows(table) for table in TABLES}
    return hra._digest(rig.report), rows, rig.events, rig.lines, rig.sleeps, rig.fetches


def _host(rig, host=WOO):
    (entry,) = [entry for entry in rig.report["hosts"] if entry["host"] == host]
    return entry


def _ids(rig):
    return [row["id"] for row in rig.client.rows("kb_products")]


def _numbers(line):
    return {key: int(value) for key, value in re.findall(r"(\w+)=(\d+)", line)}


COUNTS = dict(zip(KINDS, (7, 0, 1, 1, 1, 1, 0, 1, 0, 1, 0)))


def _samples(rig, host=WOO):
    """The (kind, id, house field, title) of a host's sample lines."""
    form = r"plain_sample host=%s kind=(\w+) id=(.+?) house=(.+?) title=(.*)"
    form %= re.escape(host)
    return [found.groups() for line in rig.plain if (found := re.fullmatch(form, line))]


def _wanted(titles):
    """What the sample lines must hold for a feed: every title that has no id today."""
    full = ["%s %s" % (HOUSE, title) for title in titles]
    read = [(_plain(title), title) for title in full if _today(title) is None]
    return [(kind, pid or "-", HOUSE, title) for (pid, kind), title in read]


def test_rdr_plain_h01_off_is_the_reader_of_today(monkeypatch, tmp_path, caplog):
    """CONTROL, H01, H09: absent and every word for off: one run, and the rule is not even imported."""
    monkeypatch.delitem(sys.modules, RULE, raising=False)
    package, module = RULE.split(".")  # an earlier row leaves the module there too
    importlib.import_module(package)
    monkeypatch.delattr(sys.modules[package], module, raising=False)
    shops = {WOO: _woo(FEED), SHOP: _shopify(FEED)}
    absent = _run(monkeypatch, tmp_path, caplog, shops)
    assert _ids(absent) == [_today("%s %s" % (HOUSE, FEED[1]))] * 2
    assert [_host(absent, h)["counts"]["no_identity"] for h in (WOO, SHOP)] == [13, 13]
    for word in [w for w in d09.OFF_SPELLINGS if w is not None] + ["dry", "applied"]:
        rig = _run(monkeypatch, tmp_path, caplog, shops, plain=word)
        assert _seen(rig) == _seen(absent) and rig.plain == [], word
    assert RULE not in sys.modules


def test_rdr_plain_h02_true_counts_and_keeps_todays_result(
    monkeypatch, tmp_path, caplog
):
    """H02 to H05, H14 to H17. The kinds of a host add up to its no_identity."""
    empty = ["EDP %dml" % size for size in (30, 40, 50, 60, 75, 80)]
    shops = {WOO: _woo(FEED), SHOP: _shopify(empty)}
    today = _run(monkeypatch, tmp_path, caplog, shops)
    rig = _run(monkeypatch, tmp_path, caplog, shops, plain="true")
    assert _seen(rig) == _seen(today)
    heads = [line for line in rig.plain if line.startswith("plain host=")]
    assert [line.split()[1] for line in heads] == ["host=" + WOO, "host=" + SHOP]
    assert _numbers(heads[0]) == COUNTS
    assert _numbers(heads[1]) == dict.fromkeys(KINDS, 0) | {"nameless": 6}
    for host, line in zip((WOO, SHOP), heads):
        lost = _host(rig, host)["counts"]["no_identity"]
        assert sum(_numbers(line).values()) == lost
    total = rig.plain[-1]
    assert total.startswith("plain_total ")
    assert _numbers(total) == COUNTS | {"nameless": 7}
    # all seven names with their ids, five titles of a kind that nobody has to read
    assert _samples(rig) == _wanted(FEED)
    assert [pid for kind, pid, *_ in _samples(rig) if kind == "named"] == OWN
    assert _samples(rig, SHOP) == _wanted(empty)[:5]
    assert len(rig.plain) == 2 + 13 + 5 + 1


def test_rdr_plain_h10_a_hundred_titles_of_the_kinds_that_are_read(
    monkeypatch, tmp_path, caplog
):
    """H18. The four kinds that decide about apply, up to a limit of their own."""
    _common, fw = d09._mods()
    assert (fw.PLAIN_READ_CAP, fw.PLAIN_SAMPLE_CAP) == (100, 5)
    assert set(fw.PLAIN_READ_KINDS) == {"named", "no_house", "tail", "gender_lost"}
    monkeypatch.setattr(fw, "PLAIN_READ_CAP", 1)
    monkeypatch.setattr(fw, "PLAIN_SAMPLE_CAP", 2)
    feed = [title for title in FEED if title != FEED[1]]
    feed += ["EDP 50ml", "EDP 80ml", "Y EDP 100ml |", "Man Y Si EDP 100ml"]
    names = ["Pour Homme EDT 100ml", "Pour Femme EDP 100ml"]
    shops = {WOO: _woo(feed), SHOP: _woo(names, SHOP, house="Original")}
    rig = _run(monkeypatch, tmp_path, caplog, shops, plain="true")
    first = ("no_house", "-", "Original", "Original " + names[0])
    assert _samples(rig, SHOP) == [first]
    shown = [kind for kind, *_ in _samples(rig)]
    assert {kind: shown.count(kind) for kind in shown} == {
        "named": 1,
        "tail": 1,
        "gender_lost": 1,
        "nameless": 2,
        "goods": 1,
        "two_genders": 1,
        "refused": 1,
    }


@pytest.mark.parametrize("shop", [_woo, _shopify], ids=["woo", "shopify"])
def test_rdr_plain_h03_apply_stores_them_in_every_table(
    monkeypatch, tmp_path, caplog, shop
):
    """H02, H06, H10."""
    shops = {WOO: shop(FEED)}
    today = _run(monkeypatch, tmp_path, caplog, shops)
    rig = _run(monkeypatch, tmp_path, caplog, shops, plain="apply")
    kept = _ids(today)
    assert _ids(rig) == [OWN[0], *kept, *OWN[1:]]
    row = rig.client.rows("kb_products")[0]
    assert (row["brand"], row["name"]) == (HOUSE, "%s %s" % (HOUSE, FEED[0]))
    assert row["concentration"] == "EDT"
    variants = {v["id"]: v["product_id"] for v in rig.client.rows("kb_variants")}
    assert set(variants.values()) == {*OWN, *kept}
    assert {variants[o["variant_id"]] for o in rig.client.rows("kb_offers")} == {
        *OWN,
        *kept,
    }
    assert (_host(today)["kept"], _host(rig)["kept"]) == (1, 8)
    assert (
        _host(today)["counts"]["no_identity"],
        _host(rig)["counts"]["no_identity"],
    ) == (13, 6)
    assert not [key for key in _host(rig)["counts"] if "plain" in key]
    assert _numbers(rig.plain[0]) == COUNTS and len(rig.plain) == 2
    assert [f["url"] for f in rig.fetches] == [f["url"] for f in today.fetches]


def test_rdr_plain_h11_the_options_of_a_page_are_asked(monkeypatch, tmp_path, caplog):
    """One page, two perfumes in its options: today's result, and the person sees why.
    The same for a page that says it holds several goods and names none of them."""
    options = [
        dict(d09._fx()["shopify_product"]["variants"][0], id=n, title=text, barcode="")
        for n, text in enumerate(("Gold / 100ml", "Silver / 50ml"), 1)
    ]
    title = "Maison Veyra Pour Homme EDT"
    page = d09._shop_product(1, title=title, vendor=HOUSE, variants=options)
    gold = [{"id": 1, "attributes": [{"name": "Scent", "value": "gold"}]}]
    listed = [
        d09._woo_product(
            id=n,
            name=title,
            brands=[{"name": HOUSE}],
            permalink="https://%s/product/p-%d/" % (WOO, n),
            type=kind,
            variations=variations,
        )
        for n, (kind, variations) in enumerate(
            (("variable", gold), ("variable", []), ("grouped", None)), 1
        )
    ]
    shops = {
        SHOP: ("shopify", "/products.json", d09._shop_page([page])),
        WOO: ("woo_store_json", "/wp-json", d09._woo_page(listed)),
    }
    today = _run(monkeypatch, tmp_path, caplog, shops)
    for word in ("true", "apply"):
        rig = _run(monkeypatch, tmp_path, caplog, shops, plain=word)
        assert _seen(rig) == _seen(today) and _ids(rig) == []
        assert _numbers(rig.plain[-1]) == dict.fromkeys(KINDS, 0) | {"option": 4}
        shown = [
            ("option", "-", HOUSE, "%s + %s" % (title, option))
            for option in ("gold", "?", "?")
            if word == "true"
        ]
        assert _samples(rig, SHOP) == shown[:1] and _samples(rig) == shown


def test_rdr_plain_h12_a_name_that_the_app_refuses_counts_on_no_side(monkeypatch):
    """A cut night is written when the app can show more from it than from the store. The
    stored price step refuses names this short, but not every one of them ("scent"), and
    names with a second strength, whatever stands before it."""
    _common, fw = d09._mods()
    walk = fw.HostWalk({"host": WOO}, {"mechanism": "woo_store_json"})
    amber, scent, short, man = (
        [pid + size for size in ("|50", "|100", "|200")]
        for pid in (
            _today("Maison Veyra Amber Night EDP"),
            _id("scent", "EDP"),
            _id("y~men~bottle~y", "EDP"),
            _id("homme", "EDP"),
        )
    )
    second = [
        _id(name, strength) + "|50"
        for name, strength in (
            ("leparfum", "EDP"),
            ("y-leparfum", "EDP"),
            ("scent-leparfum", "EDP"),
            ("eau-fraiche~men~bottle", "EDT"),
            ("y-eau-fraiche", "EDT"),
            ("scent-eau-fraiche", "EDT"),
            ("leparfum", "Parfum"),
            ("eau-fraiche~men~bottle", "Eau Fraiche"),
        )
    ]
    # the second is an ordinary name: a word that is also a part of a house's name
    whole, paris = [_id("scent-leparfum", "Parfum") + "|50"], [
        _id("paris", "EDP") + "|50"
    ]
    walk.cut = "wait"
    # tonight, what the store shows, what it holds at two prices; is tonight written: at
    # apply, and in every other mode
    for tonight, still, doubled, kept, today in (
        (amber[:2] + short + man, amber, [], False, True),  # no gain
        (amber[:2], amber[:1] + short + man, [], True, False),  # no loss
        (amber[:2] + short[:1], amber[:1], short[:1], True, False),
        (amber[:2] + scent[:1], amber[:1] + scent, [], False, False),
        (amber[:2] + scent, amber, [], True, True),
        (["odd"] + amber[:2], amber[:1], [], True, True),
        *((amber[:2] + [size], amber[:2], [], False, True) for size in second),
        *((amber[:2], amber[:1] + [size], [], True, False) for size in second),
        (amber[:2] + whole, amber[:2], [], True, True),
        (amber[:2], amber[:1] + whole, [], False, False),
        (amber[:2] + paris, amber[:2], [], True, True),
        (amber[:2], amber[:1] + paris, [], False, False),
    ):
        walk.offer_rows = [{"variant_id": size} for size in tonight]
        monkeypatch.setattr(fw, "_shown", lambda rows: (set(tonight), set()))
        monkeypatch.setattr(fw, "_standing", lambda *_: (set(still), set(doubled)))
        for walk.plain_mode in ("off", "dry", "apply"):
            want = kept if walk.plain_mode == "apply" else today
            assert fw._keep_cut(None, walk, "apply", {}) is want, (tonight, still)


def test_rdr_plain_h04_no_other_listing_moves(monkeypatch, tmp_path, caplog):
    """H07. A shop whose titles all have an id today: apply is today's run."""
    feed = ["Amber Night EDP 100ml", "Homme Intense EDT 100ml", "Cedar Hill EDP 50ml"]
    shops = {WOO: _woo(feed), SHOP: _shopify(feed)}
    today = _run(monkeypatch, tmp_path, caplog, shops)
    rig = _run(monkeypatch, tmp_path, caplog, shops, plain="apply")
    assert _seen(rig) == _seen(today) and len(_ids(rig)) == 6
    assert [_numbers(line) for line in rig.plain] == [dict.fromkeys(KINDS, 0)] * 3


@pytest.mark.parametrize("word", ["true", "apply"])
def test_rdr_plain_h05_a_fault_leaves_todays_result(
    monkeypatch, tmp_path, caplog, word
):
    """H08."""
    shops = {WOO: _woo(FEED)}
    today = _run(monkeypatch, tmp_path, caplog, shops)

    def broken(brand, title):
        raise RuntimeError("invented")

    monkeypatch.setattr(importlib.import_module(RULE), "plain_id", broken)
    rig = _run(monkeypatch, tmp_path, caplog, shops, plain=word)
    assert _seen(rig) == _seen(today)
    assert _numbers(rig.plain[0]) == dict.fromkeys(KINDS, 0) | {"error": 13}
    assert rig.plain[1] == "plain_fault host=%s (RuntimeError)" % WOO
    assert len(rig.plain) == 3


def test_rdr_plain_h06_the_switch_is_read_once_a_run(monkeypatch, tmp_path, caplog):
    """H11."""
    common, _fw = d09._mods()
    asked, real = [], common.run_mode
    monkeypatch.setattr(
        common, "run_mode", lambda flag: asked.append(flag) or real(flag)
    )
    _run(
        monkeypatch,
        tmp_path,
        caplog,
        {WOO: _woo(FEED), SHOP: _shopify(FEED)},
        plain="apply",
    )
    assert asked.count(SWITCH) == 1


def test_rdr_plain_h07_the_filing_step_leaves_these_ids(monkeypatch, tmp_path, caplog):
    """H12. The filing step (CK2b-P2-5) would file such a listing under a stored product
    with an equal key, whatever else is filed there; an id of this rule names its house
    and its gender already."""
    hook = pytest.importorskip("tests.test_ck2b_p2_5_hook")

    noisy = "fragrances|maisonveyra|packaging|EDT"
    stored = [hook._stored(noisy, HOUSE, "Maison Veyra Pour Homme EDT Packaging")]
    shops = {hook.ONE: [hook._listing(0, "%s %s" % (HOUSE, FEED[0]), vendor=HOUSE)]}
    monkeypatch.setenv(SWITCH, "apply")
    for word in (None, "apply"):
        rig = hook._run(
            monkeypatch, tmp_path, caplog, shops, split=word, join=word, stored=stored
        )
        assert _ids(rig) == [OWN[0]], word
        on = [line for line in rig.lines if " key_rule split=apply join=apply " in line]
        assert len(on) == (word is not None) and all("index_failed=0" in x for x in on)


def test_rdr_plain_h08_the_deploy_and_the_formatter_know_the_files():
    watched = json.loads(
        (ROOT / "railway.feedwalker.json").read_text(encoding="utf-8")
    )["build"]["watchPatterns"]
    for path in (
        RULE_FILE,
        "app/services/kb_key_join.py",
        "app/services/kb_store_key.py",
        "app/services/kb_parse.py",
        "app/services/spec_spine_service.py",
    ):
        assert path in watched, path
    assert watched[-1] == "railway.feedwalker.json"
    listed = (
        (ROOT / ".github" / "black-clean-paths.txt")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert RULE_FILE in listed and "tests/test_rdr_plain.py" in listed


def test_rdr_plain_h09_log_hygiene():
    calls = [
        (f, call)
        for f, call in hra._logger_calls()
        if isinstance(f, ast.Constant) and " plain" in str(f.value)
    ]
    assert len(calls) == 5
    for form, call in calls:
        assert (
            "%" not in form.value.replace("%s", "").replace("%d", "")
            and not call.keywords
        )
        assert not [
            node
            for node in ast.walk(call)
            if isinstance(node, (ast.JoinedStr, ast.BinOp))
        ]


# ---------------------------------------------------------- the filing step's index
def _hook(monkeypatch, tmp_path):
    """The bench of the filing step, with its own list of shops whose titles end with
    their house."""
    hook = importlib.import_module("tests.test_ck2b_p2_5_hook")
    listed = tmp_path / "title_houses.json"
    listed.write_text(json.dumps({"hosts": [hook.TWO]}), encoding="utf-8")
    monkeypatch.setattr(d09._mods()[1], "TITLE_HOUSES_FILE", str(listed))
    return hook


def _filed(hook, first, *more):
    """The store after a night that filed this title by the plain names' rule."""
    pid = _plain(first, SOLE)[0]
    assert pid is not None, first
    return [hook._stored(pid, SOLE, first), *more]


def _kept_rules(monkeypatch):
    """The filing rules that the reader makes, one a run."""
    _common, fw = d09._mods()
    made, real = [], fw._key_rule
    monkeypatch.setattr(
        fw, "_key_rule", lambda client: made.append(real(client)) or made[-1]
    )
    return made


ELAN_MEN = "Veyra Elan for Men EDP 100ml"
#: an ordinary product with the key of ELAN_MEN; its id holds two words of the shop
SPELT = ("fragrances|veyra|elan-perfume-spray|EDP", "Veyra Elan EDP for Men Spray")
WORDS = ("listings", "join_by_key", "new", "new_many", "new_silent", "stays")


@pytest.mark.parametrize("word", ["true", "apply"])
@pytest.mark.parametrize(
    "first, beside, title, filed, counts",
    [
        ("Veyra El An for Men EDP", [], ELAN_MEN, "elan", (1, 0, 1, 0, 0, 0)),
        (
            "Veyra Be It (W) EDP",
            [],
            "Veyra Be-It (W) EDP 50ml",
            "beit",
            (1, 0, 1, 0, 0, 0),
        ),
        ("Veyra El An EDP", [], "Veyra Elan EDP 100ml", "elan", (1, 0, 0, 0, 1, 0)),
        (
            "Veyra El An for Men EDP",
            [SPELT],
            ELAN_MEN,
            "elan-perfume-spray",
            (1, 1, 0, 0, 0, 0),
        ),
    ],
    ids=["for-men", "hyphen", "silent", "beside-an-ordinary-one"],
)
def test_rdr_plain_h13_no_listing_is_joined_to_a_product_of_this_rule(
    monkeypatch, tmp_path, caplog, first, beside, title, filed, counts, word
):
    """The store key spells "El An" and "Elan" alike. A stored product of this rule gets
    no listing by its key, and it takes no right join away from an ordinary product. The
    counts and the moves say what happened. The plain names' switch is absent here."""
    hook = _hook(monkeypatch, tmp_path)
    ordinary = [hook._stored(pid, SOLE, name) for pid, name in beside]
    stored = _filed(hook, first, *ordinary)
    shops = {hook.ONE: [hook._listing(0, title, vendor=SOLE)]}
    rig = hook._run(
        monkeypatch, tmp_path, caplog, shops, split=word, join=word, stored=stored
    )
    today = _today(title, SOLE)
    want = _sole(filed) if word == "apply" else today
    joined = counts[1]
    assert _ids(rig) == [want]
    assert dict(zip(WORDS, hook._total(rig, *WORDS))) == dict(zip(WORDS, counts))
    moves = [json.loads(line[line.index("{") :]) for line in hook._moves(rig)]
    assert [(m["word"], m["from_id"], m["to_id"]) for m in moves] == [
        ("join_by_key", today, _sole(filed))
    ] * joined


@pytest.mark.parametrize("join", [None, "apply"])
def test_rdr_plain_h23_nor_is_one_that_is_set_apart(
    monkeypatch, tmp_path, caplog, join
):
    """A listing that its own product contradicts goes to a product of its own, not to
    the one of this rule that has its key. The joining switch has no part in it."""
    hook = _hook(monkeypatch, tmp_path)
    women = hook._stored(_sole("elan"), SOLE, "Veyra Elan for Women EDP")
    stored = _filed(hook, "Veyra El An for Men EDP", women)
    shops = {hook.ONE: [hook._listing(0, ELAN_MEN, vendor=SOLE)]}
    rig = hook._run(
        monkeypatch, tmp_path, caplog, shops, split="apply", join=join, stored=stored
    )
    assert _ids(rig) == [_sole("elan~veyra~men~bottle")]
    assert hook._total(rig, "own_gender", "split_by_key") == [1, 0]


def test_rdr_plain_h14_an_ordinary_product_with_a_shops_word_is_still_joined(
    monkeypatch, tmp_path, caplog
):
    """CONTROL."""
    hook = _hook(monkeypatch, tmp_path)
    stored = [hook._stored(SPELT[0], SOLE, SPELT[1])]
    shops = {hook.ONE: [hook._listing(0, ELAN_MEN, vendor=SOLE)]}
    rig = hook._run(
        monkeypatch, tmp_path, caplog, shops, split="apply", join="apply", stored=stored
    )
    assert _ids(rig) == [SPELT[0]]
    assert hook._total(rig, "join_by_key") == [1]


def test_rdr_plain_h19_a_product_of_this_rule_is_not_in_the_index(
    monkeypatch, tmp_path, caplog
):
    """It is counted among the products that were read, and it still says that its house is
    one: the shop's title goes to that house."""
    hook = _hook(monkeypatch, tmp_path)
    made = _kept_rules(monkeypatch)
    # an ordinary one: another shop writes the house as one word
    zoe = "fragrances|zoehalden|zoe|EDP"
    ordinary = [hook._stored(zoe, "Zoe Halden", "ZoeHalden Zoe EDP"), *hook.STORE]
    stored = _filed(hook, "Veyra El An for Men EDP", *ordinary)
    feed = [hook._listing(0, "Amber Heath EDP 100ml by Veyra")]
    words = {"split": "apply", "join": "apply", "copy": "true", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, {hook.TWO: feed}, **words)
    (rule,) = made
    start = hook._line(rig, "key_rule")
    assert " products=4 index_failed=0 " in start, start
    assert hook._total(rig, "products", "own_house") == [4, 1]
    assert _ids(rig) == [_sole("amber-heath")]
    left = {row["id"] for row in ordinary} | {_sole("amber-heath")}
    assert set(rule._names) == left, sorted(left ^ set(rule._names))
    assert set().union(*rule._by_key.values()) == left
    assert _numbers(hook._line(rig, "key_shop"))["known"] == 3
    # a row that a read brings twice is no fault
    d09._mods()[1]._leave_plain_out(rule, stored)


def test_rdr_plain_h20_a_fault_there_is_a_failed_read(monkeypatch, tmp_path, caplog):
    """One more try, then one warning with the type of the fault, and the run files as
    without the step."""
    hook = _hook(monkeypatch, tmp_path)
    module = importlib.import_module(RULE)
    real, left = module.plain_id, []

    def broken(brand, title):
        if left:
            left.pop()
            raise RuntimeError("invented")
        return real(brand, title)

    monkeypatch.setattr(module, "plain_id", broken)
    shops = {hook.ONE: [hook._listing(0, hook.MEN)]}
    words = {"split": "apply", "join": "apply"}
    today = hook._run(monkeypatch, tmp_path, caplog, shops)
    left[:] = [1] * 9
    failed = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    line = hook._line(failed, "key_rule")
    assert line.endswith(" index_failed=1 (RuntimeError)"), line
    assert failed.client.reads == 4 and "invented" not in "".join(failed.lines)
    assert hook._tables(failed) == hook._tables(today)
    assert [x for x in failed.lines if " key_" not in x] == today.lines
    left[:] = [1]
    again = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _numbers(hook._line(again, "key_rule"))["index_failed"] == 0
    assert again.client.reads == 4 and _ids(again) == [hook.OWN_MEN]


def test_rdr_plain_h26_a_product_whose_size_hides_keeps_its_check(
    monkeypatch, tmp_path, caplog
):
    """ "Homme" and "My" have one id today, made of the size alone. The stored product is
    an ordinary one, so the listing is still held against it and set apart."""
    hook = _hook(monkeypatch, tmp_path)
    first, title = "Veyra Homme EDP 100-ml", "Veyra My EDP 100-ml"
    assert _today(first, SOLE) == _today(title, SOLE) == _sole("100ml")
    stored = [hook._stored(_sole("100ml"), SOLE, first)]
    shops = {hook.ONE: [hook._listing(0, title, vendor=SOLE)]}
    words = {"split": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _ids(rig) == [_sole("100ml~veyra~bottle~my~~my")]
    assert hook._total(rig, "listings", "own_short", "new") == [1, 1, 0]


def test_rdr_plain_h27_a_fault_inside_the_question_is_a_failed_read_too(
    monkeypatch, tmp_path, caplog
):
    """The plain names' rule asks today's rule. What fails there is told, and no product
    counts as asked."""
    hook = _hook(monkeypatch, tmp_path)

    def broken(brand, title):
        raise RuntimeError("invented")

    shops = {hook.ONE: [hook._listing(0, hook.MEN)]}
    stored = _filed(hook, "Veyra El An for Men EDP", *hook.STORE)
    today = hook._run(monkeypatch, tmp_path, caplog, shops, stored=stored)
    monkeypatch.setattr(importlib.import_module(RULE), "_today", broken)
    words = {"split": "apply", "join": "apply", "stored": stored}
    failed = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    line = hook._line(failed, "key_rule")
    assert line.endswith(" index_failed=1 (RuntimeError)"), line
    assert "invented" not in "".join(failed.lines)
    assert hook._tables(failed) == hook._tables(today)


#: stored rows that no rule wrote like this: the id, the brand
ODD = [
    ("fragrances|", "Veyra"),
    ("fragrances|veyra", "Veyra"),
    ("fragrances|veyra|y", "Veyra"),
    ("fragrances|veyra||EDP", "Veyra"),
    ("fragrances|veyra|-|EDP", "Veyra"),
    ("fragrances|veyra|~men~bottle|EDP", "Veyra"),
    ("fragrances|veyra|amber|EDP", ""),
    ("fragrances|veyra|y|EDP", ""),
    ("fragrances|veyra|cedar|EDP", "|"),
]


def test_rdr_plain_h21_an_odd_stored_row_is_no_fault_and_stays(
    monkeypatch, tmp_path, caplog
):
    """So is one whose brand or name is no text, and a product of another category with
    so short a name."""
    hook = _hook(monkeypatch, tmp_path)
    made = _kept_rules(monkeypatch)
    stored = [hook._stored(pid, brand, "Veyra Y EDP") for pid, brand in ODD]
    no_text = [("k", None, "Veyra K EDP"), ("si", SOLE, None), ("zo", SOLE, 5)]
    no_text += [("my", 5, "Veyra My EDP"), ("xo", None, None)]
    stored += [hook._stored(_sole(name), *texts) for name, *texts in no_text]
    odd = {row["id"] for row in stored}
    stored += [hook._stored("skincare|veyra|y|-", SOLE, "Veyra Y"), *hook.STORE]
    shops = {hook.ONE: [hook._listing(0, hook.MEN)]}
    words = {"split": "apply", "join": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    line = hook._line(rig, "key_rule")
    assert " products=%d index_failed=0 " % (len(odd) + 2) in line, line
    gone = sorted(odd - set(made[0]._names))
    assert gone == [] and len(odd) == len(ODD) + 5, "not in the index: %s" % gone
    assert _numbers(hook._line(rig, "key_shop"))["known"] == len(odd) + 2


@pytest.mark.parametrize(
    "split, join, counts",
    [
        ("true", "true", [1, 2, 2]),
        ("apply", "apply", [1, 2, 2]),
        ("apply", "true", [1, 2, 2]),
        ("apply", None, [1, 2, 0]),
        (None, "apply", [3, 0, 0]),
    ],
)
def test_rdr_plain_h22_without_such_a_product_the_step_is_as_before(
    monkeypatch, tmp_path, caplog, split, join, counts
):
    """CONTROL. The same night twice: once with the reader's own step, once with an index
    of all stored products."""
    hook = _hook(monkeypatch, tmp_path)
    _common, fw = d09._mods()
    stored = [hook._stored(SPELT[0], SOLE, SPELT[1]), *hook.STORE]
    names = [("Veyra", "night-30-vip"), ("Veyra", "5"), ("Veyra", "beit")]
    names += [("Veyra", "leparfum"), ("Testhouse", "cedar-hill~testhouse~men~bottle")]
    for brand, name in names:
        words = name.partition("~")[0].replace("-", " ")
        pid = "fragrances|%s|%s|EDP" % (brand.lower(), name)
        stored.append(hook._stored(pid, brand, "%s %s for Men EDP" % (brand, words)))
    feed = [("Veyra", ELAN_MEN), ("Veyra", "Veyra Beit for Women EDP 50ml")]
    feed += [("Veyra", "Veyra 5 for Men EDP 50ml"), ("Testhouse", hook.MEN)]
    feed += [("Testhouse", hook.CEDAR_MEN), ("Testhouse", "Birch Grove EDP 100ml")]
    shops = {hook.ONE: [hook._listing(n, t, vendor=b) for n, (b, t) in enumerate(feed)]}
    words = {"split": split, "join": join, "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)

    def of_all(client):
        rule = importlib.import_module("app.services.kb_key_join").KeyJoin
        rows, expected = fw._stored_products(client)
        modes = {"split": fw.common.run_mode(hook.SPLIT)}
        modes["join"] = fw.common.run_mode(hook.JOIN)
        return rule(rows, expected, **modes, by_hosts=fw.title_house_hosts())

    monkeypatch.setattr(fw, "_key_rule", of_all)
    before = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    rig.lines.remove(hook._line(rig, "key_rule"))
    assert hook._all_of(rig) == hook._all_of(before)
    assert _numbers(hook._line(rig, "key_shop"))["known"] == len(stored) == 8
    assert hook._total(rig, "stays", "own_gender", "join_by_key") == counts
    assert hook._total(rig, "listings") == [6]


def test_rdr_plain_h24_the_stored_brand_is_asked_not_the_ids_house(
    monkeypatch, tmp_path, caplog
):
    """CONTROL of the effect alone. An ordinary product of a house of two words stays in the
    index. Its id writes the house with a plus and an id of the plain names' rule never
    does, so the two are never equal, whichever brand is asked."""
    hook = _hook(monkeypatch, tmp_path)
    made = _kept_rules(monkeypatch)
    title = "Maison Veyra Plus for Men EDP"
    pid = _today(title)
    assert pid == "fragrances|maison+veyra|plus|EDP"
    stored = [hook._stored(pid, HOUSE, title), *hook.STORE]
    shops = {hook.ONE: [hook._listing(0, hook.MEN)]}
    words = {"split": "apply", "join": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert pid in made[0]._names, "not in the index: %s" % pid
    assert _numbers(hook._line(rig, "key_shop"))["known"] == 3


def test_rdr_plain_h25_beside_such_a_product_its_own_listing_is_not_placed(
    monkeypatch, tmp_path, caplog
):
    """CONTROL. All three switches at apply: the listing keeps the id of this rule, and
    the ordinary product with its key gets nothing."""
    hook = _hook(monkeypatch, tmp_path)
    monkeypatch.setenv(SWITCH, "apply")
    ordinary = hook._stored(SPELT[0], SOLE, SPELT[1])
    stored = _filed(hook, "Veyra El An for Men EDP", ordinary)
    title = "Veyra El An for Men EDP 100ml"
    shops = {hook.ONE: [hook._listing(0, title, vendor=SOLE)]}
    words = {"split": "apply", "join": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _ids(rig) == [stored[0]["id"]]
    assert hook._total(rig, "products", "listings", "join_by_key") == [2, 0, 0]


#: ordinary products: a house, what stands behind it in the titles of two perfumes, and
#: the name that both have in today's id. The id alone does not always tell that today's
#: rule made it
KEPT = [
    # a size, a count or a strength that a hyphen hides
    ("Veyra", "EDP 100-ml", "100ml|EDP"),
    ("Veyra", "Eau de Perfume 100-ml", "100ml-eau|-"),
    ("Veyra", "EDP 3.4-oz", "3.4oz|EDP"),
    ("Veyra", "EDP 100ml 1-Year Warranty", "1year|EDP"),
    ("Veyra", "E-D-P 100ml", "edp|-"),
    ("Veyra", "SPF-50 EDP", "spf50|EDP"),
    ("1907", "The Count EDC", "count|EDC"),
    # a word of the house, which this shop writes as one word
    ("ZoeHalden", "Zoe EDP", "zoe|EDP"),
    # the word that the rule itself puts behind a title
    ("Veyra", "Last-Word EDP", "lastword|EDP"),
    ("Veyra", "Lastword EDP", "lastword|EDP"),
    # words that today's rule reads in another way a second time
    ("Veyra", "EDP Vapori-ser 100ml", "vaporiser|EDP"),
    ("Veyra", "Par-fum! 100ml", "parfum!|-"),
    ("Veyra", "El:-:Me EDP", "el::me|EDP"),
    # signs of the title's own
    ("Veyra", "Y~Ember EDP", "y~ember|EDP"),
    ("Veyra", "~Amber~ EDP", "~amber~|EDP"),
    ("Veyra", "Go~Men~Bottle EDP", "go~men~bottle|EDP"),
    # large letters, an accent, a sign at the end
    ("Veyra", "EL-AN EDP", "elan|EDP"),
    ("Veyra", "El-\u00c1n! EDP", "elan!|EDP"),
]


@pytest.mark.parametrize("house, words, name", KEPT, ids=[ascii(x[1]) for x in KEPT])
def test_rdr_plain_h29_an_ordinary_product_keeps_its_check(
    monkeypatch, tmp_path, caplog, house, words, name
):
    """Whatever its id looks like: the plain names' rule does not name the title that made
    it. The other perfume with that id gets a product of its own."""
    from app.services import kb_key_join as filing

    hook = _hook(monkeypatch, tmp_path)
    who = ("for Men", "My for Women")
    first, title = ("%s %s %s" % (house, one, words) for one in who)
    pid = "fragrances|%s|%s" % (house.lower(), name)
    assert _today(first, house) == _today(title, house) == pid
    said, there = (filing.read(house, text, pid) for text in (title, first))
    assert filing.contradictions(said, there), "the filing step sees one perfume"
    own = filing.own_id(pid, said)
    stored = [hook._stored(pid, house, first)]
    shops = {hook.ONE: [hook._listing(0, title, vendor=house)]}
    words = {"split": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _ids(rig) == [own], "filed under %s" % ascii(_ids(rig)[0])
    assert hook._total(rig, "listings", "new") == [1, 0]
    assert _numbers(hook._line(rig, "key_shop"))["known"] == 1


#: a stored product: the name in its id, its stored name, and whether it leaves the index
ASKED = [
    ("el-an", "Veyra El An EDP", True),
    ("y~men~bottle~y", "Veyra Y (M) EDP 100ml", True),
    ("homme", "Veyra Pour Homme EDP", True),
    ("y-leparfum", "Veyra Y Le Parfum EDP", True),
    ("leparfum~men~bottle", "Veyra Le Parfum for Men EDP", True),
    # a house of several words: its brand is asked as it is stored
    ("el-an", "Maison Veyra El An EDP", True),
    # the stored name is asked, not the look of the id
    ("go~men~bottle", "Veyra Go~Men~Bottle EDP", False),
    # this rule names the title, but with another id
    ("el-an", "Veyra Be It EDP", False),
    ("el-an", "Veyra El An for Men EDP", False),
    ("el-an", "Veyra El An EDT", False),
    ("elan", "Veyra El An EDP", False),
    ("EL-AN", "Veyra El An EDP", False),
    ("\u00e9l-an", "Veyra \u00c9l An EDP", False),
    ("y!", "Veyra Y! EDP", False),
    # one perfume with one id in both rules
    ("leparfum", "Veyra Le Parfum EDP", False),
    ("eau-fraiche", "Veyra Eau Fraiche EDP", False),
]


@pytest.mark.parametrize("name, title, leaves", ASKED)
def test_rdr_plain_h30_the_stored_name_tells_whose_product_it_is(
    monkeypatch, tmp_path, caplog, name, title, leaves
):
    """A stored product leaves the index where the plain names' rule gives its stored name
    this very id."""
    hook = _hook(monkeypatch, tmp_path)
    made = _kept_rules(monkeypatch)
    beside = _filed(hook, "Veyra Si EDP", *hook.STORE)  # one more that leaves
    house, pid = SOLE, _sole(name)
    if title.startswith(HOUSE):
        house, pid = HOUSE, _id(name, "EDP")
    stored = [hook._stored(pid, house, title), *beside]
    shops = {hook.ONE: [hook._listing(0, "Birch Grove EDP 100ml")]}
    words = {"split": "apply", "join": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert " products=4 index_failed=0 " in hook._line(rig, "key_rule")
    left = pid not in made[0]._names
    assert left is leaves, "%s %s" % (ascii(title), "left" if left else "stays")
    assert _numbers(hook._line(rig, "key_shop"))["known"] == 3 - leaves


def test_rdr_plain_h31_a_product_of_both_rules_keeps_its_check(
    monkeypatch, tmp_path, caplog
):
    """CONTROL. "Le Parfum" and "Leparfum" are one perfume with one id. "My Leparfum" has
    that id today too, and is held against the stored product."""
    hook = _hook(monkeypatch, tmp_path)
    stored = _filed(hook, "Veyra Le Parfum EDP")
    title = "Veyra My Leparfum EDP 100ml"
    assert stored[0]["id"] == _today(title, SOLE) == _sole("leparfum")
    shops = {hook.ONE: [hook._listing(0, title, vendor=SOLE)]}
    words = {"split": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _ids(rig) == [_sole("leparfum~veyra~bottle~my")]
    assert hook._total(rig, "listings", "own_short", "new") == [1, 1, 0]


def test_rdr_plain_h32_two_spellings_of_such_a_product_are_joined(
    monkeypatch, tmp_path, caplog
):
    """CONTROL. "Eau Fraiche" and "Eaufraiche" are one perfume. The stored product stays in
    the index, so its key still finds it, as the key finds any product."""
    hook = _hook(monkeypatch, tmp_path)
    stored = _filed(hook, "Veyra Eau Fraiche Unisex EDT")
    title = "Veyra Eaufraiche EDT 100ml Unisex"
    assert stored[0]["id"] == _sole("eau-fraiche", "EDT")
    assert _today(title, SOLE) == _sole("eaufraiche", "EDT")
    shops = {hook.ONE: [hook._listing(0, title, vendor=SOLE)]}
    words = {"split": "apply", "join": "apply", "stored": stored}
    rig = hook._run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _ids(rig) == [stored[0]["id"]], "filed under %s" % _ids(rig)[0]
    assert hook._total(rig, "listings", "join_by_key", "new") == [1, 1, 0]


# ------------------------------------------------------------------ options, a cut night
def test_rdr_plain_h15_variations_that_are_no_list(monkeypatch, tmp_path, caplog):
    """The page names two scents in a form that is not read: today's result."""
    title = "Maison Veyra Y EDP"
    gold = {"id": 1, "attributes": [{"name": "Scent", "value": "gold"}]}
    page = d09._woo_product(
        id=1,
        name=title,
        brands=[{"name": HOUSE}],
        permalink="https://%s/product/p-1/" % WOO,
        type="variable",
        variations={"1": gold, "2": dict(gold, id=2)},
    )
    shops = {WOO: ("woo_store_json", "/wp-json", d09._woo_page([page]))}
    today = _run(monkeypatch, tmp_path, caplog, shops)
    for word in ("true", "apply"):
        rig = _run(monkeypatch, tmp_path, caplog, shops, plain=word)
        assert _numbers(rig.plain[-1]) == dict.fromkeys(KINDS, 0) | {"option": 1}
        assert _seen(rig) == _seen(today) and _ids(rig) == []
        shown = [("option", "-", HOUSE, title + " + ?")] if word == "true" else []
        assert _samples(rig) == shown


def _night(monkeypatch, tonight, stood, plain):
    """Whether a cut shop's pages are written. tonight: the sizes on them. stood: the
    sizes of the shop's last reading, one that is there twice at two prices."""
    cut = importlib.import_module("tests.test_rdr_keep_cut")
    common, fw = d09._mods()
    monkeypatch.setattr(common, "_now", lambda: d09.NOW)
    host = cut.rty._h("S1")

    def rows(sizes, age):
        made = cut._aged(*[age] * len(sizes))
        for at, (row, size) in enumerate(zip(made, sizes, strict=True)):
            row["variant_id"], row["amount"] = size, 10.0 + sizes[:at].count(size)
        return made

    store = cut.Store(rows(stood, cut.DAY))
    client = type("Client", (), {"table": lambda self, name: cut.Table(store, None)})()
    walk = fw.HostWalk({"host": host}, {"mechanism": "woo_store_json"})
    walk.cut, walk.plain_mode = "wait", plain
    walk.offer_rows = [
        {**row, "amount": "%.3f" % row["amount"]}
        for row in rows(tonight, cut.timedelta(0))
    ]
    written = fw._keep_cut(client, walk, "apply", {})
    assert walk.asks == 2, "the store was not read to its end"
    return written


#: which rule named the perfume, as a night stores it
NAMES = {
    "dusk": (_today, "Veyra Velmor Dusk EDP"),
    "cedar": (_today, "Veyra Cedar EDP"),
    "red": (_today, "Veyra Red Scent EDP"),
    "be": (_plain, "Veyra Be It EDP"),
    "y": (_plain, "Veyra Y EDP"),
    "homme": (_plain, "Veyra Pour Homme EDP"),
}


@pytest.mark.parametrize(
    "tonight, stood, off, apply",
    [
        # two prices that the app shows would be hidden
        ("cedar|50 cedar|100", "red|100 dusk|100", False, False),
        # nothing is gained: the stored price step refuses "Be It"
        ("dusk|50 be|50 be|100", "dusk|50 dusk|100", True, False),
        # a size that stood at two prices comes back with one
        ("cedar|50 cedar|100 red|100", "dusk|100 red|100 red|100", False, False),
        ("dusk|50 y|50 y|100 homme|100", "dusk|50 dusk|100", True, False),
        # a new price
        ("dusk|100 red|100", "dusk|100", True, True),
    ],
    ids=["N1", "N2", "N3", "N4", "N5"],
)
def test_rdr_plain_h16_a_cut_night_counts_what_the_app_can_show(
    monkeypatch, tonight, stood, off, apply
):
    """A size of an ordinary product counts as it does without the switch, however short
    its name is. Of this rule's sizes those count that the app can show."""

    def ids(words):
        made = []
        for word in words.split():
            name, size = word.split("|")
            rule, title = NAMES[name]
            pid = rule(title, SOLE)
            made.append("%s|%s" % (pid if isinstance(pid, str) else pid[0], size))
        return made

    got = {
        mode: _night(monkeypatch, ids(tonight), ids(stood), mode)
        for mode in ("off", "dry", "apply")
    }
    assert got == {"off": off, "dry": off, "apply": apply}


def test_rdr_plain_h17_a_name_that_stands_in_its_house(monkeypatch):
    """ "Zoe" of Zoe Halden gets no id of this rule, for a shop that writes the house as
    one word has that id today. So such a size is an ordinary one, and it counts as each
    of them does, however short its name is. So does a name of the words of both rules
    where the house stands with a plus: this rule writes none."""
    assert _plain("Zoe Halden Zoe EDP", "Zoe Halden") == (None, "refused")
    dusk = _today("Zoe Halden Velmor Dusk EDP", "Zoe Halden")
    stood, got = [dusk + "|50"], {}
    for house, name in (
        ("Maison Veyra", "Red"),
        ("Redford Halden", "Red"),  # it stands in one of the house's words
        ("Veyra", "Red"),
        ("Redford", "Red"),
        ("Redford", "Red Vip"),  # one word tells it
        ("ZoeHalden", "Zoe"),
        ("Maison Veyra", "Leparfum"),
        ("Veyra", "~Amber~"),  # nothing stands in front of the title's own sign
        ("Veyra", "Eau Red"),  # one word of both rules, and one that tells it
        ("Veyra", "Leparfum Vapori-ser"),  # a sign hides the one that tells it
        ("Veyra", None),
    ):
        # the last one: one word tells it, though today's rule drops the others
        size = "fragrances|veyra|red-perfume-spray|EDP|50"
        if name:
            size = _today("%s %s EDP" % (house, name), house) + "|50"
        got[size] = [
            _night(monkeypatch, [dusk + "|50", size], stood, mode)
            for mode in ("off", "dry", "apply")
        ]
    want = {
        "fragrances|maison+veyra|red|EDP|50": [True, True, True],
        "fragrances|halden+redford|red|EDP|50": [True, True, True],
        "fragrances|veyra|red|EDP|50": [True, True, True],
        "fragrances|redford|red|EDP|50": [True, True, True],
        "fragrances|redford|red-vip|EDP|50": [True, True, True],
        "fragrances|zoehalden|zoe|EDP|50": [True, True, True],
        "fragrances|maison+veyra|leparfum|EDP|50": [True, True, True],
        "fragrances|veyra|red-perfume-spray|EDP|50": [True, True, True],
        "fragrances|veyra|~amber~|EDP|50": [True, True, True],
        "fragrances|veyra|eau-red|EDP|50": [True, True, True],
        "fragrances|veyra|leparfum-vaporiser|EDP|50": [True, True, True],
    }
    other = {size: modes for size, modes in got.items() if want.get(size) != modes}
    assert other == {} and len(got) == len(want), other


def test_rdr_plain_h28_a_fault_inside_the_question_leaves_the_night(
    monkeypatch, caplog
):
    """CONTROL. The sizes of a cut night are not told apart: one warning, nothing is
    written. Without the switch the question is not asked."""
    _common, fw = d09._mods()
    caplog.set_level(logging.INFO)
    walk = fw.HostWalk({"host": WOO}, {"mechanism": "woo_store_json"})
    size = _sole("cedar") + "|50"
    walk.cut, walk.offer_rows = "wait", [{"variant_id": size}]

    def broken(brand, title):
        raise RuntimeError("invented")

    monkeypatch.setattr(importlib.import_module(RULE), "_today", broken)
    monkeypatch.setattr(fw, "_shown", lambda rows: ({size}, set()))
    monkeypatch.setattr(fw, "_standing", lambda *_: (set(), set()))
    got = {}
    for walk.plain_mode in ("off", "dry", "apply"):
        start = len(caplog.records)
        written = fw._keep_cut(None, walk, "apply", {})
        lines = [record.getMessage() for record in caplog.records[start:]]
        told = [line for line in lines if "keep_cut_unread" in line]
        got[walk.plain_mode] = (written, len(told))
        assert all(x.endswith(" host=%s (RuntimeError)" % WOO) for x in told), told
    assert got == {"off": (True, 0), "dry": (True, 0), "apply": (False, 1)}


# --------------------------------------------------------------------- a fault's type
@pytest.mark.parametrize("word", ["true", "apply"])
@pytest.mark.parametrize("clean", [False, True], ids=["both", "second-shop"])
def test_rdr_plain_h18_the_first_fault_of_a_run_is_named_once(
    monkeypatch, tmp_path, caplog, word, clean
):
    """One warning a run, behind the plain line of its shop: the type of the first fault
    and no word of its text."""
    module = importlib.import_module(RULE)
    real, faults = module.plain_id, []

    def broken(brand, title):
        if clean and not title.endswith("(U) EDP 100ml"):
            return real(brand, title)
        faults.append(title)
        raise (RuntimeError if len(faults) == 1 else KeyError)("secret words")

    monkeypatch.setattr(module, "plain_id", broken)
    second = ["Y (U) EDP 100ml", "Si (U) EDP 100ml", "Zo EDP 100ml"]
    shops = {WOO: _woo(FEED), SHOP: _shopify(second)}
    rig = _run(monkeypatch, tmp_path, caplog, shops, plain=word)
    host = SHOP if clean else WOO
    told = [line for line in rig.plain if "Error" in line]
    assert told == ["plain_fault host=%s (RuntimeError)" % host]
    heads = ["plain host=" + WOO, "plain host=" + SHOP, "plain_fault", "plain_total"]
    order = [head for line in rig.plain for head in heads if line.startswith(head)]
    assert order == (heads if clean else [heads[0], heads[2], heads[1], heads[3]])
    # directly behind the plain line of its shop, in front of the shop's samples
    at = rig.plain.index(told[0])
    assert rig.plain[at - 1].startswith("plain host=%s " % host), rig.plain[at - 1]
    if clean and word == "true":
        sample = "plain_sample host=%s kind=named " % host
        assert rig.plain[at + 1].startswith(sample), rig.plain[at + 1]
    assert not [x for x in rig.plain + rig.lines if "secret" in x]
    errors = 2 if clean else 16
    assert _numbers(rig.plain[-1])["error"] == errors == len(faults)
    levels = {r.levelname for r in caplog.records if "plain_fault" in r.getMessage()}
    assert levels == {"WARNING"}
