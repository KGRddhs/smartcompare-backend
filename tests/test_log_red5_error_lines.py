"""The log line of a failure: the error's type, a cleaned text of it, and the places it came from.

Every text, key, address and name here is invented, and no row opens a connection.
"""

from __future__ import annotations

import ast
import asyncio
import contextvars
import copy
import io
import json
import logging
import logging.config
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from uvicorn.config import LOGGING_CONFIG

from app.api import image_routes
from app.middleware import error_handler, logging_config
from app.services import brightdata_service, content_safety_service
from app.services import firecrawl_service, image_service, log_scrub, openai_service
from app.services import sentry_service, serper_service, zyte_service
from app.services import structured_comparison_service as scs
from app.services.log_scrub import exc_summary
from app.utils import typed_text
from tests import test_log_red3_error_lines as red3
from tests import test_log_red4_model_lines as red4
from tests import test_s81_s04c_refusal_log_hygiene as hygiene
from tests.test_log_red2_box import written

#: no switch is on and no limit on calls counts, as for the rows of that file
surroundings = hygiene._s04c_env

#: stands in everything here that no line may hold
MARK = "zq7"
KEYS = {
    "ant": "sk-" + "ant-" + "not-a-key-" + MARK * 8,
    "service": "sk-" + "svcacct-" + "not-a-key-" + MARK * 8,
    "admin": "sk-" + "admin-" + "not-a-key-" + MARK * 8,
    "old": "sk-" + MARK * 16,
}
TYPED = "Zorvex Quillane"
APP = Path(os.path.abspath(scs.__file__)).parents[1]


# ------------------------------------------------------------------ what no line may hold
@pytest.mark.parametrize("key", KEYS.values(), ids=KEYS)
@pytest.mark.parametrize(
    "around",
    ["KEY", "key: KEY.", "(KEY)", "Bearer KEY", "x=KEY&y", "%3DKEY%22", "aKEY"]
    + ["b'KEY\\n'", "b'\\nKEY'", "b'\\r\\nKEY\\t'", "\\u0022KEY\\u0022"],
)
def test_a1_a_whole_key_goes(key, around):
    """Also behind a line end or another sign that is written out."""
    line = exc_summary(ValueError(around.replace("KEY", key)))
    assert MARK not in line and "not-a-key" not in line
    said = re.sub(r"\[(ANTHROPIC|OPENAI)_KEY_REDACTED\]", "KEY", line)
    assert said == "ValueError: " + around


@pytest.mark.parametrize("key", KEYS.values(), ids=KEYS)
def test_a2_a_key_with_stars_goes_whole(key):
    line = exc_summary(ValueError("key: %s%swXyZ." % (key, "*" * 12)))
    assert re.fullmatch(r"ValueError: key: (\[\w+_REDACTED\])+\.", line)


@pytest.mark.parametrize(
    "text",
    ["Musk-Anthology-No-7-Eau-de-Parfum-100ml", "sk-" + "a" * 31, "sk-" + "ant-seven77"]
    + ["sk-" + "Zorvex-Serum-with-Rose-Water-and-Honey-50ml"],
)
def test_a3_a_name_stays(text):
    assert exc_summary(ValueError(text)) == "ValueError: " + text


def test_a4_the_least_length_of_a_key_without_a_word():
    line = exc_summary(ValueError("sk-" + "a" * 32))
    assert line == "ValueError: [OPENAI_KEY_REDACTED]"


# ------------------------------------------------------------ the typed text and the cut
def _in_a_request(typed, call):
    def run():
        typed_text.open_box()
        typed_text.note("a", typed)
        return call()

    return contextvars.copy_context().run(run)


@pytest.mark.parametrize("before", [0, 150, 186, 190, 195, 199, 230])
def test_b1_a_typed_text_is_hidden_before_the_cut(monkeypatch, before):
    monkeypatch.setenv("DEVICE_KEY_PEPPER", "invented")
    error = ValueError("." * before + TYPED + " is not known")
    line = _in_a_request(TYPED, lambda: exc_summary(error))
    whole = "." * before + "typed_a:%s is not known" % typed_text._code(TYPED)
    assert line == "ValueError: " + whole[:200]
    assert exc_summary(error).startswith(("ValueError: " + str(error))[:210])


def test_b2_a_request_whose_text_was_not_noted_gives_the_type():
    error = ValueError(TYPED)
    assert _in_a_request("x" * 2_001, lambda: exc_summary(error)) == "ValueError"


@pytest.mark.parametrize(
    "typed, left",
    [
        ("redis://user", "typed_a:none[redacted]"),
        ("redis", "typed_a:none://cache.example.test:6379/0"),
        ("user", "redis://cache.example.test:6379/0"),
        ("cache.example.test", "redis://typed_a:none:6379/0"),
    ],
)
def test_b3_a_typed_text_in_an_address_shows_no_password(monkeypatch, typed, left):
    monkeypatch.delenv("DEVICE_KEY_PEPPER", raising=False)
    error = ERRORS["address"]()
    line = _in_a_request(typed, lambda: exc_summary(error))
    assert line == "OSError: no way to " + left


def _said(monkeypatch, typed, text):
    """What the line of an error says in a request with this typed text, whose code is CODE."""
    monkeypatch.setenv("DEVICE_KEY_PEPPER", "invented")
    line = _in_a_request(typed, lambda: exc_summary(ValueError(text)))
    assert line.startswith("ValueError: ")
    return line[12:].replace("typed_a:" + typed_text._code(typed), "CODE")


@pytest.mark.parametrize(
    "behind, left",
    [("", ""), ("'", "'"), (").", ")."), ("&y=2", "[redacted]"), ("_x", "[redacted]")]
    + [("/more?z=3#w", "[redacted]"), ("&é=ü", "[redacted]")],
)
def test_b4_a_typed_address_is_its_code(monkeypatch, behind, left):
    """What hangs on it belongs to the query of the address, too: only signs stay."""
    typed = "https://shop.example.test/p/77?c=Zorvex"
    said = _said(monkeypatch, typed, "cannot read %s%s now" % (typed, behind))
    assert said == "cannot read CODE%s now" % left


HEX = "0a1b2c3d" * 4
CHANGED = {
    "query": "https://shop.example.test/p/77?c=7 Zorvex Quillane 50ml",
    "name in front": "Zorvex https://user@shop.example.test/p Quillane",
    "stars": "Zorvex*** Quillane 50ml",
    "bearer": "Bearer Zorvex Quillane",
    "digits": "Zorvex " + HEX + " Quillane",
    "key": "Zorvex " + KEYS["ant"] + " Quillane",
}


@pytest.mark.parametrize("typed", CHANGED.values(), ids=CHANGED)
def test_b5_a_typed_text_that_the_cleaning_changes_is_its_code(monkeypatch, typed):
    """It is hidden in the text as it came: behind the cleaning a part of it would stay."""
    said = _said(monkeypatch, typed, "no offer for '%s' today" % typed)
    assert said == "no offer for 'CODE' today"


@pytest.mark.parametrize(
    "typed, text, left",
    [
        (
            "shop.example.test/p?c=7",
            "at https://shop.example.test/p?c=7 now",
            "at https://CODE now",
        ),
        (
            "bob@mail.example.test",
            "at https://a.test/bob@mail.example.test now",
            "at [redacted]CODE now",
        ),
        (
            "Zorvex Quillane",
            "at https://a.test/Zorvex?u=1 Quillane now",
            "at https://a.test/CODE now",
        ),
        (
            "Zorvex Quillane",
            "Zorvex Quillane, a.test/ftp://Zorvex?u=1 Quillane",
            "CODE, a.test/ftp://CODE",
        ),
    ],
)
def test_b6_a_typed_text_in_an_address(monkeypatch, typed, text, left):
    """One without its scheme, one with an @, and one that the cleaning brings together."""
    assert _said(monkeypatch, typed, text) == left


@pytest.mark.parametrize(
    "typed, text, left",
    [
        (
            "212",
            "no id %s212%s here" % (HEX[:20], HEX[1:13]),
            "no id [redacted]CODE[redacted] here",
        ),
        ("quillane", "key fc-0a1b2c3d4e-quillane***zq7 here", "key [redacted] here"),
        (
            "Zorvex",
            "key %s here" % KEYS["service"].replace("not-a-key", "Zorvex"),
            "key [redacted]CODE[redacted] here",
        ),
    ]
    + [
        ("Bearer", "for Bearer %s at a.test" % token, "for CODE [redacted] at a.test")
        for token in ("zq7.zq7", "7077", "ZQ-QZ")
    ]
    + [
        (
            "Bearer",
            "for Bearer zq7.zq7 at a.test, token zq7.zq7 is old",
            "for CODE [redacted] at a.test, token [redacted] is old",
        ),
        (
            "212",
            "id 9c4e: %s212c4e here" % (HEX[:20] + HEX[:12]),
            "id 9c4e: [TOKEN_REDACTED]CODE[redacted] here",
        ),
    ],
)
def test_b7_a_typed_text_in_a_key_leaves_nothing_of_it(monkeypatch, typed, text, left):
    """A typed word can stand in a key or in front of one: the rest of the key goes, too."""
    assert _said(monkeypatch, typed, text) == left


@pytest.mark.parametrize(
    "code, left", [("1" * 12, "[redacted]"), ("a" * 12, "://a.test/b")]
)
def test_b8_a_typed_scheme_leaves_no_password(monkeypatch, code, left):
    monkeypatch.setattr(typed_text, "_code", lambda text: code)
    said = _said(monkeypatch, "https", "no way to https://bob:zq7@a.test/b now")
    assert said == "no way to CODE%s now" % left


def test_b9_a_typed_text_at_the_end_of_what_is_read(monkeypatch):
    """The cleaning reads 16,384 characters. A typed text across that end is known, too."""
    text = "https://a.test/b?" + "x" * 16_360 + " Zorvex Quillane is not known"
    assert len(text.split(" Quillane")[0]) == 16_384
    assert _said(monkeypatch, TYPED, text) == "https://a.test/b [redacted]"


def test_b10_a_long_text_is_read_to_a_limit(monkeypatch):
    read, hide = [], typed_text.hide
    noted = lambda text: read.append(len(text)) or hide(text)  # noqa: E731
    monkeypatch.setattr(typed_text, "hide", noted)
    said = _said(monkeypatch, TYPED, TYPED + " is not known" + "." * 400_000)
    assert said.startswith("CODE is not known...") and max(read) == 32_768


def test_b10b_short_words_fill_a_line(monkeypatch):
    assert _said(monkeypatch, TYPED, TYPED + " a" * 300) == "CODE" + " a" * 90


def test_b11_the_rest_of_a_typed_text_at_that_limit(monkeypatch):
    """Long typed texts in front become short codes, so the end of what is read comes near."""
    monkeypatch.delenv("DEVICE_KEY_PEPPER", raising=False)
    whole = TYPED + "".join(" note%d" % n for n in range(60))
    text = "no %s at https://a.test/b?" % whole + "&".join(
        [whole.replace(" ", "+")] * 74
    )
    text = text.ljust(32_754, "&") + " Zorvex Quillane is not known"
    assert len(text) == 32_783

    def call():
        typed_text.note("q", whole)
        return exc_summary(ValueError(text))

    said = _in_a_request(TYPED, call)
    assert (
        said == "ValueError: no typed_q:none at https://a.test/b [redacted] [redacted]"
    )


def test_b12_the_code_of_each_text_stays(monkeypatch):
    monkeypatch.delenv("DEVICE_KEY_PEPPER", raising=False)
    one, two, both, whole = ["https://a.test/%d?c=1" % n for n in range(4)]

    def call():
        typed_text.note("a", both)
        typed_text.note("b", two, both)
        typed_text.note("q", whole)
        return exc_summary(ValueError("(%s) (%s) (%s) (%s)" % (one, two, both, whole)))

    codes = ["(typed_%s:none)" % slot for slot in ("a", "b", "ab", "q")]
    assert _in_a_request(one, call) == "ValueError: " + " ".join(codes)


@pytest.mark.parametrize(
    "text", ["401 for Bearer none now", "a4 01b for Bearer 401 now"]
)
def test_b13_a_word_is_looked_for_in_the_words_of_the_text(monkeypatch, text):
    """Not in the code of a typed text, and not across two words."""
    monkeypatch.delenv("DEVICE_KEY_PEPPER", raising=False)
    said = _in_a_request("Bearer", lambda: exc_summary(ValueError(text)))
    assert (
        said == "ValueError: " + text.split("Bearer")[0] + "typed_a:none [redacted] now"
    )


def test_b14_the_rest_of_a_line_is_cleaned_as_without_a_typed_text(monkeypatch):
    text = "\n  %s: key %s,\n see https://bob:zq7@a.test/b?c=zq7" % (TYPED, KEYS["ant"])
    text += " or Bearer https://bob:zq7@a.test/c (%s)" % TYPED
    said = _said(monkeypatch, TYPED, text)
    left = "CODE: key [ANTHROPIC_KEY_REDACTED],  see https://a.test/b"
    assert said == left + " or Bearer [REDACTED]://a.test/c (CODE)"
    assert "ValueError: " + said.replace("CODE", TYPED) == exc_summary(ValueError(text))


# ------------------------------------------------------------------------- the traceback
def _raised(error, cause=None):
    try:
        if cause is None:
            raise error
        raise error from cause
    except BaseException as caught:  # noqa: BLE001
        return caught


def _during(error, first):
    try:
        try:
            raise first
        except Exception:
            raise error
    except Exception as caught:
        return caught


def _suppressed():
    error = _during(ValueError("b"), KeyError("a"))
    error.__suppress_context__ = True
    return error


@pytest.mark.parametrize(
    "error",
    [
        _raised(ValueError("one")),
        _raised(httpx.ReadTimeout("")),
        _raised(ValueError("b"), _raised(KeyError("a"))),
        _raised(ValueError("b"), KeyError("a")),
        _during(RuntimeError("b"), httpx.ConnectError("a")),
        _suppressed(),
        ValueError("never raised"),
    ],
    ids="one empty cause bare during suppressed unraised".split(),
)
def test_c1_the_form_is_the_one_of_python(error):
    said = type(error), error, error.__traceback__
    ours = logging_config.StructuredFormatter().formatException(said)
    assert ours == logging.Formatter().formatException(said)


def test_c2_each_error_of_a_group_is_named():
    inner = [_raised(KeyError("a")), ExceptionGroup("g", [_raised(OSError("b"))])]
    text = log_scrub.trace_text(_raised(ExceptionGroup("f", inner)))
    said = [line for line in text.splitlines() if line and line[0] not in " T"]
    assert said == [
        "ExceptionGroup: f (2 sub-exceptions)",
        "Error 1 of 2 in this group:",
        "KeyError: 'a'",
        "Error 2 of 2 in this group:",
        "ExceptionGroup: g (1 sub-exception)",
        "Error 1 of 1 in this group:",
        "OSError: b",
    ]
    assert text.count("Traceback (most recent call last):") == 3


def test_c3_a_long_chain_and_a_ring_end():
    chain = [ValueError("number %d." % n) for n in range(12)]
    for error, behind in zip(chain, chain[1:]):
        error.__cause__ = behind
    text = log_scrub.trace_text(chain[0])
    assert re.findall(r"number (\d+)\.", text) == [str(n) for n in range(9, -1, -1)]
    assert text.count("direct cause") == 9
    chain[2].__cause__ = chain[0]
    text = log_scrub.trace_text(chain[0])
    assert re.findall(r"number (\d+)\.", text) == ["2", "1", "0"]


def test_c4_a_fault_in_the_step_leaves_the_type(monkeypatch):
    def _fail(*_args):
        raise RuntimeError(MARK)

    error = _raised(ValueError(MARK))
    monkeypatch.setattr(log_scrub.traceback, "format_tb", _fail)
    assert log_scrub.trace_text(error) == "ValueError"
    formatter = logging_config.StructuredFormatter()
    assert formatter.formatException((KeyError, None, None)) == "KeyError"
    assert formatter.formatException((None, None, None)) == "NoneType: None"


def test_c5_the_given_places_are_the_ones_printed():
    away = _raised(KeyError("a")).__traceback__
    for error in ValueError("b"), _raised(ValueError("b")):
        said = ValueError, error, away
        ours = logging_config.StructuredFormatter().formatException(said)
        assert ours == logging.Formatter().formatException(said)


# ------------------------------------------------------------------ the place of a fault
def _from(path, line=1):
    """An error out of code that stands on ``line`` of the file ``path``."""
    space = {}
    code = "\n" * (line - 1) + "def go(call): call()"
    exec(compile(code, str(path), "exec"), space)
    return space["go"]


def test_d1_the_last_place_in_our_own_code():
    other = APP.parent / "elsewhere" / "app" / "services" / "b.py"  # the same name

    def way(*steps):
        def call():
            raise ValueError(MARK)

        for step in reversed(steps):
            call = lambda step=step, call=call: step(call)  # noqa: E731
        try:
            call()
        except ValueError as caught:
            return log_scrub.exc_place(caught)

    outer = _from(APP / "api" / "a.py", 7)
    inner = _from(APP / "services" / "b.py", 12)
    away = _from(other, 3)
    beside = _from(str(APP) + "_old/services/c.py", 4)
    assert way(outer, inner) == " at app/services/b.py:12"
    assert way(outer, inner, away, beside) == " at app/services/b.py:12"
    assert way(inner, outer) == " at app/api/a.py:7"
    assert way(away, beside) == ""
    assert log_scrub.exc_place(ValueError("never raised")) == ""


def test_d2_a_fault_in_the_step_gives_no_place():
    class Odd(Exception):
        @property
        def __traceback__(self):
            raise ValueError(MARK)

    assert log_scrub.exc_place(Odd()) == ""


# ------------------------------------------------------------------- the lines themselves
def _behind(error, cause):
    error.__cause__ = cause
    return error


ERRORS = {
    "stars": lambda: red3._refused("sk-" + "proj-"),
    "cause": lambda: _behind(
        RuntimeError("no answer"),
        httpx.LocalProtocolError("Illegal header value b'%s\\n'" % KEYS["ant"]),
    ),
    "address": lambda: OSError(
        "no way to redis://user:%s@cache.example.test:6379/0?x=%s" % (MARK, MARK)
    ),
    "long": lambda: RuntimeError("one\ntwo " + "n" * 300 + MARK),
    "unreadable": red4.Unreadable,
}
SAID = {
    "stars": "AuthenticationError: Error code: 401 - {'error': {'message': 'Incorrect API"
    " key provided: %s. You can find it', 'code': 'invalid_api_key'}}" % red3.MARK,
    "cause": "RuntimeError: no answer",
    "address": "OSError: no way to redis://cache.example.test:6379/0",
    "long": "RuntimeError: one two " + "n" * 192,
    "unreadable": "<unprintable Unreadable>",
}


@pytest.fixture
def printed():
    """The lines of the application as the server's own formatter prints them."""
    out, logger = io.StringIO(), logging.getLogger("app")
    handler, level = logging.StreamHandler(out), logger.level
    handler.setFormatter(logging_config.StructuredFormatter())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield lambda: [json.loads(line) for line in out.getvalue().splitlines()]
    logger.removeHandler(handler)
    logger.setLevel(level)


def _fails(error):
    async def fail(*_args, **_kwargs):
        raise error

    return fail


def _moderation(monkeypatch, error):
    calls = SimpleNamespace(create=_fails(error))
    client = SimpleNamespace(moderations=calls)
    monkeypatch.setattr(openai_service, "get_client", lambda: client)
    service = content_safety_service.get_content_safety_service()
    assert asyncio.run(service.moderate_output("a b")).allowed is True


def _fill(tier):
    """One call of a tier that fills what the first one left open."""
    call = tier(brand="a", name="b", variant="", category="fragrances", specs_so_far={})
    assert asyncio.run(call) == {}


def _tier_2(monkeypatch, error):
    async def fail(work, **_kwargs):
        work.close()
        raise error

    monkeypatch.setattr(asyncio, "wait_for", fail)
    _fill(scs.tier2_fill_non_negotiables)


def _tier_3(monkeypatch, error):
    monkeypatch.setattr(openai_service, "extract_specs_synthesized", _fails(error))
    _fill(scs.tier3_synthesize_non_negotiables)


FAILED = {
    "success": False,
    "error": scs.INTERNAL_ERROR_FRIENDLY_MESSAGE,
    "code": "INTERNAL_ERROR",
    "total_cost": 0.0,
}
HALVES = "Invented Oud", "Invented Musk"


def _comparison(monkeypatch, error):
    monkeypatch.setattr(scs, "parse_product_query", _fails(error))
    service = scs.StructuredComparisonService()
    assert asyncio.run(service.compare_from_text("a vs b")) == FAILED


async def _all(events):
    return [event async for event in events]


def _stream(monkeypatch, error):
    monkeypatch.setattr(scs, "parse_product_query", _fails(error))
    service = scs.StructuredComparisonService()
    events = asyncio.run(_all(service.compare_from_text_streaming("a vs b")))
    assert events[-1] == ("error", FAILED)


def _capped(monkeypatch, error, step):
    """A service whose ``step`` meets the time limit and whose partial answer fails."""

    def fail(**_kwargs):
        raise error

    service = scs.StructuredComparisonService()
    monkeypatch.setattr(service, step, _fails(asyncio.TimeoutError()))
    monkeypatch.setattr(service, "_partial_has_usable_data", lambda: True)
    monkeypatch.setattr(service, "_build_partial_response", fail)
    return service


def _cap(monkeypatch, error):
    service = _capped(monkeypatch, error, "_compare_from_text_impl")
    answer = asyncio.run(service.compare_from_text("a vs b"))
    assert (answer["success"], answer["code"]) == (False, "TIMEOUT")


def _stream_cap(monkeypatch, error):
    async def category(*_args, **_kwargs):
        return "fragrances", False, None

    monkeypatch.setattr(scs, "_resolve_pair_category", category)
    service = _capped(monkeypatch, error, "_fetch_product_data")
    call = service.compare_from_text_streaming("a vs b", explicit_pair=HALVES)
    last, answer = asyncio.run(_all(call))[-1]
    assert (last, answer["code"]) == ("complete", "STREAM_TIMEOUT")


def _camera(monkeypatch, error):
    """The comparison behind two photos. The stored row of the search history stays as
    it was: the text of the error, or the constant where its own switch is on."""
    rows = []
    try:
        stored = str(error)
    except Exception:  # no text to store: this one runs with the switch on
        stored = "camera_exception"
    monkeypatch.setenv("ENABLE_SEARCH_LOG_TRUTH", str(stored == "camera_exception"))

    async def products(_images):
        seen = [{"brand": "a", "name": name} for name in ("b", "c")]
        return {"products": seen, "cost": 0}

    async def row(**given):
        rows.append(given["error_message"])

    monkeypatch.setattr(image_routes, "identify_products", products)
    monkeypatch.setattr(image_routes, "log_search", row)
    monkeypatch.setattr(
        content_safety_service.ContentSafetyService,
        "moderate_vision_output",
        lambda *_args: _allowed(),
    )
    monkeypatch.setattr(
        image_routes.StructuredComparisonService, "compare_from_text", _fails(error)
    )
    photos = [("images", ("a.jpg", hygiene.JPEG, "image/jpeg"))] * 2
    client = TestClient(hygiene.app, raise_server_exceptions=False)
    answer = client.post("/api/v1/image/identify", files=photos)
    assert (answer.status_code, answer.json()["code"]) == (200, "INTERNAL_ERROR")
    assert answer.json()["action"] == "comparison_failed"
    assert rows == [stored] and MARK not in answer.text


async def _allowed():
    return content_safety_service.SafetyResult(allowed=True)


def _unhandled(monkeypatch, error):
    async def fail():
        raise error

    app = FastAPI()
    app.add_middleware(error_handler.ErrorHandlerMiddleware)
    app.add_api_route("/a", fail)
    answer = TestClient(app, raise_server_exceptions=False).get("/a")
    assert (answer.status_code, answer.json()["code"]) == (500, "SERVER_ERROR")
    assert answer.json()["error"] == "Internal server error"


#: what the line says first, its level, the file it names (none when a traceback follows)
#: and who writes it
LINES = {
    "moderation": (
        "[content_safety] L3 moderation API failed (fail-open): ",
        "WARNING",
        "content_safety_service",
        _moderation,
    ),
    "tier 2": (
        "[TIER2_FALLBACK] error: ",
        "WARNING",
        "structured_comparison_service",
        _tier_2,
    ),
    "tier 3": (
        "[TIER3_SYNTH] error: ",
        "WARNING",
        "structured_comparison_service",
        _tier_3,
    ),
    "comparison": ("Comparison error: ", "ERROR", None, _comparison),
    "stream": ("Streaming comparison error: ", "ERROR", None, _stream),
    "cap": (
        "[L2.7] partial build failed after hard-cap for query length=6: ",
        "ERROR",
        None,
        _cap,
    ),
    "stream cap": (
        "[stream] partial build failed after hard-cap for query length=6: ",
        "ERROR",
        None,
        _stream_cap,
    ),
    "camera": (
        "[IMAGE] Comparison failed after identification: ",
        "ERROR",
        None,
        _camera,
    ),
    "unhandled": ("Unhandled ", "ERROR", None, _unhandled),
}


def _no_secret(lines):
    text = json.dumps(lines)
    assert MARK not in text and red3.TAIL not in text and "not-a-key" not in text


@pytest.mark.parametrize("kind", ERRORS)
@pytest.mark.parametrize("place", LINES)
def test_e1_a_line_says_the_type_and_a_cleaned_text(
    monkeypatch, capsys, printed, place, kind
):
    start, level, file, drive = LINES[place]
    error = ERRORS[kind]()
    drive(monkeypatch, error)
    lines = printed()
    _no_secret([lines, *capsys.readouterr()])
    (line,) = [one for one in lines if one["message"].startswith(start)]
    assert line["level"] == level
    said, summary = line["message"][len(start) :], SAID[kind]
    if file:
        named = "%s at app/services/%s.py:" % (summary, file)
        assert re.fullmatch(re.escape(named) + r"\d+", said)
        assert "exception" not in line
        return
    assert said == summary
    trace = line["exception"]
    assert trace.startswith("Traceback (most recent call last):\n") or kind == "cause"
    module = type(error).__module__
    front = "" if module == "builtins" else module + "."
    assert trace.endswith("\n" + front + summary)
    assert ", in fail\n    raise error\n" in trace  # where it came up
    if kind == "cause":
        first = "httpx.LocalProtocolError: Illegal header value b'"
        assert trace.startswith(first + "[ANTHROPIC_KEY_REDACTED]\\n'\n\nThe above")


def test_e2_a_helper_that_is_not_there(monkeypatch, printed):
    _tier_3(monkeypatch, AttributeError("no such name " + KEYS["old"]))
    (line,) = printed()
    start = r"\[TIER3_SYNTH\] openai_service missing helper: AttributeError: "
    said = start + r"no such name \[OPENAI_KEY_REDACTED\]"
    place = r" at app/services/structured_comparison_service\.py:\d+"
    assert re.fullmatch(said + place, line["message"]) and "exception" not in line


def test_e3_the_time_left_of_a_limit(monkeypatch, printed):
    def fail(_request):
        raise ERRORS["address"]()

    monkeypatch.setattr(error_handler, "_retry_after_seconds", fail)
    request = SimpleNamespace(state=SimpleNamespace(request_id="a"))
    answer = asyncio.run(error_handler.rate_limit_handler(request, None))
    assert answer.status_code == 429 and "retry-after" not in answer.headers
    (line,) = printed()
    said = "Rate-limit retry window unreadable (%s); serving 429 without it"
    assert line["message"] == said % SAID["address"]


def test_e4_the_place_is_the_one_of_the_fault(monkeypatch, printed):
    """The model's answer is no JSON: the line names the call that read it."""
    monkeypatch.setattr(openai_service, "get_client", lambda: None)
    choice = SimpleNamespace(message=SimpleNamespace(content="{"))
    answer = SimpleNamespace(choices=[choice], usage=None)

    async def route(*_args, **_kwargs):
        return answer

    monkeypatch.setattr(openai_service._llm_router, "route", route)
    call = red3.CALLS["[EXTRACT_SYNTH] Failed"][0]
    assert asyncio.run(call()) == {}
    message = printed()[-1]["message"]
    start = r"\[EXTRACT_SYNTH\] Failed: JSONDecodeError: .* at app/services/"
    number = re.fullmatch(start + r"openai_service\.py:(\d+)", message).group(1)
    source = Path(openai_service.__file__).read_text(encoding="utf-8").splitlines()
    assert "json.loads(" in source[int(number) - 1]


# ------------------------------------------- the calls to the search and to other services
SHOP = "https://shop.example.test/a"
CALLS = {
    "[FIRECRAWL] Error: ": lambda: firecrawl_service.scrape_page(SHOP),
    "[FIRECRAWL] Error:  ": lambda: firecrawl_service.scrape_page_with_status(SHOP),
    "[brightdata] request failed for 'a b': ": lambda: brightdata_service._bd_post(
        "a b", country="bh", num=1, shopping=False
    ),
    "[ZYTE] transport error for %s (attempt 1/1): "
    % SHOP: lambda: zyte_service._zyte_extract(SHOP, {}),
}


@pytest.mark.parametrize("kind", ["stars", "cause", "address", "long"])
@pytest.mark.parametrize("start", CALLS)
def test_f1_a_call_that_fails(monkeypatch, printed, start, kind):
    error = ERRORS[kind]()
    client = SimpleNamespace(post=_fails(error))

    class Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return client

        async def __aexit__(self, *_error):
            return False

    monkeypatch.setattr(httpx, "AsyncClient", Client)
    for name in "FIRECRAWL_API_KEY", "BRIGHTDATA_API_KEY", "BRIGHTDATA_ZONE":
        monkeypatch.setenv(name, "a")
    monkeypatch.setenv("ZYTE_API_KEY", "a")
    monkeypatch.setenv("ZYTE_RETRIES", "1")
    monkeypatch.setenv("ZYTE_RETRY_BACKOFF", "0")
    assert asyncio.run(CALLS[start]()) in (None, (None, 0))
    lines = printed()
    _no_secret(lines)
    start = start.rstrip() + " "
    (line,) = [one for one in lines if one["message"].startswith(start)]
    assert line["message"] == start + SAID[kind] and line["level"] == "WARNING"


@pytest.mark.parametrize("kind", ["stars", "cause", "address", "long"])
def test_f2_the_calls_for_a_picture(monkeypatch, printed, kind):
    error = ERRORS[kind]()
    monkeypatch.setattr(serper_service, "_active_serper_key", lambda: "a")
    monkeypatch.setattr(serper_service, "_serper_budget_ok", lambda: True)
    monkeypatch.setattr(serper_service, "_serper_post", _fails(error))
    assert asyncio.run(serper_service.search_images("a"))["images"] == []
    monkeypatch.setattr(image_service, "try_consume_serper_image_credit", lambda _: 1)
    monkeypatch.setattr(image_service, "search_images", _fails(error))
    monkeypatch.setattr(image_service, "extract_image_via_gpt", _fails(error))
    found = [{"link": SHOP, "snippet": "b"}]
    call = image_service.get_product_image_url("a", organic_results=found)
    assert asyncio.run(call) is None
    lines = [one["message"] for one in printed() if one["level"] == "WARNING"]
    _no_secret(lines)
    starts = [
        "Image search failed (non-critical, placeholder fallback): ",
        "[image] Tier 1 Serper Images raised: ",
        "[image] Tier 3 orchestrator caught: ",
    ]
    assert lines == [start + SAID[kind] for start in starts]


# ------------------------------------------------- the server's own line and the reports
def _uvicorn_handler():
    """The one that uvicorn makes at its start, out of its own settings."""
    maker = logging.config.DictConfigurator(copy.deepcopy(LOGGING_CONFIG))
    forms, handlers = maker.config["formatters"], maker.config["handlers"]
    forms["default"] = maker.configure_formatter(forms["default"])
    return maker.configure_handler(handlers["default"])


def test_g1_the_server_program_keeps_its_form_and_uses_our_traceback():
    loggers = [logging.getLogger(name) for name in ("uvicorn", "uvicorn.error")]
    kept = [(log.handlers[:], log.level, log.propagate) for log in loggers]
    error = _raised(ERRORS["address"](), ERRORS["cause"]().__cause__)
    try:
        with written("INFO") as output:
            uvicorn, log = loggers
            # one handler without a formatter beside it
            uvicorn.handlers[:] = [_uvicorn_handler(), logging.NullHandler()]
            uvicorn.propagate, log.propagate, log.handlers[:] = False, True, []
            uvicorn.setLevel(logging.INFO)
            log.setLevel(logging.INFO)
            logging_config.configure_logging("INFO")
            log.info("Started server process [%d]", 1)
            log.error("no error is at hand", exc_info=(None, None, None))
            log.error("Exception in ASGI application\n", exc_info=error)
    finally:
        for log, (handlers, level, propagate) in zip(loggers, kept):
            log.handlers[:], log.propagate = handlers, propagate
            log.setLevel(level)
    lines = output.err.getvalue().splitlines()
    assert lines[:4] == [
        "INFO:     Started server process [1]",
        "ERROR:    no error is at hand",
        "NoneType: None",
        "ERROR:    Exception in ASGI application",
    ]
    text = "\n".join(lines[4:])
    assert text == log_scrub.trace_text(error)
    assert text.startswith("httpx.LocalProtocolError: ") and MARK not in text
    assert text.endswith("\n" + SAID["address"]) and ", in _raised\n" in text


def test_g2_a_report_says_the_type_in_place_of_the_text(monkeypatch):
    """The line of a comparison that fails, as an error report holds it."""
    monkeypatch.setenv("DEVICE_KEY_PEPPER", "invented")

    def report():
        try:
            raise RuntimeError("no answer for " + TYPED)
        except RuntimeError as caught:
            said = exc_summary(caught)
            entry = {
                "message": "Comparison error: %s",
                "formatted": "Comparison error: " + said,
                "params": [said],
            }
            hint = {"exc_info": sys.exc_info()}
            return said, sentry_service._before_send({"logentry": entry}, hint)

    said, event = _in_a_request(TYPED, report)
    assert "typed_a:" in said and TYPED not in said
    assert event["logentry"]["formatted"] == (
        "Comparison error: RuntimeError: <RuntimeError>"
    )
    assert event["logentry"]["params"] == ["RuntimeError: <RuntimeError>"]


# ------------------------------------------------------------------------------ the fence
def _raw_lines(path, *levels):
    """The log calls in a handler that hold its error as it is."""
    tree = ast.parse((APP / path).read_text(encoding="utf-8"))
    return [
        call.lineno
        for handler in ast.walk(tree)
        if isinstance(handler, ast.ExceptHandler)
        for call, values in red3._log_calls(handler)
        if not levels or call.func.attr in levels
        if any(red3._bare(value, handler.name) for value in values)
    ]


@pytest.mark.parametrize(
    "path, levels",
    [
        ("api/image_routes.py", ()),
        ("middleware/error_handler.py", ()),
        ("services/content_safety_service.py", ()),
        ("services/openai_service.py", ()),
        ("services/extraction_service.py", ()),
        ("services/image_service.py", ()),
        ("services/serper_service.py", ()),
        ("services/firecrawl_service.py", ()),
        ("services/brightdata_service.py", ()),
        ("services/zyte_service.py", ()),
        ("services/structured_comparison_service.py", ("error", "exception")),
    ],
    ids=lambda value: os.path.basename(value) if isinstance(value, str) else "",
)
def test_h1_no_line_holds_an_error_as_it_is(path, levels):
    assert _raw_lines(path, *levels) == []


@pytest.mark.parametrize(
    "path, start",
    [
        ("extraction_service", "verdict exemplar injection failed"),
        ("extraction_service", "pain_workflow injection failed"),
        ("image_service", "[image] Tier 1 Serper Images raised"),
        ("image_service", "[image] Tier 3 orchestrator caught"),
        ("serper_service", "[BUDGET] serper gate unavailable"),
        ("serper_service", "[CIRCUIT] serper breaker check failed"),
        ("serper_service", "[CIRCUIT] serper record_failure failed"),
        ("serper_service", "[CIRCUIT] serper record_success failed"),
        ("serper_service", "[brightdata] Serper /search failed"),
        ("serper_service", "[brightdata] Serper price-organic failed"),
    ],
)
def test_h2_a_line_that_no_row_drives_names_its_error(path, start):
    tree = ast.parse((APP / "services" / (path + ".py")).read_text(encoding="utf-8"))
    said = [
        (handler.name, ast.unparse(call))
        for handler in ast.walk(tree)
        if isinstance(handler, ast.ExceptHandler)
        for call, _values in red3._log_calls(handler)
        if str(getattr(call.args[0], "value", "")).startswith(start)
    ]
    assert len(said) == (2 if path == "image_service" else 1)
    assert all("exc_summary(%s)" % name in line for name, line in said)
