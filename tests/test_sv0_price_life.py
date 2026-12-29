"""PRICE-LIFE: a stored price may be 14 days old where no younger one answers (rows L01 to L25).

ENABLE_SV0_PRICE_LIFE (default OFF, the house boolean idiom, read per call and only where no
shop's price of at most seven days came through the offer rules): the same rows are then asked
once more with 14 days as the age limit. No read is added and every rule stays; one comes on top:
an older price that is more than one and a half times away from any shop's price of at most seven
days is refused, and all are where two of those are so far from each other. A slot that is filled
without the switch is filled with the same price with it. The reason word of a shown price older
than seven days is served_old.

RED rows fail at the base on an assertion (the base refuses age); CONTROL rows pass at the base
and after the build. Each row is a module-level ``rule_<row>(mp, caplog, mod)`` called by its
test (the pattern of the SV0 files) and sets the new switch itself.

The harness (the in-memory store, the fake service-role client and the run) is the one of
tests/test_sv0_match.py. Rule P: invented houses and names on made-up hosts under the reserved
endings .example and .test; no page of a real shop. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import importlib
import inspect
import os
import random
import re
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.test_sv0_early_read import FILES, RULES, _flow
from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    ASK_A,
    BRAND_A,
    F_ID,
    F_NAME,
    F_URL,
    HOST_A,
    HOST_B,
    HOST_C,
    KNOWN,
    MONO,
    NOW,
    OTHER,
    QH_BETA,
    QH_BETA_ID,
    QH_BETA_URL,
    Store,
    _iso,
    _mod,
    _no_house,
    _pd,
    _price_f,
    _prod,
    _run,
    _snap,
    _vision,
)

LIFE_SWITCH = "ENABLE_SV0_PRICE_LIFE"
EARLY_SWITCH = "ENABLE_SV0_EARLY_READ"
ON_VALUES = ("true", "1", "yes", "on", "  TRUE  ")
OFF_VALUES = (None, "", "0", "false", "off", "no", "maybe")
ON = ON_VALUES[0]
OLD = "served_old"
HOST_X, HOST_Y = "shop-x.example", "shop-y.example"
LATE = datetime(2026, 12, 28, 6, 0, 0, tzinfo=timezone.utc)
CLIENT = Path(__file__).resolve().parents[1] / "SmartCompareApp" / "src" / "services"
#: the rules of the seven files that do not hold with the switch on: the cause
CHANGED = {"offer.r18": "the row of the seven-day limit itself"}
#: the rules of the seven files that do not hold for older prices, seven days later: the cause
LATER = {
    "offer.r18": "the row of the seven-day limit itself, and of dates ahead of the clock",
    "read.r32": "the thirty days that are read follow the clock",
}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    names = {
        LIFE_SWITCH,
        EARLY_SWITCH,
        "ENABLE_SV0_SIZE_PEND",
        "ENABLE_SV0_SIZE_PEND_STOCK",
        "ENABLE_SV0_MARKET_BOUND",
    }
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


def _url(host):
    """The F product's address on another made-up host (the address rule holds)."""
    return F_URL.replace(HOST_A, host)


def _store(*offers, now=LATE):
    """The F product's 100 ml size with one offer per (host, days, amount[, facts of the offer;
    "shop" holds facts of the shop's row])."""
    store = Store()
    store.product(F_ID, BRAND_A, F_NAME)
    size = store.variant(F_ID)
    for host, days, amount, *more in offers:
        facts = dict(more[0]) if more else {}
        shop, url = facts.pop("shop", None), facts.pop("url", _url(host))
        store.offer(size, host, url, amount=amount, days=days, now=now, **facts)
        if shop is not None:
            store.shop(host, **shop)
    return store


def _read_since(store, host, days):
    """The shop was read again: another product of it, seen ``days`` ago."""
    pid = store.product(
        "fragrances|gamma+testhouse|%s|EDT" % host.split(".")[0],
        "Testhouse Gamma",
        "Testhouse Gamma Other Line EDT 50ml",
        conc="EDT",
    )
    size = store.variant(pid, size=50, conc="EDT")
    url = "https://" + host + "/products/testhouse-gamma-other-line-edt-50ml"
    store.offer(size, host, url, amount=12.0, days=days, now=LATE)
    return store


def _switch(mp, value):
    """The new switch: unset (None) or set to the given word."""
    if value is None:
        mp.delenv(LIFE_SWITCH, raising=False)
    else:
        mp.setenv(LIFE_SWITCH, value)


def _ask(mp, caplog, mod, store, life, **kw):
    _switch(mp, life)
    kw.setdefault("now", LATE)
    return _run(mp, caplog, mod, store, **kw)


def _shown(out, price, word):
    """The slot is filled with exactly this price; the other slot and the log are quiet."""
    assert out.r0 == word, out.lines
    want = _pd(
        ASK_A, price=price, best_price=price["amount"], retailer=price["retailer"]
    )
    assert _snap(out.pd) == _snap([want, _pd(OTHER)]), out.pd
    assert out.warnings == [] and out.errors == []


def _refused(out, word):
    """The slot stays as it was, with this reason."""
    assert out.r0 == word, out.lines
    assert _snap(out.pd) == _snap([_pd(ASK_A), _pd(OTHER)]), out.pd


def _price(host, days, amount, now=LATE):
    return _price_f(amount=amount, host=host, url=_url(host), days=days, now=now)


# ---------------------------------------------------------------------------
# the rules
# ---------------------------------------------------------------------------


def rule_l01(mp, caplog, mod):
    store = _store((HOST_A, 10, 25.0))
    _refused(_ask(mp, caplog, mod, store, None), "age")
    out = _ask(mp, caplog, mod, store, ON)
    _shown(out, _price(HOST_A, 10, 25.0), OLD)
    assert out.pd[0]["price"]["as_of"] == "2026-12-18T06:00:00Z"
    assert out.lines == ["[SV0] slots=1 served=1 r0=served_old r1=vision ms=0"]


EDGES = (  # the age of the one price; the word without the switch and with it
    (timedelta(days=7, seconds=-1), "served", "served"),
    (timedelta(days=7), "served", "served"),
    (timedelta(days=7, seconds=1), "age", OLD),
    (timedelta(days=14), "age", OLD),
    (timedelta(days=14, seconds=1), "age", "age"),
    (timedelta(days=29), "age", "age"),
)


def rule_l02(mp, caplog, mod):
    for age, today, longer in EDGES:
        store = _store((HOST_A, 0, 25.0, {"seen": _iso(LATE - age)}))
        for life, word in ((None, today), (ON, longer)):
            out = _ask(mp, caplog, mod, store, life)
            assert out.r0 == word, (age, life, out.lines)
            assert (out.pd[0]["price"] is None) is (word == "age"), (age, life)


YOUNG_FIRST = (  # the offers; the shop and the price shown with and without the switch
    (((HOST_A, 6.9, 27.0), (HOST_B, 7.5, 25.0)), (HOST_A, 6.9, 27.0)),
    (((HOST_A, 10, 25.0), (HOST_B, 2, 27.0)), (HOST_B, 2, 27.0)),
    (((HOST_A, 9, 20.0), (HOST_B, 3, 27.0), (HOST_X, 2, 28.0)), (HOST_X, 2, 28.0)),
    # three young shops are judged by the middle price, as today
    (((HOST_A, 3, 20.0), (HOST_B, 2, 27.0), (HOST_X, 3, 40.0)), (HOST_B, 2, 27.0)),
    # an older price far from the young one says nothing against it
    (((HOST_A, 2, 25.0), (HOST_B, 9, 60.0)), (HOST_A, 2, 25.0)),
    (((HOST_A, 9, 60.0), (HOST_B, 9, 61.0), (HOST_X, 2, 25.0)), (HOST_X, 2, 25.0)),
)


def rule_l03(mp, caplog, mod):
    for offers, best in YOUNG_FIRST:
        outs = [_ask(mp, caplog, mod, _store(*offers), life) for life in (None, ON)]
        for out in outs:
            _shown(out, _price(*best), "served")
        assert outs[0].lines == outs[1].lines, offers


GONE, PENDING = {"in_stock": False}, {"shop": {"tos": {"verdict": "pending"}}}
#: an hour to each side of the seven days: one reading of a shop on both sides of the line
INSIDE, OUTSIDE = 7 - 1 / 24, 7 + 1 / 24
CONTRADICTED = (  # young prices too far apart; the word with and without the switch
    (((HOST_A, 2, 25.0), (HOST_B, 1, 60.0), (HOST_X, 10, 26.0)), "far_price"),
    (((HOST_A, 2, 25.0), (HOST_B, 1, 60.0), (HOST_X, 10, 61.0)), "far_price"),
    # one of them cannot be shown itself
    (((HOST_A, 2, 25.0), (HOST_B, 1, 60.0, GONE), (HOST_X, 10, 26.0)), "far_price"),
    # a shop's young price keeps its voice beside an older row of the same reading
    (
        ((HOST_A, 2, 25.0), (HOST_B, INSIDE, 60.0), (HOST_B, OUTSIDE, 75.0)),
        "far_price",
    ),
    (
        ((HOST_A, 2, 60.0), (HOST_B, INSIDE, 25.0), (HOST_B, OUTSIDE, 31.0)),
        "far_price",
    ),
    (
        (
            (HOST_A, 2, 25.0, GONE),
            (HOST_B, INSIDE, 60.0),
            (HOST_B, OUTSIDE, 75.0),
            (HOST_X, 10, 26.0),
        ),
        "stock",
    ),
    # none of them can
    (
        ((HOST_A, 2, 25.0, GONE), (HOST_B, 1, 60.0, PENDING), (HOST_X, 10, 26.0)),
        "stock",
    ),
    (((HOST_A, 2, 25.0, GONE), (HOST_B, 1, 60.0, GONE), (HOST_X, 10, 26.0)), "stock"),
    (
        (
            (HOST_A, 2, 25.0, GONE),
            (HOST_B, 1, 26.0, GONE),
            (HOST_C, 1, 60.0, GONE),
            (HOST_X, 10, 27.0),
        ),
        "stock",
    ),
    # two of the three are too far apart, though each is near the middle one
    (
        (
            (HOST_A, 2, 20.0, GONE),
            (HOST_B, 2, 27.0, GONE),
            (HOST_C, 2, 40.0, GONE),
            (HOST_X, 10, 28.0),
        ),
        "stock",
    ),
)


def rule_l04(mp, caplog, mod):
    for offers, word in CONTRADICTED:
        for life in (None, ON):
            _refused(_ask(mp, caplog, mod, _store(*offers), life), word)
    # a young price that has left its shop's list still counts, as between young ones
    left = _store((HOST_A, 2, 25.0, GONE), (HOST_B, 5, 60.0), (HOST_X, 10, 26.0))
    _read_since(left, HOST_B, 1)
    for life in (None, ON):
        _refused(_ask(mp, caplog, mod, left, life), "stock")


BESIDE = (  # an older price at shop A beside the others; the word with the switch on
    (((HOST_B, 2, 60.0, GONE),), "far_price"),
    (((HOST_B, 2, 60.0, PENDING),), "far_price"),
    (((HOST_B, 2, 27.0, GONE),), OLD),
    # beside two others or more the middle price counts, and each young one for itself (L24)
    (((HOST_B, 11, 26.0), (HOST_X, 11, 60.0)), OLD),
    (((HOST_B, 11, 26.0), (HOST_X, 2, 60.0, GONE)), "far_price"),
    (((HOST_B, 2, 60.0, GONE), (HOST_X, 2, 61.0, GONE)), "far_price"),
    (
        ((HOST_B, 11, 26.0), (HOST_C, 2, 60.0, GONE), (HOST_X, 2, 61.0, GONE)),
        "far_price",
    ),
    (
        (
            (HOST_B, 11, 26.0),
            (HOST_C, 2, 60.0, GONE),
            (HOST_X, 2, 61.0, GONE),
            (HOST_Y, 11, 27.0),
        ),
        "far_price",
    ),
    # a shop whose newest list holds two prices for the bottle does not count, as between young ones
    (((HOST_B, 2, 60.0), (HOST_B, 2, 95.0)), OLD),
)


def rule_l05(mp, caplog, mod):
    for others, word in BESIDE:
        store = _store((HOST_A, 10, 25.0), *others)
        _refused(_ask(mp, caplog, mod, store, None), "age")
        out = _ask(mp, caplog, mod, store, ON)
        if word == OLD:
            _shown(out, _price(HOST_A, 10, 25.0), OLD)
        else:
            _refused(out, word)


def rule_l06(mp, caplog, mod):
    far = _store((HOST_A, 10, 25.0), (HOST_B, 12, 60.0))
    _refused(_ask(mp, caplog, mod, far, ON), "far_price")
    newer = _store((HOST_A, 12, 25.0), (HOST_B, 10, 27.0))
    _shown(_ask(mp, caplog, mod, newer, ON), _price(HOST_B, 10, 27.0), OLD)
    cheaper = _store((HOST_A, 10, 27.0), (HOST_B, 10, 25.0))
    _shown(_ask(mp, caplog, mod, cheaper, ON), _price(HOST_B, 10, 25.0), OLD)


def rule_l07(mp, caplog, mod):
    three = _store((HOST_A, 9, 60.0), (HOST_B, 10, 25.0), (HOST_X, 12, 26.0))
    _refused(_ask(mp, caplog, mod, three, None), "age")
    _shown(_ask(mp, caplog, mod, three, ON), _price(HOST_B, 10, 25.0), OLD)


OTHER_RULES = (  # facts of the one offer, ten days old; the word with the switch on
    ({"market": "AE"}, "market"),
    ({"currency": "AED"}, "market"),
    ({"shop": {"country": "QA"}}, "market"),
    ({"rung": "operator"}, "rung"),
    ({"in_stock": False}, "stock"),
    ({"in_stock": None}, "stock"),
    ({"shop": {"status": "blocked"}}, "shop_status"),
    ({"shop": {"deny": True}}, "shop_status"),
    ({"shop": {"tos": {"verdict": "pending"}}}, "shop_terms"),
    ({"amount": 0}, "absurd"),
    ({"amount": 2500.0}, "absurd"),
    ({"url": _url(HOST_A).replace("ember-nine", "ember-ten")}, "slug_unverified"),
    ({"url": _url(HOST_B)}, "slug_unverified"),
)


NO_HOUSE = (  # the row's house, the question, the row's title; the word
    (
        "Testoil Works",
        "Ember Nine EDP 100ml",
        "Ember Nine EDP 100ml",
        "brand_not_in_title",
    ),
    (
        KNOWN,
        "Ember EDP 100ml",
        "Testhouse Known Ember EDP 100ml",
        "asked_core_short",
    ),
)


def rule_l08(mp, caplog, mod):
    for facts, word in OTHER_RULES:
        facts = dict(facts)
        store = _store((HOST_A, 10, facts.pop("amount", 25.0), facts))
        _refused(_ask(mp, caplog, mod, store, ON), word)
    # the shop was read since and does not list the bottle any more
    store = _read_since(_store((HOST_A, 10, 25.0)), HOST_A, 2)
    _refused(_ask(mp, caplog, mod, store, ON), "left_feed")
    store = _read_since(_store((HOST_A, 13, 25.0)), HOST_A, 9)
    _refused(_ask(mp, caplog, mod, store, ON), "left_feed")
    # its newest list says sold out, an older one did not
    store = _store((HOST_A, 8, 25.0, {"in_stock": False}), (HOST_A, 12, 25.0))
    _refused(_ask(mp, caplog, mod, store, ON), "superseded")
    store = _store((HOST_A, 3, 25.0, {"in_stock": False}), (HOST_A, 9, 25.0))
    _refused(_ask(mp, caplog, mod, store, ON), "superseded")
    # two prices in one list
    store = _store((HOST_A, 10, 25.0), (HOST_A, 10, 31.0))
    _refused(_ask(mp, caplog, mod, store, ON), "collision")
    # a row from before the store's first day
    early = datetime(2026, 12, 20, 6, 0, 0, tzinfo=timezone.utc)
    store = _store((HOST_A, 12, 25.0), now=early)
    _refused(_ask(mp, caplog, mod, store, ON, now=early), "before_strict")
    # a question without a house: the shop's own words must name it, and one word is too short
    for house, asked, title, word in NO_HOUSE:
        store, slug = Store(), title.lower().replace(" ", "-")
        store.item(
            house,
            title,
            pid="fragrances|%s|%s|EDP" % (house.lower().replace(" ", "+"), slug),
            url="https://%s/products/%s" % (HOST_C, slug),
            host=HOST_C,
            days=10,
            now=LATE,
        )
        out = _ask(mp, caplog, mod, store, ON, extra=(house,), **_no_house(asked))
        assert out.r0 == word and out.pd[0]["price"] is None, out.lines


def rule_l09(mp, caplog, mod):
    live = _price_f(amount=30.0, days=0, now=LATE)
    live = {k: live[k] for k in ("amount", "currency", "source_method", "url", "title")}
    live.update(retailer=HOST_A, in_stock=False)

    def _hidden():
        return [
            _pd(ASK_A, price=dict(live), best_price=30.0, retailer=HOST_A),
            _pd(OTHER),
        ]

    store = _store((HOST_A, 10, 25.0))
    out = _ask(mp, caplog, mod, store, ON, pd=_hidden())
    assert out.r0 == "live_refused_same_shop", out.lines
    assert _snap(out.pd) == _snap(_hidden())
    out = _ask(mp, caplog, mod, _store((HOST_B, 10, 25.0)), ON, pd=_hidden())
    _shown(out, _price(HOST_B, 10, 25.0), OLD)


def rule_l10(mp, caplog, mod):
    store = _store((HOST_A, 10, 25.0))
    for words in zip(OFF_VALUES, ON_VALUES + ON_VALUES):  # read again at every call
        for value, word in zip(words, ("age", OLD)):
            out = _ask(mp, caplog, mod, store, value)
            assert out.r0 == word, (value, out.lines)


def rule_l11(mp, caplog, mod):
    reads, real = [], os.getenv
    never = (
        (_store((HOST_A, 2, 25.0)), "served"),
        (_store((HOST_A, 2, 25.0), (HOST_B, 10, 26.0)), "served"),
        (_store(), "no_offer"),
        (_store((HOST_A, 40, 25.0)), "no_offer"),
        (Store(), "no_candidate"),
    )
    once = (
        (_store((HOST_A, 10, 25.0)), OLD),
        (_store((HOST_A, 20, 25.0)), "age"),
        (_store((HOST_A, 2, 25.0, {"in_stock": False})), "stock"),
        (_store((HOST_A, 2, 25.0), (HOST_B, 1, 60.0)), "far_price"),
    )

    def _spy(name, *default):
        reads.append(name)
        return real(name, *default)

    for stores, times in ((never, 0), (once, 1)):
        for store, word in stores:
            with mp.context() as m:
                m.setattr(os, "getenv", _spy)
                reads.clear()
                out = _ask(m, caplog, mod, store, ON)
            assert out.r0 == word, out.lines
            assert reads.count(LIFE_SWITCH) == times, (word, times, reads)
    with mp.context() as m:  # the main switch off: nothing is read after it
        m.setattr(os, "getenv", _spy)
        reads.clear()
        out = _ask(m, caplog, mod, _store((HOST_A, 10, 25.0)), ON, switch=None)
        assert out.lines == [] and out.client.queries == []
        assert LIFE_SWITCH not in reads, reads


def rule_l12(mp, caplog, mod):
    store = _store((HOST_A, 10, 25.0), (HOST_B, 9, 26.0))
    off, on = (_ask(mp, caplog, mod, store, life) for life in (None, ON))
    assert (off.r0, on.r0) == ("age", OLD), (off.lines, on.lines)
    assert on.client.queries == off.client.queries and len(on.client.queries) == 7
    assert on.client.rpcs == []


def rule_l13(mp, caplog, mod):
    _switch(mp, ON)
    at = {"t": MONO + (LATE - NOW).total_seconds()}
    for early, count in ((ON, "1 1 0 0 0 0 0"), (None, None)):
        out = _flow(
            mp,
            caplog,
            mod,
            pd=[_pd(ASK_A), _pd(OTHER)],
            products=[_prod(ASK_A), _vision()],
            pair=(ASK_A, OTHER),
            store=_store((HOST_A, 10, 25.0)),
            clock=dict(at),
            early=early,
        )
        assert out.reasons == (OLD, "vision"), out.lines
        assert out.pd[0]["price"] == _price(HOST_A, 10, 25.0)
        assert (out.early, out.step) == (([(0,)], []) if early else ([], [(0,)]))
        assert count is None or out.count == count, out.counts


def rule_l15(mp, caplog, mod):
    """The offer rule asked by hand, as the import tool asks it: no age limit is handed in."""
    _switch(mp, ON)
    ps, dh = mod._ps(), mod._dh()
    for days, word in ((2, "no_candidate"), (8, "age"), (15, "age")):
        store = _store((HOST_A, days, 25.0))
        offer, shop = mod._parse_offer(store.offers[0]), store.merchants[0]
        for serve in (True, False):
            got = mod._offer_reason(
                ps, dh, offer, shop, {"now": LATE, "rows_by_variant": {}}, serve
            )
            assert got == word, (days, serve, got)


def _apart(a, b):
    return max(a, b) > 1.5 * min(a, b)


def _model(shops, limit, young_say=True):
    """The shop to show, written by hand: ``shops`` maps a host to (days, amount, in stock, read
    again since). young_say: whether each young price is asked for itself in the longer look.
    """
    pool = {
        host: amount for host, (days, amount, _s, _r) in shops.items() if days <= limit
    }
    young = [pool[h] for h in pool if shops[h][0] <= 7 < limit and young_say]
    fine = []
    for host in pool:
        if not shops[host][2] or shops[host][3]:
            continue
        far = any(_apart(a, b) for a in [pool[host], *young] for b in young)
        if len(pool) == 2:
            far = far or _apart(*pool.values())
        elif len(pool) > 2:
            ratio = pool[host] / statistics.median(pool.values())
            far = far or not 1 / 1.5 <= ratio <= 1.5
        if not far:
            fine.append((shops[host][0], pool[host], host))
    return min(fine) if fine else None


def rule_l16(mp, caplog, mod):
    rng, seen = random.Random(20261228), {"young": 0, "old": 0, "doubt": 0, "none": 0}
    for _turn in range(200):
        shops = {}
        some = rng.sample((HOST_A, HOST_B, HOST_C, HOST_X), rng.randint(1, 4))
        for host in some:
            shops[host] = (
                rng.choice((1, 2, 5, 6, 8, 9, 10, 12, 13, 15, 20)),
                rng.choice((20.0, 22.0, 25.0, 27.0, 41.0, 60.0)),
                rng.random() < 0.7,
                rng.random() < 0.15,
            )
        store = _store(
            *(
                (host, days, amount, {"in_stock": ok})
                for host, (days, amount, ok, _r) in shops.items()
            )
        )
        for host, facts in shops.items():
            if facts[3]:
                _read_since(store, host, 0.5)
        best = _model(shops, 7)
        longer = best or _model(shops, 14)
        for life, want in ((None, best), (ON, longer)):
            out = _ask(mp, caplog, mod, store, life)
            if want is None:
                assert out.pd[0]["price"] is None, (shops, life, out.lines)
                continue
            days, amount, host = want
            _shown(out, _price(host, days, amount), "served" if days <= 7 else OLD)
        settled = not best and longer != _model(shops, 14, young_say=False)
        kind = "young" if best else "doubt" if settled else "old" if longer else "none"
        seen[kind] += 1
    assert min(seen.values()) >= 5, seen


def rule_l17(mp, caplog, mod):
    from app.services import price_service

    price = _price(HOST_A, 10, 25.0)
    view = price_service.public_price_view(price)
    assert view["as_of"] == "2026-12-18T06:00:00Z" and view["amount"] == 25.0
    text = (CLIENT / "fieldStatusView.ts").read_text(encoding="utf-8")
    days = re.findall(r"^export const HONEST_PRICE_MAX_AGE_DAYS = (\d+);$", text, re.M)
    assert len(days) == 1 and int(days[0]) >= 14, days


def rule_l18(mp, caplog, mod):
    assert mod.SV0_MAX_AGE_SECONDS == 604800
    assert getattr(mod, "SV0_LONG_AGE_SECONDS", None) == 1209600
    assert mod.SV0_OFFER_LOOKBACK_DAYS * 86400 > mod.SV0_LONG_AGE_SECONDS


BOTH = (  # days of the two bottles; the two words without the switch and with it
    ((2, 3), ("served", "served"), ("served", "served")),
    ((2, 10), ("served", "age"), ("served", OLD)),
    ((10, 3), ("age", "served"), (OLD, "served")),
    ((9, 13), ("age", "age"), (OLD, OLD)),
    ((9, 15), ("age", "age"), (OLD, "age")),
)


def rule_l19(mp, caplog, mod):
    for (one, two), today, longer in BOTH:
        store = _store((HOST_A, one, 25.0))
        store.item(
            "Testhouse Beta",
            QH_BETA,
            pid=QH_BETA_ID,
            url=QH_BETA_URL,
            host=HOST_B,
            amount=19.0,
            days=two,
            now=LATE,
        )
        for life, words in ((None, today), (ON, longer)):
            asked = [_prod(ASK_A), _prod(OTHER)]
            out = _ask(mp, caplog, mod, store, life, products=asked)
            shown = [row["price"] is not None for row in out.pd]
            assert shown == [word != "age" for word in words], (one, two, life)
            assert out.lines == [
                "[SV0] slots=2 served=%d r0=%s r1=%s ms=0" % (sum(shown), *words)
            ]


def rule_l20(mp, caplog, mod):
    """The edges of the doubt: one and a half times, and seven days."""
    week, more = LATE - timedelta(days=7), LATE - timedelta(days=7, seconds=1)
    for first, second, word in (
        ((HOST_A, 2, 20.0, GONE), 30.0, OLD),
        ((HOST_A, 2, 20.0, GONE), 30.1, "stock"),
        ((HOST_A, 7, 20.0, {"seen": _iso(week), **GONE}), 30.1, "stock"),
        ((HOST_A, 7, 20.0, {"seen": _iso(more), **GONE}), 30.1, OLD),
    ):
        store = _store(first, (HOST_B, 2, second, GONE), (HOST_X, 10, 25.0))
        out = _ask(mp, caplog, mod, store, ON)
        if word == OLD:
            _shown(out, _price(HOST_X, 10, 25.0), OLD)
        else:
            _refused(out, word)


AGAINST_ONE = (  # older prices that the middle price lets through, beside young ones that cannot
    # be shown; the one that is shown, or the word
    (  # three shops of last week against two of this week
        ((HOST_A, 2, 60.0, GONE), (HOST_B, 1, 61.0, GONE), (HOST_C, 8, 25.0))
        + ((HOST_X, 10, 26.0), (HOST_Y, 13, 27.0)),
        "stock",
    ),
    (((HOST_A, 2, 60.0, GONE), (HOST_B, 9, 25.0), (HOST_X, 10, 26.0)), "stock"),
    (((HOST_A, 2, 60.0, PENDING), (HOST_B, 9, 25.0), (HOST_X, 10, 26.0)), "shop_terms"),
    (((HOST_A, 2, 16.0, GONE), (HOST_B, 9, 25.0), (HOST_X, 10, 26.0)), "stock"),
    # only the nearer one stands beside it
    (((HOST_A, 2, 37.6, GONE), (HOST_B, 9, 25.0), (HOST_X, 10, 26.0)), 2),
    (((HOST_A, 2, 17.0, GONE), (HOST_B, 10, 25.0), (HOST_X, 9, 26.0)), 1),
    # exactly one and a half times
    (((HOST_A, 2, 37.5, GONE), (HOST_B, 9, 25.0), (HOST_X, 10, 26.0)), 1),
    # each young one counts, not only the newest
    (
        ((HOST_A, 1, 30.0, GONE), (HOST_B, 6, 40.0, GONE), (HOST_C, 9, 26.0))
        + ((HOST_X, 10, 28.0),),
        3,
    ),
)


def rule_l24(mp, caplog, mod):
    """An older price is held against every young one, whatever the middle price says."""
    for offers, best in AGAINST_ONE:
        for life in (None, ON):
            out = _ask(mp, caplog, mod, _store(*offers), life)
            if life is None:
                assert out.pd[0]["price"] is None, (offers, out.lines)
            elif isinstance(best, str):
                _refused(out, best)
            else:
                _shown(out, _price(*offers[best]), OLD)
    # the young one has left its shop's list
    left = _store((HOST_A, 5, 60.0), (HOST_B, 9, 25.0), (HOST_X, 10, 26.0))
    _read_since(left, HOST_A, 1)
    _refused(_ask(mp, caplog, mod, left, ON), "left_feed")
    # to the second: a price of exactly seven days is a young one
    week = LATE - timedelta(days=7)
    for seen, word in ((week, "stock"), (week - timedelta(seconds=1), OLD)):
        first = (HOST_A, 7, 60.0, {"seen": _iso(seen), **GONE})
        store = _store(first, (HOST_B, 9, 25.0), (HOST_X, 10, 26.0))
        out = _ask(mp, caplog, mod, store, ON)
        if word == OLD:
            _shown(out, _price(HOST_B, 9, 25.0), OLD)
        else:
            _refused(out, word)


NO_SAY = (  # facts of a price of another market or of a shop that is out; the word without the switch
    ({"market": "AE"}, "market"),
    ({"currency": "AED"}, "market"),
    ({"shop": {"country": "QA"}}, "market"),
    ({"shop": {"status": "blocked"}}, "shop_status"),
    ({"shop": {"deny": True}}, "shop_status"),
)


def rule_l25(mp, caplog, mod):
    """A young price of another market or of a blocked shop says nothing against an older one."""
    for facts, word in NO_SAY:
        for others in ((), ((HOST_X, 10, 26.0),)):
            store = _store((HOST_A, 2, 60.0, dict(facts)), (HOST_B, 9, 25.0), *others)
            _refused(_ask(mp, caplog, mod, store, None), word)
            _shown(_ask(mp, caplog, mod, store, ON), _price(HOST_B, 9, 25.0), OLD)


class _Later:
    """A monkeypatch that sets the step's clock seven days on: the young prices of a rule are
    seven to fourteen days old then."""

    def __init__(self, mp):
        self._mp = mp

    def __getattr__(self, name):
        return getattr(self._mp, name)

    def setattr(self, target, name, *value, **kw):
        if name == "_now" and target is _mod():
            clock = value[0]
            value = (lambda: clock() + timedelta(days=7),)
        self._mp.setattr(target, name, *value, **kw)


def rule_l22(mp, caplog, mod):
    pair = ((HOST_A, 10, 25.0, {"lvs": "sale"}), (HOST_A, 10, 30.0, {"lvs": "list"}))
    _refused(_ask(mp, caplog, mod, _store(*pair), None), "age")
    _shown(_ask(mp, caplog, mod, _store(*pair), ON), _price(HOST_A, 10, 25.0), OLD)
    _refused(_ask(mp, caplog, mod, _store(pair[1]), ON), "collision")


def rule_l23(mp, caplog, mod):
    """The age limit handed in with the call, as an ordering step may do it: one look with that
    limit, with the doubt in it where it is longer than seven days; the switch is not read.
    """
    one_look, getenv, reads = mod._offer_verdict, os.getenv, []

    def _spy(name, *default):
        reads.append(name)
        return getenv(name, *default)

    three = ((HOST_A, 3, 20.0), (HOST_B, 2, 27.0), (HOST_X, 3, 40.0))
    for limit, offers, best in (  # the price that is shown, or the word
        (3, ((HOST_A, 2, 25.0),), (HOST_A, 2, 25.0)),
        (3, ((HOST_A, 5, 25.0),), "age"),
        (7, ((HOST_A, 2, 25.0),), (HOST_A, 2, 25.0)),
        (7, ((HOST_A, 10, 25.0),), "age"),
        (7, three, (HOST_B, 2, 27.0)),
        (9, ((HOST_A, 8, 25.0),), (HOST_A, 8, 25.0)),
        (9, ((HOST_A, 10, 25.0),), "age"),
        (14, ((HOST_A, 10, 25.0),), (HOST_A, 10, 25.0)),
        (14, ((HOST_A, 15, 25.0),), "age"),
        # the doubt between young prices is asked in that look, whatever was asked before
        (
            9,
            ((HOST_A, 2, 25.0, GONE), (HOST_B, 1, 60.0, GONE), (HOST_X, 8, 26.0)),
            "stock",
        ),
        (14, ((HOST_A, 2, 25.0), (HOST_B, 1, 60.0), (HOST_X, 10, 26.0)), "far_price"),
        (14, three + ((HOST_C, 10, 28.0),), "far_price"),
    ):

        def _with(ps, dh, offers, shops, newest, ctx, seconds=limit * 86400):
            ctx = {"max_age": seconds, **ctx}
            return one_look(ps, dh, offers, shops, newest, ctx)

        with mp.context() as m:
            m.setattr(mod, "_offer_verdict", _with)
            m.setattr(os, "getenv", _spy)
            out = _ask(m, caplog, mod, _store(*offers), ON)
        if isinstance(best, str):
            _refused(out, best)
        else:
            _shown(out, _price(*best), "served" if best[1] <= 7 else OLD)
    assert reads and LIFE_SWITCH not in reads, reads


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------


def test_l01_a_ten_day_old_price_is_shown_with_its_date(monkeypatch, caplog):
    """L01 RED: the only price is ten days old: age without the switch, shown with it."""
    rule_l01(monkeypatch, caplog, _mod())


def test_l02_the_edges_at_seven_and_fourteen_days(monkeypatch, caplog):
    """L02 RED: to the second, with and without the switch."""
    rule_l02(monkeypatch, caplog, _mod())


def test_l03_a_young_price_goes_first(monkeypatch, caplog):
    """L03 CONTROL: also over a cheaper older one, also with an older one far from it."""
    rule_l03(monkeypatch, caplog, _mod())


def test_l04_an_older_price_settles_no_doubt(monkeypatch, caplog):
    """L04 CONTROL: young prices too far apart stay refused, also when none can be shown itself."""
    rule_l04(monkeypatch, caplog, _mod())


def test_l05_an_older_price_beside_other_shops(monkeypatch, caplog):
    """L05 RED: held against their prices by the far-price rule of today, also when they cannot be
    shown themselves."""
    rule_l05(monkeypatch, caplog, _mod())


def test_l06_two_older_prices(monkeypatch, caplog):
    """L06 RED: too far apart: refused; else the newer one, then the cheaper one."""
    rule_l06(monkeypatch, caplog, _mod())


def test_l07_three_older_prices(monkeypatch, caplog):
    """L07 RED: the one too far from the middle is out."""
    rule_l07(monkeypatch, caplog, _mod())


def test_l08_every_other_rule_stays(monkeypatch, caplog):
    """L08 RED (the words): refusals of a young price, asked for an older one (L21: every rule)."""
    rule_l08(monkeypatch, caplog, _mod())


def test_l09_the_shop_of_a_hidden_live_price(monkeypatch, caplog):
    """L09 RED: refused for an older price too; another shop's older price is shown."""
    rule_l09(monkeypatch, caplog, _mod())


def test_l10_the_words_of_the_switch(monkeypatch, caplog):
    """L10 RED: read at every call."""
    rule_l10(monkeypatch, caplog, _mod())


def test_l11_the_switch_is_read_only_where_no_young_price_answers(monkeypatch, caplog):
    """L11 RED: not where a young price came through or where nothing is stored; else once."""
    rule_l11(monkeypatch, caplog, _mod())


def test_l12_no_read_is_added(monkeypatch, caplog):
    """L12 RED: the same queries with and without the switch."""
    rule_l12(monkeypatch, caplog, _mod())


def test_l13_the_early_read_gives_the_same(monkeypatch, caplog):
    """L13 RED: the answer of the early read and of the step's own read."""
    rule_l13(monkeypatch, caplog, _mod())


def _with_the_switch(mp, caplog, row, later=False):
    mp.setenv(LIFE_SWITCH, ON)
    if later:  # the rules know one word for a shown price
        mp.setattr(_mod(), "R_SERVED_OLD", "served", raising=False)
    given = {"mp": _Later(mp) if later else mp}
    given.update(caplog=caplog, mod=_mod(), value=None)
    RULES[row](*[given[name] for name in inspect.signature(RULES[row]).parameters])


@pytest.mark.parametrize("row", [row for row in RULES if row not in CHANGED])
def test_l14_the_rules_of_the_step_hold_with_the_switch_on(monkeypatch, caplog, row):
    """L14 CONTROL: the seven files of the step, word for word."""
    _with_the_switch(monkeypatch, caplog, row)


@pytest.mark.parametrize("row", sorted(CHANGED))
def test_l14b_each_exception_is_real(monkeypatch, caplog, row):
    """L14b RED: a rule named as an exception does fail with the switch on."""
    assert row in RULES
    with pytest.raises(AssertionError):
        _with_the_switch(monkeypatch, caplog, row)


def test_l15_a_caller_without_an_age_limit_keeps_seven_days(monkeypatch, caplog):
    """L15 CONTROL: the import tool asks the offer rule itself."""
    rule_l15(monkeypatch, caplog, _mod())


def test_l16_two_hundred_random_sets_of_shops(monkeypatch, caplog):
    """L16 RED: one to four shops with one price each, against a model written by hand, with and
    without the switch."""
    rule_l16(monkeypatch, caplog, _mod())


def test_l17_the_date_reaches_the_app(monkeypatch, caplog):
    """L17 CONTROL: the body keeps it; the app shows an amount for at least fourteen days."""
    rule_l17(monkeypatch, caplog, _mod())


def test_l18_the_numbers(monkeypatch, caplog):
    """L18 RED: seven days stay seven; the longer life is 14, inside the days that are read."""
    rule_l18(monkeypatch, caplog, _mod())


def test_l19_the_log_line_counts_the_older_prices(monkeypatch, caplog):
    """L19 RED: two bottles in one question: served_old once for each older price, never without
    the switch."""
    rule_l19(monkeypatch, caplog, _mod())


def test_l20_the_edges_of_the_doubt(monkeypatch, caplog):
    """L20 RED: exactly one and a half times is no doubt; a price of exactly seven days is young."""
    rule_l20(monkeypatch, caplog, _mod())


@pytest.mark.parametrize("row", [row for row in RULES if row not in LATER])
def test_l21_the_rules_of_the_step_hold_for_older_prices(monkeypatch, caplog, row):
    """L21 RED where a rule shows a price: the seven files of the step, word for word, with the
    clock seven days on: every other rule stays."""
    _with_the_switch(monkeypatch, caplog, row, later=True)


@pytest.mark.parametrize("row", sorted(LATER))
def test_l21b_each_exception_is_real(monkeypatch, caplog, row):
    """L21b CONTROL: a rule named as an exception does fail seven days later."""
    assert row in RULES
    with pytest.raises(AssertionError):
        _with_the_switch(monkeypatch, caplog, row, later=True)


def test_l22_a_sale_price_of_an_older_list(monkeypatch, caplog):
    """L22 RED: beside its list price it is shown; a list price alone is not."""
    rule_l22(monkeypatch, caplog, _mod())


def test_l23_a_limit_handed_in_is_one_look(monkeypatch, caplog):
    """L23 RED: an ordering step may hand in the age limit: that limit counts and no other."""
    rule_l23(monkeypatch, caplog, _mod())


def test_l24_an_older_price_outvotes_no_young_one(monkeypatch, caplog):
    """L24 RED: more than one and a half times away from any young price: refused."""
    rule_l24(monkeypatch, caplog, _mod())


def test_l25_a_young_price_that_has_no_say(monkeypatch, caplog):
    """L25 RED: of another market or of a blocked shop: the older price is shown."""
    rule_l25(monkeypatch, caplog, _mod())
