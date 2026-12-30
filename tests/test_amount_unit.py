"""An amount is made only from a minor unit that a currency can have: a whole
number from 0 to 6.

The rows ask the function itself, then the search of the web service, then the
reader. Every shop, product and price here is invented; no request leaves the
test.
"""

import asyncio
import json

import pytest

from app.services import woocommerce_service as ws
from tests import test_s81_d09_feed_walker as d09

_env = d09._env  # the reader's own fixture, bound for this file's rows

ONE, TWO = "shop-one.example.test", "shop-two.example.test"
WANTED = "Testhouse Cedar Loom Eau de Parfum 100ml"
FAR = 10**9  # far above six
LONG = "1" + "0" * 400  # an amount of 401 digits


def _prices(**change):
    return {
        "price": "16000",
        "currency_code": "BHD",
        "currency_minor_unit": 3,
        **change,
    }


def _amount(prices):
    """The function's answer; an exception is shown as a word."""
    try:
        return ws._amount_from_prices(prices)
    except Exception as exc:
        return type(exc).__name__


def _both(minor):
    """The two answers for one minor unit: 16000 as the price, then in the range."""
    in_range = {"price": None, "price_range": {"min_amount": "16000"}}
    return [
        _amount(_prices(currency_minor_unit=minor)),
        _amount(_prices(currency_minor_unit=minor, **in_range)),
    ]


# ---------------------------------------------------------------------------
# the function
# ---------------------------------------------------------------------------

ABOVE = {
    "7": 7,
    "8": 8,
    "10": 10,
    "400": 400,
    "text 7": "7",
    "text 400": "400",
    "fraction 7.0": 7.0,
}


@pytest.mark.parametrize("minor", list(ABOVE.values()), ids=list(ABOVE))
def test_a01_a_minor_unit_above_six_gives_no_amount(minor):
    got = _both(minor)
    assert got == [None, None], "no amount is asked, given: %r" % got


FAR_ABOVE = {
    "number": (7, FAR),
    "text": ("7", str(FAR)),
    "fraction": (7.0, float(FAR)),
    "text of 4000 nines": ("7", "9" * 4000),
}


@pytest.mark.parametrize("seven,far", list(FAR_ABOVE.values()), ids=list(FAR_ABOVE))
def test_a02_a_minor_unit_far_above_six_gives_no_amount(seven, far):
    for value in (seven, far):
        got = _both(value)
        assert got == [None, None], "no amount is asked, given: %r" % got


NO_WHOLE_NUMBER = {
    "infinite": float("inf"),
    "infinite below zero": float("-inf"),
    "not a number": float("nan"),
    "letters": "abc",
    "empty text": "",
    "list": [3],
    "below zero": -1,
}


@pytest.mark.parametrize(
    "minor", list(NO_WHOLE_NUMBER.values()), ids=list(NO_WHOLE_NUMBER)
)
def test_a03_a_minor_unit_that_is_no_whole_number_from_zero_gives_no_amount(minor):
    got = _both(minor)
    assert got == [None, None], "no amount is asked, given: %r" % got


TOO_LONG = {
    "text": {"price": LONG},
    "text with a minus": {"price": "-" + LONG},
    "number": {"price": int(LONG)},
    "minor unit null": {"price": LONG, "currency_minor_unit": None},
    "in the range": {"price": None, "price_range": {"min_amount": LONG}},
    "minor unit zero": {"price": LONG, "currency_minor_unit": 0},
}


@pytest.mark.parametrize("change", list(TOO_LONG.values()), ids=list(TOO_LONG))
def test_a04_an_amount_that_no_float_holds_is_no_amount(change):
    got = _amount(_prices(**change))
    assert got is None, "no amount is asked, given: %r" % got


ZERO_TO_SIX = [16000.0, 1600.0, 160.0, 16.0, 1.6, 0.16, 0.016]


@pytest.mark.parametrize("minor", range(7), ids=[str(n) for n in range(7)])
def test_c05_zero_to_six_give_the_amount_in_every_form(minor):
    want = [ZERO_TO_SIX[minor]] * 2
    arabic = chr(0x0660 + minor)
    for form in (
        minor,
        str(minor),
        " %d " % minor,
        arabic,
        "+%d" % minor,
        float(minor),
    ):
        got = _both(form)
        assert got == want, "for %a: %r is asked, given: %r" % (form, want, got)


# ---------------------------------------------------------------------------
# the search of the web service, and the reader
# ---------------------------------------------------------------------------

ODD = {
    "seven": {"currency_minor_unit": 7},
    "far above six": {"currency_minor_unit": FAR},
    "infinite": {"currency_minor_unit": float("inf")},
    "401 digits": {"price": LONG},
}


def _listing(change, number):
    return {
        "name": WANTED,
        "permalink": "https://%s/product/cedar-loom-%d" % (ONE, number),
        "is_in_stock": True,
        "brands": [{"name": "Testhouse"}],
        "prices": _prices(**change),
    }


def _search(monkeypatch, *listings):
    """The amount and the page that the search gives for a page of listings."""

    class Page:
        status_code = 200
        text = json.dumps(listings)

        def json(self):
            return json.loads(self.text)

    monkeypatch.delenv("ENABLE_LIVE_ROBOTS_REGISTRY", raising=False)
    monkeypatch.setattr(ws, "ENABLE_PAGE_SCRAPE", True)
    monkeypatch.setattr(ws.curl_requests, "get", lambda url, *a, **kw: Page())
    try:
        got = asyncio.run(
            ws.fetch_woocommerce_store_api_price(ONE, WANTED, "BHD", "fragrances")
        )
    except Exception as exc:
        return type(exc).__name__
    return got and (got["amount"], got["url"].rsplit("-", 1)[1])


@pytest.mark.parametrize("case", list(ODD))
def test_a06_the_search_answers_from_the_listing_that_has_an_amount(monkeypatch, case):
    if case == "far above six":
        got = _both(7)
        assert got == [None, None], "no amount is asked for seven, given: %r" % got
    odd, good = _listing(ODD[case], 0), _listing({"price": "17000"}, 1)
    got = [_search(monkeypatch, odd), _search(monkeypatch, odd, good)]
    want = [None, (17.0, "1")]
    assert got == want, "alone, then in front: %r is asked, given: %r" % (want, got)


ABSENT = object()
WORDS = {
    "number": 5,
    "list": ["BHD"],
    "object": {"BHD": 1},
    "true": True,
    "empty": "",
    "null": None,
    "absent": ABSENT,
    "zero": 0,
}


@pytest.mark.parametrize("word", list(WORDS.values()), ids=list(WORDS))
def test_a14_the_search_reads_the_currency_word_as_a_text(monkeypatch, word):
    odd, good = _listing({"currency_code": word}, 0), _listing({"price": "17000"}, 1)
    if word is ABSENT:
        del odd["prices"]["currency_code"]
    got = [_search(monkeypatch, odd), _search(monkeypatch, odd, good)]
    want = [None, (17.0, "1")]
    assert got == want, "alone, then in front: %r is asked, given: %r" % (want, got)


def test_c15_the_search_reads_a_currency_word_in_small_letters(monkeypatch):
    got = _search(monkeypatch, _listing({"currency_code": "bhd"}, 0))
    assert got == (16.0, "0"), "given: %r" % (got,)


def _night(monkeypatch, tmp_path, change):
    """Two shops read by the reader, ``change`` on the middle one of the first
    shop's three listings: (each shop's reason, the first shop's counts, the
    offer rows)."""
    common, fw = d09._mods()

    def goods(host, word, **more):
        prices = _prices(regular_price="16000", sale_price="16000", price_range=None)
        return d09._woo_product(
            name="Cedar %s EDP 100ml" % word.title(),
            brands=[{"name": "Testhouse"}],
            permalink="https://%s/product/cedar-%s" % (host, word),
            prices={**prices, **more},
        )

    pages = {
        ONE: [goods(ONE, "loom"), goods(ONE, "quill", **change), goods(ONE, "fern")],
        TWO: [goods(TWO, "loom")],
    }
    rig = d09.Rig(
        monkeypatch,
        common,
        merchants=[
            d09._merchant(host, mechanism="woo_store_json", rank=rank)
            for rank, host in enumerate(pages, 1)
        ],
        routes={
            "https://%s/wp-json" % host: d09._woo_page(page)
            for host, page in pages.items()
        },
    )
    path = tmp_path / "report.json"
    assert d09._run(fw, "apply", monkeypatch, ["--report", str(path)]) == 0
    reasons = [d09._host_report(path, host)["reason"] for host in pages]
    rows = [
        (
            row["merchant_id"].split(".")[0],
            row["canonical_url"].rsplit("-", 1)[1],
            row["list_vs_sale"],
            row["amount"],
        )
        for row in rig.client.rows("kb_offers")
    ]
    return reasons, d09._host_report(path, ONE)["counts"], sorted(rows)


OTHERS = [
    ("shop-one", "fern", "unknown", "16.000"),
    ("shop-one", "loom", "unknown", "16.000"),
    ("shop-two", "loom", "unknown", "16.000"),
]


@pytest.mark.parametrize("case", list(ODD))
def test_a07_the_reader_counts_the_listing_as_one_without_a_price(
    monkeypatch, tmp_path, case
):
    if case == "far above six":
        got = _both(7)
        assert got == [None, None], "no amount is asked for seven, given: %r" % got
    got = _night(monkeypatch, tmp_path, ODD[case])
    want = (["ok", "ok"], {"no_price": 1}, OTHERS)
    assert got == want, "given: %r" % (got,)


def test_a08_the_reader_writes_a_sale_price_without_a_list_price(monkeypatch, tmp_path):
    sale = {"price": "12000", "sale_price": "12000", "regular_price": LONG}
    reasons, _, rows = _night(monkeypatch, tmp_path, sale)
    want = sorted(OTHERS + [("shop-one", "quill", "unknown", "12.000")])
    assert (reasons, rows) == (["ok", "ok"], want), "given: %r" % ((reasons, rows),)


def test_c09_an_ordinary_sale_gives_the_sale_price_and_the_list_price(
    monkeypatch, tmp_path
):
    sale = {"price": "12000", "sale_price": "12000"}
    reasons, _, rows = _night(monkeypatch, tmp_path, sale)
    pair = [
        ("shop-one", "quill", "list", "16.000"),
        ("shop-one", "quill", "sale", "12.000"),
    ]
    want = sorted(OTHERS + pair)
    assert (reasons, rows) == (["ok", "ok"], want), "given: %r" % ((reasons, rows),)


# ---------------------------------------------------------------------------
# a fraction with a rest, a truth value
# ---------------------------------------------------------------------------

NO_MINOR_UNIT = {
    "2.7": 2.7,
    "6.9": 6.9,
    "0.5": 0.5,
    "minus 0.5": -0.5,
    "true": True,
    "false": False,
    "text 2.7": "2.7",
    "near three": 3.0000000001,
}


@pytest.mark.parametrize("minor", list(NO_MINOR_UNIT.values()), ids=list(NO_MINOR_UNIT))
def test_a10_a_fraction_with_a_rest_or_a_truth_value_gives_no_amount(minor):
    got = _both(minor)
    assert got == [None, None], "no amount is asked, given: %r" % got


# ---------------------------------------------------------------------------
# the amount itself, and an error of another kind
# ---------------------------------------------------------------------------

IN_FULL = {
    "five figures": ({"price": "12345", "currency_minor_unit": 6}, 0.012345),
    "one figure": ({"price": "3", "currency_minor_unit": 1}, 0.3),
    "312 digits": ({"price": "1" + "0" * 311}, 1e308),
    "null, BHD": ({"currency_minor_unit": None}, 16.0),
    "null, KWD": ({"currency_minor_unit": None, "currency_code": "KWD"}, 16.0),
    "null, OMR": ({"currency_minor_unit": None, "currency_code": "OMR"}, 16.0),
    "null, bhd": ({"currency_minor_unit": None, "currency_code": "bhd"}, 16.0),
    "null, AED": ({"currency_minor_unit": None, "currency_code": "AED"}, 160.0),
    "null, no word": ({"currency_minor_unit": None, "currency_code": None}, 160.0),
}


@pytest.mark.parametrize("change,want", list(IN_FULL.values()), ids=list(IN_FULL))
def test_c11_the_amount_is_given_in_full(change, want):
    got = _amount(_prices(**change))
    assert got == want, "%r is asked, given: %r" % (want, got)


class _Fault:
    def __str__(self):
        raise RuntimeError("a fault of the test")


def test_c12_an_error_of_another_kind_is_shown():
    got = _amount(_prices(price=_Fault()))
    assert got == "RuntimeError", "the error is asked, given: %r" % got


class _NoText:
    def __str__(self):
        raise RecursionError("no text")


def test_a13_an_amount_that_cannot_be_written_out_as_a_text_is_no_amount():
    got = _amount(_prices(price=_NoText()))
    assert got is None, "no amount is asked, given: %r" % got
