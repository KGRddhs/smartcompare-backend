"""CK2b-P2-5: the rows of the filing rule (app/services/kb_key_join.py).

Houses, perfumes and shops are invented. Every row imports the module inside the test: a
missing module is an AssertionError that names it. No network, no client, no setting.
Pure ASCII, LF.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import importlib.util
import itertools
import random
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = "app.services.kb_key_join"
MODULE_REL = "app/services/kb_key_join.py"
TH = "Testhouse"
#: the id that kb_service makes of "Ember Nine EDP", and two other ids
ID = "fragrances|testhouse|ember-nine|EDP"
OTHER = "fragrances|testhouse|ember-new-nine|EDP"
THIRD = "fragrances|testhouse|best-ember-nine|EDP"
PAGE = "https://shop.example/products/"

#: what a text states: only the parts that are not silent
SAID = (
    ("Ember Nine EDP 100ml", {}),
    ("Testhouse Ember Nine", {}),
    ("Oud", {}),
    # gender, by the rules of the store key
    ("Ember Nine for Men EDP", {"gender": "men"}),
    ("Ember Nine Pour Femme EDP", {"gender": "women"}),
    ("Ember Nine (W) EDP 100ml", {"gender": "women"}),
    ("Ember Nine Unisex EDP", {}),
    ("Ember Nine Unisex EDP Gift Set", {"pack": "set"}),
    (
        "Ember Nine Unisex Body Spray Pack of 3",
        {"pack": "multi", "count": 3, "goods": "mist"},
    ),
    ("Ember Nine for Men and Women EDP", {}),
    # a gender letter without brackets, behind the name and in front of ...
    ("Ember Nine M EDP 100ml", {"gender": "men"}),
    ("Ember Nine W EDT", {"gender": "women"}),
    ("Ember Nine F EDC", {"gender": "women"}),
    ("Ember Nine U Eau de Parfum", {}),
    ("Ember Nine M Extrait", {"gender": "men"}),
    ("Ember Nine M Parfum", {"gender": "men"}),
    ("Ember Nine M Le Parfum", {"gender": "men"}),
    ("Ember Nine M Perfume", {"gender": "men"}),
    ("Ember Nine M Cologne", {"gender": "men"}),
    ("Ember Nine M Spray", {"gender": "men"}),
    ("Ember Nine M Spy", {"gender": "men"}),
    ("Ember Nine M 100ml", {"gender": "men"}),
    ("Ember Nine M 7.5 ml", {"gender": "men"}),
    ("Ember Nine M 3.4 oz EDP", {"gender": "men"}),
    ("Ember Nine M 3.4 fl oz EDP", {"gender": "men"}),
    ("Ember 9 M EDP", {"gender": "men"}),
    ("ember-nine-w-edp-100ml", {"gender": "women"}),
    ("Ember Nine M Tester", {"gender": "men", "pack": "tester"}),
    ("Ember Nine M Set EDP", {"gender": "men", "pack": "set"}),
    ("Ember Nine M Gift EDP", {"gender": "men", "pack": "set"}),
    ("Ember Nine M Refill", {"gender": "men", "pack": "refill"}),
    # ... or at the end
    ("Ember Nine W", {"gender": "women"}),
    # and no gender in another place: it is a word of the name
    ("Testhouse M EDP 100ml", {"letter": "m"}),
    ("Ember M Nine EDP", {"letter": "m"}),
    ("Ember Nine M 100 EDP", {"letter": "m"}),
    ("Ember Nine K EDP", {"letter": "k"}),
    # the one word of one letter
    ("Ember K EDP 100ml", {"letter": "k"}),
    ("Ember K M EDP 100ml", {"letter": "k", "gender": "men"}),
    ("Ember K (M) EDP 100ml", {"letter": "k", "gender": "men"}),
    ("Ember K V EDP 100ml", {}),
    # a short word that makes another perfume
    ("Ember X EDP 100ml", {"short": "x"}),
    ("Ember X 100 ml EDP", {"short": "x"}),
    ("Ember X 3.4oz EDP", {"short": "x"}),
    ("Ember X 3 oz EDP", {"short": "x"}),
    ("Ember X 3 fl oz EDP", {"short": "x"}),
    ("Ember X M EDP", {"short": "x", "gender": "men"}),
    ("Ember V X EDP", {"short": "x", "letter": "v"}),
    ("X EDP 100ml", {"short": "x"}),
    # in front of a count or a bare number the x is a word of the name too
    ("Ember X 3 Pcs EDP", {"short": "x", "pack": "multi", "count": 3}),
    ("Ember X 100 EDP", {"short": "x"}),
    # whatever a shop writes behind the first strength or size
    ("Ember X EDP 100ml, Floral Scent", {"short": "x"}),
    ("Ember X 100ml Floral EDP", {"short": "x"}),
    ("Ember X 9 EDP Floral", {"short": "x"}),
    ("Ember x Sandal X EDP Floral", {"short": "x"}),
    ("Ember X for Men EDP 100ml Floral", {"short": "x", "gender": "men"}),
    ("My Ember X EDP Floral", {"short": "my-x"}),
    # nothing stands in front of the first one, and "100g" starts with a number
    ("EDP Ember X 100g", {"short": "x"}),
    ("Ember Y EDP", {"short": "y"}),
    ("Ember XS EDP", {"short": "xs"}),
    ("BO Ember EDP", {"short": "bo"}),
    ("Mr. Ember EDP", {"short": "mr"}),
    ("Si Ember EDP", {"short": "si"}),
    ("My Ember X EDP", {"short": "my-x"}),
    ("My Ember My X EDP", {"short": "my-x"}),
    ("Ember Y My Night EDP", {"short": "my-y"}),
    ("Ember EDP XS 100ml", {"short": "xs"}),
    ("Ember 9 AM EDP", {"short": "am"}),
    ("Ember 9 PM EDP", {"short": "pm"}),
    ("Ember 9PM EDP", {"short": "pm"}),
    ("Ember 9 P.M. EDP", {"short": "pm"}),
    # ... and none: not an hour, a times sign, "my" in front of "perfumes"
    ("Am Ember PM EDP", {}),
    ("Ember Myrrh Silver Xenon EDP", {}),
    ("Ember Nine 4 X 30ml EDP", {}),
    ("Ember Nine 30ml x 4 EDP", {}),
    ("Ember Nine 3 gms x 10 pcs", {"pack": "multi", "count": 10}),
    ("Ember Nine EDP 3 pcs x 20ml", {"pack": "multi", "count": 3}),
    # nor an x in front of another word of the name: two houses, or two notes
    ("Testhouse x Velmora Ember Nine EDP", {}),
    ("Ember x Sandal 9 EDP", {}),
    ("Ember X 9 Sandal EDP", {}),
    ("Ember x Sandal x Cedar EDP", {}),
    ("PM Ember 9 EDP", {}),
    ("Testhouse x Velmora Ember Nine EDP Floral", {}),
    ("Ember Nine EDP for Men x Velmora", {"gender": "men"}),
    ("Ember X V EDP", {"letter": "v"}),
    ("Ember Onyx V EDP", {"letter": "v"}),
    ("Ember Nine EDP by My Perfumes", {}),
    ("Ember 9 EDP 100ml", {}),
    # a letter beside a written gender: the same gender, or a word of the name
    ("Ember Nine M EDP for Men", {"gender": "men"}),
    ("Ember U EDP 100ml for Women", {"gender": "women", "letter": "u"}),
    ("Ember Nine (M) EDP 100ml W/ Spray", {"gender": "men", "letter": "w"}),
    # kind of pack, count and contents
    ("Ember Nine EDP Tester", {"pack": "tester"}),
    ("Ember Nine EDP Sample 2ml", {"pack": "sample"}),
    ("Ember Nine EDP Refill 100ml", {"pack": "refill"}),
    ("Ember Nine Gift Set", {"pack": "set"}),
    ("Ember Nine Gift Set EDP 100ml", {"pack": "set"}),
    (
        "Ember Nine Set EDP 7,5ml + Lotion 100ml",
        {"pack": "set", "sizes": (100.0, 7.5)},
    ),
    (
        "Ember Nine Set of 3 EDP 50ml + 50ml",
        {"pack": "set", "count": 3, "sizes": (50.0, 50.0)},
    ),
    ("Ember Nine EDP 100ml 1 pc", {}),
    ("Ember Nine EDP 20ml 3 pcs", {"pack": "multi", "count": 3}),
    ("Ember Nine Pack of 2 EDP 20ml", {"pack": "multi", "count": 2}),
    ("Ember Nine EDP Tester Pack of 2", {"pack": "tester", "count": 2}),
    # other goods with a perfume's name
    ("Ember Nine Body Mist 250ml", {"goods": "mist"}),
    ("Ember Nine Mists 250ml", {"goods": "mist"}),
    ("Ember Nine Body Spray 250ml", {"goods": "mist"}),
    ("Ember Nine Body Spray", {"goods": "mist"}),
    ("Ember Nine Hair Mist 50ml", {"goods": "mist"}),
    ("Ember Nine Hairmist 50ml", {"goods": "mist"}),
    ("Ember Nine Hair Perfume 50ml", {"goods": "mist"}),
    ("Ember Nine Hair Parfum 50ml", {"goods": "mist"}),
    ("Ember Nine Hair Fragrance 50ml", {"goods": "mist"}),
    ("Ember Nine Body & Hair Spray 50ml", {"goods": "mist"}),
    ("Ember Nine Hair & Body Perfume 50ml", {"goods": "mist"}),
    ("Ember Nine Hair and Body Perfume 50ml", {"goods": "mist"}),
    ("Ember Nine Perfume Oil 10ml", {"goods": "oil"}),
    ("Ember Nine Oils 10ml", {"goods": "oil"}),
    ("Ember Nine CPO", {"goods": "oil"}),
    ("Ember Nine Oil Mist 50ml", {"goods": "oil"}),
    ("Ember Nine Attar 12ml", {"goods": "oil"}),
    ("Ember Nine Attars", {"goods": "oil"}),
    ("Dehn El Oud Ember 3ml", {"goods": "oil"}),
    ("Dahn Al Oudh Ember 3ml", {"goods": "oil"}),
    ("Dahan Al Oudh Ember 3ml", {"goods": "oil"}),
    ("Dhan Al Oudh Ember 3ml", {"goods": "oil"}),
    ("Dehnal Oudh Ember 3ml", {"goods": "oil"}),
    ("Dhanal Oudh Ember 3ml", {"goods": "oil"}),
    ("Ember Dehnia EDP", {}),
    ("Ember Nattar EDP", {}),
    ("Ember Nine Attar Hair Mist", {"goods": "mist"}),
    ("Ember Nine Mist for Her", {"goods": "mist", "gender": "women"}),
    ("Ember Nine Deodorant Spray 150ml", {"goods": "deodorant"}),
    ("Ember Nine Deodorant Body Spray", {"goods": "mist"}),
    ("Ember Nine Candles", {"goods": "candle"}),
    ("Ember Nine Body Lotion 200ml", {"goods": "lotion"}),
    ("Ember Nine Shower Cream 200ml", {"goods": "cream"}),
    ("Ember Nine After Shave Balm", {"goods": "balm"}),
    ("Ember Nine EDP Shower Gel 200ml", {"goods": "gel"}),
    # a perfume called Ember Body, and a set with a mist in it
    ("Ember Body Natural Spray EDP 85ml", {}),
    ("Ember Body Spray EDT 85ml", {}),
    ("Ember Body Spray EDC 85ml", {}),
    ("Ember Body Spray Eau de Parfum", {}),
    ("Ember Body EDP 85ml", {}),
    ("Ember Hair EDP 85ml", {}),
    ("Ember Body Spray (M) EDP 85ml", {"gender": "men"}),
    ("Ember Nine Set EDP 100ml + Body Mist", {"pack": "set"}),
    ("Ember Nine EDP (M) + Body Lotion", {"gender": "men", "pack": "set"}),
    # the other packs name their goods
    ("Ember Nine Body Mist Tester", {"pack": "tester", "goods": "mist"}),
    ("Ember Nine Oil Sample 2ml", {"pack": "sample", "goods": "oil"}),
    ("Ember Nine Oil Refill 100ml", {"pack": "refill", "goods": "oil"}),
    (
        "Ember Nine Body Spray Pack of 3",
        {"pack": "multi", "count": 3, "goods": "mist"},
    ),
)

#: texts the store key refuses: they are never compared
UNREAD = (
    (TH, ""),
    (TH, None),
    (TH, 9),
    (None, "Ember Nine EDP"),
    ("", "Ember Nine EDP"),
    (TH, "\u0639\u0637\u0631"),
    (TH, "x" * 513),
)

#: one title for each kind of pack; none of them states a gender
PACKS = {
    "bottle": "Ember Nine EDP 100ml",
    "tester": "Ember Nine EDP 100ml Tester",
    "sample": "Ember Nine EDP Sample 2ml",
    "set": "Ember Nine EDP Gift Set",
    "multi": "Ember Nine EDP 20ml 3 pcs",
    "refill": "Ember Nine EDP Refill 100ml",
}
GENDERS = {"men": "for Men", "women": "for Women"}

#: stored name, title, the part that contradicts, the mark (both ways round)
CLASHES = (
    ("Ember Nine Set of 2 EDP", "Ember Nine Set of 3 EDP", "count", "~set~x3"),
    ("Ember Nine EDP 9 pcs", "Ember Nine EDP 22 pcs", "count", "~multi~x22"),
    ("Ember Nine EDP Set 125ml + 75ml", "Ember Nine EDP Set 100ml + 75ml", "sizes", "~set~100+75"),
    ("Ember Nine EDP Set 80ml + 100ml", "Ember Nine EDP Set 80ml + 100ml + 7.5ml", "sizes", "~set~100+80+7.5"),
    ("Ember Nine EDP Set 100ml + 75ml", "Ember Nine EDP 100ml & 10ml", "sizes", "~set~100+10"),
    ("Ember Nine EDP 100ml", "Ember Nine EDP 100ml & 10ml", "pack", "~set~100+10"),
    ("Ember Nine EDP 100ml & 10ml", "Ember Nine EDP 100ml", "pack", "~bottle"),
    ("Ember Nine EDP 100ml", "Ember Nine Body Mist 250ml", "goods", "~mist~bottle"),
    ("Ember Nine EDP 100ml", "Ember Nine Oil 10ml", "goods", "~oil~bottle"),
    ("Ember Nine Hair Mist 50ml", "Ember Nine CPO 10ml", "goods", "~oil~bottle"),
    ("Ember Nine Body Cream", "Ember Nine Body Lotion", "goods", "~lotion~bottle"),
    ("Ember Nine EDP 3 pcs", "Ember Nine Body Spray 3 pcs", "goods", "~mist~multi~x3"),
    ("Ember K EDP 100ml", "Ember V EDP 100ml", "letter", "~bottle~v"),
    ("Ember K for Men EDP", "Ember V EDP", "letter", "~bottle~v"),
    ("Ember K EDP", "Ember V EDP Tester", "pack", "~tester~v"),
    ("Ember K X EDP", "Ember V EDP", "letter", "~bottle~v"),
    ("Ember X EDP 100ml", "Ember EDP 100ml", "short", "~bottle"),
    ("Ember EDP 100ml", "Ember X EDP 100ml", "short", "~bottle~x"),
    ("Ember EDP 100ml Floral", "Ember X EDP 100ml Floral", "short", "~bottle~x"),
    ("Ember X EDP 100ml", "Ember XS EDP 100ml", "short", "~bottle~xs"),
    ("Ember V EDP", "Ember X EDP", "short", "~bottle~x"),
    ("Ember 9 AM for Women EDP", "Ember 9 PM EDP", "short", "~bottle~pm"),
    ("Ember for Women EDP", "My Ember V for Women EDP", "short", "~women~bottle~v~my"),
    ("Ember Nine Set of 2 EDP for Men", "Ember Nine Set of 3 EDP for Women", "gender", "~women~set~x3"),
    ("Ember Nine for Men EDP Gift Set", "Ember Nine for Women Body Mist", "gender", "~women~mist~bottle"),
)  # fmt: skip

#: two texts that do not contradict each other: one is silent, or both say the same
AGREE = (
    ("Ember Nine EDP 100ml", "Ember Nine EDP 100ml"),
    ("Ember Nine EDP 100ml", "Ember Nine for Men EDP 50ml"),
    ("Ember Nine (M) EDP", "Ember Nine Pour Homme EDP"),
    ("Ember Nine M EDP", "Ember Nine for Men EDP"),
    ("Ember Nine EDP Gift Set", "Ember Nine EDP Set of 3"),
    ("Ember Nine EDP Gift Set", "Ember Nine EDP Set 100ml + 75ml"),
    ("Ember Nine EDP Set 100ml", "Ember Nine EDP Set 80ml + 75ml"),
    ("Ember Nine EDP Set 75ml + 100ml", "Ember Nine EDP 100ml + Lotion 75ml"),
    ("Ember Nine EDP 100ml + 10ml", "Ember Nine EDP 10ml & 100ml"),
    ("Ember Nine EDP Gift Set", "Ember Nine EDP 100ml / 10ml"),
    ("Ember Nine EDP Tester", "Ember Nine EDP Tester 2 pcs"),
    ("Ember Nine Hair Mist", "Ember Nine Body Spray"),
    ("Ember K EDP", "Ember EDP"),
    ("Ember K EDP", "Ember V T EDP"),
    ("Ember K EDP", "Ember EDP M 100ml"),
    ("Ember X EDP", "Ember X for Men EDP"),
    ("Ember X EDP 100ml", "Ember X 100 EDP"),
    ("Ember X Gift Set 3 Pcs EDP", "Ember X 3 Pcs Gift Set EDP"),
    ("Ember Nine EDP 20ml x 3 pcs", "Ember Nine EDP 3 pcs x 20ml"),
    ("Testhouse x Velmora Ember Nine EDP", "Testhouse Velmora Ember Nine EDP"),
    ("Ember 9 PM EDP", "9PM Ember EDP 100ml"),
    ("Ember Nine Attar 12ml", "Ember Nine Attar Perfume Oil"),
    ("Ember Nine Dehn El Oud", "Ember Nine Dehn El Oud Oil 3ml"),
    ("Ember Nine Dhan Al Oud", "Ember Nine Dhan Al Oud Oil 3ml"),
)

#: stored name, title, an address that states the stored side, one that does not
ADDRESSES = (
    ("Ember Nine for Men EDP", "Ember Nine for Women EDP", "ember-nine-for-men-edp", "ember-nine-edp"),
    ("Ember Nine for Men EDP", "Ember Nine for Women EDP", "ember-nine-m-edp", "ember-nine-w-edp"),
    ("Ember Nine for Women EDP", "Ember Nine for Men EDP", "ember-nine-w-edp", "ember-nine-u-edp"),
    ("Ember Nine EDP Gift Set", "Ember Nine EDP 100ml", "ember-nine-gift-set", "ember-nine-edp-100ml"),
    ("Ember Nine EDP Tester", "Ember Nine EDP 100ml", "ember-nine-tester", "ember-nine-gift-set"),
    ("Ember Nine EDP 9 pcs", "Ember Nine EDP 22 pcs", "ember-nine-9-pcs", "ember-nine-pcs"),
    ("Ember Nine EDP Set 125ml + 75ml", "Ember Nine EDP Set 100ml + 75ml", "ember-nine-set-75ml-125ml", "ember-nine-set-125ml"),
    ("Ember Nine EDP 100ml + 10ml", "Ember Nine EDP", "ember-nine-edp-100-ml-10-ml", "ember-nine-edp-100-ml"),
    ("Ember Nine Body Mist", "Ember Nine EDP 100ml", "ember-nine-body-mist-250ml", "ember-nine-250ml"),
    ("Ember K EDP", "Ember V EDP", "ember-k-edp", "ember-edp"),
    ("Ember X EDP", "Ember EDP", "ember-x-edp", "ember-edp"),
)  # fmt: skip


def _mod():
    """The module, imported inside the row: a missing one is an AssertionError."""
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, MODULE_REL + " is missing (CK2b-P2-5 not built)"
    return importlib.import_module(MODULE)


def _rows(stored):
    return [{"id": pid, "brand": TH, "name": name} for pid, name in stored]


def _rule(*stored, split="apply", join="apply"):
    """A rule over stored products: (id, name) each."""
    return _mod().KeyJoin(_rows(stored), len(stored), split=split, join=join)


def _place(rule, title, address=None, product_id=ID):
    return rule.place(product_id, TH, title, address)


def _marked(mark, product_id=ID, house="~testhouse"):
    head, strength = product_id.rsplit("|", 1)
    return head + house + mark + "|" + strength


def _said_by_many():
    """Every mix of the parts, as the module's own answers."""
    mod = _mod()
    for brand, gender, pack, letter, short in itertools.product(
        ("testhouse", "velmora"), (None, *GENDERS), PACKS, (None, "m", "s"), (None, "x")
    ):
        for count in (None, 2, 12) if pack != "bottle" else (None,):
            for sizes in ((), (100.0, 75.0), (75.0, 7.5)) if pack == "set" else ((),):
                for goods in (None, "mist", "oil") if pack != "set" else (None,):
                    parts = brand, gender, pack, count, sizes, goods, letter, short
                    yield mod.Stated(*parts)


@pytest.mark.parametrize("text, parts", SAID)
def test_ck2b_p2_5_01_what_a_text_states(text, parts):
    mod = _mod()
    said = mod.read(TH, text)
    assert said == mod.read(TH, text.upper()) == mod.Stated("testhouse", **parts)
    # the store key reads the same, but for the letter without brackets and for unisex
    key = importlib.import_module("app.services.kb_store_key").parse_listing(TH, text)
    if key.ok:
        genders = (None, said.gender or "unisex")
        assert key.pack_kind == said.pack and key.gender in genders
        assert key.gender == "unisex" or "unisex" not in text.lower()


@pytest.mark.parametrize(
    "text, parts",
    (
        ("Ember Nine EDP 100ml & 10ml", {"pack": "set", "sizes": (100.0, 10.0)}),
        ("Ember Nine 10ml/7.5ml/100ml", {"pack": "set", "sizes": (100.0, 10.0, 7.5)}),
        # as with a plus: no goods, and every size
        ("Ember Nine EDP 100ml, Lotion 75ml", {"pack": "set", "sizes": (100.0, 75.0)}),
        ("Ember 50ml, Mist 75ml, 50ml", {"pack": "set", "sizes": (75.0, 50.0, 50.0)}),
        # a small part, and one in a bracket
        ("Ember Nine EDP 100ml & 4ml", {"pack": "set", "sizes": (100.0, 4.0)}),
        ("Ember Nine 100ml (10ml Spray)", {"pack": "set", "sizes": (100.0, 10.0)}),
        ("Ember Nine EDP 100ml, 100.0 ml (3.4oz)", {}),
        ("Ember Nine Mist 100ml 100 ml", {"goods": "mist"}),
        # a text that names its kind of pack
        ("Ember Nine EDP Tester 100ml & 10ml", {"pack": "tester"}),
        ("Ember Nine EDP Refill 100ml for 50ml", {"pack": "refill"}),
        ("Ember Nine EDP Sample 2ml of 100ml", {"pack": "sample"}),
        ("Ember Nine EDP 100ml & 10ml 2 pcs", {"pack": "multi", "count": 2}),
    ),
)
def test_ck2b_p2_5_01d_two_sizes_are_a_set(text, parts):
    mod = _mod()
    said = mod.read(TH, text)
    assert said == mod.read(TH, text.upper()) == mod.Stated("testhouse", **parts)


def test_ck2b_p2_5_01c_a_times_sign():
    """Behind a number, its unit or a strength an x is no word of the name. Behind the name
    it is one, whatever number or strength follows."""
    read = _mod().read
    units = "ml oz gr gm gms grm grms gram grams pack packs pc pcs piece pieces".split()
    units.append("fl oz")
    behind = ["3", *("3" + unit for unit in units), *("3 " + unit for unit in units)]
    behind += "EDP EDT EDC Extrait Parfum Perfume".split()
    behind += ["Eau de Parfum", "Eau de Toilette", "Eau de Cologne"]
    for text in behind:
        assert read(TH, "Ember Nine %s x 20ml" % text).short is None, text
        assert read(TH, "Ember X %s" % text).short == "x", text


def test_ck2b_p2_5_01b_every_spelling_of_the_house_leaves_the_text(monkeypatch):
    """Else a letter of the house would be the letter of the name."""
    store_key = importlib.import_module("app.services.kb_store_key")
    monkeypatch.setitem(store_key._HOUSES, "testhouse", ("th",))
    monkeypatch.setitem(store_key._HOUSE_OF, "th", "testhouse")
    monkeypatch.setitem(store_key._LINES, "testhouse", ("noir",))
    mod = _mod()
    for text in ("TH M EDP", "d'Testhouse M EDP", "Noir M EDP", "Testhouse M EDP"):
        for brand in (TH, "TH"):
            said = mod.Stated("testhouse", letter="m")
            assert mod.read(brand, text) == said, (brand, text)
    # an initial in front of the short spelling, and a letter in front of the whole name
    monkeypatch.setitem(store_key._HOUSES, "yestarrow", ("arrow",))
    monkeypatch.setitem(store_key._HOUSE_OF, "arrow", "yestarrow")
    for text, short in (("Y. Arrow Ember EDP", None), ("Y Yest Arrow Ember EDP", "y")):
        said = mod.Stated("yestarrow", short=short)
        assert mod.read("Yest Arrow", text) == said, text
    assert mod.read(TH, "Amber M EDP") == mod.Stated("testhouse", gender="men")
    assert mod.read("X 4.5", "X 4.5 Ember EDP") == mod.Stated("x45")


@pytest.mark.parametrize("brand, text", UNREAD)
def test_ck2b_p2_5_02_a_text_that_is_not_read(brand, text):
    assert _mod().read(brand, text) is None


@pytest.mark.parametrize("stored, title", itertools.permutations(PACKS, 2))
def test_ck2b_p2_5_03_every_kind_of_pack_both_ways(stored, title):
    rule = _rule((ID, PACKS[stored]))
    mark = "~multi~x3" if title == "multi" else "~" + title
    assert _place(rule, PACKS[title]) == (_marked(mark), "own_pack")


def test_ck2b_p2_5_03b_a_plain_bottle_leaves_a_gift_set():
    """The kind is always named, "bottle" too: else the own id would be the old one."""
    rule = _rule((ID, "Ember Nine Gift Set for Women"))
    assert _place(rule, "Ember Nine EDP") == (_marked("~bottle"), "own_pack")


@pytest.mark.parametrize("stored, title", itertools.permutations(GENDERS, 2))
def test_ck2b_p2_5_04_every_gender_both_ways(stored, title):
    rule = _rule((ID, "Ember Nine EDP " + GENDERS[stored]))
    own = _marked("~%s~bottle" % title)
    assert _place(rule, "Ember Nine EDP " + GENDERS[title]) == (own, "own_gender")


@pytest.mark.parametrize("said", ("Unisex", "(U)", "U", "for Men and Women"))
@pytest.mark.parametrize("gender", GENDERS.values())
def test_ck2b_p2_5_04b_unisex_is_no_other_bottle(gender, said):
    """Shops say it of a perfume that others sell for men or for women."""
    one, other = "Ember Nine %s EDP" % gender, "Ember Nine %s EDP" % said
    assert _place(_rule((ID, one)), other) == (ID, "stays")
    assert _place(_rule((ID, other)), one) == (ID, "stays")
    # a unisex tester gets the mark of one that states nothing
    for tester in (other + " Tester", "Ember Nine EDP Tester"):
        assert _place(_rule((ID, one)), tester) == (_marked("~tester"), "own_pack")


@pytest.mark.parametrize("stored, title, part, mark", CLASHES)
def test_ck2b_p2_5_05_the_other_parts(stored, title, part, mark):
    assert _place(_rule((ID, stored)), title) == (_marked(mark), "own_" + part)
    assert _place(_rule((ID, title)), stored)[1] == "own_" + part


@pytest.mark.parametrize("one, other", AGREE)
def test_ck2b_p2_5_06_no_contradiction_stays(one, other):
    assert _place(_rule((ID, one)), other) == (ID, "stays")
    assert _place(_rule((ID, other)), one) == (ID, "stays")


def test_ck2b_p2_5_07_the_mark_comes_from_the_listing_alone():
    """Whatever stands on today's id, a listing gets one id of its own, every night."""
    title = "Ember V for Men EDP Set of 3 100ml + 75ml"
    marks = set()
    for stored in ("Ember V for Women EDP", "Ember X Tester", "Ember V 2 pcs"):
        rule = _rule((ID, stored))
        marks.add(_place(rule, title)[0])
        rule.shop_ended(True)
        marks.add(_place(rule, title)[0])
        assert _place(rule, title)[1].startswith("own_")
    assert marks == {_marked("~men~set~x3~100+75~v")}


def test_ck2b_p2_5_08_one_mark_one_meaning():
    """Two statements never share a mark, so no two listings on one own id contradict."""
    mod = _mod()
    said = list(_said_by_many())
    marks = {mod.own_id(ID, one) for one in said}
    assert len(said) == len(marks) == 1728
    for pack in PACKS:
        said_only = mod.Stated("testhouse", pack=pack)
        assert mod.own_id(ID, said_only) == _marked("~" + pack)
    for one in random.Random(5).sample(said, 60):
        assert mod.contradictions(one, one) == []
        for other in random.Random(6).sample(said, 60):
            found = mod.contradictions(one, other)
            assert found == mod.contradictions(other, one)
            assert found == [part for part in mod.PARTS if part in found]


def test_ck2b_p2_5_09_an_own_id_is_a_good_id():
    """The builders of the store take it, and no title without the sign gives one."""
    kb = importlib.import_module("app.services.kb_service")
    mod = _mod()
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    assert kb.kb_product_id(TH, "Ember Nine EDP") == ID
    for said in _said_by_many():
        own = mod.own_id(ID, said)
        assert own.count("|") == 3 and own.endswith("|EDP") and own != ID
        row = kb.build_product_row(
            id=own,
            brand=TH,
            name="Ember Nine EDP",
            concentration="EDP",
            identity_confidence="medium",
            updated_at=now,
        )
        assert row is not None and row["id"] == own
        assert kb.kb_variant_key(own, "EDP", 100) == own + "|100"
    for title, _parts in SAID:
        assert "~" not in (kb.kb_product_id(TH, title) or "")


# the store key: first on a contradiction, and for an id that is new


def test_ck2b_p2_5_10_a_contradiction_tries_the_equal_key_first():
    stored = (ID, "Ember Nine for Men EDP"), (OTHER, "Ember Nine for Women EDP 50ml")
    title = "Testhouse Ember Nine EDP (W)"
    assert _place(_rule(*stored), title) == (OTHER, "split_by_key")
    assert _place(_rule(*stored, join="off"), title) == (OTHER, "split_by_key")


@pytest.mark.parametrize(
    "stored, title",
    (
        ((), "Ember Nine for Women EDP"),
        # two products have the key
        (
            (
                (OTHER, "Ember Nine for Women EDP"),
                (THIRD, "Ember Nine for Women EDP"),
            ),
            "Ember Nine for Women EDP",
        ),
        # the ids name two strengths
        (((OTHER[:-3] + "-", "Ember Nine (W) EDP"),), "Ember Nine for Women EDP"),
        # the title is silent on its strength, or names two
        (((OTHER, "Ember Nine for Women"),), "Ember Nine for Women"),
        (((OTHER, "Ember Nine (W) EDP EDT"),), "Ember Nine for Women EDP EDT"),
        # a gift set
        (
            ((OTHER, "Ember Nine for Women EDP Gift Set"),),
            "Ember Nine for Women EDP Gift Set",
        ),
        # a copy gets no key
        (
            ((OTHER, "Inspired by Ember Nine for Women EDP"),),
            "Inspired by Ember Nine for Women EDP",
        ),
    ),
)
def test_ck2b_p2_5_11_else_a_product_of_its_own(stored, title):
    rule = _rule((ID, "Ember Nine for Men EDP"), *stored)
    pack = "set" if "Set" in title else "bottle"
    own = _marked("~women~" + pack)
    assert _place(rule, title) == (own, "own_gender")


def test_ck2b_p2_5_12_its_own_product_of_last_night_is_its_own():
    own = _marked("~women~bottle")
    stored = (ID, "Ember Nine for Men EDP"), (own, "Ember Nine for Women EDP")
    assert _place(_rule(*stored), "Ember Nine (W) EDP") == (own, "own_gender")


def test_ck2b_p2_5_13_the_product_it_contradicts_is_no_answer():
    """A body spray has the key of a perfume called Body: it does not go back there."""
    rule = _rule((ID, "Ember Body for Men EDP"))
    title = "Ember Body Natural Spray EDP for Men 85ml"
    assert _place(rule, title) == (ID, "stays")
    title = "Ember Body Spray 85ml EDP for Men"
    assert _place(rule, title) == (_marked("~men~mist~bottle"), "own_goods")
    # nor to another product of that key
    rule = _rule((ID, "Ember Body for Women EDP"), (OTHER, "EmberBody for Men EDP"))
    assert _place(rule, title) == (_marked("~men~mist~bottle"), "own_gender")


@pytest.mark.parametrize(
    "stored, title, filed, word",
    (
        ("Ember Nine for Men EDP 50ml", "Ember Nine EDP (M)", ID, "join_by_key"),
        ("Ember Nine for Men Tester EDP", "Ember Nine Tester EDP (M)", ID, "join_by_key"),
        ("Ember Nine Unisex EDP 50ml", "Ember Nine Unisex EDP", ID, "join_by_key"),
        ("Ember Nine for Women EDP", "Ember Nine EDP (M)", OTHER, "new"),
        ("Ember Nine for Men EDP", "Ember Nine EDP", OTHER, "new_silent"),
        ("Ember Nine for Men", "Ember Nine for Men", OTHER, "new_silent"),
        ("Ember Nine for Men EDP EDT", "Ember Nine (M) EDP EDT", OTHER, "new_silent"),
        ("Ember Nine for Men EDP Set", "Ember Nine (M) EDP Set", OTHER, "new_silent"),
        ("Ember Nine for Men EDP", "Inspired by Ember Nine (M) EDP", OTHER, "new_silent"),
        # one key, and the title names other goods
        ("EmberBody EDP for Men", "Ember Body Spray 85ml EDP for Men", OTHER, "new"),
    ),
)  # fmt: skip
def test_ck2b_p2_5_14_an_id_that_is_new(stored, title, filed, word):
    rule = _rule((ID, stored))
    assert _place(rule, title, product_id=OTHER) == (filed, word)


@pytest.mark.parametrize("sign", (" & ", " and ", "/", " / ", ", ", " with ", " "))
def test_ck2b_p2_5_14b_two_sizes_are_a_set_without_its_plus(sign):
    """Neither does such a listing go to the bottle, nor the bottle to such a product."""
    bottle = "Ember Nine (M) EDP 100ml"
    both = "Ember Nine for Men EDP 100ml%s7.5ML" % sign
    rule = _rule((ID, bottle))
    assert _place(rule, both, product_id=OTHER) == (OTHER, "new_silent")
    # it is in the index now, the next listing comes in the same walk
    assert _place(rule, bottle, product_id=THIRD) == (ID, "join_by_key")
    rule = _rule((ID, both))
    assert _place(rule, bottle, product_id=OTHER) == (OTHER, "new")
    # and no other kind of pack has a key with two sizes
    for kind in (" Tester", " Refill", " Sample", " 2 pcs"):
        rule = _rule((ID, bottle + kind))
        assert _place(rule, bottle + kind, product_id=OTHER) == (ID, "join_by_key")
        placed = _place(rule, both + kind, product_id=OTHER)
        assert placed == (OTHER, "new_silent"), kind
    # behind a contradiction neither
    women = (ID, "Ember Nine for Women EDP")
    for stored, title, mark in (
        (bottle, both, "~men~set~100+7.5"),
        (both, bottle, "~men~bottle"),
    ):
        own = _marked(mark), "own_gender"
        assert _place(_rule(women, (OTHER, stored)), title) == own


@pytest.mark.parametrize(
    "sizes",
    ("100ml", "100ml 100 ml", "100ml (100.0ml)", "7,5ml 7.5 ml", "3.4oz/100ml"),
)
def test_ck2b_p2_5_14c_one_size_said_twice_is_one(sizes):
    texts = "Ember Nine for Men EDP " + sizes, "Ember Nine (M) EDP 50ml"
    for stored, title in (texts, texts[::-1]):
        rule = _rule((ID, stored))
        assert _place(rule, title, product_id=OTHER) == (ID, "join_by_key")


#: four perfumes of one name: another strength, another word, another gender
FOUR = (
    (ID, "Ember Nine for Men EDP"),
    (ID[:-3] + "EDT", "Ember Nine for Men EDT"),
    ("fragrances|testhouse|ember-intense-nine|EDP", "Ember Nine Intense for Men EDP"),
    (OTHER, "Ember Nine Unisex EDP"),
)


@pytest.mark.parametrize("stored, listing", itertools.permutations(FOUR, 2))
def test_ck2b_p2_5_14d_another_perfume_is_new(stored, listing):
    product_id, title = listing
    placed = _place(_rule(stored), title, product_id=product_id)
    assert placed == (product_id, "new")


def test_ck2b_p2_5_15_a_new_id_with_several_or_another_strength():
    men = "Ember Nine for Men EDP"
    rule = _rule((ID, men), (THIRD, men))
    assert _place(rule, men, product_id=OTHER) == (OTHER, "new_many")
    rule = _rule((ID[:-3] + "-", men))
    assert _place(rule, men, product_id=OTHER) == (OTHER, "new_strength")


# the page address can stop a move


@pytest.mark.parametrize("stored, title, says_stored, says_not", ADDRESSES)
def test_ck2b_p2_5_16_the_address_can_stop_a_move(stored, title, says_stored, says_not):
    rule = _rule((ID, stored))
    for address in (
        says_stored,
        PAGE + says_stored,
        PAGE + says_stored + "/",
        PAGE + says_stored + "?variant=1/2#top",
        PAGE + says_stored + "#a/b",
    ):
        assert _place(rule, title, address) == (ID, "address_stays"), address
    for address in (PAGE + says_not, PAGE, "", None, 9, says_stored + "/reviews"):
        assert _place(rule, title, address)[1].startswith("own_"), address


def test_ck2b_p2_5_17_the_address_must_speak_on_every_part():
    rule = _rule((ID, "Ember Nine for Men EDP Gift Set"))
    title = "Ember Nine for Women EDP"
    for address in ("ember-nine-for-men", "ember-nine-gift-set"):
        assert _place(rule, title, address)[1] == "own_gender"
    assert _place(rule, title, "ember-nine-m-gift-set") == (ID, "address_stays")
    # silence is no statement: the stored plain bottle is not spoken for
    rule = _rule((ID, "Ember Nine EDP"))
    for title in ("Ember Nine EDP Gift Set", "Ember Nine Oil EDP"):
        assert _place(rule, title, "ember-nine-edp")[1].startswith("own_")
    # a kind of pack alone: the count of the other kind does not matter, nor do goods
    rule = _rule((ID, "Ember Nine Gift Set"))
    title = "Ember Nine Body Mist"
    assert _place(rule, title, "ember-nine-gift-set") == (ID, "address_stays")
    rule = _rule((ID, "Ember Nine EDP Set of 3"))
    title = "Ember Nine EDP Pack of 2"
    assert _place(rule, title, "ember-nine-set") == (ID, "address_stays")


def test_ck2b_p2_5_16b_an_address_with_escapes():
    """Read as a person reads it, in the last part alone."""
    rule = _rule((ID, "Ember Nine for Men EDP"))
    for address, word in (
        ("ember%20nine%20men%20edp", "address_stays"),
        ("ember%2Dnine%2Dm%2Dedp", "address_stays"),
        ("women%2Fember-nine-for-men-edp", "own_gender"),
        ("ember-nine-for-men-edp%3Fv=1", "address_stays"),
        ("%D8%B1%D8%AC%D8%A7%D9%84", "own_gender"),
        ("%FF%zz%", "own_gender"),
    ):
        placed = _place(rule, "Ember Nine for Women EDP", PAGE + address)
        assert placed[1] == word, address


def test_ck2b_p2_5_17b_the_address_goes_before_the_equal_key():
    rule = _rule((ID, "Ember Nine for Men EDP"), (OTHER, "Ember Nine for Women EDP"))
    title, address = "Ember Nine for Women EDP", "ember-nine-for-men-edp"
    assert _place(rule, title, address) == (ID, "address_stays")
    assert _place(rule, title) == (OTHER, "split_by_key")


def test_ck2b_p2_5_18_the_address_never_moves_a_listing():
    rule = _rule((ID, "Ember Nine for Men EDP"))
    address = "ember-nine-for-women-tester"
    assert _place(rule, "Ember Nine EDP", address) == (ID, "stays")
    title = "Ember Nine (M) EDP"
    placed = _place(rule, title, address, product_id=OTHER)
    assert placed == (ID, "join_by_key")


# what is left as it is


def test_ck2b_p2_5_19_what_cannot_be_read_stays():
    arabic = "\u0639\u0637\u0631"
    rule = _rule((ID, "Ember Nine for Men EDP"), (OTHER, arabic))
    for title in (arabic, "", None, 9, "x" * 513):
        assert _place(rule, title) == (ID, "not_readable")
    title = "Ember Nine for Women EDP"
    assert _place(rule, title, product_id=OTHER) == (OTHER, "not_readable")


def test_ck2b_p2_5_20_an_id_that_would_be_too_long():
    title = "Ember Nine for Women EDP"
    for length, word in ((489, "own_gender"), (490, "too_long")):
        product_id = "fragrances|testhouse|ember-%s|EDP" % ("e" * (length - 31))
        assert len(product_id) == length
        rule = _rule((product_id, "Ember Nine for Men EDP"))
        filed, said = _place(rule, title, product_id=product_id)
        assert said == word and len(filed) == (512 if word != "too_long" else 490)


def test_ck2b_p2_5_20b_too_long_only_where_no_product_has_the_key():
    long_id = "fragrances|testhouse|ember-%s|EDP" % ("e" * 459)
    women = OTHER, "Ember Nine for Women EDP"
    rule = _rule((long_id, "Ember Nine for Men EDP"), women)
    placed = _place(rule, "Ember Nine (W) EDP", product_id=long_id)
    assert placed == (OTHER, "split_by_key")


@pytest.mark.parametrize("name", ("read", "contradictions", "own_id", "_own_name"))
def test_ck2b_p2_5_21_a_fault_files_as_today(monkeypatch, name):
    def broken(*_args):
        raise RecursionError("ck2b-p2-5")

    rule = _rule((ID, "Ember Nine for Men EDP"))
    monkeypatch.setattr(_mod(), name, broken)
    title = "Ember Nine for Women EDP"
    assert _place(rule, title, PAGE + "ember") == (ID, "fault")
    # the listing and its id; the names may be what broke the rule
    assert rule.shop_ended(True) == [
        {
            "word": "fault",
            "brand": TH,
            "title": title,
            "address": PAGE + "ember",
            "from_id": ID,
            "from_name": None,
            "to_id": ID,
            "to_name": None,
        }
    ]
    assert (rule.counts["listings"], rule.counts["fault"]) == (1, 1)


@pytest.mark.parametrize("join", ("apply", "off"))
def test_ck2b_p2_5_21b_a_title_that_breaks_the_parser(monkeypatch, join):
    """It is filed as today and costs the shop nothing. No product is made of it here."""

    def broken(*_args):
        raise RecursionError("ck2b-p2-5")

    rule = _rule((ID, "Ember Nine for Men EDP"), join=join)
    title = "Ember Nine for Women EDP"
    with monkeypatch.context() as patch:
        patch.setattr(_mod().store_key, "parse_listing", broken)
        for product_id in (ID, OTHER):
            placed = _place(rule, title, product_id=product_id)
            assert placed == (product_id, "fault")
    assert rule.known == 1 and _place(rule, title, product_id=OTHER) == (OTHER, "new")
    rule.shop_ended(True)
    assert (rule.counts["listings"], rule.counts["fault"]) == (3, 2)


# the house: the id of these rows has two words in its part for the house

WIDE = "fragrances|testhouse+velmora|ember-nine|EDP"


def _houses(stored_brand, *more, name="Ember Nine EDP"):
    rows = [{"id": WIDE, "brand": stored_brand, "name": name}, *more]
    return _mod().KeyJoin(rows, len(rows), split="apply", join="apply")


@pytest.mark.parametrize(
    "stored, brand, title, mark",
    (
        (TH, "Velmora Corner", "Ember Nine EDP", "~velmoracorner~bottle"),
        ("Velmora Corner", TH, "Ember Nine EDP", "~testhouse~bottle"),
        ("Velmora Corner", "Velmora Hill", "Ember Nine EDP", "~velmorahill~bottle"),
        (TH, "Velmora Hill", "Ember Nine (M) EDP", "~velmorahill~men~bottle"),
        # one name holds the other, or they differ by a slip: maybe one house
        ("Velmora Corner", "Velmora", "Ember Nine EDP", None),
        (TH, "TESTHOUSE", "Ember Nine EDP", None),
        (TH, "Testhouse Corner", "Ember Nine EDP", None),
        ("Testhouse Corner", TH, "Ember Nine EDP", None),
        (TH, "Testhuose", "Ember Nine EDP", None),
        # its first letters, or its words in another order: maybe one house
        ("Velmora Corner", "VC", "Ember Nine EDP", None),
        ("VC", "Velmora Corner", "Ember Nine EDP", None),
        ("Velmora Corner", "Corner Velmora", "Ember Nine EDP", None),
        # two letters tell nothing, whichever they are; three are a house
        ("Velmora Corner", "QC", "Ember Nine EDP", None),
        ("Velmora Corner", "VHC", "Ember Nine EDP", "~vhc~bottle"),
        # the same letters, but not as often: two houses
        (TH, "Stouthest", "Ember Nine EDP", "~stouthest~bottle"),
    ),
)
def test_ck2b_p2_5_41_a_product_of_another_house(stored, brand, title, mark):
    filed = _houses(stored).place(WIDE, brand, title)
    if mark is None:
        assert filed == (WIDE, "stays")
    else:
        assert filed == (_marked(mark, WIDE, house=""), "own_brand")


@pytest.mark.parametrize(
    "name, brand",
    (
        ("velmora", "Velmora Corner"),
        ("velmora", "Corner Velmora"),
        ("th", "TH Beauty"),
        ("velmoratesthouse", "Velmora"),
        ("testhousevelmora", "Velmora"),
    ),
)
def test_ck2b_p2_5_41b_a_name_that_the_table_gives_the_house(monkeypatch, name, brand):
    """A brand that holds such a name, anywhere in it, may be a line of the house, and one
    that stands in such a name may be the house."""
    store_key = importlib.import_module("app.services.kb_store_key")
    monkeypatch.setitem(store_key._HOUSES, "testhouse", (name,))
    for stored, listing in ((TH, brand), (brand, TH)):
        filed = _houses(stored).place(WIDE, listing, "Ember Nine EDP")
        assert filed == (WIDE, "stays"), listing
    # another house is another house all the same
    filed = _houses(TH).place(WIDE, "Nerrow Hill", "Ember Nine EDP")
    assert filed == (_marked("~nerrowhill~bottle", WIDE, house=""), "own_brand")


def test_ck2b_p2_5_41c_the_house_goes_before_the_address():
    """An address cannot make one house of two, whatever it says of the other parts."""
    title, address = "Ember Nine for Women EDP", PAGE + "ember-nine-for-men-edp"
    rule = _houses(TH, name="Ember Nine for Men EDP")
    assert rule.place(WIDE, TH, title, address) == (WIDE, "address_stays")
    for text, mark in ((title, "~women~bottle"), ("Ember Nine (M) EDP", "~men~bottle")):
        own = _marked(mark, WIDE, house="~velmorahill")
        assert rule.place(WIDE, "Velmora Hill", text, address) == (own, "own_brand")


def test_ck2b_p2_5_41d_the_equal_key_of_its_own_house():
    more = {"id": THIRD, "brand": "Velmora Hill", "name": "Ember Nine for Men EDP"}
    rule = _houses(TH, more, name="Ember Nine for Men EDP")
    title = "Ember Nine Pour Homme EDP 100ml"
    assert rule.place(WIDE, "Velmora Hill", title) == (THIRD, "split_by_key")
    assert rule.place(WIDE, TH, title) == (WIDE, "stays")


def test_ck2b_p2_5_41e_every_listing_of_another_house_is_a_sample():
    """All of them, and each with the two brands: else nobody can judge the move."""
    mod = _mod()
    rule = _houses(TH)
    titles = ["Ember Nine EDP %d00ml" % n for n in range(1, 2 * mod.SAMPLE)]
    for title in titles:
        rule.place(WIDE, "Velmora Hill", title, PAGE + "ember")
    samples = sorted(rule.shop_ended(True), key=lambda one: titles.index(one["title"]))
    assert [sample["title"] for sample in samples] == titles
    assert samples[0] == {
        "word": "own_brand",
        "brand": "Velmora Hill",
        "title": titles[0],
        "address": PAGE + "ember",
        "from_id": WIDE,
        "from_name": "Testhouse: Ember Nine EDP",
        "to_id": _marked("~velmorahill~bottle", WIDE, house=""),
        "to_name": None,
    }
    # it made the product that the others meet there
    names = {sample["to_name"] for sample in samples[1:]}
    assert names == {"Velmora Hill: " + titles[0]}
    counts = rule.counts
    assert counts["own_brand"] == len(titles) and counts["own_products"] == 1


def test_ck2b_p2_5_41f_its_own_product_has_its_own_house():
    rule = _houses(TH)
    own = _marked("~velmorahill~men~bottle", WIDE, house="")
    title = "Ember Nine (M) EDP"
    assert rule.place(WIDE, "Velmora Hill", title) == (own, "own_brand")
    title = "Ember Nine for Men EDP"
    assert rule.place(OTHER, TH, title) == (OTHER, "new")
    assert rule.place(THIRD, "Velmora Hill", title) == (own, "join_by_key")


@pytest.mark.parametrize("split, word", (("dry", "own_brand"), ("off", "stays")))
def test_ck2b_p2_5_41g_another_house_goes_by_the_mode(split, word):
    rows = [{"id": WIDE, "brand": TH, "name": "Ember Nine EDP"}]
    rule = _mod().KeyJoin(rows, 1, split=split, join="apply")
    assert rule.place(WIDE, "Velmora Hill", "Ember Nine EDP") == (WIDE, word)


# the name: only where the id holds no word of it

BARE = "fragrances|testhouse|tester|EDT"
HOMME = "Testhouse Pour Homme EDT 100ml Tester"
ZU = "Testhouse Zu for Men EDT 100ml Tester"
OWN_ZU = "fragrances|testhouse|tester~testhouse~men~tester~~zu|EDT"


def test_ck2b_p2_5_42_two_perfumes_on_an_id_without_a_name():
    rule = _rule((BARE, HOMME))
    assert _place(rule, ZU, product_id=BARE) == (OWN_ZU, "own_name")
    assert _place(rule, HOMME, product_id=BARE) == (BARE, "stays")
    # the next night, and other shops: with words of their own behind, the size in front
    rule = _rule((BARE, HOMME), (OWN_ZU, ZU))
    for title in (
        ZU,
        "Zu (M) Tester EDT 75ml by Testhouse",
        ZU + " | Fresh Woody Perfume",
        "Tester 100ml EDT Zu for Men",
    ):
        assert _place(rule, title, product_id=BARE) == (OWN_ZU, "own_name"), title
    # a stored product with an equal key goes first, as on every part
    rule = _rule((BARE, HOMME), (OTHER[:-3] + "EDT", ZU))
    assert _place(rule, ZU, product_id=BARE) == (OTHER[:-3] + "EDT", "split_by_key")


@pytest.mark.parametrize("word", ("tester", "38", "box", "new-box"))
def test_ck2b_p2_5_42b_whatever_the_id_holds_in_its_place(word):
    product_id = "fragrances|testhouse|%s|EDP" % word
    rule = _rule((product_id, "Testhouse Zu for Men EDP 100ml"))
    title = "Testhouse Pour Homme EDP 100ml"
    own = _marked("~men~bottle~~homme", product_id)
    assert _place(rule, title, product_id=product_id) == (own, "own_name")


def test_ck2b_p2_5_42c_another_perfume_is_counted_and_sampled():
    rule = _rule((BARE, HOMME))
    assert _place(rule, ZU, PAGE + "ember", product_id=BARE) == (OWN_ZU, "own_name")
    samples = rule.shop_ended(True)
    assert [(s["word"], s["from_id"], s["to_id"]) for s in samples] == [
        ("own_name", BARE, OWN_ZU)
    ]
    assert (rule.counts["own_name"], rule.counts["own_products"]) == (1, 1)


@pytest.mark.parametrize(
    "pack, words", (("sample", "Sample 2ml"), ("refill", "Refill"))
)
def test_ck2b_p2_5_42d_a_sample_and_a_refill_have_a_name(pack, words):
    product_id = "fragrances|testhouse|box|EDP"
    rule = _rule((product_id, "Testhouse Zu for Men EDP " + words))
    title = "Testhouse Pour Homme EDP " + words
    own = _marked("~men~%s~~homme" % pack, product_id)
    assert _place(rule, title, product_id=product_id) == (own, "own_name")


@pytest.mark.parametrize(
    "product_id, stored, title",
    (
        # one perfume in two spellings
        (BARE, HOMME, "Tester - Pour Homme EDT 100ml"),
        (
            "fragrances|testhouse|one|EDT",
            "The Zu One for Men EDT",
            "Testhouse Zu One (M) EDT 50ml",
        ),
        # one of the two names no perfume
        (BARE, HOMME, "Testhouse EDT 100ml Tester for Men"),
        (BARE, "Testhouse for Men EDT 100ml Tester", ZU),
        # what a shop adds behind the strength is no other perfume, whoever came first
        (BARE, ZU, ZU + " | Fresh Woody Perfume"),
        (BARE, ZU + " | Fresh Woody Perfume", ZU),
        (BARE, ZU, "Testhouse Zu M EDT 100ml Tester"),
        (BARE, ZU, "Testhouse Zu for Men EDT Tester 2 pcs"),
        (BARE, ZU, "Testhouse Zu for Men 2 pcs EDT Tester"),
        # the id holds a word of the name: an extra word is no other perfume
        (ID, "Ember Nine EDP 100ml", "Ember Nine Floral EDP 100ml"),
        (
            "fragrances|testhouse|ember-tester|EDP",
            "Ember Nine EDP Tester",
            "Ember Ten EDP Tester",
        ),
        ("fragrances|testhouse|box-ember|EDP", "Ember Nine EDP", "Ember Ten EDP"),
        # wherever the word stands
        (
            "fragrances|testhouse|nine|EDP",
            "Zu EDP Nine 100ml",
            "Qi EDP Nine 100ml",
        ),
        # a gift set: the key's name holds what is in it
        (
            "fragrances|testhouse|box|EDT",
            "Zu for Men EDT 100ml + Shower Gel 50ml",
            "Zu for Men EDT 100ml + SG 50ml",
        ),
        (
            "fragrances|testhouse|box|EDT",
            "Zu for Men EDT 100ml + Shower Gel 50ml",
            "Shower Gel 50ml + Zu for Men EDT 100ml",
        ),
        (
            "fragrances|testhouse|box|EDT",
            "Zu for Men EDT 100ml, Shower Gel 50ml",
            "Shower Gel 50ml, Zu for Men EDT 100ml",
        ),
    ),
)
def test_ck2b_p2_5_43_no_other_name_stays(product_id, stored, title):
    rule = _rule((product_id, stored))
    assert _place(rule, title, product_id=product_id) == (product_id, "stays")


@pytest.mark.parametrize(
    "words, one, other",
    (
        # one name holds the other: a word more behind it, in front of it, on both sides
        ("%s for Men EDT 100ml Tester", "Zu", "Zu Night"),
        ("%s for Men, edT 100ml (New Packaging)", "Man", "Man Up"),
        ("%s EDT 100ml Tester", "Pour Homme", "L'Homme"),
        ("%s (M) Edp 100ml Tester", "Zu", "New Zu Night"),
        # a slip of the pen, a number with and without its dots, a name of one letter
        ("%s EDT 100ml Tester", "Emberlin", "Embarlyn"),
        ("%s EDT 175ml Tester", "Z.12.12", "Z 12 12"),
        ("%s (M) EDT 100ml Tester", "Q", "Qi"),
        ("%s EDT 100ml Tester", "Zu Le Parfum", "New Zu Le Parfum"),
        ("%s EDT 100ml Tester", "Zu Eau Fraiche", "Zu L'Eau Fraiche"),
        ("%s EDT 100ml Tester", "Zu", "Zu L'Eau"),
        ("%s EDT 100ml Tester", "Zu", "Zu Fraiche"),
    ),
)
def test_ck2b_p2_5_43b_two_names_that_may_be_one_stay(words, one, other):
    """They say nothing, so two perfumes with such names on one id stay together."""
    titles = ["Testhouse " + words % name for name in (one, other)]
    for stored, title in (titles, titles[::-1]):
        rule = _rule((BARE, stored))
        assert _place(rule, title, product_id=BARE) == (BARE, "stays")


@pytest.mark.parametrize(
    "name, own",
    (
        ("Zu Le Parfum", "zuleparfum"),
        ("Zu Eau Fraiche", "zueaufraiche"),
        ("Zu Eau Fra\u00eeche", "zueaufraiche"),
        ("Zu L'Eau Fraiche", "zuleaufraiche"),
        ("Zu Eau Fraiche Limited Edition", "zueaufraichelimitededition"),
    ),
)
def test_ck2b_p2_5_43e_le_parfum_and_eau_fraiche_are_no_word_of_the_shop(name, own):
    """They make another perfume, so a name that has one is not the name without it."""
    words = "Testhouse %s for Men EDT 100ml Tester"
    names = ("Zu", "zu"), (name, own)
    for (stored, _own), (title, its_own) in (names, names[::-1]):
        rule = _rule((BARE, words % stored))
        placed = _place(rule, words % title, product_id=BARE)
        assert placed == (_marked("~men~tester~~" + its_own, BARE), "own_name")


@pytest.mark.parametrize(
    "word, own", (("Le Parfum", "zuleparfum"), ("Eau Fraiche", "zueaufraiche"))
)
def test_ck2b_p2_5_43f_wherever_the_text_says_it(word, own):
    """Behind the strength or the size too, where all else is taken for a shop's words."""
    plain = "Testhouse Zu EDT 100ml Tester"
    ways = (
        "Testhouse Zu %s EDT 100ml Tester" % word,
        "Testhouse Zu EDT 100ml %s Tester" % word,
        "Testhouse Zu 100ml %s EDT Tester" % word,
        "Testhouse Zu EDT 100ml %s New Tester" % word,
        "EDT 100ml Tester Testhouse Zu %s" % word,
    )
    for stored, title in itertools.permutations(ways, 2):
        rule = _rule((BARE, stored))
        assert _place(rule, title, product_id=BARE) == (BARE, "stays")
    for way in ways:
        for stored, title, name in ((plain, way, own), (way, plain, "zu")):
            placed = _place(_rule((BARE, stored)), title, product_id=BARE)
            assert placed == (_marked("~tester~~" + name, BARE), "own_name")


@pytest.mark.parametrize("words", ("%s %s EDT 100ml Tester", "%s EDT 100ml %s Tester"))
@pytest.mark.parametrize("word", ("Le Parfum", "Eau Fraiche"))
def test_ck2b_p2_5_43g_the_two_words_do_not_make_two_names_one(words, word):
    """They are most of the letters of a short name."""
    rule = _rule((BARE, words % ("Zu", word)))
    own = "~tester~~qi" + word.replace(" ", "").lower()
    placed = _place(rule, words % ("Qi", word), product_id=BARE)
    assert placed == (_marked(own, BARE), "own_name")


def test_ck2b_p2_5_43h_both_words_in_one_order():
    rule = _rule((BARE, "Testhouse Zu EDT 100ml Tester"))
    title = "Testhouse Zu EDT 100ml Eau Fraiche Le Parfum Tester"
    own = _marked("~tester~~zuleparfumeaufraiche", BARE)
    assert _place(rule, title, product_id=BARE) == (own, "own_name")


@pytest.mark.parametrize(
    "words, mark",
    (
        ("Zu Night for Women EDT 100ml Tester", "~women~tester~~zunight"),
        # a dash does not end the name, and a count is no word of it
        ("Zu - Night for Women EDT 100ml Tester", "~women~tester~~zunight"),
        ("Zu for Women 2 pcs EDT Tester", "~women~tester~x2~~zu"),
        # "Le Parfum" is a word of it too
        ("Zu Le Parfum (W) Edp 100ml Tester", "~women~tester~~zuleparfum"),
    ),
)
def test_ck2b_p2_5_43c_a_mark_holds_the_whole_name(words, mark):
    """Where another part contradicts, the name of the listing stands in the mark."""
    rule = _rule((BARE, "Testhouse Zu for Men EDT 100ml Tester"))
    placed = _place(rule, "Testhouse " + words, product_id=BARE)
    assert placed == (_marked(mark, BARE), "own_gender")


def test_ck2b_p2_5_43d_a_common_letter_does_not_make_two_names_one():
    rule = _rule((BARE, "Testhouse Zu Ra EDT 100ml Tester"))
    placed = _place(rule, "Testhouse Zu Mi EDT 100ml Tester", product_id=BARE)
    assert placed == (_marked("~tester~~zumi", BARE), "own_name")


def test_ck2b_p2_5_44_the_mark_names_the_perfume_on_every_other_part_too():
    """Else two perfumes for women would meet on the id that leaves the men's one."""
    rule = _rule((BARE, HOMME))
    marks = {}
    for name in ("zu", "qi"):
        title = "Testhouse %s for Women EDT 100ml Tester" % name
        marks[name], word = _place(rule, title, product_id=BARE)
        assert word == "own_gender"
    assert marks == {
        name: _marked("~women~tester~~" + name, BARE) for name in ("zu", "qi")
    }


def test_ck2b_p2_5_44b_the_mark_of_several_pieces_has_no_name():
    rule = _rule((BARE, "Zu for Men EDT Pack of 2"))
    title = "Zu for Men EDT Pack of 3"
    own = _marked("~men~multi~x3", BARE)
    assert _place(rule, title, product_id=BARE) == (own, "own_count")


def test_ck2b_p2_5_44c_the_name_stands_last_in_the_mark():
    """The form of an id is for ever: another order is another product the next night."""
    title = "Testhouse K for Women EDT 100ml Tester"
    placed = _place(_rule((BARE, HOMME)), title, product_id=BARE)
    assert placed == (_marked("~women~tester~k~~k", BARE), "own_gender")


def test_ck2b_p2_5_45_the_address_never_states_the_name():
    """Shops keep an old address for a new perfume."""
    rule = _rule((BARE, HOMME))
    address = PAGE + "testhouse-pour-homme-edt-100ml-tester"
    assert _place(rule, ZU, address, product_id=BARE) == (OWN_ZU, "own_name")
    # one perfume: the address speaks for the gender as before
    title = "Testhouse Zu for Women EDT 100ml Tester"
    rule = _rule((BARE, ZU))
    placed = _place(rule, title, "testhouse-zu-m-edt-tester", product_id=BARE)
    assert placed == (BARE, "address_stays")
    # and so it does beside a name that may be the same one, but not beside another
    for name, word in (("Zu Night", "address_stays"), ("Zu Le Parfum", "own_gender")):
        title = "Testhouse %s for Women EDT 100ml Tester" % name
        placed = _place(rule, title, "testhouse-zu-m-edt-tester", product_id=BARE)
        assert placed[1] == word


def test_ck2b_p2_5_46_a_name_shares_no_mark_with_another_part():
    mod = _mod()
    said = [mod.Stated("testhouse", *rest) for rest in ((), ("men",), (None, "multi"))]
    said += [mod.Stated("testhouse", letter="k"), mod.Stated("testhouse", short="x")]
    names = (None, "k", "x", "men", "multi", "bottle", "mist", "x2")
    every = [
        dataclasses.replace(one, name=name)
        for one, name in itertools.product(said, names)
    ]
    assert len({mod.own_id(BARE, one) for one in every}) == len(every) == 40


# the modes

SHOP = (
    ("Ember Nine EDP", ID, "stays"),
    ("Ember Nine for Women EDP", ID, "own_gender"),
    ("Ember Nine EDP Tester", ID, "own_pack"),
    ("Ember Nine for Women EDP Tester", ID, "split_by_key"),
    ("Ember Nine EDP (M)", OTHER, "join_by_key"),
)
STORED = (
    (ID, "Ember Nine for Men EDP"),
    (THIRD, "Ember Nine (W) Tester EDP"),
)


#: joining never goes further than setting apart; every other pair is off
JOINS = {
    ("apply", "apply"): "apply",
    ("apply", "dry"): "dry",
    ("dry", "apply"): "dry",
    ("dry", "dry"): "dry",
}


@pytest.mark.parametrize(
    "split, join",
    itertools.product(("off", "dry", "apply", "", "true", None), repeat=2),
)
def test_ck2b_p2_5_22_each_half_has_its_mode(split, join):
    """Off says "stays" and "new", dry says what apply would do and files as today."""
    rule = _rule(*STORED, split=split, join=join)
    applied = _rule(*STORED)
    for title, product_id, word in SHOP:
        would, said = _place(applied, title, product_id=product_id)
        assert said == word
        mode = JOINS.get((split, join)) if word == "join_by_key" else split
        filed, said = _place(rule, title, product_id=product_id)
        assert filed == (would if mode == "apply" else product_id), (title, filed)
        off = {"join_by_key": "new"}.get(word, "stays")
        assert said == (word if mode in ("dry", "apply") else off), (title, said)


def test_ck2b_p2_5_22b_the_words_of_the_modes():
    common = importlib.import_module("scripts.kb_seed_common")
    assert (_mod().APPLY, _mod().DRY) == (common.MODE_APPLY, common.MODE_DRY)


def test_ck2b_p2_5_23_dry_learns_what_is_really_filed():
    """The products a dry run would make are not in the store, so nothing is filed there."""
    rule = _rule((ID, "Ember Nine for Men EDP"), split="dry", join="dry")
    title = "Ember Nine for Women EDP"
    for _shop in range(2):
        assert _place(rule, title) == (ID, "own_gender")
        rule.shop_ended(True)
    assert _place(rule, title, product_id=OTHER) == (OTHER, "new")
    assert _place(rule, title, product_id=OTHER) == (OTHER, "stays")
    assert _place(rule, title) == (ID, "split_by_key")


# the index


def test_ck2b_p2_5_23b_a_count_counts_the_products_it_would_make():
    rule = _rule((ID, "Ember Nine for Men EDP"), split="dry", join="dry")
    for title in (
        "Ember Nine for Women EDP",
        "Ember Nine (W) EDP",
        "Ember Nine Tester",
    ):
        assert _place(rule, title)[0] == ID
    rule.shop_ended(True)
    assert (rule.counts["own_gender"], rule.counts["own_products"]) == (2, 2)


def test_ck2b_p2_5_23d_the_own_products_of_all_shops():
    """Each counts once, whichever shop brings it and how often."""
    rule = _rule((ID, "Ember Nine for Men EDP"))
    women = "Ember Nine for Women EDP"
    for title, number in ((women, 1), ("Ember Nine Tester", 2), (women, 2)):
        _place(rule, title)
        rule.shop_ended(True)
        assert rule.counts["own_products"] == number, title


def test_ck2b_p2_5_24_a_short_read_is_a_failed_read():
    mod = _mod()
    rows = _rows(((ID, "Ember Nine EDP"), (OTHER, "Ember Nine (M) EDP")))
    assert mod.KeyJoin(rows, 2) and mod.KeyJoin(rows, 1) and mod.KeyJoin([], 0)
    for read, expected in ((rows, 3), (rows + rows, 3), ([], 1)):
        with pytest.raises(ValueError, match="short read"):
            mod.KeyJoin(read, expected)
    for read, expected in ((rows, None), ([{}], 1), ([None], 1)):
        with pytest.raises((TypeError, KeyError)):
            mod.KeyJoin(read, expected)


def test_ck2b_p2_5_24b_a_read_without_the_shops_is_a_failed_read():
    """Nobody knows then which house another shop sells: no move without a witness."""
    mod = _mod()
    rows = _rows(((ID, "Ember Nine EDP"), (OTHER, "Ember Nine (M) EDP")))
    listed = [dict(row, hosts=(ONE, TWO)) for row in rows]
    for read in (listed, [dict(row, hosts=()) for row in rows], []):
        assert mod.KeyJoin(read, len(read))
        with pytest.raises(ValueError, match="without their shops"):
            mod.KeyJoin(read, len(read), by_hosts=LISTED)
    assert mod.KeyJoin([*listed, dict(rows[0], hosts=(ONE, FAR))], 2, by_hosts=LISTED)
    with pytest.raises(KeyError):
        mod.KeyJoin(rows, 2, by_hosts=LISTED)


def test_ck2b_p2_5_24c_a_stored_name_that_breaks_the_parser(monkeypatch):
    """It has no key, and it does not cost the read."""
    store_key = _mod().store_key
    plain = store_key._plain

    def broken(text):
        if "Nine" in text:
            raise RecursionError("ck2b-p2-5")
        return plain(text)

    with monkeypatch.context() as patch:
        patch.setattr(store_key, "_plain", broken)
        rule = _rule((ID, "Ember Nine (M) EDP"), (OTHER, "Ember (M) EDP"))
    assert rule.known == 2
    placed = _place(rule, "Ember for Men EDP", product_id=THIRD)
    assert placed == (OTHER, "join_by_key")
    assert _place(rule, "Ember Nine (M) EDP", product_id=THIRD) == (THIRD, "new")


def test_ck2b_p2_5_25_products_of_another_category():
    """They count for the read and are never an answer."""
    title = "Ember Nine for Men EDP"
    rows = _rows((("skincare|testhouse|ember-nine|EDP", title),))
    rule = _mod().KeyJoin(rows, 1, split="apply", join="apply")
    assert rule.counts["products"] == 0
    assert _place(rule, title) == (ID, "new")


@pytest.mark.parametrize(
    "product_id", ("skincare|testhouse|ember-nine|EDP", "fragrances", "", None, 7)
)
def test_ck2b_p2_5_25b_an_id_of_another_category(product_id):
    """It is never the answer for a perfume, whoever asks."""
    rule = _rule((ID, "Ember Nine for Men EDP"))
    title = "Ember Nine for Women EDP"
    assert _place(rule, title, product_id=product_id) == (product_id, "not_readable")
    assert _place(rule, title, product_id=OTHER) == (OTHER, "new")
    rule.shop_ended(True)
    assert rule.counts["listings"] == rule.counts["new"] == 1
    assert rule.counts["not_readable"] == 0


def test_ck2b_p2_5_26_two_listings_of_one_shop():
    """The first title of a new product stands for it, for the same shop at once."""
    rule = _rule()
    assert _place(rule, "Ember Nine for Men EDP") == (ID, "new")
    own = _marked("~women~bottle")
    assert _place(rule, "Ember Nine for Women EDP") == (own, "own_gender")
    assert _place(rule, "Ember Nine (W) EDP") == (own, "own_gender")
    title = "Ember Nine EDP (W)"
    assert _place(rule, title, product_id=OTHER) == (own, "join_by_key")


def test_ck2b_p2_5_26b_the_products_that_a_walk_has_met():
    """By this number a night's move is asked again on the products from before its walk."""
    rule = _rule((ID, "Ember Nine for Men EDP"), ("skincare|testhouse|ember|-", "Ink"))
    known = [rule.known]
    for ok, product_id in ((False, OTHER), (True, OTHER), (None, THIRD), (True, ID)):
        _place(rule, "Ember Nine Set", product_id=product_id)
        known.append(rule.known)
        rule.shop_ended(ok)
        known.append(rule.known)
    assert known == [1, 1, 1, 1, 2, 2, 3, 3, 4]


def test_ck2b_p2_5_27_a_failed_walk_leaves_nothing():
    rule = _rule((ID, "Ember Nine for Men EDP"))
    women = "Ember Nine for Women EDP"
    assert _place(rule, women) == (_marked("~women~bottle"), "own_gender")
    assert _place(rule, "Ember Nine Set", product_id=OTHER) == (OTHER, "new_silent")
    before = dict(rule.counts)
    assert rule.shop_ended(False) == [] and rule.counts == before
    assert sum(before.values()) == before["products"] == 1
    # the next shop meets the store as it was
    assert _place(rule, women, product_id=OTHER) == (OTHER, "new")
    assert rule.shop_ended(True) == []
    assert (rule.counts["listings"], rule.counts["own_products"]) == (1, 0)
    # and the one after it meets what the shop that ended ok has added
    assert _place(rule, "Ember Nine Tester", product_id=OTHER)[1] == "own_pack"
    assert _place(rule, women) == (OTHER, "split_by_key")
    rule.shop_ended(False)
    assert _place(rule, women) == (OTHER, "split_by_key")


def test_ck2b_p2_5_27b_a_write_that_broke_off():
    """Nobody knows then what the store holds: the products stay known, and nothing is
    counted or returned."""
    rule = _rule()
    assert _place(rule, "Ember Nine for Men EDP") == (ID, "new")
    assert _place(rule, "Ember Nine for Men EDP Tester")[1] == "own_pack"
    assert rule.shop_ended(None) == [] and not any(rule.counts.values())
    own = _marked("~women~bottle")
    assert _place(rule, "Ember Nine for Women EDP") == (own, "own_gender")
    # a shop that leaves nothing takes away its own products only
    assert rule.shop_ended(False) == []
    assert _place(rule, "Ember Nine for Women EDP") == (own, "own_gender")
    assert len(rule.shop_ended(True)) == 1 == rule.counts["listings"]


# the house first: for the shops of a list, the one behind the last "by" of the title

ONE, TWO, FAR = "one.example", "two.example", "far.example"
LISTED = (ONE, TWO)
KNOWN = ("Velmora", "Velmora Amber Sky EDP", (FAR,))


def _house_rule(*stored, split="apply", by_hosts=LISTED):
    """A rule over stored products: (brand, name, the shops that sell it) each."""
    rows = [
        dict(row, brand=brand, hosts=hosts)
        for row, (brand, _name, hosts) in zip(
            _rows((THIRD + str(n), name) for n, (_b, name, _h) in enumerate(stored)),
            stored,
            strict=True,
        )
    ]
    return _mod().KeyJoin(rows, len(rows), split=split, by_hosts=by_hosts)


def _house_words(rule):
    rule.shop_ended(True)
    return rule.counts["own_house"], rule.counts["own_house_unsure"]


@pytest.mark.parametrize(
    "title",
    (
        "Ember Nine for Women, edP 100ml by Velmora",
        "EMBER NINE EDP BY VELMORA",
        "Ember Nine EDP 100ml &#8211; by Velmora",
        "Ember Nine EDP by Velmora (New Packaging)",
        "Ember Nine EDP by Velmora [No. 7",
        "Ember Nine EDP (by Velmora)",
        "Ember Nine EDP by VEL-MORA",
        # nothing of the name stands between the strength or the size and "by"
        "Ember Nine 100ml by Velmora",
        "Ember Nine Parfum by Velmora",
        "Ember Nine Extrait 100ml Spray - for Women - by Velmora",
        "Ember Nine EDP 100ml Tester without Cap by Velmora",
        "Ember Nine EDP 100ml (New Packaging) (Unisex) by Velmora",
        "Ember Nine (100ml) by Velmora",
        "Ember Nine (Refillable) EDP by Velmora",
        "Ember Nine EDP 100ml EDP by Velmora",
        "Ember Nine EDP 100ml 3.4 oz by Velmora",
        "Ember Nine 3.4 fl oz by Velmora",
        "Ember Nine (W) EDP 100ml by Velmora",
        "Ember Nine EDP 100ml (M) by Velmora",
        # words for the goods, not for a maker
        "Ember Nine Perfume EDP by Velmora",
        "Ember Fragrance for Men EDP by Velmora",
        "Ember Scent EDP by Velmora",
        "Ember Attar Oil 10ml by Velmora",
    ),
)
def test_ck2b_p2_5_33_the_title_names_another_house(title):
    rule = _house_rule(KNOWN)
    assert rule.house(ONE, TH, title) == "Velmora"
    assert _house_words(rule) == (1, 0)


@pytest.mark.parametrize(
    "host, brand, title",
    (
        ("other.example", TH, "Ember Nine EDP by Velmora"),
        (None, TH, "Ember Nine EDP by Velmora"),
        (ONE, TH, "Velmora"),
        (ONE, TH, "Velmora (Ember Nine EDP)"),
        (ONE, TH, "Ember Nine EDP"),
        (ONE, TH, "Ember Nine EDP Velmora"),
        (ONE, TH, "Ember Nine EDP by"),
        (ONE, TH, "Ember Nine Standby Velmora"),
        # the same house, in any spelling
        (ONE, "Velmora", "Ember Nine EDP by VELMORA"),
        (ONE, "VEL MORA", "Ember Nine EDP by Velmora (New)"),
        # more words than the house, or a house that no product carries
        (ONE, TH, "Ember Nine EDP by Velmora 100ml"),
        (ONE, TH, "Ember Nine by Velmora for Women"),
        (ONE, TH, "Ember Nine EDP by Velmoor"),
        # carried by this shop alone, or by a product that no shop sells
        (ONE, TH, "Ember Nine EDP by Nerrow"),
        (ONE, TH, "Ember Nine EDP by Oldhouse"),
        (ONE, TH, ""),
        (ONE, TH, None),
        (ONE, None, "Ember Nine EDP"),
        # a shop that names no brand: the listing gets no id, as today
        (ONE, None, "Ember Nine EDP by Velmora"),
    ),
)
def test_ck2b_p2_5_34_else_the_shops_own_brand(host, brand, title):
    rule = _house_rule(
        KNOWN,
        ("Nerrow", "Amber Sky EDP", (ONE,)),
        ("Oldhouse", "Amber Sky EDP", ()),
        ("&", "Amber Sky EDP", (FAR,)),
    )
    assert rule.house(host, brand, title) is brand
    assert _house_words(rule) == (0, 0)


def test_ck2b_p2_5_34b_a_shop_outside_the_list_must_carry_it():
    """The field of a listed shop is no witness, its own or the other one's: else a move
    of the one proves the house for the other the next night."""
    title = "Ember Nine EDP by Nerrow"
    for hosts, right in (
        ((ONE,), TH),
        ((TWO,), TH),
        (LISTED, TH),
        ((ONE, FAR), "Nerrow"),
        ((FAR,), "Nerrow"),
    ):
        rule = _house_rule(KNOWN, ("Nerrow", "Amber Sky EDP", hosts))
        assert rule.house(ONE, TH, title) == right, hosts
        assert rule.house(TWO, TH, title) == right, hosts


@pytest.mark.parametrize(
    "field, stored, title",
    (
        # more words of the same house, or fewer
        ("Velmora", "Velmora Paris", "Ember Nine EDP by Velmora Paris"),
        ("Velmora", "Velmora for Men", "Ember Nine EDP by Velmora for Men"),
        ("Velmora Noir", "Velmora", "Ember Nine EDP by Velmora"),
        ("Velmora (Paris)", "Velmora", "Ember Nine EDP by Velmora (Paris)"),
        # a brand with "by" in it
        ("Linehouse by Velmora", "Velmora", "Linehouse Ember Nine EDP by Velmora"),
        ("By Velmora", "Velmora", "Ember Nine EDP By Velmora"),
        # a slip in the title that another shop makes too
        ("Velmora", "Velmroa", "Ember Nine EDP by Velmroa"),
        ("Nerow", "Nerov", "Ember Nine EDP by Nerov"),
        ("Velm", "Valm", "Ember Nine EDP by Valm"),
    ),
)
def test_ck2b_p2_5_34c_the_same_house_in_two_spellings(field, stored, title):
    """There is no wrong house to mend, whatever the store key's table knows."""
    rule = _house_rule((stored, "Amber Sky EDP", (FAR,)))
    assert rule.house(ONE, field, title) == field
    assert _house_words(rule) == (0, 0)
    # under another field the same title moves, also one that looks a little like it
    for other in ("Nerrow", "Velmina"):
        assert rule.house(ONE, other, title) == stored, other


@pytest.mark.parametrize(
    "title",
    (
        "Ember Nine EDP 100ml inspired by Velmora",
        "Ember Nine EDP 100ml (Inspired by Velmora)",
        "Ember Nine EDP, our version of Amber Sky by Velmora",
        "Amber Sky EDP by Velmora (Inspired)",
        # the key cannot read it, so nobody knows
        "\u0639\u0637\u0631 Ember Nine EDP by Velmora",
        "Ember Nine EDP 100ml %s by Velmora" % ("spray " * 90),
    ),
)
def test_ck2b_p2_5_34d_a_copy_keeps_its_brand(title):
    """Else it would be filed under the house that it copies."""
    rule = _house_rule(KNOWN)
    assert rule.house(ONE, TH, title) == TH
    assert _house_words(rule) == (0, 0)


MAKERS = "Perfumes Parfums Perfumery Parfumerie Fragrances Scents Oils Attars".split()
GOODS = "Perfume Parfum Fragrance Scent Oil Attar".split()


@pytest.mark.parametrize("word", (*MAKERS, *GOODS))
def test_ck2b_p2_5_35_a_maker_is_no_house(word):
    """Copies end "by <maker> Perfumes": such a name never takes a house's place."""
    maker = "Velmora " + word
    rule = _house_rule((maker, "Amber Sky EDP", (FAR,)))
    assert rule.house(ONE, TH, "Ember Nine EDP by %s (Number 7)" % maker) == TH
    assert rule.house(ONE, TH, "Ember Nine EDP by Velmora" + word) == TH
    assert _house_words(rule) == (0, 0)
    # beside the house that the copy is made after
    rule = _house_rule(KNOWN)
    title = "Amber Sky EDP by Velmora"
    assert rule.house(ONE, "Nerrow " + word, title) == "Nerrow " + word
    if word in MAKERS:
        assert rule.house(ONE, TH, "Nerrow %s %s" % (word, title)) == TH
        assert rule.house(ONE, TH, "%s (Nerrow %s)" % (title, word)) == TH
    assert _house_words(rule) == (0, 0)
    # the whole word only
    for name in ("Nor" + word, word + "ton"):
        rule = _house_rule((name, "Amber Sky EDP", (FAR,)))
        assert rule.house(ONE, TH, "Ember Nine EDP by " + name) == name


@pytest.mark.parametrize(
    "title",
    (
        # two "by"
        "Ember by Night EDP by Velmora",
        "Ember Nine EDP by Night by Velmora",
        # the bracket names the perfume that this one is made after
        "Ember Nine EDP 100ml (Amber Sky by Velmora)",
        "Ember Nine (New) EDP (Amber Sky by Velmora",
        "Ember Nine EDP 100ml (Amber Sky (EDP) by Velmora)",
        # so does the title without a bracket, or it names a thing that comes with it
        "Ember Nine EDP 100ml - Amber Sky by Velmora",
        "Ember Nine 100ml EDP Amber Sky by Velmora",
        "Ember Nine EDP 100ml (Amber Sky) by Velmora",
        "Ember Nine EDP 100ml with Pouch by Velmora",
        # also with a strength or a size of its own
        "Ember Nine EDP 100ml - Amber Sky EDP by Velmora",
        "Ember Nine EDP 100ml - Amber Sky 50ml by Velmora",
        "Ember Nine EDP + Amber Sky EDP by Velmora",
        "Ember Nine EDP 100ml (Amber Sky EDP) by Velmora",
        # a bracket in front of the strength may name it too, whatever stands in it
        "Ember Nine (Amber Sky) EDP 100ml by Velmora",
        "Ember Nine (New) EDP by Velmora",
        "Ember (Nine (Boxed)) EDP by Velmora",
        "Ember Nine (Amber Sky EDP) EDP by Velmora",
        "Ember Nine (EDP) Kissed by Velmora",
        # neither strength nor size in front of "by": it may be a part of the name
        "Kissed by Velmora",
        "Ember Nine for Women by Velmora",
        "Ember Nine by Velmora (100ml)",
    ),
)
def test_ck2b_p2_5_36_an_unsure_title_stays(title):
    rule = _house_rule(KNOWN)
    assert rule.house(ONE, TH, title) == TH
    assert _house_words(rule) == (0, 1)
    rule = _house_rule(KNOWN)
    for sure in ("Ember Nine 100ml by Velmora", "Ember Nine EDP (by Velmora)"):
        assert rule.house(ONE, TH, sure) == "Velmora", sure


@pytest.mark.parametrize(
    "word",
    (
        "Alternative",
        "Alternatives",
        "Clone",
        "Clones",
        "Copy",
        "Copies",
        "Copycat",
        "Copycats",
        "Dupe",
        "Dupes",
        "Fake",
        "Fakes",
        "Homage",
        "Homages",
        "Imitation",
        "Imitations",
        "Impression",
        "Impressions",
        "Inspiration",
        "Inspirations",
        "Inspired",
        "Knock Off",
        "Knock-Offs",
        "Knockoff",
        "Look Alike",
        "Look-Alikes",
        "Lookalike",
        "Matching",
        "Replica",
        "Replicas",
        "Type",
        "Version",
        "Versions",
    ),
)
def test_ck2b_p2_5_36g_a_word_that_can_mark_a_copy(word):
    """The listing keeps the brand that it came with: a guard against copies, which runs
    after this rule, has to meet it as the shop sent it."""
    title = "Ember Nine EDP by Velmora"
    page = PAGE + "ember-nine-%s-edp" % word.lower().replace(" ", "-")
    for brand, text, address in (
        (TH, "Ember Nine %s EDP by Velmora" % word, None),
        ("%s %s" % (TH, word), title, None),
        (TH, title, page),
    ):
        rule = _house_rule(KNOWN)
        assert rule.house(ONE, brand, text, address) == brand, (brand, text, address)
        assert rule.shop_ended(True) == [] and rule.counts["own_house"] == 0
    assert rule.counts["own_house_unsure"] == 1
    # the whole word only
    whole = word.lower().replace(" ", "").replace("-", "")
    for longer in (whole + "ton", "ton" + whole):
        text = "Ember %s EDP by Velmora" % longer
        assert rule.house(ONE, TH, text, PAGE + longer) == "Velmora"


def test_ck2b_p2_5_36h_a_brand_field_in_arabic_letters():
    """It may hold such a word too, and nobody reads it here. So may the address."""
    title, arabic = "Ember Nine EDP by Velmora", "\u0639\u0637\u0631"
    for brand in (arabic, "%s %s" % (TH, arabic)):
        rule = _house_rule(KNOWN)
        assert rule.house(ONE, brand, title) == brand
        assert _house_words(rule) == (0, 1)
    for address in ("ember-" + arabic, "ember-%D8%B9%D8%B7%D8%B1"):
        rule = _house_rule(KNOWN)
        assert rule.house(ONE, TH, title, PAGE + address) == TH, address
        assert _house_words(rule) == (0, 1)
    assert _house_rule(KNOWN).house(ONE, "T\u00e9sthouse", title) == "Velmora"


def test_ck2b_p2_5_36i_the_address_names_the_brands_house_too():
    """The copy of another house's perfume, or a new perfume on an old address: nobody
    knows, so it stays as the shop wrote it."""
    title = "Amber Sky EDP by Velmora"
    for field, address, right in (
        (TH, "testhouse-amber-sky-edp-by-velmora", TH),
        (TH, "amber-sky-edp-test-house", TH),
        # the field's house as other shops write it
        ("Linehouse Paris", "linehouse-amber-sky", "Linehouse Paris"),
        (TH, "amber-sky-edp-by-velmora", "Velmora"),
        (TH, "testhouses-amber-sky", "Velmora"),
        (TH, "testhouse/amber-sky", "Velmora"),
    ):
        rule = _house_rule(KNOWN, ("Linehouse", "Night Sky EDP", (FAR,)))
        assert rule.house(ONE, field, title, PAGE + address) == right, address
        assert _house_words(rule) == ((1, 0) if right == "Velmora" else (0, 1)), address


def test_ck2b_p2_5_36b_the_products_of_the_brand_speak_for_it():
    """The house stands in the name of one, or the very perfume does."""
    title = "Ember Nine EDP by Velmora"
    for name, hosts, right in (
        ("Testhouse Velmora Night EDP", (FAR,), TH),
        ("Testhouse Vel Mora Night EDP", (FAR,), TH),
        ("Ember by VELMORA", (ONE, FAR), TH),
        ("Testhouse Velmoras or Novelmora EDP", (FAR,), "Velmora"),
        ("Ember (Velmora) Night", (FAR,), TH),
        ("Testhouse Ember Nine EDT 50ml", (FAR,), TH),
        ("Testhouse Ember Nine Night EDP", (FAR,), "Velmora"),
        # the rows of the listed shops themselves say nothing
        ("Ember Ten EDP by Velmora", LISTED, "Velmora"),
        ("Ember Nine EDP", LISTED, "Velmora"),
        ("Ember Ten EDP by Velmora", (), "Velmora"),
    ):
        rule = _house_rule(KNOWN, (TH, name, hosts))
        assert rule.house(ONE, TH, title) == right, name
        assert _house_words(rule) == ((0, 1) if right == TH else (1, 0)), name


def test_ck2b_p2_5_35b_a_makers_word_in_the_spelling_of_other_shops(monkeypatch):
    """The house stays a house: another spelling of it is taken, if there is one."""
    store_key = _mod().store_key
    monkeypatch.setitem(store_key._HOUSE_OF, "velmoraperfumes", "velmora")
    stored = [("Velmora Perfumes", "Amber Sky EDP", (FAR,))] * 2
    title = "Ember Nine EDP by Velmora"
    rule = _house_rule(*stored)
    assert rule.house(ONE, TH, title) == TH and _house_words(rule) == (0, 0)
    assert _house_rule(*stored, KNOWN).house(ONE, TH, title) == "Velmora"


@pytest.mark.parametrize(
    "field, title",
    (
        (TH, "Ember Nine EDP 100ml by Velmora"),
        # the field is the brand's house in another spelling
        ("Testhouse Paris", "Ember Nine EDP by Velmora"),
        ("Tetshouse", "Ember Nine EDP by Velmora"),
    ),
)
def test_ck2b_p2_5_36e_this_very_perfume(field, title):
    for name in (
        "Testhouse Ember Nine EDP",
        # a word of the name, or one more, in a bracket of the stored name
        "Testhouse Ember (Nine) EDP",
        "Testhouse Ember (Nine) EDP 100ml & 10ml",
        "Testhouse Ember Nine (Limited) EDP",
        "Testhouse Ember Nine EDP (Limited",
    ):
        rule = _house_rule(KNOWN, (TH, name, (FAR,)))
        assert rule.house(ONE, field, title) == field, name
        assert _house_words(rule) == (0, 1), name
    rule = _house_rule(KNOWN, (TH, "Testhouse Ember Ten EDP", (FAR,)))
    assert rule.house(ONE, field, title) == "Velmora"


def test_ck2b_p2_5_36f_a_product_that_nobody_can_read_says_nothing():
    """A brand or a name in Arabic letters is no doubt about another house, nor is a brand
    of signs alone."""
    arabic = "\u0639\u0637\u0631"
    velmora = "Velmora Ember Nine EDP"
    for stored in ((arabic, velmora), (TH, arabic), ("&", velmora)):
        rule = _house_rule(KNOWN, (*stored, (FAR,)))
        assert rule.house(ONE, TH, "Ember Nine EDP by Velmora") == "Velmora"
        assert _house_words(rule) == (1, 0)


def test_ck2b_p2_5_36d_every_spelling_of_the_house(monkeypatch):
    """The store key's table counts in the names of the brand's products too."""
    store_key = _mod().store_key
    monkeypatch.setitem(store_key._HOUSES, "velmora", ("nightvelm",))
    rule = _house_rule(KNOWN, (TH, "Testhouse Night-Velm Sky EDP", (FAR,)))
    assert rule.house(ONE, TH, "Ember Nine EDP by Velmora") == TH
    assert _house_words(rule) == (0, 1)


def test_ck2b_p2_5_36c_the_title_names_both_houses():
    """A licensed line and its maker, or a maker of copies and the house that it copies:
    whoever sells the field's house. So a field that is a word of the perfume's name stays
    too."""
    for title in (
        "Linehouse Ember Nine EDP by Velmora",
        "Ember Nine EDP by Velmora (Linehouse)",
    ):
        for hosts, field, right in (
            ((FAR,), "Linehouse", "Linehouse"),
            ((FAR,), "Linehouse Paris", "Linehouse Paris"),
            (LISTED, "Linehouse", "Linehouse"),
            ((), "Linehouse", "Linehouse"),
            ((), "Line-House", "Line-House"),
            # nobody knows that these two are one
            (LISTED, "Linehouse Paris", "Velmora"),
        ):
            rule = _house_rule(KNOWN, ("Linehouse", "Night Sky EDP", hosts))
            assert rule.house(ONE, field, title) == right, (title, hosts)
            assert _house_words(rule) == ((1, 0) if right == "Velmora" else (0, 1))
    rule = _house_rule(KNOWN)
    assert rule.house(ONE, "Ember", "Ember Nine EDP by Velmora") == "Ember"
    assert rule.house(ONE, "Embers", "Ember Nine EDP by Velmora") == "Velmora"


def test_ck2b_p2_5_37_the_spelling_of_the_other_shops():
    """The one most of their products have; between two equals always the same."""
    title = "Ember Nine EDP by velmora"
    stored = [("VELMORA", "Amber Sky EDP", (FAR,))]
    stored += [("Vel-Mora", "Amber Sky EDP", (ONE,))] * 3
    assert _house_rule(*stored).house(ONE, TH, title) == "VELMORA"
    stored += [("Velmora", "Amber Sky EDP", (FAR,))]
    for order in (stored, stored[::-1]):
        assert _house_rule(*order).house(ONE, TH, title) == "Velmora"
    # a listed shop has no say, so both of them get the same one
    stored += [("VELMORA", "Amber Sky EDP", (TWO,))]
    assert {_house_rule(*stored).house(host, TH, title) for host in LISTED} == {
        "Velmora"
    }
    stored += [("VELMORA", "Amber Sky EDP", (FAR,))]
    assert _house_rule(*stored).house(ONE, TH, title) == "VELMORA"


def test_ck2b_p2_5_37b_capitals_do_not_split_a_majority(monkeypatch):
    store_key = importlib.import_module("app.services.kb_store_key")
    monkeypatch.setitem(store_key._HOUSE_OF, "velmoraville", "velmora")
    stored = [("Velmora Ville", "Amber Sky EDP", (FAR,))] * 3
    title = "Ember Nine EDP by Velmora"
    assert _house_rule(*stored).house(ONE, TH, title) == "Velmora Ville"
    stored += [("VELMORA", "Amber Sky EDP", (FAR,))] * 2
    stored += [("Velmora", "Amber Sky EDP", (FAR,))] * 2
    assert _house_rule(*stored).house(ONE, TH, title) == "Velmora"
    # products count, not spellings
    stored += [("Velmora Ville", "Amber Sky EDP", (FAR,))] * 2
    assert _house_rule(*stored).house(ONE, TH, title) == "Velmora Ville"


@pytest.mark.parametrize("split", ("apply", "dry", "off", "", "true", None))
def test_ck2b_p2_5_38_the_house_goes_with_setting_apart(split):
    title = "Ember Nine EDP by Velmora"
    rule = _house_rule(KNOWN, split=split)
    assert rule.house(ONE, TH, title) == ("Velmora" if split == "apply" else TH)
    assert rule.house(ONE, TH, "Ember by Night by Velmora") == TH
    assert _house_words(rule) == ((1, 1) if split in ("apply", "dry") else (0, 0))
    rule = _house_rule(KNOWN, by_hosts=())
    assert rule.house(ONE, TH, title) == TH and _house_words(rule) == (0, 0)


def test_ck2b_p2_5_39_every_new_house_is_a_sample():
    """They are few and all judged; they are no listings of their own in the counts."""
    mod = _mod()
    rule = _house_rule(KNOWN)
    titles = ["Ember %d EDP by Velmora" % n for n in range(10, 10 + 3 * mod.SAMPLE)]
    for title in titles:
        rule.house(ONE, TH, title, PAGE + "ember")
    assert rule.shop_ended(False) == [] and rule.shop_ended(True) == []
    assert rule.counts["own_house"] == 0
    for title in titles:
        rule.house(ONE, TH, title, PAGE + "ember")
    samples = rule.shop_ended(True)
    assert sorted(sample["title"] for sample in samples) == titles
    assert samples[0] == {
        "word": "own_house",
        "brand": TH,
        "title": samples[0]["title"],
        "address": PAGE + "ember",
        "from_id": None,
        "from_name": TH,
        "to_id": None,
        "to_name": "Velmora",
    }
    assert rule.counts["own_house"] == len(titles) and rule.counts["listings"] == 0
    # a listing that the filing rule moves too is a sample of both
    rule = _house_rule(KNOWN, (TH, "Ember Nine EDP for Men", (FAR,)))
    title = "Ember Ten EDP for Women by Velmora"
    rule.house(ONE, TH, title, PAGE + "ember")
    assert (
        _place(rule, title, PAGE + "ember", product_id=THIRD + "1")[1] == "own_gender"
    )
    words = [sample["word"] for sample in rule.shop_ended(True)]
    assert sorted(words) == ["own_gender", "own_house"]


@pytest.mark.parametrize("split", ("apply", "dry"))
def test_ck2b_p2_5_39b_a_house_that_gives_no_id(split):
    """ "Velmora for Men EDP by Velmora": without the house nothing names a perfume."""
    asked = []

    def fits(answer):
        return lambda brand: asked.append(brand) or answer

    title = "Ember Nine EDP by Velmora"
    rule = _house_rule(KNOWN, split=split)
    assert rule.house(ONE, TH, title, None, fits(False)) == TH
    assert rule.shop_ended(True) == []
    assert _house_words(rule) == (0, 1) and asked == ["Velmora"]
    right = rule.house(ONE, TH, title, fits=fits(True))
    assert right == ("Velmora" if split == "apply" else TH)
    assert _house_words(rule) == (1, 1) and asked == ["Velmora"] * 2
    # it is asked for a house that the title names, for nothing else
    rule.house(ONE, TH, "Ember Nine EDP", None, fits(False))
    rule.house(ONE, TH, "Ember by Night by Velmora", None, fits(True))
    rule.house(FAR, TH, title, None, fits(False))
    assert _house_words(rule) == (1, 2) and asked == ["Velmora"] * 2

    def broken(_brand):
        raise ValueError("ck2b-p2-5")

    assert rule.house(ONE, TH, title, None, broken) == TH
    assert _house_words(rule) == (1, 3)


def test_ck2b_p2_5_23c_a_count_hands_out_the_samples_of_apply():
    """The counting nights are judged by them: the same moves, ids and names."""
    men, page = "Ember Nine for Men EDP", PAGE + "ember"
    handed = []
    for split in ("apply", "dry"):
        rule = _house_rule(KNOWN, (TH, men, (FAR,)), split=split)
        rule.house(ONE, TH, "Ember Ten EDP by Velmora", page)
        rule.place(THIRD + "1", "Nerrow Hill", men, page)
        rule.place(THIRD + "1", TH, "Ember Nine for Women EDP", page)
        handed.append(rule.shop_ended(True))
    assert handed[0] == handed[1] and len(handed[0]) == 3


def test_ck2b_p2_5_40_a_fault_in_the_house_rule(monkeypatch):
    def broken(*_args):
        raise RecursionError("ck2b-p2-5")

    rule = _house_rule(KNOWN)
    monkeypatch.setattr(_mod(), "_house", broken)
    assert rule.house(ONE, TH, "Ember Nine EDP by Velmora") == TH
    assert _house_words(rule) == (0, 1)


# counts and samples


def test_ck2b_p2_5_28_the_counts_add_up():
    mod = _mod()
    rule = _rule(*STORED)
    assert tuple(rule.counts) == mod.COUNTS
    assert sum(rule.counts.values()) == rule.counts["products"] == len(STORED)
    for _shop in range(2):
        for title, product_id, _word in SHOP:
            _place(rule, title, product_id=product_id)
        _place(rule, "Ember Nine (W) EDP")
        rule.shop_ended(True)
    counts = rule.counts
    assert tuple(counts) == mod.COUNTS
    assert (counts["products"], counts["shops"], counts["listings"]) == (2, 2, 12)
    assert sum(counts[word] for word in mod.WORDS) == 12
    assert counts["own_gender"] == 4 and counts["own_products"] == 2
    assert all(type(number) is int for number in counts.values())
    assert set(mod.SAMPLED) <= set(mod.WORDS + mod.HOUSE_WORDS)
    assert len(set(mod.COUNTS)) == len(mod.COUNTS)


def test_ck2b_p2_5_29_the_samples():
    rule = _rule(*STORED)
    title, address = "Ember Nine for Women EDP", PAGE + "ember-nine"
    _place(rule, title, address)
    _place(rule, "Ember Nine EDP Tester (W)")
    _place(rule, "Ember Nine EDP (M)", product_id=OTHER)
    _place(rule, title, "ember-nine-m")
    _place(rule, "Ember Nine EDP")
    samples = {sample["word"]: sample for sample in rule.shop_ended(True)}
    assert set(samples) == {
        "own_gender",
        "split_by_key",
        "join_by_key",
        "address_stays",
    }
    assert samples["own_gender"] == {
        "word": "own_gender",
        "brand": TH,
        "title": title,
        "address": address,
        "from_id": ID,
        "from_name": "Testhouse: Ember Nine for Men EDP",
        "to_id": _marked("~women~bottle"),
        "to_name": None,
    }
    assert samples["split_by_key"]["to_name"] == "Testhouse: Ember Nine (W) Tester EDP"
    joined = samples["join_by_key"]
    assert (joined["from_name"], joined["to_id"]) == (None, ID)
    assert joined["to_name"] == "Testhouse: Ember Nine for Men EDP"
    assert samples["address_stays"]["to_id"] == ID


@pytest.mark.parametrize(
    "split, join, all_of_them",
    (
        ("dry", "", True),
        ("dry", "dry", True),
        ("apply", "dry", True),
        ("apply", "", False),
        ("apply", "apply", False),
    ),
)
def test_ck2b_p2_5_29b_while_it_counts_every_move_is_a_sample(split, join, all_of_them):
    """What a half would do can be asked again listing by listing before it files. A move
    by the key is a sample each time once no half counts, too."""
    mod = _mod()
    rule = _rule(*STORED, split=split, join=join)
    titles = ["Ember Nine for Women EDP %d00ml" % n for n in range(1, 3 * mod.SAMPLE)]
    for title in titles:
        _place(rule, title)
        _place(rule, title + " Tester")
    samples = rule.shop_ended(True)
    words = [sample["word"] for sample in samples]
    each = len(titles) if all_of_them else mod.SAMPLE
    # in turns, so that the first ones hold each word whatever number a caller takes
    rest = len(titles) - each
    assert words == ["own_gender", "split_by_key"] * each + ["split_by_key"] * rest
    assert rule.shop_ended(True) == rule.shop_ended(False) == []


def test_ck2b_p2_5_29c_a_rare_word_is_among_the_first():
    rule = _rule(*STORED, split="dry")
    for n in range(1, 30):
        _place(rule, "Ember Nine for Women EDP %d00ml" % n)
    _place(rule, "Ember Nine EDP Tester (W)")
    _place(rule, "Ember Nine EDP Gift Set")
    words = [sample["word"] for sample in rule.shop_ended(True)]
    assert words[:3] == ["own_gender", "own_pack", "split_by_key"]
    assert words[3:] == ["own_gender"] * 28


def test_ck2b_p2_5_30_the_samples_are_few_and_not_the_first():
    """At most SAMPLE of a word, and the same ones whatever the order of the feed."""
    mod = _mod()
    titles = ["Ember Nine for Women EDP %d00ml" % n for n in range(1, 30)]
    first = [text for title in titles for text in (title, title + " Tester")]
    drawn = []
    for order in (titles, titles[::-1], random.Random(3).sample(titles, 29)):
        rule = _rule((ID, "Ember Nine for Men EDP"))
        for title in order:
            _place(rule, title)
            _place(rule, title + " Tester")
        samples = rule.shop_ended(True)
        assert rule.shop_ended(True) == []
        assert [sample["word"] for sample in samples] == ["own_gender"] * mod.SAMPLE
        drawn.append([sample["title"] for sample in samples])
    assert drawn[0] == drawn[1] == drawn[2]
    assert set(drawn[0]) != set(first[: mod.SAMPLE])
    # a listing that the feed holds twice is one sample, and two in the counts
    rule = _rule((ID, "Ember Nine for Men EDP"))
    for page in ("ember", "nine", "ember"):
        _place(rule, titles[0], PAGE + page)
    assert len(rule.shop_ended(True)) == 2 and rule.counts["own_gender"] == 3


def test_ck2b_p2_5_30c_the_first_ones_of_a_count_are_those_that_filing_draws():
    """Where a listing gets the same word in both modes, a judge sees the same ones."""
    drawn = {}
    for mode in ("dry", "apply"):
        rule = _rule((ID, "Ember Nine for Men EDP"), split=mode, join=mode)
        for n in range(1, 30):
            _place(rule, "Ember Nine for Women EDP %d00ml" % n)
        drawn[mode] = [sample["title"] for sample in rule.shop_ended(True)]
    assert len(drawn["dry"]) == 29 and len(drawn["apply"]) == _mod().SAMPLE
    assert drawn["dry"][: _mod().SAMPLE] == drawn["apply"]


def test_ck2b_p2_5_30b_ten_of_a_word():
    assert _mod().SAMPLE == 10


def test_ck2b_p2_5_31_any_text_is_filed():
    """No text raises, and the answer is a whole id of the same strength."""
    rng = random.Random(25)
    pieces = (
        "Ember", "nine", "EDP", "eau de parfum", "ml", "100", "7,5", "2 pcs", "set",
        "for men", "(W)", "m", "x", "tester", "+", "|", "-", "~", ".", "'", "&amp;",
        "body spray", "oil", "\u00e9", "\u0660", "\x00", "\ud800", "\U0001f339", TH,
        " ", "/", "?", "#", "(", ")", "one",
    )  # fmt: skip

    def text():
        return rng.choice(("", " ")).join(rng.choices(pieces, k=rng.randint(1, 9)))

    rows = _rows(((ID, "Ember Nine for Men EDP"), (OTHER, "Ember X Gift Set")))
    rows += [{"id": THIRD + "2", "brand": "Nine", "name": "Ember"}]
    rows = [dict(row, hosts=(FAR,)) for row in rows]
    rule = _mod().KeyJoin(rows, 3, split="apply", join="apply", by_hosts=LISTED)
    for _ in range(1500):
        product_id = rng.choice((ID, OTHER, THIRD))
        assert rule.house(ONE, TH, text() + " by " + text()) in (TH, "Nine")
        filed, word = rule.place(product_id, TH, text(), text())
        assert word in _mod().WORDS and word != "fault"
        assert filed.count("|") == 3 and filed.endswith("|EDP")
        rule.shop_ended(rng.random() < 0.7)


def test_ck2b_p2_5_32_pure_module():
    _mod()
    data = (ROOT / MODULE_REL).read_bytes().replace(b"\r\n", b"\n")
    assert b"\r" not in data and all(byte < 128 for byte in data)
    tree = ast.parse(data)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imports |= {"%s.%s" % (node.module, alias.name) for alias in node.names}
    used = {name for name in imports if not name.startswith(("typing.", "__future__."))}
    assert used == {
        "hashlib",
        "re",
        "collections.Counter",
        "collections.defaultdict",
        "dataclasses.dataclass",
        "difflib.SequenceMatcher",
        "urllib.parse.unquote",
        "app.services.kb_store_key",
    }
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert not called & {"open", "print", "input", "eval", "exec", "__import__"}
