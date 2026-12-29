"""INC-SH1d NAMED-READ-ADDRESS: the list and the currency are asked where the record stands.

With ``ENABLE_SHOPIFY_NAMED_LIVE_READ`` ON (default OFF, read per call) the Shopify
catalog read and the currency probe ask the address the shop's stored robots record
was made for, when that is the shop's own address, with or without ``www.``. Every
other record is refused as before, and an answer is never followed by a second try at
the other address. With the switch OFF both requests are as before.

RED rows (``test_red_*``) fail at base on an AssertionError only; PIN rows
(``test_pin_*``) pass at base and after. The harness (a recorder in place of
``curl_cffi.requests.get``, the memo of the records, the cache seams, the log) is the
one of tests/test_inc_sh1_shopify_named_live_read.py. Synthetic ``*.test`` hosts only;
no network; pure ASCII.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests import test_inc_sh1_shopify_named_live_read as sh1

_env, h = sh1._env, sh1.h

BARE = "https://" + sh1.HOST_A
WWW = "https://www." + sh1.HOST_A
CAT_WWW = WWW + "/products.json?limit=250"
META_WWW = WWW + "/meta.json"
NAMED = sh1._named_kw(5)
TITLE = "Synthetic Oud Eau de Parfum 100ml"
STOCK = {
    "products": [
        {
            "id": 1,
            "title": TITLE,
            "handle": "synthetic-oud",
            "variants": [{"title": "100ml", "price": "25.000", "available": True}],
        }
    ]
}
both_gates = pytest.mark.parametrize("d14", sh1.D14_STATES, ids=sh1.D14_IDS)


def _record(origin=WWW, **more):
    row = sh1._row(sh1.HOST_A, **more)
    row["robots"]["origin"] = origin
    return row


def _shop(base, catalog=None):
    """The answers of a shop that lives at ``base``."""
    text = sh1.CAT_TEXT if catalog is None else sh1.json.dumps(catalog)
    return {
        base + "/products.json?limit=250": sh1._Resp(200, text, sh1.JSON_TYPE),
        base + "/meta.json": sh1._Resp(200, sh1.META_BHD),
    }


def _read(h, make, script):
    sh1._reset(h)
    h.transport.script = dict(script)
    return sh1._run(make)


def _urls(h):
    return [call[1] for call in h.transport.calls]


def _skips(h):
    """The reasons of the skip lines, of either gate."""
    lines = h.logs.live() + h.logs.of(sh1.LR_LOG)
    return [line.rsplit("reason=", 1)[1] for line in lines if " skip " in line]


# ---------------------------------------------------------------------------
# the record's own address
# ---------------------------------------------------------------------------


@both_gates
@pytest.mark.parametrize("spelled", [sh1.HOST_A, " www." + sh1.HOST_A.upper()])
def test_red_the_list_and_the_currency_go_to_the_records_address(h, spelled, d14):
    sh1._on_config(h, d14, [_record()])
    got = _read(h, lambda: h.ps._fetch_shopify_catalog(spelled), _shop(WWW))
    assert h.transport.calls == [
        ["get", CAT_WWW, NAMED],
        ["get", META_WWW, NAMED],
    ], h.transport.calls
    assert got == sh1.CAT_OK
    assert h.cache.reads == [sh1.KEY_A]
    assert h.cache.writes == [[sh1.KEY_A, sh1.CAT_OK, 21600]]
    assert h.logs.rows == [] and h.emitter == []


@both_gates
def test_red_the_currency_alone(h, d14):
    sh1._on_config(h, d14, [_record()])
    got = _read(h, lambda: h.ps._fetch_shopify_currency(sh1.HOST_A), _shop(WWW))
    assert h.transport.calls == [["get", META_WWW, NAMED]], h.transport.calls
    assert got == "BHD"


@both_gates
def test_red_the_price_is_the_one_of_a_shop_without_www(h, d14):
    h.mp.setattr(h.ps, "ENABLE_PAGE_SCRAPE", True)
    prices = []
    for base in (BARE, WWW):
        sh1._on_config(h, d14, [_record(base)])
        prices.append(
            _read(
                h,
                lambda: h.ps.fetch_shopify_price(sh1.HOST_A, TITLE),
                _shop(base, STOCK),
            )
        )
    bare, www = prices
    assert bare["amount"] == 25.0 and bare["currency"] == "BHD", bare
    assert www == bare


@pytest.mark.parametrize(
    "domain, origin, base",
    [
        (sh1.HOST_A, WWW, WWW),
        (sh1.HOST_A, BARE, BARE),
        (sh1.HOST_A, "https://eu." + sh1.HOST_A, BARE),
        (sh1.HOST_A, None, BARE),
        ("bh." + sh1.HOST_A, WWW, "https://bh." + sh1.HOST_A),
        (sh1.HOST_B, WWW, "https://" + sh1.HOST_B),
    ],
)
def test_red_the_address_of_one_shop(h, domain, origin, base):
    read = sh1._need(h.ps, "_shopify_named_base")
    sh1._on_config(h, None, [_record(origin)])
    sh1._reset(h)
    assert read(domain) == base
    assert h.memo_reads == [domain] and h.transport.calls == [] and h.emitter == []


@pytest.mark.parametrize(
    "answer",
    [None, 7, "https", [WWW], {}, {"robots": WWW}, {"robots": [WWW]}]
    + [{"robots": {"origin": odd}} for odd in ([WWW], {"a": WWW}, 7, True)],
    ids=str,
)
def test_red_an_odd_record_leaves_the_bare_address(h, answer):
    read = sh1._need(h.ps, "_shopify_named_base")
    sh1._on_config(h, None, [_record()])
    h.mp.setattr(h.lr, "row_for_host", lambda host: answer)
    assert read(sh1.HOST_A) == BARE
    assert _read(h, lambda: h.ps._fetch_shopify_catalog(sh1.HOST_A), _shop(WWW)) is None
    assert h.transport.calls == [] and len(_skips(h)) == 1, _skips(h)


def test_red_a_fault_of_the_memo_leaves_the_bare_address(h):
    read = sh1._need(h.ps, "_shopify_named_base")
    sh1._on_config(h, None, [_record()])

    def _fault(host):
        raise RuntimeError("synthetic memo fault")

    h.mp.setattr(h.lr, "row_for_host", _fault)
    assert read(sh1.HOST_A) == BARE
    assert _read(h, lambda: h.ps._fetch_shopify_catalog(sh1.HOST_A), {}) is None
    assert h.transport.calls == [] and _skips(h) == ["bad_url"]


# ---------------------------------------------------------------------------
# the record still decides
# ---------------------------------------------------------------------------


@both_gates
def test_red_the_records_rules_are_read_for_the_asked_path(h, d14):
    block = [["allow", "/"], ["disallow", "/products.json"]]
    sh1._on_config(h, d14, [_record(rules={"qarenbot": block, "star": block})])
    ask = lambda: h.ps._fetch_shopify_catalog(sh1.HOST_A)  # noqa: E731
    assert _read(h, ask, _shop(WWW)) is None
    assert _urls(h) == [] and _skips(h) == ["robots"] and h.cache.writes == []

    block = [["allow", "/"], ["disallow", "/meta.json"]]
    sh1._on_config(h, d14, [_record(rules={"qarenbot": block, "star": block})])
    kept = dict(sh1.CAT_DATA, _store_currency=None)
    assert _read(h, ask, _shop(WWW)) == kept
    assert _urls(h) == [CAT_WWW] and _skips(h) == ["robots"]
    assert h.cache.writes == [[sh1.KEY_A, kept, 1800]]


def _aged(row):
    row["robots"]["fetched_at"] = sh1._iso(sh1.NOW - timedelta(days=90))
    row["robots"]["next_reread"] = sh1._iso(sh1.NOW - timedelta(days=89))
    return row


PARKED = {"vendor": "cloudflare", "parked_until": sh1._iso(sh1.NOW + timedelta(days=1))}


@both_gates
@pytest.mark.parametrize("state", ["parked", "aged", "truncated", "disallow"])
def test_red_a_record_that_no_longer_counts(h, state, d14):
    row = _record(challenge=PARKED) if state == "parked" else _record()
    if state == "aged":
        _aged(row)
    elif state == "truncated":
        row["robots"]["rules_truncated"] = True
    elif state == "disallow":
        row["robots"]["state"] = "disallow"
    sh1._on_config(h, d14, [row])
    for ask in (h.ps._fetch_shopify_catalog, h.ps._fetch_shopify_currency):
        assert _read(h, lambda ask=ask: ask(sh1.HOST_A), _shop(WWW)) is None
        assert _urls(h) == [] and _skips(h) == ["robots"]


@both_gates
@pytest.mark.parametrize(
    "origin, reason",
    [
        ("https://eu." + sh1.HOST_A, "origin"),
        ("https://" + sh1.HOST_B, "origin"),
        ("https://www." + sh1.HOST_B, "origin"),
        ("https://www.www." + sh1.HOST_A, "origin"),
        ("https://www2." + sh1.HOST_A, "origin"),
        ("https://www.not" + sh1.HOST_A, "origin"),
        (WWW + ".test", "origin"),
        (WWW + ".", "origin"),
        (WWW + "/en", "origin"),
        (WWW + "?a=1", "origin"),
        ("https://shop@www." + sh1.HOST_A, "origin"),
        (" " + WWW, "origin"),
        ("http://www." + sh1.HOST_A, "origin"),
        ("http://" + sh1.HOST_A, "origin"),
        (WWW + ":8443", "origin"),
        (WWW + "/", "origin"),
        (WWW.upper(), "origin"),
        ([WWW], "origin"),
        (7, "origin"),
        ("", "no_record"),
        (None, "no_record"),
    ],
)
def test_pin_every_other_address_is_refused(h, origin, reason, d14):
    """Also where the other shop has a live record of its own for that address."""
    other = sh1._row(sh1.HOST_B)
    other["robots"]["origin"] = "https://www." + sh1.HOST_B
    sh1._on_config(h, d14, [_record(origin), other])
    script = dict(_shop(WWW), **_shop(BARE))
    script.update(_shop(origin) if isinstance(origin, str) else {})
    for ask in (h.ps._fetch_shopify_catalog, h.ps._fetch_shopify_currency):
        assert _read(h, lambda ask=ask: ask(sh1.HOST_A), script) is None
        assert h.transport.calls == [] and h.cache.writes == []
        assert _skips(h) == [reason] and len(h.logs.rows) == 1


@both_gates
@pytest.mark.parametrize(
    "state", ["blocked", "denied", "no_robots", "odd_robots", "no_row", "cold"]
)
def test_pin_no_live_record_no_request(h, state, d14):
    row, reason = _record(), {"blocked": "not_live"}
    reason.update(no_robots="no_record", odd_robots="no_record")
    if state == "blocked":
        row["status"] = "blocked"
    elif state == "denied":
        row["deny"] = True
    elif state == "no_robots":
        row["robots"] = None
    elif state == "odd_robots":
        row["robots"] = [WWW]
    rows = [sh1._row(sh1.HOST_B)] if state == "no_row" else [row]
    sh1._on_config(h, d14, rows, cold=state == "cold")
    reason = reason.get(state, "denied" if state == "denied" else "no_row")
    for ask in (h.ps._fetch_shopify_catalog, h.ps._fetch_shopify_currency):
        assert _read(h, lambda ask=ask: ask(sh1.HOST_A), _shop(WWW)) is None
        assert h.transport.calls == [] and h.cache.writes == []
        assert _skips(h) == [reason]


@both_gates
def test_pin_a_record_of_the_parent_host_is_not_the_shops(h, d14):
    sub = "bh." + sh1.HOST_A
    sh1._on_config(h, d14, [_record()])
    assert _read(h, lambda: h.ps._fetch_shopify_catalog(sub), _shop(WWW)) is None
    assert h.transport.calls == [] and _skips(h) == ["origin"]


@both_gates
def test_red_the_parents_record_for_the_shops_own_address(h, d14):
    sub = "bh." + sh1.HOST_A
    base = "https://www." + sub
    sh1._on_config(h, d14, [_record(base)])
    got = _read(h, lambda: h.ps._fetch_shopify_catalog(sub), _shop(base))
    assert _urls(h) == list(_shop(base)), h.transport.calls
    assert got == sh1.CAT_OK and h.logs.rows == []


# ---------------------------------------------------------------------------
# after an answer
# ---------------------------------------------------------------------------


@both_gates
@pytest.mark.parametrize("kind", sh1.R8_KINDS)
def test_red_a_refusal_ends_the_shop_under_both_addresses(h, kind, d14):
    resp, reason, status = sh1._r8_response(kind)
    sh1._on_config(h, d14, [_record(), sh1._row(sh1.HOST_B)])
    sh1._reset(h)
    h.transport.script = dict(_shop(WWW), **_shop("https://" + sh1.HOST_B))
    h.transport.script[CAT_WWW] = resp

    async def flow():
        h.ps.bind_shopify_named_read_scope()
        first = await h.ps._fetch_shopify_catalog(sh1.HOST_A)
        again = await h.ps._fetch_shopify_catalog(sh1.HOST_A)
        currency = await h.ps._fetch_shopify_currency(sh1.HOST_A)
        admitted = [
            h.ps.shopify_named_read_admit(url)
            for url in (sh1.CAT_A, CAT_WWW, sh1.FEED_A, sh1.FEED_A_WWW)
        ]
        other = await h.ps._fetch_shopify_catalog(sh1.HOST_B)
        return first, again, currency, admitted, other

    first, again, currency, admitted, other = sh1._run(flow)
    assert _urls(h) == [CAT_WWW, sh1.CAT_B, sh1.META_B], h.transport.calls
    assert (first, again, currency) == (None, None, None)
    assert admitted == [False] * 4
    assert other == sh1.CAT_OK
    ended = [line for line in h.logs.live() if " ended host=" in line]
    assert ended == [sh1.LIVE_ENDED % (sh1.HOST_A, reason, status)], h.logs.rows


@both_gates
def test_red_a_refused_currency_ends_the_shop(h, d14):
    sh1._on_config(h, d14, [_record()])
    sh1._reset(h)
    h.transport.script = dict(_shop(WWW), **{META_WWW: sh1._Resp(403, "no")})

    async def flow():
        h.ps.bind_shopify_named_read_scope()
        first = await h.ps._fetch_shopify_catalog(sh1.HOST_A)
        return first, await h.ps._fetch_shopify_currency(sh1.HOST_A)

    first, again = sh1._run(flow)
    assert _urls(h) == [CAT_WWW, META_WWW], h.transport.calls
    assert first == dict(sh1.CAT_DATA, _store_currency=None) and again is None
    ended = [line for line in h.logs.live() if " ended host=" in line]
    assert ended == [sh1.LIVE_ENDED % (sh1.HOST_A, "refused", 403)], h.logs.rows


def _no_answer(kind, path):
    if isinstance(kind, int):
        return sh1._redirect(BARE + path, kind)
    return {
        "http_404": sh1._Resp(404, "missing"),
        "http_500": sh1._Resp(500, "oops"),
        "timeout": TimeoutError("synthetic timeout"),
    }[kind]


@both_gates
@pytest.mark.parametrize(
    "kind", ["http_404", "http_500", "timeout", 301, 302, 303, 307, 308]
)
def test_red_the_other_address_is_never_tried(h, kind, d14):
    sh1._on_config(h, d14, [_record()])
    script = _shop(BARE)
    script[CAT_WWW] = _no_answer(kind, "/products.json?limit=250")
    script[META_WWW] = _no_answer(kind, "/meta.json")
    assert _read(h, lambda: h.ps._fetch_shopify_catalog(sh1.HOST_A), script) is None
    assert h.transport.calls == [["get", CAT_WWW, NAMED]], h.transport.calls
    assert h.cache.writes == [[sh1.KEY_A, sh1.NEG, 1800]]
    assert _read(h, lambda: h.ps._fetch_shopify_currency(sh1.HOST_A), script) is None
    assert h.transport.calls == [["get", META_WWW, NAMED]], h.transport.calls


# ---------------------------------------------------------------------------
# what stays
# ---------------------------------------------------------------------------


@both_gates
def test_pin_a_record_without_www_is_asked_as_before(h, d14):
    sh1._on_config(h, d14, [_record(BARE)])
    script = dict(_shop(WWW), **_shop(BARE))
    got = _read(h, lambda: h.ps._fetch_shopify_catalog(sh1.HOST_A), script)
    assert h.transport.calls == [
        ["get", sh1.CAT_A, NAMED],
        ["get", sh1.META_A, NAMED],
    ], h.transport.calls
    assert got == sh1.CAT_OK
    assert h.cache.writes == [[sh1.KEY_A, sh1.CAT_OK, 21600]]


@both_gates
@pytest.mark.parametrize("spelling", sh1.OFF_SPELLINGS, ids=sh1.OFF_IDS)
def test_pin_the_switch_off_asks_the_bare_address(h, spelling, d14):
    for origin in (WWW, BARE, "https://" + sh1.HOST_B):
        sh1._off_config(h, spelling, d14, [_record(origin)])
        script = dict(_shop(WWW), **_shop(BARE))
        got = _read(h, lambda: h.ps._fetch_shopify_catalog(sh1.HOST_A), script)
        assert h.transport.calls == [
            ["get", sh1.CAT_A, sh1.BASE_KW],
            ["get", sh1.META_A, sh1.BASE_KW],
        ], h.transport.calls
        assert got == sh1.CAT_OK
        assert h.cache.writes == [[sh1.KEY_A, sh1.CAT_OK, 21600]]
        assert h.memo_reads == [] and h.mono == [] and h.logs.rows == []
        assert (
            _read(h, lambda: h.ps._fetch_shopify_currency(sh1.HOST_A), script) == "BHD"
        )
        assert h.transport.calls == [["get", sh1.META_A, sh1.BASE_KW]]
        assert h.memo_reads == [] and h.mono == [] and h.logs.rows == []


@both_gates
def test_pin_a_products_own_file_is_asked_at_its_pages_address(h, d14):
    sh1._on_config(h, d14, [_record()])
    answer = sh1._Resp(200, sh1.FEED_TEXT)
    script = {sh1.FEED_A: answer, sh1.FEED_A_WWW: answer}
    assert _read(h, lambda: sh1._feed(h, sh1.FEED_A), script) is None
    assert _urls(h) == [] and _skips(h) == ["origin"]
    assert _read(h, lambda: sh1._feed(h, sh1.FEED_A_WWW), script) == sh1.FEED_TEXT
    assert _urls(h) == [sh1.FEED_A_WWW]
