"""SV0-TIME: the stored-price read may take the time the comparison has left.

ENABLE_SV0_READ_TIME (default OFF, the house boolean idiom, read per call and only where
the bound of a read is set). Off: the bound is 1.5 seconds, as before the switch. On: the
bound is what the comparison has left beyond the 6.0 seconds kept for the work after the
step, never under 1.5 and never over 4.0; it is 4.0 when the caller has no deadline. The
calls, their order, the rules of what may be served, the places in flight and the log line
stay as they were.

RED rows fail at the base on an assertion; CONTROL rows pass at the base and after the
build. The bound is read where it is used: as the timeout the step hands to
asyncio.wait_for. The harness (the in-memory store, the fake service-role client, the
products) is the one of tests/test_sv0_match.py, the driven comparison the one of
tests/test_sv0_seam.py. No row opens a socket or reads a database. Rule P: invented
houses, names and hosts. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time

import pytest

from tests import test_sv0_seam as seam
from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    ASK_A,
    CLEARED_ENV,
    HOST_B,
    LINE,
    MONO,
    NOW,
    OTHER,
    SWITCH,
    FakeClient,
    _mod,
    _pd,
    _price_f,
    _prod,
    _snap,
    _store_f,
)

TIME_SWITCH = "ENABLE_SV0_READ_TIME"
ON = "true"
ON_VALUES = ("true", "1", "yes", "on", "  TRUE  ")
OFF_VALUES = (None, "", "0", "false", "off", "no", "maybe", " TRUE1 ")
TODAY = 1.5
BETA_ID = "fragrances|beta+testhouse|quiet-harbour|EDP"
BETA_NAME = "Testhouse Beta Quiet Harbour Eau de Parfum 100ml"
BETA_URL = "https://" + HOST_B + "/products/testhouse-beta-quiet-harbour-edp-100ml"
PRICE_A = _price_f()
PRICE_B = _price_f(amount=33.0, host=HOST_B, url=BETA_URL, title=BETA_NAME)
CALLS = 12  # two slots, five calls and one shop each
DELAY = 0.17  # so that the two slots need a little over two seconds
TICK = 0.1  # the coarse clock of a test machine
# (the seconds the comparison has left at the step, the bound with the switch on)
BOUNDS = (
    (None, 4.0),
    (30.0, 4.0),
    (10.25, 4.0),
    (10.0, 4.0),
    (9.75, 3.75),
    (8.75, 2.75),
    (7.75, 1.75),
    (7.5, 1.5),
    (6.0, 1.5),
    (1.5, 1.5),
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    for name in CLEARED_ENV + seam.SEAM_CLEARED_ENV + (TIME_SWITCH,):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(_mod(), "_INFLIGHT", {"n": 0})
    yield


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


class SlowClient(FakeClient):
    """The fake store; every call takes ``delay`` seconds and starts with ``before()``."""

    def __init__(self, store, *, delay=0.0, before=None):
        super().__init__(store)
        self.delay, self.before = delay, before

    def table(self, name):
        query = super().table(name)
        answer = query.execute

        def _execute():
            if self.before is not None:
                self.before()
            time.sleep(self.delay)
            return answer()

        query.execute = _execute
        return query


class Result:
    def __init__(self, pd, client, records, bounds, seconds, places, cut):
        self.pd, self.client, self.bounds = pd, client, bounds
        self.seconds, self.places, self.cut = seconds, places, cut
        mine = [r for r in records if r.getMessage().startswith("[SV0]")]
        self.lines = [r.getMessage() for r in mine if r.levelno == logging.INFO]
        self.warnings = [r.getMessage() for r in mine if r.levelno == logging.WARNING]

    @property
    def line(self):
        assert len(self.lines) == 1, "expected ONE [SV0] line, got %r" % (self.lines,)
        found = LINE.match(self.lines[0])
        assert found, self.lines[0]
        return found.groups()

    def words(self):
        return self.line[2:4]


def _two():
    """Both products of the pair stand in the store, each at one shop."""
    store = _store_f()
    store.item(
        "Testhouse Beta",
        BETA_NAME,
        pid=BETA_ID,
        url=BETA_URL,
        host=HOST_B,
        amount=33.0,
    )
    return store


def _switch(mp, value):
    if value is None:
        mp.delenv(TIME_SWITCH, raising=False)
    else:
        mp.setenv(TIME_SWITCH, value)


def _spy_bounds(mp):
    """The timeouts handed to asyncio.wait_for, with the type of what is waited for."""
    seen = []
    real = asyncio.wait_for

    async def _spy(awaitable, timeout):
        seen.append((type(awaitable), timeout))
        return await real(awaitable, timeout)

    mp.setattr(asyncio, "wait_for", _spy)
    return seen


def _step(
    mp,
    caplog,
    *,
    left,
    client=None,
    clock=None,
    pd=None,
    main="true",
    limit=None,
    after=None,
):
    """One run of the step, both slots without a price; ``left`` seconds to the deadline.
    ``limit``: the comparison's own limit round the step; ``after()`` runs once it is over.
    """
    mod = _mod()
    clock = clock or (lambda: MONO)
    client = client if client is not None else FakeClient(_two())
    if main is None:
        mp.delenv(SWITCH, raising=False)
    else:
        mp.setenv(SWITCH, main)
    deadline = None if left is None else clock() + left
    pd = pd if pd is not None else [_pd(ASK_A), _pd(OTHER)]
    caplog.set_level(logging.INFO)
    caplog.clear()

    async def _timed():
        started, cut = time.monotonic(), False
        step = mod.fill_missing_prices(
            pd,
            [_prod(ASK_A), _prod(OTHER)],
            query=ASK_A + " vs " + OTHER,
            explicit_pair=(ASK_A, OTHER),
            region="bahrain",
            category="fragrances",
            deadline=deadline,
        )
        try:
            await (step if limit is None else asyncio.wait_for(step, limit))
        except asyncio.TimeoutError:
            cut = True
        got = time.monotonic() - started, mod._INFLIGHT["n"], cut
        if after is not None:
            after()
        return got

    with mp.context() as own:
        own.setattr(mod, "SV0_EXTRA_HOUSES", ())
        own.setattr(mod, "_admin_client", lambda: client)
        own.setattr(mod, "_now", lambda: NOW)
        own.setattr(mod, "_monotonic", clock)
        bounds = _spy_bounds(own)
        got = asyncio.run(_timed())
    return Result(pd, client, list(caplog.records), [b for _t, b in bounds], *got)


def _held():
    """A store that answers only once ``release`` is set (or, so that a wrong step fails
    instead of hanging, 20 seconds after the first call)."""
    release = threading.Event()

    def _before():
        if not release.wait(20.0):
            release.set()

    return release, SlowClient(_two(), before=_before)


def _both_served(got):
    assert got.words() == ("served", "served"), got.lines
    assert [p["price"] for p in got.pd] == [PRICE_A, PRICE_B], got.pd


def _both_timed_out(got):
    assert got.words() == ("timeout", "timeout"), got.lines
    assert got.warnings == ["[SV0] read failed: TimeoutError"], got.warnings
    assert [p["price"] for p in got.pd] == [None, None], got.pd


# ---------------------------------------------------------------------------
# the bound
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", OFF_VALUES, ids=repr)
def test_t01_off_keeps_the_bound(monkeypatch, caplog, value):
    """T01 (CONTROL): off, in every spelling and with any time left: 1.5 seconds."""
    _switch(monkeypatch, value)
    for left, _on in BOUNDS:
        got = _step(monkeypatch, caplog, left=left)
        assert got.bounds == [TODAY], (left, got.bounds)
        _both_served(got)


@pytest.mark.parametrize("value", ON_VALUES, ids=repr)
def test_t02_every_on_spelling(monkeypatch, caplog, value):
    """T02 (RED): on, with much time left: the longest bound."""
    _switch(monkeypatch, value)
    got = _step(monkeypatch, caplog, left=30.0)
    assert got.bounds == [4.0], got.bounds
    _both_served(got)


@pytest.mark.parametrize("left, bound", BOUNDS)
def test_t03_the_bound_follows_the_time_left(monkeypatch, caplog, left, bound):
    """T03 (RED where the bound is over 1.5): the time left less 6.0, from 1.5 to 4.0."""
    _switch(monkeypatch, ON)
    got = _step(monkeypatch, caplog, left=left)
    assert got.bounds == [bound], (left, got.bounds)
    _both_served(got)


def test_t04_the_three_numbers():
    """T04 (RED): the module's own numbers."""
    mod = _mod()
    names = ("SV0_TIMEOUT_SECONDS", "SV0_LONG_TIMEOUT_SECONDS", "SV0_TAIL_SECONDS")
    assert [getattr(mod, name, None) for name in names] == [1.5, 4.0, 6.0]
    assert mod.SV0_MIN_RESIDUAL_SECONDS == 1.5 and mod.SV0_MAX_INFLIGHT == 2


# ---------------------------------------------------------------------------
# a slow store, on the wall clock
# ---------------------------------------------------------------------------


def test_t05_off_a_slow_store_loses_both_prices(monkeypatch, caplog):
    """T05 (CONTROL): two slots that need over two seconds; off, both are lost at 1.5."""
    client = SlowClient(_two(), delay=DELAY)
    got = _step(monkeypatch, caplog, left=20.0, client=client, clock=time.monotonic)
    _both_timed_out(got)
    assert got.bounds == [TODAY] and got.seconds > TODAY - TICK, got.seconds


def test_t06_on_the_same_store_serves_both_prices(monkeypatch, caplog):
    """T06 (RED): the same store with the switch on: both prices, one line, the real time."""
    _switch(monkeypatch, ON)
    client = SlowClient(_two(), delay=DELAY)
    got = _step(monkeypatch, caplog, left=20.0, client=client, clock=time.monotonic)
    _both_served(got)
    assert got.warnings == [] and len(client.queries) == CALLS, got.warnings
    slots, served, _r0, _r1, ms = got.line
    assert (slots, served) == ("2", "2")
    assert CALLS * DELAY - TICK < int(ms) / 1000 < got.seconds + TICK, ms


def test_t07_on_a_late_comparison_keeps_the_bound(monkeypatch, caplog):
    """T07 (CONTROL): on, with six seconds left the read stops at 1.5 as before."""
    _switch(monkeypatch, ON)
    client = SlowClient(_two(), delay=DELAY)
    got = _step(monkeypatch, caplog, left=6.0, client=client, clock=time.monotonic)
    _both_timed_out(got)
    assert got.bounds == [TODAY] and got.seconds > TODAY - TICK, got.seconds


def test_t08_on_the_longer_bound_ends_too(monkeypatch, caplog):
    """T08 (RED): a store that never answers in time: the step returns at the longer bound,
    the read keeps its place until it ENDS, and then gives it back."""
    _switch(monkeypatch, ON)
    release, client = _held()
    got = _step(monkeypatch, caplog, left=8.25, client=client, after=release.set)
    _both_timed_out(got)
    assert got.bounds == [2.25] and got.seconds > 2.25 - TICK, got.seconds
    assert got.places == 1, "the read still runs, so its place is taken"
    assert _mod()._INFLIGHT["n"] == 0, "the read has ended, so its place is free"


@pytest.mark.parametrize("value, bound", ((None, TODAY), (ON, 4.0)), ids=repr)
def test_t14_the_comparisons_own_limit_ends_the_wait(monkeypatch, caplog, value, bound):
    """T14 (RED with the switch on): the comparison's own limit falls inside the wait: the
    step is cut there and writes nothing; the read keeps its place until it ENDS."""
    _switch(monkeypatch, value)
    release, client = _held()
    got = _step(
        monkeypatch, caplog, left=20.0, client=client, limit=0.3, after=release.set
    )
    assert got.cut is True and got.bounds == [0.3, bound], got.bounds
    assert got.lines == [] and got.warnings == [], (got.lines, got.warnings)
    assert [p["price"] for p in got.pd] == [None, None], got.pd
    assert got.places == 1, "the read still runs, so its place is taken"
    assert _mod()._INFLIGHT["n"] == 0, "the read has ended, so its place is free"


@pytest.mark.parametrize("empty", (0, 1))
def test_t15_one_slot_without_a_price(monkeypatch, caplog, empty):
    """T15 (RED): one slot shows a live price, the other has none: the read for that one
    slot gets the longer bound too, and the shown price stays."""
    _switch(monkeypatch, ON)
    pd = [_pd(ASK_A, price=dict(seam.LIVE0)), _pd(OTHER, price=dict(seam.LIVE1))]
    pd[empty]["price"] = None
    got = _step(monkeypatch, caplog, left=20.0, pd=pd)
    assert got.bounds == [4.0], got.bounds
    assert got.words() == (("served", "-"), ("-", "served"))[empty], got.lines
    want = [dict(seam.LIVE0), dict(seam.LIVE1)]
    want[empty] = (PRICE_A, PRICE_B)[empty]
    assert [p["price"] for p in got.pd] == want, got.pd


# ---------------------------------------------------------------------------
# what stays as it was
# ---------------------------------------------------------------------------


def test_t09_the_calls_and_the_result_are_equal(monkeypatch, caplog):
    """T09 (CONTROL): on against off: the same calls in the same order, the same prices."""
    runs = []
    for value in (None, ON):
        _switch(monkeypatch, value)
        got = _step(monkeypatch, caplog, left=20.0)
        _both_served(got)
        assert len(got.client.queries) == CALLS and got.client.rpcs == []
        runs.append((_snap(got.client.queries), _snap(got.pd), got.lines))
    assert runs[0] == runs[1]


@pytest.mark.parametrize("value", (None, ON), ids=repr)
def test_t10_too_late_or_busy_reads_nothing(monkeypatch, caplog, value):
    """T10 (CONTROL): under 1.5 seconds left, or two reads in flight: no call at all."""
    _switch(monkeypatch, value)
    got = _step(monkeypatch, caplog, left=1.25)
    assert got.words() == ("no_time", "no_time"), got.lines
    assert got.client.tables == [] and got.bounds == []
    monkeypatch.setattr(_mod(), "_INFLIGHT", {"n": 2})
    got = _step(monkeypatch, caplog, left=20.0)
    assert got.words() == ("busy", "busy"), got.lines
    assert got.client.tables == [] and got.bounds == [] and got.places == 2


def test_t11_read_only_where_a_bound_is_set(monkeypatch, caplog):
    """T11 (RED in its last part): the switch is not read with the main switch off, with
    both prices shown, too late or busy; with a read it is read once."""
    _switch(monkeypatch, ON)
    seen = []
    real = os.getenv

    def _spy(name, *args, **kwargs):
        seen.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(os, "getenv", _spy)
    shown = [_pd(ASK_A, price=dict(seam.LIVE0)), _pd(OTHER, price=dict(seam.LIVE1))]
    got = _step(monkeypatch, caplog, left=20.0, main=None)
    assert got.lines == [] and got.client.tables == []
    got = _step(monkeypatch, caplog, left=20.0, pd=shown)
    assert got.lines == [] and got.client.tables == []
    _step(monkeypatch, caplog, left=1.25)
    with monkeypatch.context() as own:
        own.setattr(_mod(), "_INFLIGHT", {"n": 2})
        _step(monkeypatch, caplog, left=20.0)
    assert SWITCH in seen and TIME_SWITCH not in seen, "no read, so no bound"
    _both_served(_step(monkeypatch, caplog, left=20.0))
    assert seen.count(TIME_SWITCH) == 1, seen.count(TIME_SWITCH)


@pytest.mark.parametrize("left, reads", ((20.0, 3), (None, 2)))
def test_t12_off_reads_no_clock_for_the_bound(monkeypatch, caplog, left, reads):
    """T12 (CONTROL): off, the clock is read as before: at the start, against the
    deadline, for the line."""
    ticks = []

    def _clock():
        ticks.append(1)
        return MONO

    deadline_read = 0 if left is None else 1  # the helper's own read of the clock
    got = _step(monkeypatch, caplog, left=left, clock=_clock)
    _both_served(got)
    assert len(ticks) - deadline_read == reads, len(ticks)


# ---------------------------------------------------------------------------
# the comparison
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value, bound", ((None, TODAY), (ON, 2.75)), ids=repr)
def test_t13_the_plain_comparison_hands_over_its_time(
    monkeypatch, caplog, value, bound
):
    """T13 (RED with the switch on): a driven plain comparison without prices, 8.75 seconds
    before its own deadline: that deadline reaches the step and sets the bound."""
    _switch(monkeypatch, value)
    state = {"prices": [None, None]}
    seam._seam_on(monkeypatch, _mod(), state, residual=8.75)
    seen = _spy_bounds(monkeypatch)
    body = seam._compare(monkeypatch, "rest", state=state)
    assert body.get("success") is True, str(body)[:300]
    (entry,) = state["spy"]
    assert entry["kw"]["deadline"] == state["svc"]._compare_deadline
    assert [b for kind, b in seen if kind is asyncio.Future] == [bound], seen
    prices = [p["price"] for p in entry["after"]]
    assert prices == [seam.SEAM_PRICE0, seam.BETA_PRICE], prices
