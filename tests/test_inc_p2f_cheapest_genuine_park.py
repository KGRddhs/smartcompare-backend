"""INC-P2F CHEAPEST-GENUINE-PARK (S108 data lane, 6 Dec 2026; rulings ORCH-ORDER-B, ORCH-P2F-A): the RED rows.

Spec: INC-P2F_SPEC_2026-12-06.md of the lane (minor m5 of PC1's wrong-price review). The Shopify
step of a price search keeps the CHEAPEST row of all Shopify stores (`shop_best`). Under
ENABLE_PRICE_NOT_LOST (INC-P2, default OFF, read per call; no new switch),
`StructuredComparisonService._p2_park_reseller` parks that row on the request and seeds the step's
rows as candidates, so a search cut by the price cap still returns a genuine price. On main, when
the cheapest row is converted (a store pricing in dollars), it returns at once: nothing is parked
or seeded, and a genuine row of the same step is lost.
GREEN rule: when `shop_best` passes the function's own two tests (a source method in
_GENUINE_BH_SOURCE_METHODS, a missing one counting as shopify_json; not
is_auction_marketplace_seller), parking and seeding are main's. Otherwise (the new case) the
cheapest row of the step's rows that is a dict with a positive amount and passes both is parked
under main's replace rule and NOTHING is seeded, as main seeds nothing then (fix round, ruling
ORCH-P2F-B: seeding every row moved a pair's target size on the normal path and let a race miss
with ENABLE_GENUINE_PRICE_PRIORITY on pick an auction seller's row); no such row: nothing is
parked or seeded, as on main.
Limit kept (pinned below): the normal-path fallback (`shopify_fallback = shop_best`) is still the
cheapest row of all, converted or not.

Classes: RED = fails on main ecbb7f71 on an AssertionError (exactly four nodes: F01 x2, F02, F03);
PIN = passes on main and must keep passing (P01-P08; P07 and P08 are the relay's pins 2a and 2b);
FIX1 = the fix round's rows (N01-N03): they pass on main and fail on 69342908 (the first GREEN,
which seeded every row of the step in the new case). F02 and F03 were amended in the fix round
from "the rows are seeded" to "nothing is seeded".

Harness: tests/test_pc1_park_keep_genuine.py (the REAL _get_price with every network leaf
stubbed, the price cap replayed by asyncio.wait_for and the Phase-1 handler's own
_price_fallback_on_miss call). F01 is the review's row W6 (a dollar store beside the house
catalog of that harness). P08 runs the same case on the normal path: the discovery stub returns
the clean empty result of tests/test_negcache_outage_and_converted_fallback.py, so the later
steps end in time and the cap does not fire. The direct calls (F02, F03, P01-P05) use the style
of tests/test_inc_p2_seam.py B09-B11. Every new row is synthetic (hosts *.example.com /
*.example.bh); nothing here reaches a shop or the network. Pure ASCII, LF.
"""
from __future__ import annotations

import asyncio
import contextvars
import copy
import inspect
import logging
from types import SimpleNamespace

import pytest

from tests.test_pc1_park_keep_genuine import (  # noqa: F401  (_env is the autouse fixture)
    CAP_S, FRAG, HOUSE_HOST, MAHEEB, MUBEEN, MUBEEN_URL, PRIOCELLS, _env, assert_house_hit, build_pair,
    house_catalog, house_hit, install_cascade, legacy, msgs, outcome, ov, ps, rb, run_price, scoring, scs,
    setflags, shown,
)

AXESCELLS = [pytest.param(None, id="axes0"), pytest.param("true", id="axes1")]
LMGCELLS = [pytest.param(None, id="lmg0"), pytest.param("true", id="lmg1")]
# ENABLE_PRICE_NOT_LOST off: unset and spellings the house reader (strip, lower, one of
# true / 1 / yes / on) reads as off.
OFF_CELLS = [pytest.param(None, id="pnl_unset"), pytest.param("false", id="pnl_false"),
             pytest.param("0", id="pnl_zero"), pytest.param("no", id="pnl_no"),
             pytest.param(" Off ", id="pnl_padded_off")]


# --------------------------------------------------------------------------- the W6 case
USD_STORE = "store-usd.example.com"  # a Shopify store whose base currency is USD


def usd_catalog():
    """The dollar store of the review's W6: the same product at 25.00 USD, converted to 9.400 BHD,
    cheaper than the house's genuine 10.000 BHD."""
    return {"_store_currency": "USD", "products": [
        {"title": "Mubeen Edp 100ml", "handle": "mubeen-edp-100ml", "vendor": "Store U",
         "variants": [{"title": "Default Title", "price": "25.00", "available": True}]}]}


def w6_cascade(monkeypatch, svc, *, discovery_returns=False):
    """The PC1 cascade with TWO Shopify sources, the house catalog and the dollar store, both
    priced by the REAL matcher. discovery_returns=False: the discovery search never returns, so
    the cap fires after the Shopify step (W6). True: it returns the clean empty result, so the
    later steps end in time (the normal path, P08)."""
    install_cascade(monkeypatch, svc, tier1={}, catalog=house_catalog())
    cats = {HOUSE_HOST: house_catalog(), USD_STORE: usd_catalog()}
    monkeypatch.setattr(scs, "get_shopify_sources_for_category",
                        lambda c: [SimpleNamespace(domain=HOUSE_HOST), SimpleNamespace(domain=USD_STORE)])

    async def _shop2(domain, product_name, currency="BHD", resolved_category=None):
        return ps._match_shopify_product(copy.deepcopy(cats[domain]), product_name, currency, domain,
                                         resolved_category)
    monkeypatch.setattr(scs, "fetch_shopify_price", _shop2)
    if discovery_returns:
        async def _clean_empty_discovery(*a, **k):
            return {"organic": []}
        monkeypatch.setattr(scs, "search_web", _clean_empty_discovery)


def converted_line(caplog, amount_text):
    want = "Shopify reseller hit for %s parked as fallback: %s BHD via %s" % (MUBEEN, amount_text, USD_STORE)
    return any(want in m for m in msgs(caplog))


# --------------------------------------------------------------------------- the direct calls
DIOR = "Dior Sauvage EDP"  # the full_name of tests/test_inc_p2_seam.py B09-B11


def row(amount, host, sm="shopify_json", **kw):
    """A Shopify step row in the shape the park reads (synthetic host, a product page url)."""
    out = {"amount": amount, "currency": "BHD", "estimated": False, "source_method": sm,
           "retailer": host, "url": "https://%s/products/sauvage-edp-100ml" % host,
           "title": "Dior Sauvage EDP 100ml", "in_stock": True}
    out.update(kw)
    return out


CONV = row(50.76, "store-us.example.com", "converted_usd")      # the step's cheapest row, converted
GEN_A = row(55.0, "reseller-c.example.bh")                      # the cheaper genuine row
GEN_B = row(58.0, "store-g.example.bh")                         # a dearer genuine row
CONV_B = row(61.0, "store-uk.example.com", "converted_usd")     # a dearer converted row
AUCTION = row(52.0, "store-w.example.com", retailer="Whatnot")  # an auction seller by NAME, genuine method
GEN_PARK = row(60.0, "store-b.example.bh", "local_bhd")         # a genuine park already on the request
CONV_PARK = row(49.0, "store-us2.example.com", "converted_usd")  # a converted park already on the request


def zero_row():
    return row(0.0, "store-z.example.bh")


def step_rows():
    """F03's step: a dearer genuine row first, a store with no match (None), a store that raised
    (gather's return_exceptions), the converted cheapest row, a genuine row at 0.0, the cheaper
    genuine row last. Returns (shop_best, rows): shop_best is the converted row, as the step's loop
    picks it."""
    conv = dict(CONV)
    return conv, [dict(GEN_B), None, RuntimeError("store timed out"), conv, zero_row(), dict(GEN_A)]


def seeded(svc, full=DIOR):
    return [((c.get("raw_data") or {}).get("amount"), (c.get("raw_data") or {}).get("source_method"))
            for c in svc._price_candidates.get(full, [])]


# =========================================================================== RED
@pytest.mark.parametrize("prio", PRIOCELLS)
def test_f01_w6_race_miss_returns_the_genuine_house_hit(monkeypatch, caplog, prio):
    """F01 RED (the review's W6; spec rows 1-2): switch ON, both values of
    ENABLE_GENUINE_PRICE_PRIORITY: the house's genuine 10.000 BHD beside a cheaper converted
    9.400 BHD from a dollar store (the step's cheapest row, logged as the reseller fallback); the
    cap fires: the race miss returns the genuine 10.000 (shopify_json) from the house page. Main
    parks and seeds nothing and returns None."""
    setflags(monkeypatch, pnl="true", vg=None, prio=prio)
    caplog.set_level(logging.INFO)
    svc = scs.StructuredComparisonService()
    w6_cascade(monkeypatch, svc)
    usd = ps._match_shopify_product(usd_catalog(), MUBEEN, "BHD", USD_STORE, FRAG)
    assert usd is not None and usd.get("source_method") == "converted_usd" and usd["amount"] < 10.0, usd
    got, timed_out, _full = run_price(svc, MUBEEN)
    assert timed_out is True
    assert converted_line(caplog, "9.400"), [m for m in msgs(caplog) if "Shopify" in m]
    assert_house_hit(got, 10.0, MUBEEN_URL)


def test_f02_direct_converted_cheapest_parks_the_genuine_row(monkeypatch):
    """F02 RED (spec row 3, amended in the fix round): switch ON, a direct call whose cheapest row
    is converted and whose other row is genuine: the genuine row is parked (the same dict), NOTHING
    is seeded (main seeds nothing in this case), and a race miss returns the park in both cells of
    ENABLE_GENUINE_PRICE_PRIORITY (with it on the race miss first chooses among the seeded rows,
    and there are none). Main parks nothing."""
    for prio in (None, "true"):
        setflags(monkeypatch, pnl="true", prio=prio)
        svc = scs.StructuredComparisonService()
        conv = dict(CONV)
        svc._p2_park_reseller(DIOR, conv, [conv, dict(GEN_A)], "BHD")
        assert svc._parked_price.get(DIOR) == GEN_A, (prio, svc._parked_price.get(DIOR))
        assert seeded(svc) == [], (prio, seeded(svc))
        got = svc._price_fallback_on_miss("price", DIOR, FRAG)
        assert got is svc._parked_price.get(DIOR), (prio, got)


def test_f03_direct_two_genuine_rows_the_cheaper_is_parked(monkeypatch):
    """F03 RED (spec row 4, amended in the fix round): switch ON, a cheapest converted row and two
    genuine rows (the dearer listed first, beside a store with no match, a store that raised and a
    genuine row at 0.0): the cheaper genuine row (55.0) is parked, with nothing parked before and
    over a converted park already on the request (the unchanged replace rule); nothing is seeded,
    as on main. Main parks nothing."""
    setflags(monkeypatch, pnl="true")
    for preset in (None, CONV_PARK):
        svc = scs.StructuredComparisonService()
        if preset is not None:
            svc._parked_price[DIOR] = dict(preset)
        best, rows = step_rows()
        svc._p2_park_reseller(DIOR, best, rows, "BHD")
        assert svc._parked_price.get(DIOR) == GEN_A, (preset, svc._parked_price.get(DIOR))
        assert seeded(svc) == [], (preset, seeded(svc))


# =========================================================================== PIN
@pytest.mark.parametrize("pnl", OFF_CELLS)
def test_p01_switch_off_parks_and_seeds_nothing(monkeypatch, pnl):
    """P01 PIN: ENABLE_PRICE_NOT_LOST unset or off, the new shapes (F02's, F03's) and a genuine
    cheapest row: nothing is parked or seeded, and a park already on the request is unchanged."""
    setflags(monkeypatch, pnl=pnl)
    for preset in (None, CONV_PARK):
        conv = dict(CONV)
        gen = dict(GEN_A)
        for best, rows in ((conv, [conv, dict(GEN_A)]), step_rows(), (gen, [gen, dict(CONV_B)])):
            svc = scs.StructuredComparisonService()
            if preset is not None:
                svc._parked_price[DIOR] = dict(preset)
            svc._p2_park_reseller(DIOR, best, rows, "BHD")
            assert svc._parked_price.get(DIOR) == preset, (best, svc._parked_price.get(DIOR))
            assert svc._price_candidates.get(DIOR, []) == [], seeded(svc)


@pytest.mark.parametrize("prio", PRIOCELLS)
def test_p01b_w6_switch_off_returns_none(monkeypatch, caplog, prio):
    """P01b PIN: switch unset, the W6 cascade cut by the cap: nothing parked, nothing seeded, the
    race miss returns None (main's answer, as PC1's R03 switch-off cell)."""
    setflags(monkeypatch, pnl=None, vg=None, prio=prio)
    caplog.set_level(logging.INFO)
    svc = scs.StructuredComparisonService()
    w6_cascade(monkeypatch, svc)
    got, timed_out, full = run_price(svc, MUBEEN)
    assert timed_out is True and got is None, got
    assert svc._parked_price.get(full) is None and svc._price_candidates.get(full, []) == []


def test_p02_cheapest_genuine_row_parked_as_today(monkeypatch):
    """P02 PIN: switch ON, the step's cheapest row is genuine: it is parked exactly as today (an
    equal copy), every dict row is seeded; a cheapest row with no source_method is parked with
    shopify_json (and, not showable, not seeded); a converted park is replaced (B09's rule)."""
    setflags(monkeypatch, pnl="true")
    for preset in (None, CONV_PARK):
        svc = scs.StructuredComparisonService()
        if preset is not None:
            svc._parked_price[DIOR] = dict(preset)
        gen = dict(GEN_A)
        svc._p2_park_reseller(DIOR, gen, [dict(GEN_B), gen, dict(CONV_B)], "BHD")
        parked = svc._parked_price.get(DIOR)
        assert parked == GEN_A and parked is not gen, parked
        assert seeded(svc) == [(58.0, "shopify_json"), (55.0, "shopify_json"), (61.0, "converted_usd")], seeded(svc)
    bare = {k: val for k, val in GEN_A.items() if k != "source_method"}
    svc = scs.StructuredComparisonService()
    svc._p2_park_reseller(DIOR, dict(bare), [dict(bare)], "BHD")
    assert svc._parked_price.get(DIOR) == dict(bare, source_method="shopify_json"), svc._parked_price.get(DIOR)
    assert seeded(svc) == [], seeded(svc)


def test_p03_only_converted_rows_park_and_seed_nothing(monkeypatch):
    """P03 PIN: switch ON, every row converted: nothing is parked or seeded; a park already on the
    request is unchanged."""
    setflags(monkeypatch, pnl="true")
    for preset in (None, CONV_PARK):
        svc = scs.StructuredComparisonService()
        if preset is not None:
            svc._parked_price[DIOR] = dict(preset)
        conv = dict(CONV)
        svc._p2_park_reseller(DIOR, conv, [conv, None, dict(CONV_B)], "BHD")
        assert svc._parked_price.get(DIOR) == preset, svc._parked_price.get(DIOR)
        assert svc._price_candidates.get(DIOR, []) == [], seeded(svc)


def test_p04_genuine_park_already_on_the_request_is_kept(monkeypatch):
    """P04 PIN: switch ON, a genuine park already on the request (a product page, local_bhd): with
    a genuine cheapest row it is kept and the rows are seeded (B10); with a converted cheapest row
    beside a genuine one it is kept too (the replace rule is unchanged)."""
    setflags(monkeypatch, pnl="true")
    svc = scs.StructuredComparisonService()
    svc._parked_price[DIOR] = dict(GEN_PARK)
    gen = dict(GEN_A)
    svc._p2_park_reseller(DIOR, gen, [gen, dict(CONV_B)], "BHD")
    assert svc._parked_price.get(DIOR) == GEN_PARK, svc._parked_price.get(DIOR)
    assert seeded(svc) == [(55.0, "shopify_json"), (61.0, "converted_usd")], seeded(svc)
    svc = scs.StructuredComparisonService()
    svc._parked_price[DIOR] = dict(GEN_PARK)
    conv = dict(CONV)
    svc._p2_park_reseller(DIOR, conv, [conv, dict(GEN_A)], "BHD")
    assert svc._parked_price.get(DIOR) == GEN_PARK, svc._parked_price.get(DIOR)


def test_p05_auction_marketplace_row_is_never_parked(monkeypatch):
    """P05 PIN: switch ON, a genuine-method row whose seller NAME is_auction_marketplace_seller
    marks (its host is not on the list): never parked, as the only row (nothing seeded either),
    as the step's cheapest row beside a genuine one, or as the cheapest genuine-method row behind
    a converted cheapest row."""
    setflags(monkeypatch, pnl="true")
    assert ps.is_auction_marketplace_seller(AUCTION["retailer"], AUCTION["url"]) is True
    assert ps.is_auction_marketplace_seller(None, AUCTION["url"]) is False
    svc = scs.StructuredComparisonService()
    auc = dict(AUCTION)
    svc._p2_park_reseller(DIOR, auc, [auc], "BHD")
    assert svc._parked_price.get(DIOR) is None and svc._price_candidates.get(DIOR, []) == []
    for best_is_conv in (False, True):
        svc = scs.StructuredComparisonService()
        auc, conv = dict(AUCTION), dict(CONV)
        best = conv if best_is_conv else auc
        svc._p2_park_reseller(DIOR, best, [conv, auc, dict(GEN_A)] if best_is_conv else [auc, dict(GEN_A)], "BHD")
        assert (svc._parked_price.get(DIOR) or {}).get("retailer") != "Whatnot", svc._parked_price.get(DIOR)


# The step's loop and the call site as main ecbb7f71 has them (source read, as B11b).
_I20, _I24, _I28, _I32 = " " * 20, " " * 24, " " * 28, " " * 32
STEP_LOOP = (
    _I20 + "shop_best = None\n"
    + _I20 + "for r in shop_results:\n"
    + _I24 + 'if isinstance(r, dict) and r.get("amount") and r["amount"] > 0:\n'
    + _I28 + 'if shop_best is None or r["amount"] < shop_best["amount"]:\n'
    + _I32 + "shop_best = r\n"
)
CALL_SITE = (
    _I24 + "shopify_fallback = shop_best\n"
    + _I24 + "# INC-P2 P2-9 (ENABLE_PRICE_NOT_LOST): a genuine reseller hit is\n"
    + _I24 + "# also parked on the request (ahead of a converted park) and\n"
    + _I24 + "# seeded, so a race miss returns it.\n"
    + _I24 + "self._p2_park_reseller(full_name, shop_best, shop_results, currency)\n"
)


def test_p06_step_loop_and_call_site_are_mains_text():
    """P06 PIN (source read): the step still keeps the cheapest row of all as `shop_best`, the
    normal-path fallback is still `shopify_fallback = shop_best` (the named limit), and the park
    is still called there with main's arguments; one fallback line, one call."""
    src = inspect.getsource(scs.StructuredComparisonService._get_price)
    assert src.count("shopify_fallback = shop_best") == 1
    assert src.count("self._p2_park_reseller(") == 1
    assert STEP_LOOP in src
    assert CALL_SITE in src


# --------------------------------------------------------------------------- relay pin 2a
EROS_Q = "Versace Eros Edp 100ml"  # an INC-X10 line whose plain bottle is the men's; no gender word typed
EROS_HOUSE = "house-v.example.bh"
EROS_USD = "store-u.example.com"


def eros_house_catalog():
    """A BHD store that holds only the women's bottle of the line (genuine, 38.000)."""
    return {"_store_currency": "BHD", "products": [
        {"title": "Versace Eros Pour Femme Edp 100ml", "handle": "versace-eros-pour-femme-edp-100ml",
         "vendor": "Versace", "variants": [{"title": "Default Title", "price": "38.000", "available": True}]}]}


def eros_usd_catalog():
    """A USD store with the men's bottle at 90.00 USD (converted 33.840 BHD, the cheaper row)."""
    return {"_store_currency": "USD", "products": [
        {"title": "Versace Eros Edp 100ml", "handle": "versace-eros-edp-100ml", "vendor": "Versace",
         "variants": [{"title": "Default Title", "price": "90.00", "available": True}]}]}


@pytest.mark.parametrize("axes", AXESCELLS)
@pytest.mark.parametrize("prio", PRIOCELLS)
def test_p07_production_cell_refused_row_is_not_shown_from_the_park(monkeypatch, caplog, prio, axes):
    """P07 PIN (relay pin 2a, production's cell): switch ON and ENABLE_LISTING_MATCH_GUARD ON, both
    values of ENABLE_GENUINE_PRICE_PRIORITY and of ENABLE_VARIANT_DESCRIPTOR_AXES: a gender-free
    query of a men's INC-X10 line whose BHD store holds only the women's bottle (the real matcher
    accepts it with the guard unset and refuses it with the guard on), beside a cheaper converted
    row of the men's bottle; the cap fires: nothing is parked or seeded and the race miss returns
    None, so the women's bottle is never shown from the park."""
    setflags(monkeypatch, pnl="true", vg=None, prio=prio, lmg=None, axes=axes)
    women = ps._match_shopify_product(eros_house_catalog(), EROS_Q, "BHD", EROS_HOUSE, FRAG)
    assert women is not None and women.get("source_method") == "shopify_json" and women["amount"] == 38.0, women
    setflags(monkeypatch, pnl="true", vg=None, prio=prio, lmg="true", axes=axes)
    assert ps._match_shopify_product(eros_house_catalog(), EROS_Q, "BHD", EROS_HOUSE, FRAG) is None
    usd = ps._match_shopify_product(eros_usd_catalog(), EROS_Q, "BHD", EROS_USD, FRAG)
    assert usd is not None and usd.get("source_method") == "converted_usd" and usd["amount"] < 38.0, usd
    caplog.set_level(logging.INFO)
    svc = scs.StructuredComparisonService()
    install_cascade(monkeypatch, svc, tier1={}, catalog=eros_house_catalog())
    cats = {EROS_HOUSE: eros_house_catalog(), EROS_USD: eros_usd_catalog()}
    monkeypatch.setattr(scs, "get_shopify_sources_for_category",
                        lambda c: [SimpleNamespace(domain=EROS_HOUSE), SimpleNamespace(domain=EROS_USD)])

    async def _shop2(domain, product_name, currency="BHD", resolved_category=None):
        return ps._match_shopify_product(copy.deepcopy(cats[domain]), product_name, currency, domain,
                                         resolved_category)
    monkeypatch.setattr(scs, "fetch_shopify_price", _shop2)
    got, timed_out, full = run_price(svc, EROS_Q)
    assert timed_out is True
    assert got is None, got
    assert svc._parked_price.get(full) is None and svc._price_candidates.get(full, []) == []


# --------------------------------------------------------------------------- relay pin 2b
# Main ecbb7f71's values, measured on the normal path with the switch ON (both priority cells,
# both capability cells): the step's fallback, the converted 9.400, is returned and shown.
NORMAL_GOT = {
    "_cached": False, "amount": 9.4, "concentration": "EDP", "confidence": 1.0, "currency": "BHD",
    "estimated": False, "in_stock": True, "match_score": 1.0, "original_currency": "USD",
    "retailer": USD_STORE, "size": "100ml", "source_method": "converted_usd", "title": "Mubeen Edp 100ml",
    "url": "https://store-usd.example.com/products/mubeen-edp-100ml",
}
NORMAL_SHOWN = dict({k: val for k, val in NORMAL_GOT.items() if k != "_cached"}, per_ml=0.094, size_ml=100)
NORMAL_OUTCOME = {
    "shown": "yes", "amount": "9.400", "currency": "BHD", "method": "converted_usd", "host": USD_STORE,
    "retailer": USD_STORE, "marketplace": "0", "origin": "live", "size_ml": "100", "pend_reason": "none",
    "display_rule": "none", "product": "Mubeen_Edp_100ml",
}


@pytest.mark.parametrize("prio", PRIOCELLS)
def test_p08_normal_path_shown_result_is_mains(monkeypatch, caplog, prio):
    """P08 PIN (relay pin 2b, the normal path): switch ON, the W6 case where the later steps end in
    time (the cap does not fire): _get_price returns the step's fallback, the converted 9.400, and
    the pair 'Maheeb Edp 200ML vs Mubeen Edp 100ml' (the request's candidates) shows exactly main's
    price for the Mubeen side in both capability cells."""
    setflags(monkeypatch, pnl="true", vg=None, prio=prio)
    caplog.set_level(logging.INFO)
    svc = scs.StructuredComparisonService()
    w6_cascade(monkeypatch, svc, discovery_returns=True)
    got, timed_out, _full = run_price(svc, MUBEEN)
    assert timed_out is False
    assert got == NORMAL_GOT, got
    assert any("Shopify reseller FALLBACK used for %s: 9.400 BHD via %s" % (MUBEEN, USD_STORE) in m
               for m in msgs(caplog)), [m for m in msgs(caplog) if "Shopify" in m]
    for cap in (False, True):
        caplog.clear()
        body = build_pair(MAHEEB, house_hit(MAHEEB), MUBEEN, got, cap=cap, cands=svc._price_candidates)
        w = ov(body)[1]
        assert shown(w) and w == NORMAL_SHOWN, w
        assert legacy(body)[1] == NORMAL_SHOWN, legacy(body)[1]
        o = outcome(caplog)[1]
        assert {k: o.get(k) for k in NORMAL_OUTCOME} == NORMAL_OUTCOME, o
        assert o.get("cap") == ("price_size" if cap else "none"), o


# =========================================================================== FIX1 (ruling ORCH-P2F-B)
# The reviewer's probe2 shape: a pair of phones on the generic reconcile (electronics).
ECAT = "electronics"
E_USD = "store-u.example.com"
E_HOUSE = "house-e.example.bh"
E_A = "Samsung Galaxy S24"
E_B = "Google Pixel 8"
# Main ecbb7f71's shown result for that pair, measured on main with the switch ON (both priority
# cells, the listing guard unset and on, both capability cells): A pended, B's 256GB shown.
E_PENDING_A = {"amount": None, "currency": "BHD", "reason": "unit_mismatch", "unavailable": True}
E_SHOWN_B = {"amount": 270.0, "currency": "BHD", "estimated": False, "in_stock": True,
             "retailer": "house-p.example.bh", "source_method": "page_scrape", "title": "Google Pixel 8 256GB",
             "url": "https://house-p.example.bh/products/pixel-8-256gb"}


def e_catalog(cur, price):
    return {"_store_currency": cur, "products": [
        {"title": "Samsung Galaxy S24 128GB", "handle": "samsung-galaxy-s24-128gb", "vendor": "Samsung",
         "variants": [{"title": "Default Title", "price": price, "available": True}]}]}


def e_b_row(gb, amount):
    return {"amount": amount, "currency": "BHD", "estimated": False, "source_method": "page_scrape",
            "retailer": "house-p.example.bh", "url": "https://house-p.example.bh/products/pixel-8-%sgb" % gb,
            "title": "Google Pixel 8 %sGB" % gb, "in_stock": True}


def e_cand(price):
    return {"value": price["amount"], "size": price.get("size"), "source_method": price["source_method"],
            "retailer": price["retailer"], "title": price["title"], "variant_rank": 0.0, "raw_data": price}


def e_prod(name, price):
    return {"brand": "", "name": name, "full_name": name, "variant": None, "category": ECAT,
            "price": copy.deepcopy(price), "best_price": price.get("amount") if isinstance(price, dict) else None,
            "retailer": price.get("retailer") if isinstance(price, dict) else None,
            "specs": {}, "reviews": None, "rating": 4.2, "rating_source": None, "review_count": 5, "fact_check": {}}


def e_build_pair(a_price, cands, cap):
    """reconcile_pair_fairness then build_comparison_response for 'A vs B' (B: its 256GB shown,
    its own 256GB and 512GB candidates) in one copied context, the capability token bound for
    cap=True (PC1's build_pair, for this category)."""
    q = "%s vs %s" % (E_A, E_B)
    pd = [e_prod(E_A, a_price), e_prod(E_B, e_b_row(256, 270.0))]
    by_name = {k: list(val) for k, val in cands.items()}
    by_name[E_B] = [e_cand(e_b_row(256, 270.0)), e_cand(e_b_row(512, 330.0))]

    def _go():
        if cap:
            ps.price_size_cap_bind(True)
        ps.reconcile_pair_fairness(pd, q, ECAT, candidates_by_name=by_name)
        return rb.build_comparison_response(
            query=q, product_data=pd, scoring_result=scoring(), comparison=None,
            region="bahrain", api_calls=0, elapsed_seconds=0.0, total_cost=0.0, gpt_calls=0,
            serper_calls=0, from_cache=False, verdict_validation={}, category_used=ECAT)
    return contextvars.copy_context().run(_go)


@pytest.mark.parametrize("lmg", LMGCELLS)
@pytest.mark.parametrize("prio", PRIOCELLS)
def test_n01_normal_path_pair_shows_mains_result(monkeypatch, caplog, prio, lmg):
    """N01 FIX1 (the reviewer's probe2): switch ON, both values of ENABLE_GENUINE_PRICE_PRIORITY and
    of ENABLE_LISTING_MATCH_GUARD: 'Samsung Galaxy S24 vs Google Pixel 8', the later steps end in
    time. A's step holds a dollar store's 128GB (293.280 converted, the cheapest row) and a house's
    genuine 128GB (320.000); B shows a genuine 256GB (270.000) with its own 256GB and 512GB
    candidates. The pair shows exactly main's result in both capability cells (A pended, B's
    270.000) and A's step seeds nothing. 69342908 seeded A's two 128GB rows, so the pair's target
    moved to 128GB: it showed A's converted 293.280 and pended B."""
    setflags(monkeypatch, pnl="true", vg=None, prio=prio, lmg=lmg)
    caplog.set_level(logging.INFO)
    cats = {E_USD: e_catalog("USD", "780.00"), E_HOUSE: e_catalog("BHD", "320.000")}
    svc = scs.StructuredComparisonService()
    install_cascade(monkeypatch, svc, tier1={}, catalog=cats[E_HOUSE])
    monkeypatch.setattr(scs, "get_shopify_sources_for_category", lambda c: [SimpleNamespace(domain=d) for d in cats])

    async def _shop(domain, product_name, currency="BHD", resolved_category=None):
        return ps._match_shopify_product(copy.deepcopy(cats[domain]), product_name, currency, domain,
                                         resolved_category)
    monkeypatch.setattr(scs, "fetch_shopify_price", _shop)

    async def _clean_empty_discovery(*a, **k):
        return {"organic": []}
    monkeypatch.setattr(scs, "search_web", _clean_empty_discovery)
    full = scs._shopping_cache_key("", E_A, None)

    async def _go():
        return await asyncio.wait_for(
            svc._get_price("", E_A, None, "bahrain", E_A, nocache=True, category=ECAT), timeout=CAP_S)
    got = asyncio.run(_go())
    assert isinstance(got, dict) and got.get("amount") == 293.28 and got.get("source_method") == "converted_usd", got
    for cap in (False, True):
        body = e_build_pair(got, svc._price_candidates, cap)
        assert ov(body) == [E_PENDING_A, E_SHOWN_B], (cap, ov(body))
        assert legacy(body) == [E_PENDING_A, E_SHOWN_B], (cap, legacy(body))
    assert svc._price_candidates.get(full, []) == [], svc._price_candidates.get(full)


def test_n02_race_miss_with_priority_never_picks_an_auction_row(monkeypatch):
    """N02 FIX1 (the reviewer's probe4 shapes): switch ON and ENABLE_GENUINE_PRICE_PRIORITY ON, the
    step's rows hold an auction seller's genuine-method row (the cheapest row, or the second behind
    a converted cheapest row) and a genuine reseller row: a race miss never returns the auction
    seller's row. Main parks and seeds nothing and returns None; 69342908 seeded every row and the
    race miss returned the auction seller's 52.000."""
    setflags(monkeypatch, pnl="true", prio="true")
    for shape in ("auction_cheapest", "converted_then_auction"):
        svc = scs.StructuredComparisonService()
        auc, conv, gen = dict(AUCTION), dict(CONV), dict(GEN_A)
        best, rows = (auc, [auc, gen]) if shape == "auction_cheapest" else (conv, [conv, auc, gen])
        svc._p2_park_reseller(DIOR, best, rows, "BHD")
        got = svc._price_fallback_on_miss("price", DIOR, FRAG)
        assert not (isinstance(got, dict) and got.get("retailer") == "Whatnot"), (shape, got)


def new_case_shapes():
    """(shop_best, rows) of the new case: the step's cheapest row is converted or an auction seller
    and a genuine row is present (fresh dicts per call)."""
    conv, auc = dict(CONV), dict(AUCTION)
    conv2, conv3 = dict(CONV), dict(CONV)
    return [(conv, [conv, dict(GEN_A)]), (auc, [auc, dict(GEN_A)]), (conv2, [conv2, dict(AUCTION), dict(GEN_A)]),
            (conv3, [conv3, dict(GEN_B), dict(GEN_A)]), step_rows()]


def test_n03_new_case_seeds_nothing_as_main(monkeypatch):
    """N03 FIX1: switch ON, every shape of the new case, with nothing parked before, over a converted
    park and over a genuine park already on the request: no row of the step is seeded, as on main.
    69342908 seeded every dict row with an amount."""
    setflags(monkeypatch, pnl="true")
    for preset in (None, CONV_PARK, GEN_PARK):
        for best, rows in new_case_shapes():
            svc = scs.StructuredComparisonService()
            if preset is not None:
                svc._parked_price[DIOR] = dict(preset)
            svc._p2_park_reseller(DIOR, best, rows, "BHD")
            assert svc._price_candidates.get(DIOR, []) == [], (preset, best, seeded(svc))
