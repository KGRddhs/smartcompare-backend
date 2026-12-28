"""AUD-KEY: a text that a content check stopped is stored as its keyed code.

The first twelve digits are the ones that a log line shows for the same text. Every text
here is invented, and no row opens a connection or writes to a store.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import hmac
import inspect
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import audit_service, content_safety_service
from app.services import product_data_service as pds, review_service
from app.services import structured_comparison_service as scs
from app.utils.typed_text import typed_text_code, typed_text_tag

APP = Path(__file__).resolve().parent.parent / "app"
PEPPER_ENV = "DEVICE_KEY_PEPPER"
KEY = "-".join(("aud", "key", "synthetic"))
PAIR = ("zorvex quillane", "mirathe oldunby")
TEXT = " vs ".join(PAIR)
ARABIC = "".join(map(chr, (0x639, 0x637, 0x631)))
ACCENT = "Zorve" + chr(0x301) + "x QUILLANE"


def _keyed(text):
    message = ("typed-text:v1:" + text).encode("utf-8")
    return hmac.new(KEY.encode("utf-8"), message, hashlib.sha256).hexdigest()


# --------------------------------------------------------------------------- the code
@pytest.mark.parametrize("text", [TEXT, ACCENT, "a", " ", ARABIC, "x" * 5000, "a\nb"])
def test_k01_the_whole_code_begins_with_the_code_of_a_log_line(monkeypatch, text):
    monkeypatch.setenv(PEPPER_ENV, " %s " % KEY)
    code = typed_text_code(text)
    assert code == _keyed(text) and re.fullmatch("[0-9a-f]{64}", code)
    assert typed_text_tag(text) == "query_hash=%s length=%d" % (code[:12], len(text))
    assert code != hashlib.sha256(text.encode("utf-8")).hexdigest()


class _NoTruth:
    """Like an array: it cannot say whether it is empty."""

    def __bool__(self):
        raise ValueError("synthetic")


@pytest.mark.parametrize(
    "text", ["", None, 7, b"zorvex", ["zorvex"], _NoTruth(), "z" + chr(0xD800)]
)
def test_k02_what_is_no_text_has_no_code(monkeypatch, text):
    monkeypatch.setenv(PEPPER_ENV, KEY)
    assert typed_text_code(text) is None


@pytest.mark.parametrize("pepper", [None, "", "  "])
def test_k03_without_a_key_there_is_no_code(monkeypatch, pepper):
    monkeypatch.delenv(PEPPER_ENV, raising=False)
    if pepper is not None:
        monkeypatch.setenv(PEPPER_ENV, pepper)
    assert typed_text_code(TEXT) is None
    assert typed_text_tag(TEXT) == "query_hash=none length=%d" % len(TEXT)


# --------------------------------------------------------------------------- the stored row
class _Store:
    """Stands in for the admin client: keeps the rows of the audit table."""

    def __init__(self):
        self.rows = []

    def table(self, name):
        assert name == "admin_audit_log"
        return self

    def insert(self, row):
        self.rows.append(row)
        return self

    def execute(self):
        return SimpleNamespace(data=[])


@pytest.fixture
def store(monkeypatch):
    held = _Store()
    monkeypatch.setattr(audit_service, "get_admin_supabase_client", lambda: held)
    stopped = SimpleNamespace(allowed=False, reason="synthetic", category="synthetic")
    safety = SimpleNamespace(check_query_intent=lambda _query: stopped)
    monkeypatch.setattr(
        content_safety_service, "get_content_safety_service", lambda: safety
    )
    return held


def _stopped(kind, store):
    """One request that the word filter stops; the row is written behind it."""
    service = scs.StructuredComparisonService()

    async def run():
        if kind == "compare":
            said = await service.compare_from_text(TEXT, explicit_pair=PAIR)
        else:
            events = service.compare_from_text_streaming(TEXT, explicit_pair=PAIR)
            said = [event async for event in events][-1][1]
        for _ in range(300):
            if store.rows:
                break
            await asyncio.sleep(0.01)
        return said

    return asyncio.run(run())


@pytest.mark.parametrize("pepper", [KEY, ""], ids=["key", "no key"])
@pytest.mark.parametrize("kind", ["compare", "stream"])
def test_r01_a_stopped_request_is_stored_by_its_code(monkeypatch, store, kind, pepper):
    monkeypatch.setenv(PEPPER_ENV, pepper)
    assert _stopped(kind, store)["success"] is False
    (row,) = store.rows
    code = _keyed(TEXT) if pepper else None
    assert row["event_type"] == "content_blocked"
    assert row["details"] == {"layer": "query_prefilter", "query_hash": code}
    plain = hashlib.sha256(TEXT.encode("utf-8")).hexdigest()
    assert plain not in repr(row) and "zorvex" not in repr(row)


# --------------------------------------------------------------------------- the lines
class _Refused(Exception):
    code = "23505"


def _no_store():
    raise _Refused("Failing row contains (zorvex, quillane)")


PLACES = [
    ("get_cached_specs", ("specs:k",), "L2 specs miss"),
    ("save_specs", ("specs:k", "zorvex", "quillane", None, None, {}), "save specs"),
    ("get_cached_price", ("price:k", "bahrain"), "L2 price miss (bahrain)"),
    (
        "save_price",
        ("price:k", "zorvex", "quillane", None, "bahrain", {}),
        "save price (bahrain)",
    ),
    ("get_cached_reviews", ("reviews:k",), "L2 reviews miss"),
    ("save_reviews", ("reviews:k", "zorvex", "quillane", None, {}), "save reviews"),
]


@pytest.mark.parametrize("name, args, what", PLACES)
def test_l01_a_failed_read_or_save_says_what_and_why(
    monkeypatch, caplog, name, args, what
):
    caplog.set_level("DEBUG")
    monkeypatch.setattr(pds, "get_admin_supabase_client", _no_store)
    assert asyncio.run(getattr(pds, name)(*args)) is None
    (said,) = [r.getMessage() for r in caplog.records if r.name == pds.logger.name]
    why = ": type=_Refused code=23505"
    if what.startswith("L2"):
        assert said == what + why
        return
    known = "Failed to " + what + why + " line="  # a save also names its place
    assert said.startswith(known)
    source, first = inspect.getsourcelines(getattr(pds, name))
    assert "get_admin_supabase_client()" in source[int(said[len(known) :]) - first]


def test_l02_a_kept_answer_for_reviews(monkeypatch, caplog):
    caplog.set_level("DEBUG")
    monkeypatch.setattr(review_service, "get_cached", lambda _key: {"average": 4.5})
    asked = review_service.get_reviews("zorvex", "quillane", None, TEXT)
    assert asyncio.run(asked) == {"average": 4.5, "_cached": True}
    name = review_service.logger.name
    said = [r.getMessage() for r in caplog.records if r.name == name]
    assert said == ["Reviews cache hit"]


# --------------------------------------------------------------------------- the fence
def _trees():
    for path in sorted(APP.rglob("*.py")):
        yield path.name, ast.parse(path.read_text(encoding="utf-8"))


def _calls(tree, *names):
    for call in ast.walk(tree):
        if isinstance(call, ast.Call):
            if getattr(call.func, "attr", getattr(call.func, "id", None)) in names:
                yield call


def test_f01_every_call_of_the_writer_passes_the_keyed_code():
    found, kinds = {}, []
    for name, tree in _trees():
        for call in _calls(tree, "log_content_blocked"):
            said = {k.arg: ast.unparse(k.value) for k in call.keywords}
            assert not call.args and set(said) == {"layer", "query_hash"}, name
            found.setdefault(name, []).append(said["query_hash"])
        for call in _calls(tree, "log_audit_event"):
            kinds += [name] * ("'content_blocked'" in ast.unparse(call))
    assert found == {
        "image_routes.py": ["typed_text.typed_text_code(_hash_input)"],
        "structured_comparison_service.py": ["typed_text_code(query)"] * 5,
        "url_extraction_service.py": ["typed_text_code(query)"],
    }
    assert kinds == ["audit_service.py"]


#: The names that a request text or a part of it goes by.
TEXTS = {"query", "q", "_hash_input", "search_query", "names", "brand", "name"}
TEXTS |= {"product_a", "product_b", "product1", "product2"}


def _plain(tree):
    """The lines that make a plain hash of one of these."""
    known = {"hashlib", "_hashlib"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "hashlib":
            known |= {part.asname or part.name for part in node.names}
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        if ast.unparse(call.func).split(".")[0] not in known:
            continue
        used = [getattr(n, "id", getattr(n, "attr", None)) for n in ast.walk(call)]
        if TEXTS & set(used):
            yield call.lineno


def test_f02_no_plain_hash_of_a_request_text_is_made():
    assert {name: found for name, t in _trees() if (found := list(_plain(t)))} == {}


@pytest.mark.parametrize(
    "said, seen",
    [
        ("hashlib.sha256(query.encode()).hexdigest()", True),
        ("_hashlib.md5(body.query.encode())", True),
        ("hashlib.sha256(' vs '.join(names[:2]).encode())", True),
        ("from hashlib import sha256 as s\ns(q.encode())", True),
        ("hashlib.sha256(body).hexdigest()", False),
        ("typed_text_code(query)", False),
    ],
)
def test_f03_what_the_fence_sees(said, seen):
    assert bool(list(_plain(ast.parse(said)))) is seen
