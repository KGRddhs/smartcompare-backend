"""D03b: the link path asks the one banned-host list.

An address on the list gets the address guard's own 400, before that guard and before the
credit. A redirect to one ends the read in both page loops, and the credit is given back
once. A picture on one is not handed on. No switch decides any of it.

The listed names are read from the list itself; every other host here is invented. The
harness is the link result file's (tests/test_inc_u1_link_result.py), imported by name. No
network, no database.
"""

from __future__ import annotations

import tests.test_inc_u1_link_result as u1  # noqa: I001  -- first: it imports the app first

import asyncio
import hashlib
import importlib
import json
from itertools import product
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from app.services import deny_hosts
from app.services import url_extraction_service as ues
from tests.test_inc_u1_link_result import _u1_env, client  # noqa: F401  -- the fixtures

LIST_SWITCH = "ENABLE_DATA_GUARDS_V2"
LISTED = deny_hosts.DENY_HOSTS[0]
LISTED_PICTURES = deny_hosts.DENY_HOSTS[-1]
NAME, _, SUFFIX = LISTED.partition(".")
LISTED_PAGE = "https://www.%s/p/item-1.html" % LISTED
LISTED_PICTURE = "https://%s/x/1.jpg" % LISTED_PICTURES
REFUSED = {
    "success": False,
    "error": "URL blocked by security policy",
    "code": "BAD_REQUEST",
}
# (link result, link mode 2)
STATES = {
    "base": (None, None),
    "link_result": ("true", None),
    "mode_2": (None, "true"),
    "both": ("true", "true"),
}


def _dots(number):
    return chr(number).join(("www", NAME, SUFFIX))


def _long(size):
    """A listed host with names in front of it: `size` characters, its last dot counted."""
    front = (("a" * 62 + ".") * 5)[len(LISTED) + 1 - size :]
    return front + LISTED + "."


# One listed host, written in several ways.
FORMS = {
    "plain": LISTED,
    "capitals": "WWW." + LISTED.upper(),
    "port": LISTED + ":443",
    "last_dot": LISTED + ".",
    "user_part": "shop-a.example@" + LISTED,
    "sub_host": "m." + LISTED,
    "other_suffix": NAME + ".example",
    "form_1": _dots(0x3002),
    "form_2": _dots(0xFF0E),
    "form_3": _dots(0xFF61),
    "form_4": NAME + chr(0x3002) + SUFFIX + ":443",
    "form_5": LISTED + chr(0x3002),
    "form_6": _long(254).replace(".", chr(0x3002)),
}
# Hosts that only look like it.
OTHERS = {
    "longer_name": "not" + LISTED,
    "as_a_sub_host": LISTED + ".shop-a.example",
    "with_a_hyphen": NAME + "-shop.example",
    "in_the_path": "shop-a.example/" + LISTED,
    "as_the_user_part": LISTED + "@shop-a.example",
    "letters_beyond_ascii": "caf" + chr(0xE9) + ".example",
}


def _full(monkeypatch, state="base", **kw):
    link_result, mode_2 = STATES[state]
    h = u1.H()
    return u1.full(monkeypatch, h, flag=link_result, v2=mode_2, **kw)


def _loops(monkeypatch, pages):
    """The page server and the recording address guard, without the route."""
    h = u1.H()
    u1._serve(monkeypatch, h, pages, default=u1.ok(u1.PAGE_A))
    u1._ssrf(monkeypatch, h)
    return h


def _body(response):
    return {k: v for k, v in response.json().items() if k != "request_id"}


def _asked(h):
    return [r["url"] for r in h.pages.requests]


def _untouched(h):
    """Nothing was looked up, read, charged, given back or written."""
    led = h.ledger
    seen = (h.ssrf_calls, _asked(h), h.cfu_calls, h.llm_calls)
    seen += (led.consumes, led.refunds, led.rows, led.saves)
    return all(part == [] for part in seen), seen


# ---- a pasted address ------------------------------------------------------------------------


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("verb", ["POST", "GET"])
@pytest.mark.parametrize("place", ["first", "second", "both"])
def test_a_listed_address_is_refused_first(
    monkeypatch, client, place, verb, state  # noqa: F811
):
    h = _full(monkeypatch, state, default=u1.ok(u1.PAGE_A))
    first = u1.URL1 if place == "second" else LISTED_PAGE
    second = u1.URL2 if place == "first" else LISTED_PAGE
    response = u1.call(client, first, second, verb)
    assert response.status_code == 400, response.text[:300]
    assert _body(response) == REFUSED
    clean, seen = _untouched(h)
    assert clean, seen


@pytest.mark.parametrize("value", [None, "", "false", "0", "off", "true", "1"])
def test_no_switch_decides(monkeypatch, client, value):  # noqa: F811
    h = _full(monkeypatch, default=u1.ok(u1.PAGE_A))
    u1.set_env(monkeypatch, LIST_SWITCH, value)
    response = u1.call(client, LISTED_PAGE, u1.URL2)
    assert (response.status_code, _body(response)) == (400, REFUSED)
    clean, seen = _untouched(h)
    assert clean, seen


@pytest.mark.parametrize("path", ["extract", "detect"])
@pytest.mark.parametrize("verb", ["POST", "GET"])
def test_the_single_address_verbs_refuse_it_too(
    monkeypatch, client, verb, path  # noqa: F811
):
    h = _full(monkeypatch, default=u1.ok(u1.PAGE_A))
    route = "/api/v1/url/" + path
    if verb == "GET":
        response = client.get(route, params={"url": LISTED_PAGE})
    else:
        response = client.post(route, json={"url": LISTED_PAGE})
    assert (response.status_code, _body(response)) == (400, REFUSED)
    clean, seen = _untouched(h)
    assert clean, seen


@pytest.mark.parametrize("form", sorted(FORMS))
def test_host_forms_read_as_one_host(monkeypatch, client, form):  # noqa: F811
    address = "https://%s/p/item-1.html" % FORMS[form]
    read = httpx.URL(address).raw_host.decode("ascii")
    assert deny_hosts.is_denied_host(read) is True, (
        "the table: the client reads %r" % read
    )
    assert deny_hosts.is_denied_host(FORMS[form].rpartition("@")[2]) is True
    assert deny_hosts.is_denied_url(address) is True
    h = _full(monkeypatch, default=u1.ok(u1.PAGE_A))
    response = u1.call(client, u1.URL1, address)
    assert (response.status_code, _body(response)) == (400, REFUSED)
    clean, seen = _untouched(h)
    assert clean, seen
    assert asyncio.run(ues.fetch_page(address)) is None
    assert (_asked(h), h.ssrf_calls) == ([], [])


@pytest.mark.parametrize("sign", [chr(9), chr(10), chr(13)])
@pytest.mark.parametrize("place", ["https:%s//", "https://%s", "https:/%s/"])
def test_a_tab_or_a_line_end_changes_nothing(
    monkeypatch, client, place, sign  # noqa: F811
):
    address = place % sign + LISTED + "/p/item-1.html"
    assert deny_hosts.is_denied_url(address) is True
    h = _full(monkeypatch, default=u1.ok(u1.PAGE_A))
    response = u1.call(client, u1.URL1, address)
    assert (response.status_code, _body(response)) == (400, REFUSED)
    clean, seen = _untouched(h)
    assert clean, seen


@pytest.mark.parametrize("suffix", [(0x0440, 0x0444), (0x4E2D, 0x56FD)])
def test_a_listed_name_under_another_suffix(suffix):
    host = LISTED + "." + "".join(map(chr, suffix))
    assert deny_hosts.is_denied_host(host) is True
    assert deny_hosts.is_denied_url("https://%s/p" % host) is True


DOTS = ["."] + [chr(code) for code in (0x3002, 0xFF0E, 0xFF61)]


def _bare_host_read(text):
    """The bare reading of a host: its end, or its registrable label."""
    host = deny_hosts.normalize_host(text)
    ends = any(host == d or host.endswith("." + d) for d in deny_hosts.DENY_HOSTS)
    return ends or deny_hosts._registrable_label(host) in deny_hosts.DENY_LABELS


def _bare_address_read(text):
    """The bare reading of an address: the host ``urlsplit`` gives."""
    text = text.strip()
    if "://" not in text and not text.startswith("//"):
        text = "//" + text
    return _bare_host_read(urlsplit(text).hostname or "")


def test_a_host_that_was_on_the_list_stays_on_it():
    """CONTROL: each listed host in the ways it could be written, each listed name under other
    suffixes, and 2,000 texts put together from parts and the four dots."""
    ways = ("%s", "www.%s", "m.%s", "a.b.%s", "%s.", "%s:443", " %s ")
    listed = [way % host for host in deny_hosts.DENY_HOSTS for way in ways]
    listed += [text.upper() for text in listed]
    suffixes = ("example", "xx", "com.xx", "co.xx")
    listed += [n + "." + s for n in sorted(deny_hosts.DENY_LABELS) for s in suffixes]
    assert [text for text in listed if not _bare_host_read(text)] == []
    parts = (NAME, "shop-a", "com", "xx", "x")
    texts = ["".join(bits) for bits in product(parts, DOTS, parts, DOTS, parts)]
    kept = listed + [text for text in texts if _bare_host_read(text)]
    assert len(texts) == 2000 and len(kept) > len(listed) + 100
    assert [text for text in kept if not deny_hosts.is_denied_host(text)] == []
    assert [t for t in kept if not deny_hosts.is_denied_url("https://%s/p" % t)] == []


def test_an_address_that_was_on_the_list_stays_on_it():
    """CONTROL: a tab or a line end at every place of three addresses."""
    whole = ["https://" + LISTED + ":443/p", "//" + LISTED + "/p", LISTED + "://x"]
    texts = [
        text[:at] + sign + text[at:]
        for text in whole
        for sign in (chr(9), chr(10), chr(13))
        for at in range(len(text) + 1)
    ]
    kept = [text for text in texts if _bare_address_read(text)]
    assert len(kept) > 100
    assert [text for text in kept if not deny_hosts.is_denied_url(text)] == []


@pytest.mark.parametrize("dot", DOTS, ids=lambda dot: "%04x" % ord(dot))
def test_an_ordinary_shop_is_not_on_the_list(dot):
    """CONTROL."""
    ways = ("%s", "www.%s", "m.%s", "%s.", "%s:443", " %s ")
    shops = ("shop-a.example", "shop-a.com.xx", "shop-a.co.xx", "perfume-notes.xx")
    texts = [(way % shop).replace(".", dot) for shop in shops for way in ways]
    texts += [text.upper() for text in texts]
    assert [text for text in texts if deny_hosts.is_denied_host(text)] == []
    assert [t for t in texts if deny_hosts.is_denied_url("https://%s/p" % t)] == []


@pytest.mark.parametrize("other", sorted(OTHERS))
def test_other_hosts_are_read_as_before(monkeypatch, client, other):  # noqa: F811
    address = "https://%s/p/item-1.html" % OTHERS[other]
    assert deny_hosts.is_denied_url(address) is False
    h = _full(monkeypatch, default=u1.ok(u1.PAGE_A))
    response = u1.call(client, address, u1.URL2)
    assert response.status_code == 200, response.text[:300]
    assert address in h.ssrf_calls and u1.URL2 in h.ssrf_calls
    assert len(h.pages.requests) == 2
    assert (len(h.ledger.consumes), h.ledger.refunds) == (1, [])


@pytest.mark.parametrize(
    "value",
    [
        None,
        7,
        b"x",
        "",
        " ",
        ".",
        "..",
        chr(0x3002),
        chr(0x3002) * 3,
        chr(0xD800) + ".example",
    ]
    + [chr(0xE9) * 70 + ".example", (chr(0xE9) + ".") * 400 + "example"],
)
def test_a_value_that_is_no_host_is_not_on_the_list(value):
    assert deny_hosts.is_denied_host(value) is False
    assert deny_hosts.is_denied_url(value) is False


# ---- the further hosts of the list -------------------------------------------------------------

FURTHER = getattr(deny_hosts, "CLOSED_HOSTS", ())
BACKSLASH = chr(92)


def _further(number):
    assert len(FURTHER) == 19
    return FURTHER[number]


def test_the_further_hosts_are_pinned():
    """Bare hosts, each once, none of them on the first list; an entry comes or goes only
    together with this row."""
    seen = hashlib.sha256(chr(10).join(FURTHER).encode("ascii")).hexdigest()
    assert (len(FURTHER), seen) == (
        19,
        "ae64a82dddd70a1ecfa6a4455025570f2bcb9a586df7b96609f83d7ba13775a3",
    )
    assert [host for host in FURTHER if host != deny_hosts.normalize_host(host)] == []
    assert len(set(FURTHER) - set(deny_hosts.DENY_HOSTS)) == 19


@pytest.mark.parametrize("job", ["robots", "feedwalker", "pdpdiscovery", "kbenrich"])
def test_the_deploy_file_of_the_job_names_the_list(job):
    root = Path(deny_hosts.__file__).resolve().parents[2]
    deploy = json.loads((root / ("railway.%s.json" % job)).read_text(encoding="utf-8"))
    watched = deploy["build"]["watchPatterns"]
    assert watched.count("app/services/deny_hosts.py") == 1


@pytest.mark.parametrize("number", range(19))
@pytest.mark.parametrize("job", ["d09_feed_walker", "d11_pdp_discovery"])
def test_a_job_leaves_a_further_host_out_by_the_list_itself(job, number):
    """The stored row is live and holds no denial; the shop beside it is read as before."""
    rig = importlib.import_module("tests.test_s81_" + job)
    common, reader = rig._mods()
    hosts = [_further(number), "shop-a.example"]
    rows = [rig._merchant(host) for host in hosts]
    assert [(row["status"], row["deny"]) for row in rows] == [("live", False)] * 2
    picked = reader.select_hosts(rows)
    picked = [found[0] if isinstance(found, tuple) else found for found in picked]
    assert [row["host"] for row in picked] == hosts[1:]
    gates = [
        common.url_gate(row, "https://%s/p/item-1.html" % row["host"], rig.NOW)
        for row in rows
    ]
    assert gates == ["denied", None]


@pytest.mark.parametrize("number", range(19))
def test_a_further_host_is_refused_first(monkeypatch, client, number):  # noqa: F811
    address = "https://www.%s/p/item-1.html" % _further(number)
    h = _full(monkeypatch, default=u1.ok(u1.PAGE_A))
    response = u1.call(client, u1.URL1, address)
    assert (response.status_code, _body(response)) == (400, REFUSED)
    clean, seen = _untouched(h)
    assert clean, seen


@pytest.mark.parametrize("number", range(19))
def test_a_further_host_is_one_host_in_every_form(number):
    host = _further(number)
    forms = [host, "www." + host, "m." + host, host.upper(), host + ".", host + ":443"]
    forms += [host.replace(".", dot) for dot in DOTS]
    assert [form for form in forms if not deny_hosts.is_denied_host(form)] == []
    texts = ["https://%s/p" % form for form in forms]
    texts += ["https://" + host + BACKSLASH + "@cdn.shop-a.example/x.jpg"]
    texts += ["https://[@%s/1.jpg" % host.replace(".", dot) for dot in DOTS]
    texts += [
        "https://[@%s/1.jpg" % form
        for form in (host.upper(), host + ".", host + ":443")
    ]
    texts += ["https://" + host + "." + BACKSLASH + "@cdn.shop-a.example/x.jpg"]
    assert [text for text in texts if not deny_hosts.is_denied_url(text)] == []
    assert deny_hosts.kb_source_allowed(texts[0]) is False


def test_only_the_further_host_itself_is_on_the_list():
    """CONTROL: not a longer name, not its parent, not its name under another suffix, and
    not a source by its name alone."""
    open_hosts, open_texts = [], []
    for host in FURTHER:
        name = deny_hosts._registrable_label(host)
        longer = ["not" + host, "not-" + host, host + ".shop-a.example"]
        parent = [host.partition(".")[2]] if host.count(".") > 1 else []
        open_hosts += longer + parent + [name, name + ".example", "a." + name + ".xx"]
        open_texts += ["https://shop-a.example/" + host, name]
        open_texts += ["https://[@" + text + "/1.jpg" for text in longer]
        open_texts += ["https://" + longer[2] + BACKSLASH + "x/1.jpg"]
        open_texts += ["https://[@" + name + ".example/1.jpg"]
        open_texts += ["https://[@" + host.replace(".", "x") + "/1.jpg"]
    texts = ["https://%s/p" % host for host in open_hosts] + open_texts
    assert [host for host in open_hosts if deny_hosts.is_denied_host(host)] == []
    assert [text for text in texts if deny_hosts.is_denied_url(text)] == []
    assert [text for text in open_texts if deny_hosts.is_denied_source(text)] == []


@pytest.mark.parametrize("number", [0, 18])
def test_the_loops_and_the_picture_ask_the_further_hosts_too(monkeypatch, number):
    address = "https://%s/x/1.jpg" % _further(number)
    h = _loops(monkeypatch, {START: u1.redirect(address)})
    assert asyncio.run(ues.fetch_page(START)) is None
    assert asyncio.run(ues._fetch_page_v2(START))["outcome"] == "blocked"
    assert _asked(h) == [START, START]
    assert ues.normalize_image_url([address, PICTURE], START) == PICTURE
    raw = {"title": "Velgora Night", "image_url": address}
    product = ues.normalize_product_data(raw, {"name": "Shop A"}, START)
    assert product["image_url"] is None


# ---- a redirect ------------------------------------------------------------------------------

START = "https://shop-a.example/p/start"
STEP = "https://shop-b.example/p/step"
STEPS = [START, STEP] + ["https://shop-%s.example/p/step" % x for x in "cde"]
TARGETS = {
    "whole": LISTED_PAGE,
    "same_scheme": "//%s/p/item-1.html" % LISTED,
    "plain_http": "http://%s/p/item-1.html" % LISTED,
    "form_1": ("https://%s/p/item-1.html" % FORMS["form_1"]).encode("utf-8"),
}


def _chain(hops, target):
    """`hops` pages, each sending on to the next one, the last one to the target."""
    asked = STEPS[:hops]
    targets = asked[1:] + [TARGETS[target]]
    return asked, {
        page: u1.redirect(to) for page, to in zip(asked, targets, strict=True)
    }


@pytest.mark.parametrize("target", sorted(TARGETS))
@pytest.mark.parametrize("hops", [1, 2, 4, 5])
def test_the_first_loop_stops_at_a_listed_host(monkeypatch, hops, target):
    asked, pages = _chain(hops, target)
    h = _loops(monkeypatch, pages)
    assert asyncio.run(ues.fetch_page(START)) is None
    assert (_asked(h), h.ssrf_calls) == (asked, asked)


@pytest.mark.parametrize("target", sorted(TARGETS))
@pytest.mark.parametrize("hops", [1, 2, 4, 5])
@pytest.mark.parametrize("link_result", [False, True])
def test_the_second_loop_stops_at_a_listed_host(monkeypatch, link_result, hops, target):
    asked, pages = _chain(hops, target)
    h = _loops(monkeypatch, pages)
    out = asyncio.run(ues._fetch_page_v2(START, link_result=link_result))
    assert (out["outcome"], out["text"], out["final_url"]) == (
        "blocked",
        None,
        asked[-1],
    )
    assert (_asked(h), h.ssrf_calls) == (asked, asked)


def test_the_loops_do_not_start_at_a_listed_host(monkeypatch):
    h = _loops(monkeypatch, {})
    assert asyncio.run(ues.fetch_page(LISTED_PAGE)) is None
    for link_result in (False, True):
        out = asyncio.run(ues._fetch_page_v2(LISTED_PAGE, link_result=link_result))
        assert (out["outcome"], out["text"]) == ("blocked", None)
    assert (_asked(h), h.ssrf_calls) == ([], [])


def test_a_redirect_to_another_host_is_followed_as_before(monkeypatch):
    h = _loops(monkeypatch, {START: u1.redirect(STEP)})
    assert asyncio.run(ues.fetch_page(START)) == u1.PAGE_A
    out = asyncio.run(ues._fetch_page_v2(START))
    assert (out["outcome"], out["text"], out["final_url"]) == ("ok", u1.PAGE_A, STEP)
    assert _asked(h) == [START, STEP] * 2


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("side", [0, 1])
def test_a_redirect_to_a_listed_host_gives_the_credit_back_once(
    monkeypatch,
    client,  # noqa: F811
    side,
    state,
):
    pages = {u1.URL1: u1.ok(u1.PAGE_A), u1.URL2: u1.ok(u1.PAGE_B)}
    pages[(u1.URL1, u1.URL2)[side]] = u1.redirect(LISTED_PAGE)
    h = _full(monkeypatch, state, pages=pages, default=u1.ok(u1.PAGE_A))
    response = u1.call(client)
    assert response.status_code == 400, response.text[:300]
    body = _body(response)
    if state == "base":
        assert body["error"] == "Could not extract both products", body
    else:
        assert (body["code"], body["error"]) == ("STORE_UNREADABLE", u1.SU_MSG), body
    assert sorted(_asked(h)) == sorted([u1.URL1, u1.URL2])
    led = h.ledger
    assert (len(led.consumes), len(led.refunds)) == (1, 1)
    assert (led.saves, led.lifetime) == ([], [])


# ---- a picture -------------------------------------------------------------------------------

PICTURE = "https://cdn.shop-a.example/a.jpg"
PICTURE_2 = "https://cdn.shop-a.example/b.jpg"
# A picture address with a backslash before the user part's end.
TWO_WAYS = "https://" + LISTED_PICTURES + chr(92) + "@cdn.shop-a.example/x.jpg"


@pytest.mark.parametrize(
    "value, want",
    [
        (LISTED_PICTURE, None),
        ("//%s/x/1.jpg" % LISTED_PICTURES, None),
        ({"url": LISTED_PICTURE}, None),
        ([LISTED_PICTURE, PICTURE], PICTURE),
        ([TWO_WAYS, PICTURE], PICTURE),
        ([LISTED_PICTURE], None),
        (PICTURE, PICTURE),
        (
            "/img/%s/a.jpg" % LISTED_PICTURES,
            "https://shop-a.example/img/%s/a.jpg" % LISTED_PICTURES,
        ),
    ],
)
def test_a_listed_picture_is_passed_over(value, want):
    assert ues.normalize_image_url(value, START) == want


@pytest.mark.parametrize(
    "value, want, shown",
    [
        (LISTED_PICTURE, None, None),
        ("//%s/1.jpg" % LISTED_PICTURES, None, None),
        ({"url": LISTED_PICTURE}, None, None),
        (TWO_WAYS, None, None),
        ([LISTED_PICTURE], None, None),
        ("http://%s/1.jpg" % LISTED_PICTURES, None, None),
        ("https://[@%s/1.jpg" % LISTED_PICTURES, None, None),
        ([PICTURE, LISTED_PICTURE], [PICTURE], PICTURE),
        (
            [{"url": LISTED_PICTURE}, "/b.jpg"],
            ["/b.jpg"],
            "https://shop-a.example/b.jpg",
        ),
        ([PICTURE_2, PICTURE, LISTED_PICTURE], [PICTURE_2, PICTURE], PICTURE_2),
        ([PICTURE, [PICTURE_2, LISTED_PICTURE]], [PICTURE], PICTURE),
        ([PICTURE] * 60 + [LISTED_PICTURE], [PICTURE] * 50, PICTURE),
    ],
)
def test_a_listed_picture_is_not_handed_on(value, want, shown):
    raw = {"title": "Velgora Night", "image_url": value}
    product = ues.normalize_product_data(raw, {"name": "Shop A"}, START)
    assert product["image_url"] == want
    # The one picture the link result makes of it.
    assert ues.normalize_image_url(product["image_url"], START) == shown


@pytest.mark.parametrize(
    "value",
    [
        PICTURE,
        [],
        [PICTURE, "/b.jpg"],
        [PICTURE] * 50,
        {"url": PICTURE},
        "/img/%s/a.jpg" % LISTED_PICTURES,
        "%s/a.jpg" % LISTED_PICTURES,
        None,
        7,
        "http://[x",
    ],
)
def test_every_other_picture_value_stays_as_it_came(value):
    raw = {"title": "Velgora Night", "image_url": value}
    product = ues.normalize_product_data(raw, {"name": "Shop A"}, START)
    assert product["image_url"] is value


@pytest.mark.parametrize("state", sorted(STATES))
def test_a_page_with_a_listed_picture_keeps_all_but_the_picture(
    monkeypatch, client, state  # noqa: F811
):
    def cards(image):
        page = u1.page(
            "Velgora Night | Shop A",
            [
                u1.node(
                    "Velgora Night Eau de Parfum 100ml",
                    brand="Velgora",
                    price="30.000",
                    currency="BHD",
                    image=image,
                )
            ],
        )
        pages = {u1.URL1: u1.ok(page), u1.URL2: u1.ok(u1.PAGE_B)}
        _full(monkeypatch, state, pages=pages)
        return u1.products_of(u1.call(client))[1]

    listed, plain = cards(LISTED_PICTURE), cards(PICTURE)
    assert (listed[0]["image_url"], plain[0]["image_url"]) == (None, PICTURE)
    assert listed[1]["image_url"] == plain[1]["image_url"] is not None
    assert [dict(p, image_url=0) for p in listed] == [
        dict(p, image_url=0) for p in plain
    ]
