"""INC-TYPO1 TYPO-CORRECTION: the seam rows (spec INC-TYPO1 version 2, sections 3.1, 3.3, 3.4 and 5,
with ruling ORCH-TYPO1-A of section 0b and ruling ORCH-TYPO1-B (FIX1 M2), which bind over every other section).

THE API THESE ROWS FIX (app/services/typo_correction.py, new; ASCII; nothing heavy imported at its top):
  typo_correction_enabled()     ENABLE_TYPO_CORRECTION through os.getenv, read per call, the house idiom
                                ("true", "1", "yes", "on" after strip().lower()); default off.
  async correct_explicit_pair(products, explicit_pair)
                                the hook body (FIX1 M2: awaited at both SCS sites), total. Rule R3 runs
                                once per side on the Step-1 name (the sanitised text), only with a memo
                                CONFIRMED CURRENT. A corrected side gets that ONE text in name and
                                search_query, its category classified again with classify_category_from_text,
                                and the same text in its side of the pair; a side left alone keeps its dict
                                and its raw pair text. Returns the pair. Any fault restores both dicts and the
                                pair; one WARNING per exception type (the type name, never a message or a
                                typed word). The caller waits on the loop at most TYPO_MARKER_WAIT_SECONDS
                                (a marker read) and never blocks the loop. One INFO line per call:
                                [TYPO] a=<outcome> b=<outcome> fix_a=<stored word|-> fix_b=<stored word|->
                                names=<n> age_s=<n> ms=<n> marker=<-|confirmed|changed|late|failed>
                                marker_ms=<n>  (never the typed text; names=0 with no usable memo)
  Catalogue(rows, extra_houses=(), extra_alias_groups=())   rows of (brand, name, concentration, sizes)
  TYPO_MEMO_SECONDS = 900 (the confirmation window), TYPO_MARKER_WAIT_SECONDS = 0.4,
  TYPO_MAX_AGE_SECONDS = 93600 (26 hours, the outer bound), TYPO_PAGE_ROWS = 500, TYPO_MAX_PAGES = 200
  _monotonic()        the clock seam
  _load_rows()        the row-loader seam (runs in the worker): two paged reads through _admin_client() of
                      the tables named by SV0_PRODUCTS_TABLE (id, brand, name, concentration) and
                      SV0_VARIANTS_TABLE (product_id, size_ml), ordered by id, TYPO_PAGE_ROWS rows a page
                      (.range), at most TYPO_MAX_PAGES pages a table (reaching it = overflow, raised);
                      returns [(brand, name, concentration, sizes)]
  _read_marker()      the marker seam (runs in the worker; FIX2 R4, relay M): TWO requests through ONE
                      _admin_client() call, on the tables named by SV0_PRODUCTS_TABLE then
                      SV0_VARIANTS_TABLE, each select("updated_at", count="exact"), newest first, limit 1;
                      returns (products count, products newest, variants count, variants newest); no names
  _admin_client()     database_service.get_admin_supabase_client, imported at call time
  _refresh()          the full refresh: _read_marker() FIRST, then _load_rows(), a sha256 snapshot of the rows
                      (an equal snapshot skips the index build and renews the build time), Catalogue(rows),
                      the memo with that marker, its build time and, as its confirmation time, the time of
                      that marker read; never raises; on failure one WARNING per memo window naming the
                      exception type
  _confirm(record)    a marker job: ONE _read_marker(); unchanged and in time = confirmed; changed, failed or
                      late = the full refresh (_refresh, looked up at call time) at once, in the same worker
  One job at a time ("marker" or "refresh") on the module's OWN one-thread executor (functions looked up at
  submit time); the job mark is set before the submit and cleared only when that worker ends.
  _reset_for_tests()  clears the memo, the job mark and every warning memory
  logger = logging.getLogger(__name__)
  Per compare: within TYPO_MEMO_SECONDS of a failed or overflowed refresh (the startup load counts) =
  "backoff", no correction and no job (FIX2 R3); no memo = no correction and the refresh starts (no job
  running); built more than TYPO_MAX_AGE_SECONDS ago = never used (one WARNING per memo window) and the
  refresh starts; confirmed less than TYPO_MEMO_SECONDS ago = used; a job running = "busy", no correction, no
  wait; else ONE marker job, whose ANSWER (set when the job settles, before any refresh; FIX2 R2) is awaited
  at most TYPO_MARKER_WAIT_SECONDS, cancelling neither. At import with the switch on the first load is
  submitted to the module's executor; with the switch off nothing is.

RED = fails at the base on an AssertionError only (the module is reached through _mod() inside each test
body; the source rows assert the text). PIN = green at the base and after the unit. A spy attributes a
call to the module when one of its frames is on the call stack (os.getenv: when the module is the direct
caller). Every live leg is faked (the FY25 harness of tests/test_s75_fanout_identity.py); no socket and no
database: the store is a fake client or a patched row loader serving the invented catalogue of
tests/test_inc_typo1_rule.py. Every house, line and word is INVENTED. Pure ASCII, LF.
"""
from __future__ import annotations

import ast
import asyncio
import concurrent.futures
import copy
import importlib
import importlib.util
import inspect
import logging
import os
import pathlib
import re
import sys
import threading
import time
import types

import pytest

import app.main  # noqa: F401  (FIRST: the dotenv guard)
import app.services.structured_comparison_service as scs
from app.services import database_service as dbs
from app.services import extraction_service as xs
from app.services import price_service as ps
from app.services import product_resolver as prm
from app.services import stored_price_fallback as sv0
from app.utils.prompt_sanitizer import sanitize_prompt_input
from tests import test_inc_typo1_rule as rule
from tests import test_s75_fanout_identity as fy

ROOT = pathlib.Path(__file__).resolve().parents[1]
MOD = "app.services.typo_correction"
MOD_PATH = ROOT / "app" / "services" / "typo_correction.py"
SCS_PATH = ROOT / "app" / "services" / "structured_comparison_service.py"
SWITCH = "ENABLE_TYPO_CORRECTION"
OFF_SPELLINGS = (None, "", "false", "0", "off", "no", " FALSE ", "garbage")
ON_SPELLINGS = ("true", "1", "yes", "on", " TRUE ", "On")
# FIX1 M2 (rewritten): two fields at the END, the marker's word and this compare's wait in ms
LINE = re.compile(
    r"^\[TYPO\] a=([a-z_]+) b=([a-z_]+) fix_a=(\S+) fix_b=(\S+) names=(\d+) age_s=(\d+) ms=(\d+)"
    r" marker=(-|confirmed|changed|late|failed) marker_ms=(\d+)$"
)
IMPORT_LINE = "from app.services import typo_correction as _typo_correction"
HOOK_IF = "if _typo_correction.typo_correction_enabled():"
# FIX1 M2 (rewritten): the hook is awaited
HOOK_SET = "explicit_pair = await _typo_correction.correct_explicit_pair(products, explicit_pair)"
MARKER_0 = (50, "2026-12-10T00:00:00+00:00")  # the products marker the fake store reports (count, newest change)
MARKER_1 = (51, "2026-12-10T00:05:00+00:00")  # the same store after one more row

TYPED_A = "Tirsena EDP 200ml"  # one letter off the invented line Tirsana (its concentration and size)
FIXED_A = "Tirsana EDP 200ml"
TYPED_B = "Kalindra EDT 100ml"  # spelled right: left alone (all_known)
TYPED_C = "Morvele Parfum 75ml"  # one letter off the invented line Morvelle
FIXED_C = "Morvelle Parfum 75ml"
RAW_SAN = "Tirsena EDP 200ml " + chr(7) + "```"  # a control character and triple backticks
SAN = "Tirsena EDP 200ml ` ` `"
FIXED_SAN = "Tirsana EDP 200ml ` ` `"
T0 = 50000.0


# ------------------------------------------------------------------ fixtures
def _reset_module():
    mod = sys.modules.get(MOD)
    if mod is not None and hasattr(mod, "_reset_for_tests"):
        mod._reset_for_tests()


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name.startswith("PRODUCT_RESOLVER_"):
            monkeypatch.delenv(name, raising=False)
    for name in fy.UNIT_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(scs, "_DEBUG_STAGE_TIMINGS", None, raising=False)
    _reset_module()
    yield
    _reset_module()


@pytest.fixture
def cleanup(monkeypatch):
    """Teardown jobs (run before monkeypatch undoes the patches): release, drain, shut down."""
    jobs = []
    yield jobs
    for job in reversed(jobs):
        try:
            job()
        except Exception:  # noqa: BLE001 - a teardown job never hides the row's own result
            pass


# ------------------------------------------------------------------ the RED helper and the spies
def _mod():
    try:
        spec = importlib.util.find_spec(MOD)
    except (ImportError, ValueError):
        spec = None
    assert spec is not None, "app/services/typo_correction.py is absent (INC-TYPO1)"
    return importlib.import_module(MOD)


def _module_on_stack(name, depth=2):
    frame = sys._getframe(depth)
    while frame is not None:
        if frame.f_globals.get("__name__") == name:
            return True
        frame = frame.f_back
    return False


class Spies:
    """os.getenv names the module reads itself; executor submits and client-factory calls made with
    one of its frames on the stack (the max_workers of each submit's executor)."""

    def __init__(self, monkeypatch, name=MOD):
        self.getenv = []
        self.submits = []
        self.factory = 0
        self.lock = threading.Lock()
        real_getenv = os.getenv

        def _getenv(key, default=None):
            if sys._getframe(1).f_globals.get("__name__") == name:
                with self.lock:
                    self.getenv.append(key)
            return real_getenv(key, default)

        monkeypatch.setattr(os, "getenv", _getenv)
        real_submit = concurrent.futures.ThreadPoolExecutor.submit

        def _submit(executor, fn, /, *args, **kwargs):
            if _module_on_stack(name):
                with self.lock:
                    self.submits.append(getattr(executor, "_max_workers", None))
            return real_submit(executor, fn, *args, **kwargs)

        monkeypatch.setattr(concurrent.futures.ThreadPoolExecutor, "submit", _submit)
        real_factory = dbs.get_admin_supabase_client

        def _factory(*args, **kwargs):
            if _module_on_stack(name):
                with self.lock:
                    self.factory += 1
            return real_factory(*args, **kwargs)

        monkeypatch.setattr(dbs, "get_admin_supabase_client", _factory)


class Sv0Spy:
    """SV0's entry, recorded: the products and the pair it is handed (its switch is off anyway)."""

    def __init__(self, monkeypatch):
        self.calls = []

        async def _fill(product_data, products, *, query=None, explicit_pair=None, region=None,
                        category=None, deadline=None, **_kw):
            self.calls.append({"products": copy.deepcopy(list(products)),
                               "explicit_pair": explicit_pair, "query": query})

        monkeypatch.setattr(sv0, "fill_missing_prices", _fill)


def _call_bounded(fn, *args, bound=5.0):
    """fn(*args) inside a running loop on a helper thread, awaited when it is a coroutine (FIX1 M2: the hook
    is async); it must return within ``bound`` (the caller waits at most the marker's 400 ms)."""
    box = {}

    def _body():
        async def _inner():
            value = fn(*args)
            if inspect.isawaitable(value):
                value = await value
            return value

        try:
            box["value"] = asyncio.run(_inner())
        except BaseException as exc:  # noqa: BLE001 - raised again on the test thread
            box["error"] = exc

    worker = threading.Thread(target=_body, name="inc-typo1-caller", daemon=True)
    worker.start()
    worker.join(bound)
    assert not worker.is_alive(), "the call waited more than %.1f s" % bound
    if "error" in box:
        raise box["error"]
    return box.get("value")


class _Store:
    """The clock, a patched row loader (rows / raise / block on a gate), a patched marker read (same /
    raise / raise_once / block on its own gate; FIX1 M2) and spies around the worker bodies (the full
    refresh and, when the module has one, the marker job) and the index build, on the module itself."""

    def __init__(self, monkeypatch, cleanup, mod, loader=True):
        self.mod = mod
        self.now = T0
        self.rows = list(rule.CATALOGUE)
        self.mode = "rows"
        self.after = "rows"
        self.gate = threading.Event()
        self.entered = threading.Event()
        self.marker_value = MARKER_0
        self.marker_mode = "same"
        self.marker_gate = threading.Event()
        self.marker_entered = threading.Event()
        self.lock = threading.Lock()
        self.reads = []
        self.markers = []
        self.runs = []
        self.confirms = []
        self.built = []
        self.active = 0
        monkeypatch.setattr(mod, "_monotonic", lambda: self.now)
        if loader:
            monkeypatch.setattr(mod, "_load_rows", self._load)
            monkeypatch.setattr(mod, "_read_marker", self._marker, raising=False)
        real_refresh = mod._refresh

        def _refresh(*args, **kwargs):
            with self.lock:
                self.active += 1
                self.runs.append(threading.get_ident())
            try:
                return real_refresh(*args, **kwargs)
            finally:
                with self.lock:
                    self.active -= 1

        monkeypatch.setattr(mod, "_refresh", _refresh)
        real_confirm = getattr(mod, "_confirm", None)
        if real_confirm is not None:

            def _confirm(*args, **kwargs):
                with self.lock:
                    self.active += 1
                    self.confirms.append(threading.get_ident())
                try:
                    return real_confirm(*args, **kwargs)
                finally:
                    with self.lock:
                        self.active -= 1

            monkeypatch.setattr(mod, "_confirm", _confirm)
        built = self.built

        class _Counted(mod.Catalogue):
            def __init__(self, *args, **kwargs):
                built.append(threading.get_ident())
                super().__init__(*args, **kwargs)

        monkeypatch.setattr(mod, "Catalogue", _Counted)
        cleanup.append(self.release)
        mod._reset_for_tests()

    def _load(self):
        with self.lock:
            self.reads.append(threading.get_ident())
        self.entered.set()
        mode = self.mode
        if mode == "block":
            self.gate.wait(30)
            mode = self.after
        if mode == "raise":
            raise RuntimeError("fake read failure")
        return list(self.rows)

    def _marker(self):
        with self.lock:
            self.markers.append(threading.get_ident())
        self.marker_entered.set()
        mode = self.marker_mode
        if mode == "block":
            self.marker_gate.wait(30)
            mode = "same"
        if mode == "raise_once":
            self.marker_mode = "same"
            raise RuntimeError("fake marker failure")
        if mode == "raise":
            raise RuntimeError("fake marker failure")
        return self.marker_value

    def call(self, products, pair):
        return _call_bounded(self.mod.correct_explicit_pair, products, pair)

    def wait_idle(self, bound=5.0):
        end = time.monotonic() + bound
        while time.monotonic() < end:
            with self.lock:
                idle = self.active == 0
            if idle:
                time.sleep(0.25)  # a run queued behind the last one would have started by now
                with self.lock:
                    if self.active == 0:
                        return True
            time.sleep(0.02)
        return False

    def release(self):
        self.mode = "rows"
        self.after = "rows"
        self.marker_mode = "same"
        self.gate.set()
        self.marker_gate.set()
        self.wait_idle()


def _primed(monkeypatch, cleanup):
    """The module with a memo of the invented catalogue made, and confirmed, at T0 (the worker body run
    here; FIX1 M2: it reads the marker first)."""
    mod = _mod()
    store = _Store(monkeypatch, cleanup, mod)
    mod._refresh()
    assert len(store.reads) == 1, store.reads
    store.entered.clear()
    store.marker_entered.clear()
    return mod, store


def _new_markers(store, before):
    return len(store.markers) - before


# ------------------------------------------------------------------ a fake service-role client
class _Query:
    def __init__(self, fake, table):
        self.fake, self.table = fake, table
        self.cols, self.orders, self.window = None, [], None
        self._limit, self._offset = None, None
        self.count = None
        self.order_kwargs = []
        self.other = []

    def select(self, cols, *_a, **k):
        self.cols = cols
        self.count = k.get("count")
        return self

    def order(self, col, *_a, **k):
        self.orders.append(col)
        self.order_kwargs.append(dict(k))
        return self

    def range(self, start, end, *_a, **_k):
        self.window = (int(start), int(end))
        return self

    def limit(self, n, *_a, **_k):
        self._limit = int(n)
        return self

    def offset(self, n, *_a, **_k):
        self._offset = int(n)
        return self

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def _chain(*_a, **_k):
            self.other.append(name)
            return self

        return _chain

    def execute(self):
        if self.count is not None:  # FIX1 M2: the marker request (a count, newest first), kept apart
            with self.fake.lock:
                self.fake.threads.add(threading.get_ident())
                self.fake.marker_requests.append({
                    "table": self.table, "cols": self.cols, "count": self.count, "orders": tuple(self.orders),
                    "order_kwargs": tuple(tuple(sorted(k.items())) for k in self.order_kwargs),
                    "limit": self._limit, "window": self.window, "other": tuple(self.other)})
            return self.fake.marker(self.table)
        window = self.window
        if window is None and self._limit is not None:
            start = self._offset or 0
            window = (start, start + self._limit - 1)
        with self.fake.lock:
            self.fake.threads.add(threading.get_ident())
            self.fake.executes.append((self.table, self.cols, tuple(self.orders), window))
        return types.SimpleNamespace(data=self.fake.page(self.table, window))


class _Client:
    def __init__(self, fake):
        self.fake = fake

    def table(self, name):
        return _Query(self.fake, name)

    from_ = table


class _FakeDb:
    """The two SV0 tables over invented rows (plus invented filler rows), served page by page."""

    def __init__(self, monkeypatch, catalogue, fillers=0, always_full=False):
        self.lock = threading.Lock()
        self.factory_calls = 0
        self.threads = set()
        self.executes = []
        self.marker_requests = []
        self.always_full = always_full
        rows = list(catalogue) + [("Fillerhaus", "Qx%04d EDP 100ml" % k, "EDP", (100,)) for k in range(fillers)]
        self.products, self.variants, joined = [], [], []
        for k, (brand, name, conc, sizes) in enumerate(rows):
            pid = "p%05d" % k
            self.products.append({"id": pid, "brand": brand, "name": name, "concentration": conc,
                                  "updated_at": "2026-12-09T%02d:%02d:00+00:00" % (k // 60 % 24, k % 60)})
            for size in sizes:
                self.variants.append({"id": "v%06d" % len(self.variants), "product_id": pid, "size_ml": size})
            joined.append((brand, name, conc, tuple(sorted(sizes))))
        self.joined = sorted(joined, key=_row_key)
        fake = self

        def _factory(*_a, **_k):
            with fake.lock:
                fake.factory_calls += 1
            return _Client(fake)

        monkeypatch.setattr(dbs, "get_admin_supabase_client", _factory)

    def page(self, table, window):
        if table == sv0.SV0_PRODUCTS_TABLE:
            rows = self.products
        elif table == sv0.SV0_VARIANTS_TABLE:
            rows = self.variants
        else:
            return []
        if self.always_full:
            return rows[:500]
        if window is None:
            return [dict(r) for r in rows]
        return [dict(r) for r in rows[window[0]:window[1] + 1]]

    def newest(self):
        return max((p["updated_at"] for p in self.products), default=None)

    def marker(self, table):
        """The answer to the marker request: the row count and the newest row (updated_at only)."""
        if table != sv0.SV0_PRODUCTS_TABLE:
            return types.SimpleNamespace(data=[], count=0)
        newest = self.newest()
        return types.SimpleNamespace(data=[{"updated_at": newest}] if newest else [], count=len(self.products))


def _row_key(row):
    return (str(row[0]), str(row[1]), str(row[2]), tuple(row[3]))


def _shutdown_executors(module):
    seen = []
    for value in list(vars(module).values()):
        for item in [value] + (list(value.values()) if isinstance(value, dict) else []):
            if isinstance(item, concurrent.futures.ThreadPoolExecutor) and item not in seen:
                seen.append(item)
                item.shutdown(wait=False, cancel_futures=True)


# ------------------------------------------------------------------ inputs, the faked pipeline, the logs
def _step1(raw, category="other"):
    safe = sanitize_prompt_input(raw, max_length=80)
    return {"brand": "", "name": safe, "variant": None, "category": category, "search_query": safe,
            "_explicit": True}


def _pair_inputs(a, b):
    return [_step1(a), _step1(b)], (a, b)


def _compare(kind, pair, *, extra=None):
    """One compare of the typed pair on the FY-faked pipeline: (payload, state, svc)."""
    p = fy._Patcher()
    state = fy._new_state()
    try:
        p.setattr(scs, "STREAM_HARD_CAP_SECONDS", 30.0)
        svc = scs.StructuredComparisonService()
        fy._install(p, svc, state)
        if extra is not None:
            extra(p, svc, state)
        query = "%s vs %s" % tuple(pair)
        kwargs = {"explicit_pair": tuple(pair)}
        if kind == "rest":
            payload = asyncio.run(asyncio.wait_for(
                svc.compare_from_text(query, region="bahrain", nocache=True, **kwargs), 60))
        else:
            payload = []

            async def _drain():
                async for event in svc.compare_from_text_streaming(query, region="bahrain", nocache=True,
                                                                   **kwargs):
                    payload.append(list(event))

            asyncio.run(asyncio.wait_for(_drain(), 60))
        return payload, state, svc
    finally:
        p.undo()


def _typo_lines(caplog):
    return [r.getMessage() for r in caplog.records if str(r.getMessage()).startswith("[TYPO]")]


def _warnings(caplog):
    return [r for r in caplog.records if r.name == MOD and r.levelno == logging.WARNING]


def _logs_on(caplog):
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.INFO, logger=MOD)


def _names(state):
    return [(d["name"], d["search_query"]) for d in state["fetch_products"]]


# ======================================================================= PIN rows (green at the base and after)
@pytest.mark.parametrize("off", (None, "false", "garbage"), ids=repr)
@pytest.mark.parametrize("kind", ("rest", "stream"))
def test_pin_switch_off_is_today(monkeypatch, caplog, kind, off):
    """Switch off (no memo): both entries keep the typed Step-1 names and the typed pair to SV0; no
    [TYPO] line; the module reads at most its switch, submits nothing and calls no client factory."""
    if off is not None:
        monkeypatch.setenv(SWITCH, off)
    spies = Spies(monkeypatch)
    sv = Sv0Spy(monkeypatch)
    _logs_on(caplog)
    _payload, state, _svc = _compare(kind, (TYPED_A, TYPED_B))
    assert _names(state) == [(TYPED_A, TYPED_A), (TYPED_B, TYPED_B)], state["fetch_products"]
    assert len(sv.calls) == 1 and tuple(sv.calls[0]["explicit_pair"]) == (TYPED_A, TYPED_B)
    assert not any("tirsana" in s[0].lower() for s in state["searches"]), state["searches"]
    assert _typo_lines(caplog) == []
    assert spies.submits == [] and spies.factory == 0
    assert set(spies.getenv) <= {SWITCH} and len(spies.getenv) <= 1, spies.getenv


def test_pin_the_premises_at_the_base():
    """What the rows build on: the sanitiser's text for the sanitiser row, SV0's RAW read of the pair
    by index, both explicit-pair Step-1 blocks with the INC-R1 hook after them, SV0's table names."""
    assert sanitize_prompt_input(RAW_SAN, max_length=80) == SAN
    assert sv0._raw_text(0, {"name": "x"}, "q", ("a text", "b text")) == ("a text", True, None)
    assert sv0._raw_text(1, {"name": "x"}, "q", ("a text", "b text")) == ("b text", True, None)
    text = SCS_PATH.read_text(encoding="utf-8")
    assert text.count('parsed = {"comparison_type": "value"}') == 2
    assert text.count("if _product_resolver.product_resolver_enabled():") == 2
    assert isinstance(sv0.SV0_PRODUCTS_TABLE, str) and isinstance(sv0.SV0_VARIANTS_TABLE, str)
    assert sv0.SV0_PRODUCTS_TABLE != sv0.SV0_VARIANTS_TABLE
    assert all(b < 128 for b in pathlib.Path(__file__).read_bytes())


# ======================================================================= the switch and the constants
def test_red_switch_spellings_read_per_call(monkeypatch):
    """The house idiom, read per call; os.getenv of the switch and of nothing else."""
    mod = _mod()
    for value in ON_SPELLINGS:
        monkeypatch.setenv(SWITCH, value)
        assert mod.typo_correction_enabled() is True, repr(value)
    for value in OFF_SPELLINGS:
        if value is None:
            monkeypatch.delenv(SWITCH, raising=False)
        else:
            monkeypatch.setenv(SWITCH, value)
        assert mod.typo_correction_enabled() is False, repr(value)
    spies = Spies(monkeypatch)
    monkeypatch.setenv(SWITCH, "true")
    assert mod.typo_correction_enabled() is True
    monkeypatch.setenv(SWITCH, "false")
    assert mod.typo_correction_enabled() is False
    assert spies.getenv == [SWITCH, SWITCH]


def test_red_memo_constants():
    """Refresh after 900 s; never used past 26 hours (ruling ORCH-TYPO1-A); 500 rows a page; 200 pages."""
    mod = _mod()
    got = (mod.TYPO_MEMO_SECONDS, mod.TYPO_MAX_AGE_SECONDS, mod.TYPO_PAGE_ROWS, mod.TYPO_MAX_PAGES)
    assert got == (900, 26 * 3600, 500, 200)


# ======================================================================= the hook in both entries
@pytest.mark.parametrize("off", OFF_SPELLINGS, ids=repr)
@pytest.mark.parametrize("kind", ("rest", "stream"))
def test_red_switch_off_spies_in_both_entries(monkeypatch, caplog, cleanup, kind, off):
    """Switch off with a loaded memo: the hook reads the switch once and nothing else runs (no
    correct_explicit_pair, no read, no submit, no client factory, no [TYPO] line); today's names."""
    mod, store = _primed(monkeypatch, cleanup)
    if off is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, off)
    calls = []
    real = mod.correct_explicit_pair

    def _spy(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(mod, "correct_explicit_pair", _spy)
    spies = Spies(monkeypatch)
    sv = Sv0Spy(monkeypatch)
    _logs_on(caplog)
    _payload, state, _svc = _compare(kind, (TYPED_A, TYPED_B))
    assert calls == []
    assert spies.getenv == [SWITCH], spies.getenv
    assert spies.submits == [] and spies.factory == 0
    assert len(store.reads) == 1 and len(store.runs) == 1
    assert _typo_lines(caplog) == []
    assert _names(state) == [(TYPED_A, TYPED_A), (TYPED_B, TYPED_B)]
    assert tuple(sv.calls[0]["explicit_pair"]) == (TYPED_A, TYPED_B)


@pytest.mark.parametrize("kind", ("rest", "stream"))
def test_red_corrected_step1_and_pair_reach_sv0(monkeypatch, caplog, cleanup, kind):
    """Switch on: the corrected text is the Step-1 name and search text, the live search's text and
    the pair side SV0 reads as RAW; rule (f)'s two texts agree; one [TYPO] line, no typed text."""
    _mod_, _store = _primed(monkeypatch, cleanup)
    monkeypatch.setenv(SWITCH, "true")
    spies = Spies(monkeypatch)
    sv = Sv0Spy(monkeypatch)
    _logs_on(caplog)
    _payload, state, _svc = _compare(kind, (TYPED_A, TYPED_B))
    got = [(d["brand"], d["name"], d["search_query"], d["variant"], d["_explicit"])
           for d in state["fetch_products"]]
    assert got == [("", FIXED_A, FIXED_A, None, True), ("", TYPED_B, TYPED_B, None, True)], got
    assert len(sv.calls) == 1
    call = sv.calls[0]
    assert tuple(call["explicit_pair"]) == (FIXED_A, TYPED_B)
    raw = sv0._raw_text(0, call["products"][0], call["query"], call["explicit_pair"])
    assert raw == (FIXED_A, True, None)
    assert call["products"][0]["name"] == raw[0]
    assert sv0._core(ps, call["products"][0]["name"], []) == sv0._core(ps, raw[0], [])
    assert sv0._raw_text(1, call["products"][1], call["query"], call["explicit_pair"])[0] == TYPED_B
    queries = [s[0].lower() for s in state["searches"]]
    assert any(q.startswith(FIXED_A.lower()) for q in queries), queries
    assert not any("tirsena" in q for q in queries), queries
    lines = _typo_lines(caplog)
    assert len(lines) == 1, lines
    m = LINE.match(lines[0])
    assert m, lines[0]
    a, b, fix_a, fix_b, names, age, _ms, marker, marker_ms = m.groups()
    assert (a, b, fix_a.lower(), fix_b) == ("corrected", "all_known", "tirsana", "-")
    assert int(names) > 0 and int(age) == 0
    assert (marker, marker_ms) == ("-", "0"), lines[0]  # FIX1 M2: confirmed at T0 by the load itself
    assert "tirsena" not in lines[0].lower() and "kalindra" not in lines[0].lower()
    assert set(spies.getenv) == {SWITCH}, spies.getenv
    assert spies.submits == [] and spies.factory == 0


@pytest.mark.parametrize("kind", ("rest", "stream"))
def test_red_the_sanitised_text_is_the_one_corrected(monkeypatch, caplog, cleanup, kind):
    """A misspelled side holding a control character and triple backticks: the corrected text is the
    SANITISED one, in the Step-1 dict and in the pair SV0 reads (never the raw route text)."""
    _primed(monkeypatch, cleanup)
    monkeypatch.setenv(SWITCH, "true")
    sv = Sv0Spy(monkeypatch)
    _payload, state, _svc = _compare(kind, (RAW_SAN, TYPED_B))
    assert _names(state) == [(FIXED_SAN, FIXED_SAN), (TYPED_B, TYPED_B)], state["fetch_products"]
    pair = tuple(sv.calls[0]["explicit_pair"])
    assert pair == (FIXED_SAN, TYPED_B), pair
    for text in (state["fetch_products"][0]["name"], pair[0]):
        assert chr(7) not in text and "```" not in text


@pytest.mark.parametrize("kind", ("rest", "stream"))
def test_red_typo_hook_runs_before_the_resolver_hook(monkeypatch, cleanup, kind):
    """Both switches on: the typo hook runs first and the resolver gets the corrected names."""
    mod, _store = _primed(monkeypatch, cleanup)
    monkeypatch.setenv(SWITCH, "true")
    order, seen = [], []
    real = mod.correct_explicit_pair

    def _typo(products, explicit_pair):
        order.append("typo")
        return real(products, explicit_pair)

    def _enabled():
        order.append("resolver_enabled")
        return True

    async def _resolve(products, selected_category, start_time):
        order.append("resolve")
        seen.append([dict(x) for x in products])
        return None, False

    def _extra(p, svc, _state):
        p.setattr(svc, "_resolve_explicit_pair", _resolve)

    monkeypatch.setattr(mod, "correct_explicit_pair", _typo)
    monkeypatch.setattr(prm, "product_resolver_enabled", _enabled)
    Sv0Spy(monkeypatch)
    _compare(kind, (TYPED_A, TYPED_B), extra=_extra)
    assert order[:3] == ["typo", "resolver_enabled", "resolve"], order
    assert [d["name"] for d in seen[0]] == [FIXED_A, TYPED_B]


def test_red_category_classified_again_on_the_corrected_text(monkeypatch, cleanup):
    """The corrected side: name, search_query and a category classified again on the corrected text;
    the side left alone keeps its dict exactly; the pair carries the corrected text."""
    mod, store = _primed(monkeypatch, cleanup)
    monkeypatch.setenv(SWITCH, "true")
    seen = []

    def _classify(text):
        seen.append((text, _module_on_stack(MOD)))
        return "fragrances" if "tirsana" in str(text).lower() else "other"

    monkeypatch.setattr(xs, "classify_category_from_text", _classify)
    monkeypatch.setattr(scs, "classify_category_from_text", _classify)
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    before_b = copy.deepcopy(products[1])
    out = store.call(products, pair)
    assert tuple(out) == (FIXED_A, TYPED_B)
    assert products[1] == before_b, products[1]
    assert products[0] == {"brand": "", "name": FIXED_A, "variant": None, "category": "fragrances",
                           "search_query": FIXED_A, "_explicit": True}, products[0]
    assert (FIXED_A, True) in seen, seen


# ======================================================================= the names memo
@pytest.mark.parametrize("state", ("missing", "failed", "running", "overflow"))
def test_red_memo_missing_failed_running_overflow_no_correction_no_wait(monkeypatch, caplog, cleanup, state):
    """No usable memo (none yet, a failed first load, a first load still running, a read past the page
    bound): no correction, the caller returns at once, [TYPO] names=0; one read while one runs."""
    mod = _mod()
    _logs_on(caplog)
    fake = _FakeDb(monkeypatch, rule.CATALOGUE, fillers=500, always_full=True) if state == "overflow" else None
    store = _Store(monkeypatch, cleanup, mod, loader=(state != "overflow"))
    monkeypatch.setenv(SWITCH, "true")
    if state == "failed":
        store.mode = "raise"
        mod._refresh()
        assert len(_warnings(caplog)) == 1
    elif state == "overflow":
        mod._refresh()
        pages = [e for e in fake.executes if e[0] == sv0.SV0_PRODUCTS_TABLE]
        assert len(pages) == mod.TYPO_MAX_PAGES, len(pages)
        assert len(_warnings(caplog)) == 1
    store.mode = "block"
    if state == "running":
        first, first_pair = _pair_inputs(TYPED_A, TYPED_B)
        assert tuple(store.call(first, first_pair)) == first_pair
        assert store.entered.wait(5), "no read started"
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    before = copy.deepcopy(products)
    started = time.monotonic()
    out = store.call(products, pair)
    assert time.monotonic() - started < 2.0
    assert tuple(out) == pair and products == before, (out, products)
    lines = _typo_lines(caplog)
    m = LINE.match(lines[-1]) if lines else None
    assert m and (m.group(3), m.group(4), m.group(5), m.group(8)) == ("-", "-", "0", "-"), lines
    if state == "running":
        time.sleep(0.3)
        assert len(store.reads) == 1, store.reads


# FIX1 M2 (rewritten, ruling ORCH-TYPO1-B): past the 15-minute window a memo corrects only when a marker read
# confirms it. (label, age, marker mode, used, the line's marker word, marker reads once the worker is idle, a
# full refresh followed)
AGES = (
    ("14min_confirmed_by_its_load", 14 * 60, "same", True, "-", 0, False),
    ("16min_marker_unchanged", 16 * 60, "same", True, "confirmed", 1, False),
    ("59min_marker_unchanged", 59 * 60, "same", True, "confirmed", 1, False),
    ("59min_marker_late", 59 * 60, "block", False, "late", 2, True),
    ("25h_marker_unchanged", 25 * 3600, "same", True, "confirmed", 1, False),
    ("25h_marker_late", 25 * 3600, "block", False, "late", 2, True),
    ("27h_too_old", 27 * 3600, "same", False, "-", 1, True),
)


@pytest.mark.parametrize("label,age,mode,used,word,markers,refreshed", AGES, ids=[a[0] for a in AGES])
def test_red_memo_age_used_and_refreshed_on_demand(monkeypatch, caplog, cleanup, label, age, mode, used, word,
                                                   markers, refreshed):
    """Rulings ORCH-TYPO1-A and -B: within 15 minutes of its confirmation a memo is used with no read; memos of
    59 minutes and of 25 hours are used only when an unchanged marker confirms them in time (a late marker:
    no correction, and the full refresh follows, with its own marker read); one built 27 hours ago is never
    used (the refresh starts)."""
    _mod_, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.marker_mode = mode
    store.now = T0 + age
    before = len(store.markers)
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    out = store.call(products, pair)
    want = (FIXED_A, TYPED_B) if used else pair
    assert tuple(out) == want and products[0]["name"] == want[0], (label, out)
    lines = _typo_lines(caplog)
    m = LINE.match(lines[-1]) if lines else None
    assert m, lines
    if used:
        assert m.group(1) == "corrected" and int(m.group(6)) == age, lines[-1]
    else:
        assert m.group(3) == "-", lines[-1]
    assert m.group(8) == word, lines[-1]
    store.marker_gate.set()
    assert store.wait_idle(5), label
    assert _new_markers(store, before) == markers, (label, store.markers)
    assert len(store.reads) == (2 if refreshed else 1), (label, store.reads)


def test_red_a_failed_refresh_keeps_the_last_good_memo_until_26_hours(monkeypatch, cleanup):
    """FIX1 M2 (rewritten): a good load stays in use while unchanged markers confirm it (no full read, so a
    failing loader is never reached), until 26 hours after its build: confirmed 11 minutes before, a memo built
    more than 26 hours ago is not used, and a refresh starts (here it fails)."""
    _mod_, store = _primed(monkeypatch, cleanup)
    monkeypatch.setenv(SWITCH, "true")
    store.mode = "raise"
    before = len(store.markers)
    for age, used in ((16 * 60, True), (25 * 3600 + 50 * 60, True), (26 * 3600 + 60, False)):
        store.now = T0 + age
        products, pair = _pair_inputs(TYPED_A, TYPED_B)
        out = store.call(products, pair)
        assert tuple(out) == ((FIXED_A, TYPED_B) if used else pair), (age, out)
        assert store.wait_idle(5), age
    assert len(store.reads) == 2, store.reads  # the priming read and the one refresh past 26 hours
    assert _new_markers(store, before) == 3, store.markers  # two confirmations and the refresh's own read


def test_red_a_memo_past_26_hours_warns_once_per_window(monkeypatch, caplog, cleanup):
    """A memo past the absolute bound is never used: one WARNING per memo window."""
    mod, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.mode = "block"
    store.now = T0 + mod.TYPO_MAX_AGE_SECONDS + 60
    for _ in range(2):
        products, pair = _pair_inputs(TYPED_A, TYPED_B)
        assert tuple(store.call(products, pair)) == pair
        store.now += 10
    assert len(_warnings(caplog)) == 1, [r.getMessage() for r in _warnings(caplog)]
    store.now += mod.TYPO_MEMO_SECONDS + 1
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == pair
    assert len(_warnings(caplog)) == 2, [r.getMessage() for r in _warnings(caplog)]


def test_red_refresh_failures_warn_once_per_window_with_the_type_only(monkeypatch, caplog, cleanup):
    """A failed refresh: one WARNING per memo window, naming the exception type, never its message."""
    mod = _mod()
    _logs_on(caplog)
    store = _Store(monkeypatch, cleanup, mod)
    store.mode = "raise"
    mod._refresh()
    mod._refresh()
    assert len(_warnings(caplog)) == 1
    store.now += mod.TYPO_MEMO_SECONDS - 1
    mod._refresh()
    assert len(_warnings(caplog)) == 1
    store.now += 2
    mod._refresh()
    warns = _warnings(caplog)
    assert len(warns) == 2, [r.getMessage() for r in warns]
    for record in warns:
        text = record.getMessage()
        assert "RuntimeError" in text and "fake read failure" not in text, text


def test_red_paged_reads_of_the_sv0_tables_through_the_admin_client(monkeypatch):
    """The row loader: database_service.get_admin_supabase_client once; the two tables SV0's constants
    name, their columns, ordered by id, 500 rows a page until a short page; rows joined with sizes."""
    mod = _mod()
    fake = _FakeDb(monkeypatch, rule.CATALOGUE, fillers=1153)
    rows = mod._load_rows()
    assert fake.factory_calls == 1
    pt, vt = sv0.SV0_PRODUCTS_TABLE, sv0.SV0_VARIANTS_TABLE
    by_table = {}
    for table, cols, orders, window in fake.executes:
        by_table.setdefault(table, []).append((cols, orders, window))
    assert set(by_table) == {pt, vt}, sorted(by_table)
    shapes = ((pt, {"id", "brand", "name", "concentration"}, {"id", "brand", "name", "concentration"},
               len(fake.products)),
              (vt, {"product_id", "size_ml"}, {"id", "product_id", "size_ml"}, len(fake.variants)))
    for table, need, allowed, count in shapes:
        calls = by_table[table]
        for cols, orders, _window in calls:
            got = {c.strip() for c in str(cols).split(",")}
            assert need <= got <= allowed, (table, cols)
            assert orders[:1] == ("id",), (table, orders)
        assert [w for _c, _o, w in calls] == [(k * 500, k * 500 + 499) for k in range(count // 500 + 1)], table
    got = sorted(((b, n, c, tuple(sorted(s))) for b, n, c, s in rows), key=_row_key)
    assert got == fake.joined


def test_red_an_unchanged_snapshot_skips_the_index_build_and_renews_the_memo(monkeypatch, cleanup):
    """An equal sha256 snapshot: no second index build, the memo's age starts again; a changed one
    builds again."""
    mod = _mod()
    store = _Store(monkeypatch, cleanup, mod)
    monkeypatch.setenv(SWITCH, "true")
    mod._refresh()
    assert len(store.built) == 1, store.built
    store.now += mod.TYPO_MEMO_SECONDS + 1
    mod._refresh()
    assert len(store.built) == 1, "an equal snapshot built the index again"
    store.entered.clear()
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == (FIXED_A, TYPED_B)
    time.sleep(0.3)
    assert not store.entered.is_set(), "the renewed memo started another read at once"
    store.rows = list(rule.CATALOGUE) + [("Kawkab", "Velunaro EDP 100ml", "EDP", (100,))]
    store.now += mod.TYPO_MEMO_SECONDS + 1
    mod._refresh()
    assert len(store.built) == 2, store.built


@pytest.mark.parametrize("on", (True, False), ids=("switch_on", "switch_off"))
def test_red_startup_load_only_with_the_switch_on(monkeypatch, cleanup, on):
    """Ruling ORCH-TYPO1-A (c): imported with the switch on, the module submits the first load to its
    own one-thread executor (off the caller's thread) and the memo serves; switch off: nothing."""
    _mod()
    name = "inc_typo1_startup_copy_%s" % ("on" if on else "off")
    if on:
        monkeypatch.setenv(SWITCH, "true")
    fake = _FakeDb(monkeypatch, rule.CATALOGUE)
    spies = Spies(monkeypatch, name=name)
    spec = importlib.util.spec_from_file_location(name, str(MOD_PATH))
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    cleanup.append(lambda: _shutdown_executors(module))
    spec.loader.exec_module(module)
    at_import = list(spies.submits)
    if not on:
        time.sleep(0.3)
        assert at_import == [] and spies.submits == []
        assert fake.factory_calls == 0 and fake.executes == []
        return
    assert at_import == [1], at_import
    fixed = None
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        products, pair = _pair_inputs(TYPED_A, TYPED_B)
        out = _call_bounded(module.correct_explicit_pair, products, pair)
        if tuple(out)[0] == FIXED_A:
            fixed = out
            break
        time.sleep(0.05)
    assert fixed is not None, "the startup load made no memo"
    # FIX1 M2 (rewritten): the load reads the marker first (one more factory call) and confirms the memo
    # itself, so the first compare after it corrects with no marker read of its own. FIX2 R4 (rewritten): the
    # marker is two requests through that one factory call, the products table's then the variants table's
    assert fake.factory_calls == 2, fake.factory_calls
    tables = [r["table"] for r in fake.marker_requests]
    assert tables == [sv0.SV0_PRODUCTS_TABLE, sv0.SV0_VARIANTS_TABLE], fake.marker_requests
    assert threading.get_ident() not in fake.threads
    assert {e[0] for e in fake.executes} == {sv0.SV0_PRODUCTS_TABLE, sv0.SV0_VARIANTS_TABLE}


def test_red_thread_row_a_stalled_read_across_two_windows(monkeypatch, cleanup):
    """THE THREAD ROW: a read stalled across two memo windows gives ONE worker thread and ONE read (the
    flight lasts until the worker ends; nothing queues behind it); the index build runs in that worker
    on the module's one-thread executor. FIX1 M2 (rewritten tail): once it ends, a memo past its window is
    confirmed by ONE marker read in the same worker, and an unchanged marker starts no new full read."""
    mod = _mod()
    store = _Store(monkeypatch, cleanup, mod)
    monkeypatch.setenv(SWITCH, "true")
    spies = Spies(monkeypatch)
    store.mode = "block"
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == pair
    assert store.entered.wait(5), "the first call started no read"
    for _window in (1, 2):
        store.now += mod.TYPO_MEMO_SECONDS + 1
        again, again_pair = _pair_inputs(TYPED_A, TYPED_B)
        assert tuple(store.call(again, again_pair)) == again_pair
    time.sleep(0.3)
    assert len(store.reads) == 1, store.reads
    store.gate.set()
    assert store.wait_idle(5)
    assert len(store.reads) == 1 and len(store.runs) == 1, (store.reads, store.runs)
    assert store.reads[0] != threading.get_ident()
    assert store.built and set(store.built) == set(store.reads), (store.built, store.reads)
    assert spies.submits and set(spies.submits) == {1}, spies.submits
    before = len(store.markers)
    fresh, fresh_pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(fresh, fresh_pair)) == (FIXED_A, TYPED_B)  # its confirmation predates the stall
    store.mode = "rows"
    store.now += mod.TYPO_MEMO_SECONDS + 1
    stale, stale_pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(stale, stale_pair)) == (FIXED_A, TYPED_B)
    assert store.wait_idle(5)
    assert len(store.reads) == 1, store.reads
    assert _new_markers(store, before) == 2, store.markers
    assert len(set(store.reads) | set(store.markers)) == 1, (store.reads, store.markers)
    assert set(spies.submits) == {1}, spies.submits


# ======================================================================= totality and the log line
@pytest.mark.parametrize("exc", (RuntimeError, ValueError), ids=("RuntimeError", "ValueError"))
def test_red_a_fault_restores_both_sides_and_warns_once_per_type(monkeypatch, caplog, cleanup, exc):
    """A fault while side b is corrected: both Step-1 dicts and the pair come back as they were; one
    WARNING per exception type, naming the type, holding no typed word and no message."""
    _mod_, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")

    def _classify(text):
        if "morvelle" in str(text).lower():
            raise exc("a fault on side b")
        return "fragrances"

    monkeypatch.setattr(xs, "classify_category_from_text", _classify)
    monkeypatch.setattr(scs, "classify_category_from_text", _classify)
    for _ in range(2):
        products, pair = _pair_inputs(TYPED_A, TYPED_C)
        before = copy.deepcopy(products)
        out = store.call(products, pair)
        assert tuple(out) == pair, out
        assert products == before, products
    warns = _warnings(caplog)
    assert len(warns) == 1, [r.getMessage() for r in warns]
    text = warns[0].getMessage()
    assert exc.__name__ in text, text
    for word in ("tirsena", "morvele", "tirsana", "morvelle", "a fault on side b"):
        assert word not in text.lower(), (word, text)


LINE_CASES = (
    ("both_corrected", (TYPED_A, TYPED_C), ("corrected", "corrected", "tirsana", "morvelle")),
    ("known_and_far", (TYPED_B, "Tirsenaa EDP 200ml"), ("all_known", "no_candidate", "-", "-")),
    ("digit_and_no_candidate", ("Tirsen4 EDP 200ml", "Velmorra Velvet EDP 100ml"),
     ("digit", "no_candidate", "-", "-")),
)


@pytest.mark.parametrize("label,pair,want", LINE_CASES, ids=[c[0] for c in LINE_CASES])
def test_red_one_typo_line_per_call_holds_no_typed_text(monkeypatch, caplog, cleanup, label, pair, want):
    """One [TYPO] line per call: the outcome words, the stored words fixed to, names, age_s, ms; no
    word of the typed text other than a stored word it was fixed to."""
    _mod_, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    products = [_step1(pair[0]), _step1(pair[1])]
    store.call(products, pair)
    lines = _typo_lines(caplog)
    assert len(lines) == 1, lines
    m = LINE.match(lines[0])
    assert m, lines[0]
    a, b, fix_a, fix_b, names, _age, _ms, marker, marker_ms = m.groups()
    assert (a, b, fix_a.lower(), fix_b.lower()) == want, (label, lines[0])
    assert int(names) > 0 and (marker, marker_ms) == ("-", "0"), lines[0]  # FIX1 M2: confirmed at T0
    fixes = {fix_a.lower(), fix_b.lower()}
    for side in pair:
        for word in re.findall(r"[A-Za-z]{4,}", side):
            if word.lower() not in fixes:
                assert word.lower() not in lines[0].lower(), (word, lines[0])


# ======================================================================= the area: SCS, the module, CLAUDE.md
def test_red_scs_one_import_and_two_hook_statements_in_order():
    """SCS: one import beside the INC-R1 import; in both entries, after the Step-1 'parsed' line and
    BEFORE the INC-R1 hook, the two hook statements of spec 3.4."""
    lines = [ln.strip() for ln in SCS_PATH.read_text(encoding="utf-8").splitlines()]
    imports = [i for i, ln in enumerate(lines) if ln == IMPORT_LINE]
    resolver = [i for i, ln in enumerate(lines)
                if ln == "from app.services import product_resolver as _product_resolver"]
    assert len(imports) == 1 and len(resolver) == 1, (imports, resolver)
    assert 0 < imports[0] - resolver[0] <= 6, (imports, resolver)
    parsed = [i for i, ln in enumerate(lines) if ln == 'parsed = {"comparison_type": "value"}']
    hooks = [i for i, ln in enumerate(lines) if ln.startswith("if _product_resolver.product_resolver_enabled():")]
    ifs = [i for i, ln in enumerate(lines) if ln.startswith(HOOK_IF)]
    sets = [i for i, ln in enumerate(lines) if ln.startswith(HOOK_SET)]
    assert (len(parsed), len(hooks), len(ifs), len(sets)) == (2, 2, 2, 2), (parsed, hooks, ifs, sets)
    for k in (0, 1):
        assert parsed[k] < ifs[k] < sets[k] < hooks[k], (parsed, ifs, sets, hooks)
        assert sets[k] == ifs[k] + 1, (ifs, sets)
        assert all(ln == "" or ln.startswith("#") for ln in lines[parsed[k] + 1:ifs[k]])


def test_red_module_source_ascii_no_kb_literal_nothing_heavy_at_its_top():
    """The new module: pure ASCII; no relation literal of the store (it reads SV0's constants); no
    heavy import at its top (SV0, PS, SCS, the database and extraction services, supabase, httpx)."""
    _mod()
    raw = MOD_PATH.read_bytes()
    assert all(b < 128 for b in raw)
    text = raw.decode("ascii")
    for word in ("kb_" + "products", "kb_" + "variants"):
        assert word not in text, word
    heavy = ("app.services.price_service", "app.services.stored_price_fallback",
             "app.services.structured_comparison_service", "app.services.database_service",
             "app.services.extraction_service", "app.services.product_resolver", "supabase", "httpx")
    top = []
    for node in ast.parse(text).body:
        if isinstance(node, ast.Import):
            top += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            top += [node.module or ""] + ["%s.%s" % (node.module or "", a.name) for a in node.names]
    for name in top:
        assert not any(name == h or name.startswith(h + ".") for h in heavy), name


def test_red_claude_md_block():
    """CLAUDE.md: ONE INC-TYPO1 block, after the INC-R1 block and before '## Tests', naming the switch,
    the [TYPO] line, the module and both RED files; pure ASCII."""
    lines = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-TYPO1")]
    assert len(starts) == 1, "the INC-TYPO1 block heading (column 0) is missing or repeated"
    r1 = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-R1 RESOLVE-OR-ASK")]
    tests_at = [i for i, ln in enumerate(lines) if ln.startswith("## Tests")]
    assert len(r1) == 1 and len(tests_at) == 1, (r1, tests_at)
    assert r1[0] < starts[0] < tests_at[0], (r1, starts, tests_at)
    block = []
    for ln in lines[starts[0]:tests_at[0]]:
        if block and (ln.startswith("**SESSION") or ln.startswith("**INCIDENT")):
            break
        block.append(ln)
    text = "\n".join(block)
    for needle in (SWITCH, "[TYPO]", "app/services/typo_correction.py", "tests/test_inc_typo1_rule.py",
                   "tests/test_inc_typo1_seam.py"):
        assert needle in text, needle
    assert all(ord(ch) < 128 for ch in text)


# ======================================================================= FIX1 M2: a memo corrects only when CONFIRMED CURRENT
# Ruling ORCH-TYPO1-B (relay M, 10 Dec 2026): past its 15-minute window a memo is confirmed by ONE marker read
# of the products table (its row count and its newest change time) on the module's own worker, awaited on the
# loop at most 400 ms and never cancelled; changed, failed or late: no correction, and the full refresh runs.
def test_red_marker_constant():
    """The marker wait is 0.4 s; the confirmation window stays 900 s and the outer bound 26 hours."""
    mod = _mod()
    assert getattr(mod, "TYPO_MARKER_WAIT_SECONDS", None) == 0.4
    assert (mod.TYPO_MEMO_SECONDS, mod.TYPO_MAX_AGE_SECONDS) == (900, 26 * 3600)


def test_red_the_hook_body_is_awaited():
    """Both hooked entries run on the loop: the hook body is a coroutine function (it never blocks the loop)."""
    mod = _mod()
    assert inspect.iscoroutinefunction(mod.correct_explicit_pair)


def test_red_an_unchanged_marker_confirms_the_memo(monkeypatch, caplog, cleanup):
    """Relay row 1: past the window an unchanged marker, read in time, confirms the memo: corrected, with no
    full read; the confirmation opens a new window (the next compare reads nothing)."""
    _mod_, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.now = T0 + 16 * 60
    before = len(store.markers)
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == (FIXED_A, TYPED_B)
    assert _new_markers(store, before) == 1, store.markers
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(1), m.group(8)) == ("corrected", "confirmed"), _typo_lines(caplog)
    again, again_pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(again, again_pair)) == (FIXED_A, TYPED_B)
    assert store.wait_idle(5)
    assert _new_markers(store, before) == 1 and len(store.reads) == 1, (store.markers, store.reads)
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(8), m.group(9)) == ("-", "0"), _typo_lines(caplog)


def test_red_a_changed_marker_gives_no_correction_and_one_refresh(monkeypatch, caplog, cleanup):
    """Relay row 2: a changed marker: no correction for this compare, and its job runs ONE full refresh at once;
    after it the memo is confirmed by that refresh and corrects."""
    _mod_, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.now = T0 + 16 * 60
    store.marker_value = MARKER_1
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == pair
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(1), m.group(3), m.group(8)) == ("changed", "-", "changed"), _typo_lines(caplog)
    assert store.wait_idle(5)
    assert len(store.reads) == 2 and len(store.runs) == 2, (store.reads, store.runs)
    after, after_pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(after, after_pair)) == (FIXED_A, TYPED_B)


def test_red_a_failed_marker_gives_no_correction_and_one_refresh(monkeypatch, caplog, cleanup):
    """A failed marker read: no correction for this compare, and ONE full refresh (whose own marker read then
    succeeds); after it the memo corrects."""
    _mod_, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.now = T0 + 16 * 60
    store.marker_mode = "raise_once"
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == pair
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(1), m.group(8)) == ("marker_failed", "failed"), _typo_lines(caplog)
    assert store.wait_idle(5)
    assert len(store.reads) == 2 and len(store.runs) == 2, (store.reads, store.runs)
    after, after_pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(after, after_pair)) == (FIXED_A, TYPED_B)


def test_red_a_slow_marker_holds_no_other_request(monkeypatch, caplog, cleanup):
    """Relay row 3 and the brief's rows 4 to 7: a marker read that stalls. The waiting compare is awaited on the
    loop: a task ticking every 10 ms of wall time keeps ticking (at least 25 ticks) while it waits, and it
    returns in under 600 ms ("late", no correction). A second compare during the stall returns in under 50 ms
    ("busy", no wait). The late job then runs exactly ONE full refresh. (The ticker yields at every loop turn
    and counts 10 ms steps of wall time: a timer tick on this Windows box lasts about 15.6 ms.)"""
    mod, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.now = T0 + 16 * 60
    store.marker_mode = "block"
    reads, runs = len(store.reads), len(store.runs)

    async def _scenario():
        ticks, stop = [], [False]

        async def _ticker():
            last = time.perf_counter()
            while not stop[0]:
                await asyncio.sleep(0)
                now = time.perf_counter()
                if now - last >= 0.01:
                    ticks.append(now)
                    last = now

        ticker = asyncio.ensure_future(_ticker())
        first_products, first_pair = _pair_inputs(TYPED_A, TYPED_B)
        started = time.perf_counter()
        coro = mod.correct_explicit_pair(first_products, first_pair)
        assert inspect.iscoroutine(coro), "correct_explicit_pair is not awaited on the loop"
        first = asyncio.ensure_future(coro)
        await asyncio.sleep(0.1)
        second_products, second_pair = _pair_inputs(TYPED_A, TYPED_B)
        second_started = time.perf_counter()
        second = await mod.correct_explicit_pair(second_products, second_pair)
        second_s = time.perf_counter() - second_started
        first_out = await first
        first_s = time.perf_counter() - started
        stop[0] = True
        await ticker
        during = [t for t in ticks if started <= t <= started + first_s]
        return first_out, first_pair, first_s, second, second_pair, second_s, len(during)

    box = {}

    def _run():
        try:
            box["value"] = asyncio.run(_scenario())
        except BaseException as exc:  # noqa: BLE001 - raised again on the test thread
            box["error"] = exc

    worker = threading.Thread(target=_run, name="inc-typo1-loop", daemon=True)
    worker.start()
    worker.join(10)
    assert not worker.is_alive(), "the loop scenario hung"
    if "error" in box:
        raise box["error"]
    first_out, first_pair, first_s, second, second_pair, second_s, ticks = box["value"]
    assert tuple(first_out) == first_pair and 0.3 <= first_s < 0.6, (first_out, first_s)
    assert tuple(second) == second_pair and second_s < 0.05, (second, second_s)
    assert ticks >= 25, ticks
    words = sorted((LINE.match(ln).group(1), LINE.match(ln).group(8)) for ln in _typo_lines(caplog) if LINE.match(ln))
    assert words == [("busy", "-"), ("late", "late")], _typo_lines(caplog)
    assert len(store.reads) == reads and len(store.runs) == runs, (store.reads, store.runs)
    store.marker_gate.set()
    assert store.wait_idle(5)
    assert len(store.reads) == reads + 1 and len(store.runs) == runs + 1, (store.reads, store.runs)


def test_red_the_worker_busy_with_a_refresh_gives_no_correction(monkeypatch, caplog, cleanup):
    """Relay row 4: past the window, while the worker runs a full refresh (here the one a changed marker
    started, its row read stalled), a compare gets no correction and no wait ("busy")."""
    _mod_, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.now = T0 + 16 * 60
    store.marker_value = MARKER_1
    store.mode = "block"
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == pair
    assert store.entered.wait(5), "the changed marker started no full read"
    busy, busy_pair = _pair_inputs(TYPED_A, TYPED_B)
    started = time.perf_counter()
    assert tuple(store.call(busy, busy_pair)) == busy_pair
    assert time.perf_counter() - started < 0.3
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(1), m.group(8), m.group(9)) == ("busy", "-", "0"), _typo_lines(caplog)


@pytest.mark.parametrize("kind", ("rest", "stream"))
def test_pin_switch_off_reads_no_marker(monkeypatch, caplog, cleanup, kind):
    """Relay row 5: switch off, a memo past its window: the hook is not called, so no marker read, no job, no
    [TYPO] line, and today's names in both entries."""
    _mod_, store = _primed(monkeypatch, cleanup)
    store.now = T0 + 16 * 60
    before = len(store.markers)
    spies = Spies(monkeypatch)
    Sv0Spy(monkeypatch)
    _logs_on(caplog)
    _payload, state, _svc = _compare(kind, (TYPED_A, TYPED_B))
    assert _names(state) == [(TYPED_A, TYPED_A), (TYPED_B, TYPED_B)], state["fetch_products"]
    assert _new_markers(store, before) == 0 and spies.submits == [], (store.markers, spies.submits)
    assert spies.getenv == [SWITCH], spies.getenv
    assert _typo_lines(caplog) == []


def test_red_the_marker_read_is_two_requests_with_the_count_and_no_names(monkeypatch):
    """FIX2 R4 (rewritten, relay M): the marker read is TWO requests through ONE
    database_service.get_admin_supabase_client call, on the table named by SV0_PRODUCTS_TABLE and then the one
    named by SV0_VARIANTS_TABLE: each select("updated_at", count="exact"), newest first, limit 1; no name
    column. It returns (products count, products newest, variants count, variants newest); empty tables give
    (0, None, 0, None)."""
    mod = _mod()
    reader = getattr(mod, "_read_marker", None)
    assert callable(reader), "typo_correction._read_marker is absent"
    fake = _FakeDbV(monkeypatch, rule.CATALOGUE)
    got = reader()
    assert fake.factory_calls == 1 and fake.executes == [], (fake.factory_calls, fake.executes)
    tables = [r["table"] for r in fake.marker_requests]
    assert tables == [sv0.SV0_PRODUCTS_TABLE, sv0.SV0_VARIANTS_TABLE], fake.marker_requests
    for req in fake.marker_requests:
        assert {c.strip() for c in str(req["cols"]).split(",")} == {"updated_at"}, req
        assert req["count"] == "exact" and req["limit"] == 1 and req["window"] is None, req
        assert req["orders"] == ("updated_at",) and dict(req["order_kwargs"][0]).get("desc") is True, req
    want = (len(fake.products), fake.newest(), len(fake.variants), fake.newest_variant())
    assert want[2] > 0 and want[3] is not None and tuple(got) == want, (got, want)
    _FakeDbV(monkeypatch, ())
    assert tuple(reader()) == (0, None, 0, None)


def test_red_claude_md_block_names_the_marker_contract():
    """FIX1 M2: the INC-TYPO1 block of CLAUDE.md states the confirmation, the marker and the 400 ms awaited wait,
    in at most 10 lines."""
    lines = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-TYPO1")]
    tests_at = [i for i, ln in enumerate(lines) if ln.startswith("## Tests")]
    assert len(starts) == 1 and len(tests_at) == 1, (starts, tests_at)
    block = []
    for ln in lines[starts[0]:tests_at[0]]:
        if block and (ln.startswith("**SESSION") or ln.startswith("**INCIDENT")):
            break
        block.append(ln)
    text = "\n".join(block)
    for needle in ("marker", "400 ms", "await", "confirmed"):
        assert needle in text, needle
    assert len([ln for ln in block if ln.strip()]) <= 10, len(block)
    assert all(ord(ch) < 128 for ch in text)


# ======================================================================= FIX2: the re-check's rows (R2, R3, R4)
# The adversary's re-check of FIX1 (10 Dec 2026). R2: a changed or failed marker answers the compare when its job
# settles, never after the job's full refresh. R3: no job within TYPO_MEMO_SECONDS of a failed or overflowed
# refresh ("backoff"; the startup load counts as a refresh). R4 (relay M: YES): the marker also reads the variants
# table (its row count and newest change time), so a size stored after a confirmation is seen.
class _FakeDbV(_FakeDb):
    """FIX2 R4: the fake store whose variant rows carry their own change time and answer the marker request too
    (their row count and newest change time); a size can be stored later."""

    def __init__(self, monkeypatch, catalogue, **kwargs):
        super().__init__(monkeypatch, catalogue, **kwargs)
        for k, row in enumerate(self.variants):
            row["updated_at"] = "2026-12-09T%02d:%02d:30+00:00" % (k // 60 % 24, k % 60)

    def newest_variant(self):
        return max((v["updated_at"] for v in self.variants), default=None)

    def add_size(self, index, size, when):
        with self.lock:
            self.variants.append({"id": "v%06d" % len(self.variants), "product_id": self.products[index]["id"],
                                  "size_ml": size, "updated_at": when})

    def marker(self, table):
        if table != sv0.SV0_VARIANTS_TABLE:
            return super().marker(table)
        newest = self.newest_variant()
        return types.SimpleNamespace(data=[{"updated_at": newest}] if newest else [], count=len(self.variants))


@pytest.mark.parametrize("word", ("changed", "failed"))
def test_red_a_changed_or_failed_marker_answers_before_its_refresh(monkeypatch, caplog, cleanup, word):
    """FIX2 R2: a marker read in 20 ms that is changed (or fails) while its job's full read stalls: the compare
    gets the job's answer when the job settles and returns at once ([TYPO] ms under 150, marker_ms under 100),
    with no correction; the job's ONE full refresh runs on after it."""
    mod, store = _primed(monkeypatch, cleanup)
    _logs_on(caplog)
    monkeypatch.setenv(SWITCH, "true")
    store.now = T0 + 16 * 60
    if word == "changed":
        store.marker_value = MARKER_1
    else:
        store.marker_mode = "raise_once"
    store.mode = "block"
    plain = store._marker

    def _marker_in_20_ms():
        time.sleep(0.02)
        return plain()

    monkeypatch.setattr(mod, "_read_marker", _marker_in_20_ms)
    reads, runs = len(store.reads), len(store.runs)
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == pair
    m = LINE.match(_typo_lines(caplog)[-1])
    want = ("changed", "changed") if word == "changed" else ("marker_failed", "failed")
    assert m and (m.group(1), m.group(3), m.group(8)) == (want[0], "-", want[1]), _typo_lines(caplog)
    assert int(m.group(7)) < 150 and int(m.group(9)) < 100, _typo_lines(caplog)[-1]
    assert store.entered.wait(5), "the job started no full read"
    store.gate.set()
    assert store.wait_idle(5)
    assert len(store.reads) == reads + 1 and len(store.runs) == runs + 1, (store.reads, store.runs)


@pytest.mark.parametrize("how", ("failed", "overflow"))
def test_red_no_job_for_15_minutes_after_a_failed_refresh(monkeypatch, caplog, cleanup, how):
    """FIX2 R3: a failed (or overflowed) full refresh starts a back-off of TYPO_MEMO_SECONDS: six compares in it
    get "backoff" (no correction, no wait, names=0) and start no job, so the 15 minutes hold ONE job, the failed
    one; the first compare past it starts ONE new job."""
    mod = _mod()
    _logs_on(caplog)
    if how == "overflow":
        _FakeDb(monkeypatch, rule.CATALOGUE, fillers=500, always_full=True)
    store = _Store(monkeypatch, cleanup, mod, loader=(how != "overflow"))
    monkeypatch.setenv(SWITCH, "true")
    store.mode = "raise"
    first, first_pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(first, first_pair)) == first_pair  # no memo: the refresh starts, and fails
    assert store.wait_idle(5)
    assert len(store.runs) == 1, store.runs
    failed_at = store.now
    words = []
    for k in range(1, 7):
        store.now = failed_at + 140 * k  # the sixth at 14 minutes
        products, pair = _pair_inputs(TYPED_A, TYPED_B)
        assert tuple(store.call(products, pair)) == pair
        m = LINE.match(_typo_lines(caplog)[-1])
        words.append((m.group(1), m.group(2), m.group(5), m.group(8)) if m else None)
    assert store.wait_idle(5)
    assert words == [("backoff", "backoff", "0", "-")] * 6, words
    assert len(store.runs) == 1, store.runs
    store.now = failed_at + mod.TYPO_MEMO_SECONDS + 1
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(store.call(products, pair)) == pair
    assert store.wait_idle(5)
    assert len(store.runs) == 2, store.runs


def test_red_a_failed_startup_load_starts_the_back_off(monkeypatch, caplog, cleanup):
    """FIX2 R3: the startup load counts as a refresh. Imported with the switch on and no service-role client, the
    module's startup load fails; six compares then get "backoff" and submit nothing; past TYPO_MEMO_SECONDS a
    compare submits ONE new job."""
    _mod()
    _logs_on(caplog)
    name = "inc_typo1_startup_copy_backoff"
    monkeypatch.setenv(SWITCH, "true")
    calls = []

    def _no_client(*_a, **_k):
        calls.append(1)
        return None

    monkeypatch.setattr(dbs, "get_admin_supabase_client", _no_client)
    spies = Spies(monkeypatch, name=name)
    spec = importlib.util.spec_from_file_location(name, str(MOD_PATH))
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    cleanup.append(lambda: _shutdown_executors(module))
    spec.loader.exec_module(module)
    assert spies.submits == [1], spies.submits
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not any("refresh failed" in r.getMessage() for r in caplog.records):
        time.sleep(0.02)
    assert calls, "the startup load asked for no client"
    words = []
    for _ in range(6):
        products, pair = _pair_inputs(TYPED_A, TYPED_B)
        assert tuple(_call_bounded(module.correct_explicit_pair, products, pair)) == pair
        m = LINE.match(_typo_lines(caplog)[-1])
        words.append(m.group(1) if m else None)
    assert words == ["backoff"] * 6, words
    assert spies.submits == [1], spies.submits
    real = module._monotonic
    monkeypatch.setattr(module, "_monotonic", lambda: real() + module.TYPO_MEMO_SECONDS + 1)
    products, pair = _pair_inputs(TYPED_A, TYPED_B)
    assert tuple(_call_bounded(module.correct_explicit_pair, products, pair)) == pair
    assert spies.submits == [1, 1], spies.submits


# A memo of Tirsana: Velkari's states 200 ml, Dorvan's no size (so a typed EDP 200 ml names Velkari's alone).
R4_CATALOGUE = (
    ("Velkari", "Tirsana EDP 200ml", "EDP", (200,)),
    ("Dorvan", "Tirsana EDP", "EDP", ()),
    ("Dorvan", "Kalindra EDT 100ml", "EDT", (100,)),
)


def test_red_a_size_stored_after_the_confirmation_changes_the_marker(monkeypatch, caplog, cleanup):
    """FIX2 R4 (relay M: YES): a memo confirmed by an unchanged marker; then a 200 ml size of Dorvan's Tirsana is
    stored (the products table untouched). Past the window the marker gives "changed": no correction and ONE
    full refresh; after it the current rows decide (two house groups state the size: house_ambiguous)."""
    mod = _mod()
    _logs_on(caplog)
    fake = _FakeDbV(monkeypatch, R4_CATALOGUE)
    store = _Store(monkeypatch, cleanup, mod, loader=False)
    monkeypatch.setenv(SWITCH, "true")
    mod._refresh()
    assert len(store.built) == 1, store.built
    typed = ("Tirsena EDP 200ml", "Kalindra EDT 100ml")
    store.now = T0 + 16 * 60
    products, pair = _pair_inputs(*typed)
    assert tuple(store.call(products, pair)) == ("Tirsana EDP 200ml", "Kalindra EDT 100ml")
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(1), m.group(8)) == ("corrected", "confirmed"), _typo_lines(caplog)
    fake.add_size(1, 200, "2026-12-10T01:00:00+00:00")
    store.now += 16 * 60
    products, pair = _pair_inputs(*typed)
    assert tuple(store.call(products, pair)) == pair
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(1), m.group(3), m.group(8)) == ("changed", "-", "changed"), _typo_lines(caplog)
    assert store.wait_idle(5)
    assert len(store.runs) == 2 and len(store.built) == 2, (store.runs, store.built)
    products, pair = _pair_inputs(*typed)
    assert tuple(store.call(products, pair)) == pair
    m = LINE.match(_typo_lines(caplog)[-1])
    assert m and (m.group(1), m.group(8)) == ("house_ambiguous", "-"), _typo_lines(caplog)


def test_red_claude_md_block_names_the_fix2_contract():
    """FIX2: the INC-TYPO1 block of CLAUDE.md states the back-off, the variants half of the marker and the NFKD
    reading of separators, in at most 10 lines, pure ASCII."""
    lines = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-TYPO1")]
    tests_at = [i for i, ln in enumerate(lines) if ln.startswith("## Tests")]
    assert len(starts) == 1 and len(tests_at) == 1, (starts, tests_at)
    block = []
    for ln in lines[starts[0]:tests_at[0]]:
        if block and (ln.startswith("**SESSION") or ln.startswith("**INCIDENT")):
            break
        block.append(ln)
    text = "\n".join(block)
    for needle in ("backoff", "variants", "NFKD"):
        assert needle in text, needle
    assert len([ln for ln in block if ln.strip()]) <= 10, len(block)
    assert all(ord(ch) < 128 for ch in text)
