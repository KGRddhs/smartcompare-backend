"""SV0-EARLY: the stored price's read starts beside the live search (rows E01 to E46).

ENABLE_SV0_EARLY_READ (default OFF, the house boolean idiom, read once per compare and only with
the main switch on): ``begin_early_read`` starts one worker read per typed product before the
product fetches; the step after the live search takes an answer to the same question and reads
as before in every other case. Off, nothing starts and the step gets its old keywords.

PART 1, the second run. Every rule of the seven SV0 files runs again with an early read that has
ended before the step. The early read has a recording client of its own over the row's own store
(same rows, faults and overrides), so each row proves two things beside its own words: the early
read ran, and the step read nothing. A row that looks at the queries sees the early read's too.
``EXCEPTIONS`` names each rule that cannot hold, with its cause; ``ASKED_ANYWAY`` names each rule
that holds but for one word, "the store was not asked" (E02 runs both lists and each rule must
fail: they hide nothing); ``NO_START`` names each rule in which no early read starts, and why.

PART 2, the rows of the new path: E10 to E32 drive the module by hand (start, the time between,
the step), E40 to E46 the comparison service's two entries through the harness of
tests/test_sv0_seam.py.

Rule P: invented houses, names and hosts. No socket, no database. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import importlib
import inspect
import json
import logging
import os
import re
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from tests.test_sv0_match import (  # the SV0 harness (invented rows only)
    ASK_A,
    HOST_A,
    HOST_B,
    LINE,
    MONO,
    NOW,
    OTHER,
    QH_BETA,
    QH_BETA_ID,
    QH_BETA_URL,
    SWITCH,
    FakeClient,
    _iso,
    _mod,
    _pd,
    _price_f,
    _prod,
    _shown_converted,
    _shown_partner,
    _snap,
    _store_f,
    _vision,
)

EARLY_SWITCH = "ENABLE_SV0_EARLY_READ"
SIZE_SWITCH = "ENABLE_SV0_SIZE_PEND"
STASH_SWITCH = "ENABLE_SV0_SIZE_PEND_STOCK"
STASH = "_size_pend_hidden"
ON_VALUES = ("true", "1", "yes", "on", "  TRUE  ")
OFF_VALUES = (None, "", "false", "0", "off", "no", "maybe")
STEP_KEYS = {"query", "explicit_pair", "region", "category", "deadline"}
COUNT = re.compile(
    r"^\[SV0E\] started=(\d+) used=(\d+) unused=(\d+) late=(\d+) other=(\d+)"
    r" full=(\d+) fault=(\d+)$"
)
FILES = {
    "match": "tests.test_sv0_match",
    "mkt": "tests.test_sv0_mkt_market_bound",
    "offer": "tests.test_sv0_offer",
    "read": "tests.test_sv0_read",
    "size": "tests.test_sv0b_size_pend",
    "stock": "tests.test_sv0c_size_pend_stock",
    "seam": "tests.test_sv0_seam",
}


def _rules():
    """Every rule of the seven files, by "<file>.<row>"."""
    out = {}
    for short, name in FILES.items():
        for attr, fn in vars(importlib.import_module(name)).items():
            if (
                re.match(r"(rule|control)_", attr)
                and getattr(fn, "__module__", "") == name
            ):
                out["%s.%s" % (short, attr.split("_", 1)[1])] = fn
    return out


RULES = _rules()
#: the rules that do not hold with an early answer, or where the step still reads: the cause
EXCEPTIONS = {
    "read.r27": "the store's fault hits the early read too: the step then reads itself",
    "read.r28": "the row's slow stand-in holds the early read as well, and this run waits for it",
    "read.r30": "a finished answer counts while both places of the step are taken",
    "read.r31a": "a finished answer counts with under 1.5 seconds left",
    "seam.r31d": "the same, through the stream with a deadline",
    "seam.c02": "the store is asked beside the search, although both live prices show then",
}
#: the rules that hold but for one word, "the store was not asked": with the early read it is asked
#: beside the search, also for a product whose live price shows then or whom the step refuses. E01
#: shows them only the queries of the answers that the step used; E02 shows them all
ASKED_ANYWAY = (
    "match.r55",
    "match.r61",
    "match.r63",
    "match.r65",
    "match.r99",
    "read.r32",
    "size.b03",
    "size.b06",
    "size.p01",
    "size.p02",
    "size.p03",
    "size.p04",
    "size.p05",
    "size.p07",
    "stock.c01b",
    "stock.p07",
    "seam.r58",
)
_NO_QUESTION = "the text asks for no one product (size, concentration, name or half)"
_OFF = "the main switch is off"
_NO_STEP = "the row calls another function and never the step"
#: the rules in which no early read starts: the cause
NO_START = {
    "match.r10": _NO_QUESTION,
    "match.r11": _NO_QUESTION,
    "match.r44": _NO_QUESTION,
    "match.r78": _NO_QUESTION,
    "match.r90": _NO_QUESTION,
    "size.p08": "a camera product, and another region",
    "read.c01m": _OFF,
    "seam.c01": _OFF,
    "size.p06": _OFF,
    "stock.p05b": _OFF,
    "stock.p06": _OFF,
    "size.b02": _NO_STEP,
    "stock.c02": _NO_STEP,
    "stock.c04": _NO_STEP,
    "stock.c04b": _NO_STEP,
    "stock.c05": _NO_STEP,
    "stock.c06": _NO_STEP,
    "stock.c07": _NO_STEP,
    "stock.p01": _NO_STEP,
    "stock.p05": _NO_STEP,
    "stock.p08": _NO_STEP,
    "stock.p09": _NO_STEP,
}
#: these rows give the product data a full name by hand that the service never builds for their
#: product: here they carry the service's own (E28), else the step would ask another question
BUILT_NAME = ("match.r06", "match.r43", "match.r59")


def _early_mod():
    mod = _mod()
    assert hasattr(
        mod, "begin_early_read"
    ), "the early read is not implemented (SV0-EARLY)"
    return mod


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    names = {EARLY_SWITCH, SIZE_SWITCH, STASH_SWITCH, "ENABLE_SV0_MARKET_BOUND"}
    for name in FILES.values():
        module = importlib.import_module(name)
        for const in ("CLEARED_ENV", "SEAM_CLEARED_ENV", "PRIVATE_ENV"):
            names.update(getattr(module, const, ()))
    for name in sorted(names):
        monkeypatch.delenv(name, raising=False)
    yield


# ---------------------------------------------------------------------------
# PART 1: the second run of the seven files
# ---------------------------------------------------------------------------


class Log:
    """The store reads of one row: ``early`` and ``step``, each the slots of one call."""

    def __init__(self):
        self.early, self.step, self.clients = [], [], {}
        self.begun = self.entered = 0


def _watch(mp, mod, built_name=False, used_only=False):
    """Record every store read; give the early one a client of its own over the row's store; start
    an early read where a row calls the entry by hand (the service starts its own). The row's own
    client then shows the early queries too, all of them or (``used_only``) of the used answers.
    """
    log = Log()
    real_read, real_begin, real_entry = (
        mod._read_store,
        mod.begin_early_read,
        mod.fill_missing_prices,
    )

    def _client():
        row = mod._admin_client()
        if hasattr(row, "store"):
            row = type(row)(
                row.store, raising=row.raising, data_override=row.data_override
            )
        row.is_early = True
        return row

    def _read(client, plan):
        slots = tuple(s["i"] for s in plan["slots"])
        if getattr(client, "is_early", False):
            log.early.append(slots)
            log.clients[slots[0]] = client
        else:
            log.step.append(slots)
        return real_read(client, plan)

    def _begin(*args, **kw):
        log.begun += 1
        return real_begin(*args, **kw)

    async def _entry(product_data, products, **kw):
        if log.begun == log.entered:
            handle = mod.begin_early_read(
                products, **{k: kw[k] for k in sorted(STEP_KEYS - {"deadline"})}
            )
            if handle is not None:
                kw["early"] = handle
            for i, job in (handle or {"jobs": {}})["jobs"].items():
                if built_name:
                    product_data[i]["full_name"] = job["slot"]["full_name"]
        log.entered = log.begun
        await _all_done(kw.get("early"))
        await real_entry(product_data, products, **kw)
        jobs = (kw.get("early") or {}).get("jobs") or {}
        for i, client in sorted(log.clients.items()):
            shown = not used_only or jobs[i]["state"] == "used"
            if shown and hasattr(client, "queries"):
                row = mod._admin_client()
                row.queries += client.queries
                row.tables += client.tables
        log.clients.clear()

    mp.setattr(mod, "_early_client", _client)
    mp.setattr(mod, "_read_store", _read)
    mp.setattr(mod, "begin_early_read", _begin)
    mp.setattr(mod, "fill_missing_prices", _entry)
    return log


def _second_run(mp, caplog, row, used_only=False):
    mod = _early_mod()
    log = _watch(mp, mod, row in BUILT_NAME, used_only)
    mp.setenv(EARLY_SWITCH, "true")
    given = {"mp": mp, "caplog": caplog, "mod": mod, "value": None}
    RULES[row](*[given[name] for name in inspect.signature(RULES[row]).parameters])
    assert log.step == [], "the step read the store itself: %r" % (log.step,)
    return log


@pytest.mark.parametrize("row", [row for row in RULES if row not in EXCEPTIONS])
def test_e01_the_second_run(monkeypatch, caplog, row):
    """E01: the rule holds word for word with the early read's answer; the early read ran (or the
    row is in NO_START and none did); the step made no store call."""
    log = _second_run(monkeypatch, caplog, row, used_only=row in ASKED_ANYWAY)
    assert bool(log.early) is (row not in NO_START), (row, log.early)


@pytest.mark.parametrize("row", sorted([*EXCEPTIONS, *ASKED_ANYWAY]))
def test_e02_each_exception_is_real(monkeypatch, caplog, row):
    """E02: a rule named as an exception does fail in the second run, and a rule of the other list
    fails when it sees every query."""
    with pytest.raises(AssertionError):
        _second_run(monkeypatch, caplog, row)


def test_e03_the_lists_are_whole():
    """E03: all 164 rules of the seven files are in the run; the lists name real rules, once."""
    assert len(RULES) == 164, len(RULES)
    assert (len(EXCEPTIONS), len(ASKED_ANYWAY), len(NO_START)) == (6, 17, 22)
    named = [*EXCEPTIONS, *ASKED_ANYWAY, *NO_START, *BUILT_NAME]
    assert set(named) <= set(RULES) and len(set(named)) == len(named)
    assert all(EXCEPTIONS.values()) and all(NO_START.values())


# ---------------------------------------------------------------------------
# PART 2: the module by hand
# ---------------------------------------------------------------------------

PRICE0 = _price_f()
PRICE1 = _price_f(amount=31.0, host=HOST_B, url=QH_BETA_URL, title=QH_BETA)


def _pair_store():
    store = _store_f()
    store.item(
        "Testhouse Beta",
        QH_BETA,
        pid=QH_BETA_ID,
        url=QH_BETA_URL,
        host=HOST_B,
        amount=31.0,
    )
    return store


async def _all_done(handle):
    """The time between the start and the step: every early read ends."""
    if handle and handle["jobs"]:
        _ended, running = await asyncio.wait(
            [job["future"] for job in handle["jobs"].values()], timeout=10.0
        )
        assert not running, "an early read never ended"


def _only(i):
    """The time between: the early read of slot ``i`` ends, the other goes on."""

    async def _between(handle):
        await asyncio.wait([handle["jobs"][i]["future"]], timeout=10.0)

    return _between


async def _at_once(handle):
    """The time between: none (a held read is still running at the step)."""
    await asyncio.sleep(0.02)


class Out:
    def __init__(self):
        self.early, self.step, self.lines, self.warnings, self.counts = (
            [],
            [],
            [],
            [],
            [],
        )
        self.pd = self.handle = self.elapsed = None

    @property
    def reasons(self):
        assert len(self.lines) == 1, self.lines
        return LINE.match(self.lines[0]).group(3), LINE.match(self.lines[0]).group(4)

    @property
    def count(self):
        """The one line's numbers: started used unused late other full fault."""
        assert len(self.counts) == 1, self.counts
        return " ".join(COUNT.match(self.counts[0]).groups())


def _flow(
    mp,
    caplog,
    mod,
    *,
    pd=None,
    products=None,
    pair=(ASK_A, QH_BETA),
    query=None,
    store=None,
    early_store=None,
    hold=None,
    between=_all_done,
    change=None,
    deadline=None,
    clock=None,
    early="true",
    step_client=None,
    region="bahrain",
    category="fragrances",
    begin=None,
):
    """One comparison by hand: the start, ``between``, ``change`` (what the live search does), the
    step. ``hold`` maps a slot to what its early read does first (wait on an event, raise).
    """
    mp.setenv(SWITCH, "true")
    if early is None:
        mp.delenv(EARLY_SWITCH, raising=False)
    else:
        mp.setenv(EARLY_SWITCH, early)
    hold, out = dict(hold or {}), Out()
    store = store if store is not None else _pair_store()
    early_store = early_store if early_store is not None else store
    clock = clock if clock is not None else {"t": MONO}
    out.pd = pd if pd is not None else [_pd(ASK_A), _pd(QH_BETA)]
    products = products if products is not None else [_prod(ASK_A), _prod(QH_BETA)]
    query = query if query is not None else "%s vs %s" % pair
    mark, real_read = object(), mod._read_store

    def _read(client, plan):
        slots = tuple(s["i"] for s in plan["slots"])
        if client is not mark:
            out.step.append(slots)
            return real_read(client, plan)
        out.early.append(slots)
        if slots[0] in hold:
            hold[slots[0]]()
        return real_read(FakeClient(early_store), plan)

    with mp.context() as m:
        m.setattr(mod, "SV0_EXTRA_HOUSES", ())
        m.setattr(mod, "_early_client", lambda: mark)
        m.setattr(mod, "_read_store", _read)
        m.setattr(mod, "_admin_client", step_client or (lambda: FakeClient(store)))
        m.setattr(mod, "_now", lambda: NOW + timedelta(seconds=clock["t"] - MONO))
        m.setattr(mod, "_monotonic", lambda: clock["t"])
        caplog.set_level(logging.INFO)
        caplog.clear()

        async def _go():
            try:
                given = {"query": query, "explicit_pair": pair, "region": region}
                given["category"] = category
                if begin:
                    out.handle = await begin(products, **given)
                else:
                    out.handle = mod.begin_early_read(products, **given)
                await between(out.handle)
                if change:
                    change(out.pd, products, clock)
                kw = {} if out.handle is None else {"early": out.handle}
                started = time.monotonic()
                await mod.fill_missing_prices(
                    out.pd,
                    products,
                    query=query,
                    explicit_pair=pair,
                    region=region,
                    category=category,
                    deadline=deadline,
                    **kw,
                )
                out.elapsed = time.monotonic() - started
            finally:
                for held in hold.values():
                    getattr(held, "let_go", lambda: None)()

        asyncio.run(_go())
    for record in caplog.records:
        text = record.getMessage()
        if text.startswith("[SV0E] started="):
            out.counts.append(text)
        elif text.startswith("[SV0]") and record.levelno == logging.INFO:
            out.lines.append(text)
        elif text.startswith("[SV0"):
            out.warnings.append(text)
    return out


class Held:
    """What a held early read does first: it waits until it is let go, ten seconds at most. The
    flow lets go at its end."""

    def __init__(self):
        self.event = threading.Event()
        self.let_go = self.event.set

    def __call__(self, limit=10.0):
        self.event.wait(limit)


def _boom_read():
    raise RuntimeError("sv0 probe")


def _shows(out, i, price):
    assert out.pd[i]["price"] == price, (i, out.pd[i]["price"], out.lines, out.warnings)
    assert (out.pd[i]["best_price"], out.pd[i]["retailer"]) == (
        price["amount"],
        price["retailer"],
    )


def _same_as_today(mp, caplog, mod, **kw):
    """The early way gives what today's way gives: the same product data and the same line."""
    make = kw.pop("pd")
    out = _flow(mp, caplog, mod, pd=make(), **kw)
    today = _flow(mp, caplog, mod, pd=make(), early=None, **kw)
    assert today.early == [] and today.handle is None and today.counts == []
    assert _snap(out.pd) == _snap(today.pd), (out.pd, today.pd)
    assert out.lines == today.lines, (out.lines, today.lines)
    return out, today


def rule_e10(mp, caplog, mod):
    out, today = _same_as_today(mp, caplog, mod, pd=lambda: [_pd(ASK_A), _pd(QH_BETA)])
    _shows(out, 0, PRICE0)
    _shows(out, 1, PRICE1)
    assert out.reasons == ("served", "served") and out.warnings == []
    assert sorted(out.early) == [(0,), (1,)], "one store read per product"
    assert out.step == [] and today.step == [(0, 1)]
    assert out.count == "2 2 0 0 0 0 0"


def rule_e11(mp, caplog, mod):
    mp.setattr(mod, "SV0_TIMEOUT_SECONDS", 0.2)
    out = _flow(mp, caplog, mod, hold={1: Held()}, between=_only(0))
    _shows(out, 0, PRICE0)
    assert out.pd[1]["price"] is None and out.reasons == ("served", "timeout")
    assert out.warnings == ["[SV0] read failed: TimeoutError"]
    assert out.step == [] and out.count == "2 1 0 1 0 0 0"
    assert 0.15 < out.elapsed < 0.2 + 0.4, out.elapsed


def rule_e12(mp, caplog, mod):
    out = _flow(mp, caplog, mod, hold={1: _boom_read})
    _shows(out, 0, PRICE0)
    _shows(out, 1, PRICE1)
    assert out.step == [(1,)], "today's read, for the faulty one alone"
    assert (
        out.warnings == ["[SV0E] read failed: RuntimeError"]
        and out.count == "2 1 0 0 0 0 1"
    )


class _Panic(BaseException):
    """What a library in another language may raise in a worker."""


def rule_e12b(mp, caplog, mod):
    # a fault that is no Exception stays in the worker as well: today's read, or nothing at all
    for shown in (False, True):
        fault = _raise(_Panic)
        kw = {"products": [_prod(ASK_A), _prod(OTHER)], "pair": (ASK_A, OTHER)}
        if shown:
            kw["pd"] = [_pd(ASK_A, price=_shown_partner()) for _i in (0, 1)]
        else:
            kw["pd"] = [_pd(ASK_A), _pd(OTHER, price=_shown_partner())]
        before = copy.deepcopy(kw["pd"])
        out = _flow(mp, caplog, mod, hold={0: fault, 1: fault}, **kw)
        assert out.count == "2 0 0 0 0 0 2" and out.step == ([] if shown else [(0,)])
        assert out.warnings == ["[SV0E] read failed: _Panic"] * 2
        assert out.pd[1] == before[1]
        if shown:
            assert out.pd[0] == before[0] and out.lines == []
        else:
            _shows(out, 0, PRICE0)


def rule_e13(mp, caplog, mod):
    def _broken():
        fault = {("kb_products", 1): RuntimeError("sv0 probe")}
        return FakeClient(_pair_store(), raising=fault)

    for client in (_broken, lambda: None):  # the read faults; no client at all
        out = _flow(mp, caplog, mod, hold={1: _boom_read}, step_client=client)
        _shows(out, 0, PRICE0)
        assert out.pd[1]["price"] is None and out.reasons == ("served", "read_failed")
        assert sorted(out.warnings) == [
            "[SV0E] read failed: RuntimeError",
            "[SV0] read failed: RuntimeError",
        ]
    # nothing served: a missing client leaves no line of the step, as today
    out = _flow(
        mp, caplog, mod, hold={0: _boom_read, 1: _boom_read}, step_client=lambda: None
    )
    assert out.pd == [_pd(ASK_A), _pd(QH_BETA)] and out.lines == []
    assert (
        out.warnings.count("[SV0] read failed: RuntimeError") == 1
        and out.count == "2 0 0 0 0 0 2"
    )


def rule_e14(mp, caplog, mod):
    # 1.4 s left: a finished answer counts, a running one is given up at once
    out = _flow(mp, caplog, mod, deadline=MONO + 1.4)
    _shows(out, 0, PRICE0)
    _shows(out, 1, PRICE1)
    assert out.step == [] and out.count == "2 2 0 0 0 0 0"
    out = _flow(
        mp, caplog, mod, deadline=MONO + 1.4, hold={1: Held()}, between=_only(0)
    )
    _shows(out, 0, PRICE0)
    assert out.reasons == ("served", "no_time") and out.pd[1]["price"] is None
    assert out.elapsed < 0.4 and out.step == [] and out.warnings == [], (
        out.elapsed,
        out.warnings,
    )
    out = _flow(mp, caplog, mod, deadline=MONO + 1.4, early=None)
    assert out.reasons == ("no_time", "no_time")


def rule_e14b(mp, caplog, mod):
    # an answer that ended while the loop was busy counts, although the loop has not taken it yet
    handed = threading.Semaphore(0)

    async def _begin(products, **given):
        loop, pool = asyncio.get_running_loop(), ThreadPoolExecutor(2)

        def _run(_pool, fn, *args):
            work = pool.submit(fn, *args)
            future = asyncio.wrap_future(work, loop=loop)
            work.add_done_callback(lambda _work: handed.release())
            return future

        loop.run_in_executor = _run
        try:
            return mod.begin_early_read(products, **given)
        finally:
            del loop.run_in_executor
            pool.shutdown(wait=False)

    async def _busy(handle):
        assert all(handed.acquire(timeout=10.0) for _job in handle["jobs"])
        assert not any(job["future"].done() for job in handle["jobs"].values())

    out = _flow(mp, caplog, mod, deadline=MONO + 1.4, begin=_begin, between=_busy)
    assert out.reasons == ("served", "served") and out.step == []
    assert out.count == "2 2 0 0 0 0 0"


def rule_e15(mp, caplog, mod):
    # both places of the step's own reads taken by other comparisons
    mp.setattr(mod, "_INFLIGHT", {"n": 2})
    out = _flow(mp, caplog, mod)
    assert out.reasons == ("served", "served") and out.step == []
    late = Held()
    out = _flow(mp, caplog, mod, hold={0: late}, between=_release_soon(late))
    assert (
        out.reasons == ("served", "served")
        and out.step == []
        and out.count == "2 2 0 0 0 0 0"
    )
    out = _flow(mp, caplog, mod, early=None)
    assert out.reasons == ("busy", "busy") and out.step == []
    assert mod._INFLIGHT == {"n": 2}


def _release_soon(held, after=0.15):
    """The time between: none, and the held read goes on ``after`` seconds later (in the step's wait)."""

    async def _between(handle):
        await asyncio.sleep(0.02)
        asyncio.get_running_loop().call_later(after, held.let_go)

    return _between


def rule_e16(mp, caplog, mod):
    # the step comes while both reads run: it waits for them, within its own bound, and reads nothing
    assert mod.SV0_TIMEOUT_SECONDS == 1.5
    first, second = Held(), Held()

    async def _between(handle):
        await _release_soon(first)(handle)
        await _release_soon(second, 0.25)(handle)

    out = _flow(
        mp,
        caplog,
        mod,
        hold={0: first, 1: second},
        between=_between,
        deadline=MONO + 1.6,
    )
    _shows(out, 0, PRICE0)
    _shows(out, 1, PRICE1)
    assert out.step == [] and out.warnings == [] and out.count == "2 2 0 0 0 0 0"
    assert 0.2 < out.elapsed < 1.5, out.elapsed


def _then_fault(before=None):
    """A held read that faults when it is let go (after ``before``)."""
    held = Held()

    def _fault():
        held()
        if before:
            before()
        raise RuntimeError("sv0 probe")

    _fault.let_go = held.let_go
    return _fault


class _Ticking(dict):
    """The flow's clock, running on from MONO."""

    def __init__(self):
        super().__init__()
        self.start = time.monotonic()

    def __getitem__(self, _key):
        return MONO + time.monotonic() - self.start


def rule_e16b(mp, caplog, mod):
    # a fault in the wait: today's read, for that product alone; its partner's answer counts
    early, today = "[SV0E] read failed: RuntimeError", "[SV0] read failed: "
    fault = _then_fault()
    out = _flow(mp, caplog, mod, hold={1: fault}, between=_release_soon(fault))
    _shows(out, 0, PRICE0)
    _shows(out, 1, PRICE1)
    assert out.reasons == ("served", "served") and out.step == [(1,)]
    assert out.warnings == [early] and out.count == "2 1 0 0 0 0 1"

    # both: one read for both, as today
    def _both(hold):
        async def _between(handle):
            for held in hold.values():
                await _release_soon(held)(handle)

        return {"hold": hold, "between": _between}

    out = _flow(mp, caplog, mod, **_both({0: _then_fault(), 1: _then_fault()}))
    assert out.reasons == ("served", "served") and out.step == [(0, 1)]
    assert out.warnings == [early] * 2 and out.count == "2 0 0 0 0 0 2"
    # both still run when the step comes, one ends well: a read for the other alone
    for i in (0, 1):
        out = _flow(mp, caplog, mod, **_both({i: Held(), 1 - i: _then_fault()}))
        _shows(out, 0, PRICE0)
        _shows(out, 1, PRICE1)
        assert out.reasons == ("served", "served") and out.step == [(1 - i,)], i
        assert out.warnings == [early] and out.count == "2 1 0 0 0 0 1", i
    # today's read cannot be made or fails: the partner's price stays
    for client, inflight, reason, more in (
        (None, 2, "busy", []),
        (lambda: None, 0, "read_failed", [today + "RuntimeError"]),
        (_raise(OSError), 0, "read_failed", [today + "OSError"]),
    ):
        fault = _then_fault()
        mp.setattr(mod, "_INFLIGHT", {"n": inflight})
        kw = {"hold": {1: fault}, "between": _release_soon(fault)}
        out = _flow(mp, caplog, mod, step_client=client, **kw)
        _shows(out, 0, PRICE0)
        assert out.reasons == ("served", reason) and out.step == [], reason
        assert sorted(out.warnings) == sorted([early] + more), reason
    # and one that was refused before the wait or in it keeps its reason
    bad = _pair_store()
    bad.offers[0]["in_stock"] = False
    for first in ({}, {0: Held()}):
        kw = {"early_store": bad, **_both({**first, 1: _then_fault()})}
        out = _flow(mp, caplog, mod, **kw)
        assert out.reasons[0] not in ("served", "read_failed") and out.step == [(1,)]
        _shows(out, 1, PRICE1)


def rule_e16c(mp, caplog, mod):
    # the wait and that read share the one bound
    mp.setattr(mod, "SV0_TIMEOUT_SECONDS", 1.0)
    fault, slow = _then_fault(), Held()

    class _Slow:
        def table(self, _name):
            slow(3.0)
            raise RuntimeError("sv0 probe")

    kw = {"hold": {1: fault, "step": slow}, "between": _release_soon(fault, 0.6)}
    out = _flow(mp, caplog, mod, step_client=_Slow, clock=_Ticking(), **kw)
    assert out.reasons == ("served", "timeout") and out.step == [(1,)]
    assert 0.9 < out.elapsed < 1.4, out.elapsed
    # nothing is left of it: no read
    clock = {"t": MONO}
    fault = _then_fault(lambda: clock.update(t=MONO + 1.0))
    kw = {"hold": {1: fault}, "between": _release_soon(fault), "clock": clock}
    out = _flow(mp, caplog, mod, **kw)
    assert out.reasons == ("served", "read_failed") and out.step == []


def rule_e17(mp, caplog, mod):
    # an early read older than five seconds is not waited for: today's read
    assert mod.SV0_EARLY_MAX_AGE_SECONDS == 5.0

    def _later(seconds):
        def _change(pd, products, clock):
            clock["t"] += seconds

        return _change

    out = _flow(
        mp,
        caplog,
        mod,
        hold={0: Held(), 1: Held()},
        between=_at_once,
        change=_later(5.1),
    )
    assert out.reasons == ("served", "served") and out.step == [(0, 1)]
    assert out.count == "2 0 0 2 0 0 0" and out.warnings == []
    mp.setattr(mod, "SV0_TIMEOUT_SECONDS", 0.3)
    out = _flow(
        mp,
        caplog,
        mod,
        hold={0: Held(), 1: Held()},
        between=_at_once,
        change=_later(5.0),
    )
    assert (
        out.reasons == ("timeout", "timeout")
        and out.step == []
        and out.count == "2 0 0 2 0 0 0"
    )
    # a finished answer has no age
    out = _flow(mp, caplog, mod, change=_later(27.0))
    assert out.reasons == ("served", "served") and out.step == []


def rule_e18(mp, caplog, mod):
    # one product got no place: while the other's early read runs, the step reads both itself, once
    mp.setattr(mod, "_EARLY_INFLIGHT", {"n": 1})
    out = _flow(mp, caplog, mod, hold={0: Held()}, between=_at_once)
    assert (
        out.reasons == ("served", "served")
        and out.early == [(0,)]
        and out.step == [(0, 1)]
    )
    assert out.elapsed < 1.0 and out.count == "1 0 0 1 0 1 0"
    # ended in time: its answer is used and only the other is read
    mp.setattr(mod, "_EARLY_INFLIGHT", {"n": 1})
    first = Held()

    async def _then(handle):
        first.let_go()
        await _all_done(handle)

    out = _flow(mp, caplog, mod, hold={0: first}, between=_then)
    assert (
        out.reasons == ("served", "served")
        and out.step == [(1,)]
        and out.count == "1 1 0 0 0 1 0"
    )


def rule_e19(mp, caplog, mod):
    # a product whose text names no size asks nothing: the step still waits for its partner's read
    bare = "Testhouse Alpha Ember Nine EDP"
    held = Held()
    kw = {"products": [_prod(bare), _prod(QH_BETA)], "pair": (bare, QH_BETA)}
    out = _flow(
        mp,
        caplog,
        mod,
        pd=[_pd(bare), _pd(QH_BETA)],
        hold={1: held},
        between=_release_soon(held),
        **kw,
    )
    _shows(out, 1, PRICE1)
    assert (
        out.reasons == ("asked_no_size", "served")
        and out.early == [(1,)]
        and out.step == []
    )
    assert out.count == "1 1 0 0 0 0 0"
    _same_as_today(mp, caplog, mod, pd=lambda: [_pd(bare), _pd(QH_BETA)], **kw)


def rule_e20(mp, caplog, mod):
    # the step asks another question than the start did: the early answer is not used
    other = _store_f(amount=99.0)

    def _name(pd, products, clock):
        products[0]["name"] = "Testhouse Alpha Ember Nine EDP 100ml Spray"

    def _brand(pd, products, clock):
        products[0]["brand"] = "Testhouse Alpha"

    def _full_name(pd, products, clock):
        pd[0]["full_name"] = "Testhouse Alpha Ember Nine Eau de Parfum 100 ml"

    def _category(pd, products, clock):
        pd[0]["category"] = "beauty"

    def _none(pd, products, clock):
        pass

    for change, r0, amount in (
        (_name, "served", 25.0),
        (_brand, "served", 25.0),
        (_full_name, "served", 25.0),
        (_category, "no line", None),
        (_none, "served", 99.0),
    ):
        what = change.__name__
        kw = {"products": [_prod(ASK_A), _vision()], "pair": (ASK_A, OTHER)}
        pd = [_pd(ASK_A), _pd(OTHER)]
        out = _flow(mp, caplog, mod, pd=pd, early_store=other, change=change, **kw)
        used = change is _none
        unused = "1 0 0 0 1 0 0" if amount else "1 0 1 0 0 0 0"
        assert out.count == ("1 1 0 0 0 0 0" if used else unused), what
        assert out.step == ([(0,)] if amount == 25.0 else []), (what, out.step)
        reason = out.reasons[0] if out.lines else "no line"
        assert reason == r0, (what, out.lines)
        assert (out.pd[0]["price"] or {}).get("amount") == amount, what
    # nor is it waited for
    kw = {"products": [_prod(ASK_A), _vision()], "pair": (ASK_A, OTHER)}
    kw.update(pd=[_pd(ASK_A), _pd(OTHER)], early_store=other, change=_name)
    out = _flow(mp, caplog, mod, hold={0: Held()}, between=_at_once, **kw)
    assert out.pd[0]["price"]["amount"] == 25.0 and out.step == [(0,)]
    assert out.count == "1 0 0 0 1 0 0" and out.elapsed < 0.5


def _hidden(url, host, **extra):
    """A live page price the user would not see (out of stock)."""
    price = {
        "amount": 30.0,
        "currency": "BHD",
        "source_method": "page_scrape",
        "url": url,
        "retailer": host,
    }
    return dict(
        price,
        title="Testhouse Alpha Ember Nine Eau de Parfum 100ml",
        in_stock=False,
        **extra,
    )


def rule_e21(mp, caplog, mod):
    # the two rules that know the live result stand at their own place of the order
    from app.services import price_service as ps

    url = "https://%s/products/testhouse-alpha-ember-nine-edp-100ml"
    kw = {"products": [_prod(ASK_A), _vision()], "pair": (ASK_A, OTHER)}
    wrong_size = _store_f(name="Testhouse Alpha Ember Nine Eau de Parfum 50ml")

    def _slot(host):
        return lambda: [
            _pd(ASK_A, price=_hidden(url % host, host), best_price=30.0, retailer=host),
            _pd(OTHER),
        ]

    for store, host, want in (
        (_store_f(), HOST_A, "live_refused_same_shop"),
        (_store_f(), HOST_B, "served"),
        (wrong_size, HOST_A, "live_refused_same_shop"),
        (wrong_size, HOST_B, "title_size"),
    ):
        out, today = _same_as_today(mp, caplog, mod, pd=_slot(host), store=store, **kw)
        assert out.reasons[0] == want and out.step == [] and today.step == [(0,)], (
            host,
            out.lines,
        )
    mp.setattr(ps, "is_price_showable", lambda *a, **k: False)
    for host, want in ((HOST_A, "live_refused_same_shop"), (HOST_B, "not_showable")):
        out, _today = _same_as_today(
            mp, caplog, mod, pd=_slot(host), store=_store_f(), **kw
        )
        assert out.reasons[0] == want and out.step == [], (host, out.lines)


def rule_e21b(mp, caplog, mod):
    # a price pended for size whose own listing was out of stock (the stash of the reconcile)
    mp.setenv(SIZE_SWITCH, "true")
    pend = {
        "amount": None,
        "currency": "BHD",
        "unavailable": True,
        "reason": "size_mismatch",
        "size": "100ml",
    }
    kw = {
        "products": [_prod(ASK_A), _vision()],
        "pair": (ASK_A, OTHER),
        "store": _store_f(),
    }
    for host, want in (
        (HOST_A, "live_refused_same_shop"),
        ("", "live_out_of_stock"),
        (HOST_B, "served"),
    ):
        stash = {STASH: {"in_stock": False, "host": host, "size_ml": 100}}
        out, _today = _same_as_today(
            mp,
            caplog,
            mod,
            pd=lambda s=stash: [
                _pd(ASK_A, price=dict(pend), **copy.deepcopy(s)),
                _pd(OTHER),
            ],
            **kw,
        )
        assert out.reasons[0] == want and out.early == [(0,)] and out.step == [], (
            host,
            out.lines,
        )
        assert out.count == (
            "1 0 1 0 0 0 0" if want == "live_out_of_stock" else "1 1 0 0 0 0 0"
        )


def rule_e22(mp, caplog, mod):
    # a product whose live price shows is left alone, byte for byte; its early answer is not used
    partner = _shown_partner()

    def _one():
        return [
            _pd(ASK_A),
            _pd(
                OTHER,
                price=copy.deepcopy(partner),
                best_price=18.0,
                retailer=partner["retailer"],
            ),
        ]

    store = _store_f()
    store.item(
        "Testhouse Beta",
        OTHER,
        pid=QH_BETA_ID,
        url=QH_BETA_URL,
        host=HOST_B,
        amount=11.0,
    )
    kw = {
        "products": [_prod(ASK_A), _prod(OTHER)],
        "pair": (ASK_A, OTHER),
        "store": store,
    }
    out, _today = _same_as_today(mp, caplog, mod, pd=_one, **kw)
    _shows(out, 0, PRICE0)
    assert out.pd[1] == _one()[1] and out.count == "2 1 1 0 0 0 0" and out.step == []

    def _both():
        return [
            _pd(ASK_A, price=_shown_converted(), best_price=30.0, retailer=HOST_B),
            _one()[1],
        ]

    out, _today = _same_as_today(mp, caplog, mod, pd=_both, **kw)
    assert out.pd == _both() and out.lines == [] and out.count == "2 0 2 0 0 0 0"
    # and it is not waited for while it runs
    out = _flow(mp, caplog, mod, pd=_one(), hold={1: Held()}, between=_only(0), **kw)
    _shows(out, 0, PRICE0)
    assert out.pd[1] == _one()[1] and out.count == "2 1 1 0 0 0 0" and out.elapsed < 0.5


def rule_e23(mp, caplog, mod):
    # places: two early reads at most in the process, of their own; each is given back
    assert (mod.SV0_MAX_EARLY_INFLIGHT, mod.SV0_MAX_INFLIGHT) == (2, 2)
    mp.setattr(mod, "_EARLY_INFLIGHT", {"n": 2})
    out = _flow(mp, caplog, mod)
    assert (
        out.early == [] and out.reasons == ("served", "served") and out.step == [(0, 1)]
    )
    assert out.count == "0 0 0 0 0 2 0" and mod._EARLY_INFLIGHT == {"n": 2}
    mp.setattr(mod, "_EARLY_INFLIGHT", {"n": 0})
    seen = []

    def _look():
        seen.append((mod._EARLY_INFLIGHT["n"], mod._INFLIGHT["n"]))

    out = _flow(mp, caplog, mod, hold={0: _look, 1: _look})
    assert out.reasons == ("served", "served") and len(seen) == 2
    assert max(n for n, _step in seen) <= 2 and {step for _n, step in seen} == {0}, seen
    assert mod._EARLY_INFLIGHT == {"n": 0}
    _flow(mp, caplog, mod, hold={0: _boom_read, 1: _boom_read})
    assert mod._EARLY_INFLIGHT == {"n": 0} and mod._INFLIGHT == {"n": 0}


def _start(
    mod,
    products=None,
    *,
    query=None,
    pair=(ASK_A, QH_BETA),
    region="bahrain",
    category="fragrances",
):
    async def _go():
        given = products if products is not None else [_prod(ASK_A), _prod(QH_BETA)]
        text = query if query is not None else "%s vs %s" % (ASK_A, QH_BETA)
        handle = mod.begin_early_read(
            given, query=text, explicit_pair=pair, region=region, category=category
        )
        await _all_done(handle)
        return handle

    return asyncio.run(_go())


def _switches(mp, main="true", early="true"):
    for name, value in ((SWITCH, main), (EARLY_SWITCH, early)):
        if value is None:
            mp.delenv(name, raising=False)
        else:
            mp.setenv(name, value)


def _raise(kind):
    def _boom(*_a, **_k):
        raise kind("sv0 probe")

    return _boom


def rule_e24(mp, caplog, mod):
    # the start never raises: one warning, no handle, its places given back; the same where the
    # warning itself raises
    _switches(mp)
    mp.setattr(mod, "_early_client", _raise(AssertionError))
    caplog.set_level(logging.INFO)
    cases = (
        ("_ps", _raise(ImportError), "ImportError"),
        ("_ask", _raise(TypeError), "TypeError"),
        ("_raw_text", _raise(KeyError), "KeyError"),
        ("_now", _raise(OSError), "OSError"),
        ("_monotonic", _raise(OSError), "OSError"),
    )
    for name, fault, word in cases:
        for no_line in (False, True):
            caplog.clear()
            with mp.context() as m:
                m.setattr(mod, name, fault)
                if no_line:
                    m.setattr(mod.logger, "warning", _raise(ValueError))
                assert _start(mod) is None, (name, no_line)
            assert [r.getMessage() for r in caplog.records] == (
                [] if no_line else ["[SV0E] not started: " + word]
            ), (name, no_line)
            assert mod._EARLY_INFLIGHT == {"n": 0}, (name, no_line)

    async def _no_thread():
        loop = asyncio.get_running_loop()
        loop.run_in_executor = _raise(RuntimeError)
        try:
            return mod.begin_early_read(
                [_prod(ASK_A), _prod(QH_BETA)],
                query="q",
                explicit_pair=(ASK_A, QH_BETA),
                region="bahrain",
                category="fragrances",
            )
        finally:
            del loop.run_in_executor

    lost = "[SV0E] not started: RuntimeError"
    for no_line in (False, True):
        caplog.clear()
        with mp.context() as m:
            if no_line:
                m.setattr(mod.logger, "warning", _raise(ValueError))
            assert asyncio.run(_no_thread()) is None, no_line
        assert mod._EARLY_INFLIGHT == {"n": 0}, no_line
        assert [r.getMessage() for r in caplog.records] == (
            [] if no_line else [lost, lost]
        )


def rule_e24b(mp, caplog, mod):
    # one start fails, before or after its work was queued: the other product's read goes on, the
    # lost one's place is given back once, and its work reads nothing; the same where the warning
    # itself raises
    reads = []
    mp.setattr(mod, "SV0_MAX_EARLY_INFLIGHT", 5)
    starts = ((False, 0), (False, 1), (True, 0), (True, 1))
    for queued, lost, no_line in [s + (n,) for n in (False, True) for s in starts]:
        places = {"n": 3}  # three of other comparisons
        mp.setattr(mod, "_EARLY_INFLIGHT", places)
        turn = []

        def _start_of(loop, real, queued=queued, lost=lost, turn=turn):
            def _run(pool, fn, *args):
                turn.append(len(turn))
                if turn[-1] != lost:
                    return real(pool, fn, *args)
                if queued:
                    turn.append((fn, args))
                raise RuntimeError("can't start new thread")

            return _run

        async def _hook(handle, turn=turn, places=places):
            await _all_done(handle)
            reads.append(dict(places))
            for fn, args in [x for x in turn if isinstance(x, tuple)]:
                assert fn(*args) == ("fault", "NotStarted")
            reads.append(dict(places))

        async def _begun(products, _real=mod.begin_early_read, _of=_start_of, **kw):
            loop = asyncio.get_running_loop()
            loop.run_in_executor = _of(loop, loop.run_in_executor)
            try:
                return _real(products, **kw)
            finally:
                del loop.run_in_executor

        with mp.context() as m:
            if no_line:
                m.setattr(mod.logger, "warning", _raise(ValueError))
            out = _flow(mp, caplog, mod, begin=_begun, between=_hook)
        assert out.reasons == ("served", "served") and out.early == [(1 - lost,)]
        assert out.step == [(lost,)] and out.count == "1 1 0 0 0 0 0"
        line = [] if no_line else ["[SV0E] not started: RuntimeError"]
        assert out.warnings == line, out.warnings
    assert reads == [{"n": 3}] * 16, reads


def rule_e25(mp, caplog, mod):
    # nothing is read outside Bahrain, outside fragrances, for a camera product or an unclear text
    _switches(mp)
    caplog.set_level(logging.INFO)
    reads = []
    mp.setattr(mod, "_early_client", lambda: "client")
    mp.setattr(mod, "_read_store", lambda client, plan: reads.append(plan) or {})
    typed = [_prod(ASK_A), _prod(QH_BETA)]
    bare = [_prod("Testhouse Alpha Ember Nine"), _prod("Testhouse Beta Quiet Harbour")]
    for kw in (
        {"region": "kuwait"},
        {"region": "Bahrain"},
        {"category": "beauty"},
        {"category": None},
        {"products": [_vision(ASK_A), _vision(OTHER)]},
        {"products": [dict(typed[0], _vision=False), dict(typed[1], _vision=None)]},
        {"products": bare, "pair": tuple(p["name"] for p in bare)},
        {"products": typed[:1]},
        {"products": {0: typed[0], 1: typed[1]}},
        {"products": ["x", None]},
    ):
        caplog.clear()
        assert _start(mod, **kw) is None and reads == [], kw
        assert [r for r in caplog.records if r.name == mod.__name__] == [], kw
    handle = _start(mod, [_vision(ASK_A), typed[1]])
    assert sorted(handle["jobs"]) == [1] and [
        s["i"] for plan in reads for s in plan["slots"]
    ] == [1]


def rule_e26(mp, caplog, mod):
    # its own client: built once, in the worker, on the pooled transport; without it, no early read
    from app.services import database_service as dbs

    _switches(mp)
    built, used = [], []
    mp.setattr(mod, "_EARLY_CLIENT", {})
    mp.setattr(dbs, "get_admin_supabase_client", _raise(AssertionError))
    mp.setattr(
        dbs,
        "_construct_admin_client",
        lambda reuse: built.append((reuse, threading.get_ident())) or "own",
    )
    mp.setattr(
        mod,
        "_read_store",
        lambda client, plan: used.append(client)
        or {plan["slots"][0]["i"]: (None, "x")},
    )
    mp.setattr(dbs, "get_shared_httpx_client", lambda: None)
    handle = _start(mod)
    assert [job["future"].result() for job in handle["jobs"].values()] == [
        ("fault", "RuntimeError")
    ] * 2
    assert built == [] and used == [] and mod._EARLY_CLIENT == {}
    mp.setattr(dbs, "get_shared_httpx_client", lambda: "transport")
    for _again in range(2):
        handle = _start(mod)
        assert [job["future"].result()[0] for job in handle["jobs"].values()] == [
            "ok",
            "ok",
        ]
    assert [reuse for reuse, _ident in built] == [True] and used == ["own"] * 4
    assert built[0][1] != threading.get_ident(), "never built on the loop"


class _Loud:
    """A stand-in that fails on any touch."""

    def __init__(self, fired, name):
        self.__dict__.update(fired=fired, name=name)

    def __call__(self, *a, **k):
        self.fired.append(self.name)
        raise AssertionError("SV0-EARLY off: " + self.name)

    def __getattr__(self, name):
        self.fired.append("%s.%s" % (self.name, name))
        raise AssertionError("SV0-EARLY off: " + self.name)


def _loud(mp, mod, fired):
    """Everything the early read could touch fails when it is touched."""
    from app.services import database_service as dbs

    for name in (
        "_early_client",
        "_start_early",
        "_early_slot",
        "_early_work",
        "_log_early",
        "_from_early",
    ):
        mp.setattr(mod, name, _Loud(fired, name))
    for name in ("_construct_admin_client", "get_shared_httpx_client"):
        mp.setattr(dbs, name, _Loud(fired, name))


def rule_e27(mp, caplog, mod):
    # each switch off in turn: the start touches nothing (client, transport, thread, clock, log)
    fired = []
    _loud(mp, mod, fired)
    for name in (
        "_now",
        "_monotonic",
        "_ps",
        "_dh",
        "_ask",
        "_raw_text",
        "_admin_client",
        "_read_store",
        "logger",
    ):
        mp.setattr(mod, name, _Loud(fired, name))
    products = _Loud(fired, "products")
    kw = {
        "query": products,
        "explicit_pair": products,
        "region": products,
        "category": products,
    }
    mixes = (
        [(main, "true") for main in OFF_VALUES]
        + [("true", early) for early in OFF_VALUES]
        + [(None, None)]
    )
    for main, early in mixes:
        _switches(mp, main, early)
        with mp.context() as m:
            m.setattr(asyncio, "get_running_loop", _Loud(fired, "loop"))
            m.setattr(threading.Thread, "start", _Loud(fired, "thread"))
            assert mod.begin_early_read(products, **kw) is None, (main, early)
    assert fired == [], fired
    # the main switch off: the new switch is not even read
    seen, real = [], os.getenv
    mp.setattr(os, "getenv", lambda name, *a: seen.append(name) or real(name, *a))
    _switches(mp, None, "true")
    assert mod.begin_early_read(products, **kw) is None and seen == [SWITCH]


def rule_e27b(mp, caplog, mod):
    for value in ON_VALUES:
        out = _flow(mp, caplog, mod, early=value)
        assert out.count == "2 2 0 0 0 0 0" and out.step == [], value


NAME_SHAPES = (
    ("", ASK_A, None),
    ("Testhouse Alpha", "Ember Nine", "EDP 100ml"),
    ("Testhouse Alpha", "Testhouse Alpha Ember Nine", "EDP 100ml"),
    ("testhouse alpha", "Testhouse Alpha Testhouse Alpha Ember Nine EDP 100ml", ""),
    ("Testhouse Alpha", "Ember Nine EDP 100ml", None),
    (None, "Ember Nine EDP 100ml", None),
    ("Testhouse Alpha", "", "Ember Nine EDP 100ml"),
    ("  Testhouse Alpha ", " Ember Nine  EDP 100ml ", " "),
)


def rule_e28(mp, caplog, mod):
    # the full name of the start is the one the product data carries at the step
    from app.services import price_service as ps
    from app.services.structured_comparison_service import _product_display_identity

    checked = 0
    for brand, name, variant in NAME_SHAPES:
        product = {
            "brand": brand,
            "name": name,
            "variant": variant,
            "search_query": ASK_A,
            "_explicit": True,
        }
        slot = mod._early_slot(
            ps, 0, product, "%s vs %s" % (ASK_A, QH_BETA), (ASK_A, QH_BETA)
        )
        full, shown = _product_display_identity(brand, name, variant, ASK_A, False)
        if slot is not None:
            checked += 1
            assert slot["full_name"] == (full or shown or ""), (
                brand,
                name,
                variant,
                slot["full_name"],
            )
            assert (slot["category"], slot["live_host"], slot["oos_host"]) == (
                "fragrances",
                "",
                "",
            )
    assert checked == len(NAME_SHAPES), checked


def rule_e29(mp, caplog, mod):
    # a stated limit: the days of an offer are counted when the read starts, not at the step
    week = timedelta(seconds=mod.SV0_MAX_AGE_SECONDS)
    start = {"t": MONO + 8 * 86400.0}  # eight days on: past the first day of the store
    seen = NOW + timedelta(days=8) - week + timedelta(seconds=10)

    def _later(pd, products, clock):
        clock["t"] += 28.0

    for early, want, step in (("true", "served", []), (None, "age", [(0,)])):
        out = _flow(
            mp,
            caplog,
            mod,
            pd=[_pd(ASK_A), _pd(OTHER)],
            store=_store_f(seen=_iso(seen)),
            products=[_prod(ASK_A), _vision()],
            pair=(ASK_A, OTHER),
            change=_later,
            clock=dict(start),
            early=early,
        )
        assert (out.reasons[0], out.step) == (want, step), (early, out.lines)


def rule_e30(mp, caplog, mod):
    # the answers live in the comparison: two at once, each its own; the module keeps none
    _switches(mp)
    mp.setattr(mod, "_now", lambda: NOW)
    mp.setattr(mod, "_monotonic", lambda: MONO)
    stores = {25.0: _store_f(), 26.0: _store_f(amount=26.0)}
    which, both = contextvars.ContextVar("which"), threading.Barrier(2, timeout=10.0)

    def _client():
        both.wait()  # neither read goes on before the other has begun
        return FakeClient(stores[which.get()])

    mp.setattr(mod, "_early_client", _client)
    mp.setattr(mod, "_admin_client", _raise(AssertionError))
    before = {
        name: value
        for name, value in vars(mod).items()
        if isinstance(value, (dict, list, set))
    }
    held = {name: _snap(value) for name, value in before.items()}
    kw = {
        "query": "q",
        "explicit_pair": (ASK_A, OTHER),
        "region": "bahrain",
        "category": "fragrances",
    }

    async def _compare(amount):
        which.set(amount)
        products, pd = [_prod(ASK_A), _vision()], [_pd(ASK_A), _pd(OTHER)]
        handle = mod.begin_early_read(products, **kw)
        await _all_done(handle)
        await mod.fill_missing_prices(pd, products, deadline=None, early=handle, **kw)
        return pd[0]["price"]["amount"]

    async def _go():
        return await asyncio.gather(*[_compare(amount) for amount in stores])

    assert asyncio.run(_go()) == list(stores)
    assert {name: _snap(value) for name, value in before.items()} == held


def rule_e31(mp, caplog, mod):
    # the comparison is cut while the step waits: the cut goes through, the read ends by itself;
    # so also when the line of numbers cannot be written
    held, state = Held(), {}

    async def _go():
        products, pd = [_prod(ASK_A), _vision()], [_pd(ASK_A), _pd(OTHER)]
        kw = {
            "query": "q",
            "explicit_pair": (ASK_A, OTHER),
            "region": "bahrain",
            "category": "fragrances",
        }
        handle = mod.begin_early_read(products, **kw)
        step = asyncio.ensure_future(
            mod.fill_missing_prices(pd, products, deadline=None, early=handle, **kw)
        )
        try:
            await asyncio.sleep(0.05)
            step.cancel()
            with pytest.raises(asyncio.CancelledError):
                await step
            future = handle["jobs"][0]["future"]
            state.update(
                cancelled=future.cancelled(),
                done=future.done(),
                places=mod._EARLY_INFLIGHT["n"],
                pd=pd,
            )
        finally:
            held.let_go()
        await _all_done(handle)
        return future.result()

    _switches(mp)
    mp.setattr(mod, "_now", lambda: NOW)
    mp.setattr(mod, "_monotonic", lambda: MONO)
    mp.setattr(mod, "_early_client", lambda: held() or FakeClient(_store_f()))
    for line in (mod._log_early, _raise(RuntimeError)):
        mp.setattr(mod, "_log_early", line)
        held.event.clear()
        status, got = asyncio.run(_go())
        assert state == {
            "cancelled": False,
            "done": False,
            "places": 1,
            "pd": [_pd(ASK_A), _pd(OTHER)],
        }, state
        assert status == "ok" and got == (PRICE0, "served")
        assert mod._EARLY_INFLIGHT == {"n": 0}


def rule_e32(mp, caplog, mod):
    # one line of numbers per comparison, and no word of the product, the shop or the text in any
    out = _flow(mp, caplog, mod, hold={1: _boom_read})
    assert len(out.counts) == 1
    text = " ".join(
        r.getMessage() for r in caplog.records if r.name == mod.__name__
    ).lower()
    for word in ("testhouse", "ember", "harbour", "shop-", "example", "100ml", "probe"):
        assert word not in text, (word, text)
    assert _flow(mp, caplog, mod, products=[_vision(), _vision()]).counts == []
    # a line that cannot be written changes nothing
    mp.setattr(mod, "_log_early", _raise(RuntimeError))
    out = _flow(mp, caplog, mod)
    assert out.reasons == ("served", "served") and out.warnings == []
    _shows(out, 0, PRICE0)
    _shows(out, 1, PRICE1)


# ---------------------------------------------------------------------------
# PART 2: the comparison service's two entries
# ---------------------------------------------------------------------------


def _drive(
    mp, caplog, mod, kind, *, prices, early, residual=20.0, pair=None, switch="true"
):
    """One faked comparison through the service, of one text or of a typed ``pair``. (its answer,
    the spy's entries, the notes)"""
    from tests import test_sv0_seam as seam

    notes = types.SimpleNamespace(
        starts=[], count=None, lines=None, client=None, step=[]
    )
    state = {"prices": prices, "calls": {k: [] for k in seam.LEGS}}
    if early is None:
        mp.delenv(EARLY_SWITCH, raising=False)
    else:
        mp.setenv(EARLY_SWITCH, early)
    with mp.context() as m:
        notes.client = seam._seam_on(m, mod, state, residual=residual, switch=switch)
        mark, real_read, real_begin = object(), mod._read_store, mod.begin_early_read
        spied = mod.fill_missing_prices

        def _read(client, plan):
            if client is mark:
                return real_read(seam.FakeClient(notes.client.store), plan)
            notes.step.append(tuple(s["i"] for s in plan["slots"]))
            return real_read(client, plan)

        def _begin(products, **kw):
            legs = sum(len(calls) for calls in state["calls"].values())
            handle = real_begin(products, **kw)
            notes.starts.append((legs, handle))
            notes.asked = kw
            return handle

        async def _step(product_data, products, **kw):
            await _all_done(kw.get("early"))
            await spied(product_data, products, **kw)

        m.setattr(mod, "_early_client", lambda: mark)
        m.setattr(mod, "_read_store", _read)
        m.setattr(mod, "begin_early_read", _begin)
        m.setattr(mod, "fill_missing_prices", _step)
        caplog.set_level(logging.INFO)
        caplog.clear()
        given = {} if pair is None else {"explicit_pair": pair}
        answer = asyncio.run(seam._drive(m, kind, state, seam.S_QUERY, given))
        texts = [r.getMessage() for r in caplog.records]
        notes.count = [t for t in texts if t.startswith("[SV0E]")]
        notes.lines = [t for t in texts if t.startswith("[SV0]")]
    return seam._normalize(answer), state["spy"], notes


def rule_e40(mp, caplog, mod):
    from tests.test_sv0_seam import KEEP

    for kind in ("rest", "stream"):
        answer, spy, notes = _drive(
            mp, caplog, mod, kind, prices=[None, KEEP], early="true"
        )
        assert len(notes.starts) == 1 and notes.starts[0][0] == 0, (
            kind,
            "the read starts before the fetches",
        )
        assert len(spy) == 1 and set(spy[0]["kw"]) == STEP_KEYS | {"early"}
        assert (
            spy[0]["kw"]["early"] is notes.starts[0][1]
            and spy[0]["after"][0]["price"] == PRICE0
        )
        assert (
            notes.count
            == ["[SV0E] started=2 used=1 unused=1 late=0 other=0 full=0 fault=0"]
            and notes.step == []
        ), kind
        today, spy, notes = _drive(
            mp, caplog, mod, kind, prices=[None, KEEP], early=None
        )
        assert notes.step == [(0,)] and spy[0]["after"][0]["price"] == PRICE0
        assert answer == today, kind


def rule_e41(mp, caplog, mod):
    from tests.test_sv0_seam import KEEP

    fired = []
    _loud(mp, mod, fired)
    mixes = (("true", None), ("true", "maybe"), (None, "true"), (None, None))
    for kind in ("rest", "stream"):
        for main, value in mixes:
            mp.setattr(mod, "_early_client", _Loud(fired, "_early_client"))
            kw = {"prices": [None, KEEP], "early": value, "switch": main}
            _answer, spy, notes = _drive(mp, caplog, mod, kind, **kw)
            assert set(spy[0]["kw"]) == STEP_KEYS, (kind, sorted(spy[0]["kw"]))
            assert [handle for _legs, handle in notes.starts] == [None]
            assert notes.count == [], (kind, main, value)
            assert notes.step == ([(0,)] if main else [])
            assert len(notes.lines) == len(notes.step)
    assert fired == [], fired


def rule_e42(mp, caplog, mod):
    from tests.test_sv0_seam import KEEP

    # (path, full stream deadline, seconds left): the step's deadline, today's word, the early way
    for kind, full, residual, word in (
        ("rest", None, 1.4, "no_time"),
        ("stream", "true", 1.4, "no_time"),
        ("stream", None, -60.0, "served"),
    ):
        if full is None:
            mp.delenv("ENABLE_FULL_STREAM_DEADLINE", raising=False)
        else:
            mp.setenv("ENABLE_FULL_STREAM_DEADLINE", full)
        for early, want in (("true", "served"), (None, word)):
            _a, spy, notes = _drive(
                mp,
                caplog,
                mod,
                kind,
                prices=[None, KEEP],
                early=early,
                residual=residual,
            )
            assert (spy[0]["kw"]["deadline"] is None) is (word == "served"), (
                kind,
                full,
            )
            assert LINE.match(notes.lines[0]).group(3) == want, (
                kind,
                full,
                early,
                notes.lines,
            )
            assert notes.step == ([] if early or word == "no_time" else [(0,)])


def rule_e43(mp, caplog, mod):
    from tests.test_sv0_seam import KEEP

    # both live prices show: the answer is the one without the early read, byte for byte
    for kind in ("rest", "stream"):
        on, spy, notes = _drive(
            mp, caplog, mod, kind, prices=[KEEP, KEEP], early="true"
        )
        assert (
            notes.count
            == ["[SV0E] started=2 used=0 unused=2 late=0 other=0 full=0 fault=0"]
            and notes.lines == []
        )
        assert spy[0]["after"] == spy[0]["before"] and notes.step == []
        off, _spy, _notes = _drive(
            mp, caplog, mod, kind, prices=[KEEP, KEEP], early=None
        )
        assert on == off, kind


def rule_e45(mp, caplog, mod):
    from tests.test_sv0_seam import KEEP, S_QUERY

    pair = tuple(S_QUERY.split(" vs "))
    for kind in ("rest", "stream"):
        kw = {"prices": [None, KEEP], "pair": pair}
        answer, spy, notes = _drive(mp, caplog, mod, kind, early="true", **kw)
        step = {k: v for k, v in spy[0]["kw"].items() if k not in ("deadline", "early")}
        assert notes.asked == step and step["explicit_pair"] == pair, kind
        assert spy[0]["after"][0]["price"] == PRICE0 and notes.step == [], kind
        assert notes.count == [
            "[SV0E] started=2 used=1 unused=1 late=0 other=0 full=0 fault=0"
        ]
        today, _spy, notes = _drive(mp, caplog, mod, kind, early=None, **kw)
        assert notes.step == [(0,)] and answer == today, kind


def rule_e46(mp, caplog, mod):
    # the products are rewritten before the start: the step still asks the same question
    from app.services import product_resolver as pr
    from tests.test_sv0_seam import KEEP, S_QUERY

    def _side(house, line):
        words = {"concentration": "EDP", "size_ml": 100, "confidence": "high"}
        return pr.Side(house, line, source="llm", is_fragrance=True, **words)

    sides = (
        _side("Testhouse Alpha", "Ember Nine"),
        _side("Testhouse Beta", "Quiet Harbour"),
    )

    async def _resolve(names, *, selected_category=None):
        return pr.Resolution(sides, pr.OUTCOME_RESOLVED, None, 1)

    mp.setattr(pr, "product_resolver_enabled", lambda: True)
    mp.setattr(pr, "resolve_pair", _resolve)
    kw = {"prices": [None, KEEP], "pair": tuple(S_QUERY.split(" vs "))}
    for kind in ("rest", "stream"):
        answer, spy, notes = _drive(mp, caplog, mod, kind, early="true", **kw)
        jobs = notes.starts[0][1]["jobs"]
        names = [jobs[i]["slot"]["full_name"] for i in (0, 1)]
        assert names == [
            "Testhouse Alpha Ember Nine EDP 100ml",
            "Testhouse Beta Quiet Harbour EDP 100ml",
        ]
        assert [pd["full_name"] for pd in spy[0]["before"]] == names, kind
        assert spy[0]["after"][0]["price"] == PRICE0 and notes.step == [], kind
        numbers = "started=2 used=1 unused=1 late=0 other=0 full=0 fault=0"
        assert notes.count == ["[SV0E] " + numbers], kind
        today, _spy, notes = _drive(mp, caplog, mod, kind, early=None, **kw)
        assert notes.step == [(0,)] and answer == today, kind


def _cut(mp, mod, kind, early):
    """A comparison cut after the step: the verdict never comes. (the answer's body)"""
    import app.services.structured_comparison_service as scs
    from tests import test_sv0_seam as seam

    _switches(mp, "true", early)
    mp.setenv("ENABLE_FULL_STREAM_DEADLINE", "true")
    state = {"prices": [None, seam.KEEP]}
    with mp.context() as m:
        client = seam._seam_on(m, mod, state)
        m.setattr(mod, "_early_client", lambda: seam.FakeClient(client.store))

        async def _never(*_a, **_k):
            await asyncio.sleep(30.0)

        async def _go():
            m.setattr(scs, "STREAM_HARD_CAP_SECONDS", 1.0)
            service = scs.StructuredComparisonService()
            state["svc"] = service
            seam._install(m, service, state)
            m.setattr(scs, "generate_comparison", _never)
            if kind == "rest":
                return await service.compare_from_text(
                    seam.S_QUERY, region="bahrain", nocache=True
                )
            found = service.compare_from_text_streaming(
                seam.S_QUERY, region="bahrain", nocache=True
            )
            return [list(event) async for event in found][-1][1]

        body = asyncio.run(_go())
    assert state["spy"][0]["after"][0]["price"] == PRICE0, "the step ran before the cut"
    return json.loads(json.dumps(body, default=str))


def rule_e44(mp, caplog, mod):
    # a comparison cut after the step shows the stored price, on both paths, with either read
    for kind in ("rest", "stream"):
        for early in (None, "true"):
            body = _cut(mp, mod, kind, early)
            assert (
                body.get("success") is True and body["metadata"]["partial"] is True
            ), str(body)[:300]
            assert body["products"][0]["price"]["amount"] == PRICE0["amount"], (
                kind,
                early,
            )


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------


def test_e10_a_finished_answer_is_served(monkeypatch, caplog):
    """E10: both early reads ended: the same prices and the same line as today's read; one store
    read per product, none by the step."""
    rule_e10(monkeypatch, caplog, _early_mod())


def test_e11_a_slow_partner_spoils_nothing(monkeypatch, caplog):
    """E11: one answer is there, the partner's read hangs: the price stays, the partner is
    ``timeout`` after the step's own bound."""
    rule_e11(monkeypatch, caplog, _early_mod())


def test_e12_a_faulty_partner_is_read_again(monkeypatch, caplog):
    """E12: the partner's early read faults: one warning with the type; today's read for it alone."""
    rule_e12(monkeypatch, caplog, _early_mod())


def test_e12b_a_fault_of_another_kind(monkeypatch, caplog):
    """E12b: a fault that is no Exception reaches no comparison."""
    rule_e12b(monkeypatch, caplog, _early_mod())


def test_e13_a_fault_of_the_step_keeps_the_early_price(monkeypatch, caplog):
    """E13: today's read faults too, or has no client: the early price stays; with none, as today."""
    rule_e13(monkeypatch, caplog, _early_mod())


def test_e14_little_time_left(monkeypatch, caplog):
    """E14: 1.4 s left: a finished answer counts, a running one is ``no_time`` at once."""
    rule_e14(monkeypatch, caplog, _early_mod())


def test_e14b_a_busy_loop(monkeypatch, caplog):
    """E14b: 1.4 s left and an answer that the loop has not taken yet: it is a finished one."""
    rule_e14b(monkeypatch, caplog, _early_mod())


def test_e15_the_steps_places_taken(monkeypatch, caplog):
    """E15: ``busy`` is only for the step's own read: finished and running early answers count."""
    rule_e15(monkeypatch, caplog, _early_mod())


def test_e16_running_reads_are_waited_for(monkeypatch, caplog):
    """E16: both still running: the step waits within 1.5 s and reads nothing itself."""
    rule_e16(monkeypatch, caplog, _early_mod())


def test_e16c_one_bound_for_the_wait_and_the_read(monkeypatch, caplog):
    rule_e16c(monkeypatch, caplog, _early_mod())


def test_e16b_a_fault_in_the_wait(monkeypatch, caplog):
    """E16b: the read faults while the step waits: today's read for it alone, or for both."""
    rule_e16b(monkeypatch, caplog, _early_mod())


def test_e17_an_old_read_is_dropped(monkeypatch, caplog):
    """E17: running for more than five seconds: today's read; at five it is waited for."""
    rule_e17(monkeypatch, caplog, _early_mod())


def test_e18_one_wait_or_one_read(monkeypatch, caplog):
    """E18: an open product without an early read: the step reads once, it never waits and reads."""
    rule_e18(monkeypatch, caplog, _early_mod())


def test_e19_a_text_without_a_question(monkeypatch, caplog):
    """E19: a product with no clear question keeps its reason and never stops the partner's wait."""
    rule_e19(monkeypatch, caplog, _early_mod())


def test_e20_another_question(monkeypatch, caplog):
    """E20: the text, the full name or the category differs at the step: the answer is not used."""
    rule_e20(monkeypatch, caplog, _early_mod())


def test_e21_the_live_result_keeps_its_place(monkeypatch, caplog):
    """E21: the shop of a hidden live price is refused before the title and the display rules."""
    rule_e21(monkeypatch, caplog, _early_mod())


def test_e21b_the_sold_out_shop(monkeypatch, caplog):
    """E21b: the exact shop whose listing was out of stock; an unknown shop: ``live_out_of_stock``."""
    rule_e21b(monkeypatch, caplog, _early_mod())


def test_e22_a_shown_price_is_left_alone(monkeypatch, caplog):
    """E22: a product whose live price shows is byte-equal; its early answer is ``unused``."""
    rule_e22(monkeypatch, caplog, _early_mod())


def test_e23_places(monkeypatch, caplog):
    """E23: two early reads at most, counted apart from the step's; every place is given back."""
    rule_e23(monkeypatch, caplog, _early_mod())


def test_e24_the_start_never_raises(monkeypatch, caplog):
    """E24: a fault anywhere in the start: no handle, one warning, no place kept."""
    rule_e24(monkeypatch, caplog, _early_mod())


def test_e24b_one_start_fails(monkeypatch, caplog):
    rule_e24b(monkeypatch, caplog, _early_mod())


def test_e25_scope(monkeypatch, caplog):
    """E25: another region or category, a camera product, an unclear text, odd shapes: no read."""
    rule_e25(monkeypatch, caplog, _early_mod())


def test_e26_a_client_of_its_own(monkeypatch, caplog):
    """E26: one client for all early reads, on the pooled transport; without it none is built."""
    rule_e26(monkeypatch, caplog, _early_mod())


def test_e27_off_touches_nothing(monkeypatch, caplog):
    """E27: each switch off in turn: no client, transport, thread, clock or log."""
    rule_e27(monkeypatch, caplog, _early_mod())


def test_e27b_on_values(monkeypatch, caplog):
    """E27b: the house words for on."""
    rule_e27b(monkeypatch, caplog, _early_mod())


def test_e28_the_full_name(monkeypatch, caplog):
    """E28: the start builds the full name the product data carries."""
    rule_e28(monkeypatch, caplog, _early_mod())


def test_e29_the_days_count_from_the_start(monkeypatch, caplog):
    """E29: a stated limit, pinned."""
    rule_e29(monkeypatch, caplog, _early_mod())


def test_e30_the_answer_lives_in_the_comparison(monkeypatch, caplog):
    """E30: two comparisons at once: each its own answer; the module keeps none."""
    rule_e30(monkeypatch, caplog, _early_mod())


def test_e31_a_cut_comparison(monkeypatch, caplog):
    """E31: the cut goes through the wait, whatever the line of numbers does; the read is not
    cancelled and gives its place back."""
    rule_e31(monkeypatch, caplog, _early_mod())


def test_e32_the_line_of_numbers(monkeypatch, caplog):
    """E32: one line, numbers only; none when nothing was wanted."""
    rule_e32(monkeypatch, caplog, _early_mod())


def test_e40_both_paths_start_beside_the_search(monkeypatch, caplog):
    """E40: plain and stream: started before any fetch, handed to the step; the answer equals the
    one with today's read."""
    rule_e40(monkeypatch, caplog, _early_mod())


def test_e41_off_on_both_paths(monkeypatch, caplog):
    """E41: either switch off: the step gets its old keywords and nothing new is touched."""
    rule_e41(monkeypatch, caplog, _early_mod())


def test_e42_the_three_clocks(monkeypatch, caplog):
    """E42: plain, stream with a deadline, stream without one: a finished answer always counts."""
    rule_e42(monkeypatch, caplog, _early_mod())


def test_e43_both_live_prices_show(monkeypatch, caplog):
    """E43: the answer is the one without the early read."""
    rule_e43(monkeypatch, caplog, _early_mod())


def test_e45_a_typed_pair(monkeypatch, caplog):
    """E45: two typed boxes: the start asks with the words the step asks with, on both paths."""
    rule_e45(monkeypatch, caplog, _early_mod())


def test_e46_rewritten_products(monkeypatch, caplog):
    rule_e46(monkeypatch, caplog, _early_mod())


def test_e44_cut_after_the_step(monkeypatch, caplog):
    """E44: cut after the step: the stored price shows on both paths, with either read."""
    rule_e44(monkeypatch, caplog, _early_mod())
