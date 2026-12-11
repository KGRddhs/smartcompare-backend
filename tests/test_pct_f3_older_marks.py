"""PCT-F3: the two older private marks leave the legacy products list (spec
notes/lane-B1/PCT-F3/SPEC_PCT-F3.md, section 5.1: RED rows R1-R5, CONTROL rows C1-C5; the relay's
ruling ORCH-PCTF3-A, question 5, makes the two way-out pins O1 and O2 of section 5.3 rows).

price_service stashes two private marks on the PRODUCT dict: `_prescoring_showable_rejected`, written
only under ENABLE_PRESCORING_SHOWABLE_GUARD, and `_region_guard_rejected`, written only under
ENABLE_REGION_CURRENCY_GUARD; both switches default OFF. The builder's harvest (it feeds
metadata.guard_rejected) is their last reader in a build. After it, the legacy `products` alias gets
new dicts without each mark whose own switch the harvest read ON; product_data keeps the marks, so a
later build on the same dicts (the hard-cap partial) still harvests them. With no mark under its
switch the alias stays today's object.

Row classes: test_pct_f3_r* fail at the base on an AssertionError only (every name they call exists
at the base); test_pct_f3_c* pass at the base and after; test_pct_f3_o* pin two ways out that are
closed outside this unit's area (the stream's prices event, the verdict payload): they pass at the
base and after, and their mutants lie outside the area. Each row ends in ONE assertion over a dict
that also holds its preconditions.

Every row sets its switches itself (deleted for off, the house word for on), never from the real
environment: the autouse fixture first imports app.main (the dotenv-override hazard, as
tests/test_sv0c_size_pend_stock.py), then deletes every ENABLE_* name (the INC-PCT1 fixture's rule),
then refuses and records any resolution or connection that is not a loopback address (zero network,
as tests/test_prescoring_showable_guard.py). Invented houses and names, no host, no shop. Pure
ASCII, LF.
"""
from __future__ import annotations

import asyncio
import importlib
import ipaddress
import json
import os
import socket
import types

# Every app module the rows reach is imported here, at collection, so no app module is first
# imported inside a row (the INC-PCT1 file's rule).
from app.services import database_service as dbs
from app.services import extraction_service as exs
from app.services import price_service as ps
from app.services import response_builder as rb
from app.services import structured_comparison_service as scs
from tests.test_m13_04_full_stream_deadline import _mock_to_verdict
from tests.test_m18_region_guard_prescoring import _collect_until, _payload

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its fixture decorator

SHOWABLE = "ENABLE_PRESCORING_SHOWABLE_GUARD"
REGION = "ENABLE_REGION_CURRENCY_GUARD"
NOT_LOST = "ENABLE_PRICE_NOT_LOST"
MARK_S = "_prescoring_showable_rejected"
MARK_R = "_region_guard_rejected"
MARKS = (MARK_S, MARK_R)
_ON = "true"  # the house word for on

# ------------------------------------------------------------------ the invented pair
BRAND = "Testhouse"
N0 = "Testhouse Alpha Ember Nine EDP 100ml"
N1 = "Testhouse Beta Quiet Harbour EDP 100ml"
QUERY = "%s vs %s" % (N0, N1)
SLOT0 = {MARK_S: "non_pdp_url"}
SLOT1 = {MARK_R: "region_currency_mismatch"}
WANT_HARVEST = [{"product_index": 0, "reason": "non_pdp_url"},
                {"product_index": 1, "reason": "region_currency_mismatch"}]


def _loopback(host):
    """True for no host and for a loopback address literal (the event loop's own socket pair)."""
    if host in (None, "", b""):
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


@_runner.fixture(autouse=True)
def _hermetic(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)
    attempts = []
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect

    def _getaddrinfo(host, *args, **kwargs):
        if not _loopback(host):
            attempts.append("getaddrinfo")
            raise OSError("PCT-F3 rows: network refused")
        return real_getaddrinfo(host, *args, **kwargs)

    def _connect(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if not _loopback(host):
            attempts.append("connect")
            raise OSError("PCT-F3 rows: network refused")
        return real_connect(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", _connect)
    yield
    count = len(attempts)
    assert count == 0, "a PCT-F3 row tried the network: %d attempt(s), kinds %s" % (count, sorted(set(attempts)))


def _guards(mp, showable, region, not_lost=False):
    """The switches of a row, set inside the row: True sets the house word for on, False deletes the name."""
    for name, on in ((SHOWABLE, showable), (REGION, region), (NOT_LOST, not_lost)):
        if on:
            mp.setenv(name, _ON)
        else:
            mp.delenv(name, raising=False)


def _product(name):
    """An invented product with a pending price (make_pending_price): no shop page, no showability gate."""
    return {"name": name, "full_name": name, "brand": BRAND, "category": "fragrances",
            "price": ps.make_pending_price(currency="BHD", reason="pending_genuine"),
            "best_price": None, "retailer": None}


def _pair(slot0=None, slot1=None):
    """Two fresh products; slot0 / slot1 hold the extra keys of each slot (the marks are set directly on
    the product dicts, as tests/test_m13_region_currency_guard.py does)."""
    pd = [_product(N0), _product(N1)]
    pd[0].update(slot0 or {})
    pd[1].update(slot1 or {})
    return pd


def _build(pd, **kwargs):
    return rb.build_comparison_response(product_data=pd, region="bahrain", query=QUERY, **kwargs)


def _marks_in(products):
    """[slot, mark] for every mark found in a list of product dicts."""
    return [[i, m] for i, p in enumerate(products) for m in MARKS if isinstance(p, dict) and m in p]


def _stored_record(mp, resp):
    """save_comparison's insert into the history table, caught by a fake client (no network; the pattern
    of tests/test_sv0c_size_pend_stock.py)."""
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
    return sink


def _why(row, observed, expected):
    """A failure message of keys and short values only: never a page, a title or brand text."""
    keys = sorted(k for k in set(observed) | set(expected) if observed.get(k) != expected.get(k))
    text = "; ".join("%s: got %r, want %r" % (k, observed.get(k), expected.get(k)) for k in keys)
    return "%s %s" % (row, text[:600])


# ------------------------------------------------------------------ RED rows


def test_pct_f3_r1_showable_mark_leaves_the_legacy_list(monkeypatch):
    """R1 (RED). The showable switch on, the region switch off; slot 0 carries the showable mark
    `non_pdp_url`. The mark is not in resp["products"][0]. Base: it is (the alias is product_data
    itself). Mutant M1: the block's tuple lacks the showable pair."""
    _guards(monkeypatch, showable=True, region=False)
    resp = _build(_pair(SLOT0))
    observed = {"marks in products": _marks_in(resp["products"])}
    expected = {"marks in products": []}
    assert observed == expected, _why("R1", observed, expected)


def test_pct_f3_r2_region_mark_leaves_the_legacy_list(monkeypatch):
    """R2 (RED). The region switch on, the showable switch off; slot 0 carries the region mark
    `region_currency_mismatch`. The mark is not in resp["products"][0]. Base: it is. Mutant M2: the
    block's tuple lacks the region pair."""
    _guards(monkeypatch, showable=False, region=True)
    resp = _build(_pair({MARK_R: "region_currency_mismatch"}))
    observed = {"marks in products": _marks_in(resp["products"])}
    expected = {"marks in products": []}
    assert observed == expected, _why("R2", observed, expected)


def test_pct_f3_r3_no_mark_in_the_body_or_the_history_row(monkeypatch):
    """R3 (RED). Both switches on, ENABLE_PRICE_NOT_LOST off; slot 0 carries the showable mark, slot 1
    the region mark. Neither name is anywhere in the body (json.dumps with default=str) or in the
    save_comparison record that a fake client catches, and the record was caught. Base: both names are
    in both. Mutant M3: the block sits only in the INC-P2 ON branch."""
    _guards(monkeypatch, showable=True, region=True, not_lost=False)
    resp = _build(_pair(SLOT0, SLOT1))
    body = json.dumps(resp, default=str)
    sink = _stored_record(monkeypatch, resp)
    row = json.dumps(sink.get("record"), default=str)
    observed = {"in body": [m for m in MARKS if m in body],
                "record caught": sink.get("table") == "comparisons" and "record" in sink,
                "in record": [m for m in MARKS if m in row]}
    expected = {"in body": [], "record caught": True, "in record": []}
    assert observed == expected, _why("R3", observed, expected)


def test_pct_f3_r4_no_mark_in_the_wire_copies(monkeypatch):
    """R4 (RED). As R3 with ENABLE_PRICE_NOT_LOST on and category_used "fragrances" (the C04b shape of
    tests/test_sv0c_size_pend_stock.py): the legacy list is then INC-P2's wire copies. Precondition: a
    spy around rb._p2_alias_products records one call (the ON branch ran; a wire fault would fall back
    to the OFF branch). Neither mark is in resp["products"][i]. Base: the copies keep every non-_p2
    key. Mutant M4: the block sits only in the INC-P2 OFF branch."""
    _guards(monkeypatch, showable=True, region=True, not_lost=True)
    calls = []
    real = rb._p2_alias_products

    def _spy(product_data, wire):
        calls.append(len(wire))
        return real(product_data, wire)

    monkeypatch.setattr(rb, "_p2_alias_products", _spy)
    resp = _build(_pair(SLOT0, SLOT1), category_used="fragrances")
    observed = {"wire copies built": calls == [2], "marks in products": _marks_in(resp["products"])}
    expected = {"wire copies built": True, "marks in products": []}
    assert observed == expected, _why("R4", observed, expected)


def test_pct_f3_r5_only_the_mark_leaves(monkeypatch):
    """R5 (RED). The showable switch on; slot 0 carries the mark and an invented private key `_f3_kept`.
    resp["products"][0] equals pd[0] minus the mark, key for key (every other key, a private one
    included, stays). Base: the alias is pd[0] itself, mark included. Mutant M5: the block drops every
    `_` key."""
    _guards(monkeypatch, showable=True, region=False)
    pd = _pair({MARK_S: "non_pdp_url", "_f3_kept": "kept"})
    resp = _build(pd)
    got = resp["products"][0]
    want = {k: v for k, v in pd[0].items() if k != MARK_S}
    observed = {"equal": got == want, "extra keys": sorted(set(got) - set(want)),
                "missing keys": sorted(set(want) - set(got))}
    expected = {"equal": True, "extra keys": [], "missing keys": []}
    assert observed == expected, _why("R5", observed, expected)


# ------------------------------------------------------------------ CONTROL rows


def test_pct_f3_c1_the_harvest_still_reads_both_marks(monkeypatch):
    """C1 (CONTROL). As R3: metadata.guard_rejected holds both marks in the harvest's loop order (slot 0
    meets the showable harvest, slot 1 the region harvest; both prices are pending, so the chokepoint
    adds nothing). Mutant M6: the marks dropped before the harvest."""
    _guards(monkeypatch, showable=True, region=True, not_lost=False)
    resp = _build(_pair(SLOT0, SLOT1))
    observed = {"guard_rejected": resp["metadata"].get("guard_rejected")}
    expected = {"guard_rejected": WANT_HARVEST}
    assert observed == expected, _why("C1", observed, expected)


def test_pct_f3_c2_a_second_build_on_the_same_dicts_still_harvests(monkeypatch):
    """C2 (CONTROL). As R3, then a second build on the same product dicts (the hard-cap partial's
    shape): after build 1 both dicts keep their marks, and build 2's guard_rejected equals C1's.
    Mutant M7: an in-place pop beside SV0c's pop in the builder's projection loop."""
    _guards(monkeypatch, showable=True, region=True, not_lost=False)
    pd = _pair(SLOT0, SLOT1)
    _build(pd)
    kept = [pd[0].get(MARK_S), pd[1].get(MARK_R)]
    second = _build(pd)
    observed = {"kept after build 1": kept, "build 2 guard_rejected": second["metadata"].get("guard_rejected")}
    expected = {"kept after build 1": ["non_pdp_url", "region_currency_mismatch"],
                "build 2 guard_rejected": WANT_HARVEST}
    assert observed == expected, _why("C2", observed, expected)


def test_pct_f3_c3_switches_off_the_alias_is_todays_object(monkeypatch):
    """C3 (CONTROL). Both switches off, both marks present (a direct caller's dicts): the alias is
    product_data itself and both marks are there with their values (today's bytes for any input).
    Mutant M8: the drop keyed on the keys alone."""
    _guards(monkeypatch, showable=False, region=False)
    pd = _pair(SLOT0, SLOT1)
    resp = _build(pd)
    observed = {"same object": resp["products"] is pd,
                "marks": [resp["products"][0].get(MARK_S), resp["products"][1].get(MARK_R)]}
    expected = {"same object": True, "marks": ["non_pdp_url", "region_currency_mismatch"]}
    assert observed == expected, _why("C3", observed, expected)


def test_pct_f3_c4_no_mark_the_alias_is_todays_object(monkeypatch):
    """C4 (CONTROL). Both switches on, no mark on either dict: the alias is product_data itself (nothing
    to drop, nothing copied). Mutant M9: new dicts whenever a switch is on (no any() test)."""
    _guards(monkeypatch, showable=True, region=True, not_lost=False)
    pd = _pair()
    resp = _build(pd)
    observed = {"same object": resp["products"] is pd}
    expected = {"same object": True}
    assert observed == expected, _why("C4", observed, expected)


def test_pct_f3_c5_the_overview_never_carries_a_mark(monkeypatch):
    """C5 (CONTROL). Both switch states (both off, then both on), both marks present: neither mark is
    in resp["overview"]["products"][i] (an explicit key set). Mutant M10: the overview projection
    spreads the raw product dict."""
    observed = {}
    for state in (False, True):
        _guards(monkeypatch, showable=state, region=state)
        resp = _build(_pair(SLOT0, SLOT1))
        observed["on" if state else "off"] = _marks_in(resp["overview"]["products"])
    expected = {"off": [], "on": []}
    assert observed == expected, _why("C5", observed, expected)


# ------------------------------------------------------------------ the ways out closed outside the area


def test_pct_f3_o1_the_stream_prices_event_holds_no_mark(monkeypatch):
    """O1 (CONTROL, question 5; closed outside the area). The stream's prices event names its keys: with
    the reconcile patched to leave both marks and a pending price on slot 0 (the P05b pattern of
    tests/test_sv0c_size_pend_stock.py), neither mark is in the event's payload, with both switches off
    and with both on. Mutant OUTSIDE the area (app/services/structured_comparison_service.py): the
    payload spreads the raw product dict."""

    def _reconcile_with_marks(product_data, *args, **kwargs):  # the reconcile leaves both marks
        product_data[0][MARK_S] = "non_pdp_url"
        product_data[0][MARK_R] = "region_currency_mismatch"
        product_data[0]["price"] = ps.make_pending_price(currency="BHD", reason="pending_genuine")
        return True

    observed = {}
    for state in (False, True):
        _guards(monkeypatch, showable=state, region=state)
        service = scs.get_comparison_service()
        _mock_to_verdict(monkeypatch, service)
        monkeypatch.setattr(scs, "reconcile_pair_fairness", _reconcile_with_marks)
        events = asyncio.run(_collect_until(service.compare_from_text_streaming(query="A vs B", region="bahrain"),
                                            "prices"))
        payload = _payload(events, "prices")
        text = json.dumps(payload, default=str)
        slot0 = (payload or {}).get("product_0") or {}
        observed["on" if state else "off"] = {
            "prices event": payload is not None,
            "slot 0 pending": (slot0.get("price") or {}).get("unavailable") is True,
            "marks": [m for m in MARKS if m in text],
        }
    want = {"prices event": True, "slot 0 pending": True, "marks": []}
    expected = {"off": want, "on": want}
    assert observed == expected, _why("O1", observed, expected)


def test_pct_f3_o2_the_verdict_payload_holds_no_mark(monkeypatch):
    """O2 (CONTROL, question 5; closed outside the area). The verdict payload's product projection drops
    every `_` key (the P05 pattern of tests/test_sv0c_size_pend_stock.py): of a dict carrying both
    marks it holds neither, and the original dict keeps both. Mutant OUTSIDE the area
    (app/services/extraction_service.py): the strip keeps `_` keys."""
    _guards(monkeypatch, showable=True, region=True)
    product = _product(N0)
    product.update(SLOT0)
    product.update(SLOT1)
    safe = exs._verdict_safe_product(product, "fragrances")
    observed = {"in payload": [m for m in MARKS if m in safe],
                "kept on the original": [m for m in MARKS if m in product]}
    expected = {"in payload": [], "kept on the original": [MARK_S, MARK_R]}
    assert observed == expected, _why("O2", observed, expected)
