"""INC-SH403b CLEAR MEMORY: the host stop remembers "not stopped" for 60 seconds.

With ``ENABLE_HOST_STOP_AFTER_REFUSAL`` ON, ``host_stop.admit`` reads the shared
key ``host_stop:<host>`` only when this process does not know the answer yet. A
host whose key read found no live stop (no key, an expired deadline, a value
that is not a finite number) or whose read RAISED (fail open) is marked clear in
``_CLEAR`` until admit's own clock reading (taken before the read) plus
``CLEAR_SECONDS`` (60, no knob); a mark counts only while
``0 < until - now <= CLEAR_SECONDS``. The stop memory is read first (a stop held
by this process always wins); ``_remember`` drops the host's mark (an observed
refusal, a stop found in the key); the FIX2 re-check after the read marks
nothing when it finds a stop; ``_CLEAR`` is cleared whole when a host not
already held arrives at ``_CLEAR_CAP`` (4,096), and that never touches the stop
memory. THE STATED LIMIT: a stop written only in the shared key (another
process's) is seen here at most 60 seconds late; a request that starts while a
read is in flight still reads.

RED rows (``test_red_*``) fail at base on an AssertionError only: every new name
(``CLEAR_SECONDS``, ``_CLEAR``, ``_CLEAR_CAP``) is reached through getattr. PIN
rows (``test_pin_*``) pass at base and after. WHITE-BOX rows (``test_red_w_*``)
read ``_CLEAR`` and ``_MEMORY`` directly: every stop this process holds outlives
any clear mark, so these drops cannot be seen from outside.

The U rows (``test_pin_u1_*`` to ``test_pin_u5_*``, INC-SH403b-T) came after
the merge and pin it: each fails under one of the five mutants that survived
its adversary (U1 the cap's guard for a new host, U2 the mark after a stale
value, U3 the lock, U4 the clock of a fault's mark, U5 the bound in fractions
of a second).

The harness is the INC-SH403 file's own, imported: the fake clock on
``time.time``, the in-memory redis of cache_service, the recorded
``curl_cffi.requests.get``, the stubbed slot and validator, and the
``importlib.reload`` reset of the module around every row. A read fault is made
by ``host_stop._read_key`` raising (the cache layer's own fault path returns
None and never reaches admit's fail-open branch). NO request to any shop or
site. Synthetic hosts only; pure ASCII.
"""
from __future__ import annotations

import ast
import asyncio
import threading
from pathlib import Path

import pytest

from tests.test_inc_sh403_host_stop import (  # noqa: F401 -- fixtures re-used
    CAT_OTHER,
    CLOCK0,
    DAY,
    FEED,
    HOST,
    KEY,
    KEY_OTHER,
    KEY_SUB,
    OFF5,
    OFF5_IDS,
    OTHER,
    PAGE,
    PAGE_SUB,
    SUB,
    SWITCH,
    SyntheticCacheError,
    _Resp,
    _adm,
    _env,
    _feed,
    _hs_final,
    _need,
    _need_mod,
    _obs,
    _on,
    _run,
    _seq,
    _set,
    h,
)

THIRD = "third.example.bh"
PAGE_THIRD = "https://" + THIRD + "/products/synthetic-oud"
KEY_THIRD = "host_stop:" + THIRD
SPEC_CLEAR_SECONDS = 60
SPEC_CLEAR_CAP = 4096


# ---------------------------------------------------------------------------
# harness
# ---------------------------------------------------------------------------

def _need_b(mod, name):
    """A name INC-SH403b adds, reached by getattr (base: an AssertionError)."""
    obj = getattr(mod, name, None)
    assert obj is not None, "%s.%s is missing (INC-SH403b not implemented)" % (
        getattr(mod, "__name__", "host_stop"), name)
    return obj


def _clear_of(h):
    """host_stop._CLEAR as it is now (read again after every step)."""
    clear = _need_b(_need_mod(h), "_CLEAR")
    assert isinstance(clear, dict), "host_stop._CLEAR is not a dict: %r" % (clear,)
    return clear


def _key_reads(h, key=KEY):
    """The reads of one shared key so far (the fake cache's own record)."""
    return sum(1 for op, name in h.redis.ops if name == key and op in ("get", "exists", "ttl"))


def _stop_elsewhere(h, key=KEY):
    """Another process's stop: written into the shared key only (the cache layer's
    own write, as that process's observe writes it), never into this memory."""
    h.cs.set_cached(key, CLOCK0 + DAY, DAY)
    assert key in h.redis.host_keys(), h.redis.data


# ---------------------------------------------------------------------------
# (A) the module alone, switch ON unless said
# ---------------------------------------------------------------------------

def test_red_a_the_clear_memory_names(h):
    hs = _need_mod(h)
    assert getattr(hs, "CLEAR_SECONDS", None) == SPEC_CLEAR_SECONDS, getattr(hs, "CLEAR_SECONDS", None)
    assert getattr(hs, "_CLEAR_CAP", None) == SPEC_CLEAR_CAP, getattr(hs, "_CLEAR_CAP", None)
    assert getattr(hs, "_CLEAR", None) == {}, getattr(hs, "_CLEAR", None)


def test_red_a_a_host_found_not_stopped_is_not_read_again_for_60_seconds(h):
    _need_mod(h)
    _on(h)
    got = _seq([_adm(h, PAGE), _adm(h, PAGE), _adm(h, HOST)], bind=False)
    assert got == [True, True, True], got
    assert _key_reads(h) == 1, h.redis.ops
    h.clock.t = CLOCK0 + 59
    assert _seq([_adm(h, PAGE), _adm(h, CAT_OTHER)], bind=False) == [True, True]
    assert [_key_reads(h), _key_reads(h, KEY_OTHER)] == [1, 1], h.redis.ops
    h.clock.t = CLOCK0 + 60
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 2, h.redis.ops
    h.clock.t = CLOCK0 + 119
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 2, h.redis.ops
    assert h.logs.hs() == [], h.logs.rows


def test_red_a_the_mark_counts_from_the_clock_before_the_read(h):
    hs = _need_mod(h)
    _on(h)
    real = hs._read_key

    def _slow_read(host):
        h.clock.t = CLOCK0 + 45  # the read answers 45 seconds after admit took its clock
        return real(host)

    h.mp.setattr(hs, "_read_key", _slow_read)
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    h.mp.setattr(hs, "_read_key", real)
    h.clock.t = CLOCK0 + 59
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 1, h.redis.ops
    h.clock.t = CLOCK0 + 61
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 2, h.redis.ops  # a mark taken after the read would last to +105


def test_red_a_a_stop_only_in_the_shared_key_is_seen_after_the_60_seconds(h):
    _need_mod(h)
    _on(h)
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    _stop_elsewhere(h)
    h.clock.t = CLOCK0 + 59
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 1, h.redis.ops
    h.clock.t = CLOCK0 + 60
    assert _seq([_adm(h, PAGE), _adm(h, PAGE)], bind=False) == [False, False]
    assert _key_reads(h) == 2, h.redis.ops


def test_red_a_a_read_fault_is_remembered_as_not_stopped_for_60_seconds(h):
    hs = _need_mod(h)
    _on(h)
    tries = []

    def _read_raises(host):
        tries.append(host)
        raise SyntheticCacheError("synthetic read fault")

    h.mp.setattr(hs, "_read_key", _read_raises)
    assert _seq([_adm(h, PAGE), _adm(h, PAGE)], bind=False) == [True, True]
    assert tries == [HOST], tries
    h.clock.t = CLOCK0 + 59
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert tries == [HOST], tries
    h.clock.t = CLOCK0 + 60
    assert _seq([_adm(h, PAGE), _adm(h, PAGE)], bind=False) == [True, True]
    assert tries == [HOST, HOST], tries
    assert h.logs.hs() == [], h.logs.rows


def test_pin_a_requests_started_while_a_read_is_in_flight_each_read(h):
    hs = _need_mod(h)
    _on(h)
    admit = _need(hs, "admit")
    real = hs._read_key
    gate = threading.Event()
    entered = []

    def _held_read(host):
        entered.append(host)
        gate.wait(10)
        return real(host)

    h.mp.setattr(hs, "_read_key", _held_read)

    async def flow():
        asks = [asyncio.ensure_future(admit(target)) for target in (PAGE, PAGE, HOST)]
        try:
            for _ in range(3):
                await asyncio.sleep(0)  # every ask has passed its checks; no read has answered
        finally:
            gate.set()
        return await asyncio.gather(*asks)

    assert _run(flow) == [True, True, True]
    assert entered == [HOST, HOST, HOST], entered
    assert _key_reads(h) == 3, h.redis.ops


def test_red_a_the_cap_clears_the_clear_memory_and_keeps_the_stops(h):
    hs = _need_mod(h)
    _on(h)
    _clear_of(h)
    _need_b(hs, "_CLEAR_CAP")
    h.mp.setattr(hs, "_CLEAR_CAP", 2)
    _seq([_obs(h, CAT_OTHER, 403, {}, "no")], bind=False)
    stops = dict(hs._MEMORY)
    assert list(stops) == [OTHER], stops
    assert _seq([_adm(h, PAGE), _adm(h, PAGE_SUB)], bind=False) == [True, True]
    assert sorted(_clear_of(h)) == sorted([HOST, SUB]), _clear_of(h)
    assert _seq([_adm(h, PAGE_THIRD)], bind=False) == [True]
    assert sorted(_clear_of(h)) == [THIRD], _clear_of(h)
    assert hs._MEMORY == stops, hs._MEMORY
    assert _seq([_adm(h, CAT_OTHER), _adm(h, PAGE)], bind=False) == [False, True]
    reads = [_key_reads(h, key) for key in (KEY, KEY_SUB, KEY_THIRD, KEY_OTHER)]
    assert reads == [2, 1, 1, 0], h.redis.ops


@pytest.mark.parametrize("spelling", OFF5, ids=OFF5_IDS)
def test_pin_a_switch_off_reads_nothing_and_marks_nothing(h, spelling):
    hs = _need_mod(h)
    _on(h)
    _set(h.mp, SWITCH, spelling)
    h.transport.script = {FEED: _Resp(200, "{}")}
    got = _seq([_adm(h, PAGE), _adm(h, PAGE), _adm(h, CAT_OTHER)], bind=False)
    assert got == [True, True, True], got
    assert _seq([_feed(h), _feed(h)]) == ["{}", "{}"]
    assert [op for op in h.redis.ops if op[1].startswith("host_stop:")] == [], h.redis.ops
    assert getattr(hs, "_CLEAR", {}) == {}, getattr(hs, "_CLEAR", None)
    assert h.logs.hs() == [], h.logs.rows


def test_red_a_a_backward_clock_step_does_not_stretch_a_mark(h):
    _need_mod(h)
    _on(h)
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    h.clock.t = CLOCK0 + 30
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 1, h.redis.ops
    h.clock.t = CLOCK0 - 1  # one second back: the mark is 61 seconds away
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 2, h.redis.ops
    h.clock.t = CLOCK0 - 3600  # an hour back: the new mark is 3,659 seconds away
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 3, h.redis.ops


# ---------------------------------------------------------------------------
# (B) the product-feed path: two checks per pass (before and after the slot)
# ---------------------------------------------------------------------------

def test_red_b_the_feeds_two_checks_read_the_key_once_per_pass(h):
    _need_mod(h)
    _on(h)
    h.transport.script = {FEED: _Resp(200, "{}")}
    assert _seq([_feed(h)]) == ["{}"]
    assert _key_reads(h) == 1, h.redis.ops
    assert _seq([_feed(h), _feed(h)]) == ["{}", "{}"]
    assert _key_reads(h) == 1, h.redis.ops
    assert len(h.transport.calls) == 3, h.transport.calls
    h.clock.t = CLOCK0 + 60
    assert _seq([_feed(h)]) == ["{}"]
    assert _key_reads(h) == 2, h.redis.ops


# ---------------------------------------------------------------------------
# (W) white-box rows: the drops no behaviour shows
# ---------------------------------------------------------------------------

def test_red_w_a_stop_in_memory_wins_over_a_live_clear_mark(h):
    hs = _need_mod(h)
    _on(h)
    clear = _clear_of(h)
    clear[HOST] = CLOCK0 + 30
    clear[SUB] = CLOCK0 + 30
    hs._MEMORY[HOST] = CLOCK0 + DAY
    assert _seq([_adm(h, PAGE), _adm(h, PAGE_SUB)], bind=False) == [False, True]
    assert [_key_reads(h), _key_reads(h, KEY_SUB)] == [0, 0], h.redis.ops


def test_red_w_an_observed_stop_drops_the_clear_mark(h):
    hs = _need_mod(h)
    _on(h)
    _clear_of(h)
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert HOST in _clear_of(h), _clear_of(h)
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    assert HOST not in _clear_of(h), _clear_of(h)
    assert hs._MEMORY.get(HOST) == CLOCK0 + DAY, hs._MEMORY
    assert _seq([_adm(h, PAGE)], bind=False) == [False]
    assert _key_reads(h) == 1, h.redis.ops


def test_red_w_a_stop_found_in_the_key_drops_a_live_clear_mark(h):
    hs = _need_mod(h)
    _on(h)
    _clear_of(h)
    admit = _need(hs, "admit")
    real = hs._read_key
    gates = (threading.Event(), threading.Event())
    entered = []
    lock = threading.Lock()

    def _held_read(host):
        with lock:
            turn = min(len(entered), 1)
            entered.append(host)
        gates[turn].wait(10)
        return real(host)

    h.mp.setattr(hs, "_read_key", _held_read)

    async def flow():
        asks = [asyncio.ensure_future(admit(PAGE)), asyncio.ensure_future(admit(PAGE))]
        try:
            for _ in range(500):
                if entered:
                    break
                await asyncio.sleep(0.01)
            gates[0].set()  # the first read answers: no key, its ask marks the host clear
            done, _pending = await asyncio.wait(asks, timeout=10, return_when=asyncio.FIRST_COMPLETED)
            marked = HOST in _clear_of(h)
            _stop_elsewhere(h)  # the second read answers after a stop landed in the key
        finally:
            for gate in gates:
                gate.set()
        got = await asyncio.gather(*asks)
        return len(done), marked, got

    n_done, marked, got = _run(flow)
    assert (n_done, marked) == (1, True), (n_done, marked)
    assert sorted(got) == [False, True], got
    assert HOST not in _clear_of(h), _clear_of(h)
    assert hs._MEMORY.get(HOST) == CLOCK0 + DAY, hs._MEMORY
    assert _key_reads(h) == 2, h.redis.ops


def test_red_w_no_clear_mark_when_the_recheck_finds_a_stop(h):
    hs = _need_mod(h)
    _on(h)
    _clear_of(h)
    admit = _need(hs, "admit")
    observe = _need(hs, "observe")
    gate = threading.Event()
    entered = []

    def _held_empty_read(host):
        entered.append(host)
        gate.wait(10)
        return None  # this read was answered before the refusal's own write landed

    h.mp.setattr(hs, "_read_key", _held_empty_read)

    async def flow():
        ask = asyncio.ensure_future(admit(PAGE))
        seen = None
        try:
            for _ in range(500):
                if entered:
                    break
                await asyncio.sleep(0.01)
            seen = asyncio.ensure_future(observe(PAGE, 403, {}, "no"))
            for _ in range(500):
                if HOST in hs._MEMORY:
                    break
                await asyncio.sleep(0.01)
            stopped_meanwhile = HOST in hs._MEMORY
        finally:
            gate.set()
        allowed = await asyncio.wait_for(ask, 10)
        if seen is not None:
            await asyncio.wait_for(seen, 10)
        return stopped_meanwhile, allowed

    stopped_meanwhile, allowed = _run(flow)
    assert (stopped_meanwhile, allowed) == (True, False), (stopped_meanwhile, allowed)
    assert HOST not in _clear_of(h), _clear_of(h)
    assert entered == [HOST], entered


# ---------------------------------------------------------------------------
# (U) INC-SH403b-T: one PIN row for each mutant that survived the adversary
# ---------------------------------------------------------------------------

def test_pin_u1_a_held_host_marked_again_at_the_cap_keeps_every_mark(h):
    """U1: at the cap a host ``_CLEAR`` already holds is marked again in place;
    only a host it does not hold clears it."""
    hs = _need_mod(h)
    _on(h)
    _need_b(hs, "_CLEAR_CAP")
    h.mp.setattr(hs, "_CLEAR_CAP", 2)
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    h.clock.t = CLOCK0 + 30
    assert _seq([_adm(h, PAGE_SUB)], bind=False) == [True]
    assert _clear_of(h) == {HOST: CLOCK0 + 60, SUB: CLOCK0 + 90}, _clear_of(h)
    h.clock.t = CLOCK0 + 60  # the host's mark has run out; the memory is at the cap
    assert _seq([_adm(h, PAGE), _adm(h, PAGE_SUB)], bind=False) == [True, True]
    assert _clear_of(h) == {HOST: CLOCK0 + 120, SUB: CLOCK0 + 90}, _clear_of(h)
    assert [_key_reads(h), _key_reads(h, KEY_SUB)] == [2, 1], h.redis.ops
    assert _seq([_adm(h, PAGE_THIRD)], bind=False) == [True]
    assert _clear_of(h) == {THIRD: CLOCK0 + 120}, _clear_of(h)


@pytest.mark.parametrize("raw", [str(CLOCK0 - 1), "NaN"], ids=["expired_deadline", "nan"])
def test_pin_u2_a_key_with_no_live_stop_is_read_once_a_minute(h, raw):
    """U2: an expired deadline or a value that is not a finite number marks the
    host clear, as a missing key does."""
    _need_mod(h)
    _on(h)
    h.redis.data[KEY] = [raw, CLOCK0 + 3600]
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    h.clock.t = CLOCK0 + 59
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 1, h.redis.ops
    h.clock.t = CLOCK0 + 60
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 2, h.redis.ops
    assert h.logs.hs() == [], h.logs.rows


_LOCKED = ("_MEMORY", "_CLEAR", "_UNBOUND_SKIPS")
_LOCK = "_MEMORY_LOCK"
_RUNS_LATER = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.GeneratorExp)


def _takes_the_lock(node):
    """True iff ``node`` is a ``with`` one of whose items is the bare lock (no ``as``)."""
    return isinstance(node, ast.With) and any(
        isinstance(item.context_expr, ast.Name) and item.context_expr.id == _LOCK
        and item.optional_vars is None for item in node.items)


def _inside_the_lock(node, parents):
    """True iff ``node`` sits in the body of a ``with`` that takes the lock, with
    no def, lambda, class or generator expression between (each runs later)."""
    child, up = node, parents.get(node)
    while up is not None and not isinstance(up, _RUNS_LATER):
        if _takes_the_lock(up) and any(stmt is child for stmt in up.body):
            return True
        child, up = up, parents.get(up)
    return False


def _a_plain_touch(node, parent):
    """True iff the touch is a subscript, a method or attribute, ``in``, ``len``,
    or the name itself assigned or deleted: nothing that hands the dict on."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return True
    if isinstance(parent, (ast.Subscript, ast.Attribute)):
        return parent.value is node
    if isinstance(parent, ast.Compare):
        return any(c is node and isinstance(op, (ast.In, ast.NotIn))
                   for op, c in zip(parent.ops, parent.comparators, strict=True))
    return (isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name)
            and parent.func.id == "len" and parent.args == [node] and not parent.keywords)


def _lock_findings(source):
    """(findings, the names touched under the lock) for one module's source. A
    touch of _MEMORY or _CLEAR is a name, or an attribute, so spelled anywhere
    but its first module-level binding (the definition): it must be inside the
    lock and plain. _MEMORY_LOCK must be bound to ``threading.Lock()`` and used
    only as a plain ``with`` item; an import of any of the three is a finding."""
    tree = ast.parse(source)
    parents = {kid: node for node in ast.walk(tree) for kid in ast.iter_child_nodes(node)}
    defined = {}
    for stmt in tree.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            for target in getattr(stmt, "targets", [getattr(stmt, "target", None)]):
                if isinstance(target, ast.Name):
                    defined.setdefault(target.id, (target, stmt.value))
    findings, held = [], set()
    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.name in _LOCKED + (_LOCK,):
            findings.append("line %d: %s imported" % (node.lineno, node.name))
            continue
        name = node.id if isinstance(node, ast.Name) else getattr(node, "attr", None)
        if name not in _LOCKED + (_LOCK,) or defined.get(name, (None,))[0] is node:
            continue
        parent = parents.get(node)
        if name == _LOCK:
            if not (isinstance(parent, ast.withitem) and parent.context_expr is node
                    and parent.optional_vars is None):
                findings.append("line %d: %s used outside a plain with" % (node.lineno, name))
        elif not _inside_the_lock(node, parents):
            findings.append("line %d: %s outside the lock" % (node.lineno, name))
        elif not _a_plain_touch(node, parent):
            findings.append("line %d: %s handed on (alias, return, argument)" % (node.lineno, name))
        else:
            held.add(name)
    lock = defined.get(_LOCK, (None, None))[1]
    if lock is None or ast.unparse(lock) != "threading.Lock()":
        findings.append("%s is not threading.Lock()" % _LOCK)
    return findings, held


_U3_DEFINITIONS = "import threading\n_MEMORY = {}\n_CLEAR = {}\n_MEMORY_LOCK = threading.Lock()\n"
_U3_PLAIN = ["with _MEMORY_LOCK:", "    return _CLEAR.pop(host, None)"]
_U3_TRICKS = {  # the reader must see each one; the plain hold above is clean
    "a def in the with": ["with _MEMORY_LOCK:", "    def later():", "        _CLEAR.pop(host, None)"],
    "a lambda in the with": ["with _MEMORY_LOCK:", "    later = lambda: _CLEAR.pop(host, None)"],
    "a generator in the with": ["with _MEMORY_LOCK:", "    later = (x for x in hosts if x in _CLEAR)"],
    "an alias made outside": ["m = _CLEAR", "with _MEMORY_LOCK:", "    m.pop(host, None)"],
    "an alias made inside": ["with _MEMORY_LOCK:", "    m = _CLEAR", "m.pop(host, None)"],
    "another lock": ["with _OTHER_LOCK:", "    _CLEAR.pop(host, None)"],
    "the lock let go inside": ["with _MEMORY_LOCK:", "    _MEMORY_LOCK.release()",
                               "    _CLEAR.pop(host, None)"],
    "the lock bound to a name": ["with _MEMORY_LOCK as held:", "    _CLEAR.pop(host, None)"],
    "the module's attribute": ["sys.modules[__name__]._CLEAR.pop(host, None)"],
    "an import of the name": ["from app.services.host_stop import _CLEAR as c", "c.pop(host, None)"],
}


def _u3_module(body, lock="threading.Lock()"):
    """The three definitions (the lock as given) and one function made of ``body``."""
    head = _U3_DEFINITIONS.replace("threading.Lock()", lock)
    return head + "def f(host, hosts):\n" + "".join("    %s\n" % line for line in body)


def test_pin_u3_every_touch_of_the_two_memories_holds_the_lock(h):
    """U3: every read or write of ``_MEMORY``, ``_CLEAR`` and ``_UNBOUND_SKIPS`` in
    host_stop.py (a subscript, a method, ``in``, ``len``, the name assigned or
    deleted) sits in
    the body of a ``with _MEMORY_LOCK:`` of its own function, the module-level
    definitions aside. A def, lambda, class or generator expression in that
    body does not count as inside (it runs later); an alias (``m = _CLEAR``),
    a return, or the dict handed to a call other than ``len`` is a finding even
    inside; the lock is ``threading.Lock()`` and appears only as a plain
    ``with`` item. The reader is first proved on small modules (_U3_TRICKS).
    OUT OF REACH: a name the code spells as a string
    (``getattr(sys.modules[__name__], "_CLEAR")``, ``globals()["_CLEAR"]``), an
    access from another module, a bound method or live view handed out of the
    hold (``pop = _CLEAR.pop``, ``_CLEAR.items()`` read after it, a timer holding
    ``_CLEAR.clear``), the lock name shadowed by a parameter or an ``import ... as``,
    a second name bound to the same dict at its definition, and one hold split in
    two (each touch held, the one-hold atomicity of a helper lost)."""
    hs = _need_mod(h)
    assert _lock_findings(_u3_module(_U3_PLAIN)) == ([], {"_CLEAR"})
    unseen = [name for name, body in _U3_TRICKS.items() if not _lock_findings(_u3_module(body))[0]]
    assert unseen == [], unseen
    assert _lock_findings(_u3_module(_U3_PLAIN, lock="contextlib.nullcontext()"))[0] != []
    findings, held = _lock_findings(Path(hs.__file__).read_text(encoding="utf-8"))
    assert findings == [], findings
    assert held == set(_LOCKED), held


def test_pin_u4_a_read_fault_marks_from_the_clock_before_the_read(h):
    """U4: a fault's mark counts from admit's clock before the read (as an
    answer's does), not from when the read raised."""
    hs = _need_mod(h)
    _on(h)
    tries = []

    def _late_fault(host):
        tries.append(host)
        if len(tries) == 1:
            h.clock.t = CLOCK0 + 45  # the read raises 45 seconds after admit took its clock
        raise SyntheticCacheError("synthetic read fault")

    h.mp.setattr(hs, "_read_key", _late_fault)
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    h.clock.t = CLOCK0 + 59
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert tries == [HOST], tries
    h.clock.t = CLOCK0 + 61
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert tries == [HOST, HOST], tries  # a mark from when the read raised would last to +105
    assert h.logs.hs() == [], h.logs.rows


def test_pin_u5_a_half_second_step_back_reads_the_key_again(h):
    """U5: a mark counts only while ``until - now <= CLEAR_SECONDS``, to the
    fraction of a second."""
    _need_mod(h)
    _on(h)
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    h.clock.t = CLOCK0 + 0.5
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 1, h.redis.ops
    h.clock.t = CLOCK0 - 0.5  # half a second back: the mark is 60.5 seconds away
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert _key_reads(h) == 2, h.redis.ops
    assert h.logs.hs() == [], h.logs.rows
