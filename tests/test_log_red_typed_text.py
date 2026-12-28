"""LOG-RED: the log lines that name a comparison's request text carry its tag (typed_text_tag).

T rows: the tag itself. S row: the line at startup says whether the tags carry a code. F rows: no
log call of the three files receives a request text (TYPED_NAMES) as it is. L rows: thirteen of the
fourteen lines are made to fire with an invented request in the phone's form, two typed halves; the
line holds the tag, and no line of the row holds a word of the text (l9 reads its own line only).
The route's line for a POST is held by the S81-10 golden.
"""

import ast
import asyncio
import hashlib
import hmac
import logging
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("OPENAI_API_KEY", "sk-test-dummy")

from app import main as app_main
from app.api import text_routes
from app.services import extraction_service, structured_comparison_service as scs
from app.utils.typed_text import typed_text_keyed, typed_text_tag
from tests import test_m13_04_full_stream_deadline as m13

ROOT = Path(__file__).resolve().parent.parent
PEPPER_ENV = "DEVICE_KEY_PEPPER"
PEPPER = "-".join(("log", "red", "synthetic"))
HALVES = ("zorvex quillane perfume", "mirathe oldunby perfume")
TYPED = " vs ".join(HALVES)
WORDS = ("zorvex", "quillane", "mirathe", "oldunby")


def _expected(text, pepper=PEPPER):
    code = hmac.new(pepper.encode(), ("typed-text:v1:" + text).encode(), hashlib.sha256)
    return "query_hash=%s length=%d" % (code.hexdigest()[:12], len(text))


# --------------------------------------------------------------------------- T: the tag
@pytest.mark.parametrize(
    "text",
    [
        TYPED,
        "a",
        " ",
        "\u0639\u0637\u0631",
        "\U0001f9f4",
        "x" * 5000,
        "zorvex\nquillane",
        "\r\n",
    ],
)
def test_t1_a_keyed_code_and_the_length(monkeypatch, text):
    monkeypatch.setenv(PEPPER_ENV, " %s " % PEPPER)
    assert typed_text_tag(text) == _expected(text)
    assert len(typed_text_tag(text).splitlines()) == 1
    monkeypatch.setenv(PEPPER_ENV, "another")
    assert typed_text_tag(text) == _expected(text, "another") != _expected(text)


@pytest.mark.parametrize("pepper", [None, "", "  ", "\ud800"])
def test_t2_no_key_gives_no_code(monkeypatch, pepper):
    monkeypatch.setattr(os, "getenv", lambda name, default=None: pepper)
    assert typed_text_tag(TYPED) == "query_hash=none length=%d" % len(TYPED)
    assert typed_text_keyed() is False


@pytest.mark.parametrize(
    "text, length", [("", 0), (None, 0), (["zorvex"], 0), ("zorvex \ud800", 8)]
)
def test_t3_a_text_without_a_code(monkeypatch, text, length):
    monkeypatch.setenv(PEPPER_ENV, PEPPER)
    assert typed_text_tag(text) == "query_hash=none length=%d" % length


# --------------------------------------------------------------------------- S: the startup
@pytest.mark.parametrize("pepper, keyed", [(PEPPER, "true"), (" ", "false")])
def test_s1_the_line_at_startup(monkeypatch, caplog, pepper, keyed):
    monkeypatch.setenv(PEPPER_ENV, pepper)
    caplog.set_level(logging.DEBUG)
    with TestClient(app_main.app):
        pass
    lines = [r.getMessage() for r in caplog.records]
    found = [line for line in lines if line.startswith("[typed-text]")]
    assert found == ["[typed-text] keyed=" + keyed]
    assert not [line for line in lines if PEPPER in line]


# --------------------------------------------------------------------------- F: the fence
#: The names that a request text goes by in the three files.
TYPED_NAMES = (
    "query",
    "q",
    "product_a",
    "product_b",
    "product1",
    "product2",
    "explicit_pair",
)


def _as_it_is(node):
    """True when a log argument holds the request text itself, not its length or its tag."""
    if isinstance(node, ast.Call) and getattr(node.func, "id", None) in (
        "len",
        "typed_text_tag",
    ):
        return False
    if isinstance(node, ast.Name):
        return node.id in TYPED_NAMES
    if isinstance(node, ast.Attribute) and node.attr in TYPED_NAMES:
        return True
    return any(_as_it_is(child) for child in ast.iter_child_nodes(node))


@pytest.mark.parametrize(
    "path",
    [
        "app/api/text_routes.py",
        "app/services/extraction_service.py",
        "app/services/structured_comparison_service.py",
    ],
)
def test_f1_no_log_call_receives_the_request_text(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    calls = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and getattr(n.func.value, "id", None) == "logger"
    ]
    assert len(calls) > 10
    values = [
        (call.lineno, value)
        for call in calls
        for value in [*call.args, *(k.value for k in call.keywords)]
    ]
    assert [line for line, value in values if _as_it_is(value)] == []


@pytest.mark.parametrize(
    "said, seen",
    [
        ("%s", True),
        ("body.%s", True),
        ("%s.strip()[:40]", True),
        ("f'for {%s!r}'", True),
        ("{'text': [region, %s or '']}", True),
        ("len(%s)", False),
        ("typed_text_tag(body.%s)", False),
        ("'%s'", False),
        ("request.%s_id", False),
    ],
)
def test_f2_what_the_fence_sees(said, seen):
    for name in TYPED_NAMES:
        assert _as_it_is(ast.parse(said % name, mode="eval").body) is seen, name


# --------------------------------------------------------------------------- L: the lines
@pytest.fixture
def log(monkeypatch, caplog):
    monkeypatch.setenv(PEPPER_ENV, PEPPER)
    caplog.set_level(logging.DEBUG)

    def check(*starts):
        lines = [r.getMessage() for r in caplog.records]
        for line in lines:
            assert not [word for word in WORDS if word in line.lower()], line
            assert PEPPER not in line
        for start in starts:
            assert [
                line for line in lines if start in line and _expected(TYPED) in line
            ], (start, lines)

    return check


@pytest.fixture
def service(monkeypatch):
    svc = scs.StructuredComparisonService()
    monkeypatch.setattr(scs, "STREAM_HARD_CAP_SECONDS", 0.05)
    monkeypatch.setattr(
        scs,
        "_resolve_pair_category",
        AsyncMock(return_value=("fragrances", False, None)),
    )
    monkeypatch.setattr(svc, "_partial_has_usable_data", lambda: False)
    monkeypatch.setattr(svc, "_build_partial_response", lambda **_kw: {"success": True})
    return svc


async def _hang(*_a, **_kw):
    await asyncio.sleep(30)


def _stream(svc):
    async def run():
        return [
            event
            async for event in svc.compare_from_text_streaming(
                TYPED, explicit_pair=HALVES
            )
        ]

    return asyncio.run(run())


def _whole(svc):
    return asyncio.run(svc.compare_from_text(TYPED, explicit_pair=HALVES))


def test_l1_the_ai_service_is_shut_off(monkeypatch, log, service):
    monkeypatch.setattr(scs, "_llm_preflight_short_circuits", lambda: True)
    assert _whole(service)["success"] is False
    assert _stream(service)[0][0] == "error"
    log("short-circuiting compare for ", "short-circuiting streaming compare for ")


def test_l2_the_time_limit(monkeypatch, log, service):
    monkeypatch.setattr(service, "_compare_from_text_impl", _hang)
    assert _whole(service)["success"] is False
    monkeypatch.setattr(service, "_partial_has_usable_data", lambda: True)
    assert _whole(service)["success"] is True
    log(
        "no usable partial; returning graceful timeout",
        "returning best-available PARTIAL (success:true)",
    )


def test_l3_the_time_limit_with_every_race_cut(monkeypatch, log, service):
    async def impl(*_a, **_kw):
        service._partial_product_data = [{}, {}]
        await asyncio.sleep(30)

    monkeypatch.setattr(service, "_compare_from_text_impl", impl)
    monkeypatch.setattr(service, "_cap_all_data_races_timed_out", lambda: True)
    monkeypatch.setattr(service, "_cap_timeout_log_counts", lambda: (2, 2, 2))
    assert _whole(service)["code"] == "TIMEOUT"
    log("every Phase-1 data race timed out or was cut")


def test_l4_no_data_for_both_products(monkeypatch, log, service):
    monkeypatch.setattr(scs, "STREAM_HARD_CAP_SECONDS", 20.0)
    monkeypatch.setattr(
        service,
        "_fetch_product_data",
        AsyncMock(return_value={"specs": None, "price": None}),
    )
    assert _whole(service)["code"] == "INSUFFICIENT_DATA"
    assert _stream(service)[-1][1]["code"] == "INSUFFICIENT_DATA"
    log("INSUFFICIENT_DATA: both products", "INSUFFICIENT_DATA (stream): both products")


def test_l5_the_time_limit_of_a_stream(monkeypatch, log, service):
    monkeypatch.setattr(service, "_fetch_product_data", _hang)
    monkeypatch.setattr(service, "_partial_has_usable_data", lambda: True)
    assert _stream(service)[-1] == ("complete", {"success": True})
    log(
        "exceeded while fetching product data for ",
        "returning best-available PARTIAL (success:true)",
    )


def test_l6_a_text_that_looks_like_an_attack(monkeypatch, log):
    monkeypatch.setattr(extraction_service, "get_client", lambda: None)
    monkeypatch.setattr(
        extraction_service, "check_injection_patterns", lambda _text: True
    )
    monkeypatch.setattr(
        extraction_service._llm_router,
        "route",
        AsyncMock(side_effect=RuntimeError("stop")),
    )
    try:
        asyncio.run(extraction_service.parse_product_query(TYPED))
    except RuntimeError:
        pass
    log("Injection pattern detected in query: ")


def test_l7_the_parse_line_has_the_same_code(monkeypatch, log, service):
    monkeypatch.setattr(scs, "STREAM_HARD_CAP_SECONDS", 20.0)
    monkeypatch.setattr(
        service, "_parse_with_budget", AsyncMock(return_value=({"products": []}, {}))
    )
    asyncio.run(service.compare_from_text(TYPED))
    log("Parsing query: ")


def test_l8_the_phone_leaves_during_a_stream(monkeypatch, log):
    from app.middleware.rate_limiter import limiter

    class Service:
        async def compare_from_text_streaming(self, **_kw):
            yield ("status", {"progress": 10})
            yield ("complete", {"success": False})

    class Request:
        async def is_disconnected(self):
            return True

    monkeypatch.setattr(limiter, "enabled", False, raising=False)
    monkeypatch.setattr(text_routes, "get_comparison_service", lambda: Service())
    monkeypatch.setattr(
        text_routes, "get_user_preferences", AsyncMock(return_value={"success": False})
    )
    monkeypatch.setattr(
        text_routes,
        "consume_comparison_credit",
        AsyncMock(return_value={"allowed": True, "consumed": False}),
    )
    monkeypatch.setattr(
        text_routes, "fire_and_forget", lambda coro, label: coro.close()
    )

    async def run():
        reply = await text_routes.text_compare_stream(
            request=Request(),
            q=TYPED,
            product_a=None,
            product_b=None,
            region="bahrain",
            specs=True,
            reviews=True,
            pros_cons=True,
            nocache=False,
            selected_category=None,
            user={"id": "u1", "access_token": "tok"},
        )
        return [chunk async for chunk in reply.body_iterator]

    asyncio.run(run())
    log("Client disconnected during stream for query: ")


def test_l9_the_time_limit_behind_the_products(monkeypatch, caplog, log, service):
    """With the longer time limit on, a verdict that never comes writes this line."""
    monkeypatch.setenv("ENABLE_FULL_STREAM_DEADLINE", "true")
    monkeypatch.setattr(scs, "STREAM_HARD_CAP_SECONDS", 0.5)
    m13._mock_to_verdict(monkeypatch, service)
    monkeypatch.setattr(scs, "generate_comparison", _hang)
    monkeypatch.setattr(service, "_partial_has_usable_data", lambda: True)
    assert _stream(service)[-1] == ("complete", {"success": True})
    lines = [r.getMessage() for r in caplog.records]
    (line,) = [line for line in lines if "full-stream deadline" in line]
    assert _expected(TYPED) in line
    assert not [word for word in WORDS if word in line.lower()]
