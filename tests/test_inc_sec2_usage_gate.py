"""INC-SEC-2 USAGE-GATE: frozen RED and PIN rows.

Two switches, default OFF, read per call, and one knob:

* ENABLE_STRICT_ENTITLEMENT_READ: the usage gate reads the account row with one
  checked .limit(1) read. An empty read answers the retryable 503 TIMEOUT
  envelope before any credit is taken. A failed read applies the free daily and
  monthly limits through the existing atomic consume; a compare those limits
  (or the attempt cap) refuse while the read fails answers the same 503
  envelope, its credit given back and no attempt counted. Each reason logs one
  fixed ENTITLEMENT_READ_FAILED line at ERROR per 60-second window of the
  monotonic clock (usage_service.time), the rest WARNING.
* ENABLE_COMPARE_ATTEMPT_CAP: every compare admitted by the credit gate counts
  one attempt for the usage day (one Lua EVAL of COMPARE_ATTEMPT_SCRIPT on
  usage:attempts:<user id>:<day>, never lowered by a refund). At the cap (the
  tier's daily allowance times the factor; tester size for the allow-list) the
  existing 429 USAGE_LIMIT with reason attempt_limit, the credit just taken is
  refunded, and /usage/status reports the daily allowance as used.
* COMPARE_ATTEMPT_FACTOR: default 3, clamped 1..10, read per call.

RED rows fail at base on an assertion only (a new name is read through getattr
and asserted first): A01-A05, A04b, A07-A10, B00-B17, B10b, C01-C05, H01-H04.
PIN rows are green at base and head: P01-P04, P06, P08-P13.

Hermetic: Redis and Supabase are in-file fakes, no network, no credential
value; every id is a fresh uuid per test.
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import hmac
import json
import logging
import time as _time_module
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError

import app.main as app_main  # before any other app module: the dotenv guard (load_dotenv at import)
from app.api import image_routes, text_routes, url_routes
from app.api.auth_routes import get_current_user, get_optional_user
from app.services import (
    content_safety_service,
    extraction_service,
    feedback_service,
    url_extraction_service,
    usage_service as us,
)
from app.services import structured_comparison_service as scs
from app.utils import request_context as rc

# ---------------------------------------------------------------------------
# names and synthetic values
# ---------------------------------------------------------------------------
SWITCH_A = "ENABLE_STRICT_ENTITLEMENT_READ"
SWITCH_B = "ENABLE_COMPARE_ATTEMPT_CAP"
FACTOR_ENV = "COMPARE_ATTEMPT_FACTOR"
METER_ENV = "ENABLE_PAID_ROUTE_METERING"
U13_ENV = "ENABLE_COMPARE_AUTH_REQUIRED"
QUOTA_ENV = "ENABLE_DEVICE_DAILY_QUOTA"
RIYADH_ENV = "ENABLE_RIYADH_RESET"
CTX_ENV = "ENABLE_REQUEST_CONTEXT_HEADERS"
PEPPER_ENV = "DEVICE_KEY_PEPPER"
EXEMPT_ENV = "DEVICE_QUOTA_EXEMPT_USER_IDS"
ADMIN_ENV_NAME = "ADMIN_API_KEY"
OFFLOOP_ENV = "ENABLE_USAGE_PATH_OFFLOOP"

CLEAN_NAMES = (
    SWITCH_A, SWITCH_B, FACTOR_ENV,
    U13_ENV, METER_ENV, QUOTA_ENV, RIYADH_ENV, CTX_ENV, PEPPER_ENV, EXEMPT_ENV,
    ADMIN_ENV_NAME,
    "ENABLE_LLM_SPEND_BREAKER", "ENABLE_ANON_USAGE_GATE", "ENABLE_FRAGRANCE_ONLY_GATE",
    "ENABLE_STRICT_OPTIONAL_AUTH", "ENABLE_CONSENT_REQUIRED", "ENABLE_CONSENT_PERSIST",
    "ENABLE_ASYNC_REDIS_OFFLOAD", "ENABLE_SYNC_DB_OFFLOAD", "ENABLE_USAGE_PATH_OFFLOOP",
    "ENABLE_PRICE_PATH_REDIS_OFFLOOP", "ENABLE_SUPABASE_CLIENT_REUSE",
    "ENABLE_URL_MODE_V2", "ENABLE_URL_LINK_RESULT", "ENABLE_COMPARISON_ID_ECHO",
    "ENABLE_SEARCH_LOG_TRUTH", "ENABLE_SEARCH_LOG_SYNTHETIC_MARKER",
    "ENABLE_RESULT_STATUS_METADATA", "ENABLE_PREVERDICT_DISCONNECT_ABORT",
    "ENABLE_FULL_STREAM_DEADLINE", "ENABLE_RESULT_GATE", "ENABLE_PRODUCT_RESOLVER",
    "ENABLE_KB_FIRST_SERVE", "ENABLE_PRICE_NOT_LOST", "ENABLE_CAMERA_FAILURE_ENVELOPE",
    "ENABLE_COMPARE_RUN_LEDGER", "ENABLE_PROXY_AWARE_RATELIMIT", "ENABLE_VISION_IDENTITY_V2",
    "ENABLE_ANTHROPIC_TEXT", "ENABLE_ANTHROPIC_VISION", "ENABLE_ANTHROPIC_VERDICT",
    "ENABLE_ANTHROPIC_CRITIC", "ENABLE_ANTHROPIC_MODERATION", "ENABLE_SONNET_ESCALATION",
    "ENABLE_OPENAI_PRE_V3",
)

US_LOGGER = "app.services.usage_service"
ATTEMPT_TAG = "[USAGE-ATTEMPTS]"
ENTITLEMENT_WORD = "ENTITLEMENT_READ_FAILED"
LINE_NO_ROW = "ENTITLEMENT_READ_FAILED site=usage_gate reason=no_row"
LINE_READ_ERROR = "ENTITLEMENT_READ_FAILED site=usage_gate reason=read_error type=%s"
LINE_REFUSED_FREE = "[USAGE-ATTEMPTS] refused tier=free"
LINE_FALLBACK = "[USAGE-ATTEMPTS] store fallback type=%s"
LINE_FALLBACK_FULL = "[USAGE-ATTEMPTS] store fallback full"
FALLBACK_BOUND_NAME = "_ATTEMPT_FALLBACK_MAX_ENTRIES"

SESSION_VALUE = "sec2-synthetic-session"
PEPPER_VALUE = "sec2" + "-pepper-" + "synthetic"
FP = "a" * 64
TIMEOUT_TEXT = scs.TIMEOUT_FRIENDLY_MESSAGE
ATTEMPT_ERROR = "Comparison limit reached (attempt_limit)"
FAIL_TEXT = "sec2 probe timeout"

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
TN = datetime(2026, 12, 1, 21, 30, 0, tzinfo=UTC)
DAY0 = "2026-12-01"
DAY_RIYADH_TN = "2026-12-02"
MONTH0 = "2026-12"
EXPIREAT_T0 = 1796173200  # next UTC reset after T0 (2026-12-02T00:00Z) + 3600
EXPIREAT_TN_RIYADH = 1796248800  # next Riyadh reset after TN (2026-12-02T21:00Z) + 3600

# The attempt script of spec V2 section 3 B2, LF-joined, no trailing LF (the
# S81-09 script-literal form).
ATTEMPT_SCRIPT_LINES = (
    "local n = tonumber(redis.call('GET', KEYS[1]) or '0')",
    "if n >= tonumber(ARGV[1]) then return {1, n} end",
    "n = redis.call('INCR', KEYS[1])",
    "redis.call('EXPIREAT', KEYS[1], ARGV[2])",
    "return {0, n}",
)
EXPECTED_ATTEMPT_SCRIPT = "\n".join(ATTEMPT_SCRIPT_LINES)

_UNSET = object()

# The base /usage/status body of caller F (free, lifetime 7, daily 0, monthly 4).
BASE_F_STATUS = {
    "tier": "free",
    "used": {"daily": 0, "monthly": 4, "lifetime": 7},
    "limits": {"daily": 3, "monthly": 10, "monthly_base": 10, "monthly_bonus": 0, "lifetime_free": 3},
    "remaining": {"daily": 3, "monthly": 6, "lifetime_free": 0},
}

# H01: (tier, lifetime, daily used, monthly used, attempt count) -> the status body.
H01_CASES = {
    "f": (("free", 7, 0, 4, 9), {
        "tier": "free",
        "used": {"daily": 3, "monthly": 4, "lifetime": 7},
        "limits": {"daily": 3, "monthly": 10, "monthly_base": 10, "monthly_bonus": 0, "lifetime_free": 3},
        "remaining": {"daily": 0, "monthly": 6, "lifetime_free": 0},
    }),
    "l": (("free", 1, 2, 2, 9), {
        "tier": "free",
        "used": {"daily": 3, "monthly": 2, "lifetime": 3},
        "limits": {"daily": 3, "monthly": 10, "monthly_base": 10, "monthly_bonus": 0, "lifetime_free": 3},
        "remaining": {"daily": 0, "monthly": 10, "lifetime_free": 0},
    }),
    "p": (("premium", 100, 1, 20, 30), {
        "tier": "premium",
        "used": {"daily": 10, "monthly": 20, "lifetime": 100},
        "limits": {"daily": 10, "monthly": 70, "monthly_base": 70, "monthly_bonus": 0, "lifetime_free": 0},
        "remaining": {"daily": 0, "monthly": 50, "lifetime_free": 0},
    }),
    "t": (("tester", 0, 0, 0, 3000), {
        "tier": "tester",
        "used": {"daily": 1000, "monthly": 0, "lifetime": 0},
        "limits": {"daily": 1000, "monthly": 30000, "monthly_base": 30000, "monthly_bonus": 0,
                   "lifetime_free": 0},
        "remaining": {"daily": 0, "monthly": 30000, "lifetime_free": 0},
    }),
}

# H04: (tier, lifetime, daily used, monthly used, attempt count one below the
# tier cap) -> the base status body.
H04_CASES = {
    "p": (("premium", 100, 1, 20, 29), {
        "tier": "premium",
        "used": {"daily": 1, "monthly": 20, "lifetime": 100},
        "limits": {"daily": 10, "monthly": 70, "monthly_base": 70, "monthly_bonus": 0, "lifetime_free": 0},
        "remaining": {"daily": 9, "monthly": 50, "lifetime_free": 0},
    }),
    "t": (("tester", 0, 0, 0, 2999), {
        "tier": "tester",
        "used": {"daily": 0, "monthly": 0, "lifetime": 0},
        "limits": {"daily": 1000, "monthly": 30000, "monthly_base": 30000, "monthly_bonus": 0,
                   "lifetime_free": 0},
        "remaining": {"daily": 1000, "monthly": 30000, "lifetime_free": 0},
    }),
}


def _uid():
    return str(uuid.uuid4())


def _user(uid):
    return {"id": uid, "access_token": SESSION_VALUE}


def _D(uid, day=DAY0):
    return "usage:daily:%s:%s" % (uid, day)


def _M(uid, month=MONTH0):
    return "usage:monthly:%s:%s" % (uid, month)


def _A(uid, day=DAY0):
    return "usage:attempts:%s:%s" % (uid, day)


def _devhex(fp=FP):
    return hmac.new(PEPPER_VALUE.encode("utf-8"), fp.encode("ascii"), hashlib.sha256).hexdigest()


def _DV(day=DAY0, fp=FP):
    return "usage:device:%s:%s" % (_devhex(fp), day)


def _refusal(tier="free"):
    return {"allowed": False, "reason": "attempt_limit", "tier": tier, "consumed": False,
            "remaining": {"daily": 0, "monthly": 0, "lifetime_free": 0}}


def _row(tier, life):
    return {"subscription_tier": tier, "lifetime_comparisons_used": life,
            "referral_bonus_comparisons_this_month": 0, "referral_bonus_reset_at": None}


def _dumps(obj):
    """Insertion-order JSON: equality of two dumps asserts values AND key order."""
    return json.dumps(obj, default=str)


def _set_raw(mp, name, raw):
    if raw is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, raw)


def _outcome(fn):
    try:
        return ("return", fn())
    except Exception as exc:  # noqa: BLE001 - the row reads the outcome
        return ("raise", exc)


def _consume(uid, **kw):
    return asyncio.run(us.consume_comparison_credit(uid, SESSION_VALUE, **kw))


def _status(uid):
    return asyncio.run(us.get_usage_status(uid, SESSION_VALUE))


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
def _reset_seams():
    for name in ("_reset_entitlement_log_window", "_reset_attempt_fallback"):
        fn = getattr(us, name, None)
        if callable(fn):
            fn()


@pytest.fixture(autouse=True)
def _sec2_env(monkeypatch):
    """Every env name of the unit and of the assumed web state is removed (after
    conftest's load_dotenv) and both test seams are reset, BEFORE and AFTER each
    test (a seam is called only when present)."""
    for name in CLEAN_NAMES:
        monkeypatch.delenv(name, raising=False)
    _reset_seams()
    reset_pepper = getattr(rc, "_reset_pepper_warning", None)
    if callable(reset_pepper):
        reset_pepper()
    yield
    _reset_seams()
    if callable(reset_pepper):
        reset_pepper()
    app_main.app.dependency_overrides.pop(get_optional_user, None)
    app_main.app.dependency_overrides.pop(get_current_user, None)


# ---------------------------------------------------------------------------
# F4: the frozen clock
# ---------------------------------------------------------------------------
class FakeDT:
    """Stands in for usage_service.datetime (the S81-09 FakeDT pattern)."""

    current = T0

    @classmethod
    def now(cls, tz=None):
        return cls.current


def _freeze(mp, at):
    FakeDT.current = at
    mp.setattr(us, "datetime", FakeDT)


# ---------------------------------------------------------------------------
# F8: the window clock (the module attribute usage_service.time)
# ---------------------------------------------------------------------------
class _Clock:
    """Stands in for the module attribute usage_service.time: monotonic() returns
    the value the row sets; any other attribute is the real module's."""

    def __init__(self, start=1000.0):
        self.now = start

    def monotonic(self):
        return self.now

    def __getattr__(self, name):
        return getattr(_time_module, name)


def _install_clock(mp, start=1000.0):
    clock = _Clock(start)
    mp.setattr(us, "time", clock, raising=False)
    return clock


# ---------------------------------------------------------------------------
# F1: the recording Redis fake
# ---------------------------------------------------------------------------
def _script_kind(script):
    if script == getattr(us, "DEVICE_CONSUME_SCRIPT", _UNSET):
        return "consume"
    if script == getattr(us, "DEVICE_REFUND_SCRIPT", _UNSET):
        return "refund"
    if script == getattr(us, "COMPARE_ATTEMPT_SCRIPT", _UNSET):
        return "attempt"
    return "unknown"


class FakeRedis:
    """Recording Upstash stand-in (redis-py eval shape). EVAL emulates the module
    scripts in Python, keyed on the module constants (B00 pins the attempt
    literal); any other script text raises inside the fake."""

    def __init__(self, store=None, *, eval_raises=None, eval_reply=_UNSET, get_raises=()):
        self.store = dict(store or {})
        self.calls = []
        self.expireat = {}
        self._eval_raises = eval_raises
        self._eval_reply = eval_reply
        self._get_raises = set(get_raises)

    def _int(self, key):
        return int(self.store.get(key, 0))

    def get(self, key):
        self.calls.append(["get", key])
        if key in self._get_raises:
            raise ConnectionError("sec2 probe get outage")
        value = self.store.get(key)
        return None if value is None else str(value)

    def incrby(self, key, n):
        self.calls.append(["incrby", key, n])
        self.store[key] = self._int(key) + n
        return self.store[key]

    def incr(self, key):
        self.calls.append(["incr", key])
        self.store[key] = self._int(key) + 1
        return self.store[key]

    def decrby(self, key, n):
        self.calls.append(["decrby", key, n])
        self.store[key] = self._int(key) - n
        return self.store[key]

    def decr(self, key):
        self.calls.append(["decr", key])
        self.store[key] = self._int(key) - 1
        return self.store[key]

    def expire(self, key, ttl):
        self.calls.append(["expire", key, ttl])
        return True

    def expireat(self, key, when):
        self.calls.append(["expireat", key, when])
        return True

    def eval(self, script, numkeys, *keys_and_args):
        keys = list(keys_and_args[:numkeys])
        args = list(keys_and_args[numkeys:])
        return self._eval(script, keys, args)

    def _eval(self, script, keys, args):
        kind = _script_kind(script)
        self.calls.append(["eval", kind, list(keys), list(args)])
        if kind == "unknown":
            raise AssertionError("FakeRedis: an unknown EVAL script")
        if self._eval_raises is not None:
            raise self._eval_raises
        if self._eval_reply is not _UNSET:
            return copy.deepcopy(self._eval_reply)
        if kind == "attempt":
            key = keys[0]
            n = self._int(key)
            if n >= int(args[0]):
                return [1, n]
            n += 1
            self.store[key] = n
            self.expireat[key] = int(args[1])
            return [0, n]
        if kind == "consume":
            a = self._int(keys[0])
            d = 0
            if len(keys) > 1:
                d = self._int(keys[1])
                if d >= int(args[1]):
                    return [2, a, d]
            if a >= int(args[0]):
                return [1, a, d]
            if len(keys) > 1:
                d += 1
                self.store[keys[1]] = d
                self.expireat[keys[1]] = int(args[2])
            a += 1
            self.store[keys[0]] = a
            self.expireat[keys[0]] = int(args[2])
            return [0, a, d]
        out = []
        for key in keys:
            value = self._int(key)
            if value > 0:
                self.store[key] = value - 1
                out.append(value - 1)
            else:
                out.append(-1)
        return out


class UpstashShaped(FakeRedis):
    """upstash-redis 1.7.0 call shape: eval(script, keys=, args=)."""

    def eval(self, script, keys=None, args=None):  # noqa: D102
        return self._eval(script, list(keys or []), list(args or []))


UpstashShaped.__module__ = "upstash_redis.fake"


def _install_redis(mp, store=None, **kw):
    red = FakeRedis(store, **kw)
    mp.setattr(us, "redis_client", red, raising=False)
    return red


def _attempt_evals(red):
    return [c for c in red.calls if c[0] == "eval" and c[1] == "attempt"]


def _other_ops_on(red, key):
    return [c for c in red.calls
            if not (c[0] == "eval" and c[1] == "attempt") and key in json.dumps(c)]


# ---------------------------------------------------------------------------
# F2: the users client (the T1c _Chain pattern, recording ops)
# ---------------------------------------------------------------------------
_WRITE_OPS = ("update", "insert", "upsert", "delete")


def _no_rows_error():
    return APIError({"code": "PGRST116",
                     "message": "JSON object requested, multiple (or no) rows returned",
                     "details": "The result contains 0 rows", "hint": None})


def _read_error(kind):
    if kind == "api_error":
        return APIError({"code": "57014", "message": "canceling statement due to statement timeout",
                         "details": "sec2 probe", "hint": None})
    return ConnectionError("sec2 probe outage")


class _Chain:
    """A PostgREST builder chain: every step returns self; execute() answers."""

    def __init__(self, client, table=None, rpc=None, params=None):
        self._client = client
        self._table = table
        self._rpc = rpc
        self._params = params
        self._ops = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def _step(*_a, **_k):
            self._ops.append(name)
            return self
        return _step

    def execute(self):
        return self._client._answer(self)


class _UsersClient:
    """row: the users row (a dict) or None (no row). select_raises: an exception
    raised by every users select. rpc_raises: an exception raised by every RPC."""

    def __init__(self, row=None, select_raises=None, rpc_raises=None):
        self.row = row
        self.select_raises = select_raises
        self.rpc_raises = rpc_raises
        self.users_ops = []
        self.rpc_calls = []

    def table(self, name):
        return _Chain(self, table=name)

    def rpc(self, name, params=None):
        return _Chain(self, rpc=name, params=params)

    def _answer(self, chain):
        if chain._rpc is not None:
            self.rpc_calls.append((chain._rpc, dict(chain._params or {})))
            if self.rpc_raises is not None:
                raise self.rpc_raises
            return SimpleNamespace(data=None, count=0)
        if chain._table == "users":
            self.users_ops.append(list(chain._ops))
            if any(op in _WRITE_OPS for op in chain._ops):
                return SimpleNamespace(data=[], count=0)
            if self.select_raises is not None:
                raise self.select_raises
            if "single" in chain._ops:
                if self.row is None:
                    raise _no_rows_error()
                return SimpleNamespace(data=dict(self.row), count=1)
            return SimpleNamespace(data=[dict(self.row)] if self.row is not None else [], count=0)
        return SimpleNamespace(data=[], count=0)


def _install_users(mp, row=None, select_raises=None, rpc_raises=None):
    fake = _UsersClient(row=row, select_raises=select_raises, rpc_raises=rpc_raises)
    mp.setattr(us, "get_admin_supabase_client", lambda: fake, raising=False)
    return fake


# ---------------------------------------------------------------------------
# F3: the tier fake (the INC-T1 _tier pattern; accepts any keyword)
# ---------------------------------------------------------------------------
def _tier(mp, tier="free", life=5, bonus=0):
    async def _t(uid, **_kw):
        return {"subscription_tier": tier, "lifetime_comparisons_used": life}

    async def _b(uid):
        return bonus

    mp.setattr(us, "_get_user_tier_info", _t)
    mp.setattr(us, "_get_active_referral_bonus", _b)


def _bump_spy(mp):
    calls = []
    real = us._bump_counters

    def _spy(user_id):
        calls.append(user_id)
        return real(user_id)

    mp.setattr(us, "_bump_counters", _spy)
    return calls


# ---------------------------------------------------------------------------
# F7: log capture
# ---------------------------------------------------------------------------
class _LogRec(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append((record.name, record.levelname, record.getMessage()))

    def lines(self, name=US_LOGGER):
        return [[lvl, msg] for (n, lvl, msg) in self.records if n == name]


@contextlib.contextmanager
def _logs(*names):
    handler = _LogRec()
    saved = []
    for name in names or ("",):
        lg = logging.getLogger(name)
        saved.append((lg, lg.level))
        lg.addHandler(handler)
        lg.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        for lg, level in saved:
            lg.removeHandler(handler)
            lg.setLevel(level)


def _entitlement_lines(lg):
    return [r for r in lg.lines() if r[1].startswith(ENTITLEMENT_WORD)]


def _tagged(lg):
    return [r for r in lg.lines() if ATTEMPT_TAG in r[1]]


# ---------------------------------------------------------------------------
# F5: the route harness (TestClient through the real middleware stack)
# ---------------------------------------------------------------------------
JPEG = b"\xff\xd8" + b"\x00" * 64
OK_RESULT = {
    "success": True,
    "products": [{"brand": "A", "name": "one"}, {"brand": "B", "name": "two"}],
    "metadata": {"total_cost": 0.01},
}
FAIL_RESULT = {"success": False, "code": "TIMEOUT", "error": FAIL_TEXT,
               "elapsed_seconds": 30.0, "total_cost": 0.0}
GENERATE_RETURN = (
    {"winner_index": 1, "recommendation": "The second one.", "key_differences": ["price"]},
    {"prompt_tokens": 1, "completion_tokens": 2},
)
SITES = ("text_post", "text_get", "text_stream", "url_post", "url_get", "image")
_Q = "Alpha One vs Beta Two"
_U1 = "https://example.test/alpha"
_U2 = "https://example.test/beta"


def _done(value=None):
    async def _r():
        return value
    return _r()


class _Paid:
    """Counts every paid leg the routes can reach."""

    def __init__(self):
        self.counts = {"compare": 0, "stream": 0, "extract": 0, "generate": 0,
                       "identify": 0, "camera_compare": 0}

    def total(self):
        return sum(self.counts.values())


class _Safety:
    async def moderate_vision_output(self, _extracted):
        return content_safety_service.SafetyResult(allowed=True)


def _stub_routes(mp, *, result=None, events=None, vision_raises=False):
    """Stub every leaf below the consume sites (no Supabase, no model, no shop,
    no network); the usage gate itself stays REAL."""
    paid = _Paid()

    async def _prefs(_uid):
        return {"success": False}

    mp.setattr(text_routes, "get_user_preferences", _prefs)

    class _Svc:
        async def compare_from_text(self, *_a, **_kw):
            paid.counts["compare"] += 1
            return copy.deepcopy(OK_RESULT if result is None else result)

        async def compare_from_text_streaming(self, *_a, **_kw):
            paid.counts["stream"] += 1
            for event in (events or [("complete", copy.deepcopy(OK_RESULT))]):
                yield event

    svc = _Svc()
    mp.setattr(text_routes, "get_comparison_service", lambda: svc)

    def _noop(*_a, **_kw):
        return _done()

    for mod in (text_routes, url_routes, image_routes):
        mp.setattr(mod, "log_search", _noop, raising=False)
        mp.setattr(mod, "save_comparison_and_track_cohort", _noop, raising=False)
        mp.setattr(mod, "record_lifetime_comparison", _noop, raising=False)
    mp.setattr(feedback_service, "save_comparison_and_track_cohort", _noop, raising=False)

    async def _extract(url, *_a, **_kw):
        paid.counts["extract"] += 1
        tag = url.rsplit("/", 1)[-1]
        return {"success": True, "product": {
            "brand": "Probe", "name": tag, "category": "electronics",
            "search_query": "Probe %s" % tag, "price": {"amount": 1.0, "currency": "BHD"}}}

    mp.setattr(url_extraction_service, "extract_from_url", _extract)

    async def _allow(_url):
        return True

    mp.setattr(url_routes, "_validate_url_offloop_or_sync", _allow)

    async def _generate(*_a, **_kw):
        paid.counts["generate"] += 1
        return copy.deepcopy(GENERATE_RETURN)

    mp.setattr(extraction_service, "generate_comparison", _generate)

    async def _identify(_images):
        paid.counts["identify"] += 1
        if vision_raises:
            raise RuntimeError("sec2 probe: vision unavailable")
        return {"products": [{"brand": "B%d" % i, "name": "N%d" % i} for i in range(2)], "cost": 0.003}

    mp.setattr(image_routes, "identify_products", _identify)
    mp.setattr(content_safety_service, "get_content_safety_service", lambda: _Safety())
    from app.services import audit_service
    mp.setattr(audit_service, "log_content_blocked", lambda **_kw: _done())

    class _CamService:
        async def compare_from_text(self, *_a, **_kw):
            paid.counts["camera_compare"] += 1
            return copy.deepcopy(OK_RESULT)

    mp.setattr(image_routes, "StructuredComparisonService", _CamService)
    return paid


@contextlib.contextmanager
def _as_user(user):
    app_main.app.dependency_overrides[get_optional_user] = lambda: user
    app_main.app.dependency_overrides[get_current_user] = lambda: user
    try:
        yield
    finally:
        app_main.app.dependency_overrides.pop(get_optional_user, None)
        app_main.app.dependency_overrides.pop(get_current_user, None)


def _client():
    return TestClient(app_main.app, raise_server_exceptions=False)


def _req(client, site):
    if site == "text_post":
        return client.post("/api/v1/text/compare", json={"query": _Q})
    if site == "text_get":
        return client.get("/api/v1/text/compare", params={"q": _Q})
    if site == "text_stream":
        return client.get("/api/v1/text/compare/stream", params={"q": _Q})
    if site == "url_post":
        return client.post("/api/v1/url/compare", json={"url1": _U1, "url2": _U2})
    if site == "url_get":
        return client.get("/api/v1/url/compare", params={"url1": _U1, "url2": _U2})
    if site == "image":
        files = [("images", ("p%d.jpg" % i, JPEG, "image/jpeg")) for i in range(2)]
        return client.post("/api/v1/image/identify", files=files)
    raise AssertionError("unknown site %s" % site)


# ---------------------------------------------------------------------------
# F6: the stream route driven directly (the M18 preverdict pattern), REAL consume
# ---------------------------------------------------------------------------
def _six_events():
    """A fresh copy of the M18 six-event stream (settle_complete and complete
    carry the same payload object, as the orchestrator yields them)."""
    payload = {
        "products": [{"brand": "A", "name": "1"}, {"brand": "B", "name": "2"}],
        "metadata": {"total_cost": 0.01},
    }
    return [("status", {}), ("specs", {}), ("prices", {}), ("verdict", {}),
            ("settle_complete", payload), ("complete", payload)]


class _FakeRequest:
    """is_disconnected() turns True once `disconnect_after` checks have happened."""

    def __init__(self, disconnect_after):
        self.calls = 0
        self.disconnect_after = disconnect_after

    async def is_disconnected(self):
        self.calls += 1
        return self.calls > self.disconnect_after


def _wire_stream(mp):
    from app.middleware.rate_limiter import limiter
    mp.setattr(limiter, "enabled", False, raising=False)

    class _Stub:
        async def compare_from_text_streaming(self, **_kw):
            for ev in _six_events():
                yield ev

    mp.setattr(text_routes, "get_comparison_service", lambda: _Stub())

    async def _prefs(_uid):
        return {"success": True, "preferences_completed": True, "preferences": {}}

    mp.setattr(text_routes, "get_user_preferences", _prefs)
    fired = []

    def _capture(coro, label):
        try:
            coro.close()
        except Exception:  # noqa: BLE001
            pass
        fired.append(label)

    mp.setattr(text_routes, "fire_and_forget", _capture)
    return fired


async def _drive(fake_req, user):
    resp = await text_routes.text_compare_stream(
        request=fake_req, q="A vs B", product_a=None, product_b=None, region="bahrain",
        specs=True, reviews=True, pros_cons=True, nocache=False, selected_category=None,
        lang=None, user=user,
    )
    async for _chunk in resp.body_iterator:
        pass


# ===========================================================================
# PART A: the account read (ENABLE_STRICT_ENTITLEMENT_READ)
# ===========================================================================
def test_a01_empty_account_read_answers_retryable_503(monkeypatch):
    """RED A01: switch A on and an empty account read -> the 503 TIMEOUT envelope
    from the gate; no Redis call is made (no credit, no attempt)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=None)
    out = _outcome(lambda: _consume(uid))
    assert out[0] == "raise", out
    exc = out[1]
    assert isinstance(exc, HTTPException) and exc.status_code == 503, repr(exc)
    assert exc.detail == {"code": "TIMEOUT", "error": TIMEOUT_TEXT}, exc.detail
    assert red.calls == [], red.calls


@pytest.mark.parametrize("kind", ["api_error", "connection_error"])
def test_a02_failed_account_read_applies_the_free_daily_and_monthly_limits(monkeypatch, kind):
    """RED A02: switch A on and a failed account read -> the free daily and monthly
    limits decide through the atomic consume; within them the capped-path result
    dict, the two counters at 1, and no counter bump outside the atomic consume."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=_row("free", 0), select_raises=_read_error(kind))
    bumps = _bump_spy(monkeypatch)
    res = _consume(uid)
    assert res == {"allowed": True, "reason": None, "tier": "free", "consumed": True,
                   "consumed_keys": {"daily": _D(uid), "monthly": _M(uid)},
                   "remaining": {"daily": 2, "monthly": 9, "lifetime_free": 0}}, res
    assert bumps == [], bumps
    assert red.store.get(_D(uid)) == 1 and red.store.get(_M(uid)) == 1, red.store


@pytest.mark.parametrize("case", ["no_row", "read_error_api", "read_error_connection"])
def test_a03_entitlement_lines_are_fixed_words_without_an_id(monkeypatch, case):
    """RED A03: the first account-read problem logs ONE ERROR line of fixed words
    (no id, no exception text); the lenient read's own line is not used."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch)
    if case == "no_row":
        _install_users(monkeypatch, row=None)
        want = LINE_NO_ROW
    elif case == "read_error_api":
        _install_users(monkeypatch, row=_row("free", 5), select_raises=_read_error("api_error"))
        want = LINE_READ_ERROR % "APIError"
    else:
        _install_users(monkeypatch, row=_row("free", 5), select_raises=_read_error("connection_error"))
        want = LINE_READ_ERROR % "ConnectionError"
    with _logs(US_LOGGER) as lg:
        _outcome(lambda: _consume(uid))
    assert _entitlement_lines(lg) == [["ERROR", want]], lg.records
    assert not any(uid in msg for _lvl, msg in lg.lines()), lg.records
    assert not any(msg.startswith("Failed to get user tier info") for _lvl, msg in lg.lines()), lg.records


def test_a04_one_log_window_per_reason(monkeypatch):
    """RED A04: one 60-second window per reason: ERROR then WARNING (same text) for
    each reason, a flood of one never hides the first of the other, and the
    reset seam reopens the window."""
    seam = getattr(us, "_reset_entitlement_log_window", None)
    assert callable(seam), "INC-SEC-2 not built: usage_service._reset_entitlement_log_window"
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch)
    fake = _install_users(monkeypatch, row=None)

    def once():
        _outcome(lambda: _consume(uid))

    with _logs(US_LOGGER) as lg:
        once()
        once()
        fake.row = _row("free", 5)
        fake.select_raises = ConnectionError("sec2 probe outage")
        once()
        once()
        seam()
        fake.row = None
        fake.select_raises = None
        once()
    read_error = LINE_READ_ERROR % "ConnectionError"
    assert _entitlement_lines(lg) == [
        ["ERROR", LINE_NO_ROW], ["WARNING", LINE_NO_ROW],
        ["ERROR", read_error], ["WARNING", read_error],
        ["ERROR", LINE_NO_ROW],
    ], lg.records


def test_a04b_log_window_reopens_after_sixty_seconds(monkeypatch):
    """RED A04b: the window clock is time.monotonic() read through the module
    attribute usage_service.time: ERROR at the first problem, WARNING 30 seconds
    later, ERROR again 61 seconds after the first (the window starts at its
    ERROR line)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch)
    _install_users(monkeypatch, row=None)
    clock = _install_clock(monkeypatch)
    with _logs(US_LOGGER) as lg:
        for at in (1000.0, 1030.0, 1061.0):
            clock.now = at
            _outcome(lambda: _consume(uid))
    assert _entitlement_lines(lg) == [
        ["ERROR", LINE_NO_ROW], ["WARNING", LINE_NO_ROW], ["ERROR", LINE_NO_ROW],
    ], lg.records


def test_a05_switch_a_is_read_per_call(monkeypatch):
    """RED A05: switch A is read per call: the users read is single, then limit(1),
    then single again across unset, "true", unset."""
    uid = _uid()
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch)
    fake = _install_users(monkeypatch, row=_row("free", 5))
    for raw in (None, "true", None):
        _set_raw(monkeypatch, SWITCH_A, raw)
        _consume(uid)
    ops = fake.users_ops
    assert len(ops) == 3, ops
    assert ops[0] == ["select", "eq", "single"], ops
    assert "limit" in ops[1] and "single" not in ops[1], ops
    assert ops[2] == ["select", "eq", "single"], ops


@pytest.mark.parametrize("site", SITES)
def test_a07_every_compare_route_answers_the_503_envelope(monkeypatch, site):
    """RED A07: under switch A, with metering on, every signed-in compare route
    answers the 503 TIMEOUT envelope for an empty account read, before any paid
    call and any Redis call."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(METER_ENV, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=None)
    paid = _stub_routes(monkeypatch)
    with _as_user(_user(uid)):
        resp = _req(_client(), site)
    assert resp.status_code == 503, (resp.status_code, resp.text[:300])
    body = resp.json()
    assert isinstance(body.get("request_id"), str) and body["request_id"], body
    assert {k: v for k, v in body.items() if k != "request_id"} == {
        "success": False, "error": TIMEOUT_TEXT, "code": "TIMEOUT"}, body
    assert resp.headers.get("content-type", "").startswith("application/json"), dict(resp.headers)
    assert paid.total() == 0, paid.counts
    assert red.calls == [], red.calls


def test_a08_failed_read_fourth_compare_of_the_day_answers_the_retryable_503(monkeypatch):
    """RED A08: under switch A a failed account read applies the free daily limit:
    three compares pass through the atomic consume; the fourth, which that limit
    refuses, answers the retryable 503 TIMEOUT envelope and takes nothing."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=_row("free", 0), select_raises=_read_error("connection_error"))
    bumps = _bump_spy(monkeypatch)
    outs = [_outcome(lambda: _consume(uid)) for _ in range(4)]
    assert [o[0] for o in outs[:3]] == ["return", "return", "return"], outs
    assert [o[1]["allowed"] for o in outs[:3]] == [True, True, True], outs
    assert outs[3][0] == "raise", outs[3]
    exc = outs[3][1]
    assert isinstance(exc, HTTPException) and exc.status_code == 503, repr(exc)
    assert exc.detail == {"code": "TIMEOUT", "error": TIMEOUT_TEXT}, exc.detail
    assert bumps == [], bumps
    assert red.store.get(_D(uid)) == 3, red.store


def test_a09_failed_read_at_the_free_monthly_limit_answers_the_retryable_503(monkeypatch):
    """RED A09: under switch A a failed account read applies the free daily and
    monthly limits to the account's own counters; a compare they refuse answers
    the retryable 503 TIMEOUT envelope (never the 429): both counters keep their
    values, no attempt is counted and no EVAL is made."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 1, _M(uid): 20})
    _install_users(monkeypatch, row=_row("premium", 100), select_raises=_read_error("connection_error"))
    out = _outcome(lambda: _consume(uid))
    assert out[0] == "raise", out
    exc = out[1]
    assert isinstance(exc, HTTPException) and exc.status_code == 503, repr(exc)
    assert exc.detail == {"code": "TIMEOUT", "error": TIMEOUT_TEXT}, exc.detail
    assert red.store.get(_D(uid)) == 1 and red.store.get(_M(uid)) == 20, red.store
    assert _A(uid) not in red.store, red.store
    assert [c for c in red.calls if c[0] == "eval"] == [], red.calls


def test_a10_failed_read_at_the_free_daily_limit_answers_the_retryable_503(monkeypatch):
    """RED A10: under switch A a failed account read of a free account at its daily
    limit answers the retryable 503 TIMEOUT envelope (never the 429) and takes
    nothing."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 3})
    _install_users(monkeypatch, row=_row("free", 5), select_raises=_read_error("connection_error"))
    out = _outcome(lambda: _consume(uid))
    assert out[0] == "raise", out
    exc = out[1]
    assert isinstance(exc, HTTPException) and exc.status_code == 503, repr(exc)
    assert exc.detail == {"code": "TIMEOUT", "error": TIMEOUT_TEXT}, exc.detail
    assert red.store.get(_D(uid)) == 3, red.store
    assert _M(uid) not in red.store, red.store


# ===========================================================================
# PART B: the daily attempt count (ENABLE_COMPARE_ATTEMPT_CAP)
# ===========================================================================
def test_b00_attempt_script_is_the_pinned_literal():
    """RED B00: COMPARE_ATTEMPT_SCRIPT is the pinned five-line literal (LF-joined,
    no trailing LF)."""
    assert getattr(us, "COMPARE_ATTEMPT_SCRIPT", None) == EXPECTED_ATTEMPT_SCRIPT


def test_b01_tenth_started_compare_answers_usage_limit(monkeypatch):
    """RED B01: nine started compares, each refunded, then the tenth answers
    attempt_limit; its credit is refunded; every attempt is exactly one EVAL and
    no other Redis op touches the attempt key; one INFO line without an id."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _tier(monkeypatch, "free", 5)
    with _logs(US_LOGGER) as lg:
        for i in range(9):
            res = _consume(uid)
            assert res["allowed"] is True, (i, res)
            asyncio.run(us.refund_comparison_credit(uid, res["consumed_keys"]))
        tenth = _consume(uid)
    assert tenth == _refusal("free"), tenth
    assert red.store.get(_D(uid)) == 0 and red.store.get(_M(uid)) == 0, red.store
    assert red.store.get(_A(uid)) == 9, red.store
    assert red.expireat.get(_A(uid)) == EXPIREAT_T0, red.expireat
    assert _attempt_evals(red) == [["eval", "attempt", [_A(uid)], ["9", str(EXPIREAT_T0)]]] * 10, red.calls
    assert _other_ops_on(red, _A(uid)) == [], red.calls
    assert _tagged(lg) == [["INFO", LINE_REFUSED_FREE]], lg.records
    assert not any(uid in msg for _lvl, msg in lg.lines()), lg.records


def test_b02_ninth_attempt_is_admitted_and_the_tenth_is_not_counted(monkeypatch):
    """RED B02: at a count of 8 the next compare is admitted (count 9) and the one
    after is refused without counting; its credit is refunded."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): 8})
    _tier(monkeypatch, "free", 5)
    first = _consume(uid)
    second = _consume(uid)
    assert first["allowed"] is True, first
    assert second == _refusal("free"), second
    assert red.store.get(_A(uid)) == 9, red.store
    assert red.store.get(_D(uid)) == 1 and red.store.get(_M(uid)) == 1, red.store


@pytest.mark.parametrize("tier,life,preset,cap", [
    ("premium", 100, 29, 30),
    ("tester", 0, 2999, 3000),
    (None, 5, 8, 9),
    ("gold", 5, 8, 9),
], ids=["premium", "tester", "null_tier", "unknown_tier"])
def test_b03_cap_is_the_tier_daily_allowance_times_three(monkeypatch, tier, life, preset, cap):
    """RED B03: the cap is the tier's daily allowance times the factor (3):
    premium 30, tester 3000, a NULL or unknown tier as free (9)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): preset})
    _tier(monkeypatch, tier, life)
    first = _consume(uid)
    second = _consume(uid)
    assert first["allowed"] is True, first
    assert second == _refusal(tier), second
    assert red.store.get(_A(uid)) == cap, red.store
    assert [c[3] for c in _attempt_evals(red)] == [[str(cap), str(EXPIREAT_T0)]] * 2, red.calls


def test_b04_free_account_with_lifetime_count_zero_at_the_cap(monkeypatch):
    """RED B04: a free account with a lifetime count of 0 at the cap answers
    attempt_limit, and the two counters its compare moved are refunded."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): 9})
    _tier(monkeypatch, "free", 0)
    res = _consume(uid)
    assert res == _refusal("free"), res
    assert red.store.get(_D(uid)) == 0 and red.store.get(_M(uid)) == 0, red.store
    assert red.store.get(_A(uid)) == 9, red.store


def test_b05_quota_path_refusal_refunds_both_counters(monkeypatch):
    """RED B05: on the device-quota path an attempt refusal refunds the account and
    device counters: three EVALs in order (consume, attempt, refund)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    monkeypatch.setenv(QUOTA_ENV, "true")
    monkeypatch.setenv(CTX_ENV, "true")
    monkeypatch.setenv(PEPPER_ENV, PEPPER_VALUE)
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): 9})
    _tier(monkeypatch, "free", 5)
    res = _consume(uid, device_fp=FP)
    assert res == _refusal("free"), res
    assert red.store.get(_D(uid)) == 0 and red.store.get(_DV()) == 0, red.store
    assert [c[1] for c in red.calls if c[0] == "eval"] == ["consume", "attempt", "refund"], red.calls


def test_b06_parallel_compares_stop_at_the_cap(monkeypatch):
    """RED B06: six parallel compares at 28 of 30: exactly two admitted, four
    refused with their credits refunded; one EVAL per attempt."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): 28})
    _tier(monkeypatch, "premium", 100)

    async def burst():
        return await asyncio.gather(*[us.consume_comparison_credit(uid, SESSION_VALUE) for _ in range(6)])

    results = asyncio.run(burst())
    assert sum(1 for r in results if r["allowed"]) == 2, results
    assert sum(1 for r in results if r.get("reason") == "attempt_limit") == 4, results
    assert red.store.get(_A(uid)) == 30, red.store
    assert red.store.get(_D(uid)) == 2 and red.store.get(_M(uid)) == 2, red.store
    assert _attempt_evals(red) == [["eval", "attempt", [_A(uid)], ["30", str(EXPIREAT_T0)]]] * 6, red.calls
    assert _other_ops_on(red, _A(uid)) == [], red.calls


def test_b07_attempt_day_follows_the_riyadh_calendar(monkeypatch):
    """RED B07: under ENABLE_RIYADH_RESET the attempt day and its EXPIREAT follow
    the Riyadh calendar (21:30Z is the next Riyadh day)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    monkeypatch.setenv(RIYADH_ENV, "true")
    _freeze(monkeypatch, TN)
    red = _install_redis(monkeypatch)
    _tier(monkeypatch, "free", 5)
    res = _consume(uid)
    assert res["allowed"] is True, res
    assert red.store.get(_A(uid, DAY_RIYADH_TN)) == 1, red.store
    assert red.expireat.get(_A(uid, DAY_RIYADH_TN)) == EXPIREAT_TN_RIYADH, red.expireat
    assert _A(uid, DAY0) not in red.store, red.store


def test_b08_switch_b_is_read_per_call(monkeypatch):
    """RED B08: switch B is read per call: the count stays absent, then counts one,
    then stays at one across unset, "true", unset."""
    uid = _uid()
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _tier(monkeypatch, "free", 5)
    seen = []
    for raw in (None, "true", None):
        _set_raw(monkeypatch, SWITCH_B, raw)
        res = _consume(uid)
        assert res["allowed"] is True, res
        asyncio.run(us.refund_comparison_credit(uid, res["consumed_keys"]))
        seen.append(red.store.get(_A(uid)))
    assert seen == [None, 1, 1], seen


B09_FACTOR_CASES = (
    ("unset", None, 9), ("empty", "", 9), ("blank", "  ", 9), ("word", "abc", 9),
    ("inf", "inf", 9), ("nan", "nan", 9), ("minus_one", "-1", 9), ("zero", "0", 9),
    ("half", "0.5", 9), ("hex", "0x10", 9), ("one", "1", 3), ("two", "2", 6),
    ("two_point_nine", "2.9", 6), ("padded_four", " 4 ", 12), ("plus_five", "+5", 15),
    ("ten", "10", 30), ("eleven", "11", 30), ("huge", "1e9", 30), ("underscore_ten", "1_0", 30),
    ("arabic_indic_four", chr(0x0664), 12),
)


def test_b09_cap_and_knob_table(monkeypatch):
    """RED B09: compare_attempt_daily_cap(tier) = the tier's daily allowance times
    COMPARE_ATTEMPT_FACTOR (read per call: default 3, a finite number >= 1
    truncated and clamped to 10, anything else 3)."""
    fn = getattr(us, "compare_attempt_daily_cap", None)
    assert callable(fn), "INC-SEC-2 not built: usage_service.compare_attempt_daily_cap"
    got = {}
    for label, raw, _want in B09_FACTOR_CASES:
        _set_raw(monkeypatch, FACTOR_ENV, raw)
        got[label] = fn("free")
    monkeypatch.delenv(FACTOR_ENV, raising=False)
    tiers = {str(t): fn(t) for t in ("free", "premium", "tester", None, "gold")}
    assert got == {label: want for label, _raw, want in B09_FACTOR_CASES}, got
    assert tiers == {"free": 9, "premium": 30, "tester": 3000, "None": 9, "gold": 9}, tiers


@pytest.mark.parametrize("mode", ["unconfigured", "eval_raises", "bad_reply", "quota_eval_raises"])
def test_b10_store_unavailable_keeps_the_same_cap(monkeypatch, mode):
    """RED B10: without a readable store the same cap holds: the tenth started
    compare answers attempt_limit; one store-fallback WARNING per minute; the seam
    clears the count and the window. The gate keys on allowed (the quota path's
    store failure admits with consumed False and still counts)."""
    seam = getattr(us, "_reset_attempt_fallback", None)
    assert callable(seam), "INC-SEC-2 not built: usage_service._reset_attempt_fallback"
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    _tier(monkeypatch, "free", 5)
    kw = {}
    if mode == "unconfigured":
        monkeypatch.setattr(us, "redis_client", None, raising=False)
        wtype = "RedisUnconfigured"
    elif mode == "eval_raises":
        _install_redis(monkeypatch, eval_raises=ConnectionError("sec2 probe outage"))
        wtype = "ConnectionError"
    elif mode == "bad_reply":
        _install_redis(monkeypatch, eval_reply=[7])
        wtype = "BadReply"
    else:
        monkeypatch.setenv(QUOTA_ENV, "true")
        monkeypatch.setenv(CTX_ENV, "true")
        monkeypatch.setenv(PEPPER_ENV, PEPPER_VALUE)
        _install_redis(monkeypatch, eval_raises=ConnectionError("sec2 probe outage"))
        kw = {"device_fp": FP}
        wtype = "ConnectionError"
    with _logs(US_LOGGER) as lg:
        for i in range(9):
            res = _consume(uid, **kw)
            assert res["allowed"] is True, (i, res)
            if res.get("consumed"):
                asyncio.run(us.refund_comparison_credit(uid, res.get("consumed_keys")))
        tenth = _consume(uid, **kw)
        before = _tagged(lg)
        seam()
        eleventh = _consume(uid, **kw)
        after = _tagged(lg)[len(before):]
    assert tenth == _refusal("free"), tenth
    assert before == [["WARNING", LINE_FALLBACK % wtype], ["INFO", LINE_REFUSED_FREE]], before
    assert eleventh["allowed"] is True, eleventh
    assert after == [["WARNING", LINE_FALLBACK % wtype]], after


def test_b10b_store_fallback_warning_reopens_after_sixty_seconds(monkeypatch):
    """RED B10b: the store-fallback WARNING window reads time.monotonic() through
    the module attribute usage_service.time: one WARNING, none 30 seconds later,
    one again 61 seconds after the first."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    monkeypatch.setattr(us, "redis_client", None, raising=False)
    _tier(monkeypatch, "free", 5)
    clock = _install_clock(monkeypatch)
    results = []
    with _logs(US_LOGGER) as lg:
        for at in (1000.0, 1030.0, 1061.0):
            clock.now = at
            results.append(_consume(uid))
    assert [r["allowed"] for r in results] == [True, True, True], results
    assert _tagged(lg) == [["WARNING", LINE_FALLBACK % "RedisUnconfigured"]] * 2, lg.records


B11_CASES = (
    ("text_post", True), ("text_get", True), ("text_stream", True),
    ("url_post", True), ("url_get", True), ("image", True),
    ("url_post", False), ("url_get", False), ("image", False),
)
B11_IDS = (
    "text_post_metered", "text_get_metered", "text_stream_metered",
    "url_post_metered", "url_get_metered", "image_metered",
    "url_post_unmetered", "url_get_unmetered", "image_unmetered",
)


@pytest.mark.parametrize("site,metered", B11_CASES, ids=B11_IDS)
def test_b11_route_answers_the_429_envelope_at_the_cap(monkeypatch, site, metered):
    """RED B11: at the cap every compare route answers the 429 USAGE_LIMIT with the
    base wire keys only (no Retry-After), before any paid call; the credit taken
    is refunded; link and camera with metering off count too."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    if metered:
        monkeypatch.setenv(METER_ENV, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): 9})
    _tier(monkeypatch, "free", 5)
    paid = _stub_routes(monkeypatch)
    with _as_user(_user(uid)):
        resp = _req(_client(), site)
    assert resp.status_code == 429, (resp.status_code, resp.text[:300])
    body = resp.json()
    assert sorted(body) == ["code", "error", "request_id", "success"], body
    assert body["code"] == "USAGE_LIMIT" and body["error"] == ATTEMPT_ERROR and body["success"] is False, body
    assert "retry-after" not in resp.headers, dict(resp.headers)
    assert paid.total() == 0, paid.counts
    assert red.store.get(_D(uid), 0) == 0, red.store
    assert red.store.get(_A(uid)) == 9, red.store


B12_STATUS = {"text_post": (500, 503), "image": (500, 503), "url_post": (400,)}


@pytest.mark.parametrize("site", ["text_post", "image", "url_post"])
def test_b12_failed_compare_stays_counted(monkeypatch, site):
    """RED B12: a compare that fails after the gate (a service TIMEOUT, a vision
    error, two link pages that give no product) stays counted once while its
    credit is refunded (after the drain)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    monkeypatch.setenv(METER_ENV, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _tier(monkeypatch, "free", 5)
    _stub_routes(monkeypatch, result=FAIL_RESULT, vision_raises=True)
    if site == "url_post":
        async def _no_product(_url, *_a, **_kw):
            return {"success": False, "error": "sec2 probe: no product on the page"}

        monkeypatch.setattr(url_extraction_service, "extract_from_url", _no_product)
    with _as_user(_user(uid)):
        with TestClient(app_main.app, raise_server_exceptions=False) as client:
            resp = _req(client, site)
    assert resp.status_code in B12_STATUS[site], (resp.status_code, resp.text[:300])
    assert red.store.get(_A(uid)) == 1, red.store
    assert red.store.get(_D(uid), 0) == 0, red.store


def test_b13_stream_left_before_the_result_stays_counted(monkeypatch):
    """RED B13: a stream whose caller leaves before the final payload keeps its
    attempt counted (its credit refund is scheduled as before)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _tier(monkeypatch, "free", 5)
    fired = _wire_stream(monkeypatch)
    asyncio.run(_drive(_FakeRequest(disconnect_after=0), _user(uid)))
    assert "usage_refund.text_stream.incomplete" in fired, fired
    assert red.store.get(_A(uid)) == 1, red.store


def test_b14_allow_listed_account_is_counted_with_the_tester_cap(monkeypatch):
    """RED B14: an account in DEVICE_QUOTA_EXEMPT_USER_IDS is counted with the
    tester-size cap (1000 x 3)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    monkeypatch.setenv(EXEMPT_ENV, uid)
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): 9})
    _tier(monkeypatch, "free", 5)
    res = _consume(uid)
    assert res["allowed"] is True, res
    assert red.store.get(_A(uid)) == 10, red.store
    assert [c[3] for c in _attempt_evals(red)] == [["3000", str(EXPIREAT_T0)]], red.calls


B15_CASES = (
    ("bool_code", [True, 1], None),
    ("bool_count", [0, True], None),
    ("code_two", [2, 5], None),
    ("three_items", [0, 1, 2], None),
    ("strings", ["0", "1"], None),
    ("none", None, None),
    ("dict", {}, None),
    ("admit", [0, 1], (0, 1)),
    ("refuse", [1, 9], (1, 9)),
    ("tuple_admit", (0, 4), (0, 4)),
)


@pytest.mark.parametrize("reply,want", [(r, w) for _i, r, w in B15_CASES],
                         ids=[i for i, _r, _w in B15_CASES])
def test_b15_attempt_reply_parser(reply, want):
    """RED B15: _parse_attempt_reply accepts exactly two ints (no bool) with a code
    in {0, 1} and returns (code, count); any other shape is None (the fallback)."""
    fn = getattr(us, "_parse_attempt_reply", None)
    assert callable(fn), "INC-SEC-2 not built: usage_service._parse_attempt_reply"
    got = fn(copy.deepcopy(reply))
    if want is None:
        assert got is None, (reply, got)
    else:
        assert isinstance(got, tuple) and got == want, (reply, got)


def test_b16_attempt_eval_uses_the_upstash_call_shape(monkeypatch):
    """RED B16: an upstash-shaped client receives eval(script, keys=, args=) for
    the attempt (the llm_spend_breaker._eval reuse)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = UpstashShaped()
    monkeypatch.setattr(us, "redis_client", red, raising=False)
    _tier(monkeypatch, "free", 5)
    res = _consume(uid)
    assert res["allowed"] is True, res
    assert [c for c in red.calls if c[0] == "eval"] == [
        ["eval", "attempt", [_A(uid)], ["9", str(EXPIREAT_T0)]]], red.calls


def test_b17_full_store_fallback_refuses_a_new_entry(monkeypatch):
    """RED B17: the store fallback holds at most _ATTEMPT_FALLBACK_MAX_ENTRIES
    counts (read per call); when it is full a compare that needs a new entry
    answers attempt_limit with one "store fallback full" WARNING."""
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    monkeypatch.setattr(us, "redis_client", None, raising=False)
    monkeypatch.setattr(us, FALLBACK_BOUND_NAME, 2, raising=False)
    _tier(monkeypatch, "free", 5)
    uids = [_uid() for _ in range(3)]
    with _logs(US_LOGGER) as lg:
        results = [_consume(u) for u in uids]
    assert [r["allowed"] for r in results[:2]] == [True, True], results
    assert results[2] == _refusal("free"), results[2]
    full = [r for r in _tagged(lg) if r[1] == LINE_FALLBACK_FULL]
    assert full == [["WARNING", LINE_FALLBACK_FULL]], lg.records


# ===========================================================================
# BOTH SWITCHES
# ===========================================================================
def test_c01_both_switches_empty_read_takes_nothing(monkeypatch):
    """RED C01: both switches on and an empty account read: the 503 before any
    Redis call (no credit, no attempt)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=None)
    out = _outcome(lambda: _consume(uid))
    assert out[0] == "raise" and getattr(out[1], "status_code", None) == 503, out
    assert red.calls == [], red.calls


def test_c02_both_switches_failed_read_applies_the_free_daily_and_monthly_limits(monkeypatch):
    """RED C02: both switches on and a failed account read: the free daily and
    monthly limits decide through the atomic consume, and the admitted compare
    counts one attempt at the free cap."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=_row("free", 0), select_raises=_read_error("connection_error"))
    res = _consume(uid)
    assert res["allowed"] is True and res["remaining"]["lifetime_free"] == 0, res
    assert red.store.get(_A(uid)) == 1 and red.store.get(_D(uid)) == 1, red.store
    assert [c[3] for c in _attempt_evals(red)] == [["9", str(EXPIREAT_T0)]], red.calls


@pytest.mark.parametrize("site", ["url_post", "image"])
def test_c03_both_switches_unmetered_routes_answer_the_503_envelope(monkeypatch, site):
    """RED C03: both switches on and metering off: link and camera answer the 503
    TIMEOUT envelope for an empty account read, before any paid call."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=None)
    paid = _stub_routes(monkeypatch)
    with _as_user(_user(uid)):
        resp = _req(_client(), site)
    assert resp.status_code == 503, (resp.status_code, resp.text[:300])
    body = resp.json()
    assert body.get("code") == "TIMEOUT" and body.get("error") == TIMEOUT_TEXT, body
    assert paid.total() == 0, paid.counts
    assert red.calls == [], red.calls


def test_c04_both_switches_row_present_counts_one_attempt(monkeypatch):
    """RED C04: both switches on and a row: one limit(1) read, one credit and one
    attempt."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    fake = _install_users(monkeypatch, row=_row("free", 5))
    res = _consume(uid)
    assert res["allowed"] is True, res
    assert red.store.get(_A(uid)) == 1 and red.store.get(_D(uid)) == 1, red.store
    assert len(fake.users_ops) == 1, fake.users_ops
    assert "limit" in fake.users_ops[0] and "single" not in fake.users_ops[0], fake.users_ops


def test_c05_both_switches_failed_read_at_the_attempt_cap_answers_the_retryable_503(monkeypatch):
    """RED C05: both switches on and a failed account read at the free attempt cap:
    the retryable 503 TIMEOUT envelope (never the 429); the credit the compare
    took is refunded and the attempt is not counted."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_A(uid): 9})
    _install_users(monkeypatch, row=_row("free", 0), select_raises=_read_error("connection_error"))
    out = _outcome(lambda: _consume(uid))
    assert out[0] == "raise", out
    exc = out[1]
    assert isinstance(exc, HTTPException) and exc.status_code == 503, repr(exc)
    assert exc.detail == {"code": "TIMEOUT", "error": TIMEOUT_TEXT}, exc.detail
    assert red.store.get(_A(uid)) == 9, red.store
    assert red.store.get(_D(uid), 0) == 0 and red.store.get(_M(uid), 0) == 0, red.store
    assert _attempt_evals(red) == [["eval", "attempt", [_A(uid)], ["9", str(EXPIREAT_T0)]]], red.calls


# ===========================================================================
# THE STATUS VIEW (switch B only)
# ===========================================================================
@pytest.mark.parametrize("caller", ["f", "l", "p", "t", "f_offloop", "f_riyadh"])
def test_h01_status_at_the_cap_reports_the_daily_allowance_as_used(monkeypatch, caller):
    """RED H01: with switch B on and the count at the cap, /usage/status reports the
    daily allowance as used: used.daily at least limits.daily, remaining.daily 0,
    remaining.lifetime_free 0 and used.lifetime at least limits.lifetime_free;
    every other value and the key order unchanged. f_offloop: the same on the
    ENABLE_USAGE_PATH_OFFLOOP read path; f_riyadh: the count of the Riyadh usage
    day under ENABLE_RIYADH_RESET (21:30Z is 2026-12-02 there)."""
    (tier, life, daily, monthly, count), want = H01_CASES[caller.split("_", 1)[0]]
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    day = DAY0
    if caller == "f_offloop":
        monkeypatch.setenv(OFFLOOP_ENV, "true")
    if caller == "f_riyadh":
        monkeypatch.setenv(RIYADH_ENV, "true")
        _freeze(monkeypatch, TN)
        day = DAY_RIYADH_TN
    else:
        _freeze(monkeypatch, T0)
    _install_redis(monkeypatch, {_D(uid, day): daily, _M(uid): monthly, _A(uid, day): count})
    _install_users(monkeypatch, row=_row(tier, life))
    body = _status(uid)
    assert _dumps(body) == _dumps(want), body


def test_h02_status_below_the_cap_is_the_base_body_and_one_more_read(monkeypatch):
    """RED H02: with switch B on below the cap the status body is the base body;
    the only extra call is one GET of the attempt count."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 0, _M(uid): 4, _A(uid): 8})
    _install_users(monkeypatch, row=_row("free", 7))
    body = _status(uid)
    assert _dumps(body) == _dumps(BASE_F_STATUS), body
    assert sorted(red.calls) == sorted([["get", _D(uid)], ["get", _M(uid)], ["get", _A(uid)]]), red.calls


def test_h03_status_allow_listed_account_uses_the_tester_cap(monkeypatch):
    """RED H03: for an allow-listed account the status view compares the count with
    the tester-size cap: 9 attempts leave the base body."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    monkeypatch.setenv(EXEMPT_ENV, uid)
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 0, _M(uid): 4, _A(uid): 9})
    _install_users(monkeypatch, row=_row("free", 7))
    body = _status(uid)
    assert _dumps(body) == _dumps(BASE_F_STATUS), body
    assert ["get", _A(uid)] in red.calls, red.calls


@pytest.mark.parametrize("caller", ["p", "t"])
def test_h04_status_below_the_caller_tier_cap_is_the_base_body(monkeypatch, caller):
    """RED H04: the status view compares the count with the caller's own tier cap
    (premium 30, tester 3000): one below it leaves the base body; the only extra
    call is one GET of the attempt count."""
    (tier, life, daily, monthly, count), want = H04_CASES[caller]
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): daily, _M(uid): monthly, _A(uid): count})
    _install_users(monkeypatch, row=_row(tier, life))
    body = _status(uid)
    assert _dumps(body) == _dumps(want), body
    assert sorted(red.calls) == sorted([["get", _D(uid)], ["get", _M(uid)], ["get", _A(uid)]]), red.calls


# ===========================================================================
# PINS (green at base and head)
# ===========================================================================
P01_ROWS = {"free5": ("free", 5), "free0": ("free", 0), "premium": ("premium", 100), "tester": ("tester", 0),
            "null_tier": (None, 5)}


@pytest.mark.parametrize("name", sorted(P01_ROWS))
def test_p01_switch_a_gives_the_same_result_when_the_row_reads(monkeypatch, name):
    """PIN P01: when the account row reads, switch A changes neither the consume
    result nor the Redis calls."""
    tier, life = P01_ROWS[name]
    uid = _uid()
    _freeze(monkeypatch, T0)
    outs = []
    for raw in (None, "true"):
        _set_raw(monkeypatch, SWITCH_A, raw)
        red = _install_redis(monkeypatch)
        _install_users(monkeypatch, row=_row(tier, life))
        res = _consume(uid)
        outs.append((_dumps(res), copy.deepcopy(red.calls)))
    assert outs[0] == outs[1], outs


@pytest.mark.parametrize("spelling", ["false", "0", "off", ""], ids=["false", "zero", "off", "empty"])
def test_p02_off_spellings_match_the_unset_run(monkeypatch, spelling):
    """PIN P02: both switches in each OFF spelling equal the unset run: result,
    Redis calls, users reads and log lines (an account with a row)."""
    uid = _uid()
    _freeze(monkeypatch, T0)

    def run(raw):
        _set_raw(monkeypatch, SWITCH_A, raw)
        _set_raw(monkeypatch, SWITCH_B, raw)
        red = _install_redis(monkeypatch)
        fake = _install_users(monkeypatch, row=_row("free", 5))
        with _logs(US_LOGGER) as lg:
            res = _consume(uid)
        return (_dumps(res), copy.deepcopy(red.calls), copy.deepcopy(fake.users_ops), lg.lines())

    assert run(spelling) == run(None)


def test_p03_credit_refusal_is_not_counted(monkeypatch):
    """PIN P03: a credit refusal (daily_limit) is not counted and makes no EVAL."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 3, _M(uid): 3})
    _tier(monkeypatch, "free", 5)
    res = _consume(uid)
    assert res["allowed"] is False and res["reason"] == "daily_limit", res
    assert _A(uid) not in red.store, red.store
    assert [c for c in red.calls if c[0] == "eval"] == [], red.calls


def test_p04_admin_header_path_is_unchanged(monkeypatch):
    """PIN P04: with both switches and the caller requirement on, the admin-header
    path (no bearer) compares with no account read and no Redis call."""
    admin_value = "sec2-admin-" + uuid.uuid4().hex
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    monkeypatch.setenv(U13_ENV, "true")
    monkeypatch.setenv(ADMIN_ENV_NAME, admin_value)
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    fake = _install_users(monkeypatch, row=_row("free", 5))
    paid = _stub_routes(monkeypatch)
    resp = _client().post("/api/v1/text/compare", json={"query": _Q}, headers={"X-Admin-Key": admin_value})
    assert resp.status_code == 200, (resp.status_code, resp.text[:300])
    assert fake.users_ops == [], fake.users_ops
    assert red.calls == [], red.calls
    assert paid.counts["compare"] == 1, paid.counts


def test_p06_service_timeout_answer_is_unchanged_with_both_switches(monkeypatch):
    """PIN P06: with both switches on and a row, the service's own TIMEOUT answer
    (its error text) and its credit refund are unchanged (after the drain)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    _install_users(monkeypatch, row=_row("free", 5))
    _stub_routes(monkeypatch, result=FAIL_RESULT)
    with _as_user(_user(uid)):
        with TestClient(app_main.app, raise_server_exceptions=False) as client:
            resp = _req(client, "text_post")
    assert resp.status_code == 503, (resp.status_code, resp.text[:300])
    body = resp.json()
    assert body.get("code") == "TIMEOUT" and body.get("error") == FAIL_TEXT, body
    assert red.store.get(_D(uid), 0) == 0, red.store


def test_p08_lifetime_increment_failure_line_is_unchanged(monkeypatch):
    """PIN P08: with switch A on, a failed lifetime increment keeps its one ERROR
    line; the RPC runs once and no users read follows."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    fake = _install_users(monkeypatch, row=_row("free", 5), rpc_raises=_read_error("api_error"))
    with _logs(US_LOGGER) as lg:
        asyncio.run(us.record_lifetime_comparison(uid, SESSION_VALUE))
    errors = [msg for lvl, msg in lg.lines() if lvl == "ERROR"]
    assert len(errors) == 1 and errors[0].startswith("Failed to record lifetime comparison for "), errors
    assert fake.rpc_calls == [("increment_lifetime_comparisons", {"target_user_id": uid})], fake.rpc_calls
    assert fake.users_ops == [], fake.users_ops


def test_p09_status_with_switch_b_off_is_the_base_read(monkeypatch):
    """PIN P09: with switch B off (switch A on) the status body, its users read
    (select, eq, single) and its Redis reads are the base ones, at any count."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 0, _M(uid): 4, _A(uid): 9})
    fake = _install_users(monkeypatch, row=_row("free", 7))
    body = _status(uid)
    assert _dumps(body) == _dumps(BASE_F_STATUS), body
    assert fake.users_ops == [["select", "eq", "single"]], fake.users_ops
    assert red.calls == [["get", _D(uid)], ["get", _M(uid)]], red.calls


@pytest.mark.parametrize("site", ["url_post", "url_get", "image"])
def test_p10_unmetered_routes_read_nothing_with_switch_b_off(monkeypatch, site):
    """PIN P10: metering off and switch B off (switch A on): link and camera make no
    account read and no Redis call."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch)
    fake = _install_users(monkeypatch, row=_row("free", 5))
    _stub_routes(monkeypatch)
    with _as_user(_user(uid)):
        resp = _req(_client(), site)
    assert resp.status_code == 200, (resp.status_code, resp.text[:300])
    assert fake.users_ops == [], fake.users_ops
    assert red.calls == [], red.calls


def test_p11_status_count_read_failure_returns_the_base_body(monkeypatch):
    """PIN P11: with switch B on and the count at the cap, a failed GET of the
    count returns the base status body."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch, {_D(uid): 0, _M(uid): 4, _A(uid): 9}, get_raises={_A(uid)})
    _install_users(monkeypatch, row=_row("free", 7))
    body = _status(uid)
    assert _dumps(body) == _dumps(BASE_F_STATUS), body


def test_p12_strict_read_keeps_the_referral_reset(monkeypatch):
    """PIN P12: with switch A on, a row whose referral bonus reset date has passed
    is reset by the usage gate's account read: one users update follows the read.
    The clock stays real here (the reset parses the stored date)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _install_redis(monkeypatch)
    row = _row("free", 5)
    row["referral_bonus_comparisons_this_month"] = 4
    row["referral_bonus_reset_at"] = "2020-01-01T00:00:00+00:00"
    fake = _install_users(monkeypatch, row=row)
    res = _consume(uid)
    assert res["allowed"] is True, res
    assert len(fake.users_ops) == 2, fake.users_ops
    assert fake.users_ops[1] == ["update", "eq"], fake.users_ops


def test_p13_readable_row_at_the_daily_limit_keeps_the_daily_limit_result(monkeypatch):
    """PIN P13: with switch A on and a readable row, a free account at its daily
    limit keeps the daily_limit result (the route's 429); a row whose values equal
    the failed-read defaults is still a readable row."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 3})
    _install_users(monkeypatch, row=_row("free", 3))
    out = _outcome(lambda: _consume(uid))
    assert out[0] == "return", out
    assert out[1] == {"allowed": False, "reason": "daily_limit", "tier": "free", "consumed": False,
                      "remaining": {"daily": 0, "monthly": 10, "lifetime_free": 0}}, out[1]
    assert red.store.get(_D(uid)) == 3, red.store
