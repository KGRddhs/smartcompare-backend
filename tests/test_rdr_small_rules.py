"""RDR-SMALL: rows for the four rules of scripts/feed_row_rules.py. Every name is invented."""

import time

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
    assert (counts["numbers"], counts["valid"], counts["given"]) == (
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
    assert counts["numbers"] == 20


def test_a_code_on_two_sizes_goes_to_neither():
    skus = _shop(20)
    short = _code(629, 12)
    skus.update({"again": set(skus["size 0"]), "short": {short}, "long": {"0" + short}})
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % i for i in range(1, 20))
    assert counts["two_sizes"] == 4


def test_a_size_with_two_skus_gets_no_code():
    skus = _shop(20)
    skus["size 0"].add(_code(6291))
    skus["size 1"].add(None)
    skus["size 2"].add("NARA-100")
    skus["text"] = {"NARA-50", "NARA-100"}
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % i for i in range(3, 20))
    assert counts["two_skus"] == 3


@pytest.mark.parametrize("start", ["02", "04", "05", "20", "29", "98", "99"])
def test_the_refused_ranges(start):
    skus = dict(_shop(20), extra={_code(start)}, zeros={"0" * 13})
    codes, counts = rules.shop_codes(skus, gtin_check_digit_ok)
    assert sorted(codes) == sorted("size %d" % i for i in range(20))
    assert counts["refused_range"] == 2


@pytest.mark.parametrize("start", ["00", "03", "06", "30", "50", "62", "97"])
def test_the_ranges_beside_them_are_kept(start):
    code = _code(start + "1")
    codes, _counts = rules.shop_codes(
        dict(_shop(20), extra={code}), gtin_check_digit_ok
    )
    assert codes["extra"] == code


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
    ("Nara &#8211; Oud &amp; Rose 50ml", 50),
    ("\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 100 \u0645\u0644", 100),
    (
        "\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 \u0661\u0660\u0660 \u0645\u0644\u064a",
        100,
    ),
    ("\u0639\u0637\u0631 \u0646\u0627\u0631\u0627 100 \u0645\u0640\u0640\u0644", 100),
]
OUNCES = [
    "Nara Oud 3.4 oz",
    "Nara Oud 1.7 fl oz",
    "Nara Oud 1 oz",
    "Nara Oud 2.7 oz",
    "Nara Oud 0.34 oz",
]
NONE = [
    ("Nara Oud", "no_size"),
    ("Nara Oud 100", "no_size"),
    ("Nara Oud 100 mlx", "no_size"),
    ("", "no_size"),
    ("Nara Gift Set", "several"),
    ("Nara Gift Set EDP 100ml", "several"),
    ("Nara Giftset 25ml", "several"),
    ("Nara G/S EDP 100ml", "several"),
    ("Nara Coffret 50ml", "several"),
    ("Nara Set (EDP 100ml, Body Lotion 75ml, EDP 10ml)", "several"),
    ("Nara EDP 100ml + EDP 10ml", "several"),
    ("Nara EDP 100+10ml", "several"),
    ("Nara EDP 100ml + Bag", "several"),
    ("Nara + Zelan EDP 100ml", "several"),
    ("Nara EDP 100ml and Zelan EDP 100ml", "several"),
    ("Nara EDP 100ml with Mini 10ml", "several"),
    ("Nara 3ml x 10", "several"),
    ("Nara 3 x 30ml", "several"),
    ("Nara 3 \u00d7 30ml", "several"),
    ("Nara 2 x EDP 100ml", "several"),
    ("Nara 100ml EDP x 2", "several"),
    ("Nara 100ml (x2)", "several"),
    ("Nara 30ml 3 pcs", "several"),
    ("Nara 4pcs 25ml", "several"),
    ("Nara 100ml 2-Pack", "several"),
    ("Nara Pack of 2 100ml", "several"),
    ("Nara Duo 50ml", "several"),
    ("Nara 50ml each", "several"),
    ("Nara 3 x 0.7 oz", "several"),
    ("\u0637\u0642\u0645 \u0646\u0627\u0631\u0627 100 \u0645\u0644", "several"),
    ("\u0646\u0627\u0631\u0627 30 \u0645\u0644 4 \u0642\u0637\u0639", "several"),
    (
        "\u0646\u0627\u0631\u0627 100 \u0645\u0644 \u0648 \u0632\u0644\u0627\u0646 50 \u0645\u0644",
        "several",
    ),
    ("Nara 30ml / 50ml / 100ml", "many"),
    ("Nara 50ml, 100ml", "many"),
    ("Nara 50/100ml", "many"),
    ("Nara 50-100ml", "many"),
    ("Nara 50 or 100 ml", "many"),
    ("Nara 2, 5, 10 ml", "many"),
    ("Nara 1 oz / 3.4 oz", "many"),
    ("\u0646\u0627\u0631\u0627 50 \u0623\u0648 100 \u0645\u0644", "many"),
    ("Nara 7.5ml", "decimal"),
    ("Nara 7,5 ml", "decimal"),
    ("Nara .5 ml", "decimal"),
]


@pytest.mark.parametrize("title, size", ONE)
def test_a_title_with_one_bottle_gives_its_size(title, size):
    assert rules.one_size(title) == (size, "one")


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
    start = time.perf_counter()
    rules.one_size(shape * 20000)
    assert time.perf_counter() - start < 0.5
