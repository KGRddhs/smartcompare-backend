"""SV0-MKT: the stored-price step's shop bound counts only the served market (spec SV0-MKT,
section 6, rows A01 to A17).

ENABLE_SV0_MARKET_BOUND (default OFF, the house boolean idiom, read per call and only where the
shop bound would refuse a slot, so never with the main switch off): when the shops of every
market in a slot are more than the bound (five), the offers of every shop not of the served
market leave the slot before the hosts are counted. A shop is of the served market when one of
its offers is market BH in BHD and its shop row names BH or is missing (a doubt counts against
the bound); a kept shop keeps all its offers, its rows of other markets too. No such shop left
refuses market; the shop read reaching its row bound refuses too_many; more than five kept
refuses too_many as before. Within the bound the step is unchanged and the switch is not read.

RED rows fail at the base on an assertion (the base counts the shops of every market and
refuses a slot of six or more shops as too_many before any shop read); CONTROL rows pass at the
base and after the build. Each row is a module-level ``rule_<row>(mp, caplog, mod)`` called by
its test (the mutants harness pattern of the SV0 files) and sets the new switch itself; the
module is reached through ``_mod()`` inside each test.

The harness (the in-memory store, the fake service-role client and the run) is the one of
tests/test_sv0_match.py. Rule P: invented houses and names; the Bahrain shops B1 to B6 and the
odd shop N on made-up hosts under the reserved ending .example (B1 is the harness's first host),
the shops X1 to X6 of another market on made-up hosts under .test; no page of a real shop.
Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import os
from datetime import timedelta

import pytest as _RUNNER

from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    ASK_A,
    BRAND_A,
    CLEARED_ENV,
    F_ID,
    F_NAME,
    F_URL,
    HOST_A,
    HOST_B,
    LINE,
    NOW,
    OTHER,
    FakeClient,
    Store,
    _iso,
    _mod,
    _pd,
    _price_f,
    _run,
    _served,
    _snap,
    _untouched,
)


MKT_SWITCH = "ENABLE_SV0_MARKET_BOUND"
ON_VALUES = ("true", "1", "yes", "on", "  TRUE  ")
OFF_VALUES = (None, "", "0", "false", "off", "maybe")
ON = ON_VALUES[0]
B_HOSTS = (HOST_A, HOST_B, "shop-c.example", "shop-d.example", "shop-e.example", "shop-f.example")
X_HOSTS = ("away-x1.test", "away-x2.test", "away-x3.test", "away-x4.test", "away-x5.test", "away-x6.test")
N_HOST = "shop-n.example"
FIRST_READS = ["kb_products", "kb_products", "kb_variants", "kb_offers"]
REFUSED_LINE = ("1", "0", "too_many", "vision", "0")


@_RUNNER.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    for name in CLEARED_ENV + (MKT_SWITCH,):
        monkeypatch.delenv(name, raising=False)
    yield


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _mkt(mp, value):
    """The new switch: unset (None) or set to the given word."""
    if value is None:
        mp.delenv(MKT_SWITCH, raising=False)
    else:
        mp.setenv(MKT_SWITCH, value)


def _url(host):
    """The F product's address on another made-up host (the harness's slug, so the address rule holds)."""
    return F_URL.replace(HOST_A, host)


def _f_store():
    """The F product and its 100 ml variant, no offer yet."""
    store = Store()
    store.product(F_ID, BRAND_A, F_NAME)
    return store, store.variant(F_ID)


def _bh(store, vid, k, *, amount=None, **offer_kw):
    """Bahrain shop B<k+1>: a shop row of country BH (currency hint BHD, live, terms allowed: the
    harness's defaults) and one offer BH in BHD seen two days before NOW; the amounts 25.0, 25.5, ...
    in host order lie inside the far-price ratio."""
    host = B_HOSTS[k]
    store.shop(host)
    store.offer(vid, host, _url(host), amount=25.0 + 0.5 * k if amount is None else amount, **offer_kw)
    return host


def _xm(store, vid, k):
    """Shop X<k+1> of another market: a shop row of country AE (currency hint AED), one offer AE in AED."""
    host = X_HOSTS[k]
    store.shop(host, country="AE", currency_hint="AED")
    store.offer(vid, host, _url(host), amount=95.0, market="AE", currency="AED")
    return host


def _store(b, x):
    """B1 to B<b> and X1 to X<x> on the F product's 100 ml variant."""
    store, vid = _f_store()
    for k in range(b):
        _bh(store, vid, k)
    for k in range(x):
        _xm(store, vid, k)
    return store


def _odd(*, row=True, country="BH", **offer_kw):
    """B1 to B5, the odd shop N (one field away from the served market: its row's country, its
    offer's currency or market, or no row at all) and X1: seven shops in all."""
    store, vid = _f_store()
    for k in range(5):
        _bh(store, vid, k)
    if row:
        store.shop(N_HOST, country=country)
    store.offer(vid, N_HOST, _url(N_HOST), amount=26.0, **offer_kw)
    if not row:  # the row the harness adds with the first offer is removed after it
        store.merchants = [m for m in store.merchants if m["host"] != N_HOST]
    _xm(store, vid, 0)
    return store


def _within_mixed():
    """B1 to B3 and X1 to X2: five shops in all (the bound itself), served."""
    return _store(3, 2)


def _within_first_word():
    """X1 (its host sorts before every Bahrain host) and B1 to B2 out of stock: the first shop's word."""
    store, vid = _f_store()
    _xm(store, vid, 0)
    _bh(store, vid, 0, in_stock=False)
    _bh(store, vid, 1, in_stock=False)
    return store


def _refused(out, reason):
    assert out.r0 == reason, out.lines
    assert out.pd[0]["price"] is None and out.r1 == "vision", out.lines


# ---------------------------------------------------------------------------
# the rows (RED: A01 A04 A05 A06 A08 A12 A13 A14 A15 A16; CONTROL: A02 A03 A07 A09 A10 A11 A17)
# ---------------------------------------------------------------------------

def rule_a01(mp, caplog, mod):
    stores = ((4, 3), (5, 2), (6, 1))
    for (b, x), want in zip(stores, ("served", "served", "too_many")):
        _mkt(mp, ON)
        out = _run(mp, caplog, mod, _store(b, x))
        if want == "served":
            _served(out, 0, _price_f())
        else:
            _refused(out, want)
    for b, x in stores:
        _mkt(mp, None)
        _refused(_run(mp, caplog, mod, _store(b, x)), "too_many")


def rule_a02(mp, caplog, mod):
    for value in (ON, None):
        _mkt(mp, value)
        _served(_run(mp, caplog, mod, _store(5, 0)), 0, _price_f())


def rule_a03(mp, caplog, mod):
    for value in (ON, None):
        _mkt(mp, value)
        _refused(_run(mp, caplog, mod, _store(6, 0)), "too_many")


def rule_a04(mp, caplog, mod):
    for country in ("AE", None):
        _mkt(mp, ON)
        _served(_run(mp, caplog, mod, _odd(country=country)), 0, _price_f())


def rule_a05(mp, caplog, mod):
    _mkt(mp, ON)
    _served(_run(mp, caplog, mod, _odd(currency="AED")), 0, _price_f())


def rule_a06(mp, caplog, mod):
    _mkt(mp, ON)
    _served(_run(mp, caplog, mod, _odd(market="AE")), 0, _price_f())


def rule_a07(mp, caplog, mod):
    _mkt(mp, ON)
    _refused(_run(mp, caplog, mod, _odd(row=False)), "too_many")


def rule_a08(mp, caplog, mod):
    store, vid = _f_store()
    store.shop(HOST_A)
    store.offer(vid, HOST_A, F_URL, amount=95.0, market="AE", currency="AED", seen=_iso(NOW - timedelta(hours=24)))
    store.offer(vid, HOST_A, F_URL, amount=25.0, seen=_iso(NOW - timedelta(hours=27)))
    store.offer(vid, HOST_A, F_URL, amount=22.0, seen=_iso(NOW - timedelta(hours=31)))
    for k in range(5):
        _xm(store, vid, k)
    _mkt(mp, ON)
    _served(_run(mp, caplog, mod, store), 0, _price_f(days=27 / 24))


def rule_a09(mp, caplog, mod):
    for value in OFF_VALUES:
        _mkt(mp, value)
        pd = [_pd(ASK_A), _pd(OTHER)]
        before0, before1 = _snap(pd[0]), _snap(pd[1])
        out = _run(mp, caplog, mod, _store(4, 3), pd=pd)
        _untouched(out, 0, before0)
        _untouched(out, 1, before1)
        m = LINE.match(out.lines[0]) if len(out.lines) == 1 else None
        assert m is not None and m.groups() == REFUSED_LINE, (value, out.lines)
        assert out.warnings == [] and out.errors == [], (value, out.warnings)
        assert out.client.tables == FIRST_READS, (value, out.client.tables)


def rule_a10(mp, caplog, mod):
    for build, want in ((_within_mixed, "served"), (_within_first_word, "market")):
        runs = []
        for value in (ON, None):
            _mkt(mp, value)
            out = _run(mp, caplog, mod, build())
            if want == "served":
                _served(out, 0, _price_f())
            else:
                _refused(out, want)
            runs.append((_snap(out.pd), out.lines, _snap(out.client.queries)))
        assert runs[0] == runs[1], "the switch changed a slot within the bound (%s)" % want


def rule_a11(mp, caplog, mod):
    seen = []
    real = os.getenv

    def spy(name, *args, **kwargs):
        seen.append(name)
        return real(name, *args, **kwargs)

    _mkt(mp, ON)
    pd = [_pd(ASK_A), _pd(OTHER)]
    before = _snap(pd)
    mp.setattr(os, "getenv", spy)
    out = _run(mp, caplog, mod, _store(4, 3), pd=pd, switch=None)
    mp.setattr(os, "getenv", real)
    assert _snap(out.pd) == before
    assert out.lines == [] and out.client.queries == [] and out.client.tables == []
    assert mod.SV0_SWITCH in seen and MKT_SWITCH not in seen, "main switch off: %d reads" % len(seen)
    del seen[:]
    mp.setattr(os, "getenv", spy)
    out = _run(mp, caplog, mod, _within_mixed())
    mp.setattr(os, "getenv", real)
    _served(out, 0, _price_f())
    assert mod.SV0_SWITCH in seen and MKT_SWITCH not in seen, "within the bound: %d reads" % len(seen)


def rule_a12(mp, caplog, mod):
    for value, want in ((ON, "served"), (None, "too_many"), (ON, "served")):
        _mkt(mp, value)
        out = _run(mp, caplog, mod, _store(4, 3))
        if want == "served":
            _served(out, 0, _price_f())
        else:
            _refused(out, want)
    for value in ON_VALUES:
        _mkt(mp, value)
        _served(_run(mp, caplog, mod, _store(4, 3)), 0, _price_f())


def rule_a13(mp, caplog, mod):
    _mkt(mp, ON)
    out = _run(mp, caplog, mod, _store(0, 6))
    _refused(out, "market")
    assert out.client.tables == FIRST_READS, out.client.tables
    store, vid = _f_store()
    for k in range(6):
        store.shop(_bh(store, vid, k), country="QA", currency_hint="QAR")
    out = _run(mp, caplog, mod, store)
    _refused(out, "market")
    assert out.client.tables == FIRST_READS + ["kb_merchants"], out.client.tables


def rule_a14(mp, caplog, mod):
    _mkt(mp, ON)
    out = _run(mp, caplog, mod, _store(4, 3))
    _served(out, 0, _price_f())
    kept = list(B_HOSTS[:4])
    assert out.client.tables == FIRST_READS + ["kb_merchants"] + ["kb_offers"] * 4, out.client.tables
    q5 = out.client.queries[4]
    assert q5["select"] == mod.SV0_MERCHANT_COLUMNS and q5["limit"] == 100, (q5["select"], q5["limit"])
    assert q5["filters"] == [["in_", "host", kept]], q5["filters"]
    newest = out.client.queries[5:]
    assert [q["filters"] for q in newest] == [[["eq", "merchant_id", h]] for h in kept], newest
    assert all(q["select"] == mod.SV0_SEEN_COLUMN and q["limit"] == 1 for q in newest), newest


def rule_a15(mp, caplog, mod):
    _mkt(mp, ON)
    on = _run(mp, caplog, mod, _store(4, 3))
    _mkt(mp, None)
    off = _run(mp, caplog, mod, _store(4, 0))
    assert on.reasons() == off.reasons() == ("served", "vision"), (on.lines, off.lines)
    assert on.pd[0]["price"] == off.pd[0]["price"], "the narrowed path moved the price"


def rule_a16(mp, caplog, mod):
    _mkt(mp, ON)
    store, vid = _f_store()
    _bh(store, vid, 0, amount=10.0)
    _bh(store, vid, 1, amount=25.0)
    for k in range(4):
        _xm(store, vid, k)
    _refused(_run(mp, caplog, mod, store), "far_price")
    store, vid = _f_store()
    _bh(store, vid, 0)
    store.shop(HOST_A, tos={"verdict": "pending"})
    for k in range(5):
        _xm(store, vid, k)
    _refused(_run(mp, caplog, mod, store), "shop_terms")


def rule_a17(mp, caplog, mod):
    _mkt(mp, ON)
    store = _odd(country="AE")
    six = [dict(m) for m in store.merchants if m["host"] in set(B_HOSTS[:5]) | {N_HOST}]
    bulk = [{"host": "bulk-%02d.example" % k, "country": "BH", "currency_hint": "BHD", "status": "live",
             "deny": False, "tos": {"verdict": "allowed"}} for k in range(94)]
    assert len(six) + len(bulk) == 100, len(six)
    client = FakeClient(store, data_override={("kb_merchants", 1): six + bulk})
    _refused(_run(mp, caplog, mod, store, client=client), "too_many")


# ---------------------------------------------------------------------------
# the tests (each row reaches the module inside the row)
# ---------------------------------------------------------------------------

def test_a01_over_the_bound_only_through_other_markets_is_served(monkeypatch, caplog):
    """A01: with the switch on, B1-B4 + X1-X3 and B1-B5 + X1-X2 are served (B1's price) and
    B1-B6 + X1 is too_many; with it unset all three are too_many."""
    rule_a01(monkeypatch, caplog, _mod())


def test_a02_five_bahrain_shops_alone_served_on_and_off(monkeypatch, caplog):
    """A02: B1-B5 alone (the bound itself): served with the switch on and unset."""
    rule_a02(monkeypatch, caplog, _mod())


def test_a03_six_bahrain_shops_alone_too_many_on_and_off(monkeypatch, caplog):
    """A03: B1-B6 alone: too_many with the switch on and unset."""
    rule_a03(monkeypatch, caplog, _mod())


def test_a04_shop_row_of_another_country_is_not_counted(monkeypatch, caplog):
    """A04: B1-B5, a shop with offers BH in BHD whose row names AE (then no country), X1;
    switch on: served x2."""
    rule_a04(monkeypatch, caplog, _mod())


def test_a05_offer_currency_is_read(monkeypatch, caplog):
    """A05: B1-B5, a Bahrain shop whose offer is BH in AED, X1; switch on: served."""
    rule_a05(monkeypatch, caplog, _mod())


def test_a06_offer_market_is_read(monkeypatch, caplog):
    """A06: B1-B5, a Bahrain shop whose offer is AE in BHD, X1; switch on: served."""
    rule_a06(monkeypatch, caplog, _mod())


def test_a07_shop_without_a_row_is_counted(monkeypatch, caplog):
    """A07: B1-B5, a shop with offers BH in BHD and no shop row, X1; switch on: too_many (six
    counted)."""
    rule_a07(monkeypatch, caplog, _mod())


def test_a08_kept_shop_keeps_its_rows_of_other_markets(monkeypatch, caplog):
    """A08: B1 holds an AE row (1 day old), a BHD row 25.0 (1 day 3 h) and a BHD row 22.0 (1 day
    7 h), X1-X5; switch on: served 25.0 with its own sighting time (the 22.0 row is outside B1's
    six-hour walk, as today)."""
    rule_a08(monkeypatch, caplog, _mod())


def test_a09_switch_off_is_today_byte_for_byte(monkeypatch, caplog):
    """A09: B1-B4 + X1-X3 with the switch unset, empty, 0, false, off and an unknown word:
    too_many; product data byte-equal; one INFO line; no WARNING; no shop read."""
    rule_a09(monkeypatch, caplog, _mod())


def test_a10_within_the_bound_the_switch_changes_nothing(monkeypatch, caplog):
    """A10: B1-B3 + X1-X2 (served) and X1 first + B1-B2 out of stock (market): equal product
    data, INFO line and recorded reads with the switch on and unset."""
    rule_a10(monkeypatch, caplog, _mod())


def test_a11_switch_never_read_within_the_bound_or_main_off(monkeypatch, caplog):
    """A11: a spy on the environment reads: the main switch off over the bound, and the main
    switch on within the bound: the new switch's name is never read."""
    rule_a11(monkeypatch, caplog, _mod())


def test_a12_switch_read_per_call_and_truthy_spellings(monkeypatch, caplog):
    """A12: B1-B4 + X1-X3: on, unset, on again in one process (served, too_many, served); every
    truthy spelling: served."""
    rule_a12(monkeypatch, caplog, _mod())


def test_a13_no_served_market_shop_refuses_market(monkeypatch, caplog):
    """A13: X1-X6 only (no shop read) and six shops with offers BH in BHD whose rows name QA (one
    shop read); switch on: market x2."""
    rule_a13(monkeypatch, caplog, _mod())


def test_a14_reads_of_the_narrowed_path(monkeypatch, caplog):
    """A14: B1-B4 + X1-X3, switch on: one shop read over B1-B4 in host order (limit 100), then one
    newest-sighting read per kept shop; none for X1-X3."""
    rule_a14(monkeypatch, caplog, _mod())


def test_a15_narrowed_path_serves_as_the_bahrain_shops_alone(monkeypatch, caplog):
    """A15: B1-B4 + X1-X3 with the switch on against B1-B4 alone with it unset: the same price and
    the same reason."""
    rule_a15(monkeypatch, caplog, _mod())


def test_a16_every_other_rule_stays_over_the_bound(monkeypatch, caplog):
    """A16: switch on: B1 at 10.0 and B2 at 25.0 + X1-X4: far_price; B1 with terms pending +
    X1-X5: shop_terms."""
    rule_a16(monkeypatch, caplog, _mod())


def test_a17_shop_read_row_bound_refuses_too_many(monkeypatch, caplog):
    """A17: A04's first store; the shop read answers 100 rows; switch on: too_many."""
    rule_a17(monkeypatch, caplog, _mod())
