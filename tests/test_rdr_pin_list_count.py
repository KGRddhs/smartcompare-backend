"""RDR-PIN: the walker pins the reader-only list's entry count, so a list change rebuilds the reader job
(2 RED rows, 2 CONTROL rows).

The reader job's live build trigger watches scripts/cron_feed_walker.py, scripts/kb_seed_common.py and
railway.feedwalker.json only, so a change to data/shopify_reader_only.json alone never rebuilds the job.
The walker now holds READER_ONLY_ENTRIES, the list's entry count as committed: a unit that adds or drops
an entry must change that number in the same commit (R01 fails otherwise), and the walker's change
rebuilds the job. With ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY on, the walker writes one INFO line per run
where the list is loaded, with the loaded count beside the constant. Log only: a difference changes
nothing else. With the switch off the list is never loaded or read and there is no line.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and after the build, each with
a named mutation of the walker that turns it red):
  R01  the committed list's entry count (the keys of its "hosts" object, counted by the rule of
       tests/test_shops_2_reader_only.py's r01) equals the walker's READER_ONLY_ENTRIES;
  R02  with the switch on, one full run writes exactly one INFO record
       "[FEED_WALKER] reader_list loaded=<n> pinned=<READER_ONLY_ENTRIES>" (the prefix and two ints; n =
       the hosts loaded from the list), the invented host is still walked although the two counts
       differ, and the walker holds exactly one logger call for the line (constant format, %s / %d only,
       no keyword);
  C01  with the switch unset or off in any spelling, a full run writes no reader_list record;
  C02  with the switch unset or off in any spelling, a full run never calls the list's loader and never
       reads the list file.

Rules of this file. Each test removes every ENABLE_* variable and every knob first (the HR-a belt) and
sets the switches it needs itself, through the D09 helper. Hermetic: the walker runs on the D09 rig (fake
fetch, SSRF validator, sleep, clock and in-memory client) with the SHOPS-2 helpers (their invented row
under the reserved name example.test, its routes, and a tmp list that names it); no test opens a socket.
The module imports the standard library only: the repository's modules and the precedent test modules
are imported inside the rows. A missing constant is caught inside a row and asserted, so the file
collects at base. A failure message names a row, a count or a spelling, never a host of the committed
list. Byte-level reads of repository files go through ``_blob_bytes`` (CRLF folded to LF only on a
Windows checkout).
"""
import ast
import importlib
import json
import logging
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDE_PATH = ROOT / "data" / "shopify_reader_only.json"
FLAG = "ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY"
#: the house idiom's word for on (for ENABLE_FEED_WALKER it is the DRY mode), as in
#: tests/test_shops_5_reader_only_rows.py
SWITCH_ON = "true"
#: the walker's logger (scripts/cron_feed_walker.py: logging.getLogger("cron_feed_walker"))
LOGGER = "cron_feed_walker"
#: the word of the new line (it holds no "reader_only", so SHOPS-2's r09 still sees one such record)
LINE_WORD = "reader_list"


# ---------------------------------------------------------------------------
# the precedent modules (imported when a row needs them) and the belt
# ---------------------------------------------------------------------------

def _hra():
    """The HR-a rows' module (its belt removes every ENABLE_* variable and every knob)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _d09():
    """The D09 rig module (fake fetch, clock, client and seed; ``_set`` sets or removes a switch)."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _s2():
    """The SHOPS-2 rows' module (the invented reader-only row, its routes, the tmp list, the walk)."""
    return importlib.import_module("tests.test_shops_2_reader_only")


def _belt(monkeypatch):
    """The HR-a belt: every ENABLE_* variable and every knob removed first."""
    _hra()._clean_env(monkeypatch)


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


def _committed_count():
    """The committed list's entry count by the rule of tests/test_shops_2_reader_only.py's r01: the
    file's bytes, its ASCII text parsed as JSON, the "hosts" object, its number of keys."""
    assert SIDE_PATH.is_file(), "the reader-only list is missing"
    raw = _blob_bytes(SIDE_PATH)
    obj = json.loads(raw.decode("ascii"))
    assert isinstance(obj, dict) and "hosts" in obj, "the reader-only list has no hosts object"
    hosts = obj["hosts"]
    assert isinstance(hosts, dict), "the reader-only list's hosts is not an object"
    return len(hosts)


def _pinned(fw):
    """The walker's READER_ONLY_ENTRIES; a missing or non-int constant is an AssertionError."""
    pinned = getattr(fw, "READER_ONLY_ENTRIES", None)
    assert type(pinned) is int, "the walker holds no int READER_ONLY_ENTRIES"
    return pinned


def _pin_records(caplog, start):
    """The walker's records since ``start`` that carry the new line's word."""
    return [r for r in caplog.records[start:] if r.name == LOGGER and LINE_WORD in r.getMessage()]


def _off_run(monkeypatch, tmp_path, value, tag):
    """One full dry run with the reader-only switch at ``value`` (removed when None): the walker's list
    points at a tmp file that names the invented host, and the D09 rig holds the invented row.
    Returns the tmp list's path."""
    d09, s2 = _d09(), _s2()
    common, fw = d09._mods()
    d09._set(monkeypatch, FLAG, value)
    side = s2._side(monkeypatch, tmp_path, {s2.RO_HOST: "AE"}, name=tag + "_list.json")
    d09.Rig(monkeypatch, common, merchants=[s2._ro_row()], routes=s2._ro_routes())
    rep = Path(tmp_path) / (tag + ".json")
    code = d09._run(fw, SWITCH_ON, monkeypatch, ["--report", str(rep)])
    assert code == 0, "%s: main did not return 0" % tag
    return Path(side)


# ---------------------------------------------------------------------------
# RED rows (fail at base on their own assertion)
# ---------------------------------------------------------------------------

def test_rdr_pin_r01_committed_count_is_the_constant(monkeypatch):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    n = _committed_count()
    pinned = _pinned(fw)
    assert n == pinned, "R01: the committed list holds %d entries, the walker pins %d" % (n, pinned)


def test_rdr_pin_r02_one_line_per_run_with_the_switch_on(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    d09, s2 = _d09(), _s2()
    _common, fw = d09._mods()
    pinned = _pinned(fw)
    prefix = d09._attr(fw, "PREFIX")
    caplog.set_level(logging.INFO, logger=LOGGER)
    start = len(caplog.records)
    _rig, rep = s2._walk(monkeypatch, tmp_path, [s2._ro_row()], s2._ro_routes(), name="r02.json")
    recs = _pin_records(caplog, start)
    n = len(recs)
    assert n == 1, "R02: %d reader_list records in one run with the switch on, want 1" % n
    rec = recs[0]
    assert rec.levelno == logging.INFO, "R02: the reader_list record is not INFO"
    want = "%s reader_list loaded=%d pinned=%d" % (prefix, 1, pinned)
    assert rec.getMessage() == want, "R02: the reader_list line differs (loaded 1, pinned %d)" % pinned
    args = rec.args
    ints = isinstance(args, tuple) and len(args) == 3 and all(type(a) is int for a in args[1:])
    assert ints and args[0] == prefix, "R02: the line's arguments are not the prefix and two ints"
    reason = s2._ro_entry(rep)["reason"]
    assert reason == "ok", "R02: loaded 1 against pinned %d changed the walk (reason %s)" % (pinned, reason)
    calls = [c for f, c in _hra()._logger_calls()
             if isinstance(f, ast.Constant) and isinstance(f.value, str) and (" %s " % LINE_WORD) in f.value]
    n = len(calls)
    assert n == 1, "R02: %d logger calls of the walker carry the reader_list line, want 1" % n
    directives = set(re.findall(r"%.", calls[0].args[0].value.replace("%%", "")))
    assert directives <= {"%s", "%d"}, "R02: the line's format holds another directive"
    assert not calls[0].keywords, "R02: the reader_list call passes keywords"


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_rdr_pin_c01_switch_off_writes_no_line(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    caplog.set_level(logging.INFO, logger=LOGGER)
    for i, value in enumerate(_d09().OFF_SPELLINGS):
        start = len(caplog.records)
        _off_run(monkeypatch, tmp_path, value, "c01_%d" % i)
        n = len(_pin_records(caplog, start))
        assert n == 0, "C01: spelling %r: %d reader_list records" % (value, n)


def test_rdr_pin_c02_switch_off_never_loads_or_reads_the_list(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    loads = []

    def _loader():
        loads.append(1)
        raise AssertionError("C02: the list's loader was called with the switch off")

    monkeypatch.setattr(fw, "reader_only_hosts", _loader)
    reads = []
    real_read_text = Path.read_text

    def _read_text(self, *args, **kwargs):
        reads.append(Path(self).name)
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _read_text)
    for i, value in enumerate(_d09().OFF_SPELLINGS):
        side = _off_run(monkeypatch, tmp_path, value, "c02_%d" % i)
        assert not loads, "C02: spelling %r: the list's loader was called" % (value,)
        n = reads.count(side.name)
        assert n == 0, "C02: spelling %r: the list file was read %d times" % (value, n)
