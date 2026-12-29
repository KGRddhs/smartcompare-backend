"""LOG-LINE: one form for the log lines of an outgoing call.

Every host behind example.test, every name and every value here is invented. No test opens a
connection: the two services talk to a stand-in for the network.
"""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest

from app.middleware.logging_config import StructuredFormatter
from app.services import scrapedo_service, sentry_service, youtube_service

REPO = Path(__file__).resolve().parents[1]
#: the pieces of the invented value, with signs between them that an address writes in many ways
PIECES = (
    "zorvex",
    "quillan",
    "brindle",
    "fathomy",
    "glimmer",
    "harrowk",
    "jaspern",
    "kestrol",
    "lumenor",
    "marrowe",
)
VALUE = "".join(piece + sign for piece, sign in zip(PIECES, "+/=~ &#'\"%"))
PAGE = "<html>" + "a page of a shop " * 60 + "</html>"
FOUND = {"items": [{"id": {"videoId": "vid1"}}]}
STATS = {
    "items": [
        {
            "id": "vid1",
            "snippet": {"title": "A review", "channelTitle": "A channel"},
            "statistics": {"viewCount": "7", "likeCount": "3", "commentCount": "2"},
        }
    ]
}


class _Lines(logging.Handler):
    """Every record as a job prints it, as the web service prints it, and as it was handed over."""

    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.job, self.web, self.raw = [], [], []

    def emit(self, record):
        self.job.append(
            record.name + "|" + logging.Formatter("%(message)s").format(record)
        )
        self.web.append(StructuredFormatter().format(record))
        self.raw.append(repr((record.msg, record.args)))

    def none_of_the_value(self):
        for line in self.job + self.web + self.raw:
            for piece in PIECES:
                assert piece not in line, line

    def of(self, start):
        return [line for line in self.job if line.partition("|")[2].startswith(start)]


@pytest.fixture
def lines():
    """The set-up of a job: everything from INFO on, httpx's own line too."""
    root, web_library = logging.getLogger(), logging.getLogger("httpx")
    before = root.level, web_library.level, web_library.disabled
    handler = _Lines()
    root.setLevel(logging.INFO)
    web_library.setLevel(logging.INFO)
    web_library.disabled = False
    root.addHandler(handler)
    yield handler
    root.removeHandler(handler)
    root.setLevel(before[0])
    web_library.setLevel(before[1])
    web_library.disabled = before[2]


def _network(monkeypatch, answer):
    """Every client of httpx gets its answers from ``answer(request)``."""
    client = httpx.AsyncClient

    def made(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(answer)
        return client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", made)


@pytest.fixture
def video(monkeypatch):
    monkeypatch.setattr(youtube_service, "YOUTUBE_API_KEY", VALUE)
    monkeypatch.setattr(youtube_service, "get_cached", lambda key: None)
    monkeypatch.setattr(youtube_service, "set_cached", lambda *args: None)
    for name in ("is_circuit_closed", "has_budget"):
        monkeypatch.setattr(youtube_service, name, lambda provider: True)
    monkeypatch.setattr(youtube_service, "try_consume_youtube_credit", lambda: True)
    for name in ("record_usage", "record_failure", "record_success"):
        monkeypatch.setattr(youtube_service, name, lambda *args, **kwargs: None)

    def ask():
        call = youtube_service.fetch_youtube_review_signal(
            "Orvane", "Night", None, "other"
        )
        return asyncio.run(call)

    return ask


@pytest.fixture(params=["render_page", "render_page_with_status"])
def render(request, monkeypatch):
    monkeypatch.setenv("SCRAPEDO_API_TOKEN", VALUE)

    def ask():
        call = getattr(scrapedo_service, request.param)(
            "https://shop.example.test/p?page=2"
        )
        answer = asyncio.run(call)
        return answer[0] if isinstance(answer, tuple) else answer

    return ask


def _whole_value_was_sent(request):
    sent = request.url.params.get("key") or request.url.params.get("token")
    assert sent == VALUE


def _relative(url):
    return url.raw_path.decode("ascii")


def _quoting(kind, form=str):
    def answer(request):
        _whole_value_was_sent(request)
        raise kind("no way to %s" % form(request.url))

    return answer


# -- the video search --


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500, 503])
@pytest.mark.parametrize("second", [False, True], ids=["search", "numbers"])
def test_video_a_refused_call(monkeypatch, lines, video, status, second):
    def answer(request):
        _whole_value_was_sent(request)
        if second and request.url.path.endswith("/search"):
            return httpx.Response(200, json=FOUND)
        return httpx.Response(status, json={"error": {"code": status}})

    _network(monkeypatch, answer)
    assert video() is None
    lines.none_of_the_value()
    (said,) = lines.of("[YOUTUBE] signal fetch failed")
    assert "HTTPStatusError" in said and str(status) in said
    assert "https://www.googleapis.com/youtube/v3/" in said


LEADS_TO = {
    "a whole address": lambda url: str(url) + "&again=1",
    "a path": _relative,
    "a host and a path": lambda url: "//www.example.test" + _relative(url),
    "a name": lambda url: _relative(url).rpartition("/")[2],
    "a query alone": lambda url: "?" + url.query.decode("ascii"),
    "a part": lambda url: "/start#" + url.query.decode("ascii"),
    "inside a query": lambda url: "/sorry?a=1&to=" + quote(str(url), safe=""),
    "inside a path": lambda url: "/sorry/" + quote(str(url), safe=""),
    "inside a path, small": lambda url: "/sorry/"
    + quote(str(url), safe="").replace("%3F", "%3f"),
    "a part inside a path": lambda url: "/sorry/a%23" + url.query.decode("ascii"),
}


@pytest.mark.parametrize("form", LEADS_TO)
def test_video_an_answer_that_leads_elsewhere(monkeypatch, lines, video, form):
    def answer(request):
        _whole_value_was_sent(request)
        return httpx.Response(302, headers={"location": LEADS_TO[form](request.url)})

    _network(monkeypatch, answer)
    assert video() is None
    lines.none_of_the_value()
    (said,) = lines.of("[YOUTUBE] signal fetch failed")
    assert "HTTPStatusError" in said and "302" in said


@pytest.mark.parametrize(
    "kind", [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError]
)
def test_video_a_broken_call(monkeypatch, lines, video, kind):
    _network(monkeypatch, _quoting(kind))
    assert video() is None
    lines.none_of_the_value()
    (said,) = lines.of("[YOUTUBE] signal fetch failed")
    assert kind.__name__ in said and "no way to https://www.googleapis.com" in said


def test_video_an_error_with_a_relative_address(monkeypatch, lines, video):
    _network(monkeypatch, _quoting(httpx.ConnectError, _relative))
    assert video() is None
    lines.none_of_the_value()
    (said,) = lines.of("[YOUTUBE] signal fetch failed")
    assert said.endswith("ConnectError: no way to /youtube/v3/search")


def test_video_an_error_without_words_names_its_kind(monkeypatch, lines, video):
    def answer(request):
        raise httpx.ReadTimeout("")

    _network(monkeypatch, answer)
    assert video() is None
    (said,) = lines.of("[YOUTUBE] signal fetch failed")
    assert said.endswith("ReadTimeout")


def test_video_a_good_call(monkeypatch, lines, video):
    def answer(request):
        _whole_value_was_sent(request)
        return httpx.Response(
            200, json=FOUND if request.url.path.endswith("/search") else STATS
        )

    _network(monkeypatch, answer)
    assert video()["video_count"] == 1
    lines.none_of_the_value()
    said = lines.of("HTTP Request: GET https://www.googleapis.com/youtube/v3/")
    assert len(said) == 2 and all("?key=[value]&part=" in line for line in said)
    assert all(line.endswith('"HTTP/1.1 200 OK"') for line in said)


# -- the render service --


@pytest.mark.parametrize("status", [200, 401, 404, 429, 503])
def test_render_an_answered_call(monkeypatch, lines, render, status):
    def answer(request):
        _whole_value_was_sent(request)
        return httpx.Response(status, text=PAGE)

    _network(monkeypatch, answer)
    assert render() == (PAGE if status == 200 else None)
    lines.none_of_the_value()
    (said,) = lines.of("HTTP Request: GET https://api.scrape.do")
    assert (
        "token=[value]&url=https%3A%2F%2Fshop.example.test" in said
        and str(status) in said
    )


@pytest.mark.parametrize("kind", [httpx.ConnectError, httpx.ReadTimeout, ValueError])
def test_render_a_broken_call(monkeypatch, lines, render, kind):
    _network(monkeypatch, _quoting(kind))
    assert render() is None
    lines.none_of_the_value()
    (said,) = lines.of("[SCRAPEDO]")
    if kind is httpx.ReadTimeout:
        assert "Timeout (" in said and said.endswith(
            "https://shop.example.test/p?page=2"
        )
    else:
        assert (
            "[SCRAPEDO] Error: %s: no way to https://api.scrape.do" % kind.__name__
            in said
        )


def test_render_an_error_with_a_relative_address(monkeypatch, lines, render):
    _network(monkeypatch, _quoting(httpx.ConnectError, _relative))
    assert render() is None
    lines.none_of_the_value()
    (said,) = lines.of("[SCRAPEDO]")
    assert said.endswith("[SCRAPEDO] Error: ConnectError: no way to /")


# -- the filter itself --


def _through(message, *args):
    from app.utils import http_line

    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, message, args, None)
    kept = http_line._FILTER.filter(record)
    return kept, record


ASKED = 'HTTP Request: %s %s "%s %d %s"'


@pytest.mark.parametrize(
    "name", ["key", "token", "api_key", "apikey", "access_token", "KEY", "Token"]
)
@pytest.mark.parametrize(
    "place",
    ["%s=%s", "page=2&%s=%s", "%s=%s&page=2", "a=1&%s=%s&b=2#part", "%s=%s#part"],
)
def test_filter_takes_the_value_and_nothing_else(name, place):
    address = "https://x.example.test/a/b?" + place
    kept, record = _through(
        ASKED, "GET", httpx.URL(address % (name, "zorvex")), "HTTP/1.1", 200, "OK"
    )
    assert kept is True
    shown = 'HTTP Request: GET %s "HTTP/1.1 200 OK"' % (address % (name, "[value]"))
    assert record.getMessage() == shown


def test_filter_takes_every_value_of_a_line():
    kept, record = _through(
        "%s then %s", "https://a.example.test/?key=zorvex", "/b?x=1&token=quillan"
    )
    assert kept is True
    assert (
        record.getMessage()
        == "https://a.example.test/?key=[value] then /b?x=1&token=[value]"
    )


@pytest.mark.parametrize(
    "address",
    [
        "https://shop.example.test/products.json",
        "https://shop.example.test/products.json?limit=250&page=2",
        "https://shop.example.test/s?monkey=1&keyword=oud&tokens=3&apikeys=4&my_token=5&key",
        "https://shop.example.test/key=5/token=6",
        "https://shop.example.test/?key=&token=#key=7",
        "https://shop.example.test/%3Fkey%3D5?a%5Bkey%5D=6&q=100%25",
        "https://shop.example.test/?q=%D8%B9%D8%B7%D8%B1",
    ],
)
def test_filter_leaves_every_other_line(address):
    args = ("GET", httpx.URL(address), "HTTP/2", 429, "Too Many Requests")
    kept, record = _through(ASKED, *args)
    assert kept is True
    assert record.msg is ASKED and record.args == args
    assert all(now is then for now, then in zip(record.args, args))
    assert record.getMessage() == ASKED % args


def test_filter_a_line_that_cannot_be_read_is_not_written():
    class Broken:
        def __str__(self):
            raise RuntimeError("zorvex")

    assert _through("%s %d", "https://a.example.test/?key=zorvex")[0] is False
    assert _through("%s", Broken())[0] is False


def test_filter_is_set_once():
    from app.utils import http_line

    http_line.keep_out()
    http_line.keep_out()
    for name in ("httpx", "httpx2"):
        ours = [f for f in logging.getLogger(name).filters if f is http_line._FILTER]
        assert len(ours) == 1


@pytest.mark.parametrize(
    "text, shown",
    [
        ("Timeout: none of it", "Timeout: none of it"),
        (
            "at https://a.example.test/b/c%20d now",
            "at https://a.example.test/b/c%20d now",
        ),
        ("to '/b?key=zorvex&a=1' and on", "to '/b and on"),
        ("to /b#zorvex and to c?zorvex", "to /b and to c"),
        ("to /b%3Fkey%3Dzorvex and /c%3fzorvex, /d%23zorvex", "to /b and /c /d"),
        ("", ""),
    ],
)
def test_no_query_cuts_every_address_at_its_question_mark(text, shown):
    from app.utils import http_line

    assert http_line.no_query(text) == shown


ALONE = """
import logging, sys
logging.basicConfig(level=logging.INFO, format="%%(message)s", stream=sys.stdout)
import app.services.%s
for name in ("httpx", "httpx2"):
    logging.getLogger(name).info("%%s", name + "://a.example.test/?page=2&key=zorvex")
"""


@pytest.mark.parametrize("service", ["youtube_service", "scrapedo_service"])
def test_each_service_brings_the_filter_into_a_fresh_process(service):
    done = subprocess.run(
        [sys.executable, "-c", ALONE % service],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    for name in ("httpx", "httpx2"):
        assert name + "://a.example.test/?page=2&key=[value]" in done.stdout
    assert "zorvex" not in done.stdout + done.stderr


# -- the error reporter's own copy of a call --


def test_reporter_copy_of_a_call():
    address = str(
        httpx.URL("https://api.scrape.do/", params={"token": VALUE, "render": "true"})
    )
    query = address.partition("?")[2]
    crumb = {
        "type": "http",
        "category": "httplib",
        "data": {"url": address, "http.query": query},
    }
    sentry_service._redact_breadcrumb(crumb, {})
    span = {
        "op": "http.client",
        "description": "GET " + address,
        "data": dict(crumb["data"]),
    }
    span["data"].update({"url": address, "http.query": query})
    event = sentry_service._before_send_transaction({"spans": [span]}, {})
    for piece in PIECES:
        assert piece not in json.dumps([crumb, event]), piece
    assert crumb["data"]["http.query"] == "token=[Filtered]&render=[Filtered]"


def test_reporter_copy_of_a_handled_error():
    address = str(httpx.URL("https://www.googleapis.com/x", params={"key": VALUE}))
    answer = httpx.Response(403, request=httpx.Request("GET", address))
    try:
        answer.raise_for_status()
    except httpx.HTTPStatusError as exc:
        crumb = {"category": "a", "message": "it failed: %s" % exc}
        sentry_service._redact_breadcrumb(crumb, {})
    assert crumb["message"] == "it failed: <HTTPStatusError>"


# -- the fence: who may put an account parameter into an address --

NAMES = frozenset({"key", "token", "api_key", "apikey", "access_token"})
_LEFT_OPEN = re.compile(r"(?i)(?:^|[?&])(?:key|token|api_?key|access_token)=(?:$|%|\{)")
#: calls that make the query of an address from what they are handed first
HANDED = frozenset({"urlencode", "QueryParams", "copy_merge_params"})
ONE_BY_ONE = frozenset({"copy_add_param", "copy_set_param"})
THE_TWO = ["app/services/scrapedo_service.py", "app/services/youtube_service.py"]


def _in_an_address(source):
    """The lines where a parameter of the list goes into an address: a key of what is given as
    ``params`` or handed to a call that makes a query, or a text that ends behind ``key=``.
    """
    tree, found = ast.parse(source), set()
    texts = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        )
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }

    def named_so(node):
        return (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.lower() in NAMES
        )

    def keys_of(value):
        for node in ast.walk(value):
            if isinstance(node, ast.Dict):
                yield from (k for k in node.keys if k is not None and named_so(k))
            elif isinstance(node, ast.Tuple) and node.elts and named_so(node.elts[0]):
                yield node
            elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "dict":
                yield from (
                    w.value for w in node.keywords if (w.arg or "").lower() in NAMES
                )

    calls = [
        (getattr(node.func, "attr", getattr(node.func, "id", "")), node)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    ]
    given = [w.value for _, node in calls for w in node.keywords if w.arg == "params"]
    given += [arg for name, node in calls if name in HANDED for arg in node.args[:1]]
    places = {ast.unparse(v) for v in given if isinstance(v, (ast.Name, ast.Attribute))}
    for name, node in calls:
        if name in ONE_BY_ONE and node.args and named_so(node.args[0]):
            found.add(node.lineno)
        if name == "update" and ast.unparse(node.func)[: -len(".update")] in places:
            given += node.args[:1]
            given += [ast.Call(ast.Name("dict"), [], node.keywords)]
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            for target in getattr(node, "targets", None) or [node.target]:
                if ast.unparse(target) in places:
                    given.append(node.value)
                elif isinstance(target, ast.Subscript) and named_so(target.slice):
                    if ast.unparse(target.value) in places:
                        found.add(node.lineno)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in texts and _LEFT_OPEN.search(node.value):
                found.add(node.lineno)
    for value in given:
        found.update(key.lineno for key in keys_of(value))
    return sorted(found)


@pytest.mark.parametrize(
    "source, lines_found",
    [
        ('get(u, params={"key": K})', [1]),
        ('get(u, params={"q": q, "Token": K})', [1]),
        ('p = {"q": q}\np["api_key"] = K\nget(u, params=p)', [2]),
        ('p: dict = {"apikey": K}\nget(u, params=p)', [1]),
        ('get(u, params=[("q", q), ("access_token", K)])', [1]),
        ('get(u, params={**more, "token": K})', [1]),
        ('get(f"https://a.example.test/?key={K}")', [1]),
        ('get("https://a.example.test/?page=2&token=" + K)', [1]),
        ('get("https://a.example.test/?key=%s" % K)', [1]),
        ('get("https://a.example.test/?key={}".format(K))', [1]),
        ('get(u + "?" + urlencode({"q": q, "key": K}))', [1]),
        ('p = {"key": K}\nget(u + "?" + parse.urlencode(p))', [1]),
        ("get(u, params=dict(q=q, key=K))", [1]),
        ('p = {"q": q}\np.update({"token": K})\nget(u, params=p)', [2]),
        ('p = {"q": q}\np.update(token=K)\nget(u, params=p)', [2]),
        ('self.p = {"key": K}\nget(u, params=self.p)', [1]),
        ('get(u.copy_add_param("key", K))', [1]),
        ('get(u + "?" + "&".join(["q=" + q, "key=" + K]))', [1]),
        ('get(u, params=httpx.QueryParams({"apikey": K}))', [1]),
        ('p = {"key": 1}\nseen.update({"key": 2})\nget(u, params=q)', []),
        ('log("the key=%s of %s", k, q)', []),
        ('"""?key="""\nget(u, params={"q": q, "keyword": 1})', []),
        ('p = {"key": K}\nget(u, headers=p)', []),
        ('post(u, json={"token": K})', []),
        ('get("https://a.example.test/?key=5&page=")', []),
    ],
)
def test_fence_sees_what_it_should(source, lines_found):
    assert _in_an_address(source) == lines_found


def test_fence_two_services_and_no_other():
    found = []
    for folder in ("app", "scripts"):
        for path in sorted((REPO / folder).rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            if _in_an_address(source):
                found.append(path.relative_to(REPO).as_posix())
    assert found == THE_TWO


@pytest.mark.parametrize("name", THE_TWO)
def test_fence_their_error_lines_go_through_the_helper(name):
    tree = ast.parse((REPO / name).read_text(encoding="utf-8"))
    raw = []
    for handler in (
        node for node in ast.walk(tree) if isinstance(node, ast.ExceptHandler)
    ):
        safe = {
            id(arg)
            for node in ast.walk(handler)
            if isinstance(node, ast.Call)
            and getattr(node.func, "attr", "") == "no_query"
            for said in node.args
            if isinstance(said, ast.Call)
            and getattr(said.func, "id", "") == "exc_summary"
            for arg in said.args
        }
        for call in (node for node in ast.walk(handler) if isinstance(node, ast.Call)):
            if getattr(getattr(call.func, "value", None), "id", "") != "logger":
                continue
            assert call.func.attr != "exception" and "exc_info" not in {
                k.arg for k in call.keywords
            }
            raw += [
                node.lineno
                for node in ast.walk(call)
                if isinstance(node, ast.Name)
                and node.id == handler.name
                and id(node) not in safe
            ]
    assert raw == []


def test_warming_job_is_rebuilt_with_them():
    watched = json.loads((REPO / "railway.warmer.json").read_text(encoding="utf-8"))
    patterns = watched["build"]["watchPatterns"]
    assert set(THE_TWO) | {"app/utils/http_line.py"} <= set(patterns)
    assert patterns[0] == "scripts/cron_warm_price_cache.py"
    assert patterns[-1] == "railway.warmer.json"
