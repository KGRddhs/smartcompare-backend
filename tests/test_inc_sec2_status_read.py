"""INC-SEC-2 USAGE-GATE: /usage/status rows of ENABLE_COMPARE_ATTEMPT_CAP.

With ENABLE_COMPARE_ATTEMPT_CAP on, /usage/status reads the account row with the
checked .limit(1) form; when that read gives no row, the attempt view is not
applied and nothing raises. With the switch off the status is unchanged.

RED rows (fail before the status read takes the checked form, on an assertion
only): S01-S05. PIN rows (green before and after it): S06-S08.

Hermetic: Redis and Supabase are in-file fakes, no network, no credential
value; every id is a fresh uuid per test.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from postgrest.exceptions import APIError

import app.main as app_main  # before any other app module: the dotenv guard (load_dotenv at import)
from app.api.auth_routes import get_current_user, get_optional_user
from app.services import usage_service as us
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
ENTITLEMENT_WORD = "ENTITLEMENT_READ_FAILED"
SESSION_VALUE = "sec2-synthetic-session"

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
DAY0 = "2026-12-01"
MONTH0 = "2026-12"

# (lifetime, daily used, monthly used) of the premium and tester rows.
ROWS = {
    "premium": (100, 1, 20),
    "tester": (0, 0, 0),
}
# The attempt count one below each tier's own cap (factor 3).
BELOW_OWN_CAP = {"premium": 29, "tester": 2999}
OWN_CAP = {"premium": 30, "tester": 3000}
FREE_CAP = 9

# The base /usage/status body of a readable premium row (lifetime 100, daily 1,
# monthly 20) below its cap, and the attempt view of the two rows at their caps.
PREMIUM_BODY = {
    "tier": "premium",
    "used": {"daily": 1, "monthly": 20, "lifetime": 100},
    "limits": {"daily": 10, "monthly": 70, "monthly_base": 70, "monthly_bonus": 0, "lifetime_free": 0},
    "remaining": {"daily": 9, "monthly": 50, "lifetime_free": 0},
}
VIEW_AT_OWN_CAP = {
    "premium": {
        "tier": "premium",
        "used": {"daily": 10, "monthly": 20, "lifetime": 100},
        "limits": {"daily": 10, "monthly": 70, "monthly_base": 70, "monthly_bonus": 0, "lifetime_free": 0},
        "remaining": {"daily": 0, "monthly": 50, "lifetime_free": 0},
    },
    "tester": {
        "tier": "tester",
        "used": {"daily": 1000, "monthly": 0, "lifetime": 0},
        "limits": {"daily": 1000, "monthly": 30000, "monthly_base": 30000, "monthly_bonus": 0,
                   "lifetime_free": 0},
        "remaining": {"daily": 0, "monthly": 30000, "lifetime_free": 0},
    },
}


def _unread_body(daily, monthly):
    """The status body these rows expect when the checked read gives no row."""
    return {
        "tier": "free",
        "used": {"daily": daily, "monthly": monthly, "lifetime": 0},
        "limits": {"daily": 3, "monthly": 10, "monthly_base": 10, "monthly_bonus": 0, "lifetime_free": 3},
        "remaining": {"daily": 3, "monthly": 10, "lifetime_free": 3},
    }


def _uid():
    return str(uuid.uuid4())


def _D(uid, day=DAY0):
    return "usage:daily:%s:%s" % (uid, day)


def _M(uid, month=MONTH0):
    return "usage:monthly:%s:%s" % (uid, month)


def _A(uid, day=DAY0):
    return "usage:attempts:%s:%s" % (uid, day)


def _row(tier, life):
    return {"subscription_tier": tier, "lifetime_comparisons_used": life,
            "referral_bonus_comparisons_this_month": 0, "referral_bonus_reset_at": None}


def _dumps(obj):
    """Insertion-order JSON: equality of two dumps asserts values AND key order."""
    return json.dumps(obj, default=str)


def _outcome(fn):
    try:
        return ("return", fn())
    except Exception as exc:  # noqa: BLE001 - the row reads the outcome
        return ("raise", exc)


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
def _sec2_status_env(monkeypatch):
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
# the frozen clock (the S81-09 FakeDT pattern on usage_service.datetime)
# ---------------------------------------------------------------------------
class FakeDT:
    current = T0

    @classmethod
    def now(cls, tz=None):
        return cls.current


def _freeze(mp, at):
    FakeDT.current = at
    mp.setattr(us, "datetime", FakeDT)


# ---------------------------------------------------------------------------
# the recording Redis fake (GET only is used by the status path)
# ---------------------------------------------------------------------------
class FakeRedis:
    def __init__(self, store=None, *, get_raises=()):
        self.store = dict(store or {})
        self.calls = []
        self._get_raises = set(get_raises)

    def get(self, key):
        self.calls.append(["get", key])
        if key in self._get_raises:
            raise ConnectionError("sec2 probe get outage")
        value = self.store.get(key)
        return None if value is None else str(value)


def _install_redis(mp, store=None, **kw):
    red = FakeRedis(store, **kw)
    mp.setattr(us, "redis_client", red, raising=False)
    return red


# ---------------------------------------------------------------------------
# the users client (the T1c _Chain pattern, recording ops)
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

    def __init__(self, client, table=None):
        self._client = client
        self._table = table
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
    raised by every users select."""

    def __init__(self, row=None, select_raises=None):
        self.row = row
        self.select_raises = select_raises
        self.users_ops = []

    def table(self, name):
        return _Chain(self, table=name)

    def _answer(self, chain):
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


def _install_users(mp, row=None, select_raises=None):
    fake = _UsersClient(row=row, select_raises=select_raises)
    mp.setattr(us, "get_admin_supabase_client", lambda: fake, raising=False)
    return fake


# ---------------------------------------------------------------------------
# log capture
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


# ===========================================================================
# RED rows: with ENABLE_COMPARE_ATTEMPT_CAP on, an account read that did not
# read the row shows no attempt view and makes no extra read
# ===========================================================================
S01_CASES = [("premium", "api_error"), ("premium", "connection_error"),
             ("tester", "api_error"), ("tester", "connection_error")]


@pytest.mark.parametrize("tier,kind", S01_CASES, ids=[
    "premium_api_error", "premium_connection_error", "tester_api_error", "tester_connection_error"])
def test_s01_status_after_a_failed_account_read_has_no_attempt_view(monkeypatch, tier, kind):
    """RED S01: switch B on, a premium or tester row whose status read fails, the
    count at the free attempt cap (below the row's own cap): no attempt view and
    no read of the attempt count."""
    life, daily, monthly = ROWS[tier]
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): daily, _M(uid): monthly, _A(uid): FREE_CAP})
    _install_users(monkeypatch, row=_row(tier, life), select_raises=_read_error(kind))
    out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert _dumps(out[1]) == _dumps(_unread_body(daily, monthly)), out[1]
    assert ["get", _A(uid)] not in red.calls, red.calls


@pytest.mark.parametrize("tier", ["premium", "tester"])
def test_s02_failed_account_read_below_the_tier_cap_has_no_attempt_view(monkeypatch, tier):
    """RED S02: switch B on, a premium or tester row whose status read fails, the
    count one below the row's own cap: no attempt view."""
    life, daily, monthly = ROWS[tier]
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch, {_D(uid): daily, _M(uid): monthly, _A(uid): BELOW_OWN_CAP[tier]})
    _install_users(monkeypatch, row=_row(tier, life), select_raises=_read_error("connection_error"))
    out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert _dumps(out[1]) == _dumps(_unread_body(daily, monthly)), out[1]


@pytest.mark.parametrize("count", [FREE_CAP, BELOW_OWN_CAP["tester"]], ids=["at_free_cap", "below_tester_cap"])
def test_s03_status_with_no_account_row_has_no_attempt_view(monkeypatch, count):
    """RED S03: switch B on and a status read that finds no row: no attempt view,
    nothing raised, and no read of the attempt count."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 0, _M(uid): 0, _A(uid): count})
    _install_users(monkeypatch, row=None)
    out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert _dumps(out[1]) == _dumps(_unread_body(0, 0)), out[1]
    assert ["get", _A(uid)] not in red.calls, red.calls


def test_s04_status_read_under_switch_b_is_one_limit_read(monkeypatch):
    """RED S04: switch B on and a readable premium row below its cap: the base
    body, read with one checked limit(1) read (no single)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch, {_D(uid): 1, _M(uid): 20, _A(uid): BELOW_OWN_CAP["premium"]})
    fake = _install_users(monkeypatch, row=_row("premium", 100))
    out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert _dumps(out[1]) == _dumps(PREMIUM_BODY), out[1]
    assert len(fake.users_ops) == 1, fake.users_ops
    assert "limit" in fake.users_ops[0] and "single" not in fake.users_ops[0], fake.users_ops


def test_s05_failed_account_read_on_the_pool_path_has_no_attempt_view(monkeypatch):
    """RED S05: the same as S01 on the ENABLE_USAGE_PATH_OFFLOOP read path."""
    life, daily, monthly = ROWS["premium"]
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    monkeypatch.setenv(OFFLOOP_ENV, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch, {_D(uid): daily, _M(uid): monthly, _A(uid): FREE_CAP})
    _install_users(monkeypatch, row=_row("premium", life), select_raises=_read_error("connection_error"))
    out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert _dumps(out[1]) == _dumps(_unread_body(daily, monthly)), out[1]


# ===========================================================================
# PIN rows (green before and after the status read change)
# ===========================================================================
@pytest.mark.parametrize("tier", ["premium", "tester"])
def test_s06_readable_row_at_its_own_cap_keeps_the_view(monkeypatch, tier):
    """PIN S06: switch B on and a readable premium or tester row at its own cap: the
    attempt view (the daily allowance reported as used)."""
    life, daily, monthly = ROWS[tier]
    uid = _uid()
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch, {_D(uid): daily, _M(uid): monthly, _A(uid): OWN_CAP[tier]})
    _install_users(monkeypatch, row=_row(tier, life))
    out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert _dumps(out[1]) == _dumps(VIEW_AT_OWN_CAP[tier]), out[1]


def test_s07_switch_b_off_keeps_the_status_read_and_body(monkeypatch):
    """PIN S07: switch B off and a readable premium row at its own cap: the status
    read, the body and the two counter reads are unchanged."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    _freeze(monkeypatch, T0)
    red = _install_redis(monkeypatch, {_D(uid): 1, _M(uid): 20, _A(uid): OWN_CAP["premium"]})
    fake = _install_users(monkeypatch, row=_row("premium", 100))
    out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert _dumps(out[1]) == _dumps(PREMIUM_BODY), out[1]
    assert fake.users_ops == [["select", "eq", "single"]], fake.users_ops
    assert red.calls == [["get", _D(uid)], ["get", _M(uid)]], red.calls


@pytest.mark.parametrize("case", ["no_row", "read_error"])
def test_s08_status_of_an_unread_account_never_raises_or_logs_the_gate_line(monkeypatch, case):
    """PIN S08: both switches on and a status read that did not read the row: the
    status returns a body (no 503) and logs no ENTITLEMENT_READ_FAILED line (that
    line belongs to the usage gate)."""
    uid = _uid()
    monkeypatch.setenv(SWITCH_A, "true")
    monkeypatch.setenv(SWITCH_B, "true")
    _freeze(monkeypatch, T0)
    _install_redis(monkeypatch, {_D(uid): 0, _M(uid): 0, _A(uid): FREE_CAP})
    if case == "no_row":
        _install_users(monkeypatch, row=None)
    else:
        _install_users(monkeypatch, row=_row("premium", 100), select_raises=_read_error("api_error"))
    with _logs(US_LOGGER) as lg:
        out = _outcome(lambda: _status(uid))
    assert out[0] == "return", out
    assert out[1]["tier"] == "free", out[1]
    assert [r for r in lg.lines() if r[1].startswith(ENTITLEMENT_WORD)] == [], lg.records
