"""RDR-THROTTLE: the nightly reader logs a throttle's status and Retry-After, and stops asking Shopify hosts after
three refusals in a row; after the trip every fifth Shopify host is still asked (a sample), and a sample that answers
lifts the stop (new switch ENABLE_FEED_WALKER_THROTTLE_STOP, off by default, a dry mode that only logs).

Rows of spec RDR-THROTTLE section 9 as the relay's gate reply ruled them (point 5: a sampled stop that a clean
sample lifts) and as the orchestrator read that ruling: the spec's 8 RED and 7 CONTROL rows kept, 11 RED rows
added, and the orchestrator's gate on the rows applied (R02, R04, R06, R09 and R11 widened; R16 and R17 new),
then its first fix round (R18 and R19 new, one Retry-After case in R02).
Each RED row names the walker mutant that turns it red again after the build.

  R01  T3, switch dry: one throttle line per refused host, right after its host line (M1).
  R02  the Retry-After words, one throttled host per case, a Woo feed host too; no record holds header text (M2,
       M25).
  R03  strict on, a refused /meta.json: one throttle line at=meta, one request (M3).
  R04  T3, switch apply, main apply: the throttle lines, S4 and S5 skipped (throttle_stop), one tripped line, no
       write, no would_ line (M4, M17, M23).
  R05  in a row across readers: Woo hosts neither count nor break (M5).
  R06  a Shopify host that asks nothing neither counts nor breaks; a 503 counts in the row (M6, M19).
  R07  T3, switch dry: every request as with the switch unset; would_skip and tripped lines (M7).
  R08  the start line for dry and apply; none with the switch unset (M8, M8b).
  R09  after a trip the samples are the numbered hosts 5 and 10, no other numbered host is asked; no would_ line
       (M10, M23).
  R10  a refused sample changes nothing: no lift, the stop stays, the totals (M11).
  R11  an answered sample lifts the stop: the next Shopify hosts are asked; main apply: the sample's writes and
       the waits as at base (M12, M22).
  R12  three refusals after a lift trip the stop again; the numbering starts again at 1 (M13, M13b).
  R13  the dry mode's four words (would_skip, would_sample, tripped, lifted), every host walked (M14, M7).
  R14  dry: a would_skip host's own answer neither lifts nor counts; dry's decisions equal apply's (M15).
  R15  apply over 29 refused Shopify hosts: the request list as a literal (the first three, then the samples) (M16).
  R16  a sample refused after its first page lifts the stop too (M18).
  R17  other readers' hosts and a gated Shopify host after a trip are never numbered; the sample is the fifth host
       about to ask, in apply and in dry (M20, M21).
  R18  a Shopify host the per-URL gate refuses (a stored robots record past its time) after a trip is
       never numbered: its own reason, no request, no decision line; the sample one host later, apply and dry
       (M24).
  R19  a fault inside the stop's hook logs one WARNING of fixed words and the host only (never the fault's
       type or text), and the host is walked as before (M24, M26).
  C01  the switch at every OFF spelling and "dry" = the variable deleted; no new line.
  C02  a clean night with the switch at apply: the requests, waits, report and totals of the unset run.
  C03  the count breaks (an answer; a refusal after one answered page): nothing skipped.
  C04  apply never makes a request the unset run does not make, nor with other headers.
  C05  log hygiene of every walker logger call whose format holds "throttle" (AST).
  C06  one throttled host with the switch at apply: the next Shopify host is walked.
  C07  the switch unset in two worlds where the stop would trip: the request list as a literal (M9).

Rules of this file. The module imports the standard library and the app only; the walker and the precedent test
modules (D09, HR-a) are imported inside the rows. Every ENABLE_* variable and every knob is removed first (HR-a's
belt), and every row sets the switches it needs itself. No new walker name is read before a behaviour assertion:
the rows read the log records, the report and the rig. Hermetic: the D09 rig (fake fetch, validator, sleep, clock
and in-memory client); no socket. Every host, handle and answer below is INVENTED (hosts under the reserved name
example.test). A failure message names a row, a label (S1, W1, N01) or a count, never a host or a page; every
assertion compares labels, words, integers or a prepared bool, so no host reaches an assertion's explanation.
"""
import ast
import importlib
import itertools
import logging
import re
from datetime import timedelta
from pathlib import Path

import app.main  # noqa: F401  (FIRST, as D09's autouse _env does: the dotenv-override hazard)

#: the new switch, by its literal name (spec 9, RED RULE)
SWITCH = "ENABLE_FEED_WALKER_THROTTLE_STOP"
STRICT_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
#: a word of the house truthy set: the dry mode (of the main switch and of the new one)
DRY = "true"
APPLY = "apply"
WOO = "woo_store_json"
#: the census markers of spec 8.1 that no new format may hold
MARKERS = ("clean host=", " reader_list ", "reader_only", "salla_list", "zid_list", "wb2_", "size_collision",
           "from_attr")

#: report file names, one per run
_NAMES = itertools.count(1)


def _h(label):
    """The invented host of a label."""
    return "thr-%s.example.test" % label.lower()


def _handle(label):
    """The invented product handle of a label's one product."""
    return "rdt-" + label.lower()


def _page1(label):
    return "https://%s/products.json?limit=250&page=1" % _h(label)


def _probe(label):
    return "https://%s/products/%s.json" % (_h(label), _handle(label))


# ------------------------------------------------------------------------------------------------------------------
# the invented worlds: (label, rank, kind); every host is tier bahrain, so the walk order is the rank order
# ------------------------------------------------------------------------------------------------------------------

def _labels(first, last, letter="S"):
    return ["%s%d" % (letter, i) for i in range(first, last + 1)]


def _spec(answers):
    """A world spec from (label, kind) pairs, ranked 1, 2, 3, ... in that order."""
    return [(label, rank, kind) for rank, (label, kind) in enumerate(answers, 1)]


T3 = _spec([("S1", "429"), ("S2", "429"), ("S3", "429"), ("S4", "page"), ("S5", "page")])
R05_WORLD = _spec([("S1", "429"), ("W1", "woo"), ("S2", "429"), ("S3", "429"), ("S4", "page"), ("W2", "woo")])
#: S2 asks nothing (no ToS verdict); S3 is refused with a 503 (the relay's point 3: both statuses count)
R06_WORLD = _spec([("S1", "429"), ("S2", "tos"), ("S3", (503, {"Retry-After": "120"}, "")), ("S4", "429"),
                   ("S5", "page")])
#: fifteen refused Shopify hosts: the trip at S3, then S4..S15 numbered 1..12
R09_WORLD = _spec([(label, "429") for label in _labels(1, 15)])
#: the trip at S3, S4..S7 numbered 1..4, S8 the sample (number 5) answers, S9 and S10 answer
R11_WORLD = _spec([(label, "429") for label in _labels(1, 7)] + [("S8", "page"), ("S9", "page"), ("S10", "page")])
#: R11 up to the answered sample S8, then S9..S11 refused (a new trip at S11), S12..S15 numbered 1..4, S16 number 5
R12_WORLD = _spec([(label, "429") for label in _labels(1, 7)] + [("S8", "page")]
                  + [(label, "429") for label in _labels(9, 16)])
#: the trip at S3; S4 (number 1) answers; S5..S7 numbered 2..4; S8 the sample, refused; S9 number 6
R14_WORLD = _spec([("S1", "429"), ("S2", "429"), ("S3", "429"), ("S4", "page")]
                  + [(label, "429") for label in _labels(5, 9)])
#: the trip at S3, S4..S7 numbered 1..4, S8 the sample (number 5) answers a full page 1 and is refused at page 2;
#: S9 answers
R16_WORLD = _spec([(label, "429") for label in _labels(1, 7)] + [("S8", "full429"), ("S9", "page")])
#: the trip at S3; W1 and W2 are of another reader, S5 asks nothing (no ToS verdict): none of them is numbered, so
#: S4, S6, S7, S8 are numbers 1..4 and S9 (number 5) is the sample
R17_WORLD = _spec([("S1", "429"), ("S2", "429"), ("S3", "429"), ("W1", "woo"), ("S4", "429"), ("S5", "tos"),
                   ("S6", "429"), ("S7", "429"), ("S8", "429"), ("W2", "woo"), ("S9", "429")])
#: the trip at S3; S5 is a Shopify host whose stored robots record is past its time, so the per-URL gate
#: refuses its first request (no request made): it is not numbered, so S4, S6, S7, S8 are numbers 1..4 and S9
#: (number 5) is the sample
R18_WORLD = _spec([("S1", "429"), ("S2", "429"), ("S3", "429"), ("S4", "429"), ("S5", "stale"), ("S6", "429"),
                   ("S7", "429"), ("S8", "429"), ("S9", "429")])
#: two answering Shopify hosts; R19 makes the gate's first look at the page 1 of S2 raise
R19_WORLD = _spec([("S1", "page"), ("S2", "page")])
#: twenty-nine Shopify hosts, every one refused at its first feed request (strict unset: one request each)
R15_WORLD = _spec([("N%02d" % i, "429p") for i in range(1, 30)])
#: R15 with the switch at apply: the first three hosts, then the numbered hosts 5, 10, 15, 20 and 25 (hosts 8, 13,
#: 18, 23, 28), each its page 1 once
R15_URLS = [
    "https://thr-n01.example.test/products.json?limit=250&page=1",
    "https://thr-n02.example.test/products.json?limit=250&page=1",
    "https://thr-n03.example.test/products.json?limit=250&page=1",
    "https://thr-n08.example.test/products.json?limit=250&page=1",
    "https://thr-n13.example.test/products.json?limit=250&page=1",
    "https://thr-n18.example.test/products.json?limit=250&page=1",
    "https://thr-n23.example.test/products.json?limit=250&page=1",
    "https://thr-n28.example.test/products.json?limit=250&page=1",
]
#: C07: T3 and R05's world with the switch unset, as the code at base asks them (page 1 of each Shopify host, one
#: handle probe after page 1 of an answering Shopify host, page 1 of each Woo host)
C07_T3_URLS = [
    "https://thr-s1.example.test/products.json?limit=250&page=1",
    "https://thr-s2.example.test/products.json?limit=250&page=1",
    "https://thr-s3.example.test/products.json?limit=250&page=1",
    "https://thr-s4.example.test/products.json?limit=250&page=1",
    "https://thr-s4.example.test/products/rdt-s4.json",
    "https://thr-s5.example.test/products.json?limit=250&page=1",
    "https://thr-s5.example.test/products/rdt-s5.json",
]
C07_R05_URLS = [
    "https://thr-s1.example.test/products.json?limit=250&page=1",
    "https://thr-w1.example.test/wp-json/wc/store/products?per_page=100&page=1",
    "https://thr-s2.example.test/products.json?limit=250&page=1",
    "https://thr-s3.example.test/products.json?limit=250&page=1",
    "https://thr-s4.example.test/products.json?limit=250&page=1",
    "https://thr-s4.example.test/products/rdt-s4.json",
    "https://thr-w2.example.test/wp-json/wc/store/products?per_page=100&page=1",
]
C02_WORLD = _spec([(label, "page") for label in _labels(1, 5)] + [("W1", "woo")])
C03_WORLD_A = _spec([("S1", "429"), ("S2", "429"), ("S3", "page"), ("S4", "429"), ("S5", "429"), ("S6", "page")])
C03_WORLD_B = _spec([("S1", "429"), ("S2", "429"), ("S3", "full429"), ("S4", "429"), ("S5", "page")])
C06_WORLD = _spec([("S1", "429p"), ("S2", "page")])

#: R02: (case, status, headers, the logged word); the header key in several cases
R02_CASES = (
    ("absent", 429, {}, "none"),
    ("spaced", 429, {"Retry-After": " 30 "}, "30"),
    ("zero", 429, {"retry-after": "0"}, "0"),
    ("one day", 429, {"RETRY-AFTER": "86400"}, "86400"),
    ("one day and one second", 429, {"Retry-After": "86401"}, "over"),
    ("seven digits", 429, {"Retry-After": "1234567"}, "over"),
    ("leading zeros", 429, {"Retry-After": "007"}, "7"),
    ("leading zeros, seven characters", 429, {"Retry-After": "0000120"}, "120"),
    ("a date", 429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, "date"),
    ("text", 429, {"Retry-After": "abc"}, "other"),
    ("negative", 429, {"Retry-After": "-5"}, "other"),
    ("fraction", 429, {"Retry-After": "5.5"}, "other"),
    ("a 503", 503, {"rEtRy-AfTeR": "30"}, "30"),
)


# ------------------------------------------------------------------------------------------------------------------
# the precedent modules (imported when a row needs them) and the belt
# ------------------------------------------------------------------------------------------------------------------

def _d09():
    """The D09 rows' module (the rig, the fixture products, _set, _run, _merchant, _report)."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _hra():
    """The HR-a rows' module (the belt, the walker's logger calls, _woo, _db_calls, _kb_writes)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _belt(monkeypatch):
    """HR-a's belt: every ENABLE_* variable and every knob of its list removed, the rig's synthetic database names
    set."""
    _hra()._clean_env(monkeypatch)


def _full_then_429(d09):
    """A full page 1 of 250 invented products, then 429 at page 2."""
    page = d09._shop_page([d09._shop_product(i) for i in range(250)])

    def answer(url):
        return page if url.endswith("page=1") else (429, {}, "")
    return answer


def _world(spec):
    """(merchants, routes) of a world spec."""
    d09, hra = _d09(), _hra()
    merchants, routes = [], {}
    for label, rank, kind in spec:
        host = _h(label)
        origin = "https://" + host
        if kind == "woo":
            merchants.append(d09._merchant(host, mechanism=WOO, rank=rank))
            routes[origin + "/wp-json"] = d09._woo_page([hra._woo(host)])
            continue
        if kind == "tos":
            merchants.append(d09._merchant(host, tos=None, rank=rank))
        elif kind == "stale":
            stale = d09._robots(origin, at=d09.NOW - timedelta(hours=72))
            merchants.append(d09._merchant(host, robots=stale, rank=rank))
        else:
            merchants.append(d09._merchant(host, rank=rank))
        if isinstance(kind, tuple):
            routes[origin + "/products.json"] = kind
        elif kind == "429":
            routes[origin + "/products.json"] = (429, {"Retry-After": "120"}, "")
        elif kind == "429p":
            routes[origin + "/products.json"] = (429, {}, "")
        elif kind == "full429":
            routes[origin + "/products.json"] = _full_then_429(d09)
        else:
            routes[origin + "/products.json"] = d09._shop_page([d09._shop_product(rank, handle=_handle(label))])
    return merchants, routes


def _meta_world():
    """R03: one Shopify host whose /meta.json answers 429 (strict on)."""
    d09 = _d09()
    origin = "https://" + _h("M1")
    routes = {origin + "/meta.json": (429, {}, ""),
              origin + "/products.json": d09._shop_page([d09._shop_product(1, handle=_handle("M1"))])}
    return [d09._merchant(_h("M1"), rank=1)], routes


def _woo429_world():
    """R02: one Woo host whose feed page answers 429 with Retry-After 60."""
    merchants, routes = _world(_spec([("W9", "woo")]))
    routes["https://" + _h("W9") + "/wp-json"] = (429, {"Retry-After": "60"}, "")
    return merchants, routes


# ------------------------------------------------------------------------------------------------------------------
# the run and the readers of its log and report
# ------------------------------------------------------------------------------------------------------------------

class _Run:
    """One walker run: the module, the rig, the report and the walker's records."""

    def __init__(self, fw, rig, report, records):
        self.fw, self.rig, self.report, self.records = fw, rig, report, records
        self.prefix = fw.PREFIX
        self.msgs = [r.getMessage() for r in records]

    def urls_of(self, label):
        head = "https://" + _h(label) + "/"
        return [u for u in self.rig.urls() if u.startswith(head)]

    def asked(self, labels):
        """The labels of ``labels`` whose host got at least one request, in that order."""
        return [label for label in labels if self.urls_of(label)]

    def entry(self, label, row):
        hits = [e for e in (self.report or {}).get("hosts", []) if e.get("host") == _h(label)]
        n = len(hits)
        assert n == 1, "%s: %s has %d report entries, want 1" % (row, label, n)
        return hits[0]

    def reason(self, label, row):
        """The report reason word of ``label``."""
        return self.entry(label, row)["reason"]

    def reasons(self, labels, row):
        return [self.reason(label, row) for label in labels]

    def exact(self, text):
        return [i for i, m in enumerate(self.msgs) if m == text]

    def holding(self, text):
        return [i for i, m in enumerate(self.msgs) if text in m]

    def host_line(self, label, row):
        head = "%s host=%s reason=" % (self.prefix, _h(label))
        hits = [i for i, m in enumerate(self.msgs) if m.startswith(head)]
        n = len(hits)
        assert n == 1, "%s: %s has %d host lines, want 1" % (row, label, n)
        return hits[0]

    def totals(self, row):
        hits = [m for m in self.msgs if m.startswith(self.prefix + " totals ")]
        n = len(hits)
        assert n == 1, "%s: %d totals records, want 1" % (row, n)
        return {k: int(v) for k, v in re.findall(r"(?<!\S)([a-z_]+)=(\d+)(?!\S)", hits[0])}

    def decided(self, word, labels):
        """The labels of ``labels`` with exactly one record '<prefix> throttle_stop <word> host=<host>'."""
        return [label for label in labels if len(self.exact(_decision(self.prefix, word, label))) == 1]


def _go(monkeypatch, tmp_path, caplog, world, switch, main=DRY, strict=None):
    """One full walker run (``main``) over a world (a spec list or a function), every switch set here: the main
    switch at ``main``, the strict switch at ``strict`` (None: unset), the new switch at ``switch`` (None: the
    variable deleted)."""
    d09 = _d09()
    common, fw = d09._mods()
    merchants, routes = world() if callable(world) else _world(world)
    _belt(monkeypatch)
    d09._set(monkeypatch, STRICT_FLAG, strict)
    d09._set(monkeypatch, SWITCH, switch)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rep = Path(tmp_path) / ("run%d.json" % next(_NAMES))
    rc = d09._run(fw, main, monkeypatch, ["--report", str(rep)])
    assert rc == 0, "the walker run did not end with 0"
    records = [r for r in caplog.records[start:] if r.name in d09.G2_LOGGERS]
    report = d09._report(rep) if rep.is_file() else None
    return _Run(fw, rig, report, records)


def _snap(run, records=True):
    """Everything a run did: requests (with headers and redirects), waits, events, database calls, report and,
    when ``records``, every walker record."""
    out = {"fetches": [(f["url"], f["headers"], f["allow_redirects"]) for f in run.rig.fetches],
           "sleeps": list(run.rig.sleeps), "events": list(run.rig.events),
           "db": _hra()._db_calls(run.rig), "report": run.report}
    if records:
        out["records"] = [(r.name, r.levelno, r.getMessage()) for r in run.records]
    return out


def _throttle_line(prefix, label, status, retry, at):
    return "%s throttle host=%s status=%d retry_after=%s at=%s" % (prefix, _h(label), status, retry, at)


def _decision(prefix, word, label):
    return "%s throttle_stop %s host=%s" % (prefix, word, _h(label))


def _tripped(prefix, label):
    return "%s throttle_stop tripped host=%s after=3" % (prefix, _h(label))


def _start(prefix, word):
    return "%s throttle_stop mode=%s after=3" % (prefix, word)


def _new_lines(run):
    """The records that hold a word of the new lines."""
    return run.holding(" throttle host=") + run.holding("throttle_stop")


def _before_host_line(run, word, label, row):
    """The one decision record of ``label`` comes before its host line."""
    hits = run.exact(_decision(run.prefix, word, label))
    n = len(hits)
    assert n == 1, "%s: %s has %d %s lines, want 1" % (row, label, n, word)
    before = hits[0] < run.host_line(label, row)
    assert before, "%s: the %s line of %s is not before its host line" % (row, word, label)


def _after_host_line(run, text, label, row):
    """The one record ``text`` comes after the host line of ``label`` (and after its throttle line, if any)."""
    hits = run.exact(text)
    n = len(hits)
    assert n == 1, "%s: %d such records for %s, want 1" % (row, n, label)
    marks = [run.host_line(label, row)] + run.holding(" throttle host=%s " % _h(label))
    after = hits[0] > max(marks)
    assert after, "%s: the line of %s is not after its host and throttle lines" % (row, label)


def _not_numbered(run, unset, labels, row):
    """Each of ``labels`` is asked and ended exactly as in the unset run, and no throttle_stop record names it."""
    for label in labels:
        same = run.urls_of(label) == unset.urls_of(label)
        assert same, "%s: %s was not asked as with the switch unset" % (row, label)
        same = run.entry(label, row) == unset.entry(label, row)
        assert same, "%s: the report entry of %s is not as with the switch unset" % (row, label)
        same = run.msgs[run.host_line(label, row)] == unset.msgs[unset.host_line(label, row)]
        assert same, "%s: the host line of %s is not as with the switch unset" % (row, label)
        mark = "host=%s" % _h(label)
        n = sum(1 for i in run.holding("throttle_stop") if mark in run.msgs[i])
        assert n == 0, "%s: %d throttle_stop records name %s" % (row, n, label)


# ------------------------------------------------------------------------------------------------------------------
# RED rows (fail at base on an AssertionError)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_throttle_r01_side_line_feed(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, T3, DRY)
    for label in ("S1", "S2", "S3"):
        hits = run.exact(_throttle_line(run.prefix, label, 429, "120", "feed"))
        n = len(hits)
        assert n == 1, "r01: %s has %d throttle lines, want 1" % (label, n)
        right_after = hits[0] == run.host_line(label, "r01") + 1
        assert right_after, "r01: the throttle line of %s is not right after its host line" % label
    for label in ("S4", "S5"):
        n = len(run.holding(" throttle host=%s " % _h(label)))
        assert n == 0, "r01: the answering host %s has %d throttle lines" % (label, n)


def test_rdr_throttle_r02_retry_after_words(monkeypatch, tmp_path, caplog):
    leaked = 0
    for case, status, headers, word in R02_CASES:
        world = _spec([("R2", (status, dict(headers), ""))])
        run = _go(monkeypatch, tmp_path, caplog, world, DRY)
        n = len(run.exact(_throttle_line(run.prefix, "R2", status, word, "feed")))
        assert n == 1, "r02 %s: %d throttle lines with the word expected, want 1" % (case, n)
        n = len(run.holding(" throttle host="))
        assert n == 1, "r02 %s: %d throttle lines, want 1" % (case, n)
        # RDR-REFUSAL-NOTE's own line holds the header's words on purpose
        leaked += sum(1 for m in run.msgs if " refusal host=" not in m and ("abc" in m or "Oct" in m))
    assert leaked == 0, "r02: %d other records hold header text" % leaked
    run = _go(monkeypatch, tmp_path, caplog, _woo429_world, DRY)
    n = len(run.exact(_throttle_line(run.prefix, "W9", 429, "60", "feed")))
    assert n == 1, "r02 woo: %d throttle lines at=feed with the word expected, want 1" % n
    n = len(run.holding(" throttle host="))
    assert n == 1, "r02 woo: %d throttle lines, want 1" % n


def test_rdr_throttle_r03_side_line_meta(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, _meta_world, DRY, strict=DRY)
    one = run.urls_of("M1") == ["https://" + _h("M1") + "/meta.json"]
    assert one, "r03: the host did not end at its one /meta.json request"
    n = len(run.exact(_throttle_line(run.prefix, "M1", 429, "none", "meta")))
    assert n == 1, "r03: %d throttle lines at=meta, want 1" % n


def test_rdr_throttle_r04_apply_stop(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, T3, APPLY, main=APPLY)
    for label in ("S1", "S2", "S3"):
        hits = run.exact(_throttle_line(run.prefix, label, 429, "120", "feed"))
        n = len(hits)
        assert n == 1, "r04: %s has %d throttle lines in apply, want 1" % (label, n)
        right_after = hits[0] == run.host_line(label, "r04") + 1
        assert right_after, "r04: the throttle line of %s is not right after its host line" % label
    for label in ("S4", "S5"):
        n = len(run.urls_of(label))
        assert n == 0, "r04: %s got %d requests after the trip, want 0" % (label, n)
        reason = run.reason(label, "r04")
        assert reason == "throttle_stop", "r04: the report reason of %s is not throttle_stop" % label
        pages = run.entry(label, "r04")["pages"]
        assert pages == 0, "r04: %s has pages" % label
    totals = run.totals("r04")
    assert totals.get("throttle_stop") == 2, "r04: the totals do not hold throttle_stop=2"
    assert totals.get("throttled") == 3, "r04: the totals do not hold throttled=3"
    _after_host_line(run, _tripped(run.prefix, "S3"), "S3", "r04")
    n = len(run.holding(" throttle_stop tripped "))
    assert n == 1, "r04: %d tripped records, want 1" % n
    writes = len(_hra()._kb_writes(run.rig))
    assert writes == 0, "r04: %d kb writes, want 0" % writes
    n = len(run.holding(" would_skip ") + run.holding(" would_sample "))
    assert n == 0, "r04: apply logged %d would_ lines" % n


def test_rdr_throttle_r05_in_a_row_across_readers(monkeypatch, tmp_path, caplog):
    unset = _go(monkeypatch, tmp_path, caplog, R05_WORLD, None)
    run = _go(monkeypatch, tmp_path, caplog, R05_WORLD, APPLY)
    n = len(run.urls_of("S4"))
    assert n == 0, "r05: S4 got %d requests, want 0 (the Woo hosts broke the row)" % n
    reason = run.reason("S4", "r05")
    assert reason == "throttle_stop", "r05: S4 is not throttle_stop"
    for label in ("W1", "W2"):
        same = run.urls_of(label) == unset.urls_of(label)
        assert same, "r05: %s was not asked as with the switch unset" % label


def test_rdr_throttle_r06_no_request_host_does_not_break(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, R06_WORLD, APPLY)
    n = len(run.urls_of("S2"))
    assert n == 0, "r06: the gate host S2 made %d requests" % n
    n = len(run.urls_of("S5"))
    assert n == 0, "r06: S5 got %d requests, want 0 (the gate host broke the row)" % n
    reason = run.reason("S5", "r06")
    assert reason == "throttle_stop", "r06: S5 is not throttle_stop"
    _after_host_line(run, _tripped(run.prefix, "S4"), "S4", "r06")


def test_rdr_throttle_r07_dry_skips_nothing(monkeypatch, tmp_path, caplog):
    unset = _go(monkeypatch, tmp_path, caplog, T3, None)
    run = _go(monkeypatch, tmp_path, caplog, T3, DRY)
    same = _snap(run, records=False) == _snap(unset, records=False)
    assert same, "r07: the dry run's requests, waits, events, database calls or report differ from the unset run"
    same = run.totals("r07") == unset.totals("r07")
    assert same, "r07: the dry run's totals differ from the unset run"
    for label in ("S4", "S5"):
        _before_host_line(run, "would_skip", label, "r07")
    n = len(run.holding(" would_skip "))
    assert n == 2, "r07: %d would_skip lines, want 2" % n
    _after_host_line(run, _tripped(run.prefix, "S3"), "S3", "r07")
    n = len(run.holding(" throttle_stop tripped "))
    assert n == 1, "r07: %d tripped records, want 1" % n
    n = len(run.holding(" throttle_stop sample ")) + len(run.holding(" would_sample ")) + len(
        run.holding(" throttle_stop lifted "))
    assert n == 0, "r07: %d sample or lifted records in a world without a numbered host 5" % n


def test_rdr_throttle_r08_start_line(monkeypatch, tmp_path, caplog):
    for value, word, other in ((DRY, "dry", "apply"), (APPLY, "apply", "dry")):
        run = _go(monkeypatch, tmp_path, caplog, T3, value)
        hits = run.exact(_start(run.prefix, word))
        n = len(hits)
        assert n == 1, "r08 %s: %d start lines with the mode word, want 1" % (word, n)
        n = len(run.exact(_start(run.prefix, other)))
        assert n == 0, "r08 %s: a start line names the other mode" % word
        mode_line = run.exact("%s mode=%s" % (run.prefix, "dry"))
        first_host = min(run.host_line(label, "r08") for label in ("S1", "S2", "S3", "S4", "S5"))
        placed = len(mode_line) == 1 and mode_line[0] < hits[0] < first_host
        assert placed, "r08 %s: the start line is not between the mode line and the first host line" % word
    run = _go(monkeypatch, tmp_path, caplog, T3, None)
    n = len(run.holding("throttle_stop mode="))
    assert n == 0, "r08: %d start lines with the switch unset" % n


def test_rdr_throttle_r09_samples_at_five_and_ten(monkeypatch, tmp_path, caplog):
    labels = _labels(1, 15)
    run = _go(monkeypatch, tmp_path, caplog, R09_WORLD, APPLY)
    asked = run.asked(labels)
    assert asked == ["S1", "S2", "S3", "S8", "S13"], "r09: the hosts asked are %s" % ",".join(asked)
    for label in ("S8", "S13"):
        n = len(run.urls_of(label))
        assert n == 1, "r09: the sample %s got %d requests, want 1" % (label, n)
    samples = run.decided("sample", labels)
    assert samples == ["S8", "S13"], "r09: the sample lines name %s" % ",".join(samples)
    n = len(run.holding(" throttle_stop sample "))
    assert n == 2, "r09: %d sample lines, want 2" % n
    for label in ("S8", "S13"):
        _before_host_line(run, "sample", label, "r09")
    skipped = [label for label in labels if label not in ("S1", "S2", "S3", "S8", "S13")]
    reasons = run.reasons(skipped, "r09")
    assert reasons == ["throttle_stop"] * 10, "r09: a numbered host that is not a sample was not throttle_stop"
    reasons = run.reasons(["S8", "S13"], "r09")
    assert reasons == ["throttled", "throttled"], "r09: a sample's reason is not its own"
    n = len(run.holding(" would_skip ") + run.holding(" would_sample "))
    assert n == 0, "r09: apply logged %d would_ lines" % n
    every = getattr(run.fw, "THROTTLE_STOP_SAMPLE_EVERY", None)
    assert every == 5, "r09: THROTTLE_STOP_SAMPLE_EVERY is not 5"


def test_rdr_throttle_r10_refused_sample_changes_nothing(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, R09_WORLD, APPLY)
    n = len(run.holding(" throttle_stop tripped "))
    assert n == 1, "r10: %d tripped records, want 1" % n
    _after_host_line(run, _tripped(run.prefix, "S3"), "S3", "r10")
    n = len(run.holding(" throttle_stop lifted "))
    assert n == 0, "r10: %d lifted records after refused samples, want 0" % n
    for label in _labels(9, 12):
        n = len(run.urls_of(label))
        assert n == 0, "r10: %s got %d requests after a refused sample, want 0" % (label, n)
    totals = run.totals("r10")
    assert totals.get("throttle_stop") == 10, "r10: the totals do not hold throttle_stop=10"
    assert totals.get("throttled") == 5, "r10: the totals do not hold throttled=5"


def test_rdr_throttle_r11_answered_sample_lifts(monkeypatch, tmp_path, caplog):
    unset = _go(monkeypatch, tmp_path, caplog, R11_WORLD, None, main=APPLY)
    run = _go(monkeypatch, tmp_path, caplog, R11_WORLD, APPLY, main=APPLY)
    asked = run.asked(_labels(4, 7))
    assert asked == [], "r11: the numbered hosts 1 to 4 were asked: %s" % ",".join(asked)
    same = run.urls_of("S8") == [_page1("S8"), _probe("S8")]
    assert same, "r11: the sample was not walked as at base"
    reason = run.reason("S8", "r11")
    assert reason == "ok", "r11: the sample's reason is not ok"
    _before_host_line(run, "sample", "S8", "r11")
    _after_host_line(run, _decision(run.prefix, "lifted", "S8"), "S8", "r11")
    for label in ("S9", "S10"):
        same = run.urls_of(label) == [_page1(label), _probe(label)]
        assert same, "r11: %s was not asked after the lift" % label
        reason = run.reason(label, "r11")
        assert reason == "ok", "r11: %s is not ok after the lift" % label
    n = len(run.holding(" throttle_stop lifted "))
    assert n == 1, "r11: %d lifted records, want 1" % n
    same = _hra()._db_calls(run.rig) == _hra()._db_calls(unset.rig)
    assert same, "r11: the database calls differ from the unset run (main apply)"
    writes = len(_hra()._kb_writes(run.rig))
    assert writes > 0, "r11: no kb write with three answering hosts and main apply"
    n, m = len(run.rig.sleeps), len(unset.rig.sleeps)
    assert n == m - 4, "r11: %d waits, want %d (the unset run's less one per request not made)" % (n, m - 4)


def test_rdr_throttle_r12_trips_again_after_a_lift(monkeypatch, tmp_path, caplog):
    labels = _labels(1, 16)
    run = _go(monkeypatch, tmp_path, caplog, R12_WORLD, APPLY)
    asked = run.asked(labels)
    want = ["S1", "S2", "S3", "S8", "S9", "S10", "S11", "S16"]
    assert asked == want, "r12: the hosts asked are %s" % ",".join(asked)
    _after_host_line(run, _tripped(run.prefix, "S3"), "S3", "r12")
    _after_host_line(run, _tripped(run.prefix, "S11"), "S11", "r12")
    n = len(run.holding(" throttle_stop tripped "))
    assert n == 2, "r12: %d tripped records, want 2" % n
    samples = run.decided("sample", labels)
    assert samples == ["S8", "S16"], "r12: the sample lines name %s" % ",".join(samples)
    lifted = run.decided("lifted", labels)
    assert lifted == ["S8"], "r12: the lifted lines name %s" % ",".join(lifted)
    n = len(run.holding(" throttle_stop lifted "))
    assert n == 1, "r12: %d lifted records, want 1" % n
    reasons = run.reasons(_labels(12, 15), "r12")
    assert reasons == ["throttle_stop"] * 4, "r12: the numbered hosts 1 to 4 of the second trip are not skipped"
    totals = run.totals("r12")
    got = (totals.get("throttle_stop"), totals.get("throttled"), totals.get("ok"))
    assert got == (8, 7, 1), "r12: the totals are throttle_stop=%s throttled=%s ok=%s" % got


def test_rdr_throttle_r13_dry_four_words_every_host_walked(monkeypatch, tmp_path, caplog):
    labels = _labels(1, 16)
    unset = _go(monkeypatch, tmp_path, caplog, R12_WORLD, None)
    run = _go(monkeypatch, tmp_path, caplog, R12_WORLD, DRY)
    same = _snap(run, records=False) == _snap(unset, records=False)
    assert same, "r13: the dry run's requests, waits, events, database calls or report differ from the unset run"
    skips = run.decided("would_skip", labels)
    want = _labels(4, 7) + _labels(12, 15)
    assert skips == want, "r13: the would_skip lines name %s" % ",".join(skips)
    n = len(run.holding(" would_skip "))
    assert n == 8, "r13: %d would_skip lines, want 8" % n
    samples = run.decided("would_sample", labels)
    assert samples == ["S8", "S16"], "r13: the would_sample lines name %s" % ",".join(samples)
    for label in want:
        _before_host_line(run, "would_skip", label, "r13")
    for label in ("S8", "S16"):
        _before_host_line(run, "would_sample", label, "r13")
    _after_host_line(run, _decision(run.prefix, "lifted", "S8"), "S8", "r13")
    n = len(run.holding(" throttle_stop lifted "))
    assert n == 1, "r13: %d lifted records, want 1" % n
    _after_host_line(run, _tripped(run.prefix, "S3"), "S3", "r13")
    _after_host_line(run, _tripped(run.prefix, "S11"), "S11", "r13")
    n = len(run.holding(" throttle_stop tripped "))
    assert n == 2, "r13: %d tripped records, want 2" % n
    n = len(run.holding(" throttle_stop sample ")) + len(run.holding("reason=throttle_stop"))
    assert n == 0, "r13: the dry run logged %d apply words" % n


def test_rdr_throttle_r14_would_skip_outcome_neither_lifts_nor_counts(monkeypatch, tmp_path, caplog):
    labels = _labels(1, 9)
    run = _go(monkeypatch, tmp_path, caplog, R14_WORLD, DRY)
    n = len(run.holding(" throttle_stop tripped "))
    assert n == 1, "r14: %d tripped records, want 1" % n
    n = len(run.holding(" throttle_stop lifted "))
    assert n == 0, "r14: %d lifted records, want 0 (a would_skip host's answer lifted the stop)" % n
    reason = run.reason("S4", "r14")
    assert reason == "ok", "r14: the dry run did not walk the would_skip host S4"
    skips = run.decided("would_skip", labels)
    assert skips == ["S4", "S5", "S6", "S7", "S9"], "r14: the would_skip lines name %s" % ",".join(skips)
    samples = run.decided("would_sample", labels)
    assert samples == ["S8"], "r14: the would_sample lines name %s" % ",".join(samples)
    apply = _go(monkeypatch, tmp_path, caplog, R14_WORLD, APPLY)
    stopped = [label for label in labels if apply.reason(label, "r14") == "throttle_stop"]
    assert stopped == skips, "r14: dry's would_skip hosts are not apply's throttle_stop hosts"
    applied = apply.decided("sample", labels)
    assert applied == samples, "r14: dry's would_sample hosts are not apply's samples"


def test_rdr_throttle_r15_fully_throttled_29_hosts(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, R15_WORLD, APPLY, main=APPLY)
    urls = run.rig.urls()
    n = len(urls)
    same = urls == R15_URLS
    assert same, "r15: the request list is not the literal list (%d requests, want 8)" % n
    totals = run.totals("r15")
    got = (totals.get("throttled"), totals.get("throttle_stop"))
    assert got == (8, 21), "r15: the totals are throttled=%s throttle_stop=%s" % got


def test_rdr_throttle_r16_sample_refused_after_a_page_lifts(monkeypatch, tmp_path, caplog):
    unset = _go(monkeypatch, tmp_path, caplog, R16_WORLD, None)
    run = _go(monkeypatch, tmp_path, caplog, R16_WORLD, APPLY)
    asked = run.asked(_labels(4, 7))
    assert asked == [], "r16: the numbered hosts 1 to 4 were asked: %s" % ",".join(asked)
    urls = run.urls_of("S8")
    same = urls == unset.urls_of("S8")
    assert same, "r16: the sample was not walked as with the switch unset"
    shape = len(urls) >= 2 and urls[0] == _page1("S8") and urls[-1].endswith("page=2")
    assert shape, "r16: the sample did not ask from its page 1 to its page 2"
    got = (run.reason("S8", "r16"), run.entry("S8", "r16")["pages"])
    assert got == ("throttled", 1), "r16: the sample's reason and pages are %s %s" % got
    _before_host_line(run, "sample", "S8", "r16")
    _after_host_line(run, _decision(run.prefix, "lifted", "S8"), "S8", "r16")
    n = len(run.holding(" throttle_stop lifted "))
    assert n == 1, "r16: %d lifted records, want 1" % n
    same = run.urls_of("S9") == [_page1("S9"), _probe("S9")]
    assert same, "r16: S9 was not asked after the lift"
    reason = run.reason("S9", "r16")
    assert reason == "ok", "r16: S9 is not ok after the lift"


def test_rdr_throttle_r17_gated_and_other_hosts_not_numbered(monkeypatch, tmp_path, caplog):
    shops = _labels(1, 9)
    every = shops + ["W1", "W2"]
    others = ("W1", "W2", "S5")
    unset = _go(monkeypatch, tmp_path, caplog, R17_WORLD, None)
    run = _go(monkeypatch, tmp_path, caplog, R17_WORLD, APPLY)
    asked = run.asked(shops)
    assert asked == ["S1", "S2", "S3", "S9"], "r17: the Shopify hosts asked are %s" % ",".join(asked)
    samples = run.decided("sample", every)
    assert samples == ["S9"], "r17: the sample lines name %s" % ",".join(samples)
    _before_host_line(run, "sample", "S9", "r17")
    reasons = run.reasons(["S4", "S6", "S7", "S8"], "r17")
    assert reasons == ["throttle_stop"] * 4, "r17: a numbered host that is not a sample was not throttle_stop"
    n = len(run.urls_of("S5"))
    assert n == 0, "r17: the gated host S5 made %d requests" % n
    _not_numbered(run, unset, others, "r17 apply")
    dry = _go(monkeypatch, tmp_path, caplog, R17_WORLD, DRY)
    same = _snap(dry, records=False) == _snap(unset, records=False)
    assert same, "r17: the dry run's requests, waits, events, database calls or report differ from the unset run"
    skips = dry.decided("would_skip", every)
    assert skips == ["S4", "S6", "S7", "S8"], "r17: the would_skip lines name %s" % ",".join(skips)
    samples = dry.decided("would_sample", every)
    assert samples == ["S9"], "r17: the would_sample lines name %s" % ",".join(samples)
    _not_numbered(dry, unset, others, "r17 dry")


def test_rdr_throttle_r18_url_gated_host_not_numbered(monkeypatch, tmp_path, caplog):
    shops = _labels(1, 9)
    unset = _go(monkeypatch, tmp_path, caplog, R18_WORLD, None)
    gated = (unset.reason("S5", "r18"), len(unset.urls_of("S5")))
    assert gated == ("robots", 0), "r18: the stale host does not end robots with no request when unset"
    run = _go(monkeypatch, tmp_path, caplog, R18_WORLD, APPLY)
    asked = run.asked(shops)
    assert asked == ["S1", "S2", "S3", "S9"], "r18: the Shopify hosts asked are %s" % ",".join(asked)
    samples = run.decided("sample", shops)
    assert samples == ["S9"], "r18: the sample lines name %s" % ",".join(samples)
    _before_host_line(run, "sample", "S9", "r18")
    reasons = run.reasons(["S4", "S6", "S7", "S8"], "r18")
    assert reasons == ["throttle_stop"] * 4, "r18: a numbered host that is not a sample was not throttle_stop"
    reason = run.reason("S5", "r18")
    assert reason == "robots", "r18: the gated host S5 does not keep its own reason in apply"
    _not_numbered(run, unset, ("S5",), "r18 apply")
    dry = _go(monkeypatch, tmp_path, caplog, R18_WORLD, DRY)
    same = _snap(dry, records=False) == _snap(unset, records=False)
    assert same, "r18: the dry run's requests, waits, events, database calls or report differ from the unset run"
    skips = dry.decided("would_skip", shops)
    assert skips == ["S4", "S6", "S7", "S8"], "r18: the would_skip lines name %s" % ",".join(skips)
    samples = dry.decided("would_sample", shops)
    assert samples == ["S9"], "r18: the would_sample lines name %s" % ",".join(samples)
    _not_numbered(dry, unset, ("S5",), "r18 dry")


class RdtGateFault(Exception):
    """R19's invented fault: neither its name nor its text may reach a record."""


def _fault_once(common, url):
    """The gate of the seed helper, except that its first look at ``url`` raises RdtGateFault."""
    real = common.url_gate
    fired = []

    def gate(row, u, now, **kwargs):
        if u == url and not fired:
            fired.append(u)
            raise RdtGateFault("rdt-fault-text")
        return real(row, u, now, **kwargs)
    return gate


def test_rdr_throttle_r19_hook_fault_logs_fixed_words(monkeypatch, tmp_path, caplog):
    common = _d09()._mods()[0]
    monkeypatch.setattr(common, "url_gate", _fault_once(common, _page1("S2")))
    run = _go(monkeypatch, tmp_path, caplog, R19_WORLD, APPLY)
    text = "%s throttle_stop failed host=%s" % (run.prefix, _h("S2"))
    n = sum(1 for r in run.records if r.levelno == logging.WARNING and r.getMessage() == text)
    assert n == 1, "r19: %d fault lines of fixed words, want 1" % n
    n = sum(1 for m in run.msgs if "RdtGateFault" in m or "rdt-fault-text" in m)
    assert n == 0, "r19: %d records hold the fault's type or text" % n
    same = run.urls_of("S2") == [_page1("S2"), _probe("S2")]
    assert same, "r19: S2 was not walked as before after the fault"
    reason = run.reason("S2", "r19")
    assert reason == "ok", "r19: S2 is not ok after the fault"


# ------------------------------------------------------------------------------------------------------------------
# CONTROL rows (green at base, green after)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_throttle_c01_unset_equals_deleted(monkeypatch, tmp_path, caplog):
    spellings = list(_d09().OFF_SPELLINGS) + ["dry"]
    for name, world in (("T3", T3), ("R05", R05_WORLD)):
        base = _go(monkeypatch, tmp_path, caplog, world, None)
        n = len(_new_lines(base))
        assert n == 0, "c01 %s: %d records of the new lines with the variable deleted" % (name, n)
        want = _snap(base)
        for k, value in enumerate(spellings):
            run = _go(monkeypatch, tmp_path, caplog, world, value)
            same = _snap(run) == want
            assert same, "c01 %s: OFF spelling %d is not the variable deleted" % (name, k)


def test_rdr_throttle_c02_clean_night(monkeypatch, tmp_path, caplog):
    unset = _go(monkeypatch, tmp_path, caplog, C02_WORLD, None)
    run = _go(monkeypatch, tmp_path, caplog, C02_WORLD, APPLY)
    mine, theirs = _snap(run, records=False), _snap(unset, records=False)
    for key in ("fetches", "sleeps", "report"):
        same = mine[key] == theirs[key]
        assert same, "c02: the %s differ from the unset run" % key
    totals = run.totals("c02")
    same = totals == unset.totals("c02")
    assert same, "c02: the totals differ from the unset run"
    held = "throttle_stop" in totals
    assert not held, "c02: the totals hold throttle_stop"
    n = len(run.holding(" throttle_stop tripped "))
    assert n == 0, "c02: %d tripped records on a clean night" % n


def test_rdr_throttle_c03_the_count_breaks(monkeypatch, tmp_path, caplog):
    for name, world in (("a", C03_WORLD_A), ("b", C03_WORLD_B)):
        unset = _go(monkeypatch, tmp_path, caplog, world, None)
        run = _go(monkeypatch, tmp_path, caplog, world, APPLY)
        same = run.rig.urls() == unset.rig.urls()
        assert same, "c03 %s: the requests differ from the unset run" % name
        n = sum(1 for e in run.report["hosts"] if e["reason"] == "throttle_stop")
        assert n == 0, "c03 %s: %d hosts skipped" % (name, n)
        n = len(run.holding(" throttle_stop tripped "))
        assert n == 0, "c03 %s: %d tripped records" % (name, n)


def _kept_order(small, big):
    """True when ``small`` is an order-kept subsequence of ``big`` (items compared whole)."""
    rest = iter(big)
    return all(any(item == other for other in rest) for item in small)


def test_rdr_throttle_c04_never_a_different_request(monkeypatch, tmp_path, caplog):
    worlds = (("r04", T3), ("r05", R05_WORLD), ("r06", R06_WORLD), ("r11", R11_WORLD), ("r12", R12_WORLD))
    for name, world in worlds:
        unset = _go(monkeypatch, tmp_path, caplog, world, None)
        run = _go(monkeypatch, tmp_path, caplog, world, APPLY)
        small = [(f["url"], f["headers"], f["allow_redirects"]) for f in run.rig.fetches]
        big = [(f["url"], f["headers"], f["allow_redirects"]) for f in unset.rig.fetches]
        kept = _kept_order(small, big)
        assert kept, "c04 %s: apply made a request the unset run does not make" % name


def test_rdr_throttle_c05_log_hygiene():
    calls = _hra()._logger_calls()
    constant = all(isinstance(f, ast.Constant) and isinstance(f.value, str) for f, _ in calls)
    assert constant, "c05: a walker logger call has no constant str format"
    for fmt_node, call in calls:
        fmt = fmt_node.value
        if "throttle" not in fmt:
            continue
        directives = set(re.findall(r"%.", fmt.replace("%%", "")))
        assert directives <= {"%s", "%d"}, "c05: a throttle format holds another directive"
        assert not call.keywords, "c05: a throttle call has a keyword"
        for node in ast.walk(call):
            assert not isinstance(node, ast.JoinedStr), "c05: an f-string in a throttle call"
            assert not (isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add))), "c05: an operator"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("str", "repr", "format"), "c05: a str, repr or format call"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("format", "join", "dumps"), "c05: a format, join or dumps call"
        held = [m for m in MARKERS if m in fmt]
        assert not held, "c05: a throttle format holds a census marker"


def test_rdr_throttle_c06_one_throttled_host(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, C06_WORLD, APPLY)
    n = len(run.urls_of("S1"))
    assert n == 1, "c06: the throttled host got %d requests, want 1" % n
    reason = run.reason("S1", "c06")
    assert reason == "throttled", "c06: the throttled host is not throttled"
    same = run.urls_of("S2") == [_page1("S2"), _probe("S2")]
    assert same, "c06: the next Shopify host was not walked"
    reason = run.reason("S2", "c06")
    assert reason == "ok", "c06: the next Shopify host is not ok"


def test_rdr_throttle_c07_unset_is_base_absolute(monkeypatch, tmp_path, caplog):
    for name, world, want, shops in (("T3", T3, C07_T3_URLS, ("S4", "S5")),
                                     ("R05", R05_WORLD, C07_R05_URLS, ("S4",))):
        run = _go(monkeypatch, tmp_path, caplog, world, None)
        urls = run.rig.urls()
        n = len(urls)
        same = urls == want
        assert same, "c07 %s: the request list is not the literal list (%d requests)" % (name, n)
        totals = run.totals("c07")
        assert totals.get("throttled") == 3, "c07 %s: the totals do not hold throttled=3" % name
        held = "throttle_stop" in totals
        assert not held, "c07 %s: the totals hold throttle_stop" % name
        for label in shops:
            line = run.msgs[run.host_line(label, "c07")]
            ok = line.startswith("%s host=%s reason=ok " % (run.prefix, _h(label)))
            assert ok, "c07 %s: the host line of %s is not reason=ok" % (name, label)
