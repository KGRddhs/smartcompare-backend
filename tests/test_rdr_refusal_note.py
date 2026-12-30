"""RDR-REFUSAL-NOTE: when a shop refuses (429 or 503) the nightly reader's log says what the refusal says: one line with
the status and the request, how many requests went before it and when, the values of a short fixed list of headers, the
first signs of the body and the names of all headers. The unit asks nothing, changes nothing else and has no switch.

Each RED row names the walker mutant that turns it red again after the build.

  R01  a refused page 1: the whole line as a literal, at INFO, before the shop's host line, with no request more (M1,
       M2, M3, M18).
  R02  strict: a /meta.json refused with 429 and with 503, page 0 (M4, M5, M19).
  R03  refused at page 2: the page, and what the run had asked of the shop until then, its currency probes too (M5, M6).
  R04  the requests before it, of the shop and of the shops of its kind, over a mixed night; a shop that a gate keeps
       from being asked adds none (M7, M8).
  R05  a shop whose walk broke off with a fault adds the requests it had sent (M9).
  R06  the values of the 22 listed headers and of no other, in the list's order; the names of all, sorted, in small
       letters; no record of the run holds the value of any other header (M10, M11).
  R07  a value is cut to 80 signs and the body to 300; white space is single; control and format signs are dropped
       (M12, M13, M14).
  R08  bodies of every shape read back from the line as they were said, Arabic letters as letters, in a value too; one
       refusal is one record, whatever line breaks its body holds (M14, M15).
  R09  an internet address in the body or in a header is written [ip:xxxx], also when the cut would halve it; the four
       signs are the same for the same address in each of its spellings, with a port or behind ::ffff:, and others for
       another; a limit's partition key (pk=) is written so too; a clock time, a version and a ratio stay (M16, M17,
       M28, M29).
  R10  a 503 is said as a 429 is (M19).
  R11  the stop at apply over 29 refused shops: one line for each of the eight that are asked (M1).
  R12  the second ask at apply: the line is the second answer's; none for a shop that then answers; dry: the first's
       (M6).
  R13  a fault of any type in making the line: one WARNING with its type name, and the night is as without the line
       (M20).
  R14  the seconds are whole and count from the run's start, not from the shop's (M21).
  R15  many, long and odd header names: 60 names of at most 40 signs, then how many more (M22).
  R16  a refusal behind a redirect: the last answer's words; the hop is not counted (M30).
  C01  every other end of a shop, at a page or at /meta.json, a refused currency probe and a clean night leave no line
       (M23).
  C02  a night with refusals is, but for the unit's lines, the night of a reader without the note: requests, waits,
       writes, report and every other record, with the stop, the second ask and strict on and off (M24).
  C03  a walk without a run around it leaves no line and ends as before (M25).
  C04  log hygiene of the unit's logger calls (AST), and what the list of headers may hold.

Rules of this file (those of tests/test_rdr_retry.py, whose worlds and run it uses): the walker and the precedent test
modules are imported inside the rows; no new walker name is read before a behaviour assertion. Hermetic: the D09 rig
(fake fetch, validator, sleep, clock and in-memory client), no socket and no real wait. Every host, handle, header value
and answer below is INVENTED (hosts under the reserved name example.test, addresses that no machine on the internet has);
the names of the 22 listed headers are real. A failure message names a row, a label or a count, never a host.
"""

import ast
import asyncio
import importlib
import json
import logging
import re
from datetime import timedelta
from functools import partial

import app.main  # noqa: F401  (FIRST, as D09's autouse _env does: the dotenv-override hazard)

DRY = "true"
APPLY = "apply"
#: the headers whose values the line may hold, in the line's order
LISTED = (
    "retry-after",
    "ratelimit",
    "ratelimit-policy",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-reset",
    "x-envoy-ratelimited",
    "server",
    "via",
    "powered-by",
    "content-type",
    "date",
    "age",
    "cf-ray",
    "cf-mitigated",
    "cf-cache-status",
    "x-request-id",
    "x-dc",
    "x-shopid",
    "x-shardid",
    "x-sorting-hat-podid",
    "x-sorting-hat-shopid",
)


def _rty():
    """The RDR-RETRY rows' module (the invented worlds, the run)."""
    return importlib.import_module("tests.test_rdr_retry")


def _walker():
    return _rty()._d09()._mods()[1]


def _go(monkeypatch, tmp_path, caplog, world, retry=None, **kw):
    """One full walker run over ``world``: the main switch dry, every other one unset but those given."""
    return _rty()._go(monkeypatch, tmp_path, caplog, world, retry, **kw)


def _notes(run):
    """(record number, message without the prefix) of the unit's lines."""
    skip = len(run.prefix) + 1
    return [
        (i, m[skip:]) for i, m in enumerate(run.msgs) if m[skip:].startswith("refusal")
    ]


def _rest(run):
    """Every record that is not the unit's."""
    mine = {i for i, _ in _notes(run)}
    return [
        (r.name, r.levelno, m)
        for i, (r, m) in enumerate(zip(run.records, run.msgs))
        if i not in mine
    ]


def _said(run, label, row):
    """What the one line of a shop says: (its words, the values, the body, the names)."""
    head = "refusal host=%s " % _rty()._h(label)
    lines = [m for _, m in _notes(run) if m.startswith(head)]
    n = len(lines)
    assert n == 1, "%s: %s has %d lines, want 1" % (row, label, n)
    words, rest = lines[0].split(" values=", 1)
    values, end = json.JSONDecoder().raw_decode(rest)
    assert rest[end:].startswith(
        " body="
    ), "%s: the body of %s does not follow the values" % (row, label)
    rest = rest[end + 6 :]
    body, end = json.JSONDecoder().raw_decode(rest)
    assert rest[end:].startswith(
        " names="
    ), "%s: the names of %s do not follow the body" % (row, label)
    return (
        dict(w.split("=", 1) for w in words.split(" ")[1:]),
        values,
        body,
        rest[end + 7 :].split(","),
    )


def _counts(run, label, row):
    words = _said(run, label, row)[0]
    return int(words["shop_before"]), int(words["kind_before"])


def _measured(run, label):
    """The two counts by the rig's own list: the requests before the refused one, the shop's last."""
    urls = run.rig.urls()
    mine = [i for i, u in enumerate(urls) if u.startswith(_rty()._origin(label) + "/")]
    kind = _rty()._origin(label[0])[
        : -len(".example.test")
    ]  # S..: the Shopify shops, W..: the Woo shops
    return len(mine) - 1, sum(1 for u in urls[: mine[-1]] if u.startswith(kind))


def _no(body="", status=429, **headers):
    return status, {k.replace("_", "-"): v for k, v in headers.items()}, body


# ------------------------------------------------------------------------------------------------------------------
# RED rows (fail at base on an AssertionError)
# ------------------------------------------------------------------------------------------------------------------


def test_rdr_refusal_note_r01_the_line(monkeypatch, tmp_path, caplog):
    said = {
        "X-Own-Word": "own",
        "Retry-After": "90",
        "Server": "invented-edge",
        "Set-Cookie": "crumb=own; Path=/",
        "Date": "Wed, 30 Dec 2026 01:20:33 GMT",
        "X-RateLimit-Limit": "40, 40;w=1",
    }
    world = [("S1", [(429, said, '{"errors":\r\n   "asked too   often"}')]), ("S2", [])]
    run = _go(monkeypatch, tmp_path, caplog, world)
    want = (
        "refusal host=rty-s1.example.test status=429 at=feed page=1 shop_before=0 kind=shopify kind_before=0 "
        'seconds=0 values={"retry-after":"90","x-ratelimit-limit":"40, 40;w=1","server":"invented-edge",'
        '"date":"Wed, 30 Dec 2026 01:20:33 GMT"} body="{\\"errors\\": \\"asked too often\\"}" '
        "names=date,retry-after,server,set-cookie,x-own-word,x-ratelimit-limit"
    )
    notes = _notes(run)
    assert [m for _, m in notes] == [
        want
    ], "r01: not the one line expected (%d lines)" % len(notes)
    assert (
        run.records[notes[0][0]].levelno == logging.INFO
    ), "r01: the line is not at INFO"
    assert (
        notes[0][0] == run.host_line("S1", "r01") - 1
    ), "r01: the line is not right before the host line"
    rty = _rty()
    asked = run.rig.urls() == [rty._page("S1"), rty._page("S2"), rty._probe("S2")]
    assert (
        asked
    ), "r01: %d requests, want the refused one and the next shop's two" % len(
        run.rig.urls()
    )


def test_rdr_refusal_note_r02_the_meta_page(monkeypatch, tmp_path, caplog):
    world = _rty()._strict_world(
        [
            ("S1", [], []),
            ("S2", [_no("not now")], []),
            ("S3", [_no("nor now", 503)], []),
        ]
    )
    run = _go(monkeypatch, tmp_path, caplog, world, strict=DRY)
    want = [
        "refusal host=rty-s2.example.test status=429 at=meta page=0 shop_before=0 kind=shopify kind_before=2 "
        'seconds=0 values={} body="not now" names=-',
        "refusal host=rty-s3.example.test status=503 at=meta page=0 shop_before=0 kind=shopify kind_before=3 "
        'seconds=0 values={} body="nor now" names=-',
    ]
    assert [
        m for _, m in _notes(run)
    ] == want, "r02: not the two lines expected (%d)" % len(_notes(run))
    for label in ("S2", "S3"):
        asked = run.urls_of(label)
        assert asked == [
            _rty()._origin(label) + "/meta.json"
        ], "r02: a refused shop got %d requests, want 1" % len(asked)
        assert run.reason(label, "r02") == "throttled", "r02: a shop did not end so"


def test_rdr_refusal_note_r03_a_later_page(monkeypatch, tmp_path, caplog):
    rty = _rty()
    run = _go(monkeypatch, tmp_path, caplog, rty._two_pages([], [_no()]))
    words = _said(run, "S1", "r03")[0]
    assert (words["at"], words["page"]) == (
        "feed",
        "2",
    ), "r03: the line does not name page 2"
    want = [rty._page("S1")] + [rty._probe("S1")] * 3 + [rty._page("S1", 2)]
    assert (
        run.rig.urls() == want
    ), "r03: not page 1, its three probes and page 2 (%d)" % len(run.rig.urls())
    assert _counts(run, "S1", "r03") == (
        4,
        4,
    ), "r03: not the four requests before page 2"


def test_rdr_refusal_note_r04_the_requests_before(monkeypatch, tmp_path, caplog):
    rty = _rty()

    def world():
        spec = [
            ("S1", []),
            ("W1", []),
            ("S2", [_no()]),
            ("S3", []),
            ("W2", [_no()]),
            ("S4", [_no()]),
            ("W3", [_no()]),
        ]
        merchants, routes = rty._world(spec)
        merchants[3] = rty._d09()._merchant(
            rty._h("S3"), tos=None, rank=4
        )  # its gate keeps it from being asked
        return merchants, routes

    run = _go(monkeypatch, tmp_path, caplog, world)
    assert run.urls_of("S3") == [], "r04: the gated shop was asked"
    for label, want in (("S2", (0, 2)), ("W2", (0, 1)), ("S4", (0, 3)), ("W3", (0, 2))):
        assert (
            _counts(run, label, "r04") == want
        ), "r04: the counts of %s are not %d and %d" % ((label,) + want)
        assert _measured(run, label) == want, (
            "r04: the rig counted other requests before %s" % label
        )


def test_rdr_refusal_note_r05_a_walk_that_broke_off(monkeypatch, tmp_path, caplog):
    fw, rty = _walker(), _rty()
    probe = fw._probe_currency

    async def broken(walk, *args, **kwargs):
        if walk.host == rty._h("S1"):
            raise RuntimeError("invented")
        return await probe(walk, *args, **kwargs)

    monkeypatch.setattr(fw, "_probe_currency", broken)
    run = _go(monkeypatch, tmp_path, caplog, [("S1", []), ("S2", []), ("S3", [_no()])])
    assert (
        run.reason("S1", "r05") == "error_RuntimeError"
    ), "r05: the first walk did not break off"
    assert _counts(run, "S3", "r05") == (
        0,
        3,
    ), "r05: not the one request of the broken walk and the next shop's two"
    assert _measured(run, "S3") == (
        0,
        3,
    ), "r05: the rig counted other requests before the refusal"


def test_rdr_refusal_note_r06_the_listed_values_only(monkeypatch, tmp_path, caplog):
    said = {name.title(): "said %d" % i for i, name in enumerate(LISTED)}
    others = (
        "Set-Cookie",
        "Cookie",
        "Authorization",
        "Proxy-Authenticate",
        "X-Own-Word",
        "Location",
        "Server-Timing",
    )
    said.update({name: "invented-own-%d" % i for i, name in enumerate(others)})
    said = {
        name: said[name] for name in sorted(said, key=lambda n: n[::-1])
    }  # neither the list's order nor sorted
    run = _go(
        monkeypatch,
        tmp_path,
        caplog,
        [("S1", [(429, said, "")]), ("W1", [(503, said, "")])],
    )
    for label in ("S1", "W1"):
        _, values, _, names = _said(run, label, "r06")
        want = [(name, "said %d" % i) for i, name in enumerate(LISTED)]
        assert list(values.items()) == want, (
            "r06 %s: not the values of the listed headers, in order" % label
        )
        assert names == sorted(n.lower() for n in said), (
            "r06 %s: not the names of all headers, sorted" % label
        )
    held = sum(1 for m in run.msgs if "invented-own" in m)
    assert held == 0, (
        "r06: %d records hold the value of a header that is not listed" % held
    )


def test_rdr_refusal_note_r07_the_cuts(monkeypatch, tmp_path, caplog):
    # each: (a header's value, the body, the value said, the body said)
    long = "".join(chr(97 + i % 26) for i in range(1000))
    cases = (
        ("the cuts", long, long, long[:80], long[:300]),
        ("just as long", long[:80], long[:300], long[:80], long[:300]),
        ("a cut at a space", "a" * 79 + " b", "b" * 299 + " c", "a" * 79, "b" * 299),
        (
            "white space",
            "  one \t two  ",
            "\r\n one\n\n\ttwo\u00a0\u2028 three\x0b\x1f four ",
            "one two",
            "one two three four",
        ),
        (
            "control signs",
            "o\x00ne\x7f",
            "\ufeff\x1b[31mone\u200b \x00 \u202etwo\x85three",
            "one",
            "[31mone two three",
        ),
    )
    world = [
        ("S%d" % i, [_no(body, server=value)])
        for i, (_, value, body, _, _) in enumerate(cases)
    ]
    run = _go(monkeypatch, tmp_path, caplog, world)
    for i, (case, _, _, value, body) in enumerate(cases):
        _, values, said, _ = _said(run, "S%d" % i, "r07 " + case)
        assert values == {
            "server": value
        }, "r07 %s: the value has %d signs or others" % (case, len(values["server"]))
        assert said == body, "r07 %s: the body has %d signs or others" % (
            case,
            len(said),
        )


def test_rdr_refusal_note_r08_every_body(monkeypatch, tmp_path, caplog):
    fake = (
        'sorry\n%s host=rty-s0.example.test reason=ok pages=1\r\nbody="" names=-'
        % _walker().PREFIX
    )
    cases = (
        ("none", "", ""),
        ("plain", "asked_too_often", "asked_too_often"),
        (
            "a page",
            '<!DOCTYPE html>\n<html><body class="no">\n <h1>Wait</h1>',
            "<!DOCTYPE html> <html><body " 'class="no"> <h1>Wait</h1>',
        ),
        (
            "arabic",
            "\u0627\u0646\u062a\u0638\u0631\n\u0642\u0644\u064a\u0644\u0627",
            "\u0627\u0646\u062a\u0638" "\u0631 \u0642\u0644\u064a\u0644\u0627",
        ),
        ("percent signs", "100% %s %d", "100% %s %d"),
        ("quotes", "\"a\" \\ 'b'", "\"a\" \\ 'b'"),
        ("half a sign", "a\ud800b", "ab"),
        ("a false line", fake, " ".join(fake.split())),
    )
    run = _go(
        monkeypatch,
        tmp_path,
        caplog,
        [
            ("S%d" % i, [_no(body, **({"via": body} if case == "arabic" else {}))])
            for i, (case, body, _) in enumerate(cases)
        ],
    )
    n = len(_notes(run))
    assert n == len(cases), "r08: %d lines, want %d" % (n, len(cases))
    for i, (case, _, want) in enumerate(cases):
        assert _said(run, "S%d" % i, "r08 " + case)[2] == want, (
            "r08 %s: not the body that was said" % case
        )
    broken = sum(1 for m in run.msgs if len(m.splitlines()) != 1)
    assert broken == 0, "r08: %d records hold a line break" % broken
    arabic = _notes(run)[3][1].count(cases[3][2])
    assert arabic == 2, "r08: Arabic words (header, body) are not said as letters"


def test_rdr_refusal_note_r09_no_address(monkeypatch, tmp_path, caplog):
    cases = (
        ("blocked 203.0.113.7 today", "blocked [ip:fec5] today"),
        ("203.0.113.7:443", "[ip:fec5]:443"),
        ("ip=203.0.113.7, 198.51.100.24", "ip=[ip:fec5], [ip:3541]"),
        ("2001:db8::8a2e:370:7334", "[ip:3821]"),
        (
            "2001:DB8::8A2E:370:7334 ip:2001:db8::8a2e:370:7334: no",
            "[ip:3821] ip[ip:3821] no",
        ),
        ("2001:0db8:0000:0000:0000:8a2e:0370:7334.", "[ip:3821]."),
        ("(::ffff:203.0.113.7) ::ffff:cb00:7107", "([ip:fec5]) [ip:fec5]"),
        ("::1", "[ip:eff8]"),
        ("fe80::1%eth0 2001:DB8::/32", "[ip:6d6d]%eth0 [ip:a54d]/32"),
        ("20:01:12:34:56:78:9a:bc 256.0.0.1", "[ip:4e43] [ip:4aa0]"),
        (
            '"own";q=40;w=60;pk=:MjAzLjAuMTEzLjc=:, "b"; pk="own"',
            '"own";q=40;w=60;pk=[ip:25f8], "b"; pk=[ip:c0a7]',
        ),
        ("x" * 297 + " 203.0.113.7 blocked", "x" * 297 + " [i"),
        ("y" * 290 + " 2001:db8::7 z", "y" * 290 + " [ip:f1ad]"),
        ("203.0\u200b.113.7", "[ip:fec5]"),
        ("Wed, 30 Dec 2026 01:20:33 GMT", "Wed, 30 Dec 2026 01:20:33 GMT"),
        ("2026-12-30T01:20:33.123Z 9:05:00", "2026-12-30T01:20:33.123Z 9:05:00"),
        ("HTTP/1.1 edge 1.25.3 4:3 40:1", "HTTP/1.1 edge 1.25.3 4:3 40:1"),
        ("Error::Beg a::b", "Error::Beg a::b"),
    )
    world = [
        ("S%d" % i, [_no(body, via=body[-60:])]) for i, (body, _) in enumerate(cases)
    ]
    world.append(("W1", [_no("", **{"x_203.0.113.7": "own"})]))
    run = _go(monkeypatch, tmp_path, caplog, world)
    for i, (_, want) in enumerate(cases):
        _, values, said, _ = _said(run, "S%d" % i, "r09 %d" % i)
        assert said == want, "r09: text %d of the body is not said as expected" % i
        if len(cases[i][0]) <= 60:
            assert values == {"via": want}, (
                "r09: text %d of the header is not said as expected" % i
            )
    held = sum(
        1
        for m in run.msgs
        if re.search("203[.]0|cb00|mjaz|2001:|20:01:12:34|::1", m.lower())
    )
    assert held == 0, "r09: %d records hold an address" % held


def test_rdr_refusal_note_r10_both_statuses(monkeypatch, tmp_path, caplog):
    world = [
        (label, [_no("said", status, retry_after="30")])
        for label, status in (("S1", 429), ("S2", 503), ("W1", 429), ("W2", 503))
    ]
    run = _go(monkeypatch, tmp_path, caplog, world)
    for label, status, kind in (
        ("S1", "429", "shopify"),
        ("S2", "503", "shopify"),
        ("W1", "429", "woo_store_json"),
        ("W2", "503", "woo_store_json"),
    ):
        words, values, body, names = _said(run, label, "r10")
        assert (words["status"], words["kind"]) == (status, kind), (
            "r10: %s is said with another status or kind" % label
        )
        assert (values, body, names) == (
            {"retry-after": "30"},
            "said",
            ["retry-after"],
        ), (
            "r10: %s is not said" % label
        )


def test_rdr_refusal_note_r11_the_stop_keeps_them_few(monkeypatch, tmp_path, caplog):
    labels = ["S%d" % i for i in range(1, 30)]
    run = _go(
        monkeypatch,
        tmp_path,
        caplog,
        [(label, [_no("said")]) for label in labels],
        stop=APPLY,
    )
    asked = [label for label in labels if run.urls_of(label)]
    assert len(asked) == 8, "r11: %d shops were asked, want 8" % len(asked)
    said = [m.split(" ")[1] for _, m in _notes(run)]
    assert said == [
        "host=" + _rty()._h(label) for label in asked
    ], "r11: %d lines, not one per asked shop" % len(said)
    for k, label in enumerate(asked):
        assert _counts(run, label, "r11") == (
            0,
            k,
        ), "r11: the counts of %s are not 0 and %d" % (label, k)


def test_rdr_refusal_note_r12_the_second_ask(monkeypatch, tmp_path, caplog):
    first, second = _no("the first", retry_after="60"), _no(
        "the second", retry_after="45"
    )
    world = [("S1", [first, second]), ("S2", [first]), ("S3", [])]
    run = _go(monkeypatch, tmp_path, caplog, world, retry=APPLY)
    assert (
        len(_notes(run)) == 1
    ), "r12 apply: %d lines, want the one of the shop refused twice" % len(_notes(run))
    _, values, body, _ = _said(run, "S1", "r12 apply")
    assert (values, body) == (
        {"retry-after": "45"},
        "the second",
    ), "r12 apply: the line is not the second answer's"
    assert _counts(run, "S1", "r12 apply") == (
        1,
        1,
    ), "r12 apply: the first ask is not counted"
    run = _go(monkeypatch, tmp_path, caplog, world, retry=DRY)
    assert (
        len(_notes(run)) == 2
    ), "r12 dry: %d lines, want one for each refused shop" % len(_notes(run))
    for label, want in (("S1", (0, 0)), ("S2", (0, 1))):
        assert _said(run, label, "r12 dry")[2] == "the first", (
            "r12 dry: the line of %s is not the answer's" % label
        )
        assert _counts(run, label, "r12 dry") == want, (
            "r12 dry: the counts of %s" % label
        )


def test_rdr_refusal_note_r13_a_fault_changes_nothing(monkeypatch, tmp_path, caplog):
    world = [
        ("S1", [_no("said", retry_after="60")]),
        ("S2", []),
        ("W1", [_no("said")]),
        ("S3", []),
    ]
    good = _go(monkeypatch, tmp_path, caplog, world, stop=APPLY, main=APPLY)

    faults = [AttributeError("invented words"), ValueError("invented words")]

    def broken(headers):
        raise faults.pop()

    monkeypatch.setattr(_walker(), "_refusal_headers", broken, raising=False)
    run = _go(monkeypatch, tmp_path, caplog, world, stop=APPLY, main=APPLY)
    want = [
        "refusal_skipped host=%s (%s)" % (_rty()._h(label), fault)
        for label, fault in (("S1", "ValueError"), ("W1", "AttributeError"))
    ]
    assert [
        m for _, m in _notes(run)
    ] == want, "r13: not one line for each fault (%d)" % len(_notes(run))
    levels = {run.records[i].levelno for i, _ in _notes(run)}
    assert levels == {logging.WARNING}, "r13: a fault is not at WARNING"
    assert not [
        m for m in run.msgs if "invented words" in m
    ], "r13: a record holds the fault's words"
    same = _rty()._snap(run, records=False) == _rty()._snap(
        good, records=False
    ) and _rest(run) == _rest(good)
    assert same, "r13: the night is not that of a line without a fault"


def test_rdr_refusal_note_r14_the_seconds(monkeypatch, tmp_path, caplog):
    rty = _rty()
    d09 = rty._d09()
    passed = [0.0]

    def world():
        merchants, routes = rty._world(
            [("S1", []), ("S2", [_no()]), ("W1", []), ("S3", [_no()])]
        )
        for prefix, answer in list(routes.items()):

            def slow(url, answer=answer):
                passed[0] += 40.9
                return answer(url)

            routes[prefix] = slow
        return merchants, routes

    clock = partial(d09.Rig, clock=lambda: d09.NOW + timedelta(seconds=passed[0]))
    monkeypatch.setattr(d09, "Rig", clock)
    run = _go(monkeypatch, tmp_path, caplog, world)
    said = [_said(run, label, "r14")[0]["seconds"] for label in ("S2", "S3")]
    # the feeds that were asked until then, S2's and S3's own among them: 2 and 4 of 40.9 seconds each
    assert said == ["81", "163"], "r14: not the whole seconds since the run's start"


def test_rdr_refusal_note_r15_many_names(monkeypatch, tmp_path, caplog):
    many = {"x-own-%02d" % i: "own" for i in range(60)}
    more = dict(many, **{"x-own-%02d" % i: "own" for i in range(60, 73)})
    odd = {
        "X-" + "Long" * 20: "own",
        "x own\nword": "own",
        "x-\u0627,b": "own",
        "": "own",
        "X_Cache.Status": "own",
    }
    run = _go(
        monkeypatch,
        tmp_path,
        caplog,
        [
            ("S1", [(429, many, "")]),
            ("S2", [(429, more, "")]),
            ("S3", [(429, odd, "")]),
        ],
    )
    assert _said(run, "S1", "r15")[3] == sorted(
        many
    ), "r15: sixty names are not all said"
    assert _said(run, "S2", "r15")[3] == sorted(many) + [
        "+13"
    ], "r15: not sixty names and how many more"
    want = ["", "x-??b", "x-" + "long" * 9 + "lo", "x?own?word", "x_cache.status"]
    assert (
        _said(run, "S3", "r15")[3] == want
    ), "r15: long and odd names are not said as expected"
    longest = {name: '"' * 200 for name in LISTED}
    longest.update({"y-%02d-" % i + "z" * 60: "own" for i in range(200)})
    run = _go(monkeypatch, tmp_path, caplog, [("S1", [(429, longest, '"' * 5000)])])
    size = max(len(m) for m in run.msgs)
    assert len(_notes(run)) == 1 and size < 8000, (
        "r15: the longest line has %d signs" % size
    )


def test_rdr_refusal_note_r16_behind_a_redirect(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, _rty()._redirect_world)
    assert len(run.rig.urls()) == 2, "r16: premise: the address did not lead on"
    words, values, _, _ = _said(run, "S1", "r16")
    said = (words["status"], words["at"], words["page"])
    assert said == ("429", "feed", "1"), "r16: not the refused page 1"
    assert values == {"retry-after": "60"}, "r16: not the second address's own values"
    assert _counts(run, "S1", "r16") == (0, 0), "r16: a hop is counted as a request"


# ------------------------------------------------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ------------------------------------------------------------------------------------------------------------------


def test_rdr_refusal_note_c01_no_line(monkeypatch, tmp_path, caplog):
    rty = _rty()
    ends = [
        (403, {}, "no"),
        (403, {"cf-mitigated": "challenge"}, ""),
        (404, {}, ""),
        (430, {}, ""),
        (500, {}, ""),
        (502, {"Retry-After": "60"}, ""),
        (200, {}, "{"),
        rty._fail,
        (302, {"Location": "https://elsewhere.example.test/feed"}, ""),
    ]
    world = [("S%d" % i, [end]) for i, end in enumerate(ends)] + [
        ("W1", [ends[0]]),
        ("S90", []),
        ("W2", []),
    ]
    for extra in (
        {},
        {"stop": APPLY, "retry": DRY},
        {"stop": APPLY, "retry": APPLY, "main": APPLY},
    ):
        run = _go(monkeypatch, tmp_path, caplog, world, **extra)
        reasons = {run.reason("S%d" % i, "c01") for i in range(len(ends))}
        assert (
            "throttled" not in reasons and "ok" not in reasons
        ), "c01: a shop did not end as the row wants"
        assert _notes(run) == [], "c01: %d lines without a refusal" % len(_notes(run))

    bad = [
        (403, {}, "no"),
        (404, {}, ""),
        (500, {}, ""),
        rty._fail,
        (200, {}, "{"),
        rty._hra()._meta("EUR", "FR"),
    ]
    metas = rty._strict_world([("S%d" % i, [end], []) for i, end in enumerate(bad)])
    run = _go(monkeypatch, tmp_path, caplog, metas, strict=DRY)
    asked = run.rig.urls() == [
        rty._origin("S%d" % i) + "/meta.json" for i in range(len(bad))
    ]
    assert asked, "c01: not every shop ended at its meta page"
    assert _notes(run) == [], "c01: %d lines for meta pages that refused nothing" % len(
        _notes(run)
    )

    def probes():
        merchants, routes = rty._two_pages([], [])()
        return merchants, dict(routes, **{rty._probe("S1"): rty._always(_no("said"))})

    run = _go(monkeypatch, tmp_path, caplog, probes)
    assert (
        run.reason("S1", "c01") == "ok" and _notes(run) == []
    ), "c01: a refused probe is no refusal of the shop"


def test_rdr_refusal_note_c02_the_rest_of_the_night(monkeypatch, tmp_path, caplog):
    rty = _rty()
    fw = _walker()
    spec = [
        ("S1", []),
        ("S2", [_no("said", retry_after="60")]),
        ("W1", [_no("said", 503)]),
        ("W2", []),
    ]
    spec += [("S%d" % i, [_no("said", retry_after="30")] * 2) for i in range(3, 12)] + [
        ("S12", []),
        ("W3", []),
    ]
    strict = [(label, answers, []) for label, answers in spec if label.startswith("S")]
    strict[4:4] = [("S20", [], [_no("said")])]
    nights = [
        (spec, {}),
        (spec, {"stop": DRY, "retry": DRY}),
        (spec, {"stop": APPLY, "retry": APPLY, "main": APPLY}),
        (
            rty._strict_world(strict),
            {"stop": APPLY, "retry": DRY, "strict": DRY, "main": APPLY},
        ),
        (rty._two_pages([], [_no("said")], ("S1", "S2")), {"main": APPLY}),
    ]
    kept = [
        _go(monkeypatch, tmp_path, caplog, world, **extra) for world, extra in nights
    ]
    monkeypatch.setattr(fw, "_note_refusal", lambda *args: None, raising=False)
    for k, (world, extra) in enumerate(nights):
        without = _go(monkeypatch, tmp_path, caplog, world, **extra)
        assert _notes(without) == [], "c02 night %d: a line without the note" % k
        same = rty._snap(kept[k], records=False) == rty._snap(without, records=False)
        assert same, (
            "c02 night %d: the note changed a request, a wait, a write or the report"
            % k
        )
        assert _rest(kept[k]) == _rest(without), (
            "c02 night %d: the note changed another record" % k
        )


def test_rdr_refusal_note_c03_no_run_around(monkeypatch, tmp_path, caplog):
    rty = _rty()
    d09 = rty._d09()
    common, fw = d09._mods()
    rty._hra()._clean_env(monkeypatch)
    merchants, routes = rty._world([("S1", [])])
    d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)

    class Refuser:
        requests = 0

        async def get(self, url, *args, **kw):
            self.requests += 1
            return common.FetchResult(429, {}, "said", url, None, None)

    row, entry = fw.select_hosts(merchants)[0]
    walk = fw.HostWalk(row, entry)
    caplog.set_level(logging.INFO)
    asyncio.run(fw.walk_host(walk, Refuser(), d09.NOW))
    assert walk.reason == "throttled", "c03: the walk did not end as before"
    assert not [
        r for r in caplog.records if " refusal" in r.getMessage()
    ], "c03: a line without a run"


def test_rdr_refusal_note_c04_hygiene():
    calls = 0
    for fmt_node, call in _rty()._hra()._logger_calls():
        assert isinstance(fmt_node, ast.Constant) and isinstance(
            fmt_node.value, str
        ), "c04: no constant format"
        fmt = fmt_node.value
        if " refusal" not in fmt:
            continue
        calls += 1
        assert "%" not in fmt.replace("%s", "").replace(
            "%d", ""
        ), "c04: a format holds another directive"
        assert (
            "throttle" not in fmt and " retry" not in fmt
        ), "c04: a format holds an older unit's word"
        assert not call.keywords, "c04: a call has a keyword"
        for node in ast.walk(call):
            assert not isinstance(
                node, (ast.JoinedStr, ast.Await)
            ), "c04: a built text or a wait in a call"
            if isinstance(node, ast.Attribute):
                assert node.attr not in (
                    "headers",
                    "body",
                    "url",
                ), "c04: a call reads an answer's text itself"
    listed = getattr(_walker(), "REFUSAL_HEADERS", LISTED)
    assert listed == LISTED and calls in (0, 2), (
        "c04: another list of headers, or %d calls" % calls
    )
    words = (
        "cookie",
        "auth",
        "token",
        "key",
        "secret",
        "session",
        "forwarded",
        "client",
        "-ip",
    )
    assert not [
        name for name in LISTED if any(word in name for word in words)
    ], "c04: a listed header may be private"
