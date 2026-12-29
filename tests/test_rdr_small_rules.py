"""RDR-SMALL: rows for the four rules of scripts/feed_row_rules.py. Every name is invented."""

import time
from datetime import datetime, timedelta

import pytest

from app.services import price_service as ps
from app.services.kb_service import gtin_check_digit_ok
from scripts import feed_row_rules as rules


@pytest.mark.parametrize(
    "stored, market",
    [
        ("UAE", "AE"),
        ("KSA", "SA"),
        ("AE", "AE"),
        ("SA", "SA"),
        ("BH", "BH"),
        ("uae", "uae"),
        ("", ""),
        (None, None),
        (["UAE"], ["UAE"]),
    ],
)
def test_market_code(stored, market):
    assert rules.market_code(stored) == market


@pytest.mark.parametrize(
    "handle, second",
    [
        ("nara-oud-100ml-employee", True),
        ("nara-oud-employees", True),
        ("nara-oud-employee-1", True),
        ("nara-oud-employee-12", True),
        ("gifts-for-employees", False),
        ("employee", True),
        ("nara-oud", False),
        ("employee-choice-nara", False),
        ("nara-employee-gift", False),
        ("nara-oud-copy", False),
        ("nara-nonemployee", False),
        ("nara-employee\n", False),
        ("", False),
        (None, False),
    ],
)
def test_second_page(handle, second):
    assert rules.second_page(handle) is second


def _code(number, digits=13):
    """A code of ``digits`` digits that starts with ``number`` and ends in the right check digit."""
    body = str(number).ljust(digits - 1, "0")
    return next(body + d for d in "0123456789" if gtin_check_digit_ok(body + d))


def _wrong(code):
    return code[:-1] + str((int(code[-1]) + 1) % 10)


def _shop(valid, wrong=0):
    """A shop with one size per SKU: ``valid`` good codes, then ``wrong`` numbers that fail the check."""
    codes = [_code(6290000000 + i) for i in range(valid + wrong)]
    codes[valid:] = [_wrong(code) for code in codes[valid:]]
    return {"size %d" % i: {code} for i, code in enumerate(codes)}


@pytest.mark.parametrize(
    "valid, wrong, given",
    [
        (20, 0, 20),
        (19, 0, 0),
        (18, 2, 18),
        (17, 3, 0),
        (90, 10, 90),
        (89, 11, 0),
        (0, 0, 0),
    ],
)
def test_a_shop_whose_sku_field_holds_barcodes(valid, wrong, given):
    skus = _shop(valid, wrong)
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert codes == {size: next(iter(skus[size])) for size in list(skus)[:given]}
    assert (counts["sku_numbers"], counts["sku_valid"], counts["codes_found"]) == (
        valid + wrong,
        valid,
        given,
    )


def test_other_skus_do_not_count():
    skus = _shop(20)
    other = {
        "NARA-100",
        "12345",
        "",
        None,
        _code(629, 8),
        _code(629, 14),
        "\u0661" * 13,
    }
    skus.update(("other %d" % i, {sku}) for i, sku in enumerate(sorted(other, key=str)))
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % i for i in range(20))
    assert counts["sku_numbers"] == 20


def test_a_code_on_two_sizes_goes_to_neither():
    skus = _shop(20)
    short = _code(629, 12)
    skus.update({"again": set(skus["size 0"]), "short": {short}, "long": {"0" + short}})
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % i for i in range(1, 20))
    assert counts["codes_two_sizes"] == 4


def test_a_size_with_two_skus_gets_no_code():
    skus = _shop(20)
    skus["size 0"].add(_code(6291))
    skus["size 1"].add(None)
    skus["size 2"].add("NARA-100")
    skus["text"] = {"NARA-50", "NARA-100"}
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % i for i in range(3, 20))
    assert counts["codes_two_skus"] == 3


@pytest.mark.parametrize("start", ["02", "04", "05", "20", "29", "98", "99"])
def test_the_refused_ranges(start):
    skus = dict(_shop(20), extra={_code(start)}, zeros={_code("0000012345")})
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % i for i in range(20))
    assert counts["codes_refused_range"] == 2


@pytest.mark.parametrize("start", ["2", "4", "5"])
def test_the_refused_ranges_in_the_12_digit_form(start):
    skus = dict(_shop(20), extra={_code(start, 12)})
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert "extra" not in codes and counts["codes_refused_range"] == 1


@pytest.mark.parametrize("start", ["0000", "03", "06", "30", "40", "50", "62", "97"])
def test_the_ranges_beside_them_are_kept(start):
    code = _code(start + "1")
    codes, _counts = rules.shop_codes(
        dict(_shop(20), extra={code}), gtin_check_digit_ok
    )
    assert codes["extra"] == code


def test_one_code_on_many_sizes_counts_once():
    skus = _shop(19)
    skus.update(("again %d" % i, set(skus["size 0"])) for i in range(10))
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert (codes, counts["sku_numbers"]) == ({}, 19)


@pytest.mark.parametrize("digits", [12, 13])
@pytest.mark.parametrize("good, wrong, given", [(4, 1, 4), (3, 1, 0), (0, 1, 0)])
def test_the_share_of_one_length(digits, good, wrong, given):
    """A shop's own numbers of one length beside its barcodes of the other."""
    own = [_code(6290000000 + n, digits) for n in range(good + wrong)]
    own[good:] = [_wrong(code) for code in own[good:]]
    kept = [_code(6280000000 + n, 25 - digits) for n in range(60)]
    skus = {"size %d" % n: {code} for n, code in enumerate(kept + own)}
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % n for n in range(60 + given))
    assert (counts["sku_valid"], counts["codes_found"]) == (60 + good, 60 + given)


@pytest.mark.parametrize("nought", ["0", ""])
def test_a_code_that_a_size_has_already_is_given_to_no_other(nought):
    skus = _shop(20)
    short = _code(629, 12)
    skus["short"] = {short}
    taken = [next(iter(skus["size 3"])), nought + short]
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok, taken)
    assert sorted(codes) == sorted("size %d" % n for n in range(20) if n != 3)
    assert counts["codes_two_sizes"] == 2


def test_a_12_digit_code_is_kept_as_the_shop_writes_it():
    code = _code("629", 12)
    codes, _counts = rules.shop_codes(
        dict(_shop(20), short={code}), gtin_check_digit_ok
    )
    assert codes["short"] == code


ONE = [
    ("Nara Oud EDP 100ml", 100),
    ("Nara Oud EDP 100 ML", 100),
    ("Nara Oud 100-ml", 100),
    ("Nara Oud Oil 5000ml", 5000),
    ("Nara Oud (100) ml", 100),
    ("Nara Oud EDP.100ML", 100),
    ("Nara Oud 100 millilitres", 100),
    ("Nara Oud 100 M.L.", 100),
    ("Nara Oud 100ml EDP 100ml", 100),
    ("Nara Oud 100ml (3.4 fl oz)", 100),
    ("Nara Oud 75ml (1.6 fl oz)", 75),
    ("Nara Oud 100.0 ml", 100),
    ("Nara 212 EDP 80ml", 80),
    ("Nara No 5 EDP 50ml", 50),
    ("Nara Sunset EDP 50ml", 50),
    ("Nara Oud 24 ML Pack", 24),
    ("Nara Oud 1 x 100ml", 100),
    ("Nara Oud Pack of 1 100ml", 100),
    ("Nara Oud Box of One 100ml", 100),
    ("Nara Oud 1000 ml", 1000),
    ("Nara Oud 100mls", 100),
    ("Nara Peach EDP 50ml", 50),
    ("Nara Kitty 100ml", 100),
    ("Nara Setting Mist 100ml", 100),
    ("Nara Oud 1 x 50 ml", 50),
    ("Nara Oud 3.4/100 ml", 100),
    ("Nara 1505-100ml", 100),
    ("Nara " + "Oud " * 60 + "100ml", 100),
    ("Nara Oud 100ml 1 pc", 100),
    ("Nara Hair & Body Mist 100ml", 100),
    ("Nara Bath and Shower Gel 200ml", 200),
    ("Nara Body Mist with Lemon Oil 100ml", 100),
    ("Nara Oud EDP with Cap and Travel Case for Cream 100ml", 100),
    ("Nara &#8211; Oud &amp; Rose 50ml", 50),
    ("\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 100 \u0645\u0644", 100),
    (
        "\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 \u0661\u0660\u0660 \u0645\u0644\u064a",
        100,
    ),
    ("\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 100 \u0645\u0640\u0640\u0644", 100),
]
ONE += [
    ("\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 \u0663\u0660 \u0645\u0644", 30),
    ("\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 \u06f9\u06f0 \u0645\u0644", 90),
    (
        "\u0639\u0637\u0631 \u0645\u0646 \u0645\u062c\u0645\u0648\u0639\u0629 \u0646\u0627\u0631\u0627 100 \u0645\u0644",
        100,
    ),
    (
        "Nara Rose 100ml \u0648\u0631\u062f\u064a \u0646\u0627\u0631\u0627 100 \u0645\u0644",
        100,
    ),
    (
        "Nara 100ml \u0645\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 100 \u0645\u0644",
        100,
    ),
]
ONE += [("Nara Oud 15ml (1/2 oz)", 15), ("Nara Oud 10ml - 1/3 oz", 10)]
ONE += [
    ("Nara Oud 100 %s" % ml, 100)
    for ml in ("\u0645\u0644\u0644\u064a", "\u0645\u0644\u0644", "milliliter", "ml.")
]
OUNCES = [
    "Nara Oud 3.4 oz",
    "Nara Oud 1.7 fl oz",
    "Nara Oud 3.4 FL. OZ",
    "Nara Oud 1 oz",
    "Nara Oud 2.7 oz",
    "Nara Oud 0.34 oz",
]
NONE = [
    ("Nara Oud", "no_size"),
    ("Nara Oud 100", "no_size"),
    ("Nara Oud 100 mlx", "no_size"),
    ("", "no_size"),
    ("Nara Oud 7.555 ml", "no_size"),
    ("Nara Oud 12345 ml", "no_size"),
    ("Nara Oud 0 ml", "no_size"),
    ("Nara Oud 0 oz", "no_size"),
    ("Nara 2 Ozone", "no_size"),
    ("Nara Oud \u00bd oz", "no_size"),
    ("Nara Oud 2\u00bd ml", "no_size"),
    ("Nara Gift Set", "several"),
    ("Nara Gift Set EDP 100ml", "several"),
    ("Nara Giftset 25ml", "several"),
    ("Nara G/S EDP 100ml", "several"),
    ("Nara Coffret 50ml", "several"),
    ("Nara Set (EDP 100ml, Body Lotion 75ml, EDP 10ml)", "several"),
    ("Nara EDP 100ml + EDP 10ml", "added"),
    ("Nara EDP 100+10ml", "added"),
    ("Nara EDP 100ml + Bag", "added"),
    ("Nara + Zelan EDP 100ml", "added"),
    ("Nara EDP 100ml and Zelan EDP 100ml", "added"),
    ("Nara EDP 100ml with Mini 10ml", "added"),
    ("Nara 3ml x 10", "several"),
    ("Nara 3 x 30ml", "several"),
    ("Nara 3 \u00d7 30ml", "several"),
    ("Nara 3 \u0445 30ml", "several"),
    ("Nara 3 * 30ml", "several"),
    ("Nara 2 x EDP 100ml", "several"),
    ("Nara 100ml EDP x 2", "several"),
    ("Nara 100ml EDP *2", "several"),
    ("Nara (100ml)*2", "several"),
    ("2 x Nara Oud Intense EDP 100ml", "several"),
    ("Nara 100ml (x2)", "several"),
    ("Nara 30ml 3 pcs", "several"),
    ("Nara 4pcs 25ml", "several"),
    ("Nara 100ml 2-Pack", "several"),
    ("Nara Pack of 2 100ml", "several"),
    ("Nara 50ml (Carton of 24)", "several"),
    ("Nara Duo 50ml", "several"),
    ("Nara 50ml each", "several"),
    ("Nara 3 x 0.7 oz", "several"),
    ("Nara EDP with Lotion 200ml", "added"),
    ("Nara EDP with Free Perfumed Body Lotion 200ml", "added"),
    ("Nara EDP 100ml with Body-Cream", "added"),
    ("Nara EDP with Body-Cream 100ml", "added"),
    ("\u0637\u0642\u0645 \u0646\u0627\u0631\u0627 100 \u0645\u0644", "several"),
    ("\u0646\u0627\u0631\u0627 30 \u0645\u0644 4 \u0642\u0637\u0639", "several"),
    (
        "\u0646\u0627\u0631\u0627 100 \u0645\u0644 \u0648 \u0632\u0644\u0627\u0646 50 \u0645\u0644",
        "added",
    ),
    (
        "\u0646\u0627\u0631\u0627 100 \u0645\u0644 \u0648\u0639\u0637\u0631 \u0632\u0644\u0627\u0646 100 \u0645\u0644",
        "added",
    ),
    ("Nara 100ml EDP & Zelan 100ml EDP", "added"),
    ("Nara EDP (100ml) & Body Lotion", "added"),
    (
        "\u0646\u0627\u0631\u0627 100 \u0645\u0644 \u0648\u0644\u0648\u0634\u0646",
        "added",
    ),
    ("Nara 30ml / 50ml / 100ml", "many"),
    ("Nara 50ml, 100ml", "many"),
    ("Nara 50/100ml", "many"),
    ("Nara 50-100ml", "many"),
    ("Nara 50 or 100 ml", "many"),
    ("Nara 50 & 100ml", "many"),
    ("Nara 50 and 100 ml", "many"),
    ("Nara 50 to 100 ml", "many"),
    ("Nara 50 ou 100 ml", "many"),
    ("\u0646\u0627\u0631\u0627 50 \u0627\u0648 100 \u0645\u0644", "many"),
    ("\u0646\u0627\u0631\u0627 50 \u0648 100 \u0645\u0644", "many"),
    ("Nara 2, 5, 10 ml", "many"),
    ("Nara 1,2,3,5,7,8,10,15,20, 30 ml", "many"),
    ("Nara 1 oz / 3.4 oz", "many"),
    ("Nara 1/2 oz", "many"),
    ("Nara 50/100ml (1.7/3.4 oz)", "many"),
    ("\u0646\u0627\u0631\u0627 50 \u0623\u0648 100 \u0645\u0644", "many"),
    ("Nara 7.5ml", "odd"),
    ("Nara 5001ml", "odd"),
    ("Nara 7,5 ml", "odd"),
    ("Nara .5 ml", "odd"),
    ("\u0646\u0627\u0631\u0627 \u0667\u066b\u0665 \u0645\u0644", "odd"),
]


#: every other word of the rule for a set or for several bottles
SEVERAL = """
sets, giftsets, kit, trio, combo, dozen, bundle, twin pack, twin-pack, double pack, triple pack, multipack, bogo,
buy 2, buy one get one, buy two, lot de 3, box of three, case of six, pack of two,
lot of ten, 2 pc, 2 piece, 2 pieces, 2 packs, 2 pk, 2 units, 2 bottles, 2 vials, 2 perfumes, 2 parfums, 2 fragrances,
2 scents, 2 miniatures, 2 minis, 12 pcs, 2x, x 12, \u0637\u0642\u0645, \u0645\u062c\u0645\u0648\u0639\u0629, \u062f\u0631\u0632\u0646, \u062f\u0632\u064a\u0646\u0629, \u062d\u0628\u062a\u064a\u0646,
\u0642\u0637\u0639\u062a\u064a\u0646, \u0639\u0628\u0648\u062a\u064a\u0646, \u0632\u062c\u0627\u062c\u062a\u064a\u0646, \u0639\u0637\u0631\u064a\u0646, \u0639\u062f\u062f 3,
\u0627\u0634\u062a\u0631\u064a, 3 \u062d\u0628\u0627\u062a, 3 \u0639\u0637\u0648\u0631, 3 \u0639\u0628\u0648\u0627\u062a, 3 \u0639\u0644\u0628,
3 \u0632\u062c\u0627\u062c\u0627\u062a,
\u0637\u064e\u0642\u0645, \u0645\u062c\u0645\u0648\u0639\u0647, \u062f\u0631\u0632\u064a\u0646\u0629, \u062f\u0632\u064a\u0646\u0647, \u0628\u0643\u062c, \u0628\u0627\u0643\u062c, \u0633\u064a\u062a, \u0639\u0644\u0628\u062a\u064a\u0646, \u0627\u0634\u062a\u0631, \u0625\u0634\u062a\u0631, 3 \u0642\u0637\u0639\u0629, 3 \u0642\u0637\u0639\u0647, 3 \u062d\u0628\u0629, 3 \u062d\u0628\u0647
"""
#: every word of the rule for a second product
SECOND = """
lotion, shower gel, deo, deodorant, hair mist, hand cream, shampoo, candle, oil, \u0644\u0648\u0634\u0646, \u0643\u0631\u064a\u0645, \u062c\u0644, \u0634\u0627\u0645\u0628\u0648, \u0645\u062e\u0645\u0631\u064a\u0629, \u0645\u062e\u0645\u0631\u064a\u0647
"""


@pytest.mark.parametrize("words", [text.strip() for text in SEVERAL.split(",")])
def test_every_word_for_several(words):
    assert rules.one_size("Nara %s 50ml" % words) == (None, "several")


@pytest.mark.parametrize("words", [text.strip() for text in SECOND.split(",")])
@pytest.mark.parametrize("sign", ["&", "and", "with", "\u0645\u0639", "\u0648"])
def test_every_word_for_a_second_product(sign, words):
    assert rules.one_size("Nara 50ml EDP %s %s" % (sign, words)) == (None, "added")


@pytest.mark.parametrize(
    "words", ["lotion", "gel", "deo", "deodorant", "mist", "cream", "shampoo"]
)
def test_a_second_product_before_the_size(words):
    assert rules.one_size("Nara with Free %s 50ml" % words) == (None, "added")


@pytest.mark.parametrize("title, size", ONE)
def test_a_title_with_one_bottle_gives_its_size(title, size):
    found = rules.one_size(title)
    assert (found, type(found[0])) == ((size, "one"), int)


@pytest.mark.parametrize("title", OUNCES)
def test_ounces_alone_are_read_as_the_app_reads_them(title):
    assert rules.one_size(title) == (ps.extract_size_ml_any(title), "one")


@pytest.mark.parametrize("title, reason", NONE)
def test_any_other_title_gives_none_and_says_why(title, reason):
    assert rules.one_size(title) == (None, reason)


@pytest.mark.parametrize("value", [None, 100, ["Nara 100ml"], b"Nara 100ml"])
def test_a_value_that_is_no_text(value):
    assert rules.one_size(value) == (None, "no_size")


def test_the_text_is_read_to_its_cut():
    cut = rules.TEXT_CUT
    assert rules.one_size("Nara 100ml ".ljust(cut) + "Gift Set") == (100, "one")
    assert rules.one_size("Nara 100ml ".ljust(cut - 8) + "Gift Set") == (
        None,
        "several",
    )


@pytest.mark.parametrize(
    "shape",
    ["5 ml ", "2 x ", "& 9 ", "3 ml x ", "1/", "\u0645\u0644 9", "&amp;", "a\u0301"],
)
def test_a_long_text_costs_little(shape):
    """The text is cut before it is read. Without the cut the slowest shape needs over ten seconds."""
    text = shape * 2_000_000
    start = time.perf_counter()
    rules.one_size(text)
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize(
    "shape", ["1, ", "with a ", "5 ml ", "2 x ", "& 9 ", "5 ml & a "]
)
def test_the_patterns_cost_little_on_a_whole_description(shape):
    """one_size cuts its text; a reader of whole descriptions uses the same patterns."""
    text = shape * (120000 // len(shape))
    start = time.perf_counter()
    assert rules._CHOICE.search(text) is None
    rules._SEVERAL.search(text)
    rules._ADDED.search(text)
    assert time.perf_counter() - start < 5


# --------------------------------------------------------------------------- one shop's walk
def _rules(mode, *asked):
    return rules.RowRules({**rules.ALL_OFF, **dict.fromkeys(asked, mode)})


def _counted(found, **counts):
    assert found.counts == {**dict.fromkeys(rules.COUNTS, 0), **counts}


#: title, the options, the sizes as read today, the sizes by the rule, the counts
PAGES = [
    ("Nara A 100ml", ["Default Title"], [100], [100], dict(size_same=1)),
    ("Nara A", ["50ml", "100ml"], [50, 100], [50, 100], dict(size_same=2)),
    ("Nara A 100ml", ["50ml", "Tester"], [50, None], [50, None], dict(size_same=2)),
    ("Nara A 100ml", ["100ml + 10ml"], [10], [None], dict(size_none=1)),
    ("Nara A 7.5ml", ["Default Title"], [5], [None], dict(size_none=1)),
    ("Nara A 100ml", ["7.5ml"], [5], [None], dict(size_none=1)),
    ("Nara A 100ml", ["50ml 100ml"], [50], [None], dict(size_none=1)),
    (
        "Nara A 100ml",
        ["6000ml", "Refill"],
        [None, None],
        [None, None],
        dict(size_same=2),
    ),
    ("Nara A 100ml + Bag", ["Default Title"], [100], [None], dict(size_none=1)),
    ("Nara A 100ml + Bag", ["100ml"], [100], [None], dict(size_none=1)),
    ("Nara A + Bag", ["50ml", "100ml"], [50, 100], [50, 100], dict(size_same=2)),
    ("Nara A 50ml & 100ml", ["50ml", "100ml"], [50, 100], [50, 100], dict(size_same=2)),
    ("Nara A 50ml / 100ml", ["50ml", "100ml"], [50, 100], [50, 100], dict(size_same=2)),
    (
        "Nara A",
        ["Rose 33 / 50ml", "Rose 33 / 100ml"],
        [50, 100],
        [50, 100],
        dict(size_same=2),
    ),
    ("Nara A 100 \u0645\u0644", [None], [None], [100], dict(size_other=1)),
    ("Nara Gift Set", ["100ml"], [100], [None], dict(size_none=1)),
    (
        "Nara Gift Set",
        ["50ml", "100ml"],
        [50, 100],
        [None, None],
        dict(size_none=2, options_lost=2),
    ),
    (
        "Nara A",
        ["50ml", "50ml", "100ml"],
        [50, 50, 100],
        [50, 50, 100],
        dict(size_same=3),
    ),
]


@pytest.mark.parametrize("title, options, today, by_rule, counts", PAGES)
def test_the_sizes_of_a_page(title, options, today, by_rule, counts):
    for mode, sizes in (("off", today), ("dry", today), ("apply", by_rule)):
        shop = _rules(mode, "size")
        assert shop.sizes(title, options, list(today)) == sizes
        _counted(shop, **(counts if mode != "off" else {}))


def test_a_page_with_one_text():
    shop = _rules("apply", "size")
    assert shop.size("Nara A 100ml", 100) == 100
    assert shop.size("Nara Gift Set 100ml", 100) is None
    _counted(shop, size_same=1, size_none=1)


@pytest.mark.parametrize("mode", ["off", "dry", "apply"])
def test_the_market_and_the_second_page_over_the_modes(mode):
    shop = _rules(mode, "market", "second_page")
    assert shop.market("UAE") == ("AE" if mode == "apply" else "UAE")
    assert shop.market("BH") == "BH"
    assert shop.leaves_out({"handle": "nara-a-employee"}) is (mode == "apply")
    assert shop.leaves_out({"handle": "nara-a"}) is False
    _counted(shop, **(dict(market=1, second_page=1) if mode != "off" else {}))


def _shop_with_codes(mode):
    """A shop's walk with 22 sizes, each with a barcode as its SKU: (the walk, the codes, the size rows)."""
    shop, good = _rules(mode, "codes"), [_code(3001000 + n) for n in range(22)]
    for n, sku in enumerate(good):
        shop.met("size %d" % n, sku)
    rows = {"size %d" % n: {"gtin": None, "product_id": "p%d" % n} for n in range(22)}
    return shop, good, rows


@pytest.mark.parametrize("mode", ["off", "dry", "apply"])
def test_the_codes_go_into_the_empty_rows(mode):
    shop, good, rows = _shop_with_codes(mode)
    rows["size 0"]["gtin"] = "kept"
    shop.met("size 1", None)
    shop.fill_codes(rows)
    codes = [rows["size %d" % n]["gtin"] for n in range(22)]
    assert codes == ["kept", None] + (good[2:] if mode == "apply" else [None] * 20)
    assert len(shop.skus) == (0 if mode == "off" else 22)
    if mode != "off":
        _counted(shop, sku_numbers=21, sku_valid=21, codes_found=20, codes_two_skus=1)


def test_a_number_that_fails_its_check_digit_is_no_code():
    shop, good, rows = _shop_with_codes("apply")
    shop.met("size 22", _wrong(_code(3001022)))
    rows["size 22"] = {"gtin": None, "product_id": "p22"}
    shop.fill_codes(rows)
    assert [row["gtin"] for row in rows.values()] == good + [None]


def test_a_code_in_a_filled_row_is_taken():
    shop, good, rows = _shop_with_codes("apply")
    rows["size 0"]["gtin"] = good[1]
    shop.fill_codes(rows)
    assert [row["gtin"] for row in rows.values()] == [good[1], None] + good[2:]


@pytest.mark.parametrize("mode", ["off", "dry", "apply"])
def test_a_product_that_is_also_sold_as_a_set_gets_no_code(mode):
    shop, good, rows = _shop_with_codes(mode)
    for product, title in (("p0", "Nara 100ml Gift Set"), ("p1", "Nara 100ml + Bag")):
        shop.named(product, title)
    shop.named("p2", "Nara 100ml")
    shop.named("p2", "Nara 7.5ml")
    shop.named("p3", None)
    shop.fill_codes(rows)
    codes = [row["gtin"] for row in rows.values()]
    assert codes == [None] * 2 + (good[2:] if mode == "apply" else [None] * 20)
    counts = dict(sku_numbers=22, sku_valid=22, codes_found=20, codes_of_sets=2)
    _counted(shop, **(counts if mode != "off" else {}))


def _seen(hours):
    return None if hours is None else datetime(2026, 12, 1) + timedelta(hours=hours)


@pytest.mark.parametrize(
    "stored, left",
    [
        ([("a", 0), ("a", 24)], [24]),
        ([("a", 24), ("a", 0), ("a", 23.5)], [24, 23.5]),
        ([("a", 24), ("a", 0)], [24]),
        ([("a", 0), ("a", 12)], [0, 12]),
        ([("a", 0), ("a", 12.1)], [12.1]),
        ([("a", 0), ("b", 24)], [0, 24]),
        ([("a", 0), ("a", None), ("a", 24)], [None, 24]),
        ([("a", None)], [None]),
        ([], []),
    ],
)
def test_the_newest_reading_of_each_page(stored, left):
    rows = [
        dict(merchant_id="s", canonical_url=url, last_seen=at) for url, at in stored
    ]
    assert [
        row["last_seen"] for row in rules.newest_readings(iter(rows), _seen)
    ] == left


def test_two_shops_may_share_an_address():
    rows = [
        dict(merchant_id=shop, canonical_url="a", last_seen=at)
        for shop, at in (("s", 0), ("t", 24))
    ]
    assert rules.newest_readings(rows, _seen) == rows


class _Invented(Exception):
    pass


@pytest.mark.parametrize("mode", ["dry", "apply"])
def test_a_fault_leaves_todays_value(monkeypatch, mode):
    def broken(*_given):
        raise _Invented()

    for name in ("market_code", "second_page", "shop_codes", "one_size"):
        monkeypatch.setattr(rules, name, broken)
    shop = _rules(mode, *rules.FLAGS)
    rows = {"size": {"gtin": None}}
    shop.met("size", _code(3001000))
    shop.named("p", "Nara 100ml")
    shop.fill_codes(rows)
    page = {"handle": "a-employee"}
    assert (shop.market("UAE"), shop.leaves_out(page), rows) == (
        "UAE",
        False,
        {"size": {"gtin": None}},
    )
    assert (shop.size("Nara 100ml", 100), shop.sizes("Nara", ["100ml"], [100])) == (
        100,
        [100],
    )
    _counted(shop, error=6)
    assert shop.sets == set()


def test_the_log_line():
    assert rules.counts_line({name: n for n, name in enumerate(rules.COUNTS)}) == (
        "market=0 second_page=1 sku_numbers=2 sku_valid=3 codes_found=4 codes_two_skus=5 codes_two_sizes=6 "
        "codes_refused_range=7 codes_of_sets=8 size_same=9 size_none=10 size_other=11 options_lost=12 "
        "option_tester=13 option_sample=14 option_refill=15 option_set=16 option_sizes=17 option_care=18 "
        "option_flawed=19 option_last=20 option_extra=21 option_alone=22 option_back=23 option_blocked=24 "
        "option_unknown=25 option_page=26 error=27"
    )
