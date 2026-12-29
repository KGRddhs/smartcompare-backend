"""Shared test configuration — loads .env before any test modules import."""
import asyncio
import gc
import itertools
import os

import pytest
from dotenv import load_dotenv

from tests._env_safety import (
    LIVE_TIER_MARKERS,
    install_dotenv_guard,
    live_mode_enabled,
    live_tier_skip_reason,
    neutralize_credentials,
)

load_dotenv(override=True)

# Issue #48 — the default tier must not carry production credentials.
# `.env` is still loaded (feature flags and tuning knobs come from it), but the
# credential and production-endpoint names are stripped immediately afterwards
# unless the caller opted in with LIVE=1. This has to happen at MODULE scope,
# not in a fixture: `app.main` (init_sentry) and `cache_service` (module-level
# Upstash client) are imported during collection, long before any fixture runs.
# The dotenv guard re-applies it after the `load_dotenv(override=True)` calls
# that app/main.py:11, extraction_service.py:5 and url_extraction_service.py:6
# make at their own import time. See tests/_env_safety.py for the full rationale
# and tests/test_conftest_env_safety.py for the guarantee.
neutralize_credentials()
install_dotenv_guard()

# Issue #184 (netguard 04c) -- the process-wide network guard, installed HERE at
# import time: after the credential neutralisation above and before any `app.*`
# import. Every non-loopback socket / curl_cffi attempt raises NetworkBlocked (an
# OSError) and is counted per test; `allow_network` lifts it for one test; LIVE=1
# leaves it uninstalled. `tests/_hermeticity.py` is the teardown sentinel for
# #183/#185/#186. See those modules and scripts/netguard_ratchet.py.
pytest.register_assert_rewrite("tests._netguard", "tests._hermeticity")
from tests import _netguard  # noqa: E402

_netguard.install()
pytest_plugins = ("tests._netguard", "tests._hermeticity")

# Enable cohort personalization for unit tests so the extraction prompt-block
# tests exercise the injection path. Tests that need the default-off behaviour
# (e.g. test_default_flag_state_is_false) call `monkeypatch.delenv()` per-test.
# Production absence of the var leaves the feature OFF (per design 6.6).
os.environ.setdefault("ENABLE_COHORT_PERSONALIZATION", "true")
# Likewise enable the referral system for unit tests so the route tests
# don't have to monkey-patch every test. test_referral_feature_flag.py
# uses monkeypatch to verify both states. Production absence keeps the
# feature OFF until Ahmed flips it on Railway during canary (plan Q8.3).
os.environ.setdefault("ENABLE_REFERRAL_SYSTEM", "true")


# Disable the slowapi rate limiter ONLY for unit-test modules that call route
# functions directly with MagicMock requests. Production rate limiting,
# TestClient-driven security regression tests, and the dedicated rate-limit
# tests in tests/test_security_middleware.py + tests/test_security_regression.py
# all keep the limiter enabled.
_RATE_LIMITER_BYPASS_TEST_FILES = (
    "test_auth_demographics.py",
    "test_attribution_endpoint.py",
    # W0-1 (SESSION 65): drives POST /api/v1/url/compare through the real ASGI
    # app on the test's own loop to measure event-loop stalls; the process-wide
    # in-memory 10/min bucket must not turn a heartbeat measurement into a 429.
    "test_url_validator_offloop.py",
)


# Issue #48 — keep the marker tiers honest under the credential sanitizer.
# live_unit / live_db / integration tests exist to exercise REAL services. With
# the credentials stripped they would either fail with a confusing 401 or — the
# dangerous case — pass without touching anything live. Skipping them with a
# reason that names the opt-in is the same posture the live_db suites already
# take for themselves (`pytest.skip("Supabase env vars not configured ...")`),
# just applied uniformly. Under LIVE=1 this is a no-op and every tier runs.
# `bench` is intentionally excluded: it has its own BENCH=1 / RUN_LIVE_BENCH=1
# gate and targets a hardcoded URL rather than credentials.
def pytest_collection_modifyitems(config, items):
    """Skip live-tier tests when the LIVE opt-in restoring credentials is off."""
    if live_mode_enabled():
        return
    skip_marker = pytest.mark.skip(reason=live_tier_skip_reason())
    for item in items:
        if any(item.get_closest_marker(name) for name in LIVE_TIER_MARKERS):
            item.add_marker(skip_marker)


# TIME-ROOM -- GitHub runs the whole suite in ONE process, and a full pass of Python's
# garbage collector walks every object that stands in it. With the 43,000 collected tests
# that holds the process for about half a second (0.40 to 0.46 s on a fast PC, longer on a
# public runner and longer as the reports pile up), and a row with a real-time limit goes
# red when such a pass falls into it. So what stands after the collection and after every
# tenth test file is set aside: a pass then walks only what came since. Not after every
# file: the open event loop that _ensure_event_loop_present leaves is set aside with the
# rest, and then nobody closes it.
_FILES_RUN = itertools.count(1)


def _set_aside_what_stands():
    gc.collect()
    gc.freeze()


def pytest_collection_finish(session):
    _set_aside_what_stands()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    result = yield
    if nextitem is not None and nextitem.path != item.path:
        if next(_FILES_RUN) % 10 == 0:
            _set_aside_what_stands()
    return result


@pytest.fixture(autouse=True)
def _scoped_rate_limiter_bypass(request):
    """Disable slowapi limiter only for direct-call MagicMock test modules."""
    file_name = os.path.basename(str(getattr(request.node, "fspath", "")))
    if file_name not in _RATE_LIMITER_BYPASS_TEST_FILES:
        yield
        return
    from app.middleware.rate_limiter import limiter as _limiter

    prior = _limiter.enabled
    _limiter.enabled = False
    try:
        yield
    finally:
        _limiter.enabled = prior


# B0-C Item 4 — pain_workflow_loader lru_cache reset.
# Architectural + security audit: app/services/pain_workflow_loader.py uses
# @lru_cache(maxsize=1) on _load_pain_priors / _load_style_priors. Tests in
# test_pain_workflow_loader_edges.py monkeypatch.setattr(pwl, "_PAIN_FILE", fake)
# but the lru_cache survives across teardown — once a test warms the cache
# with a missing/corrupt-file None, subsequent tests in OTHER files that
# touch the verdict-prompt injection path (test_verdict_prompt_pain_workflow_injection.py,
# extraction_service prompt builder) see None instead of the real priors and
# the prompt-injection assertions fail.
#
# Fix: autouse fixture clears both lru_caches BEFORE every test. Cost is
# trivial (a single dict reset, no I/O), but the alternative is per-test
# manual pwl.reset_cache() calls in 6+ test files which keep drifting back
# into broken state.
@pytest.fixture(autouse=True)
def _reset_pain_workflow_cache():
    """Clear pain_workflow_loader lru_caches before each test to prevent
    collection-order pollution from monkeypatched _PAIN_FILE / _STYLE_FILE."""
    try:
        from app.services import pain_workflow_loader as pwl
    except Exception:  # pragma: no cover — defensive import
        yield
        return
    pwl.reset_cache()
    yield


# S2 I2.1 — same posture for the verdict_exemplar_loader lru_cache. Tests that
# monkeypatch _EXEMPLAR_FILE leave a populated cache behind; without a reset
# the verdict-prompt exemplar-injection assertions read a stale file.
@pytest.fixture(autouse=True)
def _reset_verdict_exemplar_cache():
    """Clear verdict_exemplar_loader lru_cache before each test."""
    try:
        from app.services import verdict_exemplar_loader as vel
    except Exception:  # pragma: no cover — defensive import
        yield
        return
    vel.reset_cache()
    yield


# Wave-2 B1.0 — VariantDescriptor memo-staleness guard.
# price_service._extract_variant_descriptor_cached is an lru_cache keyed
# (text, category, brand, gate). Phase-B tests monkeypatch the module-level
# token sets (_SUPPLEMENT_TYPE_TOKENS, _MAKEUP_FINISH_TOKENS, ...) that the
# builder reads — a descriptor memoized BEFORE the patch would serve stale
# axis fields to a test that patched them (and vice versa on teardown).
# Clear the memo before every test. Import-guarded so it no-ops on any
# branch/worktree where the descriptor is absent.
@pytest.fixture(autouse=True)
def _reset_variant_descriptor_memo():
    """Clear the VariantDescriptor lru before each test so monkeypatched
    token sets never see a stale memoized descriptor."""
    try:
        from app.services.price_service import (
            _extract_variant_descriptor_cached,
        )
    except Exception:  # pragma: no cover — defensive import
        yield
        return
    _extract_variant_descriptor_cached.cache_clear()
    yield


# #60 — serper budget-gate memo reset.
# serper_service._serper_budget_ok() memoises its answer for ~60s so the six
# entry points don't each pay a BLOCKING Upstash round trip on the event loop.
# That memo is a module global and would otherwise leak ACROSS tests: a suite
# that pins the gate closed would be served a stale "open" from whatever ran
# before it (and vice versa), turning every gate assertion into a
# collection-order coin flip. Clear it before each test.
#
# This also covers the suites that merely CALL a serper entry point
# (test_cascade_parallel.py, test_tier2_spec_fallback.py,
# test_review_source_consult.py): with the gate default-INERT they never reach
# Redis at all, and with the memo cleared they can never inherit a decision.
@pytest.fixture(autouse=True)
def _reset_serper_budget_gate_memo(monkeypatch):
    """Clear serper_service's memoised budget-gate decision before each test, and
    make sure no test inherits an ARMED gate from the operator's real .env.

    conftest does `load_dotenv(override=True)` and .env carries live Upstash
    credentials, so a `SERPER_LIFETIME_LIMIT` that happened to be set there
    would make every serper-touching suite consult the LIVE lifetime counter —
    the whole suite would go green or red depending on today's Serper burn.
    Tests that want the gate armed declare a ceiling themselves."""
    monkeypatch.delenv("SERPER_LIFETIME_LIMIT", raising=False)
    try:
        from app.services import serper_service
    except Exception:  # pragma: no cover — defensive import
        yield
        return
    serper_service.reset_serper_budget_cache()
    serper_service._reset_serper_key_state_memo()  # S78-SM
    yield


# MON1 LLM-CREDENTIAL-HEALTH -- the per-process credential state and the Serper
# key-pool state appear on /health once an outcome is recorded. A test that raises a
# real AuthenticationError through a chokepoint (or makes a multi-key Serper
# selection) would otherwise leave `llm_credential` / `serper_keys` on every later
# /health body and redden the superset pins order-dependently (the P73 class).
# Reset both before each test; import-guarded like the fixture above.
@pytest.fixture(autouse=True)
def _reset_credential_health_state():
    try:
        from app.services import llm_credential_health, serper_service
    except Exception:  # pragma: no cover -- defensive import
        yield
        return
    llm_credential_health._reset_credential_health_state()
    serper_service._reset_serper_keys_state()
    yield


# INC-T0 CONFTEST-BREAKER-RESET (S96-FIX, H2R-14) -- the LLM spend breaker's process
# state ("ran", the fail-open counter: /health `llm_spend*`) and the Anthropic router's
# latch (/health `anthropic_breaker`) survive a test's env restore. A test that walks
# ENABLE_LLM_SPEND_BREAKER or an ENABLE_ANTHROPIC_* role flag ON would leak those keys
# into a later file's /health body in CI's one alphabetical process (the #418 CI red,
# P2R-39). Reset both AFTER every test; import-guarded like the fixture above.
# tests/test_inc_t0_conftest_breaker_reset.py pins it.
@pytest.fixture(autouse=True)
def _reset_llm_process_latches():
    yield
    try:
        from app.services import llm_router, llm_spend_breaker
    except Exception:  # pragma: no cover -- defensive import
        return
    llm_spend_breaker._reset_spend_breaker_state()
    llm_router._reset_router_state()


# B3 (test-infra hygiene) — event-loop pollution guard.
# Several sync tests still drive coroutines via the deprecated
# `asyncio.get_event_loop().run_until_complete(...)` (e.g.
# test_pharmacy_jsonld.py, test_share_routes.py). On Python 3.12 `get_event_loop()`
# raises `RuntimeError: There is no current event loop in thread 'MainThread'`
# when the thread has no current loop set. pytest-asyncio (strict mode) closes
# its per-test loop and detaches it during teardown, so a `@pytest.mark.asyncio`
# test running EARLIER in the suite leaves the MainThread loop-less — the next
# sync `get_event_loop()` caller then errors in-suite while passing alone
# (the documented "downstream files fail in-suite but pass alone" symptom; the
# plan's SUPABASE_URL framing was an approximate diagnosis — the real polluter is
# the detached event loop, not a popped env var).
#
# Fix: an autouse fixture that, in TEARDOWN, guarantees the MainThread has a
# fresh, open event loop installed for the NEXT test. Runs after yield so it
# never fights pytest-asyncio's own per-test loop setup for the CURRENT test.
@pytest.fixture(autouse=True)
def _ensure_event_loop_present():
    """Leave a usable current event loop on the thread after each test so the
    next sync `asyncio.get_event_loop()` caller doesn't hit RuntimeError."""
    yield
    try:
        loop = asyncio.get_event_loop_policy().get_event_loop()
        if loop.is_closed():
            raise RuntimeError("closed")
    except RuntimeError:
        # No current loop, or it was closed/detached by pytest-asyncio teardown.
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)


# B3 (test-infra hygiene) — slowapi limiter window reset.
# The route-level slowapi limiter (`app.middleware.rate_limiter.limiter`) uses
# in-memory MemoryStorage. TestClient-driven tests across MANY files hit the same
# rate-limited routes (e.g. /auth/register at 10/min, /referrals/*), and the
# in-memory window counts ACCUMULATE across files within one process. A late test
# (e.g. test_referral_must_fixes.py::test_register_link_failure_does_not_break_signup)
# then trips a 429 purely because earlier files already spent the window — a
# cross-file flake that passes when the file is run alone.
#
# Fix: reset the limiter's storage before each test so every test starts with a
# clean window. `limiter.reset()` clears MemoryStorage (verified no-raise on
# memory backend). This complements `_scoped_rate_limiter_bypass` (which only
# DISABLES the limiter for two direct-call MagicMock files) — tests that
# intentionally assert 429 behaviour still get a fresh window to fill from zero.
@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Clear the slowapi limiter's in-memory window storage before each test to
    prevent cross-file 429 accumulation."""
    try:
        from app.middleware.rate_limiter import limiter as _limiter
        _limiter.reset()
    except Exception:  # pragma: no cover — defensive (e.g. storage not memory)
        pass
    yield
