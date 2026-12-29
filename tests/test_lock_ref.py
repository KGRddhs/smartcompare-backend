"""LOCK-REF: the reference for an account in the sign-in lockout.

`account_code(email)` in app/services/auth_throttle.py makes it from the address in small letters and
the server's key: 32 hex digits, or None without a key. With a key the lockout's counter and its audit
rows use it. One line at startup says whether a key is there. The request limits
(ENABLE_AUTH_THROTTLE_V2) are off here; tests/test_s81_s24_auth_throttle.py has the lockout's rows with
them on.

Every address, key and answer in this file is invented. No row opens a connection.
"""

import ast
import asyncio
import hashlib
import hmac
import logging
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import auth_routes
from app.main import app
from app.middleware.rate_limiter import limiter
from app.services import auth_service, auth_throttle

APP = Path(__file__).resolve().parents[1] / "app"
PEPPER_ENV = "AUTH_THROTTLE_" + "PEPPER"
ONE, TWO = "lock-row-" + "k" * 8, "lock-row-" + "m" * 8
ODD = chr(0xD800)  # a character that cannot be encoded

ADDRESS = "nadia.row" + "@" + "example.com"
OTHER = "omar.row" + "@" + "example.com"
FIXED = "12a23a667cbd0be3e9c4307d6001c3bb"  # the reference of ADDRESS under ONE
RIGHT, WRONG = "Right" + "word" + "1234", "Wrong" + "word" + "1234"
LOCKED = {
    "success": False,
    "error": "Account temporarily locked due to too many failed attempts",
    "code": "ACCOUNT_LOCKED",
    "retry_after_seconds": 900,
}
ROUTES = {
    "login": ("POST", "/api/v1/auth/login", "login_user"),
    "email": ("PUT", "/api/v1/auth/email", "update_user_email"),
    "password": ("PUT", "/api/v1/auth/password", "change_user_password"),
}
with_and_without = pytest.mark.parametrize("key", [ONE, None], ids=["key", "no-key"])
every_route = pytest.mark.parametrize("route", list(ROUTES))


def _by_hand(address, key=ONE):
    """The reference, made here without the app's own function."""
    message = "lock:" + address.strip().lower()
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()[:32]


def _lines(caplog):
    """What the app itself wrote to the log."""
    return [r.getMessage() for r in caplog.records if r.name.startswith("app.")]


def _short(address):
    return hashlib.sha256(address.lower().encode()).hexdigest()[:16]


def _new(name):
    assert hasattr(auth_throttle, name), name + " is missing"
    return getattr(auth_throttle, name)


def _set_key(monkeypatch, value):
    """The server's key for this row; ODD comes through getenv, since no environment can hold it."""
    if value is None:
        monkeypatch.delenv(PEPPER_ENV, raising=False)
    elif value == ODD:
        real = os.getenv
        monkeypatch.setattr(
            os,
            "getenv",
            lambda name, *rest: value if name == PEPPER_ENV else real(name, *rest),
        )
    else:
        monkeypatch.setenv(PEPPER_ENV, value)


class Cache:
    """A small cache. `touched` holds the key of every command; one that is `down` answers none."""

    def __init__(self):
        self.data, self.ends, self.touched, self.down = {}, {}, [], False

    def _at(self, key):
        self.touched.append(key)
        if self.down:
            raise ConnectionError("no answer")
        return key

    def get(self, key):
        return self.data.get(self._at(key))

    def set(self, key, value, nx=False, ex=None):
        if self._at(key) not in self.data or not nx:
            self.data[key], self.ends[key] = str(value), ex

    def incr(self, key):
        self.data[key] = str(int(self.data.get(self._at(key), "0")) + 1)
        return int(self.data[key])

    def expire(self, key, seconds, nx=False):
        if not (self.ends.get(self._at(key)) and nx):
            self.ends[key] = seconds

    def ttl(self, key):
        return self.ends.get(self._at(key)) or -1

    def delete(self, key):
        self.data.pop(self._at(key), None)


class Doors:
    """The three routes that ask for a password: invented services behind them, the small cache, and a
    list in place of the audit table. `asked` names the service of every password check.
    """

    def __init__(self, monkeypatch, client):
        self.client, self.cache, self.rows, self.asked = client, Cache(), [], []
        self.session = {"id": "row-user", "email": ADDRESS}
        monkeypatch.delenv(auth_throttle.FLAG, raising=False)
        monkeypatch.setattr(auth_service, "redis_client", self.cache)
        monkeypatch.setattr(auth_routes, "log_audit_event", self._audit)
        monkeypatch.setitem(
            app.dependency_overrides,
            auth_routes.get_current_user,
            lambda: dict(self.session),
        )
        for _, _, service in ROUTES.values():
            monkeypatch.setattr(auth_routes, service, self._service(service))

    def _audit(self, **row):
        self.rows.append(row)
        return asyncio.sleep(0)

    def _service(self, name):
        async def check(*given):
            self.asked.append(name)
            if RIGHT in given:
                return {"success": True, "user": {"id": "row-user"}}
            return {"success": False, "error": "Invalid email or password"}

        return check

    def knock(self, route, password=WRONG, address=ADDRESS):
        """One call. The limit of five calls a minute is not what these rows are about."""
        limiter.reset()
        self.session["email"] = address
        body = {
            "login": {"email": address, "password": password},
            "email": {"current_password": password, "new_email": OTHER},
            "password": {
                "current_password": password,
                "new_password": "Other" + "word" + "1234",
            },
        }[route]
        method, path, _ = ROUTES[route]
        return self.client.request(method, path, json=body)

    def fail(self, route, times, address=ADDRESS):
        """Wrong passwords that all reach the password check."""
        before = len(self.asked)
        answers = [self.knock(route, address=address).status_code for _ in range(times)]
        assert answers == [401 if route == "login" else 400] * times
        assert len(self.asked) == before + times

    def is_shut(self, route, address=ADDRESS):
        """Even the right password is refused, and nobody looks at it."""
        before = len(self.asked)
        answer = self.knock(route, RIGHT, address)
        told = answer.json()
        assert told.pop("request_id")
        assert (answer.status_code, told) == (429, LOCKED)
        assert answer.headers["retry-after"] == "900"
        assert len(self.asked) == before

    def lockouts(self):
        return [row for row in self.rows if row["event_type"] == "brute_force_lockout"]


@pytest.fixture
def doors(monkeypatch):
    with TestClient(app) as client:
        yield Doors(monkeypatch, client)


# --------------------------------------------------------------------------- the reference
def test_l1_one_reference_for_one_account(monkeypatch):
    _set_key(monkeypatch, ONE)
    code = _new("account_code")
    same = {
        code(a)
        for a in (ADDRESS, ADDRESS.upper(), "Nadia.Row@Example.com", f"  {ADDRESS}\n")
    }
    others = {
        code(a)
        for a in (OTHER, ADDRESS.replace("@", "+x@"), ADDRESS.replace(".row", ""))
    }
    assert len(same) == 1 and len(others) == 3 and not same & others


def test_l2_the_form_of_the_reference(monkeypatch):
    _set_key(monkeypatch, f" {ONE} ")
    code = _new("account_code")(ADDRESS)
    assert code == FIXED == _by_hand(ADDRESS)
    assert re.fullmatch("[0-9a-f]{32}", code)
    other = auth_throttle.digest(ADDRESS)
    assert re.fullmatch("[0-9a-f]{32}", other) and other != code
    _set_key(monkeypatch, TWO)
    assert _new("account_code")(ADDRESS) == _by_hand(ADDRESS, TWO) != code


@pytest.mark.parametrize(
    "address, key",
    [(a, ONE) for a in (None, 7, "", "  ", ODD + ADDRESS)]
    + [(ADDRESS, k) for k in (None, "", "  ", ODD)],
)
def test_l3_no_reference_and_no_line(monkeypatch, caplog, address, key):
    auth_throttle._reset_pepper_warning()
    caplog.set_level(logging.DEBUG)
    _set_key(monkeypatch, key)
    assert _new("account_code")(address) is None
    assert _lines(caplog) == []
    # the request limits say once that they have no key
    _set_key(monkeypatch, None)
    assert [auth_throttle.digest(ADDRESS) for _ in range(2)] == [None, None]
    assert _lines(caplog) == ["[AUTH_THROTTLE] pepper unset"]


def test_l3b_what_is_no_text_has_no_digest(monkeypatch):
    _set_key(monkeypatch, ONE)
    assert [auth_throttle.digest(value) for value in (None, 7, b"x")] == [None] * 3


# --------------------------------------------------------------------------- the counter's key
def test_l4_the_counter_uses_the_reference(monkeypatch):
    _set_key(monkeypatch, ONE)
    for address in (ADDRESS, ADDRESS.upper()):
        assert auth_service._login_attempt_key(address) == "failed_login:" + _by_hand(
            ADDRESS
        )


@pytest.mark.parametrize(
    "address, key",
    [(ADDRESS, k) for k in (None, "", "  ", ODD)]
    + [(ADDRESS.upper(), None), ("", ONE), ("  ", ONE)],
)
def test_l5_the_counter_without_a_reference(monkeypatch, address, key):
    _set_key(monkeypatch, key)
    assert auth_service._login_attempt_key(address) == "failed_login:" + _short(address)


# --------------------------------------------------------------------------- the lockout
@with_and_without
@every_route
def test_l6_five_wrong_passwords_shut_the_account(monkeypatch, doors, route, key):
    _set_key(monkeypatch, key)
    doors.fail(route, 5)
    doors.is_shut(route)


@with_and_without
@every_route
def test_l6b_a_right_password_clears_the_count(monkeypatch, doors, route, key):
    _set_key(monkeypatch, key)
    doors.fail(route, 4)
    assert doors.knock(route, RIGHT).status_code == 200
    assert doors.cache.data == {}
    doors.fail(route, 5)
    doors.is_shut(route)


@with_and_without
def test_l6c_one_account_at_all_routes_and_in_all_letters(monkeypatch, doors, key):
    _set_key(monkeypatch, key)
    for route, address in (
        ("login", "Nadia.Row@Example.com"),
        ("email", ADDRESS.upper()),
    ):
        doors.fail(route, 2, address)
    assert doors.knock("password", RIGHT).status_code == 200
    assert doors.cache.data == {}
    for route in ("login", "email", "password", "login", "email"):
        doors.fail(route, 1, ADDRESS.upper())
    for route in ROUTES:
        doors.is_shut(route)
    doors.fail("login", 1, OTHER)


@with_and_without
@every_route
def test_l7_a_cache_that_does_not_answer_shuts_nobody_out(
    monkeypatch, doors, route, key
):
    _set_key(monkeypatch, key)
    doors.cache.down = True
    doors.fail(route, 6)
    assert doors.lockouts() == []


@pytest.mark.parametrize("route", ["email", "password"])
def test_l8_a_session_without_an_address(monkeypatch, doors, route):
    _set_key(monkeypatch, ONE)
    name = "failed_login:" + _short("")
    doors.cache.data[name], doors.cache.ends[name] = "5", 900
    doors.is_shut(route, None)
    assert set(doors.cache.touched) == {name}
    assert [row["details"] for row in doors.lockouts()] == [{"account_code": None}]


def test_l9_two_keys_have_two_counters(monkeypatch, doors):
    for key in (ONE, TWO):
        _set_key(monkeypatch, key)
        doors.cache.touched.clear()
        doors.fail("login", 1)
        assert doors.knock("login", RIGHT).status_code == 200
        doors.fail("login", 5)
        doors.is_shut("login")
        assert set(doors.cache.touched) == {"failed_login:" + _by_hand(ADDRESS, key)}


# --------------------------------------------------------------------------- the audit rows and the log
@with_and_without
@every_route
def test_l10_the_audit_row_of_a_lockout(monkeypatch, doors, caplog, route, key):
    caplog.set_level(logging.DEBUG)
    _set_key(monkeypatch, key)
    doors.fail(route, 5)
    doors.is_shut(route)
    (row,) = doors.lockouts()
    assert row["details"] == {"account_code": key and _by_hand(ADDRESS)}
    assert row["endpoint"] == ROUTES[route][1]
    lines = "\n".join(r.getMessage() for r in caplog.records).lower()
    for text in (ADDRESS, ADDRESS.split("@")[0], ONE):
        assert text not in lines and text not in repr(doors.rows).lower()
    (counter,) = set(doors.cache.touched)
    assert counter.partition(":")[2] not in lines


@pytest.mark.parametrize(
    "key, keyed",
    [
        (ONE, "true"),
        (f" {ONE} ", "true"),
        (None, "false"),
        ("", "false"),
        ("  ", "false"),
        (ODD, "false"),
    ],
)
def test_l11_the_line_at_startup(monkeypatch, caplog, key, keyed):
    caplog.set_level(logging.DEBUG)
    _set_key(monkeypatch, key)
    with TestClient(app):
        pass
    told = [(r.levelno, r.getMessage()) for r in caplog.records]
    found = [line for line in told if line[1].startswith("[account-code]")]
    assert found == [(logging.INFO, "[account-code] keyed=" + keyed)]
    assert not [line for line in told if ONE in line[1]]


def test_l12_no_line_of_the_request_limits_while_they_are_off(monkeypatch, caplog):
    auth_throttle._reset_pepper_warning()
    caplog.set_level(logging.DEBUG)
    _set_key(monkeypatch, None)
    with TestClient(app) as client:
        doors = Doors(monkeypatch, client)
        doors.fail("login", 5)
        doors.is_shut("login")
    assert not [r for r in caplog.records if "[AUTH_THROTTLE]" in r.getMessage()]


# --------------------------------------------------------------------------- where hashlib is used
def _places(text):
    """The name of the function around every use of hashlib ("module": outside of all functions)."""
    found = []
    for part in ast.parse(text).body:
        for node in ast.walk(part):
            if isinstance(node, ast.Name) and node.id == "hashlib":
                found.append(getattr(part, "name", "module"))
            if isinstance(node, ast.ImportFrom) and node.module == "hashlib":
                found.append("from hashlib")
    return found


def test_l13_where_hashlib_is_used():
    routes, service = (
        (APP / name).read_text(encoding="utf-8")
        for name in ("api/auth_routes.py", "services/auth_service.py")
    )
    assert _places(routes) == [] and "hashlib" not in routes
    assert _places(service) == [
        "_revoke_token",
        "_is_token_revoked",
        "_login_attempt_key",
    ]
