"""INC-BRK-1 (ENABLE_ANTHROPIC_PROBE_OUTCOME, default OFF, read per call in the admission step).

After a pause the anthropic breaker admits one test call, the half-open probe. The admission step has a
time limit for its cache calls. When it runs out, the call is still dispatched (fail-open), and with the
switch ON its outcome is recorded like any probe's: a success closes the breaker, a failure opens it
again. With the switch OFF nothing changes.

RED = fails at main c6c681bb on an AssertionError only, with the switch ON. PIN = green at main and at
head. Hermetic: the s06 router harness (fake anthropic SDK, fake cache, no network, no .env). The fake
cache is slow here: every call sleeps `delay` seconds, the model answers after one second, and the two
calls of a row run in one event loop, as they do in the app.
"""
import asyncio
import json
import time

import pytest

from tests.test_s81_s06_anthropic_router import (
    ANTH,
    DispatchRec,
    RedisFake,
    APIConnectionError,
    _base_dispatch_kwargs,
    _cache_in_time,
    _capture,
    _knobs,
    _open_state,
    _route,
    _router,
    _run,
    _s06_env,  # noqa: F401  (the autouse fixture: flags cleared, the fake SDK installed)
    _sym,
    abs_,
    c_msg,
    consent,  # noqa: F401  (the consent recorder fixture)
)

FLAG = "ENABLE_ANTHROPIC_PROBE_OUTCOME"
KEY = abs_._circuit_key("anthropic")


class _SlowRedis(RedisFake):
    """The s06 fake cache with a delay on every call, not only on the reads. `tail` delays the two last calls of
    an admission step (the expiry and the write) on their own: the first step then takes far longer than its time
    limit and the second one, which makes neither call, far less, so a busy machine cannot tip the result."""

    tail = None

    def set(self, key, value, *a, **k):
        time.sleep(self.delay if self.tail is None else self.tail)
        return super().set(key, value, *a, **k)

    def incr(self, key, *a, **k):
        time.sleep(self.delay)
        return super().incr(key, *a, **k)

    def expire(self, *a, **k):
        time.sleep(self.delay if self.tail is None else self.tail)
        return True


@pytest.fixture
def slow(monkeypatch, consent):  # noqa: F811
    _knobs(monkeypatch)
    consent.set(3)
    monkeypatch.setenv("ENABLE_ANTHROPIC_TEXT", "true")
    redis = _SlowRedis(monkeypatch)
    redis.data[KEY] = _open_state(abs_.CB_RECOVERY_TIMEOUT + 5)

    async def _answer(kw):
        await asyncio.sleep(1.0)
        return c_msg()

    ANTH.default = _answer
    return redis


def _switch(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, value)


def _call():
    return _capture(_route("parse", DispatchRec(), **_base_dispatch_kwargs("parse")))


def _calls(n=2):
    """n calls one after the other in one event loop: their statuses."""

    async def _go():
        return [(await _call())[0] for _ in range(n)]

    return _run(_go())


def _state(redis):
    return json.loads(redis.data[KEY])["state"]


# ---------------------------------------------------------------------------
# RED: 3
# ---------------------------------------------------------------------------
def test_red_the_call_after_a_slow_admission_is_admitted(monkeypatch, slow):
    _switch(monkeypatch, "true")
    slow.delay = 0.17
    assert _calls(2) == ["ok", "ok"]


def test_red_the_breaker_closes_after_a_slow_admission(monkeypatch, slow):
    _switch(monkeypatch, "true")
    slow.delay = 0.17
    assert _calls(1) == ["ok"]
    assert _state(slow) == abs_.CB_CLOSED


def test_red_the_breaker_closes_with_an_even_slower_cache(monkeypatch, slow):
    _switch(monkeypatch, "true")
    slow.delay = 0.45
    assert _calls(2) == ["ok", "ok"]
    assert _state(slow) == abs_.CB_CLOSED


# ---------------------------------------------------------------------------
# PINS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value", [None, "false", " Off ", "0", "garbage"])
def test_pin_switch_off_is_today(monkeypatch, slow, value):
    """Off: today's behaviour, byte for byte."""
    _switch(monkeypatch, value)
    slow.delay, slow.tail = 0.05, 0.6
    assert _calls(2) == ["ok", "raised"]
    assert _state(slow) == abs_.CB_HALF_OPEN


@pytest.mark.parametrize("value", [None, "true"])
def test_pin_a_fast_cache_is_today(monkeypatch, slow, value):
    _cache_in_time(monkeypatch)
    _switch(monkeypatch, value)
    assert _calls(2) == ["ok", "ok"]
    assert _state(slow) == abs_.CB_CLOSED


@pytest.mark.parametrize("value", [None, "true"])
def test_pin_a_failing_call_after_a_slow_admission_opens_the_breaker(monkeypatch, slow, value):
    """The failure counts in both states of the switch: the breaker opens again and refuses the next call."""
    _switch(monkeypatch, value)
    slow.delay = 0.17

    async def _fails(kw):
        await asyncio.sleep(1.0)
        raise APIConnectionError("synthetic")

    ANTH.default = _fails
    assert _calls(2) == ["raised", "raised"]
    assert len(ANTH.calls) == 1, "the second call was not refused before the dispatch"
    assert _state(slow) == abs_.CB_OPEN


@pytest.mark.parametrize("value", [None, "true"])
def test_pin_only_the_anthropic_key_is_read(monkeypatch, slow, value):
    _switch(monkeypatch, value)
    slow.delay = 0.17
    _calls(2)
    assert not [k for k in slow.gets if "openai" in str(k)]


def test_pin_the_switch_is_read_in_the_admission_step_only(monkeypatch, slow):
    """A call with the breaker closed, or inside the cooldown, never reads the switch."""
    _cache_in_time(monkeypatch)
    import app.services.llm_router as router

    read = []
    real = router._on
    monkeypatch.setattr(router, "_on", lambda name: (read.append(name), real(name))[1])
    slow.data[KEY] = json.dumps({"state": abs_.CB_CLOSED, "failure_count": 0})
    assert _calls(1) == ["ok"]
    slow.data[KEY] = _open_state(5)
    _router()._reset_router_state()
    assert _calls(1) == ["raised"]
    assert FLAG not in read


# ---------------------------------------------------------------------------
# NEW with the change
# ---------------------------------------------------------------------------
def test_new_a_cancelled_call_hands_the_half_open_slot_back(monkeypatch, slow):
    """The step that ran out of time may hold the slot: a cancelled call gives it back, so the next one can probe."""
    _switch(monkeypatch, "true")
    slow.delay = 0.17

    async def _hang(kw):
        await asyncio.sleep(30)

    async def _answer(kw):
        return c_msg()

    async def _go():
        ANTH.default = _hang
        task = asyncio.ensure_future(_call())
        for _ in range(300):
            await asyncio.sleep(0.02)
            if ANTH.calls:
                break
        await asyncio.sleep(1.0)  # the slow admission step ends in its thread
        task.cancel()
        first = (await task)[0]
        ANTH.default = _answer
        return first, (await _call())[0]

    assert _run(_go()) == ("raised", "ok")
