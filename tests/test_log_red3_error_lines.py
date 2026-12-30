"""Log lines name an error by its type and a cleaned text, and print no cache key.

Every text and key here is invented, and no row opens a connection.
"""

from __future__ import annotations

import ast
import asyncio
import logging
import time
from pathlib import Path

import httpx
import openai
import pytest

from app.services import openai_service, structured_comparison_service as scs
from app.services.log_scrub import exc_place, exc_summary
from app.services.sentry_service import _scrub_string
from tests import test_genuine_price_clobber_guard as guard

race_harness = guard.race_harness

SERVICES = Path(scs.__file__).resolve().parent
MARK = "[MASKED_REDACTED]"
TAIL = "wXyZ"


# ------------------------------------------------------------------------ the masked key
def _refused(front):
    """What the provider's client raises when the provider does not know the key."""
    said = "Incorrect API key provided: %s%s%s. You can find it" % (
        front,
        "*" * 40,
        TAIL,
    )
    body = {"error": {"message": said, "code": "invalid_api_key"}}
    request = httpx.Request("POST", "https://llm.example.test/v1/chat/completions")
    answer = httpx.Response(401, request=request, json=body)
    said = "Error code: 401 - %s" % body
    return openai.AuthenticationError(said, response=answer, body=body["error"])


@pytest.mark.parametrize(
    "front", ["sk-" + "proj-", "sk-" + "svcac", "sk-" + "a1B", "a_b", ""]
)
def test_a1_a_masked_key_goes_whole(front):
    line = exc_summary(_refused(front))
    assert line.startswith("AuthenticationError: Error code: 401")
    assert "provided: %s. You can find it" % MARK in line
    assert TAIL not in line and "*" not in line


@pytest.mark.parametrize(
    "text, left",
    [
        ("key=ab***yz;", "key=%s;" % MARK),
        ("***yz of 2**3", "%s of 2**3" % MARK),
        ("(%s***%s)" % ("x" * 300, "y" * 300), "(%s)" % MARK),
        ("sk-***-***-wXyZ, ab*cd***ef**gh", "%s, %s" % (MARK, MARK)),
        ("Zk9Q%s****wXyZ" % ("0f" * 16), MARK),
        ("ab****%swXyZ" % ("0f" * 16), MARK),
        ("2 ** 8 and **bold**", "2 ** 8 and **bold**"),
        ("Unsupported parameter: 'max_tokens'", "Unsupported parameter: 'max_tokens'"),
    ],
)
def test_a2_three_stars_make_a_mask(text, left):
    assert _scrub_string(text) == left


def test_a3_a_long_word_costs_nothing():
    """With a start at every sign of the word this takes 15 seconds and more."""
    text = "x" * 50_000
    started = time.perf_counter()
    assert _scrub_string(text) == text
    assert time.perf_counter() - started < 8


# ------------------------------------------------------------------- the three model calls
UNKNOWN = {"distinct_product": "unknown", "confidence": "low", "cost": 0.0}
CALLS = {
    "[EXTRACT_TARGETED] Failed": (
        lambda: openai_service.extract_specs_targeted(
            "a", "b", "c", "fragrances", ["x"], "t"
        ),
        {},
    ),
    "[EXTRACT_SYNTH] Failed": (
        lambda: openai_service.extract_specs_synthesized(
            "a", "b", None, "fragrances", ["x"]
        ),
        {},
    ),
    "[VARHINT] disambiguate_variant_line failed": (
        lambda: openai_service.disambiguate_variant_line(
            "fragrances", "a b", "a b c", "gender"
        ),
        UNKNOWN,
    ),
}


@pytest.mark.parametrize(
    "error", [_refused("sk-" + "proj-"), TimeoutError()], ids=["key", "empty"]
)
@pytest.mark.parametrize("said", CALLS)
def test_b1_a_failed_model_call_says_its_type(monkeypatch, caplog, said, error):
    async def _fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(openai_service, "get_client", lambda: None)
    monkeypatch.setattr(openai_service._llm_router, "route", _fail)
    call, given = CALLS[said]
    with caplog.at_level(logging.INFO, logger=openai_service.__name__):
        assert asyncio.run(call()) == given
    line, *more = [r for r in caplog.records if r.name == openai_service.__name__]
    assert line.levelname == "WARNING" and not more
    place = exc_place(error)  # LOG-RED-5: the place follows the text
    assert place.startswith(" at app/services/openai_service.py:")
    assert line.getMessage() == "%s: %s%s" % (said, exc_summary(error), place)
    assert type(error).__name__ in line.getMessage() and TAIL not in line.getMessage()
    assert not line.exc_info and not line.stack_info  # a traceback holds the text too


# ------------------------------------------------------------------- the three price lines
def _price_lines(caplog, start):
    said = [r.getMessage() for r in caplog.records if r.name == scs.__name__]
    return [text for text in said if text.startswith("[PRICE] " + start)]


@pytest.mark.parametrize(
    "held, said",
    [
        (
            guard.GENUINE_RIGHT_TITLE,
            "tier-3 estimate NOT cached: L1 already holds a genuine woo_store_api price "
            "(concurrent write protected)",
        ),
        (
            guard.GENUINE_WRONG_TITLE,
            "tier-3 clobber guard STOOD DOWN for a genuine woo_store_api L1 entry: it "
            "FAILS identity revalidation (cat=electronics), so the read path discards it "
            "on every read \u2014 writing the estimate",
        ),
    ],
)
def test_c1_the_guard_prints_no_cache_key(monkeypatch, caplog, held, said):
    monkeypatch.setenv(guard.FLAG, "true")
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    writes = guard._Writes(monkeypatch, held)
    with caplog.at_level(logging.INFO, logger=scs.__name__):
        asyncio.run(writes.run(category="electronics"))
    assert _price_lines(caplog, "tier-3") == ["[PRICE] " + said]
    assert writes.get_keys and writes.get_keys[0] not in caplog.text


def test_c2_a_kept_price_plants_no_mark_and_prints_no_key(
    monkeypatch, caplog, race_harness
):
    monkeypatch.setenv(guard.FLAG, "true")
    with caplog.at_level(logging.INFO, logger=scs.__name__):
        asyncio.run(guard._run_race(race_harness))
    assert _price_lines(caplog, "nogenuine") == [
        "[PRICE] nogenuine sentinel NOT planted: the clobber guard kept a genuine L1 "
        "price, so this Tier-3 estimate is the OPPOSITE of a structural dead-end (#54 x #53)"
    ]
    assert race_harness["cache_key"] not in caplog.text


# ------------------------------------------------------------------------------ the fence
HELPERS = {"exc_summary", "exc_place", "type"}


def _bare(node, name):
    """True when the name is given to something else than these helpers."""
    if isinstance(node, ast.Name):
        return node.id == name
    if isinstance(node, ast.Call) and ast.unparse(node.func) in HELPERS:
        return False
    return any(_bare(child, name) for child in ast.iter_child_nodes(node))


def _log_calls(node):
    for call in ast.walk(node):
        if isinstance(call, ast.Call) and ast.unparse(call.func).startswith("logger."):
            yield call, [*call.args, *(more.value for more in call.keywords)]


def _prints(source, name):
    calls = _log_calls(ast.parse(source))
    return [c.lineno for c, values in calls if any(_bare(v, name) for v in values)]


def _prints_errors(source):
    """The log calls in a handler that hold its error as it is, or a traceback."""
    found = []
    for handler in ast.walk(ast.parse(source)):
        if isinstance(handler, ast.ExceptHandler):
            for call, values in _log_calls(handler):
                trace = {more.arg for more in call.keywords} & {
                    "exc_info",
                    "stack_info",
                }
                bare = any(_bare(value, handler.name) for value in values)
                if trace or bare or call.func.attr == "exception":
                    found.append(call.lineno)
    return found


def test_d1_no_line_prints_an_error_or_the_cache_key():
    source = (SERVICES / "openai_service.py").read_text(encoding="utf-8")
    assert _prints_errors(source) == []
    source = (SERVICES / "structured_comparison_service.py").read_text(encoding="utf-8")
    assert _prints(source, "cache_key") == []


@pytest.mark.parametrize(
    "line, seen",
    [
        ('logger.warning(f"failed: {exc}")', True),
        ('logger.info("failed: %s", exc)', True),
        ('logger.info("failed: %s", str(exc.args))', True),
        ('logger.info("failed", exc_info=exc)', True),
        ('logger.info("failed: %s", exc_summary(exc), exc_info=True)', True),
        ('logger.exception("failed: %s", exc_summary(exc))', True),
        ('logger.info("failed: %s", exc_summary(exc))', False),
        ('logger.info("failed: %s", exc_summary(exc) + exc_place(exc))', False),
        ('logger.info("failed: %s", exc_summary(exc) + str(exc))', True),
        ('logger.info("failed: %s", type(exc).__name__)', False),
        ('logger.info("failed")', False),
    ],
)
def test_d2_what_the_fence_sees(line, seen):
    source = "try:\n    go()\nexcept Exception as exc:\n    %s\n" % line
    assert _prints_errors(source) == ([4] if seen else [])
    assert _prints("logger.info(f'{cache_key} kept')", "cache_key") == [1]
