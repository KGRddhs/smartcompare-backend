"""RDR-PLAIN: an id for a perfume whose name today's product id cannot hold.

"<House> Pour Homme", "<House> Y" or "My <House>" leave no name today, so the reader has
no id for them and drops them (no_identity). scripts/feed_plain_names.py makes the id
from what the store key reads. Switch ENABLE_FEED_WALKER_PLAIN_NAMES: absent is off,
"true" counts and samples, "apply" stores.

The number behind a row names the mutants of the draft that turn it red (R01 to R47 of
the rule, H01 to H18 of the reader's hook).

Hermetic: the D09 rig (fake fetch, clock and in-memory client). Every perfume, shop and
listing is invented, and every house: where a row needs one that the app's own tables
know, it takes it from the table.
"""

import ast
import importlib
import json
import logging
import re
import sys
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
    yield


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
    # a word of one or two letters, a word that every shop adds, the house again
    ("Maison Veyra Y EDP 100ml", _id("y", "EDP")),
    ("My Maison Veyra (W) EDP 90ml", _id("my", "EDP", "women", "my")),
    ("Maison Veyra Si EDP 100ml", _id("si", "EDP")),
    ("Maison Veyra Man Eau Fraiche EDT 100ml", _id("eaufraiche", "EDT", "men")),
    ("Maison Veyra Le Parfum EDP 90ml", _id("leparfum", "EDP")),
    ("Maison Veyra Veyra (M) EDT 100ml", _id("veyra", "EDT", "men")),
    # a gender beside the name stands in the id
    ("Maison Veyra Y (M) EDP 100ml", _id("y", "EDP", "men", "y")),
    ("Maison Veyra Y for Women EDP 80ml", _id("y", "EDP", "women", "y")),
    # "unisex" states neither, as in the filing step
    ("Maison Veyra Y (U) EDP 80ml", _id("y", "EDP")),
    ("Maison Veyra K (M) EDT 100ml", _id("k", "EDT", "men", "k")),
    ("Maison Veyra Zo For Her EDP 100ml", _id("zo", "EDP", "women")),
    # praise as part of the name, and a body perfume
    ("Maison Veyra Homme Original EDT 100ml", _id("hommeoriginal", "EDT", "men")),
    ("Maison Veyra Pour Homme Original EDT", _id("hommeoriginal", "EDT", "men")),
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
    ],
    "goods": [
        "Pour Homme Deodorant 150ml",
        "Pour Homme Hair Mist 100ml",
        "Y Perfume Oil 100ml",
        "for Men Body Perfume 150ml",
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
        "re",
        "typing",
        "unicodedata",
        "urllib",
        "app",
    }
    assert [n for n in names if n.startswith("url")] == ["urllib.parse.unquote"]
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
    ("Pour Homme EDT 100ml", ["50ml", "EDT 75ml", "Pour Homme", "100ml Spray"], ""),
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


@pytest.mark.parametrize("sold_as", [None, [], "x", {"title": "Gold"}])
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
            ("yleparfum", "EDP"),
            ("scentleparfum", "EDP"),
            ("eaufraiche~men~bottle", "EDT"),
            ("yeaufraiche", "EDT"),
            ("scenteaufraiche", "EDT"),
            ("leparfum", "Parfum"),
            ("eaufraiche~men~bottle", "Eau Fraiche"),
            ("paris", "EDP"),  # a word that is also a part of a house's name
        )
    ]
    whole = [_id("scentleparfum", "Parfum") + "|50"]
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
    assert len(rig.plain) == 2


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
    and its gender already. Asleep until that step is in the reader: then this row asks
    for its "and not plain"."""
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
    assert len(calls) == 4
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
