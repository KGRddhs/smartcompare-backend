"""OPTION-WORD: an option whose own title says tester, sample, refill, set, care goods or a flawed
bottle gets no row. Every shop, product and text is invented; no row opens a connection.
"""

import collections
import json
import logging
import types

import pytest

from scripts import feed_row_rules as rules
from tests import test_hra_reader_shop_rows as hra
from tests import test_rdr_perf_perfume_test as perf
from tests import test_rdr_small_night as small
from tests import test_rdr_small_rules as codes
from tests import test_s81_d09_feed_walker as d09

FLAG = "ENABLE_FEED_WALKER_OPTION_WORD"
ARABIC = "\u0639\u0637\u0631 \u0643\u0648\u064a\u0646\u0641\u0627\u0631\u0627 \u0639\u0646\u0628\u0631"
NAME = "Quenvara Amber Eau de Parfum"
SHOP, SHOP_2, WOO = perf.SHOP_A, "second-shop.example.test", perf.WOO_A
SAYS = {
    "tester": "100ml Tester|Tester|TESTER 100 ML|100mlTester|Tester100ml|(Tester) 100ml|100 ml / Tester"
    "|Casino Tester|\u0644\u064a\u0645\u0648 \u062a\u0633\u062a\u0631|Testers|100ml testeur|100 ml - Tester without cap|\u062a\u0633\u062a\u0631 100 \u0645\u0644|100\u0645\u0644 \u062a\u0633\u062a\u0631|\u0627\u0644\u062a\u0633\u062a\u0631|\u062a\u064a\u0633\u062a\u0631|\u062a\u0633\u062a\u0631 \u0628\u062f\u0648\u0646 \u063a\u0637\u0627\u0621"
    "|100ml TSTR|100 \u0645\u0644 \u062a\u0633\u062a\u064a\u0631|\u062a\u0627\u0633\u062a\u0631|\u062a\u0633\u062a\u0631\u0632 100 \u0645\u0644|\u062a\u06cc\u0633\u062a\u0631 100 \u0645\u0644|100\u0645\u0644\u062a\u0633\u062a\u0631|Un testeur 100ml",
    "sample": "Brand Sample|Full Bottle with sample 2ml|Bottle + sample (2ml)|Sample with Box|\u0645\u0639 \u0639\u064a\u0646\u0629 2 \u0645\u0644|Sample|2ml Sample|Decant 5ml|5 ml / Decant|10ml decanted|Vial 2ml|\u0639\u064a\u0646\u0629 2 \u0645\u0644|\u0639\u064a\u0646\u0647|\u0627\u0644\u0639\u064a\u0646\u0627\u062a"
    "|\u062a\u0642\u0633\u064a\u0645\u0629 5 \u0645\u0644|\u062a\u0642\u0633\u064a\u0645 10\u0645\u0644|\u062f\u064a\u0643\u0627\u0646\u062a 10 \u0645\u0644|\u0633\u0627\u0645\u0628\u0644|\u00c9chantillon 2ml|\u0639\u0628\u0648\u0629 \u062a\u062c\u0631\u064a\u0628\u064a\u0629 5 \u0645\u0644",
    "refill": "100ml Refill Sold Out|100ml Refill|Refill|Re-fill 75ml|Eco Refill 100ml|Recharge 100ml|\u0631\u064a\u0641\u064a\u0644 100 \u0645\u0644"
    "|\u0625\u0639\u0627\u062f\u0629 \u062a\u0639\u0628\u0626\u0629 100 \u0645\u0644|\u0627\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629|\u0639\u0628\u0648\u0629 \u0644\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629",
    "set": "100ml plus 10ml|100ml plus candle|Gift Set|100ml Gift Set|Set of 2|100ml + 10ml|100ml x 2|2 x 100ml|3 pcs|Coffret|100ml & Body Lotion"
    "|Duo|Bundle|100ml Gift Pack|100ml w/ 10ml|100ml + pouch 10ml|100ml with pouch, 10ml spray|100 \u0645\u0644 \u0645\u0639 \u0643\u064a\u0633 10 \u0645\u0644|100ml with box of 6|\u0628\u0627\u0642\u0629|\u0628\u0643\u062c 100 \u0645\u0644|\u062d\u0628\u062a\u064a\u0646|\u062d\u0628\u062a\u0627\u0646|\u0637\u0642\u0645|\u0637\u0642\u0645 \u0647\u062f\u064a\u0629 100 \u0645\u0644|\u0645\u062c\u0645\u0648\u0639\u0629"
    "|Casino Set 100ml|50ml + Gift|100ml (Carton of 24)|2 Bottle 100ml|12 Bottle 50ml|12 Piece 50ml|2 \u0639\u0637\u0631 100 \u0645\u0644|3 \u0639\u0644\u0628\u0629 50 \u0645\u0644",
    "sizes": "100ml/50ml|100ml / 10ml|100ml, 10ml mini|100ml (free 10ml)|50/100ml|50 or 100ml|3.4oz / 1.7oz|2, 5, 10 ml"
    "|1/2 oz|50/100ml (1.7/3.4 oz)|100ml / 0.33 oz",
    "care": "Hair Parfum 50ml|Body Parfum|Fine Body Mist 250ml|Hair Mist 50ml|Body Lotion 200ml|Body Mist|Hair & Body Mist 100ml|Deodorant 150ml|Deo|Shower Gel"
    "|After Shave 100ml|After-Shave Balm|Hair-Perfume 50ml|Perfume Mist 100ml|Body Splash 250ml|Candle 200g|\u0639\u0637\u0631 \u0634\u0639\u0631 50 \u0645\u0644|\u0639\u0637\u0631 \u0644\u0644\u0634\u0639\u0631|\u0645\u0639\u0637\u0631 \u0627\u0644\u062c\u0633\u0645|\u0644\u0648\u0634\u0646|\u0645\u0632\u064a\u0644 \u0639\u0631\u0642|\u0628\u0648\u062f\u064a \u0645\u0633\u062a"
    "|D\u00e9odorant 150ml|Savon|Pillow Spray|\u0645\u0639\u0637\u0631 \u0645\u0641\u0627\u0631\u0634|\u0645\u0639\u0637\u0631 \u0645\u0644\u0627\u0628\u0633|\u0645\u0639\u0637\u0631 \u063a\u0631\u0641|\u0645\u062e\u0645\u0631\u064a\u0629|\u0628\u0639\u062f \u0627\u0644\u062d\u0644\u0627\u0642\u0629|\u062c\u0644 \u0627\u0644\u0627\u0633\u062a\u062d\u0645\u0627\u0645"
    "|Hair EDP 50ml|50ml EDP for Hair|Hair Perfum 30ml|Parfum Cheveux 30ml|\u0628\u0627\u0631\u0641\u064a\u0648\u0645 \u0627\u0644\u0634\u0639\u0631 50 \u0645\u0644|\u0628\u0631\u0641\u064a\u0648\u0645 \u0644\u0644\u0634\u0639\u0631",
    "flawed": "100ml with cap missing|100ml without the original box|100ml without carton|100ml without its outer carton|100ml without box|100ml w/out box|Unboxed 100ml|100 ml no box|100ml No-Cap|100ml Open box|Box missing|Damaged"
    "|100ml used|\u0628\u062f\u0648\u0646 \u0639\u0644\u0628\u0629 100 \u0645\u0644|100\u0645\u0644 \u0628\u062f\u0648\u0646 \u0643\u0631\u062a\u0648\u0646|\u0628\u062f\u0648\u0646 \u063a\u0637\u0627\u0621|\u0645\u0633\u062a\u0639\u0645\u0644"
    "|Boxless 100ml|Pre-owned 100ml|Unsealed|Box not included|sans bo\u00eete|\u0628\u062f\u0648\u0646 \u063a\u0644\u0627\u0641",
}
STAYS = (
    "9 Parfum 100ml|Velvet 9 Bottle 100ml|7 Perfume 50ml|No 9 Bottle 100ml|15ml (0.4 oz)|100ml with sample|100ml with a free sample|100ml + Sample|With Samples|100 \u0645\u0644 \u0645\u0639 \u0639\u064a\u0646\u0629|No. 5 / 100ml|50 / 100ml"
    "|15ml (1/2 oz)|15ml / 1/2 oz|90ml / 3 oz|100ml / 34 oz|1 Bottle 100ml|No 2 Perfume 100ml|100ml Carton"
    "|100ml / 3.4oz|100ml + carton|100ml plus free sample|100ml plus a gift box|Velvet Plus 100ml|Gift Box 100ml|"
    "100ml|Default Title|100 ml / Eau de Parfum|EDP 100ml|50ml Refillable|100ml Non-Refillable|100ml with Box"
    "|\u0642\u0627\u0628\u0644 \u0644\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629 100 \u0645\u0644|\u0639\u0628\u0648\u0629 \u0642\u0627\u0628\u0644\u0629 \u0644\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629|\u0642\u0627\u0628\u0644\u0629 \u0644\u0644\u062a\u0639\u0628\u0626\u0629|100ml New|Sealed 100 ml|100 \u0645\u0644|\u0644\u0644\u0631\u062c\u0627\u0644 100 \u0645\u0644|\u0631\u0648\u0627\u0626\u062d \u0645\u0639\u064a\u0646\u0629|Full Bottle"
    "|Intense / 90ml|Men / 100ml|100ml (3.4 oz)|3.4 fl.oz|Black|Attar 12ml|Perfume Oil 10ml|Roll on 10ml|Mini 10ml"
    "|Travel Spray 10ml|\u0628\u0648\u0643\u0633 100 \u0645\u0644|100ml Never Used|100ml Not Opened|Non-Tester 100ml|100ml Not a Tester|\u062c\u062f\u064a\u062f \u063a\u064a\u0631 \u0645\u0633\u062a\u0639\u0645\u0644 100 \u0645\u0644|\u0644\u064a\u0633 \u062a\u0633\u062a\u0631|\u0644\u064a\u0633\u062a \u0639\u064a\u0646\u0629"
    "|100ml No Tester|Without Tester 100ml|100ml not the tester|100ml w/o sample|No Refill|Un-used 100ml|Never been used|Sans testeur"
    "|\u0628\u062f\u0648\u0646 \u062a\u0633\u062a\u0631|\u0645\u0648 \u062a\u0633\u062a\u0631|\u0645\u0628 \u062a\u0633\u062a\u0631|\u0645\u0634 \u062a\u0633\u062a\u0631|\u0628\u0644\u0627 \u062a\u0633\u062a\u0631|\u062f\u0648\u0646 \u062a\u0633\u062a\u0631|\u0625\u0645\u0643\u0627\u0646\u064a\u0629 \u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629|100ml Not an Opened Box|100ml without any Damage|\u062c\u062f\u064a\u062f \u0648\u063a\u064a\u0631 \u0645\u0641\u062a\u0648\u062d|100ml No Damage|100ml without gift box|\u0628\u062f\u0648\u0646 \u0639\u0644\u0628\u0629 \u0647\u062f\u064a\u0629 100 \u0645\u0644|100 \u0645\u0644 \u0628\u062f\u0648\u0646 \u0628\u0648\u0643\u0633 \u0647\u062f\u064a\u0629"
    "|100ml + Box|100ml + Gift Bag|100ml (+2 BD)|100ml +$5|100 \u0645\u0644 + 2 \u062f\u064a\u0646\u0627\u0631|100ml + Free Delivery|100 \u0645\u0644 + \u0639\u0644\u0628\u0629|100ml with Box (3.4 oz)|100ml Not a Set"
    "|Bottle Only|\u0632\u062c\u0627\u062c\u0629 \u0641\u0642\u0637|100ml Gift Box Not Included|Wooden box not included|extra cap not included|100ml sans bo\u00eete cadeau"
    "|W/100ml|M/W/100ml|100ml with Gift Pack|100ml \u0628\u0627\u0643\u064a\u062c \u062c\u062f\u064a\u062f|\u0627\u0644\u0639\u0628\u0648\u0629 \u0627\u0644\u0642\u0627\u0628\u0644\u0629 \u0644\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629|\u0627\u0644\u063a\u064a\u0631 \u0645\u0633\u062a\u0639\u0645\u0644|100ml with Box (3.4 oz) |Refill sold separately|Refill not included|Recharge non incluse|\u064a\u0645\u0643\u0646 \u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629|100ml Fine Mist Spray|Sunset Oud|Reset 100ml|Oud Satin 50ml|Latest 100ml|Testament 100ml"
    "|Contest 50ml|Vialli 100ml|Chemist 50ml|Optimist 100ml|Candlelight 100ml|Deodar 100ml|Decanter 100ml|Carven 100ml"
    "|100ml Oscar Perfume|Unused 100ml|Fused Oud 100ml|Boxer 50ml|"
)
#: the page's title, its options, the sizes that get a price today; with the rule at apply the sizes that get
#: one and which option gives it
PAGES = [
    (NAME, "100ml Tester", [100], []),
    (NAME, "50ml|100ml Tester", [50, 100], [(50, 0)]),
    (NAME, "100ml|100ml Tester", [], [(100, 0)]),
    (NAME, "100ml|50ml", [50, 100], [(50, 1), (100, 0)]),
    (NAME, "100 ml / Decant", [100], []),
    (NAME, "100ml|100ml Gift Set", [], [(100, 0)]),
    (NAME, "100ml|Hair Mist 50ml", [50, 100], [(100, 0)]),
    (NAME, "50ml|100ml|100ml Tester|100ml without box", [50], [(50, 0), (100, 1)]),
    (NAME + " 100ml", "Tester", [100], []),
    (NAME + " 100ml", "Tester|Full Bottle", [], [(100, 1)]),
    (NAME + " 100ml", "Sealed|Tester|Decant 5ml", [5], [(100, 0)]),
    (NAME + " 100ml", "Sealed|Decant 5ml", [5, None], [(100, 0)]),
    (NAME + " 100ml", "Gift Set|Travel Spray", [], []),
    (NAME + " Tester", "100ml Tester", [100], [(100, 0)]),
    (NAME + " Tester", "100ml Tester|50ml Tester without box", [50, 100], [(100, 0)]),
    (NAME, "100ml|100ml / 10ml", [10, 100], [(100, 0)]),
    (NAME + " 100ml", "Tester|EDP", [], [(100, 1)]),
    (NAME + " 100ml", "Tester|Eau de Toilette", [], []),
    (NAME + " 100ml + 10ml", "Tester|Full Bottle", [], []),
    (NAME, "Tester|Full Bottle", [], [(None, 1)]),
    (NAME, "Gift Set|Travel Spray", [], []),
    (NAME, "Tester|50 mls", [], []),
    (NAME, "100ml|100ml with Free Sample", [], [(100, 0)]),
    (NAME, "100ml Tester|Eau de Toilette 100ml", [], []),
]


def _page(n, title, options, codes=()):
    """Product ``n`` of a shop: its options cost 40, 39, 38 ..., the later ones less."""
    made = [
        dict(perf._variant(10 * n + i, text), price="%d.000" % (40 - i))
        for i, text in enumerate(options.split("|"))
    ]
    for option, code in zip(made, codes, strict=False):
        option["barcode"] = code
    return perf._shop(d09, n, title, variants=made)


def _shop(products, host=SHOP, rank=1):
    origin = "https://" + host
    routes = {
        origin + "/meta.json": hra._meta(country="BH"),
        origin + "/products.json": d09._shop_page(products),
    }
    return [d09._merchant(host, rank=rank, country="BH")], routes


def _night(monkeypatch, tmp_path, caplog, world, mode, more=(), **modes):
    more = [*more, (FLAG, mode)]
    return small._night(monkeypatch, tmp_path, caplog, world, more=more, **modes)


def _same(run, base):
    """The same requests, waits, writes and rows."""
    pairs = perf._same_rig(run, base)
    return pairs == [(field, True) for field, _ in pairs]


def _texts(run):
    """The lines on option texts, without the name all lines share."""
    head = "[FEED_WALKER] option_text"
    return [text[len(head) :] for _, _, text in run.records if text.startswith(head)]


@pytest.mark.parametrize("kind", list(SAYS))
def test_w1_the_words(kind):
    texts = SAYS[kind].split("|")
    assert [text for text in texts if kind not in rules.option_kinds(text)] == []
    first = [text for text in texts if rules.option_kinds(text)[0] != kind]
    assert first == []


def test_w1b_the_words_of_a_plain_bottle():
    assert [t for t in STAYS.split("|") if rules.option_kinds(t)] == []


#: the options of a page whose title says 100ml, the counts, and which options stay at apply
ONE_PAGE = [
    ("Default Title", {}, [0]),
    ("Travel Spray", {"unknown": 1}, [0]),
    ("Tester", {"tester": 1, "alone": 1}, []),
    ("Tester|Full Bottle", {"tester": 1, "back": 1}, [1]),
    ("Sealed|Decant 5ml", {"sample": 1, "alone": 1, "back": 1}, [0]),
    # the last option takes the size of the title only when it is surely that bottle
    ("Gift Set|Travel Spray", {"set": 1, "last": 1}, []),
    ("Tester|With Gift Box", {"tester": 1, "last": 1}, []),
    ("Tester|50 mls", {"tester": 1, "last": 1}, []),
    ("Tester|50 \u0645\u0644", {"tester": 1, "last": 1}, []),
    ("Tester|50", {"tester": 1, "last": 1}, []),
    ("Tester|\u00bd oz", {"tester": 1, "last": 1}, []),
    ("Tester|Parfum", {"tester": 1, "last": 1}, []),
    ("Tester|EDP", {"tester": 1, "back": 1}, [1]),
    ("100ml|100ml / 10ml", {"sizes": 1, "alone": 1}, [0]),
    ("Gift Box 100ml", {"unknown": 1}, [0]),
    ("Tester|With Cap", {"tester": 1, "back": 1}, [1]),
    (
        "Tester|100 \u0645\u0644 \u0645\u063a\u0644\u0641",
        {"tester": 1, "back": 1},
        [1],
    ),
    ("Tester|" + NAME, {"tester": 1, "back": 1}, [1]),
    ("Tester|10ml Travel Spray", {"tester": 1, "unknown": 1}, [1]),
    ("50ml|50ml|50ml Tester", {"tester": 1}, [0, 1]),
    ("100ml|Tester", {"tester": 1}, [0]),
    ("100ml|10ml Velvet", {"unknown": 1}, [0, 1]),
    ("100ml|Velvet", {}, [0, 1]),
    ("100ml|100ml Tester without cap", {"tester": 1, "back": 1}, [0]),
    (
        "50ml|75ml Velvet|75ml Refill|5ml Sample",
        {"refill": 1, "sample": 1, "alone": 1, "last": 1},
        [0],
    ),
]


def _ask(title, options, arabic="off", **modes):
    """The rules after one page, and the places of the options that they leave on it."""
    from scripts import cron_feed_walker as fw

    walk = types.SimpleNamespace(perf_mode=arabic)
    shop = rules.RowRules({**rules.ALL_OFF, **modes})
    variants = [{"title": text} for text in options.split("|")]
    kept, left = shop.options(
        title,
        variants,
        list(range(len(variants))),
        lambda text: fw._ml(fw._size_ml(walk, text)),
    )
    assert kept == [variants[n] for n in left]
    return shop, left


@pytest.mark.parametrize("mode", ["dry", "apply"])
@pytest.mark.parametrize("options, counts, stay", ONE_PAGE)
def test_w1c_the_counts_of_one_page(mode, options, counts, stay):
    shop, left = _ask(NAME + " 100ml", options, option=mode)
    assert {name[7:]: n for name, n in shop.counts.items() if n} == counts
    assert left == (stay if mode == "apply" else [*range(len(options.split("|")))])


#: a page's title, its options, the counts, which options stay, and the texts of a counting night
MORE_PAGES = [
    # a free sample behind the size is no sample, in an option and in a title
    (NAME, "50ml|100ml (Free Sample)", "", [0, 1], []),
    (NAME, "100ml|100ml Free Samples", "extra back", [0], ["extra 1"]),
    (NAME, "50ml|100ml Free Sample 2ml", "sample alone", [0], ["sample 1"]),
    (NAME, "50ml|100ml Free Sampler", "unknown", [0, 1], ["- 1"]),
    (NAME + " 100ml (Free Sample)", "Sample|Tester", "sample tester", [], []),
    (NAME + " 100ml", "Free Sample|Tester", "sample tester", [], ["sample 0"]),
    # on the page of a hair mist a perfume is another product
    ("Quenvara Hair Mist", "EDP / 50ml|50ml / + Bag", "blocked", [0, 1], ["- 0"]),
    ("Quenvara Hair Mist", "EDP 50ml|50ml Tester", "tester last", [], ["last 0"]),
    ("Quenvara Hair Mist EDP", "EDP 50ml|50ml Tester", "tester back", [0], []),
    ("Quenvara Parfum Hair Mist", "Parfum 50ml|50ml Tester", "tester back", [0], []),
    (
        "Quenvara Hair Mist 50ml",
        "Perfume|Body Lotion",
        "care last",
        [],
        ["last 0", "care 1"],
    ),
    ("Quenvara Hair Mist 50ml", "Fragrance|Tester", "tester last", [], ["last 0"]),
    (
        "Quenvara Body Lotion",
        "Body Spray 200ml|200ml Tester",
        "tester care",
        [],
        ["care 0"],
    ),
    (
        "\u0645\u0639\u0637\u0631 \u0634\u0639\u0631 \u0643\u0648\u064a\u0646\u0641\u0627\u0631\u0627 50 \u0645\u0644",
        "\u0639\u0637\u0631|\u0644\u0648\u0634\u0646",
        "care last",
        [],
        ["last 0", "care 1"],
    ),
    (
        "\u0645\u0639\u0637\u0631 \u0634\u0639\u0631 \u0643\u0648\u064a\u0646\u0641\u0627\u0631\u0627 50 \u0645\u0644",
        "\u0628\u062e\u0627\u062e|\u0644\u0648\u0634\u0646",
        "care back",
        [0],
        ["care 1", "new 0"],
    ),
    # ... and the title's own product in other words keeps the price that it has today
    ("Quenvara Hair Mist", "Hairmist 50ml|100ml", "unknown", [0, 1], ["- 0"]),
    (
        "Quenvara Hair Mist",
        "Hair Mist 50ml|Body Lotion 100ml",
        "unknown",
        [0, 1],
        ["- 1"],
    ),
    (
        "Quenvara Hair and Body Mist",
        "Body and Hair Mist 50ml|50ml Tester",
        "tester back",
        [0],
        [],
    ),
    # what the title offers besides is not the bottle, and a tester, a sample ... gets no new price
    (NAME + " 100ml (Tester Available)", "Tester|Gift Set", "set last", [], ["last 0"]),
    (
        NAME + " (Refill Available)",
        "100ml Tester|100ml Refill",
        "tester last",
        [],
        ["last 1"],
    ),
    (NAME + " 100ml + Free Pouch", "Pouch|Tester", "tester last", [], ["last 0"]),
    (NAME + " 100ml with Gift Bag", "Gift Bag|Tester", "tester last", [], ["last 0"]),
    (NAME + " 10ml Decant", "Full Bottle|Tester", "tester last", [], ["last 0"]),
    (NAME + " Refill 100ml", "Full Bottle|Tester", "tester last", [], ["last 0"]),
    # a free gift is an extra, a gift or a gift set is a second thing
    (NAME, "50ml|100ml + Free Gift", "", [0, 1], []),
    (NAME, "100ml|100ml with a Free Gift", "extra back", [0], ["extra 1"]),
    (NAME, "50ml|100ml + Gift", "set alone", [0], ["set 1"]),
    (NAME, "50ml|100ml + Free Gift Set", "set alone", [0], ["set 1"]),
    (NAME, "50ml|100ml + Free Gift Pack", "set alone", [0], ["set 1"]),
    (NAME, "50ml|100ml + Free Gifts", "set alone", [0], ["set 1"]),
    (NAME, "100ml|100ml + Gift Box", "blocked", [0, 1], ["- 1"]),
    (
        NAME,
        "50 \u0645\u0644|100 \u0645\u0644 + \u0634\u062d\u0646 \u0645\u062c\u0627\u0646\u064a",
        "",
        [0, 1],
        [],
    ),
    (
        NAME,
        "100 \u0645\u0644|100 \u0645\u0644 + \u0627\u0644\u0634\u062d\u0646",
        "extra back",
        [0],
        ["extra 1"],
    ),
    (
        NAME,
        "50 \u0645\u0644|100 \u0645\u0644 \u0645\u0639 \u0647\u062f\u064a\u0629 \u0645\u062c\u0627\u0646\u064a\u0629",
        "",
        [0, 1],
        [],
    ),
    (
        NAME,
        "100 \u0645\u0644|100 \u0645\u0644 + \u0647\u062f\u064a\u0647 \u0645\u062c\u0627\u0646\u064a\u0629",
        "extra back",
        [0],
        ["extra 1"],
    ),
    (
        NAME,
        "50 \u0645\u0644|100 \u0645\u0644 + \u0647\u062f\u064a\u0629",
        "set alone",
        [0],
        ["set 1"],
    ),
    (
        NAME,
        "100 \u0645\u0644|100 \u0645\u0644 + \u0639\u0644\u0628\u0629 \u0647\u062f\u064a\u0629",
        "blocked",
        [0, 1],
        ["- 1"],
    ),
    (NAME + " Sample", "10ml Sample|10ml Tester", "tester last", [], ["last 0"]),
    ("Quenvara Hair Mist 50ml", "Parfum|Tester", "tester last", [], ["last 0"]),
    (
        "Quenvara 212 Eau de Parfum 100ml",
        "Quenvara 21|Tester",
        "tester last",
        [],
        ["last 0"],
    ),
    # on the page of a hair mist a perfume that stays is told
    ("Quenvara Hair Mist", "50ml|Perfume 100ml", "unknown", [0, 1], ["- 1"]),
    # the bottle and a second size: the price is that of both
    (NAME, "Perfume and 10ml|10ml Sample", "sample last", [], ["last 0"]),
    (NAME, "Full Bottle & 10ml|10ml Tester", "tester last", [], ["last 0"]),
    (NAME, "Perfume + 10ml|10ml Tester", "tester set", [], ["set 0"]),
    (NAME, "Perfume with 10ml|10ml Tester", "tester last", [], ["last 0"]),
    (
        NAME,
        "\u0639\u0637\u0631 \u0648 10 \u0645\u0644|10ml Tester",
        "tester last",
        [],
        ["last 0"],
    ),
    (
        NAME,
        "\u0632\u062c\u0627\u062c\u0629 \u0643\u0627\u0645\u0644\u0629 \u064810 \u0645\u0644|10ml Tester",
        "tester last",
        [],
        ["last 0"],
    ),
    # ... and one bottle, said with its size
    (NAME, "Perfume 10ml|10ml Sample", "sample back", [0], ["new 0"]),
    (NAME, "Bottle / 10ml|10ml Tester", "tester back", [0], ["new 0"]),
    # the look-arounds of the lists
    (NAME + " 100ml", "One Piece|Tester", "tester back", [0], ["new 0"]),
    (NAME + " 100ml", "Single Pc|Tester", "tester back", [0], ["new 0"]),
    (NAME + " 100ml", "1 Bottle|Tester", "tester back", [0], ["new 0"]),
    (NAME + " 100ml", "One & One|Tester", "tester last", [], ["last 0"]),
    (
        NAME + " 100ml",
        "\u0628\u062e\u0627\u062e \u0644\u0644\u0632\u062c\u0627\u062c\u0629|Tester",
        "tester last",
        [],
        ["last 0"],
    ),
    (
        NAME + " 100ml",
        "\u0628\u062e\u0627\u062e \u0644\u0644\u0639\u0628\u0648\u0629|Tester",
        "tester last",
        [],
        ["last 0"],
    ),
    (
        NAME + " 100ml",
        "\u0639\u0637\u0631 \u0648\u0632\u062c\u0627\u062c\u0629|Tester",
        "tester last",
        [],
        ["last 0"],
    ),
    (
        "Quenvara Vapour Eau de Parfum 100ml",
        "Vapour Spray|Tester",
        "tester back",
        [0],
        ["new 0"],
    ),
    (
        "Quenvara Max 1 Eau de Parfum 100ml",
        "Quenvara Max 1|Tester",
        "tester back",
        [0],
        ["new 0"],
    ),
    (
        "Quenvara 1 Eau de Parfum 100ml",
        "Quenvara 11 Bottle|Tester",
        "tester last",
        [],
        ["last 0"],
    ),
    (NAME, "50ml|100ml Free Sample (2ml)", "sample alone", [0], ["sample 1"]),
    (
        NAME + " 100 \u0645\u0644",
        "\u0637\u0642\u0645|\u0645\u0639 \u0627\u0644\u0639\u0644\u0628\u0629",
        "set last",
        [],
        ["last 1"],
    ),
    # a sample as large as a bottle is told when it has a price today
    (NAME, "50ml|30ml Sample", "sample alone", [0], ["sample 1"]),
    (NAME, "50ml|29ml Sample", "sample alone", [0], []),
    (NAME, "50ml|30ml|30ml Sample", "sample back", [0, 1], []),
    (NAME, "50ml|100ml Tester", "tester alone", [0], []),
    # a new price is told when the text says more than a size, a strength, people and the title
    (NAME, "100ml Tester|100ml Sealed", "tester back", [1], ["new 1"]),
    (NAME, "100ml Tester|EDP for Men 100ml", "tester back", [1], ["new 1"]),
    (NAME, "100ml Tester|Amber Men EDP 100ml", "tester back", [1], []),
    (NAME + " 50ml", "100ml Tester|100 ml.", "tester back", [1], []),
    # another strength without a size, beside the plain bottle with one
    (NAME, "100ml Tester|100ml|Eau de Toilette", "tester last back", [1], ["last 2"]),
    # beside the plain bottle of its size an option with an extra goes
    (NAME, "100ml|100ml with Free Sample", "extra back", [0], ["extra 1"]),
    (NAME, "100ml + Gift Bag|100ml|50ml", "extra back", [1, 2], ["extra 0"]),
    (NAME, "100ml|100ml (+2 BD)", "extra back", [0], ["extra 1"]),
    (NAME, "100ml|100ml Velvet + Bag", "blocked", [0, 1], ["- 1"]),
    (NAME, "100ml|EDP 100ml + Bag", "extra back", [0], ["extra 1"]),
    (
        NAME,
        "100ml without Gift Bag|100ml with Gift Bag",
        "extra back",
        [0],
        ["extra 1", "new 0"],
    ),
    (
        NAME + " 100ml",
        "Sealed|Sealed + Sample",
        "extra back",
        [0],
        ["extra 1", "new 0"],
    ),
    (NAME, "100ml|50ml with Sample", "", [0, 1], []),
    (
        NAME,
        "50ml|100ml with Sample|100ml + Bag|100ml +2 BD",
        "",
        [0, 1, 2, 3],
        [],
    ),
    (
        NAME,
        "100ml Velvet + Bag|100ml + Bag|100ml + Sample",
        "blocked",
        [0, 1, 2],
        ["- 0"],
    ),
    # ... but only beside one of the same strength and for the same people
    ("Quenvara Amber", "EDT 100ml|EDP 100ml (+9 BD)", "", [0, 1], []),
    ("Quenvara Amber", "Men 100ml|Women 100ml + Bag", "", [0, 1], []),
    # ... where one of the two names none, it is the same bottle
    ("Quenvara Amber", "EDT 100ml|100ml + Bag", "extra back", [0], ["extra 1"]),
    (
        "Quenvara Amber",
        "EDP 100ml|100ml with Free Sample",
        "extra back",
        [0],
        ["extra 1"],
    ),
    ("Quenvara Amber", "100ml|EDP 100ml + Bag", "extra back", [0], ["extra 1"]),
    (
        "Quenvara Amber for Men",
        "EDP 100ml|Men 100ml + Bag",
        "extra back",
        [0],
        ["extra 1"],
    ),
    (
        "Quenvara Amber Parfum",
        "Parfum 100ml|100ml + Bag",
        "extra back",
        [0],
        ["extra 1"],
    ),
    (NAME, "100ml|EDT 100ml + Bag", "blocked", [0, 1], ["- 1"]),
    ("Quenvara Amber EDP or EDT", "EDP 100ml|EDT 100ml + Gift Bag", "", [0, 1], []),
    # ... and only beside the same text without the extra
    (NAME, "100ml Velvet|100ml Velvet + Bag", "", [0, 1], []),
    (NAME, "100ml|100ml Tester|100ml Tester + Bag", "tester tester back", [0], []),
    (
        NAME,
        "50ml|100ml / 10ml|100ml / 10ml + Bag",
        "set sizes",
        [0],
        ["sizes 1", "set 2"],
    ),
    (
        NAME,
        "100 ml Sealed|Sealed / 100ml / + Bag",
        "extra back",
        [0],
        ["extra 1", "new 0"],
    ),
    (NAME, "100ml|Sealed 100ml + Bag", "", [0, 1], []),
    (
        "Quenvara Amber Eau de Toilette",
        "Perfume 100ml|EDT 100ml + Gift Bag",
        "",
        [0, 1],
        [],
    ),
    (NAME + " Intense", "Original 100ml|Intense 100ml + Bag", "", [0, 1], []),
    (NAME + ", Tester Available", "100ml Tester|100ml + Bag", "", [0, 1], []),
    (NAME, "100ml (+9 BD)|100ml + Free Delivery", "", [0, 1], []),
    ("Quenvara Amber", "Men 100ml|Men & Women 100ml + Bag", "blocked", [0, 1], ["- 1"]),
    # a care word in the title speaks for that word only
    (
        "Quenvara Hair Mist",
        "Hair Mist 50ml|Body Lotion 50ml Tester",
        "tester back",
        [0],
        [],
    ),
    (
        "Quenvara Hair Parfum",
        "Hair Parfum 50ml|Hair Mist 50ml",
        "care back",
        [0],
        ["care 1"],
    ),
    ("Quenvara Hair Mist", "Hair Mist 50ml|Hair Mist 30ml", "", [0, 1], []),
    (
        "Quenvara Perfume for Hair 100ml",
        "Sealed|Body Mist 250ml",
        "unknown",
        [0, 1],
        ["- 1"],
    ),
    # ... but only beside one that is not another thing itself
    ("Quenvara Body Mist 250ml", "Sample|Shower Gel", "sample care", [], ["care 1"]),
    (
        "Quenvara Body Spray",
        "Body Mist 200ml|Body Mist 100ml",
        "unknown unknown",
        [0, 1],
        ["- 0", "- 1"],
    ),
    # beside a dozen a carton is the carton of the dozen
    (NAME + " 100ml", "Dozen|In Carton", "set last", [], ["set 0", "last 1"]),
    (
        NAME + " 100ml",
        "Dozen|\u0645\u0639 \u0643\u0631\u062a\u0648\u0646",
        "set last",
        [],
        ["set 0", "last 1"],
    ),
    (
        NAME + " 100ml",
        "Dozen|\u0645\u0639 \u0628\u0648\u0643\u0633",
        "set last",
        [],
        ["set 0", "last 1"],
    ),
    (NAME + " 100ml", "Tester|In Carton", "tester back", [1], ["new 1"]),
    # an x without a number, and the 1 alone, are no bottle
    (NAME + " 100ml", "Tester|X", "tester last", [], ["last 1"]),
    (NAME + " 100ml", "Tester|1", "tester last", [], ["last 1"]),
    (NAME + " 100ml", "Tester|1/1", "tester last", [], ["last 1"]),
    # ... and any other kind for that kind, but the last one has to say what the title says
    (NAME + " 100ml no Box", "Tester|No Box", "tester last", [], ["last 1"]),
    (NAME + " 100ml no Box", "Tester|Damaged", "tester last", [], ["last 1"]),
    # a number of the title, with a word of it or a size; 24 of a box are no perfume called 24
    ("Quenvara 212 Men", "212 Men 100ml|Tester 100ml", "tester back", [0], []),
    ("Quenvara 212", "212 100ml|Tester 100ml", "tester back", [0], []),
    ("Quenvara 212 Men 100ml", "Tester|212 Men", "tester back", [1], ["new 1"]),
    ("Quenvara 24 100ml", "Sample|24 Spray", "sample last", [], ["last 1"]),
    ("Quenvara 24", "Sample 100ml|24 Box 100ml", "sample last", [], ["last 1"]),
    ("Quenvara No 5 100ml", "Tester|5", "tester last", [], ["last 1"]),
    (NAME, "100ml Tester|1 x 100ml", "tester back", [1], []),
    (NAME, "100ml Tester|100ml x 1", "tester back", [1], []),
    (NAME, "100ml Tester|1x 100ml", "tester back", [1], []),
    (NAME, "100ml White Box|100ml + Bag", "blocked", [0, 1], ["- 0"]),
    (NAME, "100ml|100ml Tester with Sample", "tester back", [0], []),
    (NAME, "100ml|100ml with Box", "", [0, 1], []),
    (NAME, "100ml|100ml Not a Set", "blocked", [0, 1], ["- 1"]),
    (NAME, "100ml Tester|100ml with Sample", "tester back", [1], ["new 1"]),
    (NAME, "EDT 100ml|100ml with Sample", "blocked", [0, 1], ["- 0"]),
    # no new price for one with a word that no list knows, or with a gift box
    (NAME, "100ml Tester|100ml Velvet", "tester last", [], ["last 1"]),
    (NAME, "100ml Tester|100ml Velvet|100ml Rare", "tester", [1, 2], []),
    (
        NAME,
        "100ml Tester|EDT 100ml|100ml Velvet",
        "tester last last",
        [],
        ["last 1", "last 2"],
    ),
    (NAME, "100ml Tester|100ml + Gift Box", "tester last", [], ["last 1"]),
    (NAME, "100ml Tester|100ml + Gift Bag (+2 BD)", "tester back", [1], ["new 1"]),
    (NAME, "100ml|Tester EDT 100ml", "tester back", [0], []),
    # one of another strength, or for other people, is not the title's bottle
    (NAME, "100ml Tester|EDT 100ml", "tester last", [], ["last 1"]),
    (NAME, "100ml Tester|EDT 100ml|EDP 100ml", "tester last back", [2], ["last 1"]),
    (
        NAME,
        "100ml Tester|100ml \u0627\u0648 \u062f\u0648 \u062a\u0648\u0627\u0644\u064a\u062a",
        "tester last",
        [],
        ["last 1"],
    ),
    (NAME + " 100ml", "100ml Tester|EDT", "tester alone last", [], ["last 1"]),
    (NAME, "50ml Tester|75ml EDT", "tester alone unknown", [1], ["- 1"]),
    (NAME, "EDT 100ml|100ml", "blocked", [0, 1], ["- 0"]),
    ("Quenvara Amber", "100ml Tester|EDT 100ml", "tester back", [1], []),
    (
        "Quenvara Amber for Men",
        "100ml Tester|Women 100ml",
        "tester last",
        [],
        ["last 1"],
    ),
    (
        "Quenvara Amber for Her",
        "100ml Tester|Homme 100ml",
        "tester last",
        [],
        ["last 1"],
    ),
    ("Quenvara Amber for Men", "Men Tester 50ml|Men 50ml", "tester back", [1], []),
    ("Quenvara Amber", "100ml Tester|Women 100ml", "tester back", [1], []),
    ("Quenvara for Men and Women", "100ml Tester|Women 100ml", "tester back", [1], []),
    ("Quenvara Amber W/Oud", "100ml Tester|Men 100ml", "tester back", [1], []),
    ("Quenvara Amber W Oud", "100ml Tester|Men 100ml", "tester back", [1], []),
    ("Quenvara Amber M/W", "100ml Tester|Men 100ml", "tester back", [1], []),
    ("Quenvara Amber W/M", "100ml Tester|Women 100ml", "tester back", [1], []),
    ("M.Quenvara Amber", "100ml Tester|Women 100ml", "tester back", [1], []),
    ("M & Quenvara Amber", "100ml Tester|Women 100ml", "tester back", [1], []),
    # a size under 20 in the title is the sample's; beside a set a box is the box of a dozen
    (NAME + " 10ml", "10ml Decant|Full Bottle", "sample alone last", [], ["last 1"]),
    (NAME + " 19ml", "Decant|Full Bottle", "sample last", [], ["last 1"]),
    (NAME + " 20ml", "Decant|Full Bottle", "sample back", [1], ["new 1"]),
    (NAME + " 10ml", "Tester|Full Bottle", "tester back", [1], ["new 1"]),
    (NAME + " 10ml", "Refill|Full Bottle", "refill last", [], ["last 1"]),
    (NAME + " 90ml", "90ml Refill|Bottle", "refill alone back", [1], ["new 1"]),
    (NAME + " 100ml", "Dozen|Sealed Bottle", "set back", [1], ["set 0", "new 1"]),
    (NAME + " 100ml", "Dozen|Sealed Box", "set last", [], ["set 0", "last 1"]),
    (NAME + " 100ml", "Box of 12|Original Carton", "set last", [], ["last 1"]),
    (
        ARABIC + " 100ml",
        "\u062f\u0631\u0632\u0646|\u0643\u0631\u062a\u0648\u0646",
        "set last",
        [],
        ["set 0", "last 1"],
    ),
    (
        ARABIC + " 100ml",
        "\u062f\u0631\u0632\u0646|\u0639\u0644\u0628\u0629",
        "set last",
        [],
        ["set 0", "last 1"],
    ),
    (
        ARABIC + " 100ml",
        "\u062f\u0631\u0632\u0646|\u0628\u0648\u0643\u0633",
        "set last",
        [],
        ["set 0", "last 1"],
    ),
    (NAME + " 100ml", "10ml Decant|Full Bottle", "sample alone back", [1], ["new 1"]),
    (NAME + " 100ml", "100ml Tester|Full Bottle", "tester alone back", [1], ["new 1"]),
    (NAME, "Decant|Full Bottle", "sample back", [1], ["new 1"]),
    (NAME, "Full Bottle", "", [0], []),
    (NAME, "100ml|Full Bottle|100ml Tester", "tester back", [0, 1], []),
    # an odd one beside a plain one of its size takes the price of both
    (NAME, "100ml|100ml White Box|50ml", "blocked", [0, 1, 2], ["- 1"]),
    (NAME + " 100ml", "Sealed|White Box", "blocked", [0, 1], ["- 1"]),
    (NAME, "Rose 100ml|Oud 100ml", "", [0, 1], []),
    (NAME, "100ml (2)|50ml", "unknown", [0, 1], ["- 0"]),
    (NAME + " 2", "100ml (2)|50ml", "", [0, 1], []),
    # two sizes, whatever the title says
    ("Quenvara Rose + Oud", "100ml|50ml + 10ml", "sizes alone", [0], ["sizes 1"]),
    # of those that go for what they say only the doubtful ones are told
    (NAME, "50ml|100ml Gift Pack", "set alone", [0], []),
    (NAME, "100ml|Amber 100ml Tester (2)", "tester back", [0], []),
    (NAME, "100ml|Velvet 100ml Tester", "tester back", [0], ["tester 1"]),
]


@pytest.mark.parametrize("title, options, counts, stay, texts", MORE_PAGES)
def test_w1h_what_else_goes_and_what_is_told(title, options, counts, stay, texts):
    for mode in ("dry", "apply"):
        shop, left = _ask(title, options, "apply", option=mode)
        assert {name[7:]: n for name, n in shop.counts.items() if n} == dict(
            collections.Counter(counts.split())
        )
        told = [(kind, options.split("|").index(text)) for kind, text in shop.odd]
        if mode == "dry":
            assert ["%s %d" % pair for pair in told] == texts
    assert left == stay and told == []


def test_w1i_which_extras_go_beside_the_plain_bottle():
    goes = "+ Sample|with Samples|+ Bag|+ Free Pouch|+ Gift Wrapping|+ Free Shipping|+ Delivery"
    goes += "|(+2 BD)|+ 3 AED|\u0645\u0639 \u0639\u064a\u0646\u0629|+ \u0643\u064a\u0633|+ \u062a\u063a\u0644\u064a\u0641|+ \u062a\u0648\u0635\u064a\u0644|+ 2 \u062f\u064a\u0646\u0627\u0631"
    stays = "with Box|+ Carton|with Cap|\u0645\u0639 \u0639\u0644\u0628\u0629|+ \u063a\u0637\u0627\u0621"
    for extras, left in ((goes, [0]), (stays, [0, 1])):
        for extra in extras.split("|"):
            options = "100ml|100ml " + extra
            assert _ask(NAME, options, "apply", option="apply")[1] == left, extra


@pytest.mark.parametrize(
    "arabic", ["off", "apply"]
)  # at apply the reader reads the Arabic unit too
@pytest.mark.parametrize(
    "size, title, options, stay",
    [
        ("off", NAME + " 100ml", "Tester|50 mls", []),
        ("dry", NAME + " 100ml", "Tester|50 mls", []),
        (
            "apply",
            NAME + " 100ml",
            "Tester|50 mls",
            [1],
        ),  # the size rule reads the 50 itself
        ("apply", NAME + " 100ml", "Tester|Travel Spray", []),
        ("off", "Quenvara Rose + Oud Eau de Parfum 100ml", "Gift Set|Tester", []),
        ("off", NAME + " 100ml Tester", "Sample|Tester", []),
        # the title has to be one bottle itself, or to name no size
        ("off", NAME + " 100ml + 10ml", "Tester|Full Bottle", []),
        ("off", NAME + " 10ml / 100ml", "Tester|Full Bottle", []),
        ("off", NAME, "Tester|Full Bottle", [1]),
        ("off", NAME, "Tester|50 mls", []),
        ("apply", NAME, "Tester|50 mls", [1]),
        ("off", NAME, "Gift Set|Travel Spray", []),
        # one that names its own size is not the title's
        ("off", NAME + " 100ml", "Tester|75ml (+2 BD)", [1]),
        # the reader reads one size of a set; it reads 89 and 9 from the next two titles
        ("off", NAME + " 100ml + 10ml", "Tester|10 mls", [1]),
        ("off", NAME + " 100ml + 10ml", "Tester|100 mls", []),
        ("apply", NAME + " 100ml + 10ml", "Tester|100 mls", [1]),
        ("off", NAME + " 90ml / 3 oz", "Tester|Full Bottle", [1]),
        ("off", NAME + " 100ml / 0.33 oz", "Tester|Full Bottle", []),
        ("off", "Quenvara No.5.100ml", "Tester|Full Bottle", []),
        ("off", NAME + " 100ml / 3.4 oz", "Tester|Full Bottle", [1]),
        # it reads none from an Arabic title while its own switch for that is off
        (
            "off",
            ARABIC + " 100 \u0645\u0644",
            "\u062a\u0633\u062a\u0631|\u062c\u062f\u064a\u062f",
            [1],
        ),
        (
            "off",
            ARABIC + " 100 \u0645\u0644",
            "\u062a\u0633\u062a\u0631|100 \u0645\u0644",
            [1],
        ),
        (
            "off",
            ARABIC + " 100 \u0645\u0644 + 10 \u0645\u0644",
            "\u062a\u0633\u062a\u0631|\u062c\u062f\u064a\u062f",
            [],
        ),
        (
            "off",
            ARABIC + " 100 \u0645\u0644",
            "\u062a\u0633\u062a\u0631|\u0627\u0648 \u062f\u0648 \u062a\u0648\u0627\u0644\u064a\u062a",
            [1],
        ),
        (
            "off",
            ARABIC
            + " \u0627\u0648 \u062f\u0648 \u0628\u0627\u0631\u0641\u064a\u0648\u0645 100 \u0645\u0644",
            "\u062a\u0633\u062a\u0631|\u0627\u0648 \u062f\u0648 \u0628\u0627\u0631\u0641\u064a\u0648\u0645",
            [1],
        ),
        (
            "off",
            ARABIC + " \u0644\u0644\u0631\u062c\u0627\u0644 100 \u0645\u0644",
            "\u062a\u0633\u062a\u0631|\u0646\u0633\u0627\u0626\u064a",
            [],
        ),
        # its strength is the title's, in whatever words, and so is for whom it is
        ("off", NAME + " 100ml", "Tester|Eau de Parfum", [1]),
        ("off", NAME + " 100ml", "Tester|EDP Spray", [1]),
        ("off", NAME + " 100ml", "Tester|Eau de Toilette", []),
        ("off", NAME + " 100ml", "Tester|Parfum", []),
        ("off", NAME + " 100ml", "Tester|Cologne", []),
        ("off", NAME + " 100ml", "Tester|EDP for Women", [1]),
        ("off", NAME + " 100ml", "Tester|Eau De Perfume", [1]),
        ("off", "Quenvara Amber Eau De Perfume 100ml", "Tester|EDP", [1]),
        ("off", "Quenvara Amber Eau De Perfume 100ml", "Tester|Eau De Toilette", []),
        ("off", "Quenvara Amber EDT 100ml", "Tester|Toilette", [1]),
        ("off", "Quenvara Amber EDC 100ml", "Tester|Cologne", [1]),
        (
            "off",
            "Quenvara Amber EDT 100ml",
            "\u062a\u0633\u062a\u0631|\u0627\u0648 \u062f\u0648 \u062a\u0648\u0627\u0644\u064a\u062a",
            [1],
        ),
        (
            "off",
            "Quenvara Amber EDC 100ml",
            "\u062a\u0633\u062a\u0631|\u0643\u0648\u0644\u0648\u0646\u064a\u0627",
            [1],
        ),
        (
            "off",
            NAME + " 100ml",
            "\u062a\u0633\u062a\u0631|\u0627\u0648 \u062f\u064a \u0628\u0627\u0631\u0641\u0627\u0646",
            [1],
        ),
        (
            "off",
            NAME + " 100ml",
            "\u062a\u0633\u062a\u0631|\u0627\u0648 \u062f\u0648 \u062a\u0648\u0627\u0644\u064a\u062a",
            [],
        ),
        ("off", "Quenvara Amber for Men 100ml", "Tester|Women", []),
        ("off", "Quenvara Amber for Men 100ml", "Tester|Femme", []),
        ("off", "Quenvara Amber for Men 100ml", "Tester|Men", [1]),
        ("off", "Quenvara Amber pour Homme 100ml", "Tester|M", [1]),
        # Parfum and Cologne in a title are mostly any perfume; Intense is a word like others
        ("off", "Parfum Quenvara Amber 100ml", "Tester|Eau de Parfum", [1]),
        ("off", "Quenvara Amber Cologne for Men 100ml", "Tester|EDT", [1]),
        ("off", "Quenvara Amber EDP Intense 100ml", "Tester|Eau de Parfum", [1]),
        ("off", "Quenvara Amber EDP Intense 100ml", "Tester|Intense EDP", [1]),
        ("off", "Quenvara Amber Extrait 100ml", "Tester|Parfum", [1]),
        ("off", "Quenvara Amber Extrait 100ml", "Tester|EDP", []),
        ("off", "Quenvara Amber EDP/EDT 100ml", "Tester|EDT", [1]),
        # ... but two of them in an option are more than one of the title's
        ("off", "Quenvara Amber EDT 100ml", "Tester|EDP/EDT", []),
        ("off", "Quenvara Amber for Men 100ml", "Tester|Him & Her", []),
        ("off", "Quenvara Amber for Men and Women 100ml", "Tester|Men", [1]),
        # a title that names none of them says nothing against it, but a half name is odd
        ("off", "Quenvara Amber 100ml", "Tester|Eau de Parfum", [1]),
        ("off", "Quenvara Amber 100ml", "Eau de Parfum|Hair Mist|Body Lotion", [0]),
        ("off", "Quenvara Amber 100ml", "Tester|Women", [1]),
        ("off", "Quenvara Amber 100ml", "Tester|Eau", []),
        ("off", NAME + " 100ml", "Tester|Boxed", [1]),
        ("off", NAME + " 100ml", "Tester|Gift Bottle", []),
        ("off", NAME + " 100ml", "Tester|New in Box", [1]),
        ("off", NAME + " 100ml", "Tester|Sealed Box", [1]),
        ("off", NAME + " 100ml", "Tester|With the Original Box", [1]),
        ("off", NAME + " 100ml", "Without Carton|With Carton", [1]),
        # a bag or the delivery in the title is no second bottle
        ("off", NAME + " 100ml + Free Delivery", "Tester|Sealed", [1]),
        ("off", NAME + " 100ml + Gift Box", "Tester|Sealed", [1]),
        ("off", NAME + " 15ml (1/2 oz)", "Tester|Full Bottle", [1]),
        # a page with one option stays as it is, and so does a set that the title names
        ("off", NAME, "Black", [0]),
        ("off", NAME + " Gift Set", "100ml Gift Set|Tester", [0]),
        # an option with two sizes goes, whatever the title says
        ("off", NAME + " 50ml / 100ml", "100ml|50ml / 100ml", [0]),
    ],
)
def test_w1g_the_last_option_of_a_page(arabic, size, title, options, stay):
    assert _ask(title, options, arabic, option="apply", size=size)[1] == stay


#: beside a tester: what is still the page's bottle, and what gets no price that it has not today
HIS = (
    "Full Bottle|Full Size|Natural Spray|Vaporisateur|Vapo|Vapo de Perfume|Vapo du Perfume|La Bottle|Le Spray"
    "|Perfume|Fragrance|Default Title|New, Sealed|New & Sealed|New and Sealed|Authentic|Genuine|Brand New"
    "|1 x Bottle|1x Bottle|The Bottle|Original Brand Perfume|BNIB|Retail|Regular Size|Standard|Refillable|Non-Refillable|One Size|Single|1 Piece|1 Pc|Unit"
    "|Boxed|Original Box|Retail Box|With Box|With the Box and Cap|w box|W/ Cap|In its Carton|In an Original Box"
    "|With a New Cap|In Retail Packaging|In the Sealed Carton|With Full Box|Original Packaging|Retail Packaging"
    "|Bottle & Cap|Bottle + Cap|1 Perfume|1 Unit|1pc|Bottle x 1|Bottle x1|Original + Free Delivery|100 mls"
    "|Non-Tester|Not a Tester|No Testers|Without Tester|Without Gift Wrapping|No Free Samples|Without a Bag"
    "|No Pouch|With Gift Bag|Without Samples - Sealed"
    "|\u0639\u0637\u0631|\u0628\u062e\u0627\u062e|\u062d\u062c\u0645 \u0643\u0627\u0645\u0644|\u062c\u062f\u064a\u062f|\u062c\u062f\u064a\u062f\u0629|\u062c\u062f\u064a\u062f \u0648\u0645\u062e\u062a\u0648\u0645|\u062c\u062f\u064a\u062f \u0648 \u0645\u062e\u062a\u0648\u0645|\u0623\u0635\u0644\u064a|\u0623\u0635\u0644\u064a\u0629|\u0645\u062e\u062a\u0648\u0645|\u0645\u062e\u062a\u0648\u0645\u0629|\u0645\u063a\u0644\u0641|\u0645\u063a\u0644\u0641\u0629|\u0643\u0627\u0645\u0644|\u0632\u062c\u0627\u062c\u0629 \u0643\u0627\u0645\u0644\u0629|\u0639\u0628\u0648\u0629"
    "|\u062d\u0628\u0629 \u0648\u0627\u062d\u062f|\u062d\u0628\u0629 \u0648\u0627\u062d\u062f\u0629|1 \u062d\u0628\u0629|1 \u0632\u062c\u0627\u062c\u0629|1 \u0639\u0628\u0648\u0629|1 \u0639\u0637\u0631|\u0645\u0639 \u0639\u0644\u0628\u0629 \u0648 \u063a\u0637\u0627\u0621|\u0628\u0627\u0644\u0643\u0631\u062a\u0648\u0646|\u0628\u0639\u0644\u0628\u0629|\u0645\u0639 \u0643\u0631\u062a\u0648\u0646\u0629|\u0645\u0639 \u0628\u0648\u0643\u0633|\u0645\u0639 \u0627\u0644\u063a\u0637\u0627\u0621|\u062c\u062f\u064a\u062f + \u063a\u0637\u0627\u0621"
    "|100 \u0645\u0644\u0644\u064a|100 \u0645\u0644\u0644|\u063a\u064a\u0631 \u062a\u0633\u062a\u0631|\u0628\u062f\u0648\u0646 \u0639\u064a\u0646\u0629|\u0628\u062f\u0648\u0646 \u0643\u064a\u0633 \u0647\u062f\u064a\u0629|\u0628\u062f\u0648\u0646 \u062a\u063a\u0644\u064a\u0641|\u062c\u062f\u064a\u062f \u0645\u0639 \u0643\u064a\u0633 \u0647\u062f\u064a\u0629"
    "|\u062c\u062f\u064a\u062f + \u062a\u063a\u0644\u064a\u0641 \u0647\u062f\u0627\u064a\u0627|\u062c\u062f\u064a\u062f \u0645\u0639 \u062a\u0648\u0635\u064a\u0644 \u0645\u062c\u0627\u0646\u064a|\u062c\u062f\u064a\u062f \u0645\u0639 \u0639\u064a\u0646\u0629 \u0645\u062c\u0627\u0646\u064a\u0629"
)
NOT_HIS = (
    "EDP Intense|M/W|W Oud|With Gift Box|Gift|Limited Edition|Velvet|Normal|2|Old|50|\u0646\u0627\u062f\u0631|\u0647\u062f\u064a\u0629|\u0639\u0627\u062f\u064a"
    # a part of it alone
    "|Bottle Only|Only Perfume|Box Only|Box (Only)|Cap|Original Cap|Packaging|Perfume Box|Bottle Box"
    "|Box for Bottle|\u0632\u062c\u0627\u062c\u0629 \u0641\u0642\u0637|\u063a\u0637\u0627\u0621|\u063a\u0637\u0627\u0621 \u0623\u0635\u0644\u064a|\u0639\u0644\u0628\u0629 \u0627\u0644\u0639\u0637\u0631|\u0639\u0644\u0628\u0629 \u0632\u062c\u0627\u062c\u0629"
    # without its box
    "|Without Bag & Box|Without Bag and Box|Without Bag or Box|Without Bag, Box|Without Bag/Box"
    "|Without Bag + Box|\u0628\u062f\u0648\u0646 \u0643\u064a\u0633 \u0648\u0639\u0644\u0628\u0629|\u0628\u062f\u0648\u0646 \u0643\u064a\u0633 \u0648 \u0639\u0644\u0628\u0629|\u0628\u062f\u0648\u0646 \u0639\u064a\u0646\u0629/\u0639\u0644\u0628\u0629|\u0628\u062f\u0648\u0646 \u0643\u064a\u0633 & \u0639\u0644\u0628\u0629|\u0628\u062f\u0648\u0646 \u0643\u064a\u0633 \u060c \u0639\u0644\u0628\u0629"
    # a box of many, two of it, or something with it
    "|Carton|Full Carton|Original Carton|1 Box|One Box|Single Box|Bottles|Perfumes|Sizes|1 & 1|1 and 1"
    "|One and One|Eau de Parfum & Parfum|Perfume & Perfume|Bottle & the Bottle|Perfume with Spray|Perfume & Spray"
    "|Perfume and Natural Spray|Bottle & Refillable Spray|\u0643\u0631\u062a\u0648\u0646|\u0643\u0631\u062a\u0648\u0646\u0629 \u0643\u0627\u0645\u0644\u0629|\u0628\u0648\u0643\u0633|1 \u0639\u0644\u0628\u0629|\u062d\u0628\u0629 \u0648\u062d\u0628\u0629|\u0639\u0628\u0648\u0629 \u0648 \u0639\u0628\u0648\u0629"
    "|\u0632\u062c\u0627\u062c\u0629 \u0648\u0627\u0644\u0632\u062c\u0627\u062c\u0629|\u0628\u062e\u0627\u062e \u0648\u0628\u062e\u0627\u062e|\u0648\u0627\u062d\u062f \u0648\u0648\u0627\u062d\u062f|\u0639\u0637\u0631 \u0648\u0639\u0637\u0631|\u0639\u0637\u0631 \u0648\u0628\u0627\u0631\u0641\u064a\u0648\u0645|\u0639\u0637\u0631 \u0648\u0628\u0631\u0641\u0627\u0646|\u0639\u0637\u0631 \u0645\u0639 \u0628\u062e\u0627\u062e"
    # another size
    "|1 L|1L Bottle|L|D|One oz|One fl oz|One ml|Single oz Spray|\u0648\u0627\u062d\u062f \u0645\u0644"
    # a box, or a thing for another one
    "|Box|Full Box|New Box|Box & Cap|Box with Cap|Original Box & Cap|Retail Box and Cap|Sealed Box with Cap"
    "|Original Packaging + Cap|Sealed Packaging|New Packaging|Fragrance Box|Spray Box|Perfume-Box|1 x Box|Box x 1|1 Full Box"
    "|Spray for Bottle|Spray for the Perfume|Bottle for Perfume|Vapo pour Spray"
    "|\u0639\u0644\u0628\u0629|\u0639\u0644\u0628\u0629 \u0648\u0627\u062d\u062f\u0629|\u0639\u0644\u0628\u0629 \u0648\u063a\u0637\u0627\u0621|\u0639\u0644\u0628\u0629 \u0644\u0644\u0639\u0637\u0631|\u0628\u062e\u0627\u062e \u0644\u0644\u0639\u0637\u0631|\u063a\u0637\u0627\u0621 \u0644\u0644\u0632\u062c\u0627\u062c\u0629|\u0628\u062e\u0627\u062e \u0644\u0644\u0639\u0628\u0648\u0629|\u0632\u062c\u0627\u062c\u0629 \u0644\u0644\u0639\u0637\u0631"
    # signs, and a number that names one of several
    "|\U0001f381|Perfume \U0001f381|\u274c Bottle|Bottle \u2b50|Size 1|Bottle 1|1 Spray|1/1|11 Bottle|1 \u0628\u062e\u0627\u062e"
)
#: the spellings of a strength, and of whom a perfume is for
SPELLED = {
    "EDP": "EDP|E.D.P.|Eau de Parfum|Eau du Parfum|Eau-de-Parfum|Eau Parfum|Eau De Perfume|Eau de Parfums"
    "|Eau de Parfume|\u0623\u0648 \u062f\u0648 \u0628\u0627\u0631\u0641\u064a\u0648\u0645|\u0627\u0648 \u062f\u064a \u0628\u0627\u0631\u0641\u0627\u0646|\u0627\u0648 \u062f\u0649 \u0628\u0631\u0641\u064a\u0648\u0645|\u0645\u0627\u0621 \u0639\u0637\u0631|\u0645\u0627\u0621 \u0627\u0644\u0639\u0637\u0631|\u0627\u064a \u062f\u064a \u0628\u064a"
    "|\u0628\u0627\u0631\u0641\u064a\u0648\u0645|\u0628\u0631\u0641\u064a\u0648\u0645|\u0628\u0627\u0631\u0641\u0627\u0646|\u0628\u0631\u0641\u0627\u0646",
    "EDT": "EDT|E.D.T.|Eau de Toilette|Eau du Toilette|Eau-de-Toilette|Eau Toilette|Eau De Toillette"
    "|Eau de Toilet|Toilette|\u0623\u0648 \u062f\u0648 \u062a\u0648\u0627\u0644\u064a\u062a|\u0627\u0648 \u062f\u064a \u062a\u0648\u0644\u064a\u062a|\u062a\u0648\u0627\u0644\u064a\u062a|\u0645\u0627\u0621 \u062a\u0648\u0627\u0644\u064a\u062a|\u0645\u0627\u0621 \u0627\u0644\u062a\u0648\u0627\u0644\u064a\u062a|\u0627\u064a \u062f\u064a \u062a\u064a",
    "EDC": "EDC|E.D.C.|Eau de Cologne|Eau du Cologne|Eau Cologne|Cologne|\u0643\u0648\u0644\u0648\u0646\u064a\u0627|\u0643\u0648\u0644\u0648\u0646|\u0627\u0648 \u062f\u0648 \u0643\u0648\u0644\u0648\u0646\u064a\u0627"
    "|\u0623\u0648 \u062f\u064a \u0643\u0648\u0644\u0648\u0646|\u0645\u0627\u0621 \u0643\u0648\u0644\u0648\u0646\u064a\u0627|\u0645\u0627\u0621 \u0627\u0644\u0643\u0648\u0644\u0648\u0646\u064a\u0627",
    "Extrait": "Extrait|Extraits|Extrait de Parfum|Parfum Extrait|Extract|Perfume Extract|Pure Parfum"
    "|Pure Perfume|Parfum|Parfums|\u0627\u0643\u0633\u062a\u0631\u064a\u062a|\u0625\u0643\u0633\u062a\u0631\u064a\u0647",
    "for Men": "Men|Man|L'Homme|Men's|Mens|Gentleman|For Him|Homme|Male|Males|Gent|Gents|Pour Lui|Uomo|M|(M)"
    "|\u0631\u062c\u0627\u0644\u064a|\u0631\u062c\u0627\u0644\u064a\u0629|\u0644\u0644\u0631\u062c\u0627\u0644|\u0644\u0644\u0631\u062c\u0644",
    "for Women": "Women|Woman|Women's|Womens|Lady|Ladies|For Her|Hers|Femme|Female|Females|Pour Elle|Donna"
    "|W|F|(W)|\u0646\u0633\u0627\u0621|\u0646\u0633\u0627\u0626\u064a|\u0646\u0633\u0627\u0626\u0649|\u0646\u0633\u0627\u0626\u064a\u0629|\u0644\u0644\u0633\u064a\u062f\u0627\u062a|\u062d\u0631\u064a\u0645\u064a|\u0644\u0644\u0645\u0631\u0623\u0629",
    "for Unisex": "Unisex|\u0644\u0644\u062c\u0646\u0633\u064a\u0646",
}


@pytest.mark.parametrize("texts, his", [(HIS, True), (NOT_HIS, False)])
def test_w1j_no_new_price_for_a_word_that_no_list_knows(texts, his):
    for text in texts.split("|"):
        # it takes the size of the title, or the place of a tester of its size
        for size, options in (
            (" 100ml", "Tester|" + text),
            ("", "100ml Tester|%s 100ml" % text),
        ):
            title = NAME + " for Men" + size
            shop, left = _ask(title, options, "apply", option="apply")
            assert left == ([1] if his else []), options
            assert shop.counts["option_back"] == his, options


@pytest.mark.parametrize("says", list(SPELLED))
def test_w1k_a_strength_and_the_people_in_every_spelling(says):
    """Under a title that says the same in other words it is the page's bottle, under another not."""
    titles = [
        name for name in SPELLED if name[:3] == says[:3] or "for" not in name + says
    ]
    for text in SPELLED[says].split("|"):
        for name in titles:
            title = "Quenvara Amber %s 100ml" % name
            left = _ask(title, "Tester|" + text, "apply", option="apply")[1]
            assert left == ([1] if name == says else []), (title, text)
    # two of them in one option are not what one of them is
    for name in titles:
        text = "%s & %s" % (says.split()[-1], name.split()[-1])
        left = _ask(
            "Quenvara %s 100ml" % says, "Tester|" + text, "apply", option="apply"
        )[1]
        assert left == ([1] if name == says else []), text
        left = _ask("Quenvara 100ml", "Tester|" + text, "apply", option="apply")[1]
        assert left == ([1] if name == says else []), text


def test_w1l_what_stands_behind_a_plus():
    """Each sign, small word, thing and money: the option is still one bottle."""
    signs = "+|&|and|with|plus"
    words = "a|an original|the|its|free|gift"
    things = "Box|Carton|Cap|Bag|Pouch|Wrap|Wrapping|Shipping|Delivery|Sample|Samples"
    money = "BD|BHD|AED|DH|DHS|SR|SAR|QR|QAR|KD|KWD|OMR|USD|\u062f.\u0628|\u062f\u0628|\u062f\u064a\u0646\u0627\u0631|\u0631\u064a\u0627\u0644|\u062f\u0631\u0647\u0645"
    arabic = "\u0639\u0644\u0628\u0629|\u0627\u0644\u0639\u0644\u0628\u0629|\u0628\u0648\u0643\u0633|\u0643\u064a\u0633|\u063a\u0637\u0627|\u063a\u0637\u0627\u0621|\u062a\u063a\u0644\u064a\u0641|\u062a\u0648\u0635\u064a\u0644|\u062a\u0648\u0635\u064a\u0644 \u0645\u062c\u0627\u0646\u064a|\u0639\u064a\u0646\u0629|\u0639\u064a\u0646\u0627\u062a|\u0639\u064a\u0646\u0629 \u0645\u062c\u0627\u0646\u064a\u0629"
    texts = ["100ml %s Sample" % sign for sign in signs.split("|")]
    texts += ["100ml + %s Box" % word for word in words.split("|")]
    texts += ["100ml + %s" % thing for thing in things.split("|")]
    texts += ["100ml + 1.5 %s" % name for name in money.split("|")]
    texts += ["100 \u0645\u0644 + " + thing for thing in arabic.split("|")]
    texts += ["No Set 100ml", "Non Set 100ml", "Not a Gift Set 100ml"]
    assert [text for text in texts if rules.option_kinds(text)] == []
    texts = "100ml + Boxer|100ml + Sampler|100ml + 2 Dhoop|100ml + Box of 6|100 \u0645\u0644 + \u0643\u064a\u0633\u0627\u0646"
    assert {rules.option_kinds(text) for text in texts.split("|")} == {("set",)}
    texts = "100ml with Sample (2ml)|100ml with Sample 2ml|100 \u0645\u0644 \u0645\u0639 \u0639\u064a\u0646\u0629 2 \u0645\u0644|100 \u0645\u0644 \u0645\u0639 \u0639\u064a\u0646\u0629 (2 \u0645\u0644)"
    assert {rules.option_kinds(text)[0] for text in texts.split("|")} == {"sample"}
    shop, left = _ask(NAME, "100ml|100ml Surplus Bag", "apply", option="apply")
    assert left == [0, 1] and shop.counts["option_extra"] == 0


def test_w1f_a_word_of_the_title_is_not_odd():
    shop = rules.RowRules({**rules.ALL_OFF, "option": "dry"})
    texts = ["100ml Tester", "50ml Tester Velvet", "30ml Rare", NAME.upper() + " 75ml"]
    variants = [{"title": text} for text in texts]
    shop.options(
        NAME + " Tester",
        variants,
        texts,
        lambda text: int(text.split("ml")[0].split()[-1]),
    )
    assert {name: n for name, n in shop.counts.items() if n} == {"option_unknown": 2}
    assert dict(shop.odd) == {("-", "50ml Tester Velvet"): 1, ("-", "30ml Rare"): 1}


def test_w1e_which_texts_hold_an_odd_word():
    odd = [
        "100ml (T)",
        "90% 100ml",
        "W/100ml",
        "100ml Velvet",
        "100 \u0645\u0644 \u0646\u0627\u062f\u0631",
    ]
    plain = [
        "1 x 100ml / 3.4 FL.OZ Men",
        "Default Title",
        "100 \u0645\u0644 \u0644\u0644\u0631\u062c\u0627\u0644",
        "50ml Refillable",
        "",
        "100ml + Free Sample (+2 BD)",
        "100 \u0645\u0644\u064a",
    ]
    sets = [
        "100ml Gift Set",
        "2 Sets of 3 pcs",
        "1 Piece Set",
        "4 Pieces",
        "Coffret",
        "Coffrets",
        "100ml Tester without cap",
        "100ml Hair Mist",
        "100ml Damaged",
    ]
    assert [t for t in odd + plain + sets if rules.says_more(t)] == odd
    # in one that stays the words of a kind are odd too
    texts = odd + plain + sets
    assert [t for t in texts if rules.says_more(t, stays=True)] == odd + sets


def test_w1d_an_option_without_a_text():
    shop = rules.RowRules({**rules.ALL_OFF, "option": "apply"})
    variants = [{"title": None}, {}, {"title": 100}]
    assert shop.options(NAME, variants, [1, 2, 3], lambda text: None) == (
        variants,
        [1, 2, 3],
    )
    assert not any(shop.counts.values())


@pytest.mark.parametrize("title, options, today, later", PAGES)
def test_w2_the_pages(monkeypatch, tmp_path, caplog, title, options, today, later):
    world = _shop([_page(1, title, options)])
    for mode in (None, "true"):
        found = small._offers(_night(monkeypatch, tmp_path, caplog, world, mode))
        assert sorted((size for _, size, _, _ in found), key=str) == sorted(
            today, key=str
        ), mode
    found = small._offers(_night(monkeypatch, tmp_path, caplog, world, "apply"))
    # an option's price is 40 less its place
    assert sorted(found) == [(SHOP, size, "BH", 40.0 - n) for size, n in later]


def test_w3_as_if_the_option_were_not_there(monkeypatch, tmp_path, caplog):
    """At apply a shop gives what the same shop without these options gives, to the last write."""
    pages = [
        (NAME + " no %d" % n, options) for n, (_, options, _, _) in enumerate(PAGES[:8])
    ]
    full = [_page(n, title, options) for n, (title, options) in enumerate(pages, 1)]
    bare = [_page(n, title, options) for n, (title, options) in enumerate(pages, 1)]
    for page in bare:
        page["variants"] = [
            v for v in page["variants"] if not rules.option_kinds(v["title"])
        ]
    night = _night(monkeypatch, tmp_path, caplog, _shop(full), "apply")
    without = _night(monkeypatch, tmp_path, caplog, _shop(bare), None)
    assert _same(night, without) and len(night.rows()[2]) == 8


def _many():
    return _shop(
        [
            _page(n, NAME + " no %d" % n, options)
            for n, (_, options, _, _) in enumerate(PAGES[:8], 1)
        ]
    )


def test_w4_off_and_counting_change_nothing(monkeypatch, tmp_path, caplog):
    unset = _night(monkeypatch, tmp_path, caplog, _many(), None)
    assert small._lines(unset) == [] and _texts(unset) == []
    for word in ("", "false", "count", "dry"):
        run = _night(monkeypatch, tmp_path, caplog, _many(), word)
        assert _same(run, unset) and run.records == unset.records, word
    run = _night(monkeypatch, tmp_path, caplog, _many(), "true")
    assert _same(run, unset)
    own = ("[FEED_WALKER] row_rules ", "[FEED_WALKER] option_text")
    assert [r for r in run.records if not r[2].startswith(own)] == unset.records


@pytest.mark.parametrize("mode", ["true", "apply"])
def test_w5_the_counts(monkeypatch, tmp_path, caplog, mode):
    run = _night(monkeypatch, tmp_path, caplog, _many(), mode)
    counts = {"option_tester": 4, "option_sample": 1, "option_set": 1, "option_care": 1}
    counts.update(option_flawed=1, option_alone=4, option_back=3)
    assert small._counts(run, SHOP) == counts
    assert small._lines(run)[0].endswith(
        " size=off option=%s" % ("dry" if mode == "true" else "apply")
    )
    assert small._lines(run)[-1].endswith(
        " option_last=0 option_extra=0 option_alone=4 option_back=3 option_blocked=0"
        " option_unknown=0 option_page=0 error=0"
    )


def test_w6_its_barcode_and_sku_go_nowhere(monkeypatch, tmp_path, caplog):
    world = _shop([_page(1, NAME, "100ml|100ml Tester", codes=("", codes._code(7)))])
    products, sizes, offers = _night(
        monkeypatch, tmp_path, caplog, world, "apply"
    ).rows()[:3]
    assert [(size["gtin"], size["sku"]) for size in sizes] == [(None, "PERF-10")]
    assert products[0]["identity_confidence"] == "medium" and len(offers) == 1


def _odd(count):
    """Pages with one odd option each; the last page's text stands on two more pages."""
    texts = ["100ml Velvet %s" % (chr(97 + n) * 3) for n in range(count)] + [
        "100ml Velvet %s" % (chr(96 + count) * 3)
    ] * 2
    return [_page(n, NAME + " no %d" % n, text) for n, text in enumerate(texts, 1)]


def test_w7_the_texts_of_a_counting_night(monkeypatch, tmp_path, caplog):
    world = _shop(
        [
            *_odd(12),
            _page(40, NAME + " no 40", "100ml Tester|50ml"),
            _page(41, NAME + " no 41", "Black Tester 30ml|Velvet"),
        ]
    )
    run = _night(monkeypatch, tmp_path, caplog, world, "true")
    lines = _texts(run)
    assert lines[0] == "s host=%s logged 10 of 14" % SHOP and len(lines) == 11
    assert lines[1:4] == [
        " host=%s options=1 kind=last text=Velvet | %s no 41" % (SHOP, NAME),
        " host=%s options=1 kind=tester text=Black Tester 30ml" % SHOP,
        " host=%s options=3 kind=- text=100ml Velvet lll" % SHOP,
    ]
    assert lines[4:] == [
        " host=%s options=1 kind=- text=100ml Velvet %s" % (SHOP, chr(97 + n) * 3)
        for n in range(7)
    ]
    assert small._counts(run, SHOP)["option_unknown"] == 14
    run = _night(monkeypatch, tmp_path, caplog, world, "apply")
    assert _texts(run) == [] and small._counts(run, SHOP)["option_unknown"] == 14
    assert not [text for _, _, text in run.records if "Velvet" in text]


def test_w7b_a_text_is_one_short_line(monkeypatch, tmp_path, caplog):
    world = _shop(
        [_page(1, NAME, "100ml Velvet\r\n[FEED_WALKER] row_rules\t" + "x" * 90)]
    )
    lines = _texts(_night(monkeypatch, tmp_path, caplog, world, "true"))
    text = "100ml Velvet [FEED_WALKER] row_rules " + "x" * 90
    assert lines[1:] == [" host=%s options=1 kind=- text=%s" % (SHOP, text[:80])]


def test_w7d_a_left_out_option_with_an_odd_word(monkeypatch, tmp_path, caplog):
    """The one way to see a plain bottle that was taken for another thing."""
    world = _shop([_page(1, NAME, "50ml|Velvet Mist 100ml|100ml Tester|Gift Set")])
    lines = _texts(_night(monkeypatch, tmp_path, caplog, world, "true"))
    assert lines == [
        "s host=%s logged 1 of 1" % SHOP,
        " host=%s options=1 kind=care text=Velvet Mist 100ml" % SHOP,
    ]
    assert _texts(_night(monkeypatch, tmp_path, caplog, world, "apply")) == []


def test_w7e_what_a_look_at_the_counts_would_miss(monkeypatch, tmp_path, caplog):
    """A set that only its signs tell, the last option that goes, and a gift box that stays."""
    options = "100ml & 3.4 oz|Homme+ 75ml|50ml / 5ml|Gift Box 30ml|Gift Set|10ml Tester"
    options += "|40ml + Gift|Duo"
    world = _shop(
        [_page(1, NAME, options), _page(2, NAME + " 100ml", "Tester|Eau de Toilette")]
    )
    lines = _texts(_night(monkeypatch, tmp_path, caplog, world, "true"))
    told = [
        "set text=100ml & 3.4 oz",
        "set text=Homme+ 75ml",
        "sizes text=50ml / 5ml",
        "set text=40ml + Gift",
        "set text=Duo",
        "last text=Eau de Toilette | %s 100ml" % NAME,
        "- text=Gift Box 30ml",
    ]
    assert lines[1:] == [" host=%s options=1 kind=%s" % (SHOP, text) for text in told]


@pytest.mark.parametrize(
    "go, stay, most, shown",
    [
        (7, 7, 10, (5, 5)),
        (2, 12, 10, (2, 8)),
        (12, 1, 10, (9, 1)),
        (12, 0, 10, (10, 0)),
        (3, 3, 3, (2, 1)),
        (3, 3, 0, (0, 0)),
    ],
)
def test_w7f_those_that_go_come_first(go, stay, most, shown):
    shop = rules.RowRules(rules.ALL_OFF)
    for n in range(12):  # the last ones are the frequent ones
        shop.odd.update({("-", "s%d" % n): 20 + n} if n < stay else {})
        shop.odd.update({("set", "g%d" % n): 1 + n} if n < go else {})
    texts = [text for (_, text), _ in shop.shown(most)]
    first = ["g%d" % (go - 1 - n) for n in range(shown[0])]
    assert texts == first + ["s%d" % (stay - 1 - n) for n in range(shown[1])]


def test_w7g_the_last_one_stands_with_its_title():
    title = "Q" * 80 + " 100ml"
    for own, kind in (("V" * 40, "last"), ("V" * 70, "last"), ("Sealed", "new")):
        shop, _ = _ask(title, "Tester|" + own, option="dry")
        ((said, text), options), *more = shop.shown(10)
        assert (said, options, more) == (kind, 1, []) and len(text) == 80
        assert text == "%s | %s" % (own[:60], title[-77 + min(60, len(own)) :])


def test_w7h_a_new_price_comes_first_of_those_that_stay():
    shop = rules.RowRules(rules.ALL_OFF)
    kinds = ["-", "new", "tester", "sizes"]
    shop.odd.update({(kind, "text"): 9 - n for n, kind in enumerate(kinds)})
    shop.under["text"] = NAME
    assert [kind for (kind, _), _ in shop.shown(10)] == ["sizes", "tester", "new", "-"]


def test_w7c_the_texts_of_a_night_have_a_bound(monkeypatch, tmp_path, caplog):
    from scripts import cron_feed_walker as fw

    assert (fw.OPTION_TEXTS_HOST, fw.OPTION_TEXTS_RUN) == (10, 300)
    monkeypatch.setattr(fw, "OPTION_TEXTS_RUN", 13)
    third = "third-shop.example.test"
    world = perf._join(
        _shop(_odd(12)), _shop(_odd(12), SHOP_2, 2), _shop(_odd(12), third, 3)
    )
    lines = _texts(_night(monkeypatch, tmp_path, caplog, world, "true"))
    heads = [
        "s host=%s logged %d of 12" % pair
        for pair in ((SHOP, 10), (SHOP_2, 3), (third, 0))
    ]
    assert [line for line in lines if line[0] == "s"] == heads and len(lines) == 16


def test_w7i_a_fault_in_the_texts_ends_nothing(monkeypatch, tmp_path, caplog):
    """A warning stands where one shop's texts would: every other line, call and row is as without it."""
    world = perf._join(_shop(_odd(3)), _shop(_odd(3), SHOP_2, 2))
    also = [("ENABLE_FEED_WALKER_TEXT_READ", "true")]
    whole = _night(monkeypatch, tmp_path, caplog, world, "true", more=also)
    real, asked = rules.RowRules.shown, []

    def shown(self, most):
        asked.append(most)
        if len(asked) == 1:
            raise KeyError(NAME)
        return real(self, most)

    monkeypatch.setattr(rules.RowRules, "shown", shown)
    run = _night(monkeypatch, tmp_path, caplog, world, "true", more=also)
    assert _same(run, whole) and len(asked) == 2 and run.rc == whole.rc == 0
    texts = tuple("[FEED_WALKER] option_text%s host=%s" % (s, SHOP) for s in ("s", ""))
    own = [n for n, line in enumerate(whole.records) if line[2].startswith(texts)]
    told = "[FEED_WALKER] option_texts_skipped host=%s (KeyError)" % SHOP
    warning = (whole.records[own[0]][0], logging.WARNING, told)
    before, after = whole.records[: own[0]], whole.records[own[-1] + 1 :]
    assert len(own) == 4 and run.records == [*before, warning, *after]
    # the shop's own later lines are among them, those of the other counting switch too
    later = [text.split()[1] for _, _, text in after if " host=%s " % SHOP in text]
    assert {"text", "strict"} <= set(later)


def test_w8_a_page_of_one_price_is_only_counted(monkeypatch, tmp_path, caplog):
    names = [
        small.AMBER,
        "Quenvara Cedar Eau de Parfum Tester 100ml",
        "Quenvara Iris Eau de Parfum 50ml",
        "Quenvara Musk Eau de Parfum",
    ]
    merchants, routes = small._woo(names)
    page = "https://%s/wp-json" % WOO
    products = json.loads(routes[page][2])
    for product, term in zip(
        products, ("Tester", "Tester", "Spray", "Tester"), strict=True
    ):
        product["attributes"] = [
            {"name": "Kind", "terms": [{"name": "EDP"}, {"name": term}]}
        ]
    products[0]["attributes"].append({"name": "Note", "terms": [{"name": "Soap"}]})
    products[1]["attributes"].insert(0, {"name": "Colour"})
    products[2]["attributes"] = None
    soap = dict(
        products[0], id=8009, name="Quenvara Neroli Eau de Parfum 100ml", sku="W-9"
    )
    soap["permalink"] = "https://%s/product/perf-9/" % WOO
    soap["attributes"] = [
        {"name": "Lasts", "terms": [{"name": "8+ Hours"}, {"name": "Sea Mist"}]}
    ]
    products.append(soap)
    world = merchants, {**routes, page: d09._woo_page(products)}
    unset = _night(monkeypatch, tmp_path, caplog, world, None)
    for mode in ("true", "apply"):
        run = _night(monkeypatch, tmp_path, caplog, world, mode)
        assert _same(run, unset) and len(run.rows()[2]) == 5
        assert small._counts(run, WOO) == {"option_page": 1}, mode


def test_w8b_the_other_shops_stay(monkeypatch, tmp_path, caplog):
    world = small._full_world()
    unset = small._offers(_night(monkeypatch, tmp_path, caplog, world, None))
    run = small._offers(_night(monkeypatch, tmp_path, caplog, world, "apply"))
    assert [o for o in run if o[0] != SHOP] == [o for o in unset if o[0] != SHOP]


@pytest.mark.parametrize("mode", ["true", "apply"])
def test_w9_a_fault_leaves_the_page_as_today(monkeypatch, tmp_path, caplog, mode):
    unset = _night(monkeypatch, tmp_path, caplog, _many(), None)

    def broken(text):
        raise ValueError(text)

    monkeypatch.setattr(rules, "option_kinds", broken)
    run = _night(monkeypatch, tmp_path, caplog, _many(), mode)
    assert _same(run, unset) and small._counts(run, SHOP) == {"error": 8}
    assert not [text for _, _, text in run.records if "Tester" in text]


def test_w10_the_old_shopify_mode(monkeypatch, tmp_path, caplog):
    world = _shop([_page(1, NAME, "100ml|100ml Tester|50ml Tester")])
    more = ((perf.STRICT_FLAG, None),)
    for mode, prices in ((None, [38, 39, 40]), ("apply", [40])):
        run = _night(monkeypatch, tmp_path, caplog, world, mode, more=more)
        assert sorted(price for _, _, _, price in small._offers(run)) == prices


@pytest.mark.parametrize("mode, left_out", [("apply", True), ("true", False)])
def test_w11_a_refresh_leaves_replaced_rows(monkeypatch, caplog, mode, left_out):
    monkeypatch.setitem(small.FLAGS, "option", FLAG)
    small.test_n8b_a_refresh_leaves_replaced_rows(
        monkeypatch, caplog, "option", mode, left_out
    )


def test_w12_the_copy_mark_reads_every_option(monkeypatch, tmp_path, caplog):
    """RDR-COPY asks about the options as the shop gives them: one that is left out here still marks its page."""
    world = _shop([_page(1, NAME, "100ml|50ml Tester / Clone")])
    for copy, prices in ((None, [40]), ("apply", [])):
        more = [("ENABLE_FEED_WALKER_COPY_MARK", copy)]
        run = _night(monkeypatch, tmp_path, caplog, world, "apply", more=more)
        assert [price for _, _, _, price in small._offers(run)] == prices
