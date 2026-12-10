"""PROMO-WHY (side B, lane-B1): the robots job names why a candidate's page gate failed.

The rows of the unit's spec, section 5. RED rows R1-R4 fail at base on an AssertionError
only (the house rule of tests/test_s81_s15_registry_robots.py: a missing name is read
through getattr and asserted, never raised); CONTROL rows C1-C5 are green at base and after
the build and pin what must not move. Each row names the mutant of
app/services/robots_registry.py that it kills.

Hermetic: every fetch, sleep, address check and clock is the S81-15 seam (FakeClient, Net,
_cron, reused as the shop-row tests reuse other test modules); the price extractor and the
platform probe are patched. Every host is an invented ``.test`` host and every page an
invented page. A failure message names a case, a host, a field, a word or a count, never a
page.
"""
from __future__ import annotations

import copy
import logging
import math
import re
import types
from datetime import timedelta

import pytest as _runner

from app.services import platform_router as pr
from app.services import price_service as ps
from app.services import robots_registry as rr
from tests import test_s81_s15_registry_robots as s15

NOW = s15.NOW
LOG_NAME = "app.services.robots_registry"
PARK_DAYS = 2
WORDS = ("no_sample", "sample_refused", "status", "walled", "empty_shell", "no_price", "no_currency")

CAND = "cand.test"
ROBOTS = "https://cand.test/robots.txt"
PDP = "https://cand.test/products/rose-oud"
SEARCH = "https://cand.test/search?q=rose"
OFF_ORIGIN = "https://other.test/products/rose-oud"

#: An invented client-rendered shell: a title and an empty app div, far under 30000
#: characters, no wall phrase (the empty_shell case asserts it as a precondition).
SHELL_PAGE = ("<!DOCTYPE html><html><head><title>Testhouse</title></head>"
              "<body><div id=\"app\"></div></body></html>")
NOPRICE_PDP = s15.BIG_PDP.replace("GOODPDP", "GOODPDP NOPRICE")
NOCURRENCY_PDP = s15.BIG_PDP.replace("GOODPDP", "GOODPDP NOCURRENCY")
#: Text of BIG_PDP's title that no robots-job log line may carry (R3).
TITLE_TEXT = "Rose Oud"

#: case -> (sample, page response or None, word, page_status); _ABSENT: no page_status key.
_ABSENT = "absent"
CASES = ("no_sample", "sample_refused", "status_404", "status_none", "walled", "empty_shell",
         "no_price", "no_currency")
CASE_TABLE = {
    "no_sample": ("", None, "no_sample", _ABSENT),
    "sample_refused": (SEARCH, None, "sample_refused", _ABSENT),
    "status_404": (PDP, (404, s15.HTML_HDR, ""), "status", 404),
    "status_none": (PDP, (301, {"Location": OFF_ORIGIN}, ""), "status", None),
    "walled": (PDP, (200, s15.HTML_HDR, s15.CF_PAGE), "walled", _ABSENT),
    "empty_shell": (PDP, (200, s15.HTML_HDR, SHELL_PAGE), "empty_shell", _ABSENT),
    "no_price": (PDP, (200, s15.HTML_HDR, NOPRICE_PDP), "no_price", _ABSENT),
    "no_currency": (PDP, (200, s15.HTML_HDR, NOCURRENCY_PDP), "no_currency", _ABSENT),
    "pass": (PDP, (200, s15.HTML_HDR, s15.BIG_PDP), None, _ABSENT),
}

#: R4: (price shape, the word robots_registry._price_reason must name; None = it passes).
PRICE_SHAPES = (
    (None, "no_price"),
    ("12.5 BHD", "no_price"),
    ({}, "no_price"),
    ({"amount": None, "currency": "BHD"}, "no_price"),
    ({"amount": 0, "currency": "BHD"}, "no_price"),
    ({"amount": -3.0, "currency": "BHD"}, "no_price"),
    ({"amount": math.nan, "currency": "BHD"}, "no_price"),
    ({"amount": math.inf, "currency": "BHD"}, "no_price"),
    ({"amount": True, "currency": "BHD"}, "no_price"),
    ({"amount": "12.5", "currency": "BHD"}, "no_price"),
    ({"amount": 0, "currency": None}, "no_price"),
    ({"amount": 12.5}, "no_currency"),
    ({"amount": 12.5, "currency": None}, "no_currency"),
    ({"amount": 12.5, "currency": ""}, "no_currency"),
    ({"amount": 12.5, "currency": "  "}, "no_currency"),
    ({"amount": 12.5, "currency": 48}, "no_currency"),
    ({"amount": 12, "currency": "BHD"}, None),
    ({"amount": 12.5, "currency": "BHD"}, None),
)


# ---------------------------------------------------------------------------
# fixtures and helpers
# ---------------------------------------------------------------------------

@_runner.fixture(autouse=True)
def _pw_clean(monkeypatch):
    """Every flag and knob the S81-15 rows clear is cleared here too; the park is 2 days."""
    for name in s15._FLAGS + s15._KNOBS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ROBOTS_CHALLENGE_PARK_DAYS", str(PARK_DAYS))


@_runner.fixture
def pw_gates(monkeypatch):
    """The extractor and the platform probe, patched (as the S81-15 pdp_gates fixture): None
    for a page holding NOPRICE, a price without a currency for NOCURRENCY, a priced BHD answer
    for GOODPDP, else None; the platform probe answers rec.platform and counts its calls."""
    rec = types.SimpleNamespace(extract=0, platform_calls=0, platform="shopify")

    def _extract(html, *a, **k):
        rec.extract += 1
        text = html if isinstance(html, str) else ""
        if "NOPRICE" in text:
            return None
        if "NOCURRENCY" in text:
            return {"amount": 12.5, "currency": None}
        if "GOODPDP" in text:
            return {"amount": 12.5, "currency": "BHD"}
        return None

    def _verdict(html, url="", robots_txt="", *a, **k):
        rec.platform_calls += 1
        return types.SimpleNamespace(commerce_platform=rec.platform)

    monkeypatch.setattr(ps, "extract_price_from_html", _extract)
    monkeypatch.setattr(pr, "detect_platform_verdict", _verdict)
    return rec


def _promotion(client, host):
    return ((client.row(host) or {}).get("health") or {}).get("promotion")


def _run_case(case, tos=None, health=None):
    """One cron run over the candidate cand.test for a case of CASE_TABLE (the page text
    stays inside this helper)."""
    sample, response = CASE_TABLE[case][0], CASE_TABLE[case][1]
    row = s15._cron_row(CAND, status="candidate", sample=sample,
                        tos={"verdict": "allowed"} if tos is None else tos, health=health)
    responses = {ROBOTS: s15.ALLOW}
    if response is not None:
        responses[sample] = response
    client = s15.FakeClient([row])
    net = s15.Net(responses)
    s15._cron(client, net)
    return client, net


def _rr_messages(caplog):
    return [r.getMessage() for r in caplog.records if r.name == LOG_NAME]


def _host_records(caplog, host):
    head = "[ROBOTS_CRON] host=%s " % host
    return [r for r in caplog.records if r.name == LOG_NAME and r.getMessage().startswith(head)]


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------

def test_pw_r1_reason_words():
    """R1: the seven words, in the gate's own order, lowercase ASCII with underscores, and
    the name in __all__. Kills M1 (a word renamed, dropped or reordered)."""
    words = getattr(rr, "PDP_GATE_REASONS", None)
    assert words == WORDS, "robots_registry.PDP_GATE_REASONS is %r" % (words,)
    assert all(isinstance(w, str) and re.fullmatch(r"[a-z]+(?:_[a-z]+)*", w) for w in words)
    assert "PDP_GATE_REASONS" in getattr(rr, "__all__", ()), "PDP_GATE_REASONS is not in __all__"


@_runner.mark.parametrize("case", CASES)
def test_pw_r2_failed_page_gate_records_its_word(case, pw_gates):
    """R2: a failed page gate's record is exactly {failing_gate pdp, checked_at, reason}, plus
    page_status beside status (404; None when the fetch got no status). Kills M2 (the two
    halves of RR:864 swap words), M3 (walled and empty_shell swap), M4 (page_status always
    None), M5 (the word under another key), M6 (no_price for a missing currency)."""
    if case == "empty_shell":
        got = ps.classify_capture(SHELL_PAGE, None, 200)
        assert got == ps.CAPTURE_EMPTY_SHELL, "precondition: SHELL_PAGE classifies as %r" % (got,)
    client, _net = _run_case(case)
    word, page_status = CASE_TABLE[case][2], CASE_TABLE[case][3]
    want = {"failing_gate": "pdp", "checked_at": s15._iso(NOW), "reason": word}
    if page_status != _ABSENT:
        want["page_status"] = page_status
    promo = _promotion(client, CAND)
    assert promo == want, "%s: health.promotion is %r" % (case, promo)


def test_pw_r3_host_line_names_the_word_and_nothing_else(pw_gates, caplog):
    """R3: one run, two candidates (a 404 page; a page priced without a currency): each host
    has exactly ONE line, naming the word its record stores, and no robots-job line holds an
    address, the price, a page marker or the page title. Kills M7 (the line adds the sample
    address or the price), M8 (the word on a second INFO line), M9 (the word read from the
    stored row instead of this run's gates)."""
    rows = [s15._cron_row(h, status="candidate", sample="https://%s/products/rose-oud" % h,
                          tos={"verdict": "allowed"}) for h in ("cand-a.test", "cand-b.test")]
    net = s15.Net({
        "https://cand-a.test/robots.txt": s15.ALLOW,
        "https://cand-a.test/products/rose-oud": (404, s15.HTML_HDR, ""),
        "https://cand-b.test/robots.txt": s15.ALLOW,
        "https://cand-b.test/products/rose-oud": (200, s15.HTML_HDR, NOCURRENCY_PDP),
    })
    client = s15.FakeClient(rows)
    caplog.set_level(logging.DEBUG)
    s15._cron(client, net)
    want = (
        ("cand-a.test", "[ROBOTS_CRON] host=cand-a.test state=allow pdp=status page_status=404", "status"),
        ("cand-b.test", "[ROBOTS_CRON] host=cand-b.test state=allow pdp=no_currency", "no_currency"),
    )
    for host, line, word in want:
        got = [r.getMessage() for r in _host_records(caplog, host)]
        assert got == [line], "%s: %d host lines, first %r" % (host, len(got), got[:1])
        stored = (_promotion(client, host) or {}).get("reason")
        assert stored == word, "%s: the line names %r, the record stores %r" % (host, word, stored)
    assert TITLE_TEXT in s15.BIG_PDP, "precondition: the title text is in the page"
    needles = ("://", "12.5", "NOCURRENCY", "GOODPDP", TITLE_TEXT)
    for message in _rr_messages(caplog):
        for i, needle in enumerate(needles):
            assert needle not in message, "a robots-job log line holds needle #%d" % i


def test_pw_r4_price_reason_names_why_price_ok_refused():
    """R4: _price_reason(p) is None exactly when _price_ok(p) passes; no_price for an
    unusable amount (amount 0 without a currency included), no_currency for a usable amount
    without a currency string. Kills M10 (amount 0 named no_currency), M11 (currency None
    named no_price)."""
    reason = getattr(rr, "_price_reason", None)
    assert callable(reason), "robots_registry._price_reason is missing (PROMO-WHY 3.3)"
    for i, (shape, want) in enumerate(PRICE_SHAPES):
        got = reason(shape)
        assert (got is None) == rr._price_ok(shape), "shape #%d: _price_reason and _price_ok disagree" % i
        assert got == want, "shape #%d: %r, want %r" % (i, got, want)


# ---------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------

@_runner.mark.parametrize("case", CASES + ("pass",))
def test_pw_c1_gates_fetches_and_transitions_unchanged(case, pw_gates):
    """C1: the row stays a candidate (blocked_reason None, failing_gate pdp; pass: live, no
    promotion); the robots file alone is fetched with no sample or a refused one, else the
    robots file then the sample (other.test never); the platform probe never runs after a
    failed page gate; walled parks the host for 2 days; one conditional update per run.
    Kills M12 (a build that fetches again to find the word), M13 (the platform probe after a
    failed page gate), M14 (walled stops parking)."""
    client, net = _run_case(case)
    r = client.row(CAND) or {}
    health = r.get("health") or {}
    if case == "pass":
        assert r.get("status") == "live" and "promotion" not in health, "pass: the row did not promote"
    else:
        assert r.get("status") == "candidate" and r.get("blocked_reason") is None, "%s: the status moved" % case
        assert (health.get("promotion") or {}).get("failing_gate") == "pdp", "%s: failing_gate" % case
        assert pw_gates.platform_calls == 0, "%s: the platform probe ran %d times" % (case, pw_gates.platform_calls)
    sample = CASE_TABLE[case][0]
    want = [ROBOTS] if case in ("no_sample", "sample_refused") else [ROBOTS, sample]
    assert net.fetched == want, "%s: %d URLs fetched" % (case, len(net.fetched))
    assert not [u for u in net.fetched if "other.test" in u], "%s: another origin was fetched" % case
    if case == "walled":
        parked = (r.get("challenge") or {}).get("parked_until")
        assert parked == s15._iso(NOW + timedelta(days=PARK_DAYS)), "walled: parked_until is %r" % (parked,)
    assert len(client.updates) == 1, "%s: %d updates" % (case, len(client.updates))


def test_pw_c2_other_failing_gates_carry_no_word(pw_gates):
    """C2: no ToS verdict, robots disallowing the sample path and an unknown platform each
    leave health.promotion with exactly failing_gate and checked_at. Kills M15 (a word
    written for every failing gate)."""
    pw_gates.platform = "unknown"
    allowed = {"verdict": "allowed"}
    rows = [
        s15._cron_row("cand-t.test", status="candidate", sample="https://cand-t.test/products/rose-oud", tos={}),
        s15._cron_row("cand-r.test", status="candidate", sample="https://cand-r.test/products/rose-oud",
                      tos=allowed),
        s15._cron_row("cand-p.test", status="candidate", sample="https://cand-p.test/products/rose-oud",
                      tos=allowed),
    ]
    net = s15.Net({
        "https://cand-t.test/robots.txt": s15.ALLOW,
        "https://cand-r.test/robots.txt": (200, s15.TXT_HDR, "User-agent: *\nDisallow: /products/\n"),
        "https://cand-p.test/robots.txt": s15.ALLOW,
        "https://cand-p.test/products/rose-oud": (200, s15.HTML_HDR, s15.BIG_PDP),
    })
    client = s15.FakeClient(rows)
    s15._cron(client, net)
    for host, gate in (("cand-t.test", "tos"), ("cand-r.test", "robots"), ("cand-p.test", "platform")):
        promo = _promotion(client, host) or {}
        assert promo.get("failing_gate") == gate, "%s: failing_gate %r" % (host, promo.get("failing_gate"))
        assert sorted(promo) == ["checked_at", "failing_gate"], "%s: keys %r" % (host, sorted(promo))


def test_pw_c3_host_line_unchanged_without_a_page_failure(pw_gates, caplog):
    """C3: a live row, a candidate that promotes and a candidate with no ToS verdict each log
    exactly the line of base, [ROBOTS_CRON] host=<host> state=allow, with two args. Kills M16
    (a suffix on every line, or a three-argument form for every host)."""
    rows = [
        s15._cron_row("live.test"),
        s15._cron_row("cand-ok.test", status="candidate", sample="https://cand-ok.test/products/rose-oud",
                      tos={"verdict": "allowed"}),
        s15._cron_row("cand-t.test", status="candidate", sample="https://cand-t.test/products/rose-oud", tos={}),
    ]
    net = s15.Net({
        "https://live.test/robots.txt": s15.ALLOW,
        "https://cand-ok.test/robots.txt": s15.ALLOW,
        "https://cand-ok.test/products/rose-oud": (200, s15.HTML_HDR, s15.BIG_PDP),
        "https://cand-t.test/robots.txt": s15.ALLOW,
    })
    client = s15.FakeClient(rows)
    caplog.set_level(logging.DEBUG)
    s15._cron(client, net)
    assert (client.row("cand-ok.test") or {}).get("status") == "live", "precondition: cand-ok.test promotes"
    for host in ("live.test", "cand-ok.test", "cand-t.test"):
        recs = _host_records(caplog, host)
        assert len(recs) == 1, "%s: %d host lines" % (host, len(recs))
        line = recs[0].getMessage()
        assert line == "[ROBOTS_CRON] host=%s state=allow" % host, "%s: %r" % (host, line)
        args = recs[0].args
        assert isinstance(args, tuple) and len(args) == 2, "%s: the line has %r args" % (host, len(args or ()))


def test_pw_c4_a_stored_word_never_survives(pw_gates):
    """C4: a stored promotion with a word never survives a later run: no ToS verdict gives
    exactly {failing_gate tos, checked_at}; passing every gate removes the record. Kills M17
    (health["promotion"] updated in place instead of a new dict)."""
    old = {"promotion": {"failing_gate": "pdp", "checked_at": s15._iso(NOW - timedelta(days=1)),
                         "reason": "no_price"}}
    client, _net = _run_case("pass", tos={}, health=copy.deepcopy(old))
    promo = _promotion(client, CAND)
    assert promo == {"failing_gate": "tos", "checked_at": s15._iso(NOW)}, "no ToS verdict: %r" % (promo,)
    client, _net = _run_case("pass", health=copy.deepcopy(old))
    r = client.row(CAND) or {}
    health = r.get("health") or {}
    assert r.get("status") == "live" and "promotion" not in health, "all gates pass: %r" % (
        health.get("promotion"),)


def test_pw_c5_hand_built_gates_stay_two_keys():
    """C5: hand-built gates without a word (the shop-row tests' kind) keep the record at
    exactly failing_gate pdp and checked_at. Kills M18 (reason None written when the gates
    hold no word)."""
    row = s15._cron_row(CAND, status="candidate", sample=PDP, tos={"verdict": "allowed"})
    verdict = rr.decide_robots(*s15.ALLOW, [PDP])
    upd = rr.next_row_update(row, verdict, NOW, {"tos": True, "pdp": False, "platform": None}) or {}
    promo = (upd.get("health") or {}).get("promotion")
    assert promo == {"failing_gate": "pdp", "checked_at": s15._iso(NOW)}, "hand-built gates: %r" % (promo,)
