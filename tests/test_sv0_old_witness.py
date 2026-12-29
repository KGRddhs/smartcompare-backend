"""OLD-WITNESS: a price of 8 to 14 days may speak against a younger one (rows O01 to O11).

ENABLE_SV0_OLD_WITNESS (absent or any word that is not a yes: off; read per call and only where the
newest price of the bottle at a shop is older than seven days). Off, only prices of at most seven days
are held against each other. On, a price has to stand in the rule against far prices twice: among those
prices, as before, and once more with the witnesses beside them. A witness is a shop's price of more than
seven and at most fourteen days, if the shop itself was not read since. So a witness only holds a price
back: it settles no doubt between two younger ones, is not shown for it, and what it holds back does not
open the longer look of PRICE-LIFE either. Another shop's price of this week can then be shown, also a
higher one, and also where a last check gave none before.

RED rows fail at the base on an assertion; CONTROL rows pass at the base and after the build. Each row is
a module-level ``rule_<row>(mp, caplog, mod)`` called by its test (the pattern of the SV0 files). Most of
them go through the shelves of SHELVES and AGED: one stored bottle each, with the offer that is shown today
and the one that is shown with the switch on.

The harness (the in-memory store, the fake service-role client and the run) is the one of
tests/test_sv0_match.py, the shelf the one of tests/test_sv0_lowest_first.py. Rule P: invented houses and
names on made-up hosts under the reserved endings .example and .test; no page of a real shop. Hygiene: pure
ASCII, LF.
"""

from __future__ import annotations

import importlib
import inspect
import os
import random
import statistics

import pytest

from tests.test_sv0_early_read import FILES, RULES, SIZE_SWITCH, _flow
from tests.test_sv0_lowest_first import (
    A,
    APPLY,
    B,
    C,
    DISPLAY,
    DRY,
    EARLY_SWITCH,
    LIVE,
    LOWEST_SWITCH,
    SAME_SHOP,
    SOLD_OUT,
    TITLE,
    X,
    Y,
    _answer,
    _hold,
    _line,
    _numbers,
    _scene,
    _set,
)
from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    ASK_A,
    BRAND_A,
    F_ID,
    F_NAME,
    MONO,
    NOW,
    OTHER,
    QH_BETA,
    QH_BETA_ID,
    Store,
    _mod,
    _prod,
    _run,
    _snap,
    _vision,
)
from tests.test_sv0_price_life import LATE, LIFE_SWITCH, _read_since, _url

WITNESS_SWITCH = "ENABLE_SV0_OLD_WITNESS"
ON = "true"
ON_VALUES = (ON, "1", "yes", "on", "  TRUE  ")
OFF_VALUES = (None, "", "false", "0", "off", "no", "maybe", "apply")
FAR = "far_price"
SECOND = 1 / 86400  # in days
WALK = 6 / 24  # one walk of a shop, in days
LIST, SALE = {"lvs": "list"}, {"lvs": "sale"}

# the offers (shop, days since it was read, amount, facts of its row; "since": when the shop was read for
# another bottle, "shop": facts of the shop's own row, "url": the page's address); what is shown today and
# with the switch on (the place of the offer, or the reason word)
SHELVES = {
    "alone": (((A, 1, 20.0),), 0, 0),
    # one and a half times away, and a little more, on both sides
    "an older one, near": (((A, 1, 20.0), (B, 10, 30.0)), 0, 0),
    "an older one, far": (((A, 1, 20.0), (B, 10, 30.1)), 0, FAR),
    # (the word tells what held the price back, whatever the first shop by name has)
    "an older one, far, and first by name": (((B, 1, 20.0), (A, 10, 30.1)), 0, FAR),
    "a lower older one, near": (((A, 1, 30.0), (B, 10, 20.0)), 0, 0),
    "a lower older one, far": (((A, 1, 30.1), (B, 10, 20.0)), 0, FAR),
    # from three prices on the middle one counts
    "two against an older one": (((A, 1, 20.0), (B, 2, 21.0), (C, 10, 60.0)), 0, 0),
    "two older ones against one": (((A, 1, 20.0), (B, 9, 40.0), (C, 10, 41.0)), 0, FAR),
    "older ones on both sides": (((A, 1, 30.0), (B, 9, 19.0), (C, 10, 46.0)), 0, 0),
    "the one read last is held back": (
        ((A, 1, 20.0), (B, 2, 29.0), (C, 9, 44.0), (X, 10, 45.0)),
        0,
        1,
    ),
    # (and it can be a higher one)
    "a higher one in its place": (
        ((A, 1, 21.0), (B, 2, 30.0), (C, 3, 44.0), (X, 10, 60.0)),
        0,
        1,
    ),
    # a last check rules it out anyway, and today nothing is shown: held back before that check, it leaves its
    # place to another shop's price of this week
    "gained: the shop of the live result": (
        ((A, 1, 30.0, LIVE), (B, 2, 20.0), (C, 9, 19.0), (X, 10, 18.0)),
        SAME_SHOP,
        1,
    ),
    "gained: a title of another size": (
        ((A, 1, 30.0, TITLE), (B, 2, 20.0), (C, 9, 19.0), (X, 10, 18.0)),
        "title_size",
        1,
    ),
    "gained: the display check": (
        ((A, 1, 30.0, DISPLAY), (B, 2, 20.0), (C, 9, 19.0), (X, 10, 18.0)),
        "not_showable",
        1,
    ),
    "the other one is held back": (
        ((A, 1, 29.0), (B, 2, 20.0), (C, 9, 44.0), (X, 10, 45.0)),
        0,
        0,
    ),
    "both are held back": (
        ((A, 1, 20.0), (B, 2, 21.0), (C, 9, 44.0), (X, 10, 45.0), (Y, 11, 46.0)),
        0,
        FAR,
    ),
    # it settles no doubt between two younger ones
    "between two": (((A, 1, 20.0), (B, 2, 40.0), (C, 10, 28.0)), FAR, FAR),
    "between two, the older shop first": (
        ((B, 1, 20.0), (C, 2, 40.0), (A, 10, 28.0)),
        "age",
        "age",
    ),
    "two between two": (
        ((A, 1, 20.0), (B, 2, 40.0), (C, 9, 28.0), (X, 10, 29.0)),
        FAR,
        FAR,
    ),
    # the shop was read since: its older price is known to be over
    "read since": (((A, 1, 20.0), (B, 10, 60.0, {"since": 2})), 0, 0),
    "read in the same walk": (
        ((A, 1, 20.0), (B, 10, 60.0, {"since": 10 - WALK})),
        0,
        FAR,
    ),
    "read a second after it": (
        ((A, 1, 20.0), (B, 10, 60.0, {"since": 10 - WALK - SECOND})),
        0,
        0,
    ),
    "one of two was read since": (
        ((A, 1, 20.0), (B, 9, 60.0, {"since": 1}), (C, 10, 61.0)),
        0,
        FAR,
    ),
    # it was read for the same bottle, whatever that row is worth
    "a younger row without an amount": (
        ((A, 1, 20.0), (B, 3, None), (B, 10, 60.0)),
        0,
        0,
    ),
    "an older price of the same shop": (((A, 1, 20.0), (A, 10, 60.0)), 0, 0),
    # the edges of its age
    "seven days": (((A, 1, 20.0), (B, 7, 60.0)), FAR, FAR),
    "a second more than seven days": (((A, 1, 20.0), (B, 7 + SECOND, 60.0)), 0, FAR),
    "fourteen days": (((A, 1, 20.0), (B, 14, 60.0)), 0, FAR),
    "a second more than fourteen days": (((A, 1, 20.0), (B, 14 + SECOND, 60.0)), 0, 0),
    # the checks of a price that only speaks, and no others
    "sold out": (((A, 1, 20.0), (B, 10, 60.0, SOLD_OUT)), 0, FAR),
    "unknown evidence": (((A, 1, 20.0), (B, 10, 60.0, {"rung": "unknown"})), 0, FAR),
    "no terms": (((A, 1, 20.0), (B, 10, 60.0, {"shop": {"tos": {}}})), 0, FAR),
    "another market": (
        ((A, 1, 20.0), (B, 10, 60.0, {"market": "AE", "currency": "AED"})),
        0,
        0,
    ),
    "a blocked shop": (((A, 1, 20.0), (B, 10, 60.0, {"shop": {"deny": True}})), 0, 0),
    "a shop that is not live": (
        ((A, 1, 20.0), (B, 10, 60.0, {"shop": {"status": "pending"}})),
        0,
        0,
    ),
    "no amount": (((A, 1, 20.0), (B, 10, None)), 0, 0),
    "the page of another bottle": (
        ((A, 1, 20.0), (B, 10, 60.0, {"url": _url(B).replace("-edp-", "-edt-")})),
        0,
        0,
    ),
    # one shop's own prices
    "two older prices of one shop": (
        ((A, 1, 20.0), (B, 10, 60.0), (B, 10, 61.0)),
        0,
        0,
    ),
    "its sale price speaks, near": (
        ((A, 1, 20.0), (B, 10, 60.0, LIST), (B, 10, 28.0, SALE)),
        0,
        0,
    ),
    "its sale price speaks, far": (
        ((A, 1, 20.0), (B, 10, 60.0, LIST), (B, 10, 31.0, SALE)),
        0,
        FAR,
    ),
    "its newest walk speaks, far": (
        ((A, 1, 20.0), (B, 9, 60.0), (B, 12, 21.0)),
        0,
        FAR,
    ),
    "its newest walk speaks, near": (((A, 1, 20.0), (B, 9, 21.0), (B, 12, 60.0)), 0, 0),
    # there is nothing to hold back, and a witness is not shown
    "sold out itself": (((A, 1, 20.0, SOLD_OUT), (B, 10, 21.0)), "stock", "stock"),
    "only older ones": (((A, 9, 25.0), (B, 10, 26.0)), "age", "age"),
}
# the same with ENABLE_SV0_PRICE_LIFE on
AGED = {
    "life: an older one, near": (((A, 1, 20.0), (B, 10, 30.0)), 0, 0),
    "life: an older one, far": (((A, 1, 20.0), (B, 10, 30.1)), 0, FAR),
    "life: an older one, far, and first": (((B, 1, 20.0), (A, 10, 30.1)), 0, FAR),
    # what a witness holds back opens no longer look: there it would be shown itself
    "life: a witness would be shown": (
        ((A, 1, 20.0), (B, 9, 29.0), (C, 10, 45.0), (X, 11, 44.0)),
        0,
        FAR,
    ),
    # that look stays as it is where no younger price came through
    "life: only older ones": (((A, 9, 25.0), (B, 10, 26.0)), 0, 0),
    "life: older ones, far apart": (((A, 9, 25.0), (B, 10, 60.0)), FAR, FAR),
    "life: the younger one is sold out": (
        ((A, 1, 26.0, SOLD_OUT), (B, 9, 25.0), (C, 10, 60.0)),
        1,
        1,
    ),
    "life: between two": (((A, 1, 20.0), (B, 2, 40.0), (C, 10, 28.0)), FAR, FAR),
    # (the word is the one of the longer look, as today)
    "life: between two, the older shop first": (
        ((B, 1, 20.0), (C, 2, 40.0), (A, 10, 28.0)),
        FAR,
        FAR,
    ),
}
EVERY = {**SHELVES, **AGED}
# with PRICE-LOWEST: the offers, then for "dry" and for "apply" what is shown and the line of numbers, first
# with the new switch off and then with it on
ORDERS = {
    "the lowest is held back": (
        ((A, 1, 29.0), (B, 2, 20.0), (C, 9, 44.0), (X, 10, 45.0)),
        ((0, 1), (1, 30, 0, 0)),
        ((0, 0), (0, 0, 0, 0)),
    ),
    "the highest is held back": (
        ((A, 1, 30.0), (B, 2, 20.0), (C, 9, 19.0), (X, 10, 18.0)),
        ((0, 1), (1, 30, 0, 0)),
        ((1, 1), (0, 0, 0, 0)),
    ),
    # it speaks as well where the rule is asked again without a refused price
    "the middle one is refused": (
        ((A, 1, 30.0, LIVE), (B, 1.2, 24.0), (C, 10, 40.0)),
        ((SAME_SHOP, 1), (0, 0, 1, 0)),
        ((SAME_SHOP, FAR), (0, 0, 0, 2)),
    ),
    "the middle one is refused, and the older one is near": (
        ((A, 1, 30.0, LIVE), (B, 1.2, 24.0), (C, 10, 36.0)),
        ((SAME_SHOP, 1), (0, 0, 1, 0)),
        ((SAME_SHOP, 1), (0, 0, 1, 0)),
    ),
}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    names = {WITNESS_SWITCH, LOWEST_SWITCH, LIFE_SWITCH, EARLY_SWITCH, SIZE_SWITCH}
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


def _shelf(m, offers):
    """The store of a shelf and a maker of its product data."""
    plain, after = [], []
    for n, (host, days, amount, *more) in enumerate(offers):
        facts = more[0] if more else {}
        if isinstance(facts, dict):
            facts = dict(facts)
            after += [
                (n, host, key, facts.pop(key))
                for key in ("url", "shop", "since")
                if key in facts
            ]
        plain.append((host, days, amount, *([facts] if facts else [])))
    store, data = _scene(m, plain)
    for n, host, key, value in after:
        if key == "url":
            store.offers[n]["canonical_url"] = value
        elif key == "shop":
            store.shop(host, **value)
        else:
            _read_since(store, host, value)
    return store, data


def _ask(mp, caplog, mod, offers, on, *, word=None, life=None):
    """One comparison over a shelf, with the new switch at ``on``."""
    with mp.context() as m:
        store, data = _shelf(m, offers)
        _set(m, WITNESS_SWITCH, on)
        _set(m, LOWEST_SWITCH, word)
        _set(m, LIFE_SWITCH, life)
        out = _run(m, caplog, mod, store, pd=data(), now=LATE)
    out.before, out.numbers = data(), _numbers(caplog)
    return out


def _life(name):
    return "true" if name in AGED else None


def _shown(out):
    """The shop whose stored price is shown, or None."""
    price = out.pd[0]["price"] or {}
    return price.get("retailer") if price.get("_cached") else None


# ---------------------------------------------------------------------------
# the rules
# ---------------------------------------------------------------------------


def rule_o01(mp, caplog, mod):
    for name, (offers, today, _with_it) in EVERY.items():
        out = _ask(mp, caplog, mod, offers, None, life=_life(name))
        _answer(out, offers, today, name)
        assert out.warnings == [] and out.errors == [], name


def rule_o02(mp, caplog, mod):
    for name, (offers, _today, with_it) in EVERY.items():
        off = _ask(mp, caplog, mod, offers, None, life=_life(name))
        out = _ask(mp, caplog, mod, offers, ON, life=_life(name))
        _answer(out, offers, with_it, name)
        assert out.warnings == [] and out.errors == [] and out.numbers == [], name
        assert len(out.lines) == len(off.lines) == 1, (name, out.lines)
        assert out.client.queries == off.client.queries, name  # no read is added
        assert out.client.rpcs == [], name


def rule_o03(mp, caplog, mod):
    offers = SHELVES["an older one, far"][0]
    words = [(value, 0) for value in OFF_VALUES] + [(value, FAR) for value in ON_VALUES]
    random.Random(3).shuffle(words)
    for value, want in words:  # read again at every call
        _answer(_ask(mp, caplog, mod, offers, value), offers, want, repr(value))


def rule_o04(mp, caplog, mod):
    for name, (offers, *asked) in ORDERS.items():
        for on, (places, line) in zip((None, ON), asked, strict=True):
            for word, want in zip((DRY, APPLY), places, strict=True):
                out = _ask(mp, caplog, mod, offers, on, word=word)
                _answer(out, offers, want, (name, on, word))
                assert out.numbers == _line(line), (name, on, word)


def _both(mp, caplog, mod, offers, on, word, life):
    """The answer of the step's own read and the one of an early read."""
    got = []
    for early in (None, "true"):
        with mp.context() as m:
            store, data = _shelf(m, offers)
            _set(m, WITNESS_SWITCH, on)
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
        got.append((_snap(out.pd), out.reasons, _numbers(caplog)))
        assert (out.early, out.step) == (([(0,)], []) if early else ([], [(0,)]))
    return got


def rule_o05(mp, caplog, mod):
    shelves = [
        (name, offers, _life(name), None, on)
        for name, (offers, _today, on) in EVERY.items()
    ]
    for name, (offers, _off, (places, _line_on)) in ORDERS.items():
        shelves += [
            (name, offers, None, word, at)
            for word, at in zip((DRY, APPLY), places, strict=True)
        ]
    for name, offers, life, word, want in shelves:
        own, early = _both(mp, caplog, mod, offers, ON, word, life)
        assert own == early, (name, word)
        if isinstance(want, str):
            assert own[1][0] == want, (name, word, own[1])
        else:
            assert '"retailer": "%s"' % offers[want][0] in own[0], (name, word, own[0])


def rule_o06(mp, caplog, mod):
    reads, real = [], os.getenv
    asked = {  # how many shops have a newest price that is older than seven days, and were not read since
        "alone": 0,
        "seven days": 0,
        "read since": 0,
        "a younger row without an amount": 0,
        "an older one, near": 1,
        "a second more than fourteen days": 1,
        "two older ones against one": 2,
    }

    def _spy(name, *default):
        reads.append(name)
        return real(name, *default)

    for on in (None, ON):
        for name, times in asked.items():
            with mp.context() as m:
                m.setattr(os, "getenv", _spy)
                reads.clear()
                _ask(m, caplog, mod, SHELVES[name][0], on)
            assert reads.count(WITNESS_SWITCH) == times, (on, name)
    # the longer look does not ask it, and neither does a step that is off
    with mp.context() as m:
        m.setattr(os, "getenv", _spy)
        reads.clear()
        _ask(m, caplog, mod, AGED["life: only older ones"][0], ON, life="true")
        assert reads.count(WITNESS_SWITCH) == 2, reads
        store, data = _shelf(m, SHELVES["an older one, far"][0])
        m.setenv(WITNESS_SWITCH, ON)
        reads.clear()
        out = _run(m, caplog, mod, store, pd=data(), now=LATE, switch=None)
        assert out.lines == [] and out.client.queries == []
        assert WITNESS_SWITCH not in reads, reads


def _fits(amount, prices):
    """Whether this one of the prices is near the other one, or near the middle one of three or more:
    written by hand."""
    if len(prices) == 2:
        return max(prices) <= 1.5 * min(prices)
    middle = statistics.median(prices)
    return middle / 1.5 <= amount <= 1.5 * middle


def _model(shops):
    """(The shops whose price came through today's rules, those of them that no witness holds back):
    written by hand."""
    young = {h: facts[1] for h, facts in shops.items() if facts[0] <= 7}
    old = [
        amount
        for days, amount, _ok, since in shops.values()
        if 7 < days <= 14 and not since
    ]
    fine = [
        h
        for h, amount in young.items()
        if shops[h][2] and not shops[h][3] and _fits(amount, [*young.values()])
    ]
    left = [h for h in fine if not old or _fits(young[h], [*young.values(), *old])]
    return fine, left


YOUNG_DAYS = (0.5, 1, 1.5, 3, 5, 6.5)
OLD_DAYS = (7.5, 8, 9, 10, 12, 13.5, 15)
AMOUNTS = (20.0, 22.0, 25.0, 28.0, 30.0)
#: what the older prices of a shelf are: the same amounts, or all of them higher or lower
OLD_AMOUNTS = (AMOUNTS, (40.0, 44.0, 46.0, 48.0), (12.0, 14.0, 15.0, 17.0))


def _shops(rng):
    """Two to five shops: days, amount, whether it is in stock, whether the shop was read since."""
    older, out = rng.choice(OLD_AMOUNTS), {}
    for host in rng.sample((A, B, C, X, Y), rng.choice((2, 3, 4, 5, 5))):
        old = rng.random() < 0.5
        days = rng.choice(OLD_DAYS if old else YOUNG_DAYS)
        amount = rng.choice(older if old else AMOUNTS)
        out[host] = days, amount, rng.random() < 0.9, rng.random() < 0.15
    return out


def rule_o07(mp, caplog, mod):
    rng = random.Random(20261229)
    seen = {"as today": 0, "another": 0, "held back": 0, "no look": 0, "longer look": 0}
    for _turn in range(220):
        shops = _shops(rng)
        shelf = [
            (host, days, amount, {"in_stock": ok, **({"since": 0.1} if since else {})})
            for host, (days, amount, ok, since) in shops.items()
        ]
        fine, left = _model(shops)
        for life in (None, "true"):
            off = _ask(mp, caplog, mod, shelf, None, life=life)
            out = _ask(mp, caplog, mod, shelf, ON, life=life)
            today, got = _shown(off), _shown(out)
            if not fine:
                # no younger price came through: nothing changes, the longer look too
                assert _snap(out.pd) == _snap(off.pd), (shops, life)
                assert out.lines == off.lines, (shops, life)
                seen["longer look"] += got is not None
                continue
            order = sorted(left, key=lambda h: (shops[h][0], shops[h][1], h))
            assert today in fine and got == (order[0] if order else None), (shops, life)
            kind = "as today" if got == today else "another" if got else "held back"
            seen["no look" if life and not got else kind] += 1
    assert min(seen.values()) >= 10, seen


def rule_o08(mp, caplog, mod):
    # each bottle has its own witnesses; a shop that was read for one of them was read
    names = ((F_ID, BRAND_A, F_NAME), (QH_BETA_ID, "Testhouse Beta", QH_BETA))
    for shelves, want in (
        ((((A, 1, 20.0), (B, 10, 60.0)), ((X, 1, 30.0), (C, 10, 31.0))), (None, X)),
        ((((A, 1, 20.0), (B, 10, 60.0)), ((X, 1, 30.0), (B, 3, 31.0))), (A, X)),
        ((((A, 1, 20.0), (B, 10, 60.0)), ((X, 1, 30.0), (B, 10, 60.0))), (None, None)),
    ):
        store = Store()
        for name, offers in zip(names, shelves, strict=True):
            size = store.variant(store.product(*name))
            for host, days, amount in offers:
                url = _url(host)
                if name[0] != F_ID:
                    url = url.replace("alpha-ember-nine", "beta-quiet-harbour")
                store.offer(size, host, url, amount=amount, days=days, now=LATE)
        for early in (None, "true"):
            clock = {"t": MONO + (LATE - NOW).total_seconds()}
            with mp.context() as m:
                m.setenv(WITNESS_SWITCH, ON)
                out = _flow(m, caplog, mod, store=store, early=early, clock=clock)
            got = [(pd["price"] or {}).get("retailer") for pd in out.pd]
            assert tuple(got) == want, (shelves, early, out.lines)


def rule_o09(mp, caplog, mod):
    offers = ((A, 1, 23.5), (B, 10, 36.75))
    out = _ask(mp, caplog, mod, offers, ON)
    _answer(out, offers, FAR)
    mine = [r.getMessage() for r in caplog.records if r.name == mod.__name__]
    assert mine == out.lines and len(mine) == 1, mine
    for private in ("shop-", "house", "Ember", "23.5", "36", "2026"):
        assert private not in mine[0], mine


def rule_o10(mp, caplog, mod):
    # today's number of questions: the older price is asked once more, and nothing else
    count, real = [], mod._offer_reason

    def _counted(*args, **kw):
        count.append(args[2]["seen"])
        return real(*args, **kw)

    for name, more in (("alone", 0), ("read since", 0), ("an older one, near", 1)):
        asked = []
        for on in (None, ON):
            with mp.context() as m:
                m.setattr(mod, "_offer_reason", _counted)
                count.clear()
                _ask(m, caplog, mod, SHELVES[name][0], on)
            asked.append(len(count))
        assert asked[1] == asked[0] + more, (name, asked)


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------


def test_o01_without_the_switch_nothing_changes(monkeypatch, caplog):
    """O01 CONTROL: every shelf: today's answer."""
    _hold(rule_o01, monkeypatch, caplog)


def test_o02_an_older_price_only_speaks_against(monkeypatch, caplog):
    """O02 RED: every shelf with the switch: the answer, one line, the same reads of the store."""
    _hold(rule_o02, monkeypatch, caplog)


def test_o03_the_words_of_the_switch(monkeypatch, caplog):
    """O03 RED: the house's yes-words, read at every call; any other word is off."""
    _hold(rule_o03, monkeypatch, caplog)


def test_o04_with_the_lowest_first(monkeypatch, caplog):
    """O04 RED: PRICE-LOWEST orders what is left, and its second question knows the witnesses."""
    _hold(rule_o04, monkeypatch, caplog)


def test_o05_the_early_read_gives_the_same(monkeypatch, caplog):
    """O05 RED: every shelf: an early read and the step's own read answer alike."""
    _hold(rule_o05, monkeypatch, caplog)


def test_o06_where_the_switch_is_read(monkeypatch, caplog):
    """O06 RED: only for a shop whose newest price of the bottle is older than seven days."""
    _hold(rule_o06, monkeypatch, caplog)


def test_o07_random_shelves(monkeypatch, caplog):
    """O07 RED: 220 shelves against a model written by hand, with PRICE-LIFE off and on."""
    _hold(rule_o07, monkeypatch, caplog)


def test_o08_two_bottles(monkeypatch, caplog):
    """O08 RED: each bottle has its own witnesses."""
    _hold(rule_o08, monkeypatch, caplog)


def test_o09_no_line_names_anything(monkeypatch, caplog):
    """O09 RED (its answer): one line, and no name, shop, amount or date in it."""
    _hold(rule_o09, monkeypatch, caplog)


def test_o10_the_work(monkeypatch, caplog):
    """O10 RED: one question more for an older price, none for a shop that was read since."""
    _hold(rule_o10, monkeypatch, caplog)


@pytest.mark.parametrize("row", sorted(RULES))
def test_o11_the_rules_of_the_step_hold(monkeypatch, caplog, row):
    """O11 CONTROL: the seven files of the step, word for word, with the switch on."""
    monkeypatch.setenv(WITNESS_SWITCH, ON)
    given = {"mp": monkeypatch, "caplog": caplog, "mod": _mod(), "value": None}
    RULES[row](*[given[name] for name in inspect.signature(RULES[row]).parameters])
