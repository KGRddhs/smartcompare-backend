"""PRICE-LOWEST: of the prices read lately, the lowest goes first (rows W01 to W20).

ENABLE_SV0_LOWEST_FIRST has two words, "dry" and "apply" (absent or any other word: off; read
per call and only where a shop's price came through the offer rules). Off, the stored price
read last is shown or, where one of the last three checks refuses it, none. "apply": the prices
read at most 60 hours before the newest one that came through go first, the lowest at the top;
the others follow in the same way; the first one that no check refuses is shown. A price that
such a check refuses settles no doubt between two others: the rule against far prices is asked
again without it, and only the price of today stands in any case. The rules that let a price
through stay as they are and run once; no read is added. "dry" shows the price of today; both
words write one line of numbers. A fault in the order is named in one line instead, and the price
of today is shown.

RED rows fail at the base on an assertion; CONTROL rows pass at the base and after the build.
Each row is a module-level ``rule_<row>(mp, caplog, mod)`` called by its test (the pattern of the
SV0 files). Rows W01 to W04 go through the shelves of SHELVES: one stored bottle each, with the
offer that is shown today and the one that "apply" shows.

The harness (the in-memory store, the fake service-role client and the run) is the one of
tests/test_sv0_match.py. Rule P: invented houses and names on made-up hosts under the reserved
endings .example and .test; no page of a real shop. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import importlib
import inspect
import logging
import os
import random
import statistics
from datetime import timedelta

import pytest

from tests.test_sv0_early_read import (
    FILES,
    RULES,
    SIZE_SWITCH,
    STASH,
    Held,
    _boom_read,
    _flow,
    _hidden,
    _release_soon,
    _then_fault,
)
from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    ASK_A,
    BRAND_A,
    F_ID,
    F_NAME,
    HOST_A,
    HOST_B,
    HOST_C,
    MONO,
    NOW,
    OTHER,
    QH_BETA,
    QH_BETA_ID,
    Store,
    _iso,
    _mod,
    _pd,
    _prod,
    _run,
    _snap,
    _vision,
)
from tests.test_sv0_price_life import (
    HOST_X,
    HOST_Y,
    LATE,
    LIFE_SWITCH,
    OLD,
    _price,
    _read_since,
    _url,
)

LOWEST_SWITCH = "ENABLE_SV0_LOWEST_FIRST"
EARLY_SWITCH = "ENABLE_SV0_EARLY_READ"
APPLY, DRY = "apply", "dry"
OFF_VALUES = (None, "", "true", "1", "on", "yes", "off", "applied", "dry apply")
A, B, C, X, Y = HOST_A, HOST_B, HOST_C, HOST_X, HOST_Y
NAME_50 = "Testhouse Alpha Ember Nine Eau de Parfum 50ml"
#: a price read at most this long before the newest one goes to the first part of the order
HOURS = 60
LATELY = HOURS / 24  # in days
#: the check that refuses an offer late: how a shelf says it, and the reason word
LIVE, STOCK, TITLE, DISPLAY = "live", "stock", "title", "display"
BROKEN = "display fault"
SAME_SHOP = "live_refused_same_shop"
LATE_WORDS = {
    LIVE: SAME_SHOP,
    STOCK: SAME_SHOP,
    TITLE: "title_size",
    DISPLAY: "not_showable",
    BROKEN: "not_showable",
    TITLE + "+" + LIVE: SAME_SHOP,
}
SOLD_OUT = {"in_stock": False}

# the offers (shop, days since it was read, amount, and the check that refuses it late or facts of
# its row); what is shown today and with "apply" (the place of the offer, or the reason word); the
# line of numbers: changed, drop, gained, late (None: no line)
SHELVES = {
    "one shop": (((A, 2, 25.0),), 0, 0, (0, 0, 0, 0)),
    "a dearer shop read last": (((A, 1, 25.0), (B, 1.4, 22.0)), 0, 1, (1, 10, 0, 0)),
    "the lowest read last": (((A, 1.4, 25.0), (B, 1, 22.0)), 1, 1, (0, 0, 0, 0)),
    "a tenth lower": (((A, 1, 30.0), (B, 1.4, 27.0)), 0, 1, (1, 10, 0, 0)),
    "a third lower": (((A, 1, 27.0), (B, 1.4, 18.0)), 0, 1, (1, 30, 0, 0)),
    "a little lower": (((A, 1, 25.0), (B, 1.4, 24.0)), 0, 1, (1, 0, 0, 0)),
    "a part of a dinar lower": (((A, 1, 22.4), (B, 1.4, 22.0)), 0, 1, (1, 0, 0, 0)),
    "lower, and too old": (((A, 1, 25.0), (B, 4, 22.0)), 0, 0, (0, 0, 0, 0)),
    "the lowest is too old": (
        ((A, 1, 25.0), (B, 4, 20.0), (X, 2, 23.0)),
        0,
        2,
        (1, 0, 0, 0),
    ),
    "the lowest is far from the middle": (
        ((A, 1, 25.0), (B, 1.2, 14.0), (X, 1.4, 24.0)),
        0,
        2,
        (1, 0, 0, 0),
    ),
    "the lowest is sold out": (
        ((A, 1, 25.0), (B, 1.2, 22.0, SOLD_OUT), (X, 1.4, 24.0)),
        0,
        2,
        (1, 0, 0, 0),
    ),
    "two far apart": (((A, 1, 25.0), (B, 1.4, 60.0)), "far_price", "far_price", None),
    "too old": (((A, 9, 25.0),), "age", "age", None),
    "nothing in stock": (((A, 2, 25.0, SOLD_OUT),), "stock", "stock", None),
    "refused, and the other one is too old": (
        ((A, 2, 27.0, LIVE), (B, 9, 26.0)),
        SAME_SHOP,
        SAME_SHOP,
        (0, 0, 0, 1),
    ),
    "two are refused": (
        ((A, 1, 25.0), (B, 1.2, 22.0, TITLE), (X, 1.4, 23.5, LIVE)),
        0,
        0,
        (0, 0, 0, 2),
    ),
    "four are refused": (
        (
            (A, 1, 20.0, TITLE),
            (B, 1.1, 21.0, LIVE),
            (C, 1.2, 22.0, DISPLAY),
            (X, 1.3, 23.0, BROKEN),
            (Y, 1.4, 24.0),
        ),
        "title_size",
        4,
        (0, 0, 1, 4),
    ),
    "each is refused": (
        ((A, 1, 25.0, LIVE), (B, 1.4, 22.0, TITLE)),
        SAME_SHOP,
        "title_size",
        (0, 0, 0, 2),
    ),
    "each is refused, the other way round": (
        ((A, 1, 25.0, TITLE), (B, 1.4, 22.0, LIVE)),
        "title_size",
        SAME_SHOP,
        (0, 0, 0, 2),
    ),
    "the late ones are refused": (
        ((A, 1, 25.0, LIVE), (B, 5, 24.0), (X, 4, 26.0)),
        SAME_SHOP,
        1,
        (0, 0, 1, 1),
    ),
    # each is near the middle one, and the lowest is less than half of the one read last
    "far from the one read last": (
        ((A, 1, 40.0), (B, 1.2, 27.0), (X, 1.4, 18.5)),
        0,
        2,
        (1, 50, 0, 0),
    ),
    # without the refused one the others are asked again, together with every other shop's price
    "refused, and the others are near": (
        ((A, 1, 30.0, LIVE), (B, 1.2, 24.0), (X, 1.4, 36.0)),
        SAME_SHOP,
        1,
        (0, 0, 1, 0),
    ),
    "refused, and the others are a little too far": (
        ((A, 1, 30.0, LIVE), (B, 1.2, 24.0), (X, 1.4, 36.1)),
        SAME_SHOP,
        "far_price",
        (0, 0, 0, 3),
    ),
    "refused, and the lowest is far from the other three": (
        ((A, 1, 26.0, LIVE), (B, 1.2, 18.5), (X, 1.4, 28.0), (Y, 1.5, 29.0)),
        SAME_SHOP,
        2,
        (0, 0, 1, 2),
    ),
    "two are refused, and the others are far apart": (
        ((A, 1, 30.0, LIVE), (B, 1.2, 31.0, TITLE), (X, 1.4, 24.0), (Y, 1.5, 40.0)),
        SAME_SHOP,
        "far_price",
        (0, 0, 0, 4),
    ),
    "refused, and far from one that is sold out": (
        ((A, 1, 30.0, LIVE), (B, 1.2, 24.0), (X, 1.4, 40.0, SOLD_OUT)),
        SAME_SHOP,
        "far_price",
        (0, 0, 0, 2),
    ),
    "refused, and one that is sold out stands between the others": (
        ((A, 1, 25.0, LIVE), (B, 1.2, 24.0), (X, 1.4, 40.0), (Y, 1.5, 30.0, SOLD_OUT)),
        SAME_SHOP,
        1,
        (0, 0, 1, 0),
    ),
}
for _late, _word in sorted(LATE_WORDS.items()):
    SHELVES["the only one is refused: " + _late] = (
        ((A, 2, 25.0, _late),),
        _word,
        _word,
        (0, 0, 0, 1),
    )
    SHELVES["the lowest is refused: " + _late] = (
        ((A, 1, 25.0), (B, 1.2, 22.0, _late), (X, 1.4, 23.5)),
        0,
        2,
        (1, 0, 0, 1),
    )
    SHELVES["the one read last is refused: " + _late] = (
        ((A, 1, 25.0, _late), (B, 1.4, 22.0)),
        _word,
        1,
        (0, 0, 1, 0),
    )
    SHELVES["the lowest and last is refused: " + _late] = (
        ((A, 1, 25.0, _late), (B, 1.4, 26.0)),
        _word,
        1,
        (0, 0, 1, 1),
    )
    # it stood between two others that are far apart, and settles nothing between them
    SHELVES["the middle one, read last, is refused: " + _late] = (
        ((A, 1, 30.0, _late), (B, 1.2, 24.0), (X, 1.4, 40.0)),
        _word,
        "far_price",
        (0, 0, 0, 3),
    )
    # ... but the price of today stays the one of today
    SHELVES["the middle one is refused, the dearest was read last: " + _late] = (
        ((A, 1, 40.0), (B, 1.2, 30.0, _late), (X, 1.4, 24.0)),
        0,
        0,
        (0, 0, 0, 2),
    )
    SHELVES["the middle one is refused, the lowest was read last: " + _late] = (
        ((A, 1, 24.0), (B, 1.2, 30.0, _late), (X, 1.4, 40.0)),
        0,
        0,
        (0, 0, 0, 0),
    )
# the same with ENABLE_SV0_PRICE_LIFE on: a price of 7 to 14 days only where no younger one comes
# through the offer rules; a check that refuses late never opens the longer look
OLDER = {
    "older: a young one": (((A, 2, 27.0), (B, 9, 22.0)), 0, 0, (0, 0, 0, 0)),
    "older: the young one is refused late": (
        ((A, 2, 27.0, LIVE), (B, 9, 26.0)),
        SAME_SHOP,
        SAME_SHOP,
        (0, 0, 0, 1),
    ),
    "older: the young one is sold out": (
        ((A, 2, 25.0, SOLD_OUT), (B, 9, 26.0), (X, 10, 24.0)),
        1,
        2,
        (1, 0, 0, 0),
    ),
    "older: never before a young one": (
        ((A, 1, 25.0, LIVE), (B, 5, 26.0), (X, 8, 24.0)),
        SAME_SHOP,
        1,
        (0, 0, 1, 1),
    ),
    "older: the lower of two": (((A, 9, 26.0), (B, 10, 24.0)), 0, 1, (1, 0, 0, 0)),
    "older: the lower one is older": (
        ((A, 9, 26.0), (B, 13, 24.0)),
        0,
        0,
        (0, 0, 0, 0),
    ),
    "older: the newer one is refused": (
        ((A, 9, 26.0, DISPLAY), (B, 13, 24.0)),
        "not_showable",
        1,
        (0, 0, 1, 1),
    ),
    "older: young ones that contradict each other": (
        ((A, 2, 25.0), (B, 1, 60.0), (X, 10, 26.0)),
        "far_price",
        "far_price",
        None,
    ),
    "older: the same, and neither can be shown itself": (
        ((A, 2, 25.0, SOLD_OUT), (B, 1, 60.0, SOLD_OUT), (X, 10, 26.0)),
        "stock",
        "stock",
        None,
    ),
    "older: three young ones, each refused late": (
        (
            (A, 1, 20.0, LIVE),
            (B, 1.2, 27.0, TITLE),
            (X, 1.4, 40.0, DISPLAY),
            (Y, 9, 28.0),
        ),
        SAME_SHOP,
        SAME_SHOP,
        (0, 0, 0, 3),
    ),
    "older: far from the young one that is sold out": (
        ((A, 2, 25.0, SOLD_OUT), (B, 9, 60.0)),
        "stock",
        "stock",
        None,
    ),
    "older: two young ones, each refused late": (
        ((A, 2, 25.0, LIVE), (B, 3, 24.0, TITLE), (X, 9, 26.0)),
        SAME_SHOP,
        "title_size",
        (0, 0, 0, 2),
    ),
    "older: each of the older ones is refused": (
        ((A, 9, 25.0, TITLE), (B, 10, 24.0, LIVE)),
        "title_size",
        SAME_SHOP,
        (0, 0, 0, 2),
    ),
    "older: far from young ones that are sold out": (
        (
            (A, 2, 60.0, SOLD_OUT),
            (B, 1, 61.0, SOLD_OUT),
            (C, 9, 25.0),
            (X, 10, 26.0),
            (Y, 11, 27.0),
        ),
        "stock",
        "stock",
        None,
    ),
    "older: the middle one is refused": (
        ((A, 9, 30.0, LIVE), (B, 10, 24.0), (X, 11, 40.0)),
        SAME_SHOP,
        "far_price",
        (0, 0, 0, 3),
    ),
    "older: refused, and the others are near": (
        ((A, 2, 36.0, SOLD_OUT), (B, 9, 30.0, LIVE), (X, 10, 25.0), (Y, 11, 26.0)),
        SAME_SHOP,
        2,
        (0, 0, 1, 0),
    ),
}
EVERY = {**SHELVES, **OLDER}
#: the rules of the seven files that do not hold with "apply": the cause
CHANGED = {
    "match.r05": "two shops, the one read last is dearer",
    "offer.r24": "the row of the order itself",
    "offer.r50": "two shops, the one read last is dearer",
}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    names = {LOWEST_SWITCH, LIFE_SWITCH, EARLY_SWITCH, SIZE_SWITCH}
    names |= {"ENABLE_SV0_MARKET_BOUND", "ENABLE_SV0_SIZE_PEND_STOCK"}
    for name in FILES.values():
        module = importlib.import_module(name)
        for const in ("CLEARED_ENV", "SEAM_CLEARED_ENV", "PRIVATE_ENV"):
            names.update(getattr(module, const, ()))
    for name in sorted(names):
        monkeypatch.delenv(name, raising=False)
    yield


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _scene(m, offers, now=LATE):
    """The store of a shelf and a maker of its product data, with the checks that refuse late."""
    from app.services import price_service as ps

    store, sizes, price, stash, refused = Store(), {}, None, {}, {}
    for host, days, amount, *more in offers:
        late = more[0].split("+") if more and isinstance(more[0], str) else []
        facts = more[0] if more and not late else {}
        title = NAME_50 if TITLE in late else F_NAME
        if title not in sizes:
            pid = F_ID if title == F_NAME else F_ID + "-other"
            sizes[title] = store.variant(store.product(pid, BRAND_A, title))
        given = {"amount": amount, "days": days, "now": now, **facts}
        store.offer(sizes[title], host, _url(host), **given)
        if LIVE in late:
            price = _hidden(_url(host), host)
        elif STOCK in late:
            m.setenv(SIZE_SWITCH, "true")
            price = {"amount": None, "currency": "BHD", "unavailable": True}
            price.update(reason="size_mismatch", size="100ml")
            stash = {STASH: {"in_stock": False, "host": host, "size_ml": 100}}
        refused[host] = late
    real = ps.is_price_showable

    def _check(name, shown, *args, **kw):
        late = refused.get((shown or {}).get("retailer"), ())
        if BROKEN in late:
            raise RuntimeError("Testhouse")
        strict = kw == {"enforce_correctness": True}  # as the user's display asks
        return strict and DISPLAY not in late and real(name, shown, *args, **kw)

    m.setattr(ps, "is_price_showable", _check)

    def _data():
        return [
            _pd(ASK_A, price=copy.deepcopy(price), **copy.deepcopy(stash)),
            _pd(OTHER),
        ]

    return store, _data


def _set(m, name, value):
    if value is None:
        m.delenv(name, raising=False)
    else:
        m.setenv(name, value)


def _numbers(caplog):
    """Every line of the unit, the warning too."""
    said = [record.getMessage() for record in caplog.records]
    return [text for text in said if text.startswith("[SV0L]")]


def _ask(mp, caplog, mod, offers, word, *, life=None, now=LATE, read=LATE):
    """One comparison over a shelf that was filled at ``read``, with the new switch at ``word``."""
    with mp.context() as m:
        store, data = _scene(m, offers, read)
        _set(m, LOWEST_SWITCH, word)
        _set(m, LIFE_SWITCH, life)
        out = _run(m, caplog, mod, store, pd=data(), now=now)
    out.before, out.numbers = data(), _numbers(caplog)
    return out


def _answer(out, offers, want, label=""):
    """The slot shows the offer at this place, or it stands as before with this reason."""
    got = (label, out.r0, out.pd[0]["price"])
    if isinstance(want, str):
        assert out.r0 == want and _snap(out.pd) == _snap(out.before), got
        return
    host, days, amount = offers[want][:3]
    price = _price(host, days, amount)
    shown = _pd(ASK_A, price=price, best_price=amount, retailer=host)
    assert _snap(out.pd) == _snap([shown, _pd(OTHER)]), got
    assert out.r0 == ("served" if days <= 7 else OLD), got


def _life(name):
    return "true" if name in OLDER else None


def _line(*numbers):
    """The lines of numbers as they are written (None: none)."""
    text = "[SV0L] changed=%d drop=%d gained=%d late=%d"
    return [text % four for four in numbers if four is not None]


# ---------------------------------------------------------------------------
# the rules
# ---------------------------------------------------------------------------


def rule_w01(mp, caplog, mod):
    for name, (offers, today, *_rest) in EVERY.items():
        out = _ask(mp, caplog, mod, offers, None, life=_life(name))
        _answer(out, offers, today, name)
        assert out.numbers == [] and out.warnings == [] and out.errors == [], name


def rule_w02(mp, caplog, mod):
    for name, (offers, _today, lowest, line) in EVERY.items():
        off = _ask(mp, caplog, mod, offers, None, life=_life(name))
        out = _ask(mp, caplog, mod, offers, APPLY, life=_life(name))
        _answer(out, offers, lowest, name)
        assert out.numbers == _line(line) and out.warnings == [], name
        assert out.errors == [], name
        assert out.client.queries == off.client.queries, name
        assert out.client.rpcs == [], name


def rule_w03(mp, caplog, mod):
    for name, (offers, _today, _lowest, line) in EVERY.items():
        off = _ask(mp, caplog, mod, offers, None, life=_life(name))
        out = _ask(mp, caplog, mod, offers, DRY, life=_life(name))
        assert _snap(out.pd) == _snap(off.pd) and out.lines == off.lines, name
        assert out.client.queries == off.client.queries, name
        assert out.warnings == [] and out.errors == [], name
        assert out.numbers == _line(line), name


def _both(mp, caplog, mod, offers, word, life):
    """The answer of the step's own read and the one of an early read."""
    got = []
    for early in (None, "true"):
        with mp.context() as m:
            store, data = _scene(m, offers)
            _set(m, LOWEST_SWITCH, word)
            _set(m, LIFE_SWITCH, life)
            out = _flow(
                m,
                caplog,
                mod,
                pd=data(),
                products=[_prod(ASK_A), _vision()],
                pair=(ASK_A, OTHER),
                store=store,
                clock={"t": MONO + (LATE - NOW).total_seconds()},
                early=early,
            )
        assert out.warnings == _numbers(caplog), out.warnings  # no other line
        got.append((_snap(out.pd), out.reasons, _numbers(caplog)))
        assert (out.early, out.step) == (([(0,)], []) if early else ([], [(0,)]))
        assert early is None or out.count == "1 1 0 0 0 0 0", out.counts
    return got


def rule_w04(mp, caplog, mod):
    for name, (offers, _today, lowest, line) in EVERY.items():
        for word in (None, DRY, APPLY):
            own, early = _both(mp, caplog, mod, offers, word, _life(name))
            assert own == early, (name, word)
            assert own[2] == (_line(line) if word else []), (name, word)
        if isinstance(lowest, str):
            assert own[1][0] == lowest, (name, own[1])
        else:
            assert '"retailer": "%s"' % offers[lowest][0] in own[0], (name, own[0])


EDGES = (  # how long before the dearer price the lower one was read; the place that is shown
    (timedelta(0), 1),
    (timedelta(hours=HOURS, seconds=-1), 1),
    (timedelta(hours=HOURS), 1),
    (timedelta(hours=HOURS, seconds=1), 0),
    (timedelta(hours=HOURS + 12), 0),
    (timedelta(days=4), 0),
)


def rule_w05(mp, caplog, mod):
    for before, place in EDGES:
        for age in (timedelta(0), timedelta(days=2)):  # of the newer price itself
            seen = [_iso(LATE - age), _iso(LATE - age - before)]
            offers = ((A, 0, 25.0, {"seen": seen[0]}), (B, 0, 22.0, {"seen": seen[1]}))
            out = _ask(mp, caplog, mod, offers, APPLY)
            assert out.pd[0]["price"]["retailer"] == (A, B)[place], (before, age)


def rule_w06(mp, caplog, mod):
    # the hours count from the newest price that came through the offer rules ...
    before = LATELY + 0.5  # in the hours of A's reading and not in those of X's
    sold = ((A, 1, 25.0), (B, before, 22.0), (X, 0.1, 24.0, SOLD_OUT))
    out = _ask(mp, caplog, mod, sold, APPLY)
    _answer(out, sold, 1)
    # ... also from one that a later check refuses: an early read cannot know that check
    refused = ((A, 1, 25.0), (B, before, 22.0), (X, 0.1, 24.0, LIVE))
    out = _ask(mp, caplog, mod, refused, APPLY)
    _answer(out, refused, 0)
    # ... and never from now: the hours that pass change nothing
    offers = ((A, 0, 20.0), (B, 0.9, 17.0))
    for hours in (0, 10, 15, 20, 40, 100):
        now = LATE + timedelta(hours=hours)
        out = _ask(mp, caplog, mod, offers, APPLY, now=now)
        _answer(out, offers, 1, hours)


TIES = (  # the same amount: the one read later; the same again: the name of the shop
    (((A, 2, 21.0), (B, 1.5, 21.0), (X, 1, 24.0)), 1),
    (((A, 1.5, 21.0), (B, 2, 21.0), (X, 1, 24.0)), 0),
    (((B, 2, 21.0), (A, 2, 21.0), (X, 1, 24.0)), 1),
    (((X, 2, 21.0), (B, 2, 21.0), (A, 1, 24.0)), 1),
)


def rule_w07(mp, caplog, mod):
    for offers, place in TIES:
        out = _ask(mp, caplog, mod, offers, APPLY)
        _answer(out, offers, place)


def rule_w08(mp, caplog, mod):
    offers = SHELVES["a dearer shop read last"][0]
    words = [(value, 0, 0) for value in OFF_VALUES]
    words += [(value, 1, 1) for value in (APPLY, " Apply ", "APPLY")]
    words += [(value, 0, 1) for value in (DRY, " Dry ", "DRY")]
    random.Random(3).shuffle(words)
    for value, place, lines in words:  # read again at every call
        out = _ask(mp, caplog, mod, offers, value)
        _answer(out, offers, place)
        assert len(out.numbers) == lines, (value, out.numbers)


UNCOUNTED = "[SV0L] not counted: RuntimeError"
UNORDERED = "[SV0L] not ordered: RuntimeError"


def _broken(*args, **kw):
    raise RuntimeError("Testhouse")


def rule_w09(mp, caplog, mod):
    offers = SHELVES["a dearer shop read last"][0]
    for name in ("_lowest_first", "_first_shown"):
        for word, said in ((DRY, UNCOUNTED), (APPLY, UNORDERED)):
            with mp.context() as m:
                m.setattr(mod, name, _broken, raising=False)
                # a fault of the count or of the order is named, and the price of today is shown
                out = _ask(m, caplog, mod, offers, word)
                _answer(out, offers, 0, (name, word))
                assert out.numbers == [said], (name, word)
                assert out.warnings == [] and out.errors == [], (name, word)
                own, early = _both(m, caplog, mod, offers, word, None)
                assert own == early, (name, word, own, early)
                assert (own[0], own[2]) == (_snap(out.pd), [said]), (name, word)


def _fails_at(mod, *calls):
    """The choice of the price, but for these calls of it (from one on; the last one: and all after
    it, where it is None)."""
    count, real = [0], mod._first_shown
    since = calls[-2] if calls[-1] is None else 99

    def _first(*args):
        count[0] += 1
        if count[0] in calls or count[0] > since:
            raise RuntimeError("Testhouse")
        return real(*args)

    return _first


def _fails_for(mod, *hosts):
    """The last checks, but for the offers of these shops."""
    real = mod._last_checks

    def _checks(ps, slot, offer, ctx):
        if offer["host"] in hosts:
            raise RuntimeError("Testhouse")
        return real(ps, slot, offer, ctx)

    return _checks


# the offers, the shops whose last checks fail, the answer without the switch
FAULTY = {
    "the lowest one": (((A, 1, 25.0), (B, 1.4, 22.0)), (B,), 0),
    "one that would be passed over": (((A, 1, 22.0), (B, 1.4, 25.0)), (B,), 0),
    "the shop of the live result is the one of today": (
        ((A, 1, 25.0, LIVE), (B, 1.4, 22.0)),
        (B,),
        SAME_SHOP,
    ),
    "the one of today has a title of another size": (
        ((A, 1, 25.0, TITLE), (B, 1.4, 22.0)),
        (B,),
        "title_size",
    ),
    "the one of today": (((A, 1, 25.0), (B, 1.4, 22.0)), (A,), "read_failed"),
}
# the calls of the choice that fail while an early read is taken; the place of the price that is shown,
# the early read's own line of numbers, and the lines of the order
USED, UNUSED = "1 1 0 0 0 0 0", "1 0 1 0 0 0 0"  # (unused: the step reads itself)
TAKEN = (
    ((1,), 0, USED, lambda line: [UNORDERED]),  # in the early read: today's price
    ((2,), 1, UNUSED, lambda line: [UNORDERED, line]),  # as it is taken: read again
    ((2, None), 0, UNUSED, lambda line: [UNORDERED, UNORDERED]),
    ((3,), 1, USED, lambda line: [UNCOUNTED]),
)


def rule_w20(mp, caplog, mod):
    """A fault at one place of the order."""
    for name, (offers, hosts, today) in FAULTY.items():
        with mp.context() as m:
            m.setattr(mod, "_last_checks", _fails_for(mod, *hosts))
            off = _ask(m, caplog, mod, offers, None)
            _answer(off, offers, today, name)
            out = _ask(m, caplog, mod, offers, APPLY)
            assert _snap(out.pd) == _snap(off.pd) and out.r0 == off.r0, (name, out.r0)
            assert out.numbers == [UNORDERED], (name, out.numbers)
            assert out.warnings == off.warnings and out.errors == [], name
            if today != "read_failed":
                own, early = _both(m, caplog, mod, offers, APPLY, None)
                assert own == early and own[1][0] == out.r0, (name, own, early)
                assert own[0] == _snap(out.pd), name
    offers, _today, _lowest, line = SHELVES["a dearer shop read last"]
    for calls, place, count, lines in TAKEN:
        with mp.context() as m:
            store, data = _scene(m, offers)
            _set(m, LOWEST_SWITCH, APPLY)
            m.setattr(mod, "_first_shown", _fails_at(mod, *calls))
            out = _flow(
                m,
                caplog,
                mod,
                pd=data(),
                products=[_prod(ASK_A), _vision()],
                pair=(ASK_A, OTHER),
                store=store,
                clock={"t": MONO + (LATE - NOW).total_seconds()},
            )
        shown = out.pd[0]["price"]
        assert (shown["retailer"], shown["amount"]) == offers[place][::2], calls
        assert out.reasons[0] == "served" and out.count == count, (calls, out.counts)
        assert out.step == ([(0,)] if count == UNUSED else []), (calls, out.step)
        assert _numbers(caplog) == out.warnings == lines(*_line(line)), calls


def rule_w10(mp, caplog, mod):
    reads, real = [], os.getenv
    never = ("two far apart", "too old", "nothing in stock")
    once = ("one shop", "a dearer shop read last", "each is refused")

    def _spy(name, *default):
        reads.append(name)
        return real(name, *default)

    for word in (None, DRY, APPLY):
        for name in never + once:
            with mp.context() as m:
                m.setattr(os, "getenv", _spy)
                reads.clear()
                _ask(m, caplog, mod, SHELVES[name][0], word)
            assert reads.count(LOWEST_SWITCH) == int(name in once), (name, word)
    with mp.context() as m:  # the main switch off: nothing is read after it
        store, data = _scene(m, SHELVES["one shop"][0])
        m.setenv(LOWEST_SWITCH, APPLY)
        m.setattr(os, "getenv", _spy)
        reads.clear()
        out = _run(m, caplog, mod, store, pd=data(), now=LATE, switch=None)
        assert out.lines == [] and out.client.queries == []
        assert LOWEST_SWITCH not in reads, reads


def _apart(a, b):
    return max(a, b) > 1.5 * min(a, b)


def _stands(shops, host, limit, out=()):
    """Whether this shop's price stands beside those of the other shops but for ``out``, at this
    age limit: written by hand."""
    said = {
        other: facts[1]
        for other, facts in shops.items()
        if facts[0] <= limit and other not in out
    }
    young = [said[h] for h in said if shops[h][0] <= 7 < limit]
    if any(_apart(a, b) for a in [said[host], *young] for b in young):
        return False
    if len(said) == 2:
        return not _apart(*said.values())
    middle = statistics.median(said.values())
    return middle / 1.5 <= said[host] <= 1.5 * middle


def _through(shops, limit):
    """The shops whose price comes through the offer rules at this age limit."""
    return [
        host
        for host, (days, _amount, ok, gone, _late) in shops.items()
        if days <= limit and ok and not gone and _stands(shops, host, limit)
    ]


def _ranked(shops, hosts):
    """The order of "apply", written by hand."""
    if not hosts:
        return []
    last = min(shops[host][0] for host in hosts) + LATELY
    parts = [], []
    for host in hosts:
        days, amount = shops[host][:2]
        parts[days > last].append((amount, days, host))
    return [host for part in parts for _amount, _days, host in sorted(part)]


def _model(shops, life, lowest, again=True):
    """The shop that is shown, or None: written by hand. again: whether the rule against far prices
    is asked again without the refused ones."""
    limit = 7
    fine = _through(shops, limit)
    if life and not fine:
        limit = 14
        fine = _through(shops, limit)
    fine.sort(key=lambda host: (shops[host][0], shops[host][1], host))
    refused = {host for host in fine if shops[host][4]}
    for host in _ranked(shops, fine) if lowest else fine[:1]:
        if host in refused:
            continue
        if host == fine[0] or not again or _stands(shops, host, limit, refused):
            return host
    return None


YOUNG_DAYS = (0.5, 1, 1.4, 1.9, 2.2, 3, 4.5, 6)
OLDER_DAYS = (3, 6, 8, 9, 9.5, 11, 12, 15)
AMOUNTS = (20.0, 22.0, 24.0, 25.0, 27.0, 29.0, 41.0)
SPREAD = (24.0, 29.0, 41.0)  # each near the middle one, and the first far from the last


def rule_w11(mp, caplog, mod):
    rng = random.Random(20261229)
    seen = {"same": 0, "lower": 0, "gained": 0, "none": 0, "older": 0, "doubt": 0}
    for _turn in range(160):
        shops, live = {}, rng.choice((LIVE, STOCK, None))
        ages = rng.choice((YOUNG_DAYS, YOUNG_DAYS, OLDER_DAYS))
        amounts = rng.choice((AMOUNTS, SPREAD))
        for host in rng.sample((A, B, X), rng.choice((1, 2, 3, 3, 3))):
            late = rng.choice((None, None, None, None, TITLE, DISPLAY, live))
            live = None if late in (LIVE, STOCK) else live  # one shop at most
            shops[host] = (
                rng.choice(ages),
                rng.choice(amounts),
                rng.random() < 0.92,
                rng.random() < 0.08,
                late,
            )
        shelf = [
            (host, days, amount, late if late and ok else {"in_stock": ok})
            for host, (days, amount, ok, _r, late) in shops.items()
        ]
        for life in (None, "true"):
            shown = []
            for word in (None, APPLY):
                with mp.context() as m:
                    store, data = _scene(m, shelf)
                    for host, facts in shops.items():
                        if facts[3]:
                            _read_since(store, host, 0.1)
                    _set(m, LOWEST_SWITCH, word)
                    _set(m, LIFE_SWITCH, life)
                    out = _run(m, caplog, mod, store, pd=data(), now=LATE)
                want = _model(shops, life, word)
                price = out.pd[0]["price"] or {}
                got = price.get("retailer") if price.get("_cached") else None
                assert got == want, (shops, life, word, out.lines)
                assert want is None or price["amount"] == shops[want][1]
                shown.append(want)
            today, lowest = shown
            kind = "none" if lowest is None else "gained" if today is None else "same"
            if None not in shown and shops[lowest][1] < shops[today][1]:
                kind = "lower"
            seen["older" if lowest and shops[lowest][0] > 7 else kind] += 1
            seen["doubt"] += lowest != _model(shops, life, APPLY, again=False)
    assert min(seen.values()) >= 10, seen


def rule_w12(mp, caplog, mod):
    offers = SHELVES["the lowest is refused: live"][0]
    for word in (DRY, APPLY):
        for name in (None, "_first_shown"):
            with mp.context() as m:
                if name:
                    m.setattr(mod, name, _broken, raising=False)
                _ask(m, caplog, mod, offers, word)
            mine = [r for r in caplog.records if r.name == mod.__name__]
            levels = [logging.INFO] * (1 if name else 2)
            levels += [logging.WARNING] if name else []
            assert sorted(r.levelno for r in mine) == levels, (word, name, mine)
            for text in [r.getMessage() for r in mine]:
                for private in ("shop-", "house", "Ember", "25", "22", "23.5"):
                    assert private not in text, (word, text)


def rule_w15(mp, caplog, mod):
    assert getattr(mod, "SV0_LATELY_SECONDS", None) == 216000
    assert mod.SV0_MAX_AGE_SECONDS == 604800


TWO = (  # two bottles asked: the offers of each, the numbers of its line
    (((A, 1, 25.0), (B, 1.4, 22.0)), (1, 10, 0, 0)),
    (((X, 1, 30.0), (Y, 1.4, 20.0)), (1, 30, 0, 0)),
)


def _two_bottles():
    names = ((F_ID, BRAND_A, F_NAME), (QH_BETA_ID, "Testhouse Beta", QH_BETA))
    store = Store()
    for name, (offers, _four) in zip(names, TWO, strict=True):
        size = store.variant(store.product(*name))
        for host, days, amount in offers:
            url = _url(host)
            if name[0] != F_ID:
                url = url.replace("alpha-ember-nine", "beta-quiet-harbour")
            store.offer(size, host, url, amount=amount, days=days, now=LATE)
    return store


def rule_w16(mp, caplog, mod):
    store = _two_bottles()
    clock = {"t": MONO + (LATE - NOW).total_seconds()}
    for word in (None, DRY, APPLY):
        for early in (None, "true"):
            with mp.context() as m:
                _set(m, LOWEST_SWITCH, word)
                out = _flow(m, caplog, mod, store=store, early=early, clock=clock)
            for pd, (offers, _four) in zip(out.pd, TWO, strict=True):
                host, _days, amount = offers[word == APPLY]
                got = pd["price"]["retailer"], pd["price"]["amount"]
                assert got == (host, amount), (word, early, out.lines)
            want = _line(*[numbers for _offers, numbers in TWO])
            assert _numbers(caplog) == (want if word else []), (word, early)
            assert out.step == ([] if early else [(0, 1)]), (word, early, out.step)
    # a fault in the order of one bottle leaves the other one as it is
    for early in (None, "true"):
        with mp.context() as m:
            m.setattr(mod, "_last_checks", _fails_for(mod, B))
            m.setenv(LOWEST_SWITCH, APPLY)
            out = _flow(m, caplog, mod, store=store, early=early, clock=clock)
        got = [(pd["price"]["retailer"], pd["price"]["amount"]) for pd in out.pd]
        assert got == [(A, 25.0), (Y, 20.0)], (early, got, out.lines)
        assert _numbers(caplog) == [UNORDERED, *_line(TWO[1][1])], early


FIVE = tuple((host, 1 + n / 10, 25.0 - n) for n, host in enumerate((A, B, C, X, Y)))
WORK = (  # the offers; how many looks at the ages they take
    (FIVE, 1),
    (tuple((host, days + 8, amount) for host, days, amount in FIVE), 2),
)


def _counting(count, name, real):
    def _counted(*args, **kw):
        count[name] += 1
        return real(*args, **kw)

    return _counted


def rule_w17(mp, caplog, mod):
    """How often the offer rules and the last checks are asked."""
    for offers, looks in WORK:
        asked = {}
        for word in (None, DRY, APPLY):
            asked[word] = count = {"_offer_reason": 0, "_last_checks": 0}
            with mp.context() as m:
                for name in count:
                    m.setattr(mod, name, _counting(count, name, getattr(mod, name)))
                out = _ask(m, caplog, mod, offers, word, life="true")
            assert out.pd[0]["price"]["amount"] == (21.0 if word == APPLY else 25.0)
        rules = {word: count["_offer_reason"] for word, count in asked.items()}
        assert rules[None] >= len(offers) * looks, rules
        assert rules[DRY] == rules[APPLY] == rules[None], rules
        checks = [count["_last_checks"] for count in asked.values()]
        assert checks == [1, len(offers) + 1, len(offers)], checks


def rule_w18(mp, caplog, mod):
    """An early read that still runs when the step comes, one that fails, and one that fails then."""
    shelves = ("a dearer shop read last", "the middle one, read last, is refused: live")
    for word in (None, DRY, APPLY):
        for name in shelves:
            offers, today, lowest, line = SHELVES[name]
            want = lowest if word == APPLY else today
            for held, count, reads in (
                (Held(), "1 1 0 0 0 0 0", []),
                (_boom_read, "1 0 0 0 0 0 1", [(0,)]),
                (_then_fault(), "1 0 0 0 0 0 1", [(0,)]),
            ):
                kw = {"hold": {0: held}}
                if held is not _boom_read:
                    kw["between"] = _release_soon(held)
                with mp.context() as m:
                    store, data = _scene(m, offers)
                    _set(m, LOWEST_SWITCH, word)
                    out = _flow(
                        m,
                        caplog,
                        mod,
                        pd=data(),
                        products=[_prod(ASK_A), _vision()],
                        pair=(ASK_A, OTHER),
                        store=store,
                        clock={"t": MONO + (LATE - NOW).total_seconds()},
                        **kw,
                    )
                case = (word, name, count, out.lines)
                assert out.step == reads and out.count == count, case
                assert _numbers(caplog) == (_line(line) if word else []), case
                if isinstance(want, str):
                    assert out.reasons[0] == want and _snap(out.pd) == _snap(
                        data()
                    ), case
                else:
                    shown = out.pd[0]["price"]
                    assert (shown["retailer"], shown["amount"]) == (
                        offers[want][0],
                        offers[want][2],
                    ), case


def rule_w19(mp, caplog, mod):
    """The display check itself refuses the lowest price for its amount; it is asked with the name
    that is shown to the user and not with a shop's title."""
    from app.services import price_service as ps

    offers = ((A, 1, 27.0), (B, 1.2, 22.0), (X, 1.4, 26.0))
    names = []
    for floor, place, line in ((False, 1, (1, 10, 0, 0)), (True, 2, (1, 0, 0, 1))):
        for word in (None, DRY, APPLY):
            with mp.context() as m:
                store, data = _scene(m, offers)
                if floor:  # an invented house with the lower limit of the known ones
                    m.setattr(ps, "FRAGRANCE_BRAND_KEYWORDS", {"testhouse alpha"})
                    assert ps.is_implausible_low_fragrance_price(ASK_A, 22.0)
                    assert not ps.is_implausible_low_fragrance_price(ASK_A, 26.0)
                asked = ps.is_price_showable

                def _spy(name, shown, *args, _asked=asked, **kw):
                    names.append((name, (shown or {}).get("title")))
                    return _asked(name, shown, *args, **kw)

                m.setattr(ps, "is_price_showable", _spy)
                _set(m, LOWEST_SWITCH, word)
                out = _run(m, caplog, mod, store, pd=data(), now=LATE)
            host, _days, amount = offers[place if word == APPLY else 0]
            price = out.pd[0]["price"]
            assert (price["retailer"], price["amount"]) == (host, amount), (floor, word)
            assert _numbers(caplog) == (_line(line) if word else []), (floor, word)
    stored = {(name, title) for name, title in names if title == F_NAME}
    assert stored == {(_pd(ASK_A)["full_name"], F_NAME)} and F_NAME != ASK_A, stored


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------


def _hold(rule, mp, caplog):
    """The rule, all its comparisons on ONE event loop: every loop takes two local ports of the
    machine, and they stay closed for two minutes after it."""
    with asyncio.Runner() as runner, mp.context() as m:

        def _run_here(main):
            return runner.run(main, context=contextvars.copy_context())

        m.setattr(asyncio, "run", _run_here)
        rule(m, caplog, _mod())


def test_w01_without_the_switch_the_shop_read_last(monkeypatch, caplog):
    """W01 CONTROL: every shelf: today's answer and no line of the unit."""
    _hold(rule_w01, monkeypatch, caplog)


def test_w02_apply_shows_the_lowest_of_the_late_ones(monkeypatch, caplog):
    """W02 RED: every shelf, with the queries of today."""
    _hold(rule_w02, monkeypatch, caplog)


def test_w03_dry_shows_the_price_of_today(monkeypatch, caplog):
    """W03 RED (the line): every shelf: today's answer word for word, and the numbers."""
    _hold(rule_w03, monkeypatch, caplog)


def test_w04_the_early_read_gives_the_same(monkeypatch, caplog):
    """W04 RED: every shelf and word: the early read's answer is the step's own, unread."""
    _hold(rule_w04, monkeypatch, caplog)


def test_w05_the_edge_of_the_hours(monkeypatch, caplog):
    """W05 RED: to the second, whatever the age of the newer price."""
    _hold(rule_w05, monkeypatch, caplog)


def test_w06_what_the_hours_count_from(monkeypatch, caplog):
    """W06 RED: the newest price that came through; never now."""
    _hold(rule_w06, monkeypatch, caplog)


def test_w07_ties(monkeypatch, caplog):
    """W07 RED: the same amount: the one read later, then the name of the shop."""
    _hold(rule_w07, monkeypatch, caplog)


def test_w08_the_words_of_the_switch(monkeypatch, caplog):
    """W08 RED: two words, read at every call; any other word is off."""
    _hold(rule_w08, monkeypatch, caplog)


def test_w09_a_fault(monkeypatch, caplog):
    """W09 RED: of the count or of the order: today's price and one line."""
    _hold(rule_w09, monkeypatch, caplog)


def test_w10_the_switch_is_read_only_where_it_can_matter(monkeypatch, caplog):
    """W10 RED: once where a price came through, else never."""
    _hold(rule_w10, monkeypatch, caplog)


def test_w11_random_shelves(monkeypatch, caplog):
    """W11 RED: 160 shelves, with and without both switches, against a model written by hand."""
    _hold(rule_w11, monkeypatch, caplog)


def test_w12_no_line_names_anything(monkeypatch, caplog):
    """W12 RED (their number): no product, shop or amount in a line of the module."""
    _hold(rule_w12, monkeypatch, caplog)


def _with_the_switch(mp, caplog, row, word):
    mp.setenv(LOWEST_SWITCH, word)
    given = {"mp": mp, "caplog": caplog, "mod": _mod(), "value": None}
    RULES[row](*[given[name] for name in inspect.signature(RULES[row]).parameters])


@pytest.mark.parametrize("row", sorted(RULES))
def test_w13_the_rules_of_the_step_hold_with_dry(monkeypatch, caplog, row):
    """W13 CONTROL: the seven files of the step, word for word, no exception."""
    _with_the_switch(monkeypatch, caplog, row, DRY)


@pytest.mark.parametrize("row", [row for row in RULES if row not in CHANGED])
def test_w14_the_rules_of_the_step_hold_with_apply(monkeypatch, caplog, row):
    """W14 CONTROL: the seven files of the step, but for the rows of CHANGED."""
    _with_the_switch(monkeypatch, caplog, row, APPLY)


@pytest.mark.parametrize("row", sorted(CHANGED))
def test_w14b_each_exception_is_real(monkeypatch, caplog, row):
    """W14b RED: a rule named as an exception does fail with "apply"."""
    assert row in RULES
    with pytest.raises(AssertionError):
        _with_the_switch(monkeypatch, caplog, row, APPLY)


def test_w15_the_numbers(monkeypatch, caplog):
    """W15 RED: the number of seconds; the seven days stay."""
    _hold(rule_w15, monkeypatch, caplog)


def test_w16_two_bottles(monkeypatch, caplog):
    """W16 RED: each bottle has its own order, its own price and its own line."""
    _hold(rule_w16, monkeypatch, caplog)


def test_w17_the_offer_rules_run_once(monkeypatch, caplog):
    """W17 RED: no word has them asked more often; the last checks once for each price that came
    through, and once more with "dry"."""
    _hold(rule_w17, monkeypatch, caplog)


def test_w18_an_early_read_that_is_late_or_fails(monkeypatch, caplog):
    """W18 RED: the same price and the same line with each word."""
    _hold(rule_w18, monkeypatch, caplog)


def test_w19_the_display_check_refuses_an_amount(monkeypatch, caplog):
    """W19 RED: the next price is shown; the check is asked with the asked name."""
    _hold(rule_w19, monkeypatch, caplog)


def test_w20_a_fault_at_one_place(monkeypatch, caplog):
    """W20 RED: of one shop's last checks, or of one choice while an early read is taken."""
    _hold(rule_w20, monkeypatch, caplog)
