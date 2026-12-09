"""SV0c: the fragrance reconcile's size pend keeps the hidden listing's stock state and shop, and
the stored-price step refuses an out-of-stock hidden listing only against the same shop.

ENABLE_SV0_SIZE_PEND_STOCK (default OFF, the house boolean idiom, read per call) lets the older
size reconcile's pend (price_service ``_mark_size_pending``) keep, on the PRODUCT dict, a private
stash ``_size_pend_hidden = {"in_stock", "host", "size_ml"}`` of
the dict price it hides. The stored-price step reads that stash only inside the SV0b case (a
size pend, ENABLE_SV0_SIZE_PEND on): a hidden listing that was out of stock AT THE TYPED SIZE
refuses the stored offer of that EXACT shop (``live_refused_same_shop``; a sister storefront or
another shop is not refused); with no shop known the slot is refused as ``live_out_of_stock``; in
stock, stock unknown, another listing size or no stash: as SV0b. The step drops the stash after a serve, and the
response builder drops it always, so it never reaches the wire or the stored comparison.

A STATED LIMIT (L1'): the same shop's fresher in-stock live price at the typed size is still
replaced by the stored one (the relay's ruling).

The harness (the in-memory store, the fake service-role client and the run) is the one of
tests/test_sv0_match.py. Rule P: invented houses and names, made-up hosts under the reserved
endings .example and .test. Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import asyncio
import copy
import json
import types

import pytest

from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    CLEARED_ENV,
    HOST_A,
    HOST_C,
    OTHER,
    _mod,
    _pd,
    _pending,
    _price_f,
    _prod,
    _run,
    _served,
    _showable,
    _shown_partner,
    _snap,
    _store_f,
    _untouched,
)

SIZE_SWITCH = "ENABLE_SV0_SIZE_PEND"
STASH_SWITCH = "ENABLE_SV0_SIZE_PEND_STOCK"
STASH = "_size_pend_hidden"
ASK_200 = "Testhouse Alpha Ember Nine EDP 200ml"
NAME_200 = "Testhouse Alpha Ember Nine Eau de Parfum 200ml"
URL_200 = "https://" + HOST_A + "/products/testhouse-alpha-ember-nine-edp-200ml"
URL_200_C = "https://" + HOST_C + "/products/testhouse-alpha-ember-nine-edp-200ml"
URL_200_WWW = "https://www." + HOST_A + "/products/testhouse-alpha-ember-nine-edp-200ml"
QUERY = "%s vs %s" % (ASK_200, OTHER)
NAME_50 = "Testhouse Alpha Ember Nine Eau de Parfum 50ml"
URL_50 = "https://" + HOST_A + "/products/testhouse-alpha-ember-nine-edp-50ml"
SISTER_SUB = "https://bh." + HOST_A + "/products/testhouse-alpha-ember-nine-edp-200ml"
SISTER_TLD = "https://shop-a.test/products/testhouse-alpha-ember-nine-edp-200ml"
URL_SHAPES = (URL_200, URL_200_WWW, "https://user@" + HOST_A + "/p/x-200ml", "https://" + HOST_A + ":443/p/x-200ml",
              "https://SHOP-A.EXAMPLE/p/x-200ml", "https://" + HOST_A + "./p/x-200ml", "https://[bad/x",
              "not an address", SISTER_SUB)
ON_VALUES = ("true", "TRUE", " on ", "1", "yes")
OFF_VALUES = (None, "", "false", "0", "off", "garbage")
PRIVATE_ENV = (SIZE_SWITCH, STASH_SWITCH, "ENABLE_PRICE_NOT_LOST")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    for name in CLEARED_ENV + PRIVATE_ENV:
        monkeypatch.delenv(name, raising=False)
    yield


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _set(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


def _store_200(store=None):
    return _store_f(store, name=NAME_200, url=URL_200, size=200)


def _price_200():
    return _price_f(url=URL_200, title=NAME_200, size="200ml")


_DROP = object()  # a key the listing does not carry


def _live(url=URL_200, **kw):
    """A hidden live listing of slot 0 at its own typed size (200 ml)."""
    out = {"amount": 59.0, "currency": "BHD", "source_method": "page_scrape", "url": url,
           "title": NAME_200, "retailer": HOST_A, "size": "200ml"}
    out.update(kw)
    return {k: v for k, v in out.items() if v is not _DROP}


def _reconciled(live):
    """The pair 200 ml against 100 ml through the REAL fragrance reconcile: slot 0 is pended for
    size (the pair's target is the smaller typed size), slot 1 keeps its shown 100 ml price."""
    from app.services import price_service as ps

    partner = _shown_partner()
    assert _showable(OTHER, partner), "precondition: the builder shows the partner's price"
    pd = [_pd(ASK_200, price=copy.deepcopy(live), best_price=live.get("amount"), retailer=live.get("retailer")),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=partner["amount"], retailer=partner["retailer"])]
    ps.reconcile_pair_fairness(pd, QUERY, "fragrances")
    assert pd[0]["price"].get("unavailable") is True, pd[0]["price"]
    assert pd[0]["price"].get("reason") == "size_mismatch", pd[0]["price"]
    assert pd[1]["price"].get("unavailable") is not True, pd[1]["price"]
    return pd


def _step(mp, caplog, mod, pd, store=None):
    return _run(mp, caplog, mod, store if store is not None else _store_200(), pd=pd,
                products=[_prod(ASK_200), _prod(OTHER)], explicit_pair=(ASK_200, OTHER), query=QUERY)


def _size_pend(size="200ml"):
    out = _pending("size_mismatch")
    if size:
        out["size"] = size
    return out


# ---------------------------------------------------------------------------
# RED rows (fail at base: no stash is kept, read or dropped)
# ---------------------------------------------------------------------------

def rule_c01(mp, caplog, mod):
    """SV0b's B09 with the stash kept: the same shop's live listing was out of stock."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    pd = _reconciled(_live(in_stock=False))
    before0 = _snap(pd[0])
    out = _step(mp, caplog, mod, pd)
    assert out.r0 == "live_refused_same_shop", out.lines
    _untouched(out, 0, before0)
    assert out.lines[0].startswith("[SV0] slots=1 served=0 r0=live_refused_same_shop r1=- "), out.lines


def rule_c01b(mp, caplog, mod):
    """Out of stock and no address: refused at the eligibility, no store read."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    pd = _reconciled(_live(url=_DROP, in_stock=False))
    before0 = _snap(pd[0])
    out = _step(mp, caplog, mod, pd)
    assert out.r0 == "live_out_of_stock", out.lines
    _untouched(out, 0, before0)
    assert out.client.queries == [], out.client.queries
    assert out.lines[0].startswith("[SV0] slots=1 served=0 r0=live_out_of_stock r1=- "), out.lines


def rule_c02(mp, caplog, mod):
    """The real reconcile writes the stash on the PRODUCT dict, never on the price."""
    _set(mp, STASH_SWITCH, "true")
    for live, want in (
        (_live(url=URL_200_WWW, in_stock=False), {"in_stock": False, "host": HOST_A, "size_ml": 200}),
        (_live(in_stock=True), {"in_stock": True, "host": HOST_A, "size_ml": 200}),
        (_live(), {"in_stock": None, "host": HOST_A, "size_ml": 200}),
        (_live(in_stock="no"), {"in_stock": None, "host": HOST_A, "size_ml": 200}),
        (_live(url=_DROP, in_stock=False), {"in_stock": False, "host": "", "size_ml": 200}),
        (_live(url="not an address", in_stock=False), {"in_stock": False, "host": "", "size_ml": 200}),
        (_live(url="https://[bad/x", in_stock=False), {"in_stock": False, "host": "", "size_ml": 200}),
        (_live(url=URL_50, title=NAME_50, size="50ml", in_stock=False),
         {"in_stock": False, "host": HOST_A, "size_ml": 50}),
    ):
        pd = _reconciled(live)
        assert pd[0].get(STASH) == want, (live, pd[0].get(STASH))
        assert STASH not in pd[0]["price"], pd[0]["price"]
        assert STASH not in pd[1], pd[1]


def rule_c03(mp, caplog, mod):
    """After a serve the step drops the stash with the two older ones."""
    _set(mp, SIZE_SWITCH, "true")
    pd = [_pd(ASK_200, price=_size_pend(), **{STASH: {"in_stock": True, "host": HOST_A}}),
          _pd(OTHER, price=copy.deepcopy(_shown_partner()))]
    out = _step(mp, caplog, mod, pd)
    _served(out, 0, _price_200())
    assert STASH not in out.pd[0], out.pd[0]


def _stashed_pair():
    partner = _shown_partner()
    return [_pd(ASK_200, price=_size_pend(), **{STASH: {"in_stock": False, "host": HOST_A}}),
            _pd(OTHER, price=copy.deepcopy(partner), best_price=partner["amount"], retailer=partner["retailer"])]


def _stored_record(mp, resp):
    """save_comparison's insert into the history table, caught by a fake client (no network)."""
    from app.services import database_service as dbs

    sink = {}

    class _Fake:
        def table(self, name):
            sink["table"] = name
            return self

        def insert(self, record):
            sink["record"] = record
            return self

        def execute(self):
            return types.SimpleNamespace(data=[{"id": "row-1"}])

    mp.setattr(dbs, "get_supabase_client", lambda: _Fake())
    asyncio.run(dbs.save_comparison(resp, QUERY))
    assert sink.get("table") == "comparisons" and "record" in sink, sink
    return sink["record"]


def _no_stash_in_body(mp, resp):
    for i in (0, 1):
        assert STASH not in resp["products"][i], resp["products"][i]
        assert STASH not in resp["overview"]["products"][i], resp["overview"]["products"][i]
    assert STASH not in json.dumps(resp, default=str)
    assert STASH not in json.dumps(_stored_record(mp, resp), default=str)


def rule_c04(mp, caplog, mod):
    """The response builder drops the stash: never in the legacy products list, the overview,
    anywhere in the body, or the history row that stores the body."""
    from app.services.response_builder import build_comparison_response

    resp = build_comparison_response(product_data=_stashed_pair(), region="bahrain", query=QUERY)
    _no_stash_in_body(mp, resp)


def rule_c04b(mp, caplog, mod):
    """The same with ENABLE_PRICE_NOT_LOST on: the legacy list is then built from copies."""
    from app.services.response_builder import build_comparison_response

    _set(mp, "ENABLE_PRICE_NOT_LOST", "true")
    resp = build_comparison_response(product_data=_stashed_pair(), region="bahrain", query=QUERY,
                                     category_used="fragrances")
    _no_stash_in_body(mp, resp)


def rule_c05(mp, caplog, mod):
    """The stash switch is read per call: off, on, off in one process."""
    for value, kept in ((None, False), ("true", True), (None, False)):
        _set(mp, STASH_SWITCH, value)
        pd = _reconciled(_live(in_stock=False))
        assert (STASH in pd[0]) is kept, (value, pd[0])


def rule_c06(mp, caplog, mod):
    for value in ON_VALUES:
        _set(mp, STASH_SWITCH, value)
        pd = _reconciled(_live(in_stock=False))
        assert pd[0].get(STASH) == {"in_stock": False, "host": HOST_A, "size_ml": 200}, (value, pd[0])


# ---------------------------------------------------------------------------
# PINS (pass at base and after)
# ---------------------------------------------------------------------------

def rule_p00(mp, caplog, mod):
    """Another shop's out-of-stock listing never blocks the stored offer (the strict-gain pin)."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    pd = _reconciled(_live(url=URL_200_C, retailer=HOST_C, in_stock=False))
    before1 = _snap(pd[1])
    out = _step(mp, caplog, mod, pd)
    _served(out, 0, _price_200())
    _untouched(out, 1, before1)


def rule_p01(mp, caplog, mod):
    """The stash switch off: the reconcile's product dicts carry no new key, value for value."""
    want0 = {"amount": None, "currency": "BHD", "unavailable": True, "reason": "size_mismatch", "size": "200ml"}
    for value in OFF_VALUES:
        _set(mp, STASH_SWITCH, value)
        _set(mp, SIZE_SWITCH, "true")
        pd = _reconciled(_live(in_stock=False))
        assert pd[0]["price"] == want0, (value, pd[0]["price"])
        assert set(pd[0]) == set(_pd(ASK_200)), (value, sorted(pd[0]))
        assert pd[0]["best_price"] is None and pd[0]["retailer"] is None
        assert STASH not in pd[1], (value, pd[1])


def rule_p02(mp, caplog, mod):
    """In stock at the SAME shop: served (the relay's ruling; limit L1')."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    out = _step(mp, caplog, mod, _reconciled(_live(in_stock=True)))
    _served(out, 0, _price_200())


def rule_p03(mp, caplog, mod):
    """Stock unknown (no in_stock on the listing): served, as SV0b."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    out = _step(mp, caplog, mod, _reconciled(_live()))
    _served(out, 0, _price_200())


def rule_p04(mp, caplog, mod):
    """No stash (a hand-built size pend) with the stash switch on: served, as SV0b's B01."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    pd = [_pd(ASK_200, price=_size_pend()), _pd(OTHER, price=copy.deepcopy(_shown_partner()))]
    out = _step(mp, caplog, mod, pd)
    _served(out, 0, _price_200())


def rule_p05(mp, caplog, mod):
    """The verdict payload never carries the stash."""
    from app.services.extraction_service import _verdict_safe_product

    product = _pd(ASK_200, price=_size_pend(), **{STASH: {"in_stock": False, "host": HOST_A}})
    safe = _verdict_safe_product(product, "fragrances")
    assert STASH not in safe, safe
    assert STASH in product  # copy-on-write: the original is never mutated


def rule_p05b(mp, caplog, mod):
    """The stream's prices event names its keys: a stash on the product never reaches it."""
    import app.services.structured_comparison_service as scs
    from tests.test_m13_04_full_stream_deadline import _mock_to_verdict
    from tests.test_m18_region_guard_prescoring import _collect_until, _event_type, _payload

    service = scs.get_comparison_service()
    _mock_to_verdict(mp, service)

    def _reconcile_with_stash(product_data, *a, **k):  # what the reconcile leaves with the switch on
        product_data[0][STASH] = {"in_stock": False, "host": HOST_A}
        product_data[0]["price"] = _size_pend()
        return True

    mp.setattr(scs, "reconcile_pair_fairness", _reconcile_with_stash)
    events = asyncio.run(_collect_until(service.compare_from_text_streaming(query="A vs B", region="bahrain"),
                                        "prices"))
    payload = _payload(events, "prices")
    assert payload is not None, [_event_type(e) for e in events]
    assert payload["product_0"]["price"]["unavailable"] is True, payload
    assert STASH not in payload["product_0"] and STASH not in json.dumps(payload, default=str), payload


def rule_p09(mp, caplog, mod):
    """The builder drops only the new stash: with none present every key of the product still
    reaches the legacy list (an older stash too, test_prescoring_showable_guard's test_18), so
    with the new switch off the pop changes no byte."""
    from app.services.response_builder import build_comparison_response

    partner = _shown_partner()
    pd = [_pd(ASK_200, price=_size_pend(), _prescoring_showable_rejected="not_showable"),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=partner["amount"], retailer=partner["retailer"])]
    keys = [set(p) for p in pd]
    resp = build_comparison_response(product_data=pd, region="bahrain", query=QUERY)
    for i in (0, 1):
        assert keys[i] <= set(resp["products"][i]), (i, sorted(keys[i] - set(resp["products"][i])))
    assert resp["products"][0]["_prescoring_showable_rejected"] == "not_showable"


def rule_c07(mp, caplog, mod):
    """The stash's host reads every address shape exactly as the step reads hosts (_url_host)."""
    _set(mp, STASH_SWITCH, "true")
    dh = mod._dh()
    for url in URL_SHAPES:
        pd = _reconciled(_live(url=url, in_stock=False))
        got = (pd[0].get(STASH) or {}).get("host")
        assert got == mod._url_host(dh, url), (url, got, mod._url_host(dh, url))


def rule_p10(mp, caplog, mod):
    """A hidden listing of ANOTHER size at the same shop says nothing of the typed size: served."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    out = _step(mp, caplog, mod, _reconciled(_live(url=URL_50, title=NAME_50, size="50ml", in_stock=False)))
    _served(out, 0, _price_200())


def rule_p11(mp, caplog, mod):
    """A sister storefront's out-of-stock page (a subdomain, the same label under another ending)
    never refuses the stored offer: only the exact shop's own listing does."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    for url in (SISTER_SUB, SISTER_TLD):
        out = _step(mp, caplog, mod, _reconciled(_live(url=url, in_stock=False)))
        _served(out, 0, _price_200())


def rule_p12(mp, caplog, mod):
    """An order pin: with the size switch off a size pend that some other mark made eligible is
    never judged by the stash (the pre-scoring guard skips pends today, so production does not
    build this shape)."""
    _set(mp, STASH_SWITCH, "true")
    pd = [_pd(ASK_200, price=_size_pend(), _prescoring_showable_rejected="not_showable",
              **{STASH: {"in_stock": False, "host": HOST_A, "size_ml": 200}}),
          _pd(OTHER, price=copy.deepcopy(_shown_partner()))]
    out = _step(mp, caplog, mod, pd)
    _served(out, 0, _price_200())


def rule_p06(mp, caplog, mod):
    """The main switch off: the step changes nothing and reads nothing."""
    _set(mp, SIZE_SWITCH, "true")
    _set(mp, STASH_SWITCH, "true")
    pd = _reconciled(_live(in_stock=False))
    before = _snap(pd)
    out = _run(mp, caplog, mod, _store_200(), pd=pd, products=[_prod(ASK_200), _prod(OTHER)],
               explicit_pair=(ASK_200, OTHER), query=QUERY, switch=None)
    assert _snap(out.pd) == before
    assert out.lines == [] and out.client.queries == [] and out.client.tables == []


def rule_p07(mp, caplog, mod):
    """ENABLE_SV0_SIZE_PEND off: a stash alone opens nothing (guard_pended, no read)."""
    _set(mp, STASH_SWITCH, "true")
    for stash in ({"in_stock": False, "host": HOST_A}, {"in_stock": False, "host": ""},
                  {"in_stock": True, "host": HOST_A}):
        pd = [_pd(ASK_200, price=_size_pend(), **{STASH: dict(stash)}),
              _pd(OTHER, price=copy.deepcopy(_shown_partner()))]
        before0 = _snap(pd[0])
        out = _step(mp, caplog, mod, pd)
        assert out.r0 == "guard_pended", (stash, out.lines)
        _untouched(out, 0, before0)
        assert out.client.queries == [], out.client.queries


def rule_p08(mp, caplog, mod):
    """The newer reconcile (ENABLE_PRICE_NOT_LOST) runs the older one on a shadow copy: the real
    product dicts never carry the stash."""
    from app.services import price_service as ps

    _set(mp, STASH_SWITCH, "true")
    _set(mp, "ENABLE_PRICE_NOT_LOST", "true")
    partner = _shown_partner()
    pd = [_pd(ASK_200, price=_live(in_stock=False), best_price=59.0, retailer=HOST_A),
          _pd(OTHER, price=copy.deepcopy(partner), best_price=partner["amount"], retailer=partner["retailer"])]
    ps.reconcile_pair_fairness(pd, QUERY, "fragrances")
    assert STASH not in pd[0] and STASH not in pd[1], (sorted(pd[0]), sorted(pd[1]))


# ---------------------------------------------------------------------------
# the tests (each row reaches the module inside the row)
# ---------------------------------------------------------------------------

def test_c01_same_shop_out_of_stock_is_refused(monkeypatch, caplog):
    """C01: the real reconcile pends the same shop's out-of-stock listing for size; the step
    refuses that shop's stored offer (live_refused_same_shop), untouched."""
    rule_c01(monkeypatch, caplog, _mod())


def test_c01b_out_of_stock_without_address_is_refused(monkeypatch, caplog):
    """C01b: an out-of-stock listing with no address: live_out_of_stock, no store read."""
    rule_c01b(monkeypatch, caplog, _mod())


def test_c02_the_reconcile_keeps_the_stash(monkeypatch, caplog):
    """C02: the stash on the product dict: stock as a bool or None, the host as the step reads it."""
    rule_c02(monkeypatch, caplog, _mod())


def test_c03_the_step_drops_the_stash_after_a_serve(monkeypatch, caplog):
    """C03: a served slot carries no stash."""
    rule_c03(monkeypatch, caplog, _mod())


def test_c04_the_builder_drops_the_stash(monkeypatch, caplog):
    """C04: the stash is in no part of the response body or the stored history row."""
    rule_c04(monkeypatch, caplog, _mod())


def test_c04b_the_alias_copies_drop_the_stash(monkeypatch, caplog):
    """C04b: with ENABLE_PRICE_NOT_LOST on the legacy list's copies carry no stash either."""
    rule_c04b(monkeypatch, caplog, _mod())


def test_c05_stash_switch_read_per_call(monkeypatch, caplog):
    """C05: off, on, off in one process: no stash, a stash, no stash."""
    rule_c05(monkeypatch, caplog, _mod())


def test_c06_stash_switch_on_values(monkeypatch, caplog):
    """C06: true, TRUE, " on ", 1 and yes keep the stash."""
    rule_c06(monkeypatch, caplog, _mod())


def test_c07_stash_host_reads_as_the_step_reads_hosts(monkeypatch, caplog):
    """C07: www, user info, a port, upper case, a trailing dot, an unreadable address and a
    subdomain: the stash's host equals the step's own reading of the same address."""
    rule_c07(monkeypatch, caplog, _mod())


def test_p10_another_listing_size_is_served(monkeypatch, caplog):
    """P10: the same shop's out-of-stock listing of another size: the stored offer is served."""
    rule_p10(monkeypatch, caplog, _mod())


def test_p11_sister_storefront_is_served(monkeypatch, caplog):
    """P11: a subdomain or a same-label storefront out of stock: the stored offer is served."""
    rule_p11(monkeypatch, caplog, _mod())


def test_p12_size_switch_off_other_mark_ignores_the_stash(monkeypatch, caplog):
    """P12: the size switch off, a size pend eligible by another mark: the stash is not read."""
    rule_p12(monkeypatch, caplog, _mod())


def test_p00_another_shop_out_of_stock_is_served(monkeypatch, caplog):
    """P00: another shop's out-of-stock listing: the stored offer is served."""
    rule_p00(monkeypatch, caplog, _mod())


def test_p01_stash_switch_off_values_write_nothing(monkeypatch, caplog):
    """P01: absent, "", false, 0, off and garbage: the reconcile's dicts are today's."""
    rule_p01(monkeypatch, caplog, _mod())


def test_p02_same_shop_in_stock_is_served(monkeypatch, caplog):
    """P02: the same shop's in-stock listing: served (limit L1')."""
    rule_p02(monkeypatch, caplog, _mod())


def test_p03_stock_unknown_is_served(monkeypatch, caplog):
    """P03: no stock state on the listing: served."""
    rule_p03(monkeypatch, caplog, _mod())


def test_p04_no_stash_is_served(monkeypatch, caplog):
    """P04: a size pend with no stash: served (SV0b unchanged)."""
    rule_p04(monkeypatch, caplog, _mod())


def test_p05_verdict_payload_holds_no_stash(monkeypatch, caplog):
    """P05: the verdict payload strips the stash."""
    rule_p05(monkeypatch, caplog, _mod())


def test_p05b_stream_prices_event_holds_no_stash(monkeypatch, caplog):
    """P05b: the stream's prices event carries no stash."""
    rule_p05b(monkeypatch, caplog, _mod())


def test_p09_builder_drops_only_the_new_stash(monkeypatch, caplog):
    """P09: with no stash the pop changes nothing: every key still reaches the legacy list."""
    rule_p09(monkeypatch, caplog, _mod())


def test_p06_main_switch_off_changes_nothing(monkeypatch, caplog):
    """P06: the main switch off: nothing changes, nothing is read."""
    rule_p06(monkeypatch, caplog, _mod())


def test_p07_size_switch_off_stash_opens_nothing(monkeypatch, caplog):
    """P07: ENABLE_SV0_SIZE_PEND off: guard_pended whatever the stash says."""
    rule_p07(monkeypatch, caplog, _mod())


def test_p08_newer_reconcile_keeps_no_stash_on_the_real_dicts(monkeypatch, caplog):
    """P08: ENABLE_PRICE_NOT_LOST on: the stash lands on the shadow copy only."""
    rule_p08(monkeypatch, caplog, _mod())
