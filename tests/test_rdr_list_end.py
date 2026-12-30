"""RDR-SMALL, how a shop's list ended. When the nightly reader cannot read a shop's list,
its log keeps one word. With ENABLE_FEED_WALKER_LIST_END on, a line after the shop's own
one says what kind of answer came: the status, the kind of body, whether a redirect had
sent the reading on, and whether a WooCommerce page carries that system's own "coming
soon" tag. Log only: no request, wait, reason or row changes. ``front_mark=0`` means
"not seen", never "open". Every shop and answer is invented; no row opens a connection.
"""

import json
import logging
import time

import pytest

from tests import test_rdr_keep_cut as kept
from tests import test_rdr_retry as rty

SWITCH = "ENABLE_FEED_WALKER_LIST_END"
JSON = {"content-type": "application/json"}
CHECK = {"cf-mitigated": "challenge"}
TAG = "<meta name='woo-coming-soon-page' content='yes'>"
#: the kept cut's bench: a full page has two products, and the store can be asked
go = kept.go


def _rules():
    """The reader's rules file, which holds the look at a page's head."""
    from scripts import feed_row_rules

    return feed_row_rules


def _html(head="", body=""):
    page = "<!DOCTYPE html><html><head>%s</head><body>%s</body></html>"
    return page % (head, body)


FRONT = _html(TAG)
#: a shop for every end that has a line, two without one, and two that are read
NIGHT = [
    ("S1", [(404, {}, "")]),
    ("W1", [(503, {}, FRONT)]),
    ("S2", []),
    ("S3", [(200, JSON, "{}")]),
    ("W2", [(403, CHECK, "")]),
    ("S4", [rty._no(None)]),
    ("W3", []),
    ("S5", [(403, CHECK, FRONT)]),
]


def _night(monkeypatch, tmp_path, caplog, world, value="true", retry=None, extra=()):
    """One writing night with the new switch at ``value`` (None: not set)."""
    more = ((SWITCH, value),) + rty.ONE_PROBE + tuple(extra)
    return rty._go(
        monkeypatch, tmp_path, caplog, world, retry, main="apply", extra=more
    )


def _ends(run):
    """The lines on list ends, without the reader's prefix."""
    head = run.prefix + " "
    return [m[len(head) :] for m in run.msgs if m.startswith(head + "list_end")]


def _end(label, status, body, reason="bad_feed", moved=0, mark=0):
    said = "list_end host=%s reason=%s status=%d " % (rty._h(label), reason, status)
    return said + "body=%s moved=%d front_mark=%d" % (body, moved, mark)


def _did(run):
    """All that a night did and said, without the lines on list ends."""
    did = rty._snap(run)
    did["records"] = [r for r in did["records"] if " list_end" not in r[2]]
    return did


def test_l1_unset_is_today(monkeypatch, tmp_path, caplog):
    base = _night(monkeypatch, tmp_path, caplog, NIGHT, None)
    assert not [m for m in base.msgs if "list_end" in m]
    for word in [*rty._d09().OFF_SPELLINGS, "dry", "apply", "2"]:
        run = _night(monkeypatch, tmp_path, caplog, NIGHT, word)
        assert rty._snap(run) == rty._snap(base), "the switch at %r" % word


@pytest.mark.parametrize("word", ["true", " ON "])
def test_l2_the_lines_of_a_night(monkeypatch, tmp_path, caplog, word):
    """One line a shop, right after the shop's own; nothing else changes."""
    base = _night(monkeypatch, tmp_path, caplog, NIGHT, None)
    run = _night(monkeypatch, tmp_path, caplog, NIGHT, word)
    assert _ends(run) == [
        _end("S1", 404, "empty"),
        _end("W1", 503, "html", reason="throttled", mark=1),
        _end("S3", 200, "plain"),
        _end("W2", 403, "empty", reason="challenge"),
    ]
    assert _did(run) == rty._snap(base)
    for line, label in zip(_ends(run), ["S1", "W1", "S3", "W2"], strict=True):
        assert run.index(line) == [run.host_line(label, "l2") + 1]


@pytest.mark.parametrize("label", ["S1", "W1"])
@pytest.mark.parametrize(
    "answer, status, body",
    [
        (rty._fail, 0, "empty"),
        ((403, {}, ""), 403, "empty"),
        ((404, {}, "<html><body>gone</body></html>"), 404, "html"),
        ((500, {}, "invented words"), 500, "plain"),
        ((200, JSON, ""), 200, "empty"),
        ((200, JSON, "<!doctype html><p>a shop</p>"), 200, "html"),
        ((200, JSON, '{"products": ['), 200, "plain"),
        ((200, JSON, '{"note": "invented"}'), 200, "plain"),
    ],
)
def test_l3_every_kind_of_answer(
    monkeypatch, tmp_path, caplog, label, answer, status, body
):
    run = _night(monkeypatch, tmp_path, caplog, [(label, [answer])])
    assert _ends(run) == [_end(label, status, body)]
    assert run.reason(label, "l3") == "bad_feed"


SEEN = [
    FRONT,
    _html('<meta name="woo-coming-soon-page" content="yes">'),
    _html("<meta content='yes' name='woo-coming-soon-page'/>"),
    _html("<META CONTENT=\"YES\" NAME='WOO-COMING-SOON-PAGE' >"),
    _html("<title>a</title><style>p{}</style><!-- b -->" + TAG),
    _html("<script>var a = '</head><body>';</script>" + TAG),
    _html('<meta name="description" content="a > b <!-- c">' + TAG),
    _html("<!-->" + TAG),
    _html("<!--->" + TAG),
    _html("<header>x</header>" + TAG),
    # one quotation mark too many in a meta tag before or behind it, as browsers take it
    _html('<meta name="theme-color" content="#fff"">' + TAG),
    _html("<meta name='description' content='Men's perfume'>" + TAG),
    _html('<meta name="description" content="Oud 5" box and more">' + TAG),
    _html(TAG + '<meta name="copyright" content=Invented">'),
    "<html><head>" + TAG + "<body>no end of the head",
    # what only begins like a meta tag is none, and takes no end of the head with it
    "<html><head>" + TAG + "<metadata</head>",
]
UNSEEN = [
    _html(body=TAG),
    "<html><head></head>" + TAG + "<body></body></html>",
    _html("<!-- " + TAG + " -->"),
    _html("<script>var a = " + TAG + ";</script>"),
    _html("<style>" + TAG + "</style>"),
    _html("<title>" + TAG + "</title>"),
    _html('<meta name="description" content="' + TAG + '">'),
    _html(TAG.replace("yes", "no")),
    _html(TAG.replace("woo-", "")),
    _html(TAG.replace("<meta ", "<metadata ")),
    _html("<meta name='woo-coming-soon-page'>"),
    _html(TAG[:-1] + " data-more='1'>"),
    _html(TAG + "<!-- never closed"),
    _html(TAG + "<script>never closed"),
    "<html><head>" + TAG + "<meta name='never closed",
    "<html><head>" + TAG,
    '{"note": "' + TAG + '"}',
    "",
    None,
    b"x",
]


def test_l4_the_tag():
    """Only the one tag, only in a head that ends."""
    front_mark = _rules().front_mark
    assert [n for n, page in enumerate(SEEN) if front_mark(page) is not True] == []
    assert [n for n, page in enumerate(UNSEEN) if front_mark(page) is not False] == []


def test_l4b_a_hostile_page_costs_no_time():
    front_mark = _rules().front_mark
    pieces = ["<", "</hea", "<meta ", '<meta "', "<meta a='", "<!--", "<!---->"]
    pieces += ["<script>", "<title>", "<meta =", "<meta =' "]
    pages = [piece * 40000 for piece in pieces]
    pages += ["<meta" + " " * 200000, "<meta name" + " " * 200000 + ">"]
    start = time.process_time()
    assert not any(front_mark(page) for page in pages)
    assert time.process_time() - start < 3


@pytest.mark.parametrize(
    "answer, status, reason",
    [
        ((503, {}, FRONT), 503, "throttled"),
        ((403, CHECK, FRONT), 403, "challenge"),
        ((404, {}, FRONT), 404, "bad_feed"),
        ((200, {}, FRONT), 200, "bad_feed"),
    ],
)
def test_l5_a_closed_front_keeps_its_reason(
    monkeypatch, tmp_path, caplog, answer, status, reason
):
    run = _night(monkeypatch, tmp_path, caplog, [("W1", [answer]), ("W2", [])])
    assert _ends(run) == [_end("W1", status, "html", reason=reason, mark=1)]
    assert run.reason("W1", "l5") == reason and run.reason("W2", "l5") == "ok"


def test_l5b_the_second_ask_has_the_last_word(monkeypatch, tmp_path, caplog):
    world = [("W1", [rty._no(60), (503, {}, FRONT)])]
    base = _night(monkeypatch, tmp_path, caplog, world, None, retry="apply")
    run = _night(monkeypatch, tmp_path, caplog, world, retry="apply")
    assert _ends(run) == [_end("W1", 503, "html", reason="throttled", mark=1)]
    assert _did(run) == rty._snap(base) and len(run.rig.urls()) == 2


def test_l5c_the_throttle_stop_stays(monkeypatch, tmp_path, caplog):
    """Three Shopify shops say "too many" and the rest of them are left out, as before."""
    spec = [("S0", [(404, {}, "")]), ("W1", [(503, {}, FRONT)])]
    spec += [(label, [rty._no(60)]) for label in ("S1", "S2", "S3")]
    spec += [("S4", []), ("W2", [])]
    stop = ((rty.STOP_SWITCH, "apply"),)
    base = _night(monkeypatch, tmp_path, caplog, spec, None, extra=stop)
    run = _night(monkeypatch, tmp_path, caplog, spec, extra=stop)
    front = _end("W1", 503, "html", reason="throttled", mark=1)
    assert _ends(run) == [_end("S0", 404, "empty"), front]
    assert run.reason("S4", "l5c") == "throttle_stop" and run.urls_of("S4") == []
    assert _did(run) == rty._snap(base)


def test_l6_a_shopify_shop(monkeypatch, tmp_path, caplog):
    """The tag is WooCommerce's: never seen here; no line at a busy or checking shop."""
    spec = [("S1", [(404, {}, FRONT)]), ("S2", [(503, {}, FRONT)])]
    run = _night(monkeypatch, tmp_path, caplog, [*spec, ("S3", [(403, CHECK, FRONT)])])
    assert _ends(run) == [_end("S1", 404, "html")]


def _sent_on(label, answer, to=None):
    """A shop whose list address leads to another one, which gives ``answer``."""

    def build():
        merchants, routes = rty._world([(label, [])])
        there = to or rty._origin(label) + "/zanvoria/list"
        routes[next(iter(routes))] = rty._always((302, {"Location": there}, ""))
        return merchants, {**routes, there: rty._then([], answer)}

    return build


@pytest.mark.parametrize("label", ["S1", "W1"])
@pytest.mark.parametrize("answer, status", [((404, {}, ""), 404), (rty._fail, 0)])
def test_l7_sent_on(monkeypatch, tmp_path, caplog, label, answer, status):
    world = _sent_on(label, answer)
    base = _night(monkeypatch, tmp_path, caplog, world, None)
    run = _night(monkeypatch, tmp_path, caplog, world)
    assert _ends(run) == [_end(label, status, "empty", moved=1)]
    assert _did(run) == rty._snap(base) and len(run.rig.urls()) == 2


def test_l7b_where_there_is_no_line(monkeypatch, tmp_path, caplog):
    """Sent to another shop's address, a currency page that fails, and the two readers
    that open each product's page."""
    away = _sent_on("W1", (404, {}, ""), rty._origin("X1") + "/list")
    run = _night(monkeypatch, tmp_path, caplog, away)
    assert run.reason("W1", "l7b") == "robots" and _ends(run) == []
    strict = ((rty.STRICT_FLAG, "true"),)
    run = _night(monkeypatch, tmp_path, caplog, [("S1", [])], extra=strict)
    assert run.reason("S1", "l7b") == "bad_feed" and _ends(run) == []
    for name, flag, row in rty.READERS:
        mod = rty._reader_mod(name)
        world = rty._reader_world(mod, row, {mod.EXPECTED_URLS[0]: [(500, {}, "")]})
        run = _night(monkeypatch, tmp_path, caplog, world, extra=((flag, "apply"),))
        assert [shop["reason"] for shop in run.report["hosts"]] == ["bad_feed"], name
        assert _ends(run) == [], name


@pytest.mark.parametrize(
    "label, last, status, body, more",
    [
        ("W1", (503, {}, FRONT), 503, "html", {"reason": "throttled", "mark": 1}),
        ("W1", (500, {}, ""), 500, "empty", {}),
        ("S1", rty._fail, 0, "empty", {}),
        ("S1", (200, JSON, "{"), 200, "plain", {}),
    ],
)
def test_l8_a_later_page_of_a_kept_cut(go, label, last, status, body, more):
    world = kept._shops((label, {3: last}))
    base = go(world, keep="apply")
    run = go(world, keep="apply", extra=((SWITCH, "true"),))
    assert _ends(run) == [_end(label, status, body, **more)]
    assert _did(run) == rty._snap(base)
    assert bool(kept._written(run)) is (last != (200, JSON, "{"))


def test_l9_a_fault_costs_its_line_only(monkeypatch, tmp_path, caplog):
    def broken(body):
        raise RuntimeError("zanvoria")

    spec = [("W1", [(503, {}, FRONT)]), ("W2", [])]
    base = _night(monkeypatch, tmp_path, caplog, spec, None)
    monkeypatch.setattr(_rules(), "front_mark", broken)
    run = _night(monkeypatch, tmp_path, caplog, spec)
    assert _ends(run) == ["list_end_skipped host=%s (RuntimeError)" % rty._h("W1")]
    levels = [r.levelno for r in run.records if " list_end" in r.getMessage()]
    assert levels == [logging.WARNING] and _did(run) == rty._snap(base)


def test_l10_no_address_and_no_text(monkeypatch, tmp_path, caplog):
    page = _html("<title>zanvoria</title>" + TAG, "zanvoria")
    world = _sent_on("W1", (503, {"Server": "zanvoria"}, page))
    run = _night(monkeypatch, tmp_path, caplog, world)
    want = _end("W1", 503, "html", reason="throttled", moved=1, mark=1)
    assert _ends(run) == [want]
    # RDR-REFUSAL-NOTE's own line holds the answer's words on purpose
    others = [m for m in run.msgs if " refusal host=" not in m]
    assert not [m for m in others if "zanvoria" in m]
    assert "zanvoria" not in json.dumps(run.report)
    assert not [mark for mark in rty.MARKERS if mark in "%s %s" % (run.prefix, want)]


def test_l11_the_switch_is_read_once(monkeypatch, tmp_path, caplog):
    fw, asked = rty._d09()._mods()[1], []
    read = fw.list_end_enabled
    monkeypatch.setattr(fw, "list_end_enabled", lambda: asked.append(1) or read())
    run = _night(monkeypatch, tmp_path, caplog, NIGHT)
    assert asked == [1] and len(_ends(run)) == 4
