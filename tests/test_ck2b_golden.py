"""CK2b part one: rows g01 and g02 of SPEC_CK2b section 5 (the golden titles and R1b's invented pairs).

Both rows read the existing files tests/data/golden_identity_r1a.json and tests/data/r1b_invented_pairs.json
and change neither. This source holds ids, indexes and verdict words only, never a title, a brand or a
host; a failure names indexes, pair ids, verdict words and counts. The module is imported inside each row
through _kp() (CK2a's LW1), so the file collects at the base and both rows fail there on that AssertionError.

g01's verdict words are those of SPEC_CK2b section 12, Finding 7 (the writer's model): COPY when the title
side is marked; NONE when a side has no key; SAME for equal keys; PREFIX for an equal house and core with
the concentration and the audience each equal or "-" on one side; else DIFF. g01 also asserts the PROBE's
split of the match titles (4 SAME, 1 PREFIX), from its own tally, so its own mutant turns it red.
"""
import importlib
import importlib.util
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = "app.services.kb_parse"
GOLDEN = ROOT / "tests" / "data" / "golden_identity_r1a.json"
R1B = ROOT / "tests" / "data" / "r1b_invented_pairs.json"
#: the golden titles with the reason oil_or_clone, numbered 1 to 66 in file order
CLONES = [10, 11, 64, 65, 66]
#: g01: the PROBE's split of the five match titles (SAME, PREFIX)
MATCH_SPLIT = (4, 1)
#: g02: R1b's verdicts under the new key (every other pair: other_key)
R1B_WANT = {"i-01": "same_key", "i-02": "same_key", "i-08": "same_key", "i-15": "same_key", "i-16": "same_key",
            "i-17": "no_key", "i-18": "no_key"}


def _kp():
    """The module, imported inside the row (LW1): a missing module is an AssertionError naming it;
    every other error goes through."""
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "app/services/kb_parse.py is missing (CK2b not built)"
    return importlib.import_module(MODULE)


def _clean(monkeypatch):
    """Every ENABLE_* variable removed for this row (monkeypatch restores them after it)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _verdict(kp, typed, side):
    """The verdict word of SPEC_CK2b section 12, Finding 7, for a typed name and a title side."""
    if side.ok and side.copy_signal is not None:
        return "COPY"
    k_typed, k_side = kp.store_product_key(typed), kp.store_product_key(side)
    if k_typed is None or k_side is None:
        return "NONE"
    if k_typed == k_side:
        return "SAME"
    if (typed.house_key == side.house_key and typed.name_core == side.name_core
            and (typed.concentration == side.concentration or None in (typed.concentration, side.concentration))
            and (typed.audience == side.audience or None in (typed.audience, side.audience))):
        return "PREFIX"
    return "DIFF"


def test_ck2b_g01_golden_titles(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    n, bad, clones, tally = 0, [], [], {}
    for entry in data["entries"]:
        house = entry["identity"]["house"]
        typed = kp.parse_listing(house, entry["typed"])
        for title in entry.get("titles") or []:
            n += 1
            side = kp.parse_listing(title.get("vendor") or house, title["text"])
            word = _verdict(kp, typed, side)
            label = title["verdict"]
            tally[label + " " + word] = tally.get(label + " " + word, 0) + 1
            if label == "match" and word not in ("SAME", "PREFIX"):
                bad.append("%d match %s" % (n, word))
            if label == "refuse" and word not in ("DIFF", "COPY", "NONE"):
                bad.append("%d refuse %s" % (n, word))
            if "oil_or_clone" in (title.get("reasons") or []):
                clones.append(n)
                if not (word == "COPY" and side.copy_signal == "maker" and side.copy_maker):
                    bad.append("%d clone %s" % (n, word))
    assert n == 66, "g01: %d golden titles, not 66" % n
    assert bad == [], "g01: titles against their label: %s (tally %s)" % (bad, sorted(tally.items()))
    assert clones == CLONES, "g01: the oil_or_clone titles are %s" % clones
    split = (tally.get("match SAME", 0), tally.get("match PREFIX", 0))
    assert split == MATCH_SPLIT, "g01: the match titles split SAME %d, PREFIX %d, not 4 and 1" % split


def test_ck2b_g02_r1b_invented_pairs(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    data = json.loads(R1B.read_text(encoding="utf-8"))
    pairs = data["pairs"]
    n_pairs = len(pairs)
    assert n_pairs == 20, "g02: R1b holds %d pairs, not 20" % n_pairs
    got, wrong = {}, []
    for pair in pairs:
        keys = [kp.store_product_key(kp.parse_listing(pair[s]["brand"], pair[s]["title"])) for s in ("a", "b")]
        word = "no_key" if None in keys else ("same_key" if keys[0] == keys[1] else "other_key")
        got[pair["id"]] = word
        if word != R1B_WANT.get(pair["id"], "other_key"):
            wrong.append("%s %s" % (pair["id"], word))
        if pair["label"] == "different" and word == "same_key":
            wrong.append("%s labelled different is same_key" % pair["id"])
    assert wrong == [], "g02: %s" % wrong
    assert sorted(i for i, w in got.items() if w == "same_key") == ["i-01", "i-02", "i-08", "i-15", "i-16"], \
        "g02: the same_key pairs"
