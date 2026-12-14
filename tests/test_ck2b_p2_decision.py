"""CK2b part two, step P2-1: rows p01 to p12 of SPEC_CK2b-P2 section 9 (the dry run's --decision counts).

Every row imports scripts.kb_parse_dry_run INSIDE the test through _dry() (CK2a's LW1), as the part-one file
tests/test_ck2b_dry_run.py does: this file collects at the base and every RED row fails there on its own
AssertionError. A flag the script does not know yet makes its argument reader stop with exit code 2; _run turns
that stop into the exit code, so a RED row fails on its exit assertion. Each row builds its own invented export
in tmp_path (invented brands and names only: "Testhouse", "Testoil Works", "Ember Nine", "Quiet Harbour",
"Lantern Nine", "Lumen", the marker word "velquarin") and runs the script's main() in this process; a failure
names a row, a count or a kind, never an input text.
"""
import copy
import importlib
import importlib.util
import json
import os

SCRIPT = "scripts.kb_parse_dry_run"
MODULE = "app.services.kb_parse"
EN_DASH = "\U00002013"
ARABIC = "\U00000639\U00000637\U00000631"  # three Arabic letters
MARKER = "velquarin"                       # invented
TH = "Testhouse"                           # invented brand
#: part one's counts in their fixed order (tests/test_ck2b_dry_run.py, DRY_KEYS)
DRY_KEYS = (
    "products", "variants",
    "keyed", "refused_not_text", "refused_placeholder", "refused_non_latin_title", "refused_no_house",
    "refused_no_core", "refused_too_long", "refused_fault",
    "copy_waits", "copy_by_words", "copy_by_maker", "copy_doubt",
    "pack_bottle", "pack_tester", "pack_decant_sample", "pack_set", "pack_refill", "pack_oil", "pack_body",
    "pack_waits",
    "conc_stored_null", "conc_new_null", "conc_same", "conc_changed", "conc_conflict",
    "aud_men", "aud_women", "aud_unisex", "aud_unknown",
    "keys_distinct", "join_groups", "join_rows", "join_largest",
    "house_same", "house_changed", "house_alias_left", "split_brand_word",
    "size_decimal", "size_many",
    "name_display_changed", "brand_display_changed", "display_emptied", "display_over_bound",
    "text_with_lrm_rlm", "text_with_alm", "text_with_number_sign", "text_with_bidi_controls",
    "marked_with_arabic", "marked_without_arabic",
    "variants_keyed", "variants_waits", "variants_size_dash", "variants_orphan",
)
#: SPEC_CK2b-P2 8.2: the 23 decision counts in their fixed order
DECISION_KEYS = (
    "k2_brand_only", "k2_title_only", "k2_both",
    "conc_fill_stored", "conc_fill_conflict", "conc_stored_by_brand", "conc_stored_parfum_intense",
    "aud_fill_stored", "aud_stored_conflict",
    "dash_conc_prefix_mates", "dash_aud_prefix_mates",
    "join_groups_mixed_stored", "join_rows_mixed_stored",
    "line_word_alone", "line_word_alone_dash",
    "house_short_moves",
    "keys_distinct_fill", "join_groups_fill", "join_rows_fill",
    "keys_distinct_short", "join_groups_short", "join_rows_short", "short_groups_two_houses",
)
FLAG = "--decision"


def _dry():
    """The script, imported inside the row (LW1): a missing script is an AssertionError naming it;
    every other error goes through."""
    spec = importlib.util.find_spec(SCRIPT)
    assert spec is not None, "scripts/kb_parse_dry_run.py is missing (CK2b not built)"
    return importlib.import_module(SCRIPT)


def _kp():
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "app/services/kb_parse.py is missing (CK2b not built)"
    return importlib.import_module(MODULE)


def _clean(monkeypatch):
    """Every ENABLE_* variable removed for this row (monkeypatch restores them after it)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def _run(mod, capsys, *args):
    """main() in this process; a stop of the argument reader (SystemExit) gives its code as the exit."""
    try:
        rc = mod.main([str(a) for a in args])
    except SystemExit as stop:
        rc = stop.code
    out, err = capsys.readouterr()
    return rc, out, err


def _products(tag, rows):
    """[id, brand, name, stored concentration, stored audience] per row; a row is (brand, name) with an
    optional stored concentration and an optional stored audience after it."""
    out = []
    for i, row in enumerate(rows):
        conc = row[2] if len(row) > 2 else None
        aud = row[3] if len(row) > 3 else None
        out.append(["ck2b-%s-p%d" % (tag, i), row[0], row[1], conc, aud])
    return out


def _decide(mod, capsys, tmp_path, tag, products, variants=()):
    """The counts of one invented export run with the flag."""
    path = _write(tmp_path / ("%s.json" % tag), {"products": products, "variants": list(variants)})
    rc, out, err = _run(mod, capsys, path, FLAG)
    assert rc == 0 and err == "", "%s: exit %r or a message on stderr with the flag" % (tag, rc)
    counts = json.loads(out)
    assert isinstance(counts, dict), "%s: the output is no JSON object" % tag
    return counts


def _off(counts, want):
    return {k: counts.get(k) for k, v in want.items() if counts.get(k) != v}


def _alias_word(kp):
    """d01's helper (tests/test_ck2b_dry_run.py): the first alias row with a word that is no spelling alone."""
    for canonical, spellings in kp.ALIAS_TABLE:
        singles = {s[0] for s in spellings if len(s) == 1}
        for word in canonical.split("+"):
            if "&" not in word and word not in singles:
                return canonical, word
    raise AssertionError("no alias word in the module's table")


def test_ck2b_p01_flag_adds_the_decision_keys_in_order(monkeypatch, tmp_path, capsys):
    mod = _dry()
    kp = _kp()
    _clean(monkeypatch)
    canonical, word = _alias_word(kp)
    products = [
        ["fragrances|testhouse|ember-nine|EDP", TH, "Ember Nine EDP", "EDP", None],
        ["fragrances|testhouse|nine-ember|EDP", TH, "Ember Nine Eau de Parfum", "EDP", None],
        ["fragrances|testhouse|quiet-harbour-tester|EDT", TH, "Quiet Harbour EDT Tester", "EDT", None],
        ["fragrances|testhouse|ember-nine-copy|EDP", TH, "Ember Nine EDP" + EN_DASH + " by Testoil Works", None, None],
        ["fragrances|testhouse|harbour-ember|EDT", TH, "Harbour Ember for Men EDT", "EDT", "men"],
        ["fragrances|%s|lantern-nine|EDP" % canonical, TH + " " + word.title(), "Lantern Nine EDP", "EDP", None],
        ["fragrances|unknown|ember-nine|EDP", "Unknown", "Ember Nine EDP", None, None],
        ["fragrances|testhouse|arabic|-", TH, ARABIC + " EDP", None, None],
    ]
    variants = [["ck2b-p01-v1", products[0][0], 50], ["ck2b-p01-v2", products[1][0], 100],
                ["ck2b-p01-v3", products[4][0], None], ["ck2b-p01-v4", products[2][0], 50],
                ["ck2b-p01-v5", products[3][0], 30], ["ck2b-p01-v6", "fragrances|ghost|nothing|EDP", 50]]
    path = _write(tmp_path / "export.json", {"products": products, "variants": variants})
    rc, out, err = _run(mod, capsys, path)
    assert rc == 0 and err == "", "p01: exit %r or a message on stderr without the flag" % rc
    plain = json.loads(out)
    assert out == json.dumps(mod.count(products, variants)) + "\n", "p01: the output without the flag is not BASE's one JSON line"
    assert isinstance(plain, dict) and list(plain) == list(DRY_KEYS), "p01: without the flag the keys are not DRY_KEYS"
    rc, out, err = _run(mod, capsys, path, FLAG)
    assert rc == 0 and err == "", "p01: exit %r or a message on stderr with the flag" % rc
    full = json.loads(out)
    assert out == json.dumps(full) + "\n", "p01: with the flag the output is not one default JSON line"
    assert isinstance(full, dict) and list(full) == list(DRY_KEYS) + list(DECISION_KEYS), \
        "p01: with the flag the keys are not DRY_KEYS then DECISION_KEYS"
    assert all(type(v) is int for v in full.values()), "p01: a value that is not an int"
    moved = [k for k in DRY_KEYS if full[k] != plain[k]]
    assert moved == [], "p01: DRY_KEYS values differ from the run without the flag: %s" % moved
    assert tuple(getattr(mod, "DECISION_KEYS", ())) == DECISION_KEYS, "p01: the script's DECISION_KEYS differ from 8.2"


def test_ck2b_p02_k2_split_by_brand_and_title(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p02", [(TH, ARABIC + " Nine"), (ARABIC, "Ember Nine"), (ARABIC, ARABIC)])
    counts = _decide(mod, capsys, tmp_path, "p02", products)
    want = {"k2_title_only": 1, "k2_brand_only": 1, "k2_both": 1}
    assert _off(counts, want) == {}, "p02: counts off: %s" % _off(counts, want)


def test_ck2b_p03_stored_concentration_counts(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p03", [(TH, "Ember Nine", "EDP"), (TH, "Ember Nine EDT EDP", "EDP"),
                                 (TH, "Quiet Harbour", "Parfum Intense"), ("Testhouse Parfum", "Quiet Harbour", "Parfum")])
    counts = _decide(mod, capsys, tmp_path, "p03", products)
    want = {"conc_fill_stored": 2, "conc_fill_conflict": 1, "conc_stored_parfum_intense": 1, "conc_stored_by_brand": 1}
    assert _off(counts, want) == {}, "p03: counts off: %s" % _off(counts, want)


def test_ck2b_p04_stored_audience_counts(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p04", [(TH, "Ember Nine", None, "women"), (TH, "Ember Nine for Women", None, "men"),
                                 (TH, "Quiet Harbour", None, "ladies")])
    counts = _decide(mod, capsys, tmp_path, "p04", products)
    want = {"aud_fill_stored": 1, "aud_stored_conflict": 1}
    assert _off(counts, want) == {}, "p04: counts off: %s" % _off(counts, want)


def test_ck2b_p05_dash_rows_with_stated_prefix_mates(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p05", [(TH, "Ember Nine EDP"), (TH, "Ember Nine"), (TH, "Ember Nine for Men EDP"),
                                 (TH, "Quiet Harbour"), (TH, "Quiet Harbour")])
    counts = _decide(mod, capsys, tmp_path, "p05", products)
    want = {"dash_conc_prefix_mates": 1, "dash_aud_prefix_mates": 2}
    assert _off(counts, want) == {}, "p05: counts off: %s" % _off(counts, want)


def test_ck2b_p06_line_word_alone(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p06", [(TH, "Testhouse Lumen EDP"), (TH, "Testhouse Lumen"), (TH, "Lumen by Testhouse"),
                                 ("Testhouse Paris", "Testhouse Lumen EDT")])
    counts = _decide(mod, capsys, tmp_path, "p06", products)
    want = {"line_word_alone": 3, "line_word_alone_dash": 1}
    assert _off(counts, want) == {}, "p06: counts off: %s" % _off(counts, want)


def test_ck2b_p07_house_fold_to_the_short_run(monkeypatch, tmp_path, capsys):
    mod = _dry()
    kp = _kp()
    _clean(monkeypatch)
    products = _products("p07", [("Testhouse Paris", "Ember Nine EDP"), (TH, "Ember Nine EDP")])
    counts = _decide(mod, capsys, tmp_path, "p07", products)
    want = {"keys_distinct": 2, "join_groups": 0, "house_short_moves": 1, "keys_distinct_short": 1,
            "join_groups_short": 1, "join_rows_short": 2}
    assert _off(counts, want) == {}, "p07: counts off: %s" % _off(counts, want)
    # the second export: an alias spelling of one word plus a trim word, picked from the module's own table
    spelling = None
    for canonical, spellings in kp.ALIAS_TABLE:
        for run in spellings:
            if len(run) == 1 and canonical != run[0]:
                spelling = run[0]
                break
        if spelling is not None:
            break
    assert spelling is not None, "p07: no one-word alias spelling in the module's table"
    brand = spelling.title() + " Paris"
    assert kp._short_run(kp.brand_words(brand)) is not None, "p07: the alias brand has no short run"
    alias = _products("p07a", [(brand, "Ember Nine EDP")])
    counts = _decide(mod, capsys, tmp_path, "p07a", alias)
    want = {"keyed": 1, "house_short_moves": 0}
    assert _off(counts, want) == {}, "p07: alias export counts off: %s" % _off(counts, want)


def test_ck2b_p08_fill_keys_from_stored_values(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p08", [(TH, "Ember Nine", "EDP"), (TH, "Ember Nine EDP", "EDP"), (TH, "Ember Nine EDT", "EDP")])
    counts = _decide(mod, capsys, tmp_path, "p08", products)
    want = {"join_groups": 0, "keys_distinct_fill": 2, "join_groups_fill": 1, "join_rows_fill": 2}
    assert _off(counts, want) == {}, "p08: counts off: %s" % _off(counts, want)


def test_ck2b_p09_no_input_text_with_the_flag(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p09", [("Velquarin", "Velquarin Ember EDP", "EDP", "women"),
                                 ("Velquarin Paris", "Velquarin Nine EDT", "EDP"),
                                 ("Velquarin Paris", "Ember Nine EDP"),
                                 (TH, "Velquarin Harbour", None, "men"),
                                 (ARABIC, "Velquarin Nine")])
    variants = [["ck2b-p09-v0", "ck2b-p09-p0", 50], ["ck2b-p09-v1", "ck2b-p09-p8", None]]
    path = _write(tmp_path / "export.json", {"products": products, "variants": variants})
    rc, out, err = _run(mod, capsys, path, FLAG)
    assert rc == 0, "p09: exit %r with the flag" % rc
    ids = [row[0] for row in products] + [row[0] for row in variants] + ["ck2b-p09-p8"]
    for i, blob in enumerate((out.encode("utf-8"), err.encode("utf-8"))):
        low = blob.lower()
        assert MARKER.encode("ascii") not in low, "p09: output %d holds the marker word" % i
        hits = [n for n, rid in enumerate(ids) if rid.encode("ascii") in low]
        assert hits == [], "p09: output %d holds input ids %s" % (i, hits)
    rc, out, err = _run(mod, capsys, tmp_path / "absent.json", FLAG)
    assert rc == 2 and out == "" and len(err.strip().splitlines()) == 1 and "missing" in err.lower(), \
        "p09: the flag changes the missing-file exit"


def test_ck2b_p10_join_groups_with_mixed_stored_values(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p10", [(TH, "Ember Nine", "EDT"), (TH, "Ember Nine", "EDP"),
                                 (TH, "Quiet Harbour", "EDP"), (TH, "Quiet Harbour", "EDP"),
                                 (TH, "Lantern Nine", "EDP"), (TH, "Lantern Nine", None)])
    counts = _decide(mod, capsys, tmp_path, "p10", products)
    want = {"join_groups": 3, "join_groups_mixed_stored": 1, "join_rows_mixed_stored": 2}
    assert _off(counts, want) == {}, "p10: counts off: %s" % _off(counts, want)


def test_ck2b_p11_short_groups_of_two_houses(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = _products("p11", [("Testhouse Paris", "Ember Nine EDP"), (TH, "Ember Nine EDP"),
                                 (TH, "Quiet Harbour EDP"), (TH, "Quiet Harbour EDP")])
    counts = _decide(mod, capsys, tmp_path, "p11", products)
    want = {"join_groups_short": 2, "short_groups_two_houses": 1}
    assert _off(counts, want) == {}, "p11: counts off: %s" % _off(counts, want)


def test_ck2b_p12_control_decision_counts_leave_count_and_lists_alone(monkeypatch):
    mod = _dry()
    _clean(monkeypatch)
    rows = [(TH, "Quiet Harbour EDP", "EDP"), ("Testhouse Paris", "Ember Nine EDP"),
            (TH, "Ember Nine EDT", "EDP", "men"), (ARABIC, "Ember Nine"), (TH, "Lantern Nine", None, "women")]
    products = list(reversed(_products("p12", rows)))  # ids out of order: a sort in place moves them
    variants = [["ck2b-p12-v1", products[0][0], 50], ["ck2b-p12-v0", products[1][0], None]]
    products_before, variants_before = copy.deepcopy(products), copy.deepcopy(variants)
    first = mod.count(products, variants)
    decide = getattr(mod, "decision_counts", None)
    if decide is not None:
        decide(products)
    assert products == products_before and variants == variants_before, "p12: the input lists changed"
    assert mod.count(products, variants) == first, "p12: count gives another dict after decision_counts"
