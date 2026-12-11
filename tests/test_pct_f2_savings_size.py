"""PCT-F2: the home and profile savings count a like-for-like bottle size only (spec
SPEC_PCT-F2.md of side B's lane-B1, section 5: rows R01-R26, R24 dropped; the relay's ruling
ORCH-PCTF2-A answers the nine questions as the spec recommends).

ENABLE_SAVINGS_SIZE_TRUTH (default OFF, the house idiom, read per call) stamps, at the builder's
single exit, metadata.price_size_basis {"mode": "per_ml", "sizes_ml": [a, b]} on a body whose stored
legacy `products` pair holds two different known bottle sizes by INC-PCT1's own rule
(scoring_service.pair_price_basis); any other body gets no key. The saved-history readers key on the
stored stamp only, never on the switch: /home/savings and /profile/monthly-stats count such a row as a
decision and add 0 BHD, /home/smart-pick never picks it. Migration 057 re-creates the SQL twin with
the B1, F4 and PCT-F2 rules; its rollback puts back migration 036's exact function.

Row classes: the RED rows (R01, R02, R08, R10, R11, R12, R13, R20, R21, R25) fail at the base on an
AssertionError only (every name they call exists at the base; the one new name is read through
getattr); the CONTROL rows (R03-R07, R09, R14-R19, R22, R23, R26) pass at the base and after, each
killable by its named mutant (writer W1-W10, readers RM1-RM11, migration M1-M5, CLAUDE.md D1). R09,
R22 and R23 check the half that needs the new code or file only where it exists (the INC-PCT1 file's
rule), so they hold at the base. Each row ends in ONE assertion over a dict that also holds its
preconditions.

Every row sets its switches itself (deleted for off, the house word for on), never from the real
environment: the autouse fixture deletes every ENABLE_* name and refuses and records any resolution
or connection that is not a loopback address (zero network). The builder rows stand in an always-true
price chokepoint, so the invented amounts reach the stored alias as given. The route rows drive the
in-process app with every outside call replaced (no store, no cache, no model, no personalisation).
Invented houses, names and hosts (under example.test); no page or row of a real shop. Pure ASCII, LF.
"""
from __future__ import annotations

import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

import asyncio
import copy
import importlib
import ipaddress
import json
import logging
import os
import re
import socket
import types
from pathlib import Path

from fastapi.testclient import TestClient

# Every app module the rows reach is imported here, at collection, so no app module is first
# imported inside a row (the INC-PCT1 file's rule).
import app.services.structured_comparison_service as scs
from app.api import home_routes as hr
from app.api import profile_routes as pfr
from app.api import text_routes as tr
from app.api.auth_routes import get_current_user, get_optional_user
from app.main import app as fastapi_app
from app.middleware.rate_limiter import limiter
from app.services import extraction_service as _exs  # noqa: F401  (_p2_is_fragrance imports it lazily)
from app.services import price_service as ps
from app.services import response_builder as rb
from app.services import scoring_service as ss
from tests.test_m13_04_full_stream_deadline import _collect
from tests.test_m18_region_guard_prescoring import _payload

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its fixture decorator

ROOT = Path(__file__).resolve().parents[1]
MIG = ROOT / "migrations"
RB_DIR = MIG / "rollback"
NAME057 = "057_home_savings_size_basis.sql"
NAME036 = "036_home_savings_aggregate.sql"

SWITCH = "ENABLE_SAVINGS_SIZE_TRUTH"
AGGREGATE = "ENABLE_HOME_SAVINGS_AGGREGATE"
DEADLINE = "ENABLE_FULL_STREAM_DEADLINE"
ON = "true"  # the house word for on
OFF_VALUES = (None, "", "false", "0", "off", "garbage")  # None: deleted
UNSET = OFF_VALUES[0]  # the switch deleted
FALSE_WORD = OFF_VALUES[2]  # the off word R14 reads
R08_VALUES = (ON, "false", ON)
KEY = "price_size_basis"
STAMP = {"mode": "per_ml", "sizes_ml": [200, 100]}
FRAG = "fragrances"

# ------------------------------------------------------------------ the invented pair
BRAND = "Testhouse"
N0 = "Testhouse Alpha Ember Nine EDP"
N1 = "Testhouse Beta Quiet Harbour EDP"
S0 = "Testhouse Gamma Still Water Serum"
S1 = "Testhouse Delta Soft Mist Serum"
QUERY = "%s vs %s" % (N0, N1)
SHOP = "Testshop"
URL0 = "https://shop-one.example.test/products/alpha-ember-nine"
URL1 = "https://shop-two.example.test/products/beta-quiet-harbour"
USER_ID = "pct-f2-user"
WHEN = "2026-12-01T00:00:00Z"
PICK_KEYS = sorted(["comparison_id", "winner_name", "runner_up_name", "winner_price_bhd", "runner_up_price_bhd",
                    "reason_key", "reason_params", "category", "updated_at", "winner_sub", "runner_up_sub",
                    "verdict_short", "winner_image_url", "runner_up_image_url"])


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
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(rb, "_FACTUAL_VERDICT_DIAG_FLAG", None)
    attempts = []
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect

    def _getaddrinfo(host, *args, **kwargs):
        if not _loopback(host):
            attempts.append("getaddrinfo")
            raise OSError("PCT-F2 rows: network refused")
        return real_getaddrinfo(host, *args, **kwargs)

    def _connect(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if not _loopback(host):
            attempts.append("connect")
            raise OSError("PCT-F2 rows: network refused")
        return real_connect(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", _connect)
    yield
    count = len(attempts)
    assert count == 0, "a PCT-F2 row tried the network: %d attempt(s), kinds %s" % (count, sorted(set(attempts)))


def _set(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


def _switch(mp, value):
    _set(mp, SWITCH, value)


def _green():
    """True once the build is in (the new switch reader exists)."""
    return callable(getattr(rb, "savings_size_truth_enabled", None))


def _why(row, observed, expected):
    """A failure message of keys and short values only: never a page, a title or brand text."""
    keys = sorted(k for k in set(observed) | set(expected) if observed.get(k) != expected.get(k))
    text = "; ".join("%s: got %r, want %r" % (k, observed.get(k), expected.get(k)) for k in keys)
    return "%s %s" % (row, text[:600])


# ------------------------------------------------------------------ the builder rig
def _always_shown(*args, **kwargs):
    return True


def _shown(mp):
    """The builder's price chokepoint stands aside: the invented prices reach the alias as given."""
    mp.setattr(ps, "is_price_showable", _always_shown)


def _side(name, amount, *, size_ml=None, title=None, currency="BHD", category=FRAG, url=URL0):
    price = {"amount": amount, "currency": currency, "source_method": "local_bhd", "retailer": SHOP,
             "url": url, "title": title or name, "in_stock": True}
    if size_ml is not None:
        price["size_ml"] = size_ml
    return {"brand": BRAND, "name": name, "full_name": name, "category": category, "price": price,
            "best_price": amount, "retailer": SHOP}


def _r01_pair():
    """29.9 BHD for 200 ml (slot 0) against 10.0 BHD for 100 ml (slot 1), each size on the price."""
    return [_side(N0, 29.9, size_ml=200, url=URL0), _side(N1, 10.0, size_ml=100, url=URL1)]


def _build(pd, category=FRAG):
    return rb.build_comparison_response(product_data=pd, region="bahrain", query=QUERY, category_used=category)


def _stamp(body):
    return (body.get("metadata") or {}).get(KEY)


def _canon(body):
    """The body as stored text, without the one wall-clock field (metadata.timestamp)."""
    data = json.loads(json.dumps(body, default=str, sort_keys=True))
    if isinstance(data.get("metadata"), dict):
        data["metadata"].pop("timestamp", None)
    return json.dumps(data, sort_keys=True)


def _amounts(body):
    return [((p or {}).get("price") or {}).get("amount") for p in body.get("products") or []]


# ------------------------------------------------------------------ writer rows (response_builder)


def test_pct_f2_r01_two_sizes_on_the_price_are_stamped(monkeypatch):
    """R01 (RED). Switch on; a fragrance pair 29.9 BHD / 200 ml and 10.0 BHD / 100 ml (price.size_ml):
    metadata.price_size_basis is {"mode": "per_ml", "sizes_ml": [200, 100]} (slot order). Base: no key.
    Mutant W1: the stamp block removed."""
    _shown(monkeypatch)
    _switch(monkeypatch, ON)
    body = _build(_r01_pair())
    observed = {"amounts": _amounts(body), "stamp": _stamp(body)}
    expected = {"amounts": [29.9, 10.0], "stamp": STAMP}
    assert observed == expected, _why("R01", observed, expected)


def test_pct_f2_r02_sizes_only_in_the_listing_titles_are_stamped(monkeypatch):
    """R02 (RED). The same pair with the sizes only in the listing titles ("... 200ml", "... 100 ml"; no
    size_ml): the same stamp. Base: no key. Mutant W2: the helper reads price.size_ml only."""
    _shown(monkeypatch)
    _switch(monkeypatch, ON)
    pd = [_side(N0, 29.9, title=N0 + " 200ml", url=URL0), _side(N1, 10.0, title=N1 + " 100 ml", url=URL1)]
    body = _build(pd)
    observed = {"amounts": _amounts(body), "stamp": _stamp(body)}
    expected = {"amounts": [29.9, 10.0], "stamp": STAMP}
    assert observed == expected, _why("R02", observed, expected)


def test_pct_f2_r03_one_size_twice_gets_no_key(monkeypatch):
    """R03 (CONTROL). Switch on; 100 ml against 100 ml: no key, and the body equals the switch-off body
    (bar the wall-clock timestamp). Mutant W3: {"mode": "raw"} written on a raw pair."""
    _shown(monkeypatch)
    pair = [_side(N0, 29.9, size_ml=100, url=URL0), _side(N1, 10.0, size_ml=100, url=URL1)]
    off = _canon(_build(copy.deepcopy(pair)))
    _switch(monkeypatch, ON)
    body = _build(copy.deepcopy(pair))
    observed = {"key": KEY in (body.get("metadata") or {}), "equal to OFF": _canon(body) == off}
    expected = {"key": False, "equal to OFF": True}
    assert observed == expected, _why("R03", observed, expected)


def test_pct_f2_r04_one_unknown_size_gets_no_key(monkeypatch):
    """R04 (CONTROL). Switch on; slot 0 carries 200 ml, slot 1 no size anywhere (no size_ml, no ml token
    in its title): no key. Mutant W4: an unknown size taken as different."""
    _shown(monkeypatch)
    _switch(monkeypatch, ON)
    body = _build([_side(N0, 29.9, size_ml=200, url=URL0), _side(N1, 10.0, url=URL1)])
    observed = {"amounts": _amounts(body), "key": KEY in (body.get("metadata") or {})}
    expected = {"amounts": [29.9, 10.0], "key": False}
    assert observed == expected, _why("R04", observed, expected)


def test_pct_f2_r05_two_currencies_get_no_key(monkeypatch):
    """R05 (CONTROL). Switch on; BHD for 200 ml against SAR for 100 ml: no key. Mutant W5: the currency
    condition dropped."""
    _shown(monkeypatch)
    _switch(monkeypatch, ON)
    body = _build([_side(N0, 29.9, size_ml=200, url=URL0), _side(N1, 10.0, size_ml=100, currency="SAR", url=URL1)])
    observed = {"amounts": _amounts(body), "key": KEY in (body.get("metadata") or {})}
    expected = {"amounts": [29.9, 10.0], "key": False}
    assert observed == expected, _why("R05", observed, expected)


def test_pct_f2_r06_a_skincare_pair_gets_no_key(monkeypatch):
    """R06 (CONTROL). Switch on; a skincare pair, 50 ml against 100 ml, category skincare: no key (the
    INC-PCT1 rule is for fragrances only). Mutant W6: "fragrances" passed always."""
    _shown(monkeypatch)
    _switch(monkeypatch, ON)
    pd = [_side(S0, 29.9, size_ml=50, category="skincare", url=URL0),
          _side(S1, 10.0, size_ml=100, category="skincare", url=URL1)]
    body = _build(pd, category="skincare")
    observed = {"amounts": _amounts(body), "key": KEY in (body.get("metadata") or {})}
    expected = {"amounts": [29.9, 10.0], "key": False}
    assert observed == expected, _why("R06", observed, expected)


def test_pct_f2_r07_off_values_change_no_byte(monkeypatch):
    """R07 (CONTROL). R01's pair with the switch deleted, "", "false", "0", "off" and "garbage": no key,
    and each body equals the switch-deleted body. Mutant W7: the reader accepts any non-empty value."""
    _shown(monkeypatch)
    _switch(monkeypatch, UNSET)
    unset = _canon(_build(_r01_pair()))
    keys, equal = [], []
    for value in OFF_VALUES:
        _switch(monkeypatch, value)
        body = _build(_r01_pair())
        keys.append(KEY in (body.get("metadata") or {}))
        equal.append(_canon(body) == unset)
    observed = {"key": keys, "equal to unset": equal}
    expected = {"key": [False] * len(OFF_VALUES), "equal to unset": [True] * len(OFF_VALUES)}
    assert observed == expected, _why("R07", observed, expected)


def test_pct_f2_r08_the_switch_is_read_per_call(monkeypatch):
    """R08 (RED). One process, three builds of R01's pair with the switch at "true", "false", "true":
    key, none, key. Base: none, none, none. Mutant W8: the switch read once at import."""
    _shown(monkeypatch)
    seen = []
    for value in R08_VALUES:
        _switch(monkeypatch, value)
        seen.append(_stamp(_build(_r01_pair())))
    observed = {"stamps": seen}
    expected = {"stamps": [STAMP, None, STAMP]}
    assert observed == expected, _why("R08", observed, expected)


def _raise_runtime(*args, **kwargs):
    raise RuntimeError("an invented fault")


def test_pct_f2_r09_a_fault_leaves_the_off_body_and_one_warning(monkeypatch, caplog):
    """R09 (CONTROL). Switch on and scoring_service.pair_price_basis patched to raise: the body equals the
    switch-off body and the builder logs exactly one WARNING "[SAVINGS_SIZE] stamp skipped: RuntimeError"
    (the S81-11b form: the type name only). The WARNING half is checked where the stamp exists (the build;
    at the base no stamp runs, so no such line). Mutant W9: the message text logged."""
    _shown(monkeypatch)
    off = _canon(_build(_r01_pair()))
    _switch(monkeypatch, ON)
    monkeypatch.setattr(ss, "pair_price_basis", _raise_runtime)
    caplog.set_level(logging.WARNING, logger=rb.logger.name)
    caplog.clear()
    body = _build(_r01_pair())
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("[SAVINGS_SIZE]")]
    want = ["[SAVINGS_SIZE] stamp skipped: RuntimeError"] if _green() else []
    observed = {"equal to OFF": _canon(body) == off, "warnings": lines}
    expected = {"equal to OFF": True, "warnings": want}
    assert observed == expected, _why("R09", observed, expected)


# ------------------------------------------------------------------ R10: every way out
def _route_persisted(mp, body):
    """GET /api/v1/text/compare over the in-process app (the phone's route) for one signed-in user, the
    History persist captured (the capture of tests/test_inc_p2_fix1.py): the service returns `body`, and
    every outside call of the route is replaced (preferences, the credit, the search log, the persist,
    the lifetime counter), so nothing reaches a store."""
    saved = []

    async def _quiet(*args, **kwargs):
        return None

    async def _no_preferences(user_id):
        return {"success": False}

    async def _credit(*args, **kwargs):
        return {"allowed": True, "consumed": False, "consumed_keys": None}

    def _capture(**kwargs):
        saved.append(copy.deepcopy(kwargs.get("full_response")))
        return _quiet()

    class _Service:
        async def compare_from_text(self, **kwargs):
            return body

    user = {"id": USER_ID}
    mp.setitem(fastapi_app.dependency_overrides, get_optional_user, lambda: user)
    mp.setattr(limiter, "enabled", False)
    mp.setattr(tr, "get_comparison_service", lambda: _Service())
    mp.setattr(tr, "get_user_preferences", _no_preferences)
    mp.setattr(tr, "consume_comparison_credit", _credit)
    mp.setattr(tr, "log_search", _quiet)
    mp.setattr(tr, "save_comparison_and_track_cohort", _capture)
    mp.setattr(tr, "_persist_comparison_bounded", _capture)
    mp.setattr(tr, "record_lifetime_comparison", _quiet)
    client = TestClient(fastapi_app, raise_server_exceptions=False)
    resp = client.get("/api/v1/text/compare", params={"product_a": N0, "product_b": N1})
    reply = resp.json() if resp.status_code == 200 else {}
    return resp.status_code, reply, saved


def _stream_events(mp):
    """compare_from_text_streaming on the in-process service with R01's pair: the parse, the product fetch
    and the reconcile replaced, the verdict never returning, ENABLE_FULL_STREAM_DEADLINE on with a 1 s hard
    cap (the rig of tests/test_m13_04_full_stream_deadline.py), so the stream ends with the deadline
    partial that the builder builds from the products the fetch stashed; real scoring (pure, $0)."""
    _set(mp, DEADLINE, ON)
    mp.setattr(scs, "STREAM_HARD_CAP_SECONDS", 1.0, raising=False)
    service = scs.get_comparison_service()
    pair = _r01_pair()
    slots = {N0: 0, N1: 1}

    async def _parse(*args, **kwargs):
        return ({"products": [{"brand": BRAND, "name": N0, "category": FRAG},
                              {"brand": BRAND, "name": N1, "category": FRAG}],
                 "comparison_type": "value"}, {})

    async def _fetch(product, *args, **kwargs):
        slot = slots.get(product.get("name"), 0)
        side = copy.deepcopy(pair[slot])
        side.update({"specs": {"concentration": "EDP"}, "reviews": {"highlights": []}, "fact_check": {},
                     "image_url": None})
        buffer = getattr(service, "_early_specs_buffer", None)
        if isinstance(buffer, list) and len(buffer) == 2:
            buffer[slot] = side
        return side

    async def _never(*args, **kwargs):
        await asyncio.sleep(60)
        return ({}, {})

    mp.setattr(scs, "parse_product_query", _parse)
    mp.setattr(scs, "reconcile_pair_fairness", lambda *args, **kwargs: None)
    mp.setattr(scs, "generate_comparison", _never)
    mp.setattr(service, "_fetch_product_data", _fetch)
    return asyncio.run(_collect(service.compare_from_text_streaming(query=QUERY, region="bahrain"), 10.0))


def test_pct_f2_r10_every_way_out_carries_the_stamp(monkeypatch):
    """R10 (RED, every way out). Switch on, R01's pair. (a) Through the GET text route with the History
    persist captured: the body handed to the persist and the route's reply carry the stamp. (b) Through
    the stream: the `complete` payload carries it and the `prices` event carries no price_size_basis.
    Base: no stamp anywhere. Mutant W10: the key written on a copy that is not the persisted body."""
    _shown(monkeypatch)
    _switch(monkeypatch, ON)
    status, reply, saved = _route_persisted(monkeypatch, _build(_r01_pair()))
    events = _stream_events(monkeypatch)
    prices = _payload(events, "prices")
    complete = _payload(events, "complete")
    observed = {
        "route status": status,
        "persisted": len(saved),
        "persisted stamp": _stamp(saved[0]) if saved else None,
        "reply stamp": _stamp(reply),
        "prices event": isinstance(prices, dict),
        "key in prices event": KEY in json.dumps(prices, default=str),
        "stream complete stamp": _stamp(complete) if isinstance(complete, dict) else None,
    }
    expected = {"route status": 200, "persisted": 1, "persisted stamp": STAMP, "reply stamp": STAMP,
                "prices event": True, "key in prices event": False, "stream complete stamp": STAMP}
    assert observed == expected, _why("R10", observed, expected)


# ------------------------------------------------------------------ the reader rig (home_routes, profile_routes)
class _Query:
    """The store client's query chain: every filter returns the chain; execute gives the table's rows."""

    def __init__(self, store, name):
        self._store = store
        self._name = name

    def select(self, *args, **kwargs):
        self._store.selects.append(self._name)
        return self

    def eq(self, *args, **kwargs):
        return self

    def gte(self, *args, **kwargs):
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def single(self):
        return self

    def execute(self):
        return types.SimpleNamespace(data=copy.deepcopy(self._store.tables.get(self._name, [])))


class _Store:
    """An invented store client: named tables of rows and one RPC answer, every call recorded."""

    def __init__(self, tables=None, rpc_rows=None):
        self.tables = tables or {}
        self.rpc_rows = rpc_rows or []
        self.selects = []
        self.rpcs = []

    def table(self, name):
        return _Query(self, name)

    def rpc(self, name, params):
        self.rpcs.append([name, dict(params)])
        rows = copy.deepcopy(self.rpc_rows)
        return types.SimpleNamespace(execute=lambda: types.SimpleNamespace(data=rows))


def _client(mp, store):
    """The in-process app for one signed-in user without a token (the admin client is the store), no
    cache, no rate limit."""
    user = {"id": USER_ID}
    mp.setitem(fastapi_app.dependency_overrides, get_current_user, lambda: user)
    mp.setattr(limiter, "enabled", False)
    for module in (hr, pfr):
        mp.setattr(module, "get_admin_supabase_client", lambda: store)
        mp.setattr(module, "get_user_supabase_client", lambda token: store)
        mp.setattr(module, "_redis_get", lambda key: None)
        mp.setattr(module, "_redis_set", lambda key, value, ex=None: True)
    return TestClient(fastapi_app, raise_server_exceptions=False)


def _home(mp, rows, store=None):
    store = store or _Store({"comparisons": rows})
    resp = _client(mp, store).get("/api/v1/home/savings")
    return {"status": resp.status_code, "payload": resp.json() if resp.status_code == 200 else None}


def _monthly(mp, rows):
    resp = _client(mp, _Store({"comparisons": rows})).get("/api/v1/profile/monthly-stats")
    payload = resp.json() if resp.status_code == 200 else {}
    month = payload.pop("month", None)
    return {"status": resp.status_code, "month": isinstance(month, str) and bool(month), "payload": payload}


def _pick(rows):
    pick = hr._select_smart_pick([], copy.deepcopy(rows))
    return None if pick is None else pick.get("comparison_id")


def _row(row_id, winner, loser, metadata=None):
    """A stored v2 row: the winner (slot 0) and the loser (slot 1), both BHD."""
    full = {"winner_index": 0,
            "products": [{"brand": BRAND, "name": "Alpha Ember Nine EDP", "price": {"amount": winner, "currency": "BHD"}},
                         {"brand": BRAND, "name": "Beta Quiet Harbour EDP", "price": {"amount": loser, "currency": "BHD"}}],
            "scoring": {"dimension_winners": {}}}
    if metadata is not None:
        full["metadata"] = metadata
    return {"id": row_id, "created_at": WHEN, "full_response": full}


STAMP_B = {"mode": "per_ml", "sizes_ml": [100, 200]}
ROW_A = _row("row-a", 10.0, 15.0)
ROW_B = _row("row-b", 10.0, 29.9, {KEY: STAMP_B})
ROW_C = _row("row-c", 8.0, 10.0)
WANT_HOME = {"savings_bhd": 7.0, "decisions_count": 3, "threshold_met": True}
WANT_HOME_TODAY = {"savings_bhd": 26.9, "decisions_count": 3, "threshold_met": True}
WANT_MONTH = {"decisions_count": 3, "savings_bhd": 7.0, "bonus_credits_this_month": 0, "threshold_met": True}
WANT_MONTH_TODAY = {"decisions_count": 3, "savings_bhd": 26.9, "bonus_credits_this_month": 0, "threshold_met": True}


def test_pct_f2_r11_home_savings_counts_a_stamped_row_and_adds_zero(monkeypatch):
    """R11 (RED). /home/savings, the Python path: rows A (unstamped, 10.0 against 15.0), B (stamped, 10.0
    against 29.9), C (unstamped, 8.0 against 10.0) give {"savings_bhd": 7.0, "decisions_count": 3,
    "threshold_met": true}. Base: 26.9. Mutant RM1: the Home branch removed (26.9). Mutant RM2: the
    branch before the count (count 2)."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [ROW_A, ROW_B, ROW_C])
    expected = {"status": 200, "payload": WANT_HOME}
    assert observed == expected, _why("R11", observed, expected)


def test_pct_f2_r12_monthly_stats_count_a_stamped_row_and_add_zero(monkeypatch):
    """R12 (RED). /profile/monthly-stats over the same rows this month: savings 7.0, count 3. Base: 26.9.
    Mutant RM3: the Profile branch removed."""
    _switch(monkeypatch, ON)
    observed = _monthly(monkeypatch, [ROW_A, ROW_B, ROW_C])
    expected = {"status": 200, "month": True, "payload": WANT_MONTH}
    assert observed == expected, _why("R12", observed, expected)


def test_pct_f2_r13_the_smart_pick_skips_a_stamped_row(monkeypatch):
    """R13 (RED). _select_smart_pick([], [B, A]) picks A; [B] alone gives None. Base: B, then B. Mutant
    RM4: the smart-pick skip removed."""
    _switch(monkeypatch, ON)
    observed = {"pick of B, A": _pick([ROW_B, ROW_A]), "pick of B": _pick([ROW_B])}
    expected = {"pick of B, A": "row-a", "pick of B": None}
    assert observed == expected, _why("R13", observed, expected)


def _reader_results(mp):
    return {"home": _home(mp, [ROW_A, ROW_B, ROW_C]), "profile": _monthly(mp, [ROW_A, ROW_B, ROW_C]),
            "picks": [_pick([ROW_B, ROW_A]), _pick([ROW_B])]}


def test_pct_f2_r14_the_readers_never_read_the_switch(monkeypatch):
    """R14 (CONTROL). R11-R13 with the switch deleted and at "false" give the same results as with the
    switch on (the readers key on the stored stamp only, Q5). Mutant RM5: a reader gated on
    savings_size_truth_enabled()."""
    _switch(monkeypatch, ON)
    on = _reader_results(monkeypatch)
    _switch(monkeypatch, UNSET)
    unset = _reader_results(monkeypatch)
    _switch(monkeypatch, FALSE_WORD)
    false = _reader_results(monkeypatch)
    observed = {"unset": unset, "false": false}
    expected = {"unset": on, "false": on}
    assert observed == expected, _why("R14", observed, expected)


def test_pct_f2_r15_an_unstamped_two_size_row_reads_as_today(monkeypatch):
    """R15 (CONTROL). B without its stamp (metadata present, no price_size_basis): /home/savings gives 26.9
    and count 3, and the smart pick may pick it (today's reading, Q6 forward only). Mutant RM6: a missing
    stamp read as per_ml."""
    _switch(monkeypatch, ON)
    bare = _row("row-b", 10.0, 29.9, {})
    observed = {"home": _home(monkeypatch, [ROW_A, bare, ROW_C]), "pick of B": _pick([bare])}
    expected = {"home": {"status": 200, "payload": WANT_HOME_TODAY}, "pick of B": "row-b"}
    assert observed == expected, _why("R15", observed, expected)


def test_pct_f2_r16_only_an_exact_per_ml_stamp_counts(monkeypatch):
    """R16 (CONTROL). Stamps {"mode": "raw"}, {"mode": "PER_ML"}, {"sizes_ml": [200, 100]}, "per_ml" and []
    read as unstamped: 26.9 and count 3 each time, and the smart pick picks the row. Mutant RM7:
    truthiness or case folding."""
    _switch(monkeypatch, ON)
    stamps = ({"mode": "raw"}, {"mode": "PER_ML"}, {"sizes_ml": [200, 100]}, "per_ml", [])
    seen = []
    for value in stamps:
        row = _row("row-b", 10.0, 29.9, {KEY: value})
        seen.append([_home(monkeypatch, [ROW_A, row, ROW_C])["payload"], _pick([row])])
    observed = {"readings": seen}
    expected = {"readings": [[WANT_HOME_TODAY, "row-b"]] * len(stamps)}
    assert observed == expected, _why("R16", observed, expected)


def test_pct_f2_r17_the_f4_skip_comes_first(monkeypatch):
    """R17 (CONTROL). A row carrying both pair_price_sizes {"mode": "different_sizes"} and the stamp is
    skipped from the sum AND the count (F4 first): {"savings_bhd": 7.0, "decisions_count": 2,
    "threshold_met": false}. Mutant RM8: the PCT-F2 branch placed before the F4 skip."""
    _switch(monkeypatch, ON)
    both = _row("row-d", 10.0, 29.9, {"pair_price_sizes": {"mode": "different_sizes", "sizes_ml": [100, 200]},
                                      KEY: STAMP_B})
    observed = _home(monkeypatch, [ROW_A, both, ROW_C])
    expected = {"status": 200, "payload": {"savings_bhd": 7.0, "decisions_count": 2, "threshold_met": False}}
    assert observed == expected, _why("R17", observed, expected)


def test_pct_f2_r18_the_three_payload_key_sets_stay(monkeypatch):
    """R18 (CONTROL). The key sets of /home/savings, /profile/monthly-stats and the smart pick stay as at
    the base (no payload key added). Mutant RM9: a stamp echo added to a payload."""
    _switch(monkeypatch, ON)
    home = _home(monkeypatch, [ROW_A, ROW_B, ROW_C])["payload"] or {}
    resp = _client(monkeypatch, _Store({"comparisons": [ROW_A, ROW_B, ROW_C]})).get("/api/v1/profile/monthly-stats")
    month = resp.json() if resp.status_code == 200 else {}
    pick = hr._select_smart_pick([], copy.deepcopy([ROW_A])) or {}
    observed = {"home": sorted(home), "profile": sorted(month), "smart pick": sorted(pick)}
    expected = {"home": ["decisions_count", "savings_bhd", "threshold_met"],
                "profile": ["bonus_credits_this_month", "decisions_count", "month", "savings_bhd", "threshold_met"],
                "smart pick": PICK_KEYS}
    assert observed == expected, _why("R18", observed, expected)


def test_pct_f2_r19_the_aggregate_branch_is_one_rpc(monkeypatch):
    """R19 (CONTROL). ENABLE_HOME_SAVINGS_AGGREGATE on: one RPC ("home_savings_aggregate", {"p_user_id":
    ...}) and no select; the payload is the RPC's. Mutant RM10: a select added on the RPC branch."""
    _switch(monkeypatch, ON)
    _set(monkeypatch, AGGREGATE, ON)
    store = _Store({"comparisons": [ROW_A, ROW_B, ROW_C]}, rpc_rows=[{"savings_bhd": 1.5, "decisions_count": 4}])
    home = _home(monkeypatch, [], store=store)
    observed = {"home": home, "rpcs": store.rpcs, "selects": store.selects}
    expected = {"home": {"status": 200, "payload": {"savings_bhd": 1.5, "decisions_count": 4, "threshold_met": True}},
                "rpcs": [["home_savings_aggregate", {"p_user_id": USER_ID}]], "selects": []}
    assert observed == expected, _why("R19", observed, expected)


def _link_row():
    """An invented stored link body in INC-U1's shape: metadata {"query", "input_type": "url"} and no
    price_size_basis; the winner 10.0 BHD for 100 ml, the loser 29.9 BHD for 200 ml, each side with its
    link_key size and variant as the link path writes them."""
    sides = [{"brand": BRAND, "name": "Beta Quiet Harbour EDP", "price": {"amount": 10.0, "currency": "BHD"},
              "link_key": {"brand": "testhouse", "concentration": "EDP", "size_ml": 100}, "variant": "EDP 100ml"},
             {"brand": BRAND, "name": "Alpha Ember Nine EDP", "price": {"amount": 29.9, "currency": "BHD"},
              "link_key": {"brand": "testhouse", "concentration": "EDP", "size_ml": 200}, "variant": "EDP 200ml"}]
    full = {"winner_index": 0, "products": sides, "metadata": {"query": "a vs b", "input_type": "url"}}
    return {"id": "row-link", "created_at": WHEN, "full_response": full}


def test_pct_f2_r26_a_link_row_reads_as_today(monkeypatch):
    """R26 (CONTROL, limit L11, Q9). Switch on; the invented link row beside rows A and C: /home/savings
    {"savings_bhd": 26.9, "decisions_count": 3, "threshold_met": true}, /profile/monthly-stats the same
    this month, and _select_smart_pick([], [link row]) picks it (today's reading). Mutant RM11: a reader
    that derives per_ml from an unstamped row's own size facts (the Q6 alternative)."""
    _switch(monkeypatch, ON)
    link = _link_row()
    observed = {"home": _home(monkeypatch, [ROW_A, link, ROW_C]),
                "profile": _monthly(monkeypatch, [ROW_A, link, ROW_C]), "pick": _pick([link])}
    expected = {"home": {"status": 200, "payload": WANT_HOME_TODAY},
                "profile": {"status": 200, "month": True, "payload": WANT_MONTH_TODAY}, "pick": "row-link"}
    assert observed == expected, _why("R26", observed, expected)


# ------------------------------------------------------------------ migration rows (static text; the real run is a build step)
def _code(sql):
    """`--` comments stripped, whitespace folded, lower case."""
    return " ".join("\n".join(re.sub(r"--.*$", "", ln) for ln in sql.splitlines()).split()).lower()


def _read(path):
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_pct_f2_r20_the_057_pair_exists_once(monkeypatch):
    """R20 (RED). migrations/057_home_savings_size_basis.sql and its rollback (the same name under
    migrations/rollback/) exist once each and each holds statements; 039, 051 and 053 stay absent. Base:
    neither file. Mutant M1: the rollback emptied (missing)."""
    forward = sorted(p.name for p in MIG.glob("057_*.sql"))
    back = sorted(p.name for p in RB_DIR.glob("057_*.sql"))
    taken = sorted(n for n in ("039", "051", "053") if list(MIG.glob(n + "_*.sql")) or list(RB_DIR.glob(n + "_*.sql")))
    filled = [bool(_code(_read(p))) for p in (MIG / NAME057, RB_DIR / NAME057) if p.exists()]
    observed = {"forward": forward, "rollback": back, "reserved taken": taken, "files hold statements": filled}
    expected = {"forward": [NAME057], "rollback": [NAME057], "reserved taken": [], "files hold statements": [True, True]}
    assert observed == expected, _why("R20", observed, expected)


R21_FRAGMENTS = (
    ("B1 skip", "(md ->> 'result_status') is distinct from 'supported_result'"),
    ("F4 skip", "(md -> 'pair_price_sizes' ->> 'mode') is distinct from 'same_size'"),
    ("per_ml flag", "coalesce(md -> 'price_size_basis' ->> 'mode' = 'per_ml', false) as per_ml"),
    ("per_ml adds zero", "sum(case when per_ml then 0 else greatest(loser_amt - winner_amt, 0) end)"),
    ("winner BHD", "products -> widx -> 'price' ->> 'currency' = 'bhd'"),
    ("loser BHD", "products -> (1 - widx) -> 'price' ->> 'currency' = 'bhd'"),
    ("caller guard", "auth.uid() = p_user_id"),
    ("every kept row counted", "count(*)::integer as decisions_count from priced;"),
)


def test_pct_f2_r21_the_forward_body_holds_the_three_rules(monkeypatch):
    """R21 (RED). Comments stripped, the forward body holds the B1 skip, the F4 skip, the per_ml flag and
    its zero in the sum, both BHD lines, the auth.uid() guard and an unfiltered COUNT(*), inside one
    BEGIN ... COMMIT. Base: no file. Mutant M2: the F4 skip dropped. Mutant M3: per_ml rows excluded
    from COUNT(*)."""
    path = MIG / NAME057
    code = _code(_read(path))
    observed = {"present": path.exists(), "begin first": code.startswith("begin;"), "commit last": code.endswith("commit;"),
                "missing": [label for label, fragment in R21_FRAGMENTS if fragment not in code]}
    expected = {"present": True, "begin first": True, "commit last": True, "missing": []}
    assert observed == expected, _why("R21", observed, expected)


_HSA_CREATE = re.compile(r"create\s+or\s+replace\s+function\s+public\.home_savings_aggregate\s*\(", re.I)
_HSA_REVOKE = re.compile(r"revoke\s+all\s+on\s+function\s+public\.home_savings_aggregate\s*\(\s*uuid\s*\)\s+from\s+([^;]+);", re.I)
_HSA_GRANT = re.compile(r"grant\s+\w+\s+on\s+function\s+public\.home_savings_aggregate\s*\(\s*uuid\s*\)\s+to\s+([^;]+);", re.I)


def _roles(text):
    return sorted(r.strip().lower() for r in text.split(",") if r.strip())


def test_pct_f2_r22_every_definition_keeps_036s_grants(monkeypatch):
    """R22 (CONTROL). Every migration file, forward or rollback, that re-creates home_savings_aggregate
    revokes ALL from PUBLIC and anon and grants EXECUTE to authenticated and service_role only, no other
    grant (036 at the base; 036 and the 057 pair after). Mutant M4: a grant to anon."""
    files = sorted(MIG.glob("*.sql")) + sorted(RB_DIR.glob("*.sql"))
    seen = {}
    for path in files:
        code = _code(path.read_text(encoding="utf-8"))
        if not _HSA_CREATE.search(code):
            continue
        rel = path.relative_to(ROOT).as_posix()
        seen[rel] = {"revoke": [_roles(m.group(1)) for m in _HSA_REVOKE.finditer(code)],
                     "grant": [_roles(m.group(1)) for m in _HSA_GRANT.finditer(code)]}
    observed = {"036 among them": "migrations/" + NAME036 in seen, "grants": seen}
    expected = {"036 among them": True,
                "grants": {k: {"revoke": [["anon", "public"]], "grant": [["authenticated", "service_role"]]} for k in seen}}
    assert observed == expected, _why("R22", observed, expected)


def _function_text(sql):
    code = "\n".join(re.sub(r"--.*$", "", ln) for ln in sql.splitlines())
    m = re.search(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+public\.home_savings_aggregate\s*\(.*?\$\$.*?\$\$;", code, re.S | re.I)
    return " ".join(m.group(0).split()) if m else None


def _grant_lines(sql):
    code = _code(sql)
    return [" ".join(m.group(0).split()) for m in re.finditer(
        r"(revoke|grant)\s+\w+\s+on\s+function\s+public\.home_savings_aggregate[^;]*;", code)]


def test_pct_f2_r23_the_rollback_restores_036_exactly(monkeypatch):
    """R23 (CONTROL). The rollback's function text (comments stripped, whitespace folded) equals 036's, and
    so do its REVOKE and GRANT; checked where the rollback exists (R20 pins that it does). Mutant M5: the
    rollback drops the function."""
    path = RB_DIR / NAME057
    present = path.exists()
    observed = {"present": present}
    expected = {"present": present}
    if present:
        mine, base = _read(path), _read(MIG / NAME036)
        text = _function_text(mine)
        observed.update({"function is 036's": text is not None and text == _function_text(base),
                         "grants are 036's": _grant_lines(mine) == _grant_lines(base)})
        expected.update({"function is 036's": True, "grants are 036's": True})
    assert observed == expected, _why("R23", observed, expected)


# ------------------------------------------------------------------ CLAUDE.md
CLAUDE_NEEDLES = (SWITCH, KEY, "tests/test_pct_f2_savings_size.py", "migrations/" + NAME057)


def test_pct_f2_r25_one_claude_md_block(monkeypatch):
    """R25 (RED). CLAUDE.md: one `**INCIDENT LANE unit (PCT-F2` heading after the INC-SLOW1 heading and
    before `## Tests`; its block names ENABLE_SAVINGS_SIZE_TRUTH, price_size_basis, this file and the
    migration; pure ASCII. Base: no block. Mutant D1: the block missing."""
    lines = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (PCT-F2")]
    slow = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-SLOW1")]
    tests_at = [i for i, ln in enumerate(lines) if ln.startswith("## Tests")]
    block = []
    if len(starts) == 1 and len(tests_at) == 1:
        for ln in lines[starts[0]:tests_at[0]]:
            if block and (ln.startswith("**SESSION") or ln.startswith("**INCIDENT")):
                break
            block.append(ln)
    text = "\n".join(block)
    observed = {"headings": len(starts),
                "order": len(starts) == 1 and len(slow) == 1 and len(tests_at) == 1 and slow[0] < starts[0] < tests_at[0],
                "missing": [n for n in CLAUDE_NEEDLES if n not in text], "ascii": all(ord(ch) < 128 for ch in text)}
    expected = {"headings": 1, "order": True, "missing": [], "ascii": True}
    assert observed == expected, _why("R25", observed, expected)
