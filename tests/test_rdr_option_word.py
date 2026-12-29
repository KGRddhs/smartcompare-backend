"""OPTION-WORD: an option whose own title says tester, sample, refill, set, care goods or a flawed
bottle gets no row. Every shop, product and text is invented; no row opens a connection.
"""

import json

import pytest

from scripts import feed_row_rules as rules
from tests import test_hra_reader_shop_rows as hra
from tests import test_rdr_perf_perfume_test as perf
from tests import test_rdr_small_night as small
from tests import test_rdr_small_rules as codes
from tests import test_s81_d09_feed_walker as d09

FLAG = "ENABLE_FEED_WALKER_OPTION_WORD"
NAME = "Quenvara Amber Eau de Parfum"
SHOP, SHOP_2, WOO = perf.SHOP_A, "second-shop.example.test", perf.WOO_A
SAYS = {
    "tester": "100ml Tester|Tester|TESTER 100 ML|100mlTester|Tester100ml|(Tester) 100ml|100 ml / Tester"
    "|Testers|100ml testeur|100 ml - Tester without cap|\u062a\u0633\u062a\u0631 100 \u0645\u0644|100\u0645\u0644 \u062a\u0633\u062a\u0631|\u0627\u0644\u062a\u0633\u062a\u0631|\u062a\u064a\u0633\u062a\u0631|\u062a\u0633\u062a\u0631 \u0628\u062f\u0648\u0646 \u063a\u0637\u0627\u0621"
    "|100ml TSTR|100 \u0645\u0644 \u062a\u0633\u062a\u064a\u0631|\u062a\u0627\u0633\u062a\u0631|\u062a\u0633\u062a\u0631\u0632 100 \u0645\u0644|\u062a\u06cc\u0633\u062a\u0631 100 \u0645\u0644|100\u0645\u0644\u062a\u0633\u062a\u0631|Un testeur 100ml",
    "sample": "Sample|2ml Sample|Decant 5ml|5 ml / Decant|10ml decanted|Vial 2ml|\u0639\u064a\u0646\u0629 2 \u0645\u0644|\u0639\u064a\u0646\u0647|\u0627\u0644\u0639\u064a\u0646\u0627\u062a"
    "|\u062a\u0642\u0633\u064a\u0645\u0629 5 \u0645\u0644|\u062a\u0642\u0633\u064a\u0645 10\u0645\u0644|\u062f\u064a\u0643\u0627\u0646\u062a 10 \u0645\u0644|\u0633\u0627\u0645\u0628\u0644|\u00c9chantillon 2ml|\u0639\u0628\u0648\u0629 \u062a\u062c\u0631\u064a\u0628\u064a\u0629 5 \u0645\u0644",
    "refill": "100ml Refill Sold Out|100ml Refill|Refill|Re-fill 75ml|Eco Refill 100ml|Recharge 100ml|\u0631\u064a\u0641\u064a\u0644 100 \u0645\u0644"
    "|\u0625\u0639\u0627\u062f\u0629 \u062a\u0639\u0628\u0626\u0629 100 \u0645\u0644|\u0627\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629|\u0639\u0628\u0648\u0629 \u0644\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629",
    "set": "Gift Set|100ml Gift Set|Set of 2|100ml + 10ml|100ml x 2|2 x 100ml|3 pcs|Coffret|100ml & Body Lotion"
    "|Duo|Bundle|100ml Gift Pack|100ml w/ 10ml|100ml + pouch 10ml|100ml with pouch, 10ml spray|100 \u0645\u0644 \u0645\u0639 \u0643\u064a\u0633 10 \u0645\u0644|100ml with box of 6|\u0628\u0627\u0642\u0629|\u0628\u0643\u062c 100 \u0645\u0644|\u062d\u0628\u062a\u064a\u0646|\u062d\u0628\u062a\u0627\u0646|\u0637\u0642\u0645|\u0637\u0642\u0645 \u0647\u062f\u064a\u0629 100 \u0645\u0644|\u0645\u062c\u0645\u0648\u0639\u0629",
    "care": "Fine Body Mist 250ml|Hair Mist 50ml|Body Lotion 200ml|Body Mist|Hair & Body Mist 100ml|Deodorant 150ml|Deo|Shower Gel"
    "|After Shave 100ml|After-Shave Balm|Hair-Perfume 50ml|Perfume Mist 100ml|Body Splash 250ml|Candle 200g|\u0639\u0637\u0631 \u0634\u0639\u0631 50 \u0645\u0644|\u0639\u0637\u0631 \u0644\u0644\u0634\u0639\u0631|\u0645\u0639\u0637\u0631 \u0627\u0644\u062c\u0633\u0645|\u0644\u0648\u0634\u0646|\u0645\u0632\u064a\u0644 \u0639\u0631\u0642|\u0628\u0648\u062f\u064a \u0645\u0633\u062a"
    "|D\u00e9odorant 150ml|Savon|Pillow Spray|\u0645\u0639\u0637\u0631 \u0645\u0641\u0627\u0631\u0634|\u0645\u0639\u0637\u0631 \u0645\u0644\u0627\u0628\u0633|\u0645\u0639\u0637\u0631 \u063a\u0631\u0641|\u0645\u062e\u0645\u0631\u064a\u0629|\u0628\u0639\u062f \u0627\u0644\u062d\u0644\u0627\u0642\u0629|\u062c\u0644 \u0627\u0644\u0627\u0633\u062a\u062d\u0645\u0627\u0645",
    "flawed": "100ml without box|100ml w/out box|Unboxed 100ml|100 ml no box|100ml No-Cap|100ml Open box|Box missing|Damaged"
    "|100ml used|\u0628\u062f\u0648\u0646 \u0639\u0644\u0628\u0629 100 \u0645\u0644|100\u0645\u0644 \u0628\u062f\u0648\u0646 \u0643\u0631\u062a\u0648\u0646|\u0628\u062f\u0648\u0646 \u063a\u0637\u0627\u0621|\u0645\u0633\u062a\u0639\u0645\u0644"
    "|Boxless 100ml|Pre-owned 100ml|Unsealed|Box not included|sans bo\u00eete|\u0628\u062f\u0648\u0646 \u063a\u0644\u0627\u0641",
}
STAYS = (
    "100ml|Default Title|100 ml / Eau de Parfum|EDP 100ml|50ml Refillable|100ml Non-Refillable|100ml with Box"
    "|\u0642\u0627\u0628\u0644 \u0644\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629 100 \u0645\u0644|\u0639\u0628\u0648\u0629 \u0642\u0627\u0628\u0644\u0629 \u0644\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u062a\u0639\u0628\u0626\u0629|\u0642\u0627\u0628\u0644\u0629 \u0644\u0644\u062a\u0639\u0628\u0626\u0629|100ml New|Sealed 100 ml|100 \u0645\u0644|\u0644\u0644\u0631\u062c\u0627\u0644 100 \u0645\u0644|\u0631\u0648\u0627\u0626\u062d \u0645\u0639\u064a\u0646\u0629|Full Bottle"
    "|Intense / 90ml|Men / 100ml|100ml (3.4 oz)|3.4 fl.oz|Black|Attar 12ml|Perfume Oil 10ml|Roll on 10ml|Mini 10ml"
    "|Travel Spray 10ml|\u0628\u0648\u0643\u0633 100 \u0645\u0644|100ml Never Used|100ml Not Opened|Non-Tester 100ml|100ml Not a Tester|\u062c\u062f\u064a\u062f \u063a\u064a\u0631 \u0645\u0633\u062a\u0639\u0645\u0644 100 \u0645\u0644|\u0644\u064a\u0633 \u062a\u0633\u062a\u0631|\u0644\u064a\u0633\u062a \u0639\u064a\u0646\u0629|100ml/50ml"
    "|100ml No Tester|Without Tester 100ml|100ml not the tester|100ml w/o sample|No Refill|Un-used 100ml|Never been used|Sans testeur"
    "|\u0628\u062f\u0648\u0646 \u062a\u0633\u062a\u0631|\u0645\u0648 \u062a\u0633\u062a\u0631|\u062c\u062f\u064a\u062f \u0648\u063a\u064a\u0631 \u0645\u0641\u062a\u0648\u062d|100ml No Damage|100ml without gift box|\u0628\u062f\u0648\u0646 \u0639\u0644\u0628\u0629 \u0647\u062f\u064a\u0629 100 \u0645\u0644|100 \u0645\u0644 \u0628\u062f\u0648\u0646 \u0628\u0648\u0643\u0633 \u0647\u062f\u064a\u0629"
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
    ("Gift Set|Travel Spray", {"set": 1}, []),
    ("Tester|With Gift Box", {"tester": 1}, []),
    ("Tester|50 mls", {"tester": 1}, []),
    ("Tester|50 \u0645\u0644", {"tester": 1}, []),
    ("Tester|50", {"tester": 1}, []),
    ("Tester|With Cap", {"tester": 1, "back": 1}, [1]),
    (
        "Tester|100 \u0645\u0644 \u0645\u063a\u0644\u0641",
        {"tester": 1, "back": 1, "unknown": 1},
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
        {"refill": 1, "sample": 1, "alone": 1, "back": 1, "unknown": 1},
        [0, 1],
    ),
]


@pytest.mark.parametrize("mode", ["dry", "apply"])
@pytest.mark.parametrize("options, counts, stay", ONE_PAGE)
def test_w1c_the_counts_of_one_page(mode, options, counts, stay):
    from scripts import cron_feed_walker as fw

    shop = rules.RowRules({**rules.ALL_OFF, "option": mode})
    variants = [{"title": text} for text in options.split("|")]
    codes_of = list(range(len(variants)))
    kept, left = shop.options(
        NAME + " 100ml",
        variants,
        codes_of,
        lambda text: fw._ml(fw._size_ml(None, text)),
    )
    assert {name[7:]: n for name, n in shop.counts.items() if n} == counts
    plain = codes_of if mode == "dry" else stay
    assert left == plain and kept == [variants[n] for n in plain]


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
        ("off", NAME + " 100ml Tester", "Sample|Tester", [1]),
    ],
)
def test_w1g_the_last_option_of_a_page(size, title, options, stay):
    shop = rules.RowRules({**rules.ALL_OFF, "option": "apply", "size": size})
    variants = [{"title": text} for text in options.split("|")]
    _, left = shop.options(
        title, variants, [0, 1], lambda text: 100 if "100ml" in text else None
    )
    assert left == stay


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
        "100ml Velvet",
        "100 \u0645\u0644 \u0646\u0627\u062f\u0631",
    ]
    plain = [
        "1 x 100ml / 3.4 FL.OZ Men",
        "Default Title",
        "100 \u0645\u0644 \u0644\u0644\u0631\u062c\u0627\u0644",
        "50ml Refillable",
        "",
        "100ml Tester without cap",
        "100ml Gift Set",
    ]
    assert [text for text in odd + plain if rules.says_more(text)] == odd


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
        " option_alone=4 option_back=3 option_unknown=0 option_page=0 error=0"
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
    assert lines[0] == "s host=%s logged 10 of 13" % SHOP and len(lines) == 11
    assert lines[1] == " host=%s options=3 kind=- text=100ml Velvet lll" % SHOP
    assert lines[2:] == [
        " host=%s options=1 kind=- text=100ml Velvet %s" % (SHOP, chr(97 + n) * 3)
        for n in range(9)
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
