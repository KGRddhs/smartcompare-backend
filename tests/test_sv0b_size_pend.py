"""SV0b: a slot the fairness reconcile pended for a size mismatch may get the stored price
at the size the user typed.

ENABLE_SV0_SIZE_PEND (default OFF, the house boolean idiom, read per call and only where the
stored-price step reaches a size pend) opens ONE case of the step's eligibility: a price
pend whose reason is size_mismatch and that carries neither guard's stash. Everything after
eligibility is the step as built: exactly one typed size for the slot, a stored variant of
exactly that size, and every match and offer rule. These stay refused: the projection
stash, a guard's out-of-stock pend, a unit_mismatch pend, a pending_genuine pend with no
stash, a price the builder shows and the scope rules. A STATED LIMIT (L1): with
ENABLE_SV0_SIZE_PEND_STOCK off the size pend keeps neither the hidden listing's shop nor its
stock state, so with the switch on the step may show a stored in-stock price while the live
page of the same shop was out of stock, or was fresher (row B09 pins the out-of-stock case as
served; tests/test_sv0c_size_pend_stock.py covers the stock switch on).

The harness (the in-memory store, the fake service-role client and the run) is the one of
tests/test_sv0_match.py. Rule P: invented houses and names, made-up hosts under the reserved
endings .example and .test. Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import copy
import os

import pytest

from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    ASK_A,
    CLEARED_ENV,
    HOST_A,
    HOST_B,
    OTHER,
    Store,
    _mod,
    _pd,
    _pending,
    _price_f,
    _prod,
    _run,
    _served,
    _showable,
    _shown_converted,
    _shown_partner,
    _snap,
    _store_f,
    _untouched,
    _vision,
)

SIZE_SWITCH = "ENABLE_SV0_SIZE_PEND"
ASK_200 = "Testhouse Alpha Ember Nine EDP 200ml"
NAME_200 = "Testhouse Alpha Ember Nine Eau de Parfum 200ml"
URL_200 = "https://" + HOST_A + "/products/testhouse-alpha-ember-nine-edp-200ml"
BETA_ASK_200 = "Testhouse Beta Quiet Harbour EDP 200ml"
BETA_NAME_200 = "Testhouse Beta Quiet Harbour Eau de Parfum 200ml"
BETA_ID = "fragrances|beta+testhouse|quiet-harbour|EDP"
BETA_URL_200 = "https://" + HOST_B + "/products/testhouse-beta-quiet-harbour-edp-200ml"
ON_VALUES = ("true", "TRUE", " on ", "1", "yes")
OFF_VALUES = (None, "", "false", "0", "off", "garbage")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    # SV0c: B08 and B09 run the real reconcile, which keeps a stash with ENABLE_SV0_SIZE_PEND_STOCK on.
    for name in CLEARED_ENV + (SIZE_SWITCH, "ENABLE_SV0_SIZE_PEND_STOCK"):
        monkeypatch.delenv(name, raising=False)
    yield


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _size_switch(mp, value):
    if value is None:
        mp.delenv(SIZE_SWITCH, raising=False)
    else:
        mp.setenv(SIZE_SWITCH, value)


def _size_pend(size="200ml"):
    """The reconcile's own pend shape (price_service make_pending_price, reason size_mismatch)."""
    out = _pending("size_mismatch")
    if size:
        out["size"] = size
    return out


def _store_200(store=None):
    return _store_f(store, name=NAME_200, url=URL_200, size=200)


def _price_200():
    return _price_f(url=URL_200, title=NAME_200, size="200ml")


def _owner_shape(price0=None, **extra0):
    """Slot 0 typed with its size and pended for size; slot 1 a shown 100 ml page price."""
    partner = _shown_partner()
    assert _showable(OTHER, partner), "precondition: the builder shows the partner's price"
    pd = [_pd(ASK_200, price=price0 if price0 is not None else _size_pend(), **extra0),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=partner["amount"],
              retailer=partner["retailer"])]
    return {"pd": pd, "products": [_prod(ASK_200), _prod(OTHER)], "explicit_pair": (ASK_200, OTHER)}


def _refused_untouched(out, reason, before0):
    assert out.r0 == reason, out.lines
    _untouched(out, 0, before0)
    assert out.client.queries == [], out.client.queries


# ---------------------------------------------------------------------------
# RED rows (fail at base: the case is closed)
# ---------------------------------------------------------------------------

def rule_b01(mp, caplog, mod):
    _size_switch(mp, "true")
    shape = _owner_shape()
    before1 = _snap(shape["pd"][1])
    out = _run(mp, caplog, mod, _store_200(), **shape)
    _served(out, 0, _price_200())
    assert out.r1 == "-", out.lines
    _untouched(out, 1, before1)
    assert len(out.lines) == 1 and out.lines[0].startswith("[SV0] slots=1 served=1 r0=served r1=- "), out.lines
    assert out.warnings == [] and out.errors == []


def rule_b02(mp, caplog, mod):
    _size_switch(mp, "true")
    got = mod._eligibility(mod._ps(), mod._dh(), "bahrain", "fragrances", _prod(ASK_200),
                           _pd(ASK_200, price=_size_pend()))
    assert got == (True, None, ""), got


def rule_b03(mp, caplog, mod):
    for value, served in ((None, False), ("true", True), (None, False)):
        _size_switch(mp, value)
        shape = _owner_shape()
        before0 = _snap(shape["pd"][0])
        out = _run(mp, caplog, mod, _store_200(), **shape)
        if served:
            _served(out, 0, _price_200())
        else:
            _refused_untouched(out, "guard_pended", before0)


def rule_b04(mp, caplog, mod):
    for value in ON_VALUES:
        _size_switch(mp, value)
        out = _run(mp, caplog, mod, _store_200(), **_owner_shape())
        _served(out, 0, _price_200())


def rule_b05(mp, caplog, mod):
    """Both sides pended for size (the reconcile's third outcome), each typed with its size."""
    _size_switch(mp, "true")
    store = _store_200()
    store.item("Testhouse Beta", BETA_NAME_200, pid=BETA_ID, url=BETA_URL_200, host=HOST_B, size=200,
               amount=31.0)
    pd = [_pd(ASK_200, price=_size_pend()), _pd(BETA_ASK_200, price=_size_pend())]
    out = _run(mp, caplog, mod, store, pd=pd, products=[_prod(ASK_200), _prod(BETA_ASK_200)],
               explicit_pair=(ASK_200, BETA_ASK_200))
    _served(out, 0, _price_200())
    _served(out, 1, _price_f(amount=31.0, host=HOST_B, url=BETA_URL_200, title=BETA_NAME_200, size="200ml"))


def rule_b08(mp, caplog, mod):
    """The real fragrance reconcile pends the larger typed size; the step then serves the stored price."""
    _size_switch(mp, "true")
    from app.services import price_service as ps

    live = {"amount": 59.0, "currency": "BHD", "source_method": "converted_usd",
            "url": "https://shop-c.test/listing/testhouse-alpha-ember-nine", "title": NAME_200,
            "retailer": "shop-c.test", "size": "200ml"}
    partner = _shown_partner()
    pd = [_pd(ASK_200, price=copy.deepcopy(live), best_price=59.0, retailer="shop-c.test"),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=partner["amount"], retailer=partner["retailer"])]
    query = "%s vs %s" % (ASK_200, OTHER)
    ps.reconcile_pair_fairness(pd, query, "fragrances")
    assert pd[0]["price"].get("unavailable") is True, pd[0]["price"]
    assert pd[0]["price"].get("reason") == "size_mismatch", pd[0]["price"]
    assert pd[1]["price"].get("unavailable") is not True, pd[1]["price"]
    before1 = _snap(pd[1])
    out = _run(mp, caplog, mod, _store_200(), pd=pd, products=[_prod(ASK_200), _prod(OTHER)],
               explicit_pair=(ASK_200, OTHER), query=query)
    _served(out, 0, _price_200())
    _untouched(out, 1, before1)


def rule_b09(mp, caplog, mod):
    """Limit L1 pinned: the hidden listing was OUT OF STOCK; the reconcile pends it for size all
    the same and the size pend keeps no stock state, so the step serves the stored price."""
    _size_switch(mp, "true")
    from app.services import price_service as ps

    live = {"amount": 59.0, "currency": "BHD", "source_method": "page_scrape", "url": URL_200,
            "title": NAME_200, "retailer": HOST_A, "size": "200ml", "in_stock": False}
    partner = _shown_partner()
    pd = [_pd(ASK_200, price=copy.deepcopy(live), best_price=59.0, retailer=HOST_A),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=partner["amount"], retailer=partner["retailer"])]
    query = "%s vs %s" % (ASK_200, OTHER)
    ps.reconcile_pair_fairness(pd, query, "fragrances")
    assert pd[0]["price"].get("reason") == "size_mismatch", pd[0]["price"]
    out = _run(mp, caplog, mod, _store_200(), pd=pd, products=[_prod(ASK_200), _prod(OTHER)],
               explicit_pair=(ASK_200, OTHER), query=query)
    _served(out, 0, _price_200())


# ---------------------------------------------------------------------------
# PINS (pass at base and after)
# ---------------------------------------------------------------------------

def rule_p01(mp, caplog, mod):
    for value in OFF_VALUES:
        _size_switch(mp, value)
        shape = _owner_shape()
        before0 = _snap(shape["pd"][0])
        out = _run(mp, caplog, mod, _store_200(), **shape)
        _refused_untouched(out, "guard_pended", before0)
        assert out.lines[0].startswith("[SV0] slots=0 served=0 r0=guard_pended r1=- "), (value, out.lines)


def _closed_case(mp, caplog, mod, price0, **extra0):
    _size_switch(mp, "true")
    shape = _owner_shape(price0=price0, **extra0)
    before0 = _snap(shape["pd"][0])
    out = _run(mp, caplog, mod, _store_200(), **shape)
    return out, before0


def rule_p02(mp, caplog, mod):
    out, before0 = _closed_case(mp, caplog, mod, _pending("unit_mismatch"))
    _refused_untouched(out, "guard_pended", before0)


def rule_p03(mp, caplog, mod):
    out, before0 = _closed_case(mp, caplog, mod, _pending("pending_genuine"))
    _refused_untouched(out, "guard_pended", before0)


def rule_p04(mp, caplog, mod):
    held = {"amount": 59.0, "currency": "BHD", "source_method": "converted_usd", "url": URL_200,
            "title": NAME_200, "retailer": HOST_A, "in_stock": True, "size": "200ml"}
    out, before0 = _closed_case(mp, caplog, mod, _size_pend(), _p2_shown_price=held)
    _refused_untouched(out, "guard_pended", before0)


def rule_b06(mp, caplog, mod):
    _size_switch(mp, "true")
    ask = "Testhouse Alpha Ember Nine EDP"
    pd = [_pd(ask, price=_size_pend(None)), _pd(OTHER, price=copy.deepcopy(_shown_partner()))]
    before0 = _snap(pd[0])
    out = _run(mp, caplog, mod, _store_200(), pd=pd, products=[_prod(ask), _prod(OTHER)],
               explicit_pair=(ask, OTHER))
    _refused_untouched(out, "asked_no_size", before0)


def rule_b07(mp, caplog, mod):
    _size_switch(mp, "true")
    shape = _owner_shape()
    before0 = _snap(shape["pd"][0])
    out = _run(mp, caplog, mod, _store_f(), **shape)  # the store holds only the 100 ml bottle
    assert out.r0 == "no_variant_size", out.lines
    _untouched(out, 0, before0)


def rule_p05(mp, caplog, mod):
    out, before0 = _closed_case(mp, caplog, mod, _size_pend(), _prescoring_showable_rejected="out_of_stock")
    _refused_untouched(out, "live_out_of_stock", before0)


def rule_p06(mp, caplog, mod):
    _size_switch(mp, "true")
    seen = []
    real = os.getenv

    def spy(name, *args, **kwargs):
        seen.append(name)
        return real(name, *args, **kwargs)

    shape = _owner_shape()
    before = _snap(shape["pd"])
    mp.setattr(os, "getenv", spy)
    out = _run(mp, caplog, mod, _store_200(), switch=None, **shape)
    mp.setattr(os, "getenv", real)
    assert _snap(out.pd) == before
    assert out.lines == [] and out.client.queries == [] and out.client.tables == []
    assert SIZE_SWITCH not in seen, seen


def rule_p07(mp, caplog, mod):
    _size_switch(mp, "true")
    live = _shown_converted()
    assert _showable(ASK_A, live), "precondition: the builder shows this price"
    partner = _shown_partner()
    pd = [_pd(ASK_A, price=copy.deepcopy(live), best_price=30.0, retailer=HOST_B),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=18.0, retailer=partner["retailer"])]
    before = _snap(pd)
    out = _run(mp, caplog, mod, _store_f(), pd=pd, products=[_prod(ASK_A), _prod(OTHER)],
               explicit_pair=(ASK_A, OTHER))
    assert _snap(out.pd) == before
    assert out.lines == [] and out.client.queries == []


def rule_p08(mp, caplog, mod):
    _size_switch(mp, "true")
    # a camera product: never eligible
    pd = [_pd(ASK_200, price=_size_pend()), _pd(OTHER)]
    before = _snap(pd)
    out = _run(mp, caplog, mod, _store_200(), pd=pd, products=[_vision(ASK_200), _vision()],
               explicit_pair=(ASK_200, OTHER))
    assert _snap(out.pd) == before and out.lines == [] and out.client.queries == []
    # another region: out of scope
    shape = _owner_shape()
    before = _snap(shape["pd"])
    out = _run(mp, caplog, mod, _store_200(), region="kuwait", **shape)
    assert _snap(out.pd) == before and out.lines == [] and out.client.queries == []


def rule_p09(mp, caplog, mod):
    _size_switch(mp, "true")
    live = {"amount": 30.0, "currency": "BHD", "source_method": "page_scrape", "url": URL_200,
            "title": NAME_200, "retailer": HOST_A, "in_stock": False}
    assert not _showable(ASK_200, live)
    pd = [_pd(ASK_200, price=copy.deepcopy(live), best_price=30.0, retailer=HOST_A),
          _pd(OTHER, price=copy.deepcopy(_shown_partner()))]
    before0 = _snap(pd[0])
    out = _run(mp, caplog, mod, _store_200(), pd=pd, products=[_prod(ASK_200), _prod(OTHER)],
               explicit_pair=(ASK_200, OTHER))
    assert out.r0 == "live_refused_same_shop", out.lines
    _untouched(out, 0, before0)


# ---------------------------------------------------------------------------
# the tests (each row reaches the module inside the row)
# ---------------------------------------------------------------------------

def test_b01_size_pend_with_typed_size_is_served(monkeypatch, caplog):
    """B01: the owner's shape (invented names): a size pend, the slot's size typed, the store
    holds exactly that size: served; the partner's shown price untouched."""
    rule_b01(monkeypatch, caplog, _mod())


def test_b02_eligibility_opens_the_size_pend(monkeypatch, caplog):
    """B02: _eligibility gives (True, None, "") for a size pend with the switch on."""
    rule_b02(monkeypatch, caplog, _mod())


def test_b03_switch_read_per_call(monkeypatch, caplog):
    """B03: off, on, off in one process: guard_pended, served, guard_pended."""
    rule_b03(monkeypatch, caplog, _mod())


def test_b04_switch_on_values(monkeypatch, caplog):
    """B04: true, TRUE, " on ", 1 and yes open the case."""
    rule_b04(monkeypatch, caplog, _mod())


def test_b05_both_sides_size_pended(monkeypatch, caplog):
    """B05: both sides pended for size, each typed with its size, both stored: both served."""
    rule_b05(monkeypatch, caplog, _mod())


def test_p01_switch_off_values_keep_guard_pended(monkeypatch, caplog):
    """P01: absent, "", false, 0, off and garbage: guard_pended, untouched, no read."""
    rule_p01(monkeypatch, caplog, _mod())


def test_p02_unit_mismatch_stays_refused(monkeypatch, caplog):
    """P02: a unit_mismatch pend stays guard_pended with the switch on."""
    rule_p02(monkeypatch, caplog, _mod())


def test_p03_pending_genuine_without_stash_stays_refused(monkeypatch, caplog):
    """P03: a pending_genuine pend with no guard stash stays guard_pended."""
    rule_p03(monkeypatch, caplog, _mod())


def test_p04_projection_stash_refuses_first(monkeypatch, caplog):
    """P04: a size pend with the projection stash stays guard_pended (the stash is read first)."""
    rule_p04(monkeypatch, caplog, _mod())


def test_b06_no_typed_size_refused_at_the_text(monkeypatch, caplog):
    """B06: a size pend whose slot text has no size: asked_no_size, no read."""
    rule_b06(monkeypatch, caplog, _mod())


def test_b07_no_stored_variant_of_the_typed_size(monkeypatch, caplog):
    """B07: typed 200 ml, the store holds only 100 ml: no_variant_size."""
    rule_b07(monkeypatch, caplog, _mod())


def test_b08_real_reconcile_pend_is_served(monkeypatch, caplog):
    """B08: a 200 ml against a 100 ml pair goes through the real reconcile (the larger slot is
    pended for size); with the switch on the step serves the stored 200 ml price."""
    rule_b08(monkeypatch, caplog, _mod())


def test_b09_limit_l1_out_of_stock_listing_is_served(monkeypatch, caplog):
    """B09 (limit L1 with ENABLE_SV0_SIZE_PEND_STOCK off, pinned as served): the same shop's live
    listing was out of stock; the real reconcile pends it for size; with the switch on the step
    serves the stored in-stock price."""
    rule_b09(monkeypatch, caplog, _mod())


def test_p05_out_of_stock_stash_refuses_first(monkeypatch, caplog):
    """P05: a size pend with the pre-scoring out-of-stock stash: live_out_of_stock (an order
    pin: the pre-scoring guard skips pends today, so production does not build this shape)."""
    rule_p05(monkeypatch, caplog, _mod())


def test_p06_main_switch_off_never_reads_the_size_switch(monkeypatch, caplog):
    """P06: the size switch on and the main switch off: nothing changes and the size switch
    is never read."""
    rule_p06(monkeypatch, caplog, _mod())


def test_p07_shown_price_never_touched(monkeypatch, caplog):
    """P07: a price the builder shows is never touched with the switch on."""
    rule_p07(monkeypatch, caplog, _mod())


def test_p08_scope_rules_unchanged(monkeypatch, caplog):
    """P08: a camera product and another region stay out of scope with the switch on."""
    rule_p08(monkeypatch, caplog, _mod())


def test_p09_same_shop_rule_unchanged(monkeypatch, caplog):
    """P09: a hidden live price from the stored offer's shop: live_refused_same_shop."""
    rule_p09(monkeypatch, caplog, _mod())
