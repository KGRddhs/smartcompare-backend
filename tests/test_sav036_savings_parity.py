"""SAV-036: the Python savings readers read a stored row as migration 036's function does (spec
SPEC_SAV-036.md of side B's orchestrator, section 7 unit 3; the relay's ruling ORCH-SAV-A accepts the
spec's eight answers; the relay's PostgreSQL run of the spec's section 9 settles U1-U9).

One guard is UNFLAGGED: a row whose winner_index is the float 1.0 or 0.0 is skipped instead of raising
(/home/savings, /profile/monthly-stats and the smart pick answer 500 or raise on it at the base).
Everything else is behind the NEW switch ENABLE_SAVINGS_READ_PARITY (default OFF, read per call): ON,
the index is the int 0 or 1 (never a bool or a float) or the string "0" or "1"; an amount is a JSON
number (never a bool; a finite float) or a string that FULLY matches 036's decimal pattern; the saving
is summed in Decimal and the total rounded half up to 2 places once. The smart pick takes the index
rule only.

Row classes: the RED rows (R01-R22, R13b, R16b, R17b) fail at the base on an AssertionError inside the
row's body (every new name is read through getattr; a raise of the base is caught and turned into a
value, or reaches the row as the route's 500); the CONTROL rows (C01-C11) pass at the base and after.
Each row ends in ONE assertion over a dict. The guard rows (R01-R03) run with the switch deleted and
with it "false"; /profile/recent-decisions and the History list
read the index by the same rule in unit SAV-036b (rows S01-S14; C10 keeps the switch-off half).

From the relay's run: a JSON NUMBER 1e1 reads back as 10 and is counted on both sides (C09, a CONTROL);
the STRING "1e1" is a class (R11, R12). Both half-cent cases are held: 0.125 (R16, R17) and the relay's
seventh class, 1.005 against 1.0 (R16b, R17b: SQL 0.01, Python at the base 0.0); R16b also holds the
relay's K6b user, 1.015 against 1.0 (SQL 0.02, Python at the base 0.01).

Every row sets its switches itself, never from the real environment: the autouse fixture deletes every
ENABLE_* name and refuses and records any resolution or connection that is not a loopback address
(zero network). The route rows drive the in-process app with the store, the cache and the rate limit
replaced. Invented rows only ("Alpha Ember" against "Beta Harbour"); no stored row, no count of a
store. Pure ASCII, LF.
"""
from __future__ import annotations

import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

import copy
import importlib
import ipaddress
import json
import os
import re
import socket
import types
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import home_routes as hr
from app.api import profile_routes as pfr
from app.api import history_routes as hsr
from app.api.auth_routes import get_current_user
from app.main import app as fastapi_app
from app.middleware.rate_limiter import limiter

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its fixture decorator

ROOT = Path(__file__).resolve().parents[1]
MIG = ROOT / "migrations"
NAME036 = "036_home_savings_aggregate.sql"
NAME057 = "057_home_savings_size_basis.sql"

SWITCH = "ENABLE_SAVINGS_READ_PARITY"
AGGREGATE = "ENABLE_HOME_SAVINGS_AGGREGATE"
ON = "true"  # the house word for on
UNSET = None  # the switch deleted
ON_WORDS = ("true", "1", "yes", "on")
OFF_WORDS = (None, "", "false", "0", "off", "garbage")

USER_ID = "user-sav036-invented"
CREATED = "2026-12-01T10:00:00+00:00"
FULL_WIDTH_TEN = chr(0xFF11) + chr(0xFF10)  # the two full-width digits one and zero (kept out of the bytes)

PICK_KEYS = sorted(["comparison_id", "winner_name", "runner_up_name", "winner_price_bhd", "runner_up_price_bhd",
                    "reason_key", "reason_params", "category", "updated_at", "winner_sub", "runner_up_sub",
                    "verdict_short", "winner_image_url", "runner_up_image_url"])
HOME_KEYS = ["decisions_count", "savings_bhd", "threshold_met"]
MONTH_KEYS = ["bonus_credits_this_month", "decisions_count", "month", "savings_bhd", "threshold_met"]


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
    attempts = []
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect

    def _getaddrinfo(host, *args, **kwargs):
        if not _loopback(host):
            attempts.append("getaddrinfo")
            raise OSError("SAV-036 rows: network refused")
        return real_getaddrinfo(host, *args, **kwargs)

    def _connect(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if not _loopback(host):
            attempts.append("connect")
            raise OSError("SAV-036 rows: network refused")
        return real_connect(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", _connect)
    yield
    count = len(attempts)
    assert count == 0, "a SAV-036 row tried the network: %d attempt(s), kinds %s" % (count, sorted(set(attempts)))


def _set(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


def _switch(mp, value):
    _set(mp, SWITCH, value)


def _why(row, observed, expected):
    """A failure message of keys and short values only (invented numbers and row ids)."""
    keys = sorted(k for k in set(observed) | set(expected) if observed.get(k) != expected.get(k))
    text = "; ".join("%s: got %r, want %r" % (k, observed.get(k), expected.get(k)) for k in keys)
    return "%s %s" % (row, text[:600])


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
    """The in-process app for one invented user: the store replaced, no cache, no rate limit."""
    user = {"id": USER_ID}
    mp.setitem(fastapi_app.dependency_overrides, get_current_user, lambda: user)
    mp.setattr(limiter, "enabled", False)
    for module in (hr, pfr):
        mp.setattr(module, "get_admin_supabase_client", lambda: store)
        mp.setattr(module, "get_user_supabase_client", lambda *args, **kwargs: store)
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
    """The smart pick's comparison id; a TypeError (the base's raise on a float index) becomes a value,
    so a RED row fails on its assertion."""
    try:
        pick = hr._select_smart_pick([], copy.deepcopy(rows))
    except TypeError:
        return {"raised": "TypeError"}
    return None if pick is None else pick.get("comparison_id")


def _want_home(savings, count):
    return {"status": 200, "payload": {"savings_bhd": savings, "decisions_count": count, "threshold_met": count >= 3}}


def _want_month(savings, count):
    return {"status": 200, "month": True,
            "payload": {"decisions_count": count, "savings_bhd": savings, "bonus_credits_this_month": 0,
                        "threshold_met": count >= 3}}


def _row(row_id, winner_index, a0, a1, metadata=None):
    """A stored v2 row (spec section 3): product 0 "Alpha Ember" at a0, product 1 "Beta Harbour" at a1,
    both BHD, the given winner_index as stored."""
    meta = {"query": "Alpha Ember vs Beta Harbour"}
    if metadata:
        meta.update(metadata)
    full = {"winner_index": winner_index,
            "products": [{"brand": "Alpha", "name": "Ember", "price": {"amount": a0, "currency": "BHD"}},
                         {"brand": "Beta", "name": "Harbour", "price": {"amount": a1, "currency": "BHD"}}],
            "scoring": {"dimension_winners": {}},
            "metadata": meta}
    return {"id": row_id, "full_response": full, "created_at": CREATED}


# C0: the winner (product 1) costs 10, the loser 15: 5.0 saved, one decision.
C0 = _row("row-c0", 1, 15, 10)
K1 = _row("row-k1", "1", 15, 10)  # index the digit string "1"
K1B = _row("row-k1b", "0", 15, 10)  # index the digit string "0"
K2 = _row("row-k2", True, 15, 10)  # index a JSON true
K2B = _row("row-k2b", False, 15, 10)  # index a JSON false
K3 = _row("row-k3", 1.0, 15, 10)  # index the float 1.0
K3B = _row("row-k3b", 0.0, 15, 10)  # index the float 0.0
K3Z = _row("row-k3z", -0.0, 15, 10)  # index the float -0.0 (SAV-036b)
K4W_LEAD = _row("row-k4w-lead", 1, 15, " 10")  # a padded amount (the link path can store it)
K4W_TRAIL = _row("row-k4w-trail", 1, 15, "10 ")
K4W_NL = _row("row-k4w-nl", 1, 15, "10\n")
K4X = _row("row-k4x", 1, 15, "1e1")  # the STRING 1e1 on product 1, the winner
K5 = _row("row-k5", 1, 15, True)  # a JSON true amount
K5B = _row("row-k5b", 1, 15, False)  # a JSON false amount
K6 = _row("row-k6", 1, 10.125, 10.0)  # exact difference 0.125
K6C_1 = _row("row-k6c-1", 1, 10.0625, 10.0)  # two rows of 0.0625
K6C_2 = _row("row-k6c-2", 1, 10.0625, 10.0)
K7 = _row("row-k7", 1, 1.005, 1.0)  # the relay's seventh class: 1.005 against 1.0
K6B = _row("row-k6b", 1, 1.015, 1.0)  # the spec's K6b user (the relay's run: SQL 0.02 and 1)
K4N = _row("row-k4n", 1, 15, json.loads('{"amount": 1e1}')["amount"])  # a JSON NUMBER 1e1, decoded


# ------------------------------------------------------------------ RED rows: the unflagged guard
def test_sav036_r01_home_savings_skips_a_float_index_with_the_switch_off(monkeypatch):
    """R01 (RED). Switch deleted, then "false" (as C01); C0 beside a row whose winner_index is 1.0, then
    beside a row whose winner_index is 0.0: /home/savings answers 200 with 5.0 and one decision each time
    (the row skipped, as 036 skips it). Base: 500 for each (home_routes.py:217 lets 1.0 and 0.0 through,
    :220 `products[1.0]` raises). Mutant MH1: the float test dropped at home :217; mutant MH1b: the guard
    limited to 1.0 (`isinstance(winner_idx, float)` -> `winner_idx == 1.0 and isinstance(winner_idx,
    float)`)."""
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = {"1.0": _home(monkeypatch, [C0, K3]), "0.0": _home(monkeypatch, [C0, K3B])}
        expected[label] = {"1.0": _want_home(5.0, 1), "0.0": _want_home(5.0, 1)}
    assert observed == expected, _why("R01", observed, expected)


def test_sav036_r02_monthly_stats_skip_a_float_index_with_the_switch_off(monkeypatch):
    """R02 (RED). Switch deleted, then "false"; C0 beside the 1.0 row, then beside the 0.0 row:
    /profile/monthly-stats answers 200 with 5.0 and one decision each time. Base: 500 for each
    (profile_routes.py:82, :85). Mutant MM1: the float test dropped at profile :82; mutant MM1b: the
    guard limited to 1.0 (`isinstance(winner_idx, float)` -> `winner_idx == 1.0 and
    isinstance(winner_idx, float)`)."""
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = {"1.0": _monthly(monkeypatch, [C0, K3]), "0.0": _monthly(monkeypatch, [C0, K3B])}
        expected[label] = {"1.0": _want_month(5.0, 1), "0.0": _want_month(5.0, 1)}
    assert observed == expected, _why("R02", observed, expected)


def test_sav036_r03_the_smart_pick_skips_a_float_index_with_the_switch_off(monkeypatch):
    """R03 (RED). Switch deleted, then "false"; the 1.0 row alone and the 0.0 row alone: the smart pick
    gives None for each, without a raise. Base: TypeError at home_routes.py:633 for both. Mutant MS1:
    the float test dropped at home :627."""
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = {"pick of 1.0": _pick([K3]), "pick of 0.0": _pick([K3B])}
        expected[label] = {"pick of 1.0": None, "pick of 0.0": None}
    assert observed == expected, _why("R03", observed, expected)


# ------------------------------------------------------------------ RED rows: the switch
def test_sav036_r04_home_savings_skips_a_0_0_index_with_the_switch_on(monkeypatch):
    """R04 (RED). Switch on; C0 and a row whose winner_index is 0.0: 200, 5.0, one decision. Base: 500
    (`products[0.0]`). Mutant MP1: `_stored_winner_index` returns any `value in (0, 1)`."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [C0, K3B])
    expected = _want_home(5.0, 1)
    assert observed == expected, _why("R04", observed, expected)


def test_sav036_r05_home_savings_count_a_digit_string_index(monkeypatch):
    """R05 (RED). Switch on; C0 and a row whose winner_index is the string "1": 10.0 and two decisions
    (036:69 counts the text '1'). Base: 5.0 and one (home :217 skips it). Mutant MP2: the string branch of
    `_stored_winner_index` dropped."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [C0, K1])
    expected = _want_home(10.0, 2)
    assert observed == expected, _why("R05", observed, expected)


def test_sav036_r06_monthly_stats_count_a_digit_string_index(monkeypatch):
    """R06 (RED). R05 through /profile/monthly-stats: 10.0 and two. Base: 5.0 and one (profile :82).
    Mutant MP2."""
    _switch(monkeypatch, ON)
    observed = _monthly(monkeypatch, [C0, K1])
    expected = _want_month(10.0, 2)
    assert observed == expected, _why("R06", observed, expected)


def test_sav036_r07_the_smart_pick_may_pick_a_digit_string_index(monkeypatch):
    """R07 (RED). Switch on; the "1" row alone: the smart pick picks it. Base: None (home :627). Mutant
    MS2: no parity line after home :682 (then `1 - "1"` raises at :683)."""
    _switch(monkeypatch, ON)
    observed = {"pick": _pick([K1])}
    expected = {"pick": "row-k1"}
    assert observed == expected, _why("R07", observed, expected)


def test_sav036_r08_home_savings_skip_a_boolean_index(monkeypatch):
    """R08 (RED). Switch on; C0 and a row whose winner_index is true: 5.0 and one (036:69, the text 'true'
    fails; the relay's U1). Base: 10.0 and two (`True in (0, 1)`). Mutant MP3: `isinstance(value, int)`
    in place of `type(value) is int`."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [C0, K2])
    expected = _want_home(5.0, 1)
    assert observed == expected, _why("R08", observed, expected)


def test_sav036_r09_monthly_stats_skip_a_boolean_index(monkeypatch):
    """R09 (RED). R08 through /profile/monthly-stats: 5.0 and one. Base: 10.0 and two. Mutant MP3."""
    _switch(monkeypatch, ON)
    observed = _monthly(monkeypatch, [C0, K2])
    expected = _want_month(5.0, 1)
    assert observed == expected, _why("R09", observed, expected)


def test_sav036_r10_the_smart_pick_never_picks_a_boolean_index(monkeypatch):
    """R10 (RED). Switch on; the true row alone and the false row alone: None for each. Base: each is
    picked (home :627 lets a bool through). Mutant MS3: the smart pick ignores `parity` at home :626."""
    _switch(monkeypatch, ON)
    observed = {"pick of true": _pick([K2]), "pick of false": _pick([K2B])}
    expected = {"pick of true": None, "pick of false": None}
    assert observed == expected, _why("R10", observed, expected)


def test_sav036_r11_home_savings_skip_the_string_1e1(monkeypatch):
    """R11 (RED). Switch on; C0 and a row whose winner amount is the STRING "1e1": 5.0 and one (036:80-83's
    regex refuses it). Base: 10.0 and two (`float("1e1")`). Mutant MP4: `_stored_bhd_amount` falls back
    to `float(value)` for strings."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [C0, K4X])
    expected = _want_home(5.0, 1)
    assert observed == expected, _why("R11", observed, expected)


def test_sav036_r12_monthly_stats_skip_the_string_1e1(monkeypatch):
    """R12 (RED). R11 through /profile/monthly-stats: 5.0 and one. Base: 10.0 and two. Mutant MP4."""
    _switch(monkeypatch, ON)
    observed = _monthly(monkeypatch, [C0, K4X])
    expected = _want_month(5.0, 1)
    assert observed == expected, _why("R12", observed, expected)


def test_sav036_r13_home_savings_skip_an_amount_with_a_final_newline(monkeypatch):
    """R13 (RED). Switch on; C0 and a row whose winner amount is "10" with a final newline: 5.0 and one
    (the relay's U7: f in PostgreSQL). Base: 10.0 and two. Mutant MP5: `re.match` with an anchored `$`
    pattern in place of fullmatch (Python's `$` matches before a final newline)."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [C0, K4W_NL])
    expected = _want_home(5.0, 1)
    assert observed == expected, _why("R13", observed, expected)


def test_sav036_r13b_home_savings_skip_a_space_padded_amount(monkeypatch):
    """R13b (RED). Switch on; C0 and a row whose winner amount is "10" with a leading space, then with a
    trailing space: 5.0 and one each time (the relay's U7 and Q6: skipped as the SQL skips it). Base:
    10.0 and two. Mutant MP10: `_stored_bhd_amount` strips the string before fullmatch."""
    _switch(monkeypatch, ON)
    observed = {"leading": _home(monkeypatch, [C0, K4W_LEAD]), "trailing": _home(monkeypatch, [C0, K4W_TRAIL])}
    expected = {"leading": _want_home(5.0, 1), "trailing": _want_home(5.0, 1)}
    assert observed == expected, _why("R13b", observed, expected)


def test_sav036_r14_home_savings_skip_a_boolean_amount(monkeypatch):
    """R14 (RED). Switch on; C0 and a row whose winner amount is true: 5.0 and one. Base: 19.0 and two
    (`float(True)` is 1.0). Mutant MP6: the bool test dropped in `_stored_bhd_amount`."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [C0, K5])
    expected = _want_home(5.0, 1)
    assert observed == expected, _why("R14", observed, expected)


def test_sav036_r15_monthly_stats_skip_a_boolean_amount(monkeypatch):
    """R15 (RED). R14 through /profile/monthly-stats: 5.0 and one. Base: 19.0 and two. Mutant MP6."""
    _switch(monkeypatch, ON)
    observed = _monthly(monkeypatch, [C0, K5])
    expected = _want_month(5.0, 1)
    assert observed == expected, _why("R15", observed, expected)


def test_sav036_r16_home_savings_round_a_half_cent_up(monkeypatch):
    """R16 (RED). Switch on; the row 10.125 against 10.0 alone: 0.13 and one (the relay's U4 and its K6
    user: 0.13). Base: 0.12 (a float round). Mutant MP7: `rounding=ROUND_HALF_UP` ->
    `rounding="ROUND_HALF_EVEN"` (0.12). The float sum MP7b does not kill this row: 10.125 and 10.0
    are exact binary values."""
    _switch(monkeypatch, ON)
    observed = _home(monkeypatch, [K6])
    expected = _want_home(0.13, 1)
    assert observed == expected, _why("R16", observed, expected)


def test_sav036_r16b_home_savings_round_the_seventh_class_up(monkeypatch):
    """R16b (RED; the relay's seventh class and its K6b user). Switch on; the row 1.005 against 1.0 alone:
    0.01 and one (the SQL's 0.01/1 of the relay's run of 11 Dec); the row 1.015 against 1.0 alone: 0.02
    and one (the relay's K6b user, SQL 0.02/1). Base: 0.0 and 0.01 (each float difference is just under
    its half cent). Mutant MP7: `rounding=ROUND_HALF_UP` -> `rounding="ROUND_HALF_EVEN"` (0.00 for
    1.005); mutant MP7b: `total += max(Decimal(0), loser - winner)` -> `total +=
    Decimal(str(max(0.0, float(loser) - float(winner))))` (0.00 and 0.01); mutant MP12: `Decimal(value)`
    of the float in place of `Decimal(str(value))` (0.00 and 0.01)."""
    _switch(monkeypatch, ON)
    observed = {"1.005": _home(monkeypatch, [K7]), "1.015": _home(monkeypatch, [K6B])}
    expected = {"1.005": _want_home(0.01, 1), "1.015": _want_home(0.02, 1)}
    assert observed == expected, _why("R16b", observed, expected)


def test_sav036_r17_monthly_stats_round_one_exact_total_up(monkeypatch):
    """R17 (RED). Switch on; two rows of 10.0625 against 10.0 through /profile/monthly-stats: 0.13 and two
    (one ROUND on the exact total; the relay's K6c user). Base: 0.12 and two. Mutant MP7
    (`rounding="ROUND_HALF_EVEN"`: 0.12); also a mutant that rounds each row before the sum (0.12).
    The float sum MP7b does not kill this row: 0.0625 is an exact binary value."""
    _switch(monkeypatch, ON)
    observed = _monthly(monkeypatch, [K6C_1, K6C_2])
    expected = _want_month(0.13, 2)
    assert observed == expected, _why("R17", observed, expected)


def test_sav036_r17b_monthly_stats_round_the_seventh_class_up(monkeypatch):
    """R17b (RED; the relay's seventh class). R16b through /profile/monthly-stats: 0.01 and one. Base: 0.0
    and one. Mutants MP7 (`rounding="ROUND_HALF_EVEN"`: 0.00), MP7b (the float sum: 0.00), MP12."""
    _switch(monkeypatch, ON)
    observed = _monthly(monkeypatch, [K7])
    expected = _want_month(0.01, 1)
    assert observed == expected, _why("R17b", observed, expected)


def test_sav036_r18_the_switch_reader(monkeypatch):
    """R18 (RED). `hr._savings_read_parity_enabled` exists, is read per call, is OFF when deleted and for
    "", "false", "0", "off", "garbage", and ON for each of "true", "1", "yes", "on". Base: no such name.
    Mutant MP8: default ON."""
    reader = getattr(hr, "_savings_read_parity_enabled", None)
    seen = {}
    for value in OFF_WORDS + ON_WORDS:
        _switch(monkeypatch, value)
        seen["unset" if value is None else value] = reader() if callable(reader) else None
    observed = {"callable": callable(reader), "readings": seen}
    want = {"unset" if value is None else value: False for value in OFF_WORDS}
    want.update({value: True for value in ON_WORDS})
    expected = {"callable": True, "readings": want}
    assert observed == expected, _why("R18", observed, expected)


def test_sav036_r19_the_amount_pattern_is_036s(monkeypatch):
    """R19 (RED). `hr._SAVINGS_AMOUNT_RE` exists and its pattern, wrapped as '^' + pattern + '$' in single
    quotes, occurs in the text of 036 and of 057 (the regex the readers mirror). Base: no such name.
    Mutant MP9: a pattern that differs from 036's (for example `\\d` for `[0-9]`)."""
    compiled = getattr(hr, "_SAVINGS_AMOUNT_RE", None)
    pattern = getattr(compiled, "pattern", None)
    wrapped = "'^%s$'" % pattern if isinstance(pattern, str) else None
    texts = {name: (MIG / name).read_text(encoding="utf-8") for name in (NAME036, NAME057)}
    observed = {"present": isinstance(pattern, str),
                "in 036": wrapped is not None and wrapped in texts[NAME036],
                "in 057": wrapped is not None and wrapped in texts[NAME057]}
    expected = {"present": True, "in 036": True, "in 057": True}
    assert observed == expected, _why("R19", observed, expected)


def test_sav036_r20_home_savings_skip_every_other_odd_amount_spelling(monkeypatch):
    """R20 (RED; the spec's K4x and K4nan rows of table 3.1 and the relay's K4s, K4nan and K4inf users).
    Switch on; C0 and one row whose winner amount is each of "1E1", "+10", "10.", ".5", "1_000", the
    full-width "10", "nan", "inf", "Infinity" (one call each): 5.0 and one every time. Base: 10.0/2,
    10.0/2, 10.0/2, 19.5/2, 5.0/2, 10.0/2, 5.0/2, 5.0/2, 5.0/2. Mutant MP11: `\\d` in place of `[0-9]`
    (the full-width digits pass, Decimal reads them as 10); mutant MP4 (a float() fallback)."""
    _switch(monkeypatch, ON)
    spellings = ("1E1", "+10", "10.", ".5", "1_000", FULL_WIDTH_TEN, "nan", "inf", "Infinity")
    seen = {}
    for number, value in enumerate(spellings):
        reading = _home(monkeypatch, [C0, _row("row-k4s-%d" % number, 1, 15, value)])
        seen["spelling %d" % number] = reading
    observed = {"readings": seen}
    expected = {"readings": {"spelling %d" % number: _want_home(5.0, 1) for number in range(len(spellings))}}
    assert observed == expected, _why("R20", observed, expected)


def test_sav036_r21_the_savings_readers_read_the_twins(monkeypatch):
    """R21 (RED; the twins of K1, K2 and K5). Switch on; C0 beside each of: index "0" (counted, winner 15
    against 10, adds 0): 5.0 and two; index false (skipped): 5.0 and one; amount false (skipped): 5.0 and
    one; on /home/savings and on /profile/monthly-stats alike. Base on each route: 5.0/1, 5.0/2, 20.0/2.
    Mutants MP2, MP3, MP6 (and a monthly reader wired to its own copy of the rules)."""
    _switch(monkeypatch, ON)
    observed = {"home": {"index 0 string": _home(monkeypatch, [C0, K1B]),
                         "index false": _home(monkeypatch, [C0, K2B]),
                         "amount false": _home(monkeypatch, [C0, K5B])},
                "profile": {"index 0 string": _monthly(monkeypatch, [C0, K1B]),
                            "index false": _monthly(monkeypatch, [C0, K2B]),
                            "amount false": _monthly(monkeypatch, [C0, K5B])}}
    expected = {"home": {"index 0 string": _want_home(5.0, 2), "index false": _want_home(5.0, 1),
                         "amount false": _want_home(5.0, 1)},
                "profile": {"index 0 string": _want_month(5.0, 2), "index false": _want_month(5.0, 1),
                            "amount false": _want_month(5.0, 1)}}
    assert observed == expected, _why("R21", observed, expected)


def test_sav036_r22_the_mixed_user(monkeypatch):
    """R22 (RED; the spec's MIX user, the relay's step 4: 5.00/1, no error). Switch on; C0 with the true
    index, the 1.0 index, the string "1e1", the padded " 10" and the true amount: /home/savings and
    /profile/monthly-stats each give 5.0 and one. Base: 500 on both (the 1.0 row). Mutants MP1, MP3, MP4,
    MP6, MP10."""
    _switch(monkeypatch, ON)
    rows = [C0, K2, K3, K4X, K4W_LEAD, K5]
    observed = {"home": _home(monkeypatch, rows), "profile": _monthly(monkeypatch, rows)}
    expected = {"home": _want_home(5.0, 1), "profile": _want_month(5.0, 1)}
    assert observed == expected, _why("R22", observed, expected)


# ------------------------------------------------------------------ CONTROL rows
CLASS_ROWS_OFF = (
    ("K1", K1, 5.0, 1, None), ("K1b", K1B, 5.0, 1, None), ("K2", K2, 10.0, 2, "row-k2"),
    ("K2b", K2B, 5.0, 2, "row-k2b"), ("K4w lead", K4W_LEAD, 10.0, 2, "row-k4w-lead"),
    ("K4w trail", K4W_TRAIL, 10.0, 2, "row-k4w-trail"), ("K4w newline", K4W_NL, 10.0, 2, "row-k4w-nl"),
    ("K4x", K4X, 10.0, 2, "row-k4x"), ("K5", K5, 19.0, 2, "row-k5"), ("K5b", K5B, 20.0, 2, "row-k5b"),
    ("K6", K6, 5.12, 2, "row-k6"), ("K7", K7, 5.0, 2, "row-k7"), ("K6b", K6B, 5.01, 2, "row-k6b"),
)


def test_sav036_c01_switch_off_reads_as_today(monkeypatch):
    """C01 (CONTROL). Switch deleted, then "false": C0 beside each class row through /home/savings and
    /profile/monthly-stats gives today's values (K1 5.0/1, K1b 5.0/1, K2 10.0/2, K2b 5.0/2, K4w 10.0/2,
    K4x 10.0/2, K5 19.0/2, K5b 20.0/2, K6 5.12/2, K7 5.0/2, K6b 5.01/2), and the smart pick over each class
    row alone gives today's pick. Mutant MO1: any class rule reached with the switch off."""
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        for name, row, savings, count, pick in CLASS_ROWS_OFF:
            observed["%s %s" % (label, name)] = {"home": _home(monkeypatch, [C0, row]),
                                                 "profile": _monthly(monkeypatch, [C0, row]), "pick": _pick([row])}
            expected["%s %s" % (label, name)] = {"home": _want_home(savings, count),
                                                 "profile": _want_month(savings, count), "pick": pick}
    assert observed == expected, _why("C01", observed, expected)


ORDINARY = [C0, _row("row-o1", 0, 8.5, 12.25), _row("row-o2", 1, "12.500", 10), _row("row-o3", 1, "-5", 2)]


def _ordinary(mp):
    return {"home": _home(mp, ORDINARY), "profile": _monthly(mp, ORDINARY),
            "picks": [_pick([row]) for row in ORDINARY]}


def test_sav036_c02_ordinary_rows_read_the_same_on_and_off(monkeypatch):
    """C02 (CONTROL). Ordinary rows (int index 0 and 1, int and float amounts, the string "12.500", the
    negative string "-5" that the pattern sees) give 11.25 and four on both routes with the switch on, as
    with it off, and the smart pick picks each alone. Mutant MO2: the regex refusing a negative (`-?`
    dropped) or a trailing-zero string."""
    _switch(monkeypatch, ON)
    on = _ordinary(monkeypatch)
    _switch(monkeypatch, UNSET)
    off = _ordinary(monkeypatch)
    want = {"home": _want_home(11.25, 4), "profile": _want_month(11.25, 4),
            "picks": ["row-c0", "row-o1", "row-o2", "row-o3"]}
    observed = {"on": on, "off": off}
    expected = {"on": want, "off": want}
    assert observed == expected, _why("C02", observed, expected)


def test_sav036_c03_the_aggregate_branch_is_one_rpc(monkeypatch):
    """C03 (CONTROL). Switch on and ENABLE_HOME_SAVINGS_AGGREGATE on: one RPC ("home_savings_aggregate",
    {"p_user_id": ...}) and no select; the payload is the RPC's. Mutant MO3: the parity branch placed
    before the aggregate branch (a select is run)."""
    _switch(monkeypatch, ON)
    _set(monkeypatch, AGGREGATE, ON)
    store = _Store({"comparisons": [C0, K1, K2]}, rpc_rows=[{"savings_bhd": 1.5, "decisions_count": 4}])
    home = _home(monkeypatch, [], store=store)
    observed = {"home": home, "rpcs": store.rpcs, "selects": store.selects}
    expected = {"home": {"status": 200, "payload": {"savings_bhd": 1.5, "decisions_count": 4, "threshold_met": True}},
                "rpcs": [["home_savings_aggregate", {"p_user_id": USER_ID}]], "selects": []}
    assert observed == expected, _why("C03", observed, expected)


STAMPED = [C0,
           _row("row-b1", 1, 15, 10, {"result_status": "unsupported_result"}),
           _row("row-f4", 1, 15, 10, {"pair_price_sizes": {"mode": "different_sizes", "sizes_ml": [100, 200]}}),
           _row("row-perml", 1, 15, 10, {"price_size_basis": {"mode": "per_ml", "sizes_ml": [200, 100]}})]


def _stamped(mp):
    return {"home": _home(mp, STAMPED), "profile": _monthly(mp, STAMPED),
            "picks": [_pick([row]) for row in STAMPED[1:]]}


def test_sav036_c04_the_stamp_skips_read_the_same_on_and_off(monkeypatch):
    """C04 (CONTROL). C0 with a B1-stamped row, an F4-stamped row and a per_ml-stamped row: 5.0 and two
    (B1 and F4 skipped, per_ml counted with 0 added) on both routes, switch on as off; the smart pick picks
    none of the three alone. Mutant MO4: `_extract_parity_amounts` without the B1 or F4 gate, or
    `_parity_savings` without the per_ml count-and-add-0."""
    _switch(monkeypatch, ON)
    on = _stamped(monkeypatch)
    _switch(monkeypatch, UNSET)
    off = _stamped(monkeypatch)
    want = {"home": _want_home(5.0, 2), "profile": _want_month(5.0, 2), "picks": [None, None, None]}
    observed = {"on": on, "off": off}
    expected = {"on": want, "off": want}
    assert observed == expected, _why("C04", observed, expected)


def _both(full):
    return [list(hr._extract_winner_loser_prices(full)), list(pfr._extract_winner_loser_prices(full))]


def test_sav036_c05_the_old_extractors_stay(monkeypatch):
    """C05 (CONTROL; spec A8). With the switch on and off, `_extract_winner_loser_prices` of home_routes
    and of profile_routes return today's floats: C0 (10.0, 15.0); index 0 (15.0, 10.0); a "12.500"
    loser (10.0, 12.5); the string index "1" and a true index read as today ((None, None) and (10.0,
    15.0)). Mutant MO5: the old extractor changed to the parity rule."""
    rows = [C0, _row("row-x0", 0, 15, 10), _row("row-x1", 1, "12.500", 10), K1, K2]
    seen = {}
    for word in (ON, UNSET):
        _switch(monkeypatch, word)
        seen["unset" if word is None else word] = [_both(copy.deepcopy(row["full_response"])) for row in rows]
    want = [[[10.0, 15.0]] * 2, [[15.0, 10.0]] * 2, [[10.0, 12.5]] * 2, [[None, None]] * 2, [[10.0, 15.0]] * 2]
    observed = {"readings": seen}
    expected = {"readings": {"true": want, "unset": want}}
    assert observed == expected, _why("C05", observed, expected)


def test_sav036_c06_the_payload_key_sets_stay(monkeypatch):
    """C06 (CONTROL). The key sets of /home/savings, /profile/monthly-stats and the smart pick, switch on
    and off, stay as at the base. Mutant MO6: a key added to a payload."""
    seen = {}
    for word in (ON, UNSET):
        _switch(monkeypatch, word)
        home = _home(monkeypatch, [C0])["payload"] or {}
        resp = _client(monkeypatch, _Store({"comparisons": [C0]})).get("/api/v1/profile/monthly-stats")
        month = resp.json() if resp.status_code == 200 else {}
        pick = hr._select_smart_pick([], copy.deepcopy([C0])) or {}
        seen["unset" if word is None else word] = {"home": sorted(home), "profile": sorted(month),
                                                   "smart pick": sorted(pick)}
    want = {"home": HOME_KEYS, "profile": MONTH_KEYS, "smart pick": PICK_KEYS}
    observed = {"key sets": seen}
    expected = {"key sets": {"true": want, "unset": want}}
    assert observed == expected, _why("C06", observed, expected)


def test_sav036_c07_the_smart_pick_amount_reading_stays(monkeypatch):
    """C07 (CONTROL; limit L2). Switch on: the smart pick still picks a row whose winner amount is the
    string "1e1", the padded " 10" or true (its amount check is a None test only). Mutant MS4: the amount
    rule applied in the smart pick."""
    _switch(monkeypatch, ON)
    observed = {"1e1": _pick([K4X]), "padded": _pick([K4W_LEAD]), "true": _pick([K5])}
    expected = {"1e1": "row-k4x", "padded": "row-k4w-lead", "true": "row-k5"}
    assert observed == expected, _why("C07", observed, expected)


def _code(sql):
    """`--` comments stripped, whitespace folded, lower case."""
    return " ".join("\n".join(re.sub(r"--.*$", "", ln) for ln in sql.splitlines()).split()).lower()


C08_FRAGMENTS = (
    ("index text test", "(c.full_response ->> 'winner_index') in ('0', '1')", 1),
    ("amount regex", "~ '^-?[0-9]+(\\.[0-9]+)?$'", 2),
    ("one round of the total", "round(coalesce(sum(", 1),
)


def test_sav036_c08_the_sql_rule_has_not_moved(monkeypatch):
    """C08 (CONTROL; the R21 pattern of the PCT-F2 file). Comments stripped, 036 and 057 each hold the
    index text test once, the amount regex exactly twice and one ROUND of the summed total: the SQL rule
    the readers mirror has not moved. Mutant MO7: a migration file edited (outside the area)."""
    seen = {}
    for name in (NAME036, NAME057):
        code = _code((MIG / name).read_text(encoding="utf-8"))
        seen[name] = {label: code.count(fragment) for label, fragment, _ in C08_FRAGMENTS}
    want = {label: count for label, _, count in C08_FRAGMENTS}
    observed = {"counts": seen}
    expected = {"counts": {NAME036: want, NAME057: want}}
    assert observed == expected, _why("C08", observed, expected)


def test_sav036_c09_a_json_number_1e1_is_counted_on_both_sides(monkeypatch):
    """C09 (CONTROL; the relay's U3 and its K4n user: the JSON NUMBER 1e1 reads back as 10 and is counted,
    5.00/1). C0 and a row whose winner amount is the decoded JSON number 1e1: 10.0 and two on both routes,
    switch on as off. Mutant MO8: a float amount refused (or read through its spelling)."""
    seen = {}
    for word in (ON, UNSET):
        _switch(monkeypatch, word)
        seen["unset" if word is None else word] = {"home": _home(monkeypatch, [C0, K4N]),
                                                   "profile": _monthly(monkeypatch, [C0, K4N])}
    want = {"home": _want_home(10.0, 2), "profile": _want_month(10.0, 2)}
    observed = {"readings": seen}
    expected = {"readings": {"true": want, "unset": want}}
    assert observed == expected, _why("C09", observed, expected)


def _recent(mp, rows):
    """/profile/recent-decisions for the invented user: the status, the comparison ids, the winner names."""
    resp = _client(mp, _Store({"comparisons": rows})).get("/api/v1/profile/recent-decisions")
    recent = (resp.json() if resp.status_code == 200 else {}).get("recent") or []
    return {"status": resp.status_code, "recent ids": [card.get("comparison_id") for card in recent],
            "winner names": [card.get("winner_name") for card in recent]}


def test_sav036_c10_recent_decisions_stay_as_today(monkeypatch):
    """C10 (CONTROL; rewritten by SAV-036b: its switch-on half is now the RED row S05). Switch deleted,
    then "false"; the rows K1 (index "1"), K2 (index true), K2b (index false) and C0 through
    /profile/recent-decisions: both answers are today's (`_extract_product_names` of profile_routes leaves
    the "1" row out with the switch off; true names product 1 and false names product 0). Mutant MO9: the
    036 rule applied with the switch off."""
    seen = {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        seen["unset" if word is None else word] = _recent(monkeypatch, [K1, K2, K2B, C0])
    want = {"status": 200, "recent ids": ["row-k2", "row-k2b", "row-c0"],
            "winner names": ["Beta Harbour", "Alpha Ember", "Beta Harbour"]}
    observed = {"readings": seen}
    expected = {"readings": {"unset": want, "false": want}}
    assert observed == expected, _why("C10", observed, expected)


BIG = _row("row-big", 1, 10 ** 30, 0)  # invented: the loser (product 0) at the int 10 ** 30, the winner at 0


def test_sav036_c11_a_very_large_exact_total_reads_without_a_raise(monkeypatch):
    """C11 (CONTROL; the adversary's PARITY-1). C0 beside a row whose loser amount is the int 10 ** 30 (an
    exact total of 31 digits, more than the 28 of the default decimal context): /home/savings and
    /profile/monthly-stats answer 200 with float(10 ** 30) and two decisions, switch on as off. Base: the
    float path ignores the switch; 5.0 + 1e30 is 1e30 as a float and round(.., 2) keeps it, so 200 with
    the same value. Build: the Decimal sum is exact in a local context of the largest precision and
    exponents, and its one half-up round (10 ** 30 + 5 to the cent) has float(10 ** 30) as its float.
    Mutant MP13: the local context's three settings removed (quantize raises InvalidOperation, both routes
    answer 500 with the switch on)."""
    seen = {}
    for word in (ON, UNSET):
        _switch(monkeypatch, word)
        seen["unset" if word is None else word] = {"home": _home(monkeypatch, [C0, BIG]),
                                                   "profile": _monthly(monkeypatch, [C0, BIG])}
    want = {"home": _want_home(float(10 ** 30), 2), "profile": _want_month(float(10 ** 30), 2)}
    observed = {"readings": seen}
    expected = {"readings": {"true": want, "unset": want}}
    assert observed == expected, _why("C11", observed, expected)


# ---------------------------------------------------------------- SAV-036b: recent-decisions and History
IMG0 = "https://alpha-ember.invalid/0.png"  # invented image of product 0 (a reserved .invalid host)
IMG1 = "https://beta-harbour.invalid/1.png"  # invented image of product 1
_SAME = object()  # _hrow: the alias at comparison.winner_index equals the top-level index
NONE2 = [None, None]


def _hrow(row_id, winner_index, *, absent=False, alias=_SAME, metadata=None, products=True):
    """An invented History row: the index at the top level AND at comparison.winner_index (both keys are
    written today); `alias` writes another value at comparison.winner_index only; `absent` writes no
    top-level key (and the alias only when `alias` is given); product 0 "Alpha Ember" with IMG0 and
    product 1 "Beta Harbour" with IMG1, or an empty product list."""
    meta = {"query": "Alpha Ember vs Beta Harbour"}
    if metadata:
        meta.update(metadata)
    full = {"products": ([{"brand": "Alpha", "name": "Ember", "image_url": IMG0},
                          {"brand": "Beta", "name": "Harbour", "image_url": IMG1}] if products else []),
            "metadata": meta}
    if not absent:
        full["winner_index"] = winner_index
    if alias is not _SAME:
        full["comparison"] = {"winner_index": alias}
    elif not absent:
        full["comparison"] = {"winner_index": winner_index}
    return {"id": row_id, "query": "Alpha Ember vs Beta Harbour", "product_names": ["Alpha Ember", "Beta Harbour"],
            "input_type": "text", "full_response": full, "created_at": CREATED}


def _history_answer(mp, rows):
    """GET /api/v1/comparisons/history for the invented user over the given rows: (status, payload)."""
    client = _client(mp, _Store({}))

    async def _rows(*args, **kwargs):
        return copy.deepcopy(rows)

    async def _count(*args, **kwargs):
        return len(rows)

    mp.setattr(hsr, "get_user_comparisons", _rows)
    mp.setattr(hsr, "get_user_comparison_count", _count)
    resp = client.get("/api/v1/comparisons/history")
    return resp.status_code, (resp.json() if resp.status_code == 200 else {})


def _history(mp, rows):
    """The History list: the status, each summary's index as [type name, value] (in Python True == 1 and
    1.0 == 1, so the type name is kept) and its [winner image, runner-up image]; a 500 reads as a value."""
    status, payload = _history_answer(mp, rows)
    summaries = payload.get("comparisons") or []
    return {"status": status,
            "index": [[type(s.get("winner_index")).__name__, s.get("winner_index")] for s in summaries],
            "images": [[s.get("winner_image_url"), s.get("runner_up_image_url")] for s in summaries]}


def _recent2(mp, rows):
    """As _recent, with each card's [winner image, runner-up image]."""
    resp = _client(mp, _Store({"comparisons": rows})).get("/api/v1/profile/recent-decisions")
    recent = (resp.json() if resp.status_code == 200 else {}).get("recent") or []
    return {"status": resp.status_code, "recent ids": [card.get("comparison_id") for card in recent],
            "winner names": [card.get("winner_name") for card in recent],
            "images": [[card.get("winner_image_url"), card.get("runner_up_image_url")] for card in recent]}


def _np_row(row_id, slot, value):
    """C0's shape (index 1) with products[slot] replaced by a truthy value that is not an object."""
    row = _row(row_id, 1, 15, 10)
    row["full_response"]["products"][slot] = value
    return row


NP1 = _np_row("row-np1", 1, "x")  # the winner (product 1) is the string "x"
NP0 = _np_row("row-np0", 0, 5)  # the loser (product 0) is the int 5

# The History index classes: [row id, stored index]; "habs" has no index key at all.
H_INT = [("h1", 1), ("h0", 0)]
H_STR = [("hs1", "1"), ("hs0", "0")]
H_ODD = [("ht", True), ("hf", False), ("h2", 2)]
H_FLOAT = [("hf1", 1.0), ("hfz", -0.0)]


def _hrows(pairs, absent=True):
    return [_hrow(i, v) for i, v in pairs] + ([_hrow("habs", None, absent=True)] if absent else [])


IMG_10 = [IMG1, IMG0]  # winner product 1
IMG_01 = [IMG0, IMG1]  # winner product 0


# ---------------------------------------------------------------- SAV-036b RED rows
def test_sav036b_s01_recent_decisions_skip_a_float_index_with_the_switch_off(monkeypatch):
    """S01 (RED; the unflagged guard). Switch deleted, then "false"; C0 beside a row whose winner_index is
    1.0, then 0.0, then -0.0: /profile/recent-decisions answers 200 with C0's card alone each time (the
    float row left out). Base: 500 for each (profile_routes.py:112 lets a float through, :115
    `products[1.0]` raises). Mutants MN1 (the float test dropped in `_recent_winner_index`), MN1b (the
    guard limited to 1.0)."""
    want = {"status": 200, "recent ids": ["row-c0"], "winner names": ["Beta Harbour"]}
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = {name: _recent(monkeypatch, [C0, row]) for name, row in (("1.0", K3), ("0.0", K3B),
                                                                                  ("-0.0", K3Z))}
        expected[label] = {name: want for name in ("1.0", "0.0", "-0.0")}
    assert observed == expected, _why("S01", observed, expected)


def test_sav036b_s02_the_recent_image_helper_skips_a_float_index(monkeypatch):
    """S02 (RED; the unflagged guard in the image helper). Switch deleted; `_extract_product_image_urls`
    of profile_routes, called with one argument on a body whose index is 1.0, 0.0 or -0.0, gives
    (None, None); a TypeError is caught into a value. Base: TypeError at profile_routes.py:161
    (`products[1.0]`; :158 lets a float through). Mutant MN2: the image helper reads the raw index."""
    _switch(monkeypatch, UNSET)
    observed = {}
    for name, value in (("1.0", 1.0), ("0.0", 0.0), ("-0.0", -0.0)):
        full = _hrow("x", value)["full_response"]
        try:
            observed[name] = list(pfr._extract_product_image_urls(full))
        except TypeError:
            observed[name] = {"raised": "TypeError"}
    expected = {"1.0": NONE2, "0.0": NONE2, "-0.0": NONE2}
    assert observed == expected, _why("S02", observed, expected)


def test_sav036b_s03_history_skips_the_images_of_a_float_index_with_the_switch_off(monkeypatch):
    """S03 (RED; the unflagged guard). Switch deleted, then "false"; the History list over an index 1 row,
    rows with 1.0, 0.0 and -0.0 and products, and a 1.0 row with no products: 200; the float stays on the
    wire as stored, its images are null. Base: 500 (history_routes.py:73 lets 1.0 through, :82
    `products[1.0]` raises); the last row alone is a 200 at the base with the same answer. Mutants MH1
    (the float test at the image helper dropped: 500), MH1b (the float written as null on the wire with
    the switch off)."""
    rows = [_hrow("h1", 1), _hrow("hf1", 1.0), _hrow("hf0", 0.0), _hrow("hfz", -0.0),
            _hrow("hfn", 1.0, products=False)]
    want = {"status": 200,
            "index": [["int", 1], ["float", 1.0], ["float", 0.0], ["float", -0.0], ["float", 1.0]],
            "images": [IMG_10] + [NONE2] * 4}
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = _history(monkeypatch, rows)
        expected[label] = want
    assert observed == expected, _why("S03", observed, expected)


def test_sav036b_s04_recent_decisions_skip_a_product_that_is_not_an_object(monkeypatch):
    """S04 (RED; unflagged, the relay's Q2). Switch deleted, "false", then on; C0, a row whose winner
    product is the string "x" and a row whose loser product is the int 5: 200 with C0's card alone. Base:
    500 (profile_routes.py:119 `"x".get`, :120 `(5).get`: AttributeError). Mutant MN4: the type test on
    the loser dropped."""
    want = {"status": 200, "recent ids": ["row-c0"], "winner names": ["Beta Harbour"]}
    observed, expected = {}, {}
    for word in (UNSET, "false", ON):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = _recent(monkeypatch, [C0, NP1, NP0])
        expected[label] = want
    assert observed == expected, _why("S04", observed, expected)


def test_sav036b_s05_recent_decisions_read_the_036_rule_with_the_switch_on(monkeypatch):
    """S05 (RED; C10's former switch-on half). Switch on; K1 ("1"), K1b ("0"), K2 (true), K2b (false), K3
    (1.0) and C0: cards for K1 (product 1), K1b (product 0) and C0; the bool and float rows left out.
    Base: 500 (K3: profile_routes.py:115). Mutants MN5 (the switch read but not passed to
    `_extract_product_names`: K2 and K2b cards instead of K1 and K1b), MN5b (a local rule that lets a
    bool through in place of `_stored_winner_index`)."""
    _switch(monkeypatch, ON)
    observed = _recent(monkeypatch, [K1, K1B, K2, K2B, K3, C0])
    expected = {"status": 200, "recent ids": ["row-k1", "row-k1b", "row-c0"],
                "winner names": ["Beta Harbour", "Alpha Ember", "Beta Harbour"]}
    assert observed == expected, _why("S05", observed, expected)


def test_sav036b_s06_recent_decision_images_read_the_036_rule_with_the_switch_on(monkeypatch):
    """S06 (RED). Switch on; a row whose index is the string "1" and one whose index is true: the "1" row's
    card with product 1's image as the winner's; no card for true. Base: the true row's card alone
    (profile_routes.py:112 leaves "1" out and lets true through). Mutant MN6: `parity` not passed to
    `_extract_product_image_urls` (the "1" card with no images)."""
    _switch(monkeypatch, ON)
    observed = _recent2(monkeypatch, [_hrow("hs1", "1"), _hrow("ht", True)])
    expected = {"status": 200, "recent ids": ["hs1"], "winner names": ["Beta Harbour"], "images": [IMG_10]}
    assert observed == expected, _why("S06", observed, expected)


def test_sav036b_s07_history_reads_the_036_rule_with_the_switch_on(monkeypatch):
    """S07 (RED; the relay's Q4). Switch on; History rows with the index 1, 0, "1", "0", true, false, 2,
    1.0, -0.0, null and none: the wire index is 1, 0, 1, 0, then null for the seven others, and the images
    follow it. Base: 500 (the 1.0 row: history_routes.py:82). Mutants MH7 (images from the raw index while
    the wire is normalised), MH7b (wire raw, images normalised), MH7c (the switch read dropped)."""
    _switch(monkeypatch, ON)
    observed = _history(monkeypatch, _hrows(H_INT + H_STR + H_ODD + H_FLOAT + [("hnull", None)]))
    expected = {"status": 200,
                "index": [["int", 1], ["int", 0], ["int", 1], ["int", 0]] + [["NoneType", None]] * 7,
                "images": [IMG_10, IMG_01, IMG_10, IMG_01] + [NONE2] * 7}
    assert observed == expected, _why("S07", observed, expected)


def test_sav036b_s11_history_reads_the_top_level_index_with_the_switch_on(monkeypatch):
    """S11 (RED; the relay's Q6 (b)). Switch on; a row with the top-level index 1 and the alias 0, and a
    row with no top-level index and the alias 1: the first reads 1 (images of product 1 as the winner),
    the second null with no images (no fall back to the alias). Base: the alias, 0 and 1
    (history_routes.py:40-42). Mutants MH11 (the 036 rule applied to the alias instead of the top
    level), MH11b (a fall back to the alias when the top level is absent)."""
    _switch(monkeypatch, ON)
    observed = _history(monkeypatch, [_hrow("ha", 1, alias=0), _hrow("hb", None, absent=True, alias=1)])
    expected = {"status": 200, "index": [["int", 1], ["NoneType", None]], "images": [IMG_10, NONE2]}
    assert observed == expected, _why("S11", observed, expected)


def test_sav036b_s13_the_one_rule_is_imported(monkeypatch):
    """S13 (RED; the relay's Q1). Both route modules hold home_routes' ONE rule `_stored_winner_index`, and
    history_routes its ONE switch reader `_savings_read_parity_enabled`, by identity (imported, not a
    copy); a missing name reads as None. Base: profile_routes and history_routes hold no
    `_stored_winner_index`, history_routes no `_savings_read_parity_enabled`. Mutant MO11: a local
    `def _stored_winner_index` in history_routes in place of its import."""
    observed = {"profile rule": getattr(pfr, "_stored_winner_index", None) is hr._stored_winner_index,
                "history rule": getattr(hsr, "_stored_winner_index", None) is hr._stored_winner_index,
                "history switch": (getattr(hsr, "_savings_read_parity_enabled", None)
                                   is hr._savings_read_parity_enabled)}
    expected = {"profile rule": True, "history rule": True, "history switch": True}
    assert observed == expected, _why("S13", observed, expected)


def test_sav036b_s14_history_reads_the_metadata_index_by_the_036_rule_with_the_switch_on(monkeypatch):
    """S14 (RED; the relay's Q4 with Q6 (b)). Switch on; a History row whose metadata winner_index is the
    string "1" (top level 0) and one whose metadata winner_index is true (top level 1): the wire reads 1
    with product 1's images as the winner's, then null with no images. Base: the metadata value raw, "1"
    and true, with images null then product 1's (history_routes.py:38-39, :73). Mutant MH14: the metadata
    value returned raw with the switch on."""
    _switch(monkeypatch, ON)
    observed = _history(monkeypatch, [_hrow("hm1", 0, metadata={"winner_index": "1"}),
                                      _hrow("hmt", 1, metadata={"winner_index": True})])
    expected = {"status": 200, "index": [["int", 1], ["NoneType", None]], "images": [IMG_10, NONE2]}
    assert observed == expected, _why("S14", observed, expected)


# ---------------------------------------------------------------- SAV-036b CONTROL rows
def test_sav036b_s08_history_with_the_switch_off_reads_as_today(monkeypatch):
    """S08 (CONTROL). Switch deleted, then "false"; History rows with the index 1, 0, "1", "0", true,
    false, 2, null and none: the wire carries each value as stored, images for 1, 0, true and false
    (history_routes.py:73, :82 at the base). Mutant MH8: the 036 rule applied with the switch off."""
    rows = _hrows(H_INT + H_STR + H_ODD + [("hnull", None)])
    want = {"status": 200,
            "index": [["int", 1], ["int", 0], ["str", "1"], ["str", "0"], ["bool", True], ["bool", False],
                      ["int", 2], ["NoneType", None], ["NoneType", None]],
            "images": [IMG_10, IMG_01, NONE2, NONE2, IMG_10, IMG_01, NONE2, NONE2, NONE2]}
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = _history(monkeypatch, rows)
        expected[label] = want
    assert observed == expected, _why("S08", observed, expected)


RECENT_KEYS = ["empty_state", "recent"]
RECENT_EMPTY_KEYS = ["cta_text_key", "empty_state", "recent"]
CARD_KEYS = sorted(["comparison_id", "winner_name", "runner_up_name", "winner_image_url", "runner_up_image_url",
                    "created_at"])
HISTORY_KEYS = sorted(["success", "comparisons", "total", "limit", "offset"])
SUMMARY_KEYS = sorted(["id", "query", "product_names", "input_type", "winner_index", "winner_image_url",
                       "runner_up_image_url", "created_at"])


def test_sav036b_s09_the_recent_and_history_key_sets_stay(monkeypatch):
    """S09 (CONTROL). Switch on and deleted: the recent-decisions payload keys (with a card and empty), its
    card keys, and the History payload and summary keys stay as at the base. Mutant MO10: a key added."""
    seen = {}
    for word in (ON, UNSET):
        _switch(monkeypatch, word)
        resp = _client(monkeypatch, _Store({"comparisons": [C0]})).get("/api/v1/profile/recent-decisions")
        recent = resp.json() if resp.status_code == 200 else {}
        empty = _client(monkeypatch, _Store({"comparisons": []})).get("/api/v1/profile/recent-decisions")
        status, history = _history_answer(monkeypatch, [_hrow("h1", 1)])
        seen["unset" if word is None else word] = {
            "recent": sorted(recent), "recent empty": sorted(empty.json() if empty.status_code == 200 else {}),
            "card": [sorted(card) for card in recent.get("recent") or []],
            "history": [status, sorted(history)], "summary": [sorted(s) for s in history.get("comparisons") or []]}
    want = {"recent": RECENT_KEYS, "recent empty": RECENT_EMPTY_KEYS, "card": [CARD_KEYS],
            "history": [200, HISTORY_KEYS], "summary": [SUMMARY_KEYS]}
    observed = {"key sets": seen}
    expected = {"key sets": {"true": want, "unset": want}}
    assert observed == expected, _why("S09", observed, expected)


def test_sav036b_s10_history_reads_the_metadata_index_first(monkeypatch):
    """S10 (CONTROL). Switch on and deleted; a History row whose metadata holds the key winner_index with
    null, beside a top-level index 0: null on the wire, no images (history_routes.py:38-39 at the base).
    Mutant MH9: the switch-on path skips the metadata key (reads the top-level 0)."""
    rows = [_hrow("hm", 0, metadata={"winner_index": None})]
    seen = {}
    for word in (ON, UNSET):
        _switch(monkeypatch, word)
        seen["unset" if word is None else word] = _history(monkeypatch, rows)
    want = {"status": 200, "index": [["NoneType", None]], "images": [NONE2]}
    observed = {"readings": seen}
    expected = {"readings": {"true": want, "unset": want}}
    assert observed == expected, _why("S10", observed, expected)


def test_sav036b_s12_history_reads_the_alias_with_the_switch_off(monkeypatch):
    """S12 (CONTROL; the relay's Q6 (b), switch off unchanged). Switch deleted, then "false"; S11's rows:
    the alias, 0 and 1, with their images (history_routes.py:40-42). Mutant MH12: the top-level key read
    with the switch off."""
    rows = [_hrow("ha", 1, alias=0), _hrow("hb", None, absent=True, alias=1)]
    want = {"status": 200, "index": [["int", 0], ["int", 1]], "images": [IMG_01, IMG_10]}
    observed, expected = {}, {}
    for word in (UNSET, "false"):
        _switch(monkeypatch, word)
        label = "unset" if word is None else word
        observed[label] = _history(monkeypatch, rows)
        expected[label] = want
    assert observed == expected, _why("S12", observed, expected)
