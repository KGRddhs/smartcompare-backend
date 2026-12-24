"""LINK-STORE: one short form of a web address.

The scheme, the host, an explicit port and the path: that is what the saved row of a link
comparison and its run record hold of the two addresses. The answer to the one who asked keeps
them as they were given, and a comparison without an address stays as it is.

Invented hosts and names. The link rig is the link result file's
(tests/test_inc_u1_link_result.py), imported by name. No network, no database.
"""

from __future__ import annotations

import tests.test_inc_u1_link_result as u1  # noqa: I001  -- first: it imports the app first

import copy
import json
from collections import namedtuple
from urllib.parse import urlsplit

import pytest

from app.api import url_routes
from tests.test_inc_u1_link_result import _u1_env, client  # noqa: F401  -- the fixtures

# (link result, link mode 2)
STATES = {
    "base": (None, None),
    "link_result": ("true", None),
    "mode_2": (None, "true"),
    "both": ("true", "true"),
}
SHORT = ("https://shop-a.example/p/alpha", "https://shop-b.example/p/beta")
WITH_PORT = ("https://www.shop-a.example:8443/p/alpha", "https://shop-b.example/p/beta")
# The two addresses as they were given, and their short forms. Each added part holds the word
# "xtail", and nothing else does.
PAIRS = {
    "query": (
        (SHORT[0] + "?ref=xtail1&size=xtail2", SHORT[1] + "?variant=xtail3"),
        SHORT,
    ),
    "fragment": ((SHORT[0] + "#xtail1", SHORT[1] + "#xtail2"), SHORT),
    "user_part": (
        ("https://xtail1:xtail2@shop-a.example/p/alpha", SHORT[1] + "?x=xtail3"),
        SHORT,
    ),
    "every_part": (
        (
            "https://Xtail1:Xtail2@www.shop-a.example:8443/p/alpha?x=xtail3#xtail4",
            SHORT[1] + "?x=xtail5",
        ),
        WITH_PORT,
    ),
}
PLAIN = {"short": SHORT, "with_a_port": WITH_PORT}


def _need(name):
    from importlib import import_module, util

    assert util.find_spec("app.services.link_address"), "no app.services.link_address"
    function = getattr(import_module("app.services.link_address"), name, None)
    assert callable(function), name
    return function


def _text(value):
    return json.dumps(value, sort_keys=True).lower()


class _ByPath(dict):
    """The page of a request by its path, whatever else the address holds."""

    def get(self, url, default=None):
        return super().get(urlsplit(url).path, default)


def _compare(
    monkeypatch, client, pair, state="base", verb="POST", pages=()  # noqa: F811
):
    link_result, mode_2 = STATES[state]
    h = u1.full(monkeypatch, u1.H(), flag=link_result, v2=mode_2, default=None)
    h.pages.pages = _ByPath({"/p/alpha": u1.ok(u1.PAGE_A), "/p/beta": u1.ok(u1.PAGE_B)})
    h.pages.pages.update(pages)
    response = u1.call(client, pair[0], pair[1], verb)
    assert response.status_code == 200, (response.status_code, response.text[:300])
    assert len(h.ledger.saves) == 1, h.ledger.saves
    return response.json(), h.ledger.saves[0], h


def _link_answer(pair):
    products = [
        {
            "name": "Velgora %s" % word,
            "price": {"amount": 30.5, "retailer": "Shop", "url": address},
            "source_url": address,
            "image_url": "https://cdn.shop-a.example/x.jpg?w=200",
            "retailer": {"name": "Shop", "domain": "shop.example"},
        }
        for word, address in zip(("Night", "Day"), pair, strict=True)
    ]
    return {
        "success": True,
        "products": products,
        "comparison": {"winner_index": 1, "winner_reason": "See %s." % pair[1]},
        "winner_index": 1,
        "source_urls": list(pair),
        "metadata": {"query": "Velgora Night vs Velgora Day", "input_type": "url"},
    }


def _text_answer():
    """A comparison asked in words: its shops' addresses were found, not given."""
    return {
        "success": True,
        "products": [
            {
                "name": "Velgora %s" % word,
                "price": {"amount": 30.5, "url": SHORT[0] + "?variant=" + word},
                "sources": [{"name": "Shop", "url": SHORT[1] + "?page=" + word}],
            }
            for word in ("Night", "Day")
        ],
        "winner_index": 0,
    }


# ---- the saved row ---------------------------------------------------------------------------


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("verb", ["POST", "GET"])
@pytest.mark.parametrize("name", sorted(PAIRS))
def test_the_saved_row_holds_the_short_form(
    monkeypatch, client, name, verb, state  # noqa: F811
):
    given, short = PAIRS[name]
    answer, saved, _h = _compare(monkeypatch, client, given, state, verb)
    assert "xtail" not in _text(saved["query"]) + _text(saved["full_response"])
    assert saved["query"] == "%s vs %s" % short
    assert saved["full_response"]["source_urls"] == list(short)
    for product, address in zip(saved["full_response"]["products"], short, strict=True):
        assert (product["source_url"], product["price"]["url"]) == (address, address)
    # The answer itself holds the two addresses as they were given.
    assert answer["source_urls"] == list(given)
    assert [p["source_url"] for p in answer["products"]] == list(given)


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("name", sorted(PAIRS))
def test_the_row_is_the_one_of_the_short_addresses(
    monkeypatch, client, name, state  # noqa: F811
):
    """Everything but the two addresses is saved as it was delivered: the row equals the row
    of the same comparison asked with the two short addresses."""
    given, short = PAIRS[name]
    _answer, saved, _h = _compare(monkeypatch, client, given, state)
    _answer, wanted, _h = _compare(monkeypatch, client, short, state)
    assert saved["full_response"] == wanted["full_response"]
    assert (saved["query"], saved["input_type"]) == (wanted["query"], "url")


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("name", sorted(PLAIN))
def test_a_short_address_is_saved_as_it_came(
    monkeypatch, client, name, state  # noqa: F811
):
    """CONTROL: the saved answer is the delivered one."""
    given = PLAIN[name]
    answer, saved, _h = _compare(monkeypatch, client, given, state)
    delivered = {key: answer[key] for key in saved["full_response"]}
    assert _text(saved["full_response"]) == _text(delivered)
    assert saved["query"] == "%s vs %s" % given


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("name", sorted(PAIRS) + sorted(PLAIN))
def test_the_run_record_is_made_of_the_saved_answer(
    monkeypatch, client, name, state  # noqa: F811
):
    given = PAIRS[name][0] if name in PAIRS else PLAIN[name]
    records = []
    monkeypatch.setattr(
        url_routes._compare_runs,
        "record_compare_run",
        lambda answer, kind, **_other: records.append((answer, kind)),
    )
    _answer, saved, _h = _compare(monkeypatch, client, given, state)
    ((recorded, kind),) = records
    assert (recorded, kind) == (saved["full_response"], "url")
    assert "xtail" not in _text(recorded)


# Where the page of the first address stands after all, and how it names its picture.
PLACES = {
    "a_language": "/en/p/alpha",
    "with_the_query": "/en/p/alpha?ref=xtail1&size=xtail2",
    "with_more": "https://www.shop-a.example/en/p/alpha?ref=xtail1&size=xtail2&c=BH",
}
PICTURES = {
    "a_path": ("/i/alpha.jpg?w=200", "/i/alpha.jpg?w=200"),
    "a_place_on_the_page": ({"@id": "#main"}, "/en/p/alpha"),
}


@pytest.mark.parametrize("state", ["link_result", "mode_2", "both"])
@pytest.mark.parametrize("picture", sorted(PICTURES))
@pytest.mark.parametrize("place", sorted(PLACES))
def test_a_page_that_stands_elsewhere_is_saved_the_same_way(
    monkeypatch, client, place, picture, state  # noqa: F811
):
    named, wanted = PICTURES[picture]
    if (place, picture) == ("a_language", "a_place_on_the_page"):
        wanted += "#main"  # nothing of the given address is in it: it stays as it is
    tail = "?ref=xtail1&size=xtail2"
    given = ("https://xtail3%40x:xtail4@shop-a.example/p/alpha" + tail, SHORT[1])
    body = u1.page(
        "Alpha",
        [u1.node("Alpha Eau de Parfum", price="30.000", currency="BHD", image=named)],
    )
    pages = {"/p/alpha": u1.redirect(PLACES[place]), "/en/p/alpha": u1.ok(body)}
    answer, saved, _h = _compare(monkeypatch, client, given, state, pages=pages)
    assert answer["products"][0]["source_url"] == given[0]
    assert "xtail" not in _text(saved["query"]) + _text(saved["full_response"])
    host = "https://www." if PLACES[place].startswith("https") else "https://"
    assert saved["full_response"]["products"][0]["image_url"] == (
        host + "shop-a.example" + wanted
    )


# ---- the form itself -----------------------------------------------------------------------------

FORMS = {
    "https://shop-a.example/p/x?a=1#b": "https://shop-a.example/p/x",
    "https://shop-a.example/p/x": "https://shop-a.example/p/x",
    "https://shop-a.example": "https://shop-a.example",
    "https://shop-a.example/?": "https://shop-a.example/",
    "http://me@shop-a.example:81/p?a=1": "http://shop-a.example:81/p",
    "https://a:b@c@shop-a.example/p": "https://shop-a.example/p",
    "https://shop-a.example/p/caf%C3%A9%20x?a": "https://shop-a.example/p/caf%C3%A9%20x",
    "https://caf"
    + chr(0xE9)
    + ".example/p?a": "https://caf"
    + chr(0xE9)
    + ".example/p",
    "https://[2001:db8::1]:443/p?a": "https://[2001:db8::1]:443/p",
    "https://shop-a.example:port/p?a=1": "",
    "http://[::1": "",
    "shop-a.example/p?a=1": "",
    "//shop-a.example/p?a=1": "",
    "https://?a=1": "",
    "": "",
}


@pytest.mark.parametrize("address", sorted(FORMS))
def test_the_short_form_of_an_address(address):
    short = _need("short_address")
    assert short(address) == FORMS[address]
    assert short(short(address)) == short(address)
    assert url_routes._url_log_query(address, SHORT[0] + "?a") == "%s vs %s" % (
        FORMS[address],
        SHORT[0],
    )


@pytest.mark.parametrize("value", [None, 7, b"https://shop-a.example/p?a=1", ["x"], {}])
def test_the_short_form_of_no_address(value):
    assert _need("short_address")(value) == ""


def test_an_address_is_found_wherever_it_stands():
    given = [
        SHORT[0] + "?a=1",
        SHORT[0] + "?a=1(2)&b=3",
        SHORT[1] + "?to=" + SHORT[0] + "?a=1",
    ]
    value = {
        "one": given[0],
        "in_a_text": "from %s, %s and %s" % tuple(given),
        "deep": [{"x": ({"y": given[2]},)}, given[1], 3, None, True, 1.5],
        "as_it_was": SHORT[1] + "?a=1",
    }
    kept = copy.deepcopy(value)
    for order in (given, given[::-1]):
        assert _need("with_short_addresses")(value, order) == {
            "one": SHORT[0],
            "in_a_text": "from %s, %s and %s" % (SHORT[0], SHORT[0], SHORT[1]),
            "deep": [{"x": ({"y": SHORT[1]},)}, SHORT[0], 3, None, True, 1.5],
            "as_it_was": SHORT[1] + "?a=1",
        }
    assert value == kept


def test_a_tuple_of_any_kind_comes_back_as_a_tuple():
    given, pair = SHORT[0] + "?a=1", namedtuple("Pair", "address count")
    short = _need("with_short_addresses")({"x": pair(given, 1)}, (given,))["x"]
    assert (type(short), short) == (tuple, (SHORT[0], 1))


# Behind a given address in a text: what ends it, and what makes it another address.
ENDS = ["", " ", ". Next", ", next", ")", '"', "'", ">", "]", "...", "!", "?\n", " 12"]
GOES_ON = [
    "2",
    chr(0x639),
    ".5",
    "/x",
    "-b",
    "_b",
    "%20",
    "=",
    "+1",
    ",2",
    ";b",
    ":1",
    "~x",
    "@x",
    "$1",
    "*",
    "!x",
    "?b=2",
    "..x",
]


@pytest.mark.parametrize("behind", ENDS)
def test_an_address_ends_where_the_text_goes_on(behind):
    given, short = SHORT[0] + "?a=1", _need("with_short_addresses")
    assert short("See " + given + behind, (given,)) == "See " + SHORT[0] + behind


@pytest.mark.parametrize("behind", GOES_ON)
def test_a_longer_address_is_another_one(behind):
    """CONTROL: an address that was found, not given, stays whole."""
    given, value = SHORT[0] + "?a=1", ["See " + SHORT[0] + "?a=1" + behind]
    assert _need("with_short_addresses")(value, (given,)) is value


# More of the query string or a place on the page: it goes with the rest.
REST = ["#top", "#", "#a.b", "&b=2", "&amp;b=2", "&b=(2)x#y", "&"]


@pytest.mark.parametrize("behind", ["", ". Next", ") and", '">x</a>', " 12"])
@pytest.mark.parametrize("rest", REST)
def test_the_whole_query_goes(rest, behind):
    given, short = SHORT[0] + "?a=1", _need("with_short_addresses")
    assert short("See " + given + rest + behind, (given,)) == "See " + SHORT[0] + behind


# An address with every part, and the same page and shop written another way.
FULL = "https://u+1@x:v@Shop-A.example:443/p/alpha?a=1"
WRITINGS = {
    "https://shop-a.example/p/alpha?a=1": "https://shop-a.example/p/alpha",
    "http://www.shop-a.example/en/p/alpha?a=1": "http://www.shop-a.example/en/p/alpha",
    "https://u+1%40x:%76@shop-a.example/i/1.jpg?w=2": "https://shop-a.example/i/1.jpg?w=2",
    "//u+1@x:v@Shop-A.example/": "//Shop-A.example/",
    "u+1@x:v@Shop-A.example:443": "Shop-A.example:443",
    "u+1@x:v@shop-a.example:443/x": "shop-a.example:443/x",
}
# CONTROL: addresses and names beside it.
OTHERS = [
    "https://shop-a.example/i.php?a=1",
    "https://shop-a.example/p/ALPHA?a=1",
    "https://shop-a.example/@u:v/p?to=x@y",
    "https://shop-a.example or u@shop-a.example",
] + [sign + "u+1@x:v@shop-a.example:443" for sign in "x.%+-"]


@pytest.mark.parametrize("written", sorted(WRITINGS))
def test_the_same_page_in_another_writing(written):
    short = _need("with_short_addresses")
    assert short(["See " + written], (FULL,)) == ["See " + WRITINGS[written]]


@pytest.mark.parametrize("other", OTHERS)
def test_an_address_beside_it_stays(other):
    value = ["See " + other]
    assert _need("with_short_addresses")(value, (FULL,)) is value


def test_a_question_behind_an_address_stays():
    """CONTROL: the given one has a place on the page and no query string."""
    value = ["Is it %s? Yes." % SHORT[0]]
    assert _need("with_short_addresses")(value, (SHORT[0] + "#top",)) is value


def test_a_page_without_a_path():
    given, short = "https://shop-a.example?a=1", _need("with_short_addresses")
    value = [given, "https://shop-a.example/?a=1#top", SHORT[0] + "?a=1"]
    assert short(value, (given,)) == [
        "https://shop-a.example",
        "https://shop-a.example/",
        SHORT[0] + "?a=1",
    ]


@pytest.mark.parametrize(
    "addresses",
    [(), (None, 7, ""), ("a", "b", " "), SHORT, (SHORT[0] + "?none=1",)],
)
def test_what_holds_none_of_them_is_the_same_object(addresses):
    """CONTROL: also a value that is no address changes nothing."""
    for value in (_link_answer(SHORT), _text_answer(), "a b", None, 7, [], {}):
        assert _need("with_short_addresses")(value, addresses) is value
