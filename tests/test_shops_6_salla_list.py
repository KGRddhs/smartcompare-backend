"""SHOPS-6: a Salla reader list read only by the nightly walker, behind a new switch, with its entry
count pinned in the walker (9 RED rows, 8 CONTROL rows).

data/salla_reader_list.json names 12 catalogue rows (TWELVE, by index) whose fragrance entry has no
mechanism or the mechanism salla_api. With ENABLE_FEED_WALKER_SALLA_LIST on (the house idiom; read once
per run in select_hosts, and only while ENABLE_FEED_WALKER_SALLA is not off) a listed live row is walked
by the Salla reader with a copy of its entry whose mechanism is salla_pages; the stored row, its entry and
the catalogue are never changed, and the base gates (live, terms verdict, currency, robots record) apply
as to every host. One INFO line per run gives the hosts loaded from the list, the count pinned in the
walker (SALLA_LIST_ENTRIES) and the hosts picked. With the switch unset or off in any spelling the
selection, the requests, the rows, the report and the log lines are today's and the list is never read.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and after the build; every row
has a named mutant inside the area):
  R01 the list file: ASCII, LF, one final newline, its frozen JSON form, keys about and hosts, an about
      text naming no catalogue host, hosts = the 12 hosts and SHOPS-7's two (SHOPS7_TWO), sorted;
  R02 each listed host is the host of one of the 12 catalogue rows (live, mechanism "" or salla_api,
      fragrances, not render-only, not is_shopify), or of SHOPS7_TWO's two plain gcc candidate rows, and
      the listed set is those 14;
  R03 both switches on: an invented "" row and an invented salla_api row are each picked once with entry
      mechanism salla_pages and their own country, the stored rows and entries unchanged; a listed Woo
      row, an is_shopify row, a literal row, an electronics row, a render-only row and a salla_pages row
      get no view;
  R04 the Salla switch, the list switch and the walker dry: a listed "" row at RDR-SALLA's invented host
      is walked by the Salla reader on its invented routes (the expected URLs, reason ok, the dry counts,
      no table written);
  R05 the base gates for listed rows: no terms verdict -> tos, a candidate row is not picked, no robots
      record -> no_record, no currency -> currency_unknown, each with no request;
  R06 one INFO record per run "[FEED_WALKER] salla_list loaded=<n> pinned=<SALLA_LIST_ENTRIES> picked=<p>"
      (the walk goes on although the two counts differ), none with the list switch unset, and exactly one
      walker logger call for it (constant format, %s / %d only, no keyword);
  R07 the deploy file watches the list file directly after the Shopify side file; the original patterns
      keep their order; the cleaner stays after the Zid reader and before the deploy file;
  R08 both switches on, the committed list over the D09 seed: SEED_ON hosts picked, each of the 12 once
      with entry mechanism salla_pages, NO_READER_ON picked hosts without a reader;
  R09 the committed list's entry count (the items of its "hosts" list) equals the walker's
      SALLA_LIST_ENTRIES;
  C01 the list switch unset or off in any spelling, the Salla switch unset, dry or apply: the selection
      over the seed and a listed invented row is the seed's (27 hosts, FEED_HOSTS_SHA256) and the list's
      loader is never called;
  C02 the committed list (read as empty while absent) names no row held out by the relay, no dead Salla
      row, no host of the Shopify side file, and only hosts of the 12 rows and of SHOPS7_TWO;
  C03 the Salla switch unset or off in any spelling, the list switch on: a listed "" row is not picked; a
      listed salla_api row keeps its own entry and ends no_reader with no request;
  C04 an unlisted invented salla_api row ends no_reader with no request and no reader import, the Salla
      switch unset, dry or apply, the list switch on;
  C05 both switches on, a broken list (missing, not JSON, hosts as an object, only non-strings, empty) is
      read as empty: the selection equals the one with the list switch unset;
  C06 no live-path change: select_hosts leaves every input row and entry as it was; the 12 rows'
      catalogue objects keep ROWS_SHA; no app file names the list file or the switch, and among the
      scripts only the walker does;
  C07 with the reader-only switch on, the reader-only views over the seed are the same with both Salla
      switches on as with them off;
  C08 a whole dry run with the list switch unset or off in any spelling and the Salla switch dry: the
      seed plus a listed invented row gives the report bytes, the requested URLs and the walker log lines
      of the seed alone, and no URL of the invented host.

Rules of this file. Each row removes every ENABLE_* variable and every knob first (the HR-a belt, and
RDR-SALLA's two knobs) and sets the switches it needs itself through the D09 helper; nothing is taken from
the real environment. Hermetic: the walker runs on the D09 rig (fake fetch, SSRF validator, sleep, clock
and in-memory client); no row opens a socket, builds or replaces the walker's polite fetch class, or calls
get on such an object. Every invented walker fixture is under the reserved name example.test (and
RDR-SALLA's invented pages and routes); R08, C01 and C05 to C08 use the D09 seed as D09 r03 does.
The 12 hosts stand here only as data constants: a failure message
names a row index, a field, a count, a file name or an invented host, never a real host, and comparisons
of lists that hold real hosts are made into a boolean, a count or a digest before the assertion. The
module imports the standard library only; the repository's modules and the precedent test modules are
imported inside the rows, and a missing walker name is caught and asserted, so the file collects at base.
Byte-level reads of repository files go through ``_blob_bytes`` (CRLF folded to LF only on a Windows
checkout).
"""
import ast
import copy
import hashlib
import importlib
import json
import logging
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST_REL = "data/salla_reader_list.json"
LIST_PATH = ROOT / "data" / "salla_reader_list.json"
CATALOGUE = ROOT / "data" / "bh_gcc_sources.json"
SIDE_PATH = ROOT / "data" / "shopify_reader_only.json"
DEPLOY = ROOT / "railway.feedwalker.json"
LIST_FLAG = "ENABLE_FEED_WALKER_SALLA_LIST"
SALLA_FLAG = "ENABLE_FEED_WALKER_SALLA"
RO_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY"
#: the house idiom's word for on (for ENABLE_FEED_WALKER and the Salla switch it is the DRY mode)
ON = "true"
#: the Salla switch's APPLY mode
APPLY = "apply"
READER_MODULE = "scripts.feed_reader_salla"
#: the walker's logger (scripts/cron_feed_walker.py: logging.getLogger("cron_feed_walker"))
LOGGER = "cron_feed_walker"
#: the word of the new line (it holds neither "reader_only" nor "reader_list" nor "clean")
LINE_WORD = "salla_list"
#: the 12 rows: catalogue index (element N of data/bh_gcc_sources.json) -> host
TWELVE = {78: "bh.arabianoud.com", 83: "bh.oudelite.com", 116: "reefperfumes.com", 142: "rend-bahrain.com",
          155: "3saf.com", 162: "banafaforoud.com", 324: "laverne.com", 327: "sa.abdulsamadalqurashi.com",
          328: "sa.oudelite.com", 331: "store.rasasi.com.sa", 337: "kw.oudelite.com", 341: "om.oudelite.com"}
#: SHOPS-7's two Salla rows, gcc candidates with no mechanism: catalogue index -> host
SHOPS7_TWO = {377: "asraroud.sa", 387: "musk.sa.com"}
#: held out by the relay
HELD_OUT = (332, 353)
#: the dead Salla rows of the census
DEAD_SALLA = (77, 91, 143, 144, 146, 148, 149, 150, 151, 152, 153, 154, 156, 157, 161)
#: hosts of the D09 seed picked with the list switch unset, and with both Salla switches on
SEED_OFF = 27
SEED_ON = 37
#: picked seed hosts whose entry has no reader with both Salla switches on (5 with the list switch unset)
NO_READER_ON = 3
#: sha256 of the 12 rows' catalogue objects in index order, one canonical JSON line each (taken at base)
ROWS_SHA = "aa44bc59a237307d25624d10476a6235ab93180136c842b8d74f6ab22607e8d3"
ORIGINAL_PATTERNS = ["scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "railway.feedwalker.json"]
SIDE_PATTERN = "data/shopify_reader_only.json"
ZID_PATTERN = "scripts/feed_reader_zid.py"
CLEANER_PATTERN = "app/services/kb_text_clean.py"
# invented hosts (the reserved name example.test)
PLAIN = "salla-list-plain.example.test"
API = "salla-list-api.example.test"
FORMS = {"woo": "salla-list-woo.example.test", "is_shopify": "salla-list-shopify.example.test",
         "literal": "salla-list-literal.example.test", "electronics": "salla-list-electronics.example.test",
         "render_only": "salla-list-render.example.test", "salla_pages": "salla-list-pages.example.test"}
NO_TERMS = "salla-list-no-terms.example.test"
CANDIDATE = "salla-list-candidate.example.test"
NO_RECORD = "salla-list-no-record.example.test"
NO_CURRENCY = "salla-list-no-currency.example.test"
UNLISTED = "salla-list-unlisted.example.test"
ABSENT = "salla-list-absent.example.test"


# ---------------------------------------------------------------------------
# the precedent modules (imported when a row needs them) and the belt
# ---------------------------------------------------------------------------

def _hra():
    """The HR-a rows' module (the belt and the walker's logger-call census)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _d09():
    """The D09 rig (fake fetch, validator, sleep, clock, in-memory client), its seed and helpers."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _rs():
    """The RDR-SALLA rows' module (its invented host, pages, routes and expected URLs)."""
    return importlib.import_module("tests.test_rdr_salla_reader")


def _belt(monkeypatch):
    """Every ENABLE_* variable and every knob removed (the HR-a belt), and RDR-SALLA's two knobs."""
    _hra()._clean_env(monkeypatch)
    rs = _rs()
    for name in (rs.DELAY_KNOB, rs.BUDGET_KNOB):
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------

def _blob_bytes(path):
    """The file's bytes as the repository stores them (LF line ends).

    A Windows checkout may hand a text file out with CRLF line ends; the stored blob has LF.
    Everywhere else the bytes are taken as they are. (A copy of
    tests/test_shops_2_reader_only.py::_blob_bytes, not an import.)
    """
    raw = Path(path).read_bytes()
    if os.name == "nt":
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def _catalogue():
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


def _domain(obj):
    return str(obj.get("domain") or "").strip().lower() if isinstance(obj, dict) else ""


def _committed():
    """The committed list, parsed; a missing file is an AssertionError."""
    assert LIST_PATH.is_file(), "the list file %s is missing" % LIST_REL
    return json.loads(_blob_bytes(LIST_PATH).decode("ascii"))


def _committed_hosts():
    """The committed list's "hosts" list; a missing file or list is an AssertionError."""
    obj = _committed()
    assert isinstance(obj, dict) and isinstance(obj.get("hosts"), list), "the list file has no hosts list"
    return obj["hosts"]


def _committed_or_empty():
    """C02: the committed hosts, or [] while the file is absent (a subset form: green at base)."""
    if not LIST_PATH.is_file():
        return []
    return _committed_hosts()


def _pinned(fw):
    """The walker's SALLA_LIST_ENTRIES; a missing or non-int constant is an AssertionError."""
    pinned = getattr(fw, "SALLA_LIST_ENTRIES", None)
    assert type(pinned) is int, "the walker holds no int SALLA_LIST_ENTRIES"
    return pinned


def _row(host, mechanism="", currency="SAR", tos="allowed", **entry):
    """An invented stored row built by the D09 helper (status live, a default robots allow record), gcc
    tier, country SA; ``entry`` changes fields of its one registry entry."""
    row = _d09()._merchant(host, mechanism=mechanism, tos=tos, currency_hint=currency, entry_currency=currency or "",
                           country="SA", tier="gcc")
    row["registry"][0].update(entry)
    return row


def _list(monkeypatch, tmp_path, hosts, name="salla_list.json"):
    """A tmp list naming ``hosts``; the walker's SALLA_LIST_FILE points at its absolute path."""
    _common, fw = _d09()._mods()
    path = Path(tmp_path) / name
    text = json.dumps({"about": "invented list of a test", "hosts": list(hosts)}, indent=1, sort_keys=True)
    path.write_text(text + "\n", encoding="ascii")
    monkeypatch.setattr(fw, "SALLA_LIST_FILE", str(path), raising=False)
    return path


def _switches(monkeypatch, salla=None, listed=None):
    """The Salla switch and the list switch (None removes a switch)."""
    d09 = _d09()
    d09._set(monkeypatch, SALLA_FLAG, salla)
    d09._set(monkeypatch, LIST_FLAG, listed)


def _main(monkeypatch, tmp_path, rows, routes, name):
    """One dry run of the walker's main on the D09 rig: (exit code, rig, report path)."""
    d09 = _d09()
    common, fw = d09._mods()
    rig = d09.Rig(monkeypatch, common, merchants=rows, routes=routes)
    rep = Path(tmp_path) / name
    code = d09._run(fw, ON, monkeypatch, ["--report", str(rep)])
    return code, rig, rep


def _load(path):
    """(the report's bytes, the parsed report)."""
    raw = Path(path).read_bytes()
    return raw, json.loads(raw.decode("utf-8"))


def _entries(report, host):
    """The report entries of ``host`` (a membership test, never a KeyError)."""
    return [h for h in report.get("hosts", []) if h.get("host") == host]


def _reason(report, host):
    found = _entries(report, host)
    return found[0].get("reason") if len(found) == 1 else None


def _hosts_of(picked):
    return [r.get("host") for r, _e in picked]


def _line_records(caplog, start):
    """The walker's records since ``start`` that carry the new line's word."""
    return [r for r in caplog.records[start:] if r.name == LOGGER and LINE_WORD in r.getMessage()]


def _names_scan(top, names):
    """Repository-relative paths of the .py files under ``top`` whose text holds one of ``names``."""
    hits = []
    for path in sorted((ROOT / top).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(n in text for n in names):
            hits.append(path.relative_to(ROOT).as_posix())
    return hits


# ---------------------------------------------------------------------------
# RED rows (fail at base on their own assertion)
# ---------------------------------------------------------------------------

def test_shops_6_r01_list_file_frozen(monkeypatch):
    _belt(monkeypatch)
    assert LIST_PATH.is_file(), "R01: %s is missing" % LIST_REL
    raw = _blob_bytes(LIST_PATH)
    assert all(b < 128 for b in raw), "R01: the list file is not ASCII"
    assert b"\r" not in raw, "R01: the list file holds a CR"
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), "R01: the list file does not end with one newline"
    obj = json.loads(raw.decode("ascii"))
    frozen = (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    same = raw == frozen
    assert same, "R01: the list file is not in its frozen form"
    keys = sorted(obj) if isinstance(obj, dict) else None
    assert keys == ["about", "hosts"], "R01: the keys are %s, want about and hosts" % (keys,)
    about = obj["about"]
    assert isinstance(about, str) and about.strip(), "R01: about is not a text"
    folded = about.lower()
    named = sum(1 for d in {_domain(r) for r in _catalogue()} if d and d in folded)
    assert named == 0, "R01: the about text names %d catalogue hosts" % named
    hosts = obj["hosts"]
    count = len(hosts) if isinstance(hosts, list) else -1
    ok = hosts == sorted(list(TWELVE.values()) + list(SHOPS7_TWO.values()))
    assert ok, "R01: hosts are not the 14 hosts sorted (%d entries)" % count


def test_shops_6_r02_entries_are_the_twelve_rows(monkeypatch):
    _belt(monkeypatch)
    hosts = _committed_hosts()
    cat = _catalogue()
    for n in sorted(TWELVE):
        ok = _domain(cat[n]) == TWELVE[n]
        assert ok, "R02: TWELVE[%d] is not that row's host" % n
    rows_of = {}
    for i, obj in enumerate(cat):
        rows_of.setdefault(_domain(obj), []).append(i)
    for pos, host in enumerate(hosts):
        idx = rows_of.get(host, []) if isinstance(host, str) else []
        assert len(idx) == 1, "R02: entry %d is not the host of exactly one catalogue row" % pos
        n = idx[0]
        one_of = n in TWELVE or n in SHOPS7_TWO
        assert one_of, "R02: entry %d is the host of row %d, not one of the 14" % (pos, n)
        r = cat[n]
        cats = r.get("categories")
        want = "live" if n in TWELVE else "provider-test-candidate"
        assert r.get("status") == want, "R02: row %d is not %s" % (n, want)
        plain = n in TWELVE or (r.get("tier"), r.get("mechanism")) == ("gcc", "")
        assert plain, "R02: row %d is not a plain gcc row" % n
        assert (r.get("mechanism") or "") in ("", "salla_api"), "R02: row %d carries another mechanism" % n
        assert isinstance(cats, list) and "fragrances" in cats, "R02: row %d has no fragrances" % n
        assert r.get("is_render_only") is not True, "R02: row %d is render-only" % n
        assert r.get("is_shopify") is not True, "R02: row %d is a Shopify row" % n
    listed = {h for h in hosts if isinstance(h, str)}
    same = listed == set(TWELVE.values()) | set(SHOPS7_TWO.values())
    assert same, "R02: the listed set is not the 14 rows' hosts (%d listed)" % len(listed)


def test_shops_6_r03_listed_rows_take_the_salla_view(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    _switches(monkeypatch, salla=ON, listed=ON)
    plain, api = _row(PLAIN), _row(API, mechanism="salla_api")
    forms = {"woo": _row(FORMS["woo"], mechanism="woo_store_json"),
             "is_shopify": _row(FORMS["is_shopify"], is_shopify=True),
             "literal": _row(FORMS["literal"], origin="literal"),
             "electronics": _row(FORMS["electronics"], categories=["electronics"]),
             "render_only": _row(FORMS["render_only"], is_render_only=True),
             "salla_pages": _row(FORMS["salla_pages"], mechanism="salla_pages")}
    rows = [plain, api] + list(forms.values())
    _list(monkeypatch, tmp_path, [r["host"] for r in rows])
    before = copy.deepcopy(rows)
    picked = fw.select_hosts(rows)
    by_host = {}
    for prow, entry in picked:
        by_host.setdefault(prow.get("host"), []).append((prow, entry))
    for row, stored_mech in ((plain, ""), (api, "salla_api")):
        host = row["host"]
        got = by_host.get(host, [])
        assert len(got) == 1, "R03: %s picked %d times" % (host, len(got))
        prow, entry = got[0]
        mech = entry.get("mechanism")
        assert mech == "salla_pages", "R03: %s picked with mechanism %r" % (host, mech)
        assert prow.get("country") == "SA", "R03: %s picked with country %r" % (host, prow.get("country"))
        assert entry is not row["registry"][0], "R03: %s picked with its stored entry, not a copy" % host
        kept = row["registry"][0].get("mechanism")
        assert kept == stored_mech, "R03: the stored entry of %s now says %r" % (host, kept)
    for label, row in forms.items():
        got = by_host.get(row["host"], [])
        if label in ("woo", "salla_pages"):
            assert len(got) == 1, "R03: form %s picked %d times" % (label, len(got))
            own = got[0][1] is row["registry"][0]
            assert own, "R03: form %s picked through a view" % label
        else:
            assert len(got) == 0, "R03: form %s picked %d times" % (label, len(got))
    same = rows == before
    assert same, "R03: select_hosts changed a stored row or entry"


def test_shops_6_r04_dry_walk_of_a_listed_row(monkeypatch, tmp_path):
    _belt(monkeypatch)
    rs = _rs()
    _switches(monkeypatch, salla=ON, listed=ON)
    _list(monkeypatch, tmp_path, [rs.HOST])
    code, rig, path = _main(monkeypatch, tmp_path, [_row(rs.HOST)], rs.routes(), "r04.json")
    assert code == 0, "R04: main did not return 0"
    _raw, rep = _load(path)
    assert rig.urls() == rs.EXPECTED_URLS, "R04: requests %s" % [rs._path(u) for u in rig.urls()]
    found = _entries(rep, rs.HOST)
    assert len(found) == 1, "R04: %d report entries for the listed host" % len(found)
    h = found[0]
    assert h.get("reason") == "ok", "R04: reason %s" % h.get("reason")
    c = h.get("counts") or {}
    dry = (c.get("dry_products"), c.get("dry_variants"), c.get("dry_offers"))
    assert dry == (1, 1, 2), "R04: dry products, variants, offers %s" % (dry,)
    written = {t: len(rig.client.rows(t)) for t in rs.KB_TABLES}
    assert not any(written.values()), "R04: rows written %s" % written


def test_shops_6_r05_base_gates_hold_for_listed_rows(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    _switches(monkeypatch, salla=ON, listed=ON)
    no_terms = _row(NO_TERMS, tos=None)
    candidate = _row(CANDIDATE)
    candidate["status"] = "candidate"
    no_record = _row(NO_RECORD)
    no_record["robots"] = None
    no_currency = _row(NO_CURRENCY, currency=None)
    rows = [no_terms, candidate, no_record, no_currency]
    _list(monkeypatch, tmp_path, [r["host"] for r in rows])
    picked = CANDIDATE in _hosts_of(fw.select_hosts(rows))
    assert not picked, "R05: the candidate row was picked"
    code, rig, path = _main(monkeypatch, tmp_path, rows, {}, "r05.json")
    assert code == 0, "R05: main did not return 0"
    _raw, rep = _load(path)
    for host, want in ((NO_TERMS, "tos"), (NO_RECORD, "no_record"), (NO_CURRENCY, "currency_unknown")):
        reason = _reason(rep, host)
        assert reason == want, "R05: %s ended %s, want %s" % (host, reason, want)
    n = len(_entries(rep, CANDIDATE))
    assert n == 0, "R05: the candidate row has %d report entries" % n
    n = len(rig.fetches)
    assert n == 0, "R05: %d requests" % n


def test_shops_6_r06_one_info_line_with_loaded_and_pinned(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    rs = _rs()
    d09 = _d09()
    _common, fw = d09._mods()
    pinned = _pinned(fw)
    prefix = d09._attr(fw, "PREFIX")
    caplog.set_level(logging.INFO, logger=LOGGER)
    _switches(monkeypatch, salla=ON, listed=ON)
    _list(monkeypatch, tmp_path, [rs.HOST])
    start = len(caplog.records)
    code, _rig, path = _main(monkeypatch, tmp_path, [_row(rs.HOST)], rs.routes(), "r06.json")
    assert code == 0, "R06: main did not return 0"
    recs = _line_records(caplog, start)
    n = len(recs)
    assert n == 1, "R06: %d salla_list records in one run with both switches on, want 1" % n
    rec = recs[0]
    assert rec.levelno == logging.INFO, "R06: the salla_list record is not INFO"
    want = "%s salla_list loaded=%d pinned=%d picked=%d" % (prefix, 1, pinned, 1)
    assert rec.getMessage() == want, "R06: the salla_list line differs (loaded 1, pinned %d, picked 1)" % pinned
    args = rec.args
    ints = isinstance(args, tuple) and len(args) == 4 and all(type(a) is int for a in args[1:])
    assert ints and args[0] == prefix, "R06: the line's arguments are not the prefix and three ints"
    _raw, rep = _load(path)
    reason = _reason(rep, rs.HOST)
    assert reason == "ok", "R06: loaded 1 against pinned %d changed the walk (reason %s)" % (pinned, reason)
    d09._set(monkeypatch, LIST_FLAG, None)
    start = len(caplog.records)
    fw.select_hosts([_row(rs.HOST)])
    n = len(_line_records(caplog, start))
    assert n == 0, "R06: %d salla_list records with the list switch unset" % n
    calls = [c for f, c in _hra()._logger_calls()
             if isinstance(f, ast.Constant) and isinstance(f.value, str) and LINE_WORD in f.value]
    n = len(calls)
    assert n == 1, "R06: %d logger calls of the walker carry salla_list, want 1" % n
    directives = set(re.findall(r"%.", calls[0].args[0].value.replace("%%", "")))
    assert directives <= {"%s", "%d"}, "R06: the line's format holds another directive"
    assert not calls[0].keywords, "R06: the salla_list call passes keywords"


def test_shops_6_r07_watch_pattern(monkeypatch):
    _belt(monkeypatch)
    cfg = json.loads(DEPLOY.read_text(encoding="utf-8"))
    pats = cfg["build"]["watchPatterns"]
    assert LIST_REL in pats, "R07: the list file is not watched"
    assert pats.count(LIST_REL) == 1, "R07: the list file's pattern stands more than once"
    at = pats.index(LIST_REL)
    after_side = SIDE_PATTERN in pats and pats.index(SIDE_PATTERN) + 1 == at
    assert after_side, "R07: the list file's pattern is not directly after the side file's"
    kept = [p for p in pats if p in ORIGINAL_PATTERNS]
    assert kept == ORIGINAL_PATTERNS, "R07: the original patterns changed order"
    order = pats.index(ZID_PATTERN) < pats.index(CLEANER_PATTERN) < pats.index("railway.feedwalker.json")
    assert order, "R07: the cleaner's pattern is not after the Zid reader and before the deploy file"


def test_shops_6_r08_seed_selection_with_both_switches(monkeypatch):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    seed = d09._seed_rows()
    for salla in (ON, APPLY):
        _switches(monkeypatch, salla=salla, listed=ON)
        picked = fw.select_hosts(seed)
        n = len(picked)
        assert n == SEED_ON, "R08: Salla switch %s: %d hosts picked, want %d" % (salla, n, SEED_ON)
        for idx in sorted(TWELVE):
            mechs = [e.get("mechanism") for r, e in picked if r.get("host") == TWELVE[idx]]
            assert mechs == ["salla_pages"], "R08: Salla switch %s: row %d picked as %s" % (salla, idx, mechs)
        readers = set(fw.READERS) | set(fw.extra_mechanisms_on())
        without = sum(1 for _r, e in picked if e.get("mechanism") not in readers)
        assert without == NO_READER_ON, "R08: Salla switch %s: %d picked hosts without a reader, want %d" % (
            salla, without, NO_READER_ON)


def test_shops_6_r09_committed_count_is_the_constant(monkeypatch):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    n = len(_committed_hosts())
    pinned = _pinned(fw)
    assert n == pinned, "R09: the committed list holds %d entries, the walker pins %d" % (n, pinned)


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_shops_6_c01_switch_off_selection_identical(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()

    def _raise():
        raise AssertionError("C01: the list's loader was called with the list switch off")

    monkeypatch.setattr(fw, "salla_list_hosts", _raise, raising=False)
    _list(monkeypatch, tmp_path, [PLAIN])
    seed = d09._seed_rows()
    plain = _row(PLAIN)
    for salla in (None, ON, APPLY):
        _switches(monkeypatch, salla=salla, listed=None)
        base = fw.select_hosts(seed)
        for value in d09.OFF_SPELLINGS:
            d09._set(monkeypatch, LIST_FLAG, value)
            got = fw.select_hosts(seed + [plain])
            hosts = _hosts_of(got)
            picked = PLAIN in hosts
            assert not picked, "C01: Salla %r, list %r: the invented row was picked" % (salla, value)
            same = got == base
            assert same, "C01: Salla %r, list %r: the selection changed" % (salla, value)
            n = len(hosts)
            assert n == SEED_OFF, "C01: Salla %r, list %r: %d hosts" % (salla, value, n)
            digest = hashlib.sha256("\n".join(hosts).encode("ascii")).hexdigest()
            assert digest == d09.FEED_HOSTS_SHA256, "C01: Salla %r, list %r: the host list changed" % (salla, value)


def test_shops_6_c02_list_holds_no_other_row(monkeypatch):
    _belt(monkeypatch)
    listed = {h.strip().lower() for h in _committed_or_empty() if isinstance(h, str)}
    cat = _catalogue()
    for n in HELD_OUT:
        hit = _domain(cat[n]) in listed
        assert not hit, "C02: row %d (held out by the relay) is listed" % n
    for n in DEAD_SALLA:
        hit = _domain(cat[n]) in listed
        assert not hit, "C02: dead Salla row %d is listed" % n
    side = json.loads(SIDE_PATH.read_text(encoding="utf-8")).get("hosts") or {}
    shared = len(listed & {str(h).strip().lower() for h in side})
    assert shared == 0, "C02: %d hosts of the Shopify side file are listed" % shared
    others = len(listed - set(TWELVE.values()) - set(SHOPS7_TWO.values()))
    assert others == 0, "C02: %d listed hosts are not hosts of the 14 rows" % others


def test_shops_6_c03_salla_switch_off_list_inert(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    _list(monkeypatch, tmp_path, [PLAIN, API])
    for i, value in enumerate(d09.OFF_SPELLINGS):
        _switches(monkeypatch, salla=value, listed=ON)
        plain, api = _row(PLAIN), _row(API, mechanism="salla_api")
        picked = fw.select_hosts([plain, api])
        assert PLAIN not in _hosts_of(picked), "C03: Salla %r: the listed plain row was picked" % (value,)
        mine = [e for r, e in picked if r.get("host") == API]
        own = len(mine) == 1 and mine[0] is api["registry"][0]
        assert own, "C03: Salla %r: the listed salla_api row lost its own entry" % (value,)
        code, rig, path = _main(monkeypatch, tmp_path, [plain, api], {}, "c03_%d.json" % i)
        assert code == 0, "C03: Salla %r: main did not return 0" % (value,)
        _raw, rep = _load(path)
        reason = _reason(rep, API)
        assert reason == "no_reader", "C03: Salla %r: the salla_api row ended %s" % (value, reason)
        n = len(_entries(rep, PLAIN))
        assert n == 0, "C03: Salla %r: the plain row has %d report entries" % (value, n)
        n = len(rig.fetches)
        assert n == 0, "C03: Salla %r: %d requests" % (value, n)


def test_shops_6_c04_unlisted_salla_api_still_no_reader(monkeypatch, tmp_path):
    _belt(monkeypatch)
    monkeypatch.delitem(sys.modules, READER_MODULE, raising=False)
    _list(monkeypatch, tmp_path, [ABSENT])
    first = None
    for i, salla in enumerate((None, ON, APPLY)):
        _switches(monkeypatch, salla=salla, listed=ON)
        code, rig, path = _main(monkeypatch, tmp_path, [_row(UNLISTED, mechanism="salla_api")], {},
                                "c04_%d.json" % i)
        assert code == 0, "C04: Salla %r: main did not return 0" % (salla,)
        raw, rep = _load(path)
        found = _entries(rep, UNLISTED)
        assert len(found) == 1, "C04: Salla %r: %d report entries" % (salla, len(found))
        h = found[0]
        assert h.get("reason") == "no_reader", "C04: Salla %r: reason %s" % (salla, h.get("reason"))
        assert h.get("pages") == 0, "C04: Salla %r: pages %s" % (salla, h.get("pages"))
        dry = [k for k in (h.get("counts") or {}) if k.startswith("dry_")]
        assert dry == [], "C04: Salla %r: dry counts %s" % (salla, dry)
        assert rig.fetches == [], "C04: Salla %r: %d requests" % (salla, len(rig.fetches))
        if first is None:
            first = raw
        assert raw == first, "C04: Salla %r: the report bytes differ from the switch-unset run" % (salla,)
        assert READER_MODULE not in sys.modules, "C04: Salla %r imported the reader module" % (salla,)


def test_shops_6_c05_list_fails_closed(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    rows = d09._seed_rows() + [_row(PLAIN), _row(API, mechanism="salla_api")]
    _switches(monkeypatch, salla=ON, listed=None)
    base = fw.select_hosts(rows)
    cases = (("missing", None),
             ("not_json", "{not json"),
             ("hosts_object", json.dumps({"hosts": {PLAIN: "SA", API: "SA"}})),
             ("only_non_strings", json.dumps({"hosts": [784, None, [PLAIN], {"host": API}]})),
             ("empty_list", json.dumps({"hosts": []})))
    _switches(monkeypatch, salla=ON, listed=ON)
    for label, raw in cases:
        path = Path(tmp_path) / ("salla_list_%s.json" % label)
        if raw is not None:
            path.write_text(raw, encoding="ascii")
        monkeypatch.setattr(fw, "SALLA_LIST_FILE", str(path), raising=False)
        got = fw.select_hosts(rows)
        picked = PLAIN in _hosts_of(got)
        assert not picked, "C05: case %s: the invented plain row was picked" % label
        same = got == base
        assert same, "C05: case %s: the selection differs from the one with the list switch unset" % label


def test_shops_6_c06_no_live_path_change(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    seed = d09._seed_rows()
    plain, api = _row(PLAIN), _row(API, mechanism="salla_api")
    _list(monkeypatch, tmp_path, [PLAIN, API])
    for salla in (None, ON, APPLY):
        _switches(monkeypatch, salla=salla, listed=ON)
        rows = seed + [plain, api]
        before = copy.deepcopy(rows)
        fw.select_hosts(rows)
        changed = sum(1 for a, b in zip(rows, before) if a != b) + abs(len(rows) - len(before))
        assert changed == 0, "C06: Salla %r: select_hosts changed %d stored rows" % (salla, changed)
    cat = _catalogue()
    canon = "\n".join(json.dumps(cat[n], sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                      for n in sorted(TWELVE))
    digest = hashlib.sha256(canon.encode("ascii")).hexdigest()
    assert digest == ROWS_SHA, "C06: the 12 rows' catalogue objects changed"
    names = ("salla_reader_list", LIST_FLAG)
    app_hits = _names_scan("app", names)
    assert app_hits == [], "C06: app files that name the list file or the switch: %s" % app_hits
    script_hits = _names_scan("scripts", names)
    allowed = set(script_hits) <= {"scripts/cron_feed_walker.py"}
    assert allowed, "C06: scripts that name the list file or the switch: %s" % script_hits


def test_shops_6_c07_reader_only_views_unchanged(monkeypatch):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    seed = d09._seed_rows()
    stored = {id(r) for r in seed}
    d09._set(monkeypatch, RO_FLAG, ON)

    def _views():
        return sorted((r.get("host"), r.get("country"), e.get("mechanism"))
                      for r, e in fw.select_hosts(seed) if id(r) not in stored)

    _switches(monkeypatch, salla=None, listed=None)
    off = _views()
    _switches(monkeypatch, salla=ON, listed=ON)
    on = _views()
    n_off, n_on = len(off), len(on)
    assert n_off > 0, "C07: no reader-only view over the seed"
    same = on == off
    assert same, "C07: the reader-only views differ with both Salla switches on (%d / %d)" % (n_on, n_off)


def test_shops_6_c08_switch_off_run_bytes(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    d09 = _d09()
    common, fw = d09._mods()
    d09._set(monkeypatch, SALLA_FLAG, ON)
    d09._set(monkeypatch, LIST_FLAG, None)
    _list(monkeypatch, tmp_path, [PLAIN])
    seed = d09._seed_rows()
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig_b = d09.Rig(monkeypatch, common, merchants=seed)
    rep_b = Path(tmp_path) / "c08_seed.json"
    code = d09._run(fw, ON, monkeypatch, ["--report", str(rep_b)])
    assert code == 0, "C08: the seed run did not return 0"
    logs_b = [r.getMessage() for r in caplog.records[start:] if r.name == LOGGER]
    urls_b = rig_b.urls()
    bytes_b = rep_b.read_bytes()
    for i, value in enumerate(d09.OFF_SPELLINGS):
        d09._set(monkeypatch, LIST_FLAG, value)
        start = len(caplog.records)
        rig_a = d09.Rig(monkeypatch, common, merchants=seed + [_row(PLAIN)])
        rep_a = Path(tmp_path) / ("c08_%d.json" % i)
        code = d09._run(fw, ON, monkeypatch, ["--report", str(rep_a)])
        assert code == 0, "C08: list %r: the run did not return 0" % (value,)
        logs_a = [r.getMessage() for r in caplog.records[start:] if r.name == LOGGER]
        urls_a = rig_a.urls()
        same_report = rep_a.read_bytes() == bytes_b
        assert same_report, "C08: list %r: the two report files differ" % (value,)
        same_urls = urls_a == urls_b
        assert same_urls, "C08: list %r: the fetched URL lists differ (%d / %d)" % (value, len(urls_a), len(urls_b))
        same_logs = logs_a == logs_b
        assert same_logs, "C08: list %r: the walker's log lines differ (%d / %d)" % (value, len(logs_a), len(logs_b))
        n = sum(1 for u in urls_a if PLAIN in u)
        assert n == 0, "C08: list %r: %d URLs of the invented host were fetched" % (value, n)
