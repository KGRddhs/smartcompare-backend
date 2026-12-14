"""WB2-FILE: the committed reviewed brand spellings file (data/feed_walker_brand_spellings.json) loads whole
through the walker's own loader and its entry count is the walker's pin.

ONE row (RED at base: the committed file is empty and the pin is 0, so the row fails on its own count
assertion). It loads the committed file with cron_feed_walker.brand_spellings over the walker's real known-house
set (cron_feed_walker._attr_houses, the repository's lexicon: the lexicon path knob is removed first) and asserts
that the file is not refused (reason None), that each spelling row's house folds (by the walker's own _fold) to a
known house or to a new house of the file, the exact count of spelling rows and of house rows, that every row of
both lists carries the ruling's review date, that every row was taken (no two rows share a fold), and that
BRAND_SPELLINGS_ENTRIES equals the file's entry count. A refused file resolves nothing, so this row is the guard
of every later data-only change to the file.

Rules of this file. The module imports the standard library only; the walker and the precedent belt are imported
inside the row (as tests/test_wb2_reader_brands.py does), so the file collects at base. Every environment change
is made through monkeypatch and ends with the row. No network, no database, no page. A failure message names a
count or a reason word, never a house or a term.
"""
import importlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "feed_walker_brand_spellings.json"
LEXICON_KNOB = "FRAGRANCE_LEXICON_PATH"
#: the reviewed rows of version 1 (ruling ORCH-WB2-B): spelling rows, house rows, and their sum (the pin)
SPELLING_ROWS = 23
HOUSE_ROWS = 78
ENTRIES = SPELLING_ROWS + HOUSE_ROWS
#: the review date every row of both lists carries (ruling ORCH-WB2-B)
REVIEWED = "2026-12-14"


def _blob_bytes(path):
    """The file's bytes as the repository stores them (LF line ends): CRLF folded to LF on a Windows checkout only."""
    raw = Path(path).read_bytes()
    if os.name == "nt":
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def test_wb2_file_committed_rows_load_whole_and_match_the_pin(monkeypatch):
    wb = importlib.import_module("tests.test_wb_woo_brand_attr")
    d09 = importlib.import_module("tests.test_s81_d09_feed_walker")
    wb._clean_env(monkeypatch)
    monkeypatch.delenv(LEXICON_KNOB, raising=False)
    _common, fw = d09._mods()

    assert DATA_PATH.is_file(), "the spellings file is missing"
    obj = json.loads(_blob_bytes(DATA_PATH).decode("utf-8"))
    lists = isinstance(obj, dict) and isinstance(obj.get("spellings"), list) and isinstance(obj.get("houses"), list)
    assert lists, "the spellings file has no spellings and houses lists"
    n_spellings, n_houses = len(obj["spellings"]), len(obj["houses"])

    loader = getattr(fw, "brand_spellings", None)
    known = getattr(fw, "_attr_houses", None)
    assert callable(loader) and callable(known), "the walker holds no brand_spellings or _attr_houses"
    fold = getattr(fw, "_fold", None)
    assert callable(fold), "the walker holds no _fold"
    houses = known()
    assert isinstance(houses, frozenset) and houses, "the known-house set is empty"
    spellings, new_houses, reason = loader(houses)
    assert reason is None, "the committed file is refused (%s)" % reason

    def _house_fold(row):
        house = row.get("house") if isinstance(row, dict) else None
        return fold(house) if isinstance(house, str) else None

    file_houses = {_house_fold(r) for r in obj["houses"]} - {None}
    unhoused = sum(1 for r in obj["spellings"] if _house_fold(r) not in houses and _house_fold(r) not in file_houses)
    assert unhoused == 0, "%d spelling rows name a house that is neither known nor a new house of the file" % unhoused

    assert n_spellings == SPELLING_ROWS, "the file holds %d spelling rows, want %d" % (n_spellings, SPELLING_ROWS)
    assert n_houses == HOUSE_ROWS, "the file holds %d house rows, want %d" % (n_houses, HOUSE_ROWS)
    undated = sum(1 for r in obj["spellings"] + obj["houses"] if not (isinstance(r, dict) and r.get("reviewed") == REVIEWED))
    assert undated == 0, "%d rows are not reviewed on the ruling's date" % undated
    taken = (len(spellings), len(new_houses))
    assert taken == (SPELLING_ROWS, HOUSE_ROWS), "the loader took %d spelling and %d house rows, want %d and %d" % (
        taken + (SPELLING_ROWS, HOUSE_ROWS))

    pinned = getattr(fw, "BRAND_SPELLINGS_ENTRIES", None)
    assert type(pinned) is int, "the walker holds no int BRAND_SPELLINGS_ENTRIES"
    assert pinned == n_spellings + n_houses == ENTRIES, "the walker pins %d, the file holds %d entries, want %d" % (
        pinned, n_spellings + n_houses, ENTRIES)
