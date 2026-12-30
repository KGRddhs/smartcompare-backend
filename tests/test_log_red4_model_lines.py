"""Six model calls: the log line of a failed one names the error by its type and a cleaned text,
and since LOG-RED-5 the place in our own code where it came up.

Every text and key here is invented, and no row opens a connection.
"""

from __future__ import annotations

import asyncio
import logging
import re

import pytest

from app.api import image_routes
from app.services import extraction_service, image_service
from app.services.log_scrub import exc_summary
from tests import test_log_red3_error_lines as red3
from tests import test_s81_s04c_refusal_log_hygiene as hygiene

#: no switch is on and no limit on calls counts, as for the rows of that file
surroundings = hygiene._s04c_env


class Unreadable(Exception):
    def __str__(self):
        raise ValueError("no text")


def _long():
    """Two lines, an address with more than its place, more than a line takes, and a cause."""
    text = "one\ntwo https://me:zq-1@a.example.test/b?zq-2=c " + "d" * 300
    error = RuntimeError(text)
    error.__cause__ = ValueError("zq-3")
    return error


ERRORS = {
    "key": lambda: red3._refused("sk-" + "proj-"),
    "empty": TimeoutError,
    "long": _long,
    "unreadable": Unreadable,
}


def _one_line(caplog, logger, level, said, error):
    """Above INFO the call's logger wrote this one line; no line of the app holds what is cleaned."""
    records = [r for r in caplog.records if r.name == logger]
    (line,) = [r for r in records if r.levelno > logging.INFO]
    assert (line.levelname, line.msg) == (level, said + ": %s")
    place = r" at app/[a-z_/]+\.py:\d+"
    assert re.fullmatch(re.escape(exc_summary(error)) + place, line.args[0])
    assert len(line.args) == 1
    assert type(error).__name__ in line.getMessage()
    assert not line.exc_info and not line.stack_info  # a traceback holds the text too
    assert red3.TAIL not in caplog.text and "zq-" not in caplog.text


@pytest.mark.parametrize("kind", ERRORS)
@pytest.mark.parametrize("arm", ["parse", "reviews", "verdict", "camera"])
def test_c1_an_error_line_of_a_request(monkeypatch, caplog, arm, kind):
    caplog.set_level(logging.INFO, logger="app")
    error = ERRORS[kind]()
    fake = hygiene._FakeClient(exc=error)
    if arm == "camera":
        monkeypatch.setattr(hygiene, "_source", lambda *_: fake)
        answer, ledger = hygiene.run_camera(monkeypatch, "any")
        status, said = 500, hygiene.VISION_500_LITERAL
        if kind == "empty":  # a timeout is an outage
            status, said = 503, image_routes.LLM_UNAVAILABLE_FRIENDLY_MESSAGE
        assert (answer.status_code, answer.json()["error"]) == (status, said)
        assert ledger.refunds == [(hygiene.CAMERA_USER, None)]
    else:
        answer = asyncio.run(hygiene._drive(arm, monkeypatch, fake))
        assert answer == hygiene.W13_DELIVERY[arm]
    assert fake.completions.calls == 1
    if (arm, kind) == ("verdict", "unreadable"):
        error = ValueError("no text")  # this call reads the text before its line does
    _one_line(caplog, hygiene.LOGGER[arm], "ERROR", hygiene.PREFIX[arm], error)


CALLS = {
    "classify_category_llm failed, defaulting to 'other'": (
        extraction_service,
        lambda: extraction_service.classify_category_llm(["a b"]),
        "other",
    ),
    "[image] Tier 3 GPT extraction failed": (
        image_service,
        lambda: image_service.extract_image_via_gpt(
            "a", [{"link": "b", "snippet": "c"}]
        ),
        None,
    ),
}


@pytest.mark.parametrize("kind", ERRORS)
@pytest.mark.parametrize("said", CALLS)
def test_c2_a_warning_beside_a_request(monkeypatch, caplog, said, kind):
    module, call, given = CALLS[said]
    error = ERRORS[kind]()

    async def _fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(module, "get_client", lambda: None)
    monkeypatch.setattr(module._llm_router, "route", _fail)
    caplog.set_level(logging.INFO, logger="app")
    assert asyncio.run(call()) == given
    _one_line(caplog, module.__name__, "WARNING", said, error)
