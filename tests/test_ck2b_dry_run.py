"""CK2b part one: rows d01 to d07 of SPEC_CK2b section 5 (the dry-run script: counts only, no file written).

Every row imports scripts.kb_parse_dry_run INSIDE the test through _dry() (CK2a's LW1): a missing script is
an AssertionError naming it, so this file collects at the base and every row fails there on its own. Each
row builds its own invented private file in tmp_path (invented brands and names: "Testhouse", "Testoil
Works", "Ember Nine", "Quiet Harbour", "Lantern Nine", the marker word "velquarin") and runs the script's
main() in this process; a failure names a row, a count or a kind, never an input text.
"""
import ast
import builtins
import importlib
import importlib.util
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = "scripts.kb_parse_dry_run"
SCRIPT_REL = "scripts/kb_parse_dry_run.py"
MODULE = "app.services.kb_parse"
EN_DASH = "\U00002013"
ARABIC = "\U00000639\U00000637\U00000631"  # three Arabic letters
MARKER = "velquarin"                       # invented
TH = "Testhouse"                           # invented brand
#: spec 3.9's counts in their fixed order, with the closer's refused_fault after refused_too_long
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
D04_IMPORTS = {"app.services.kb_parse", "app.services.kb_text_clean", "argparse", "collections", "dataclasses",
               "json", "sys", "unicodedata"}
D04_CLIENTS = ("socket", "http", "urllib", "requests", "httpx", "aiohttp", "supabase", "psycopg")
D04_NAMES = {"os", "getenv", "environ", "putenv", "__import__"}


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


def _repo_bytes(rel):
    """A repository file's bytes; CRLF folded to LF only on a Windows checkout."""
    data = (ROOT / rel).read_bytes()
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def _run(mod, capsys, *args):
    rc = mod.main([str(a) for a in args])
    out, err = capsys.readouterr()
    return rc, out, err


def _alias_word(kp):
    """The first alias row of the module's own table with a word that is no spelling alone."""
    for canonical, spellings in kp.ALIAS_TABLE:
        singles = {s[0] for s in spellings if len(s) == 1}
        for word in canonical.split("+"):
            if "&" not in word and word not in singles:
                return canonical, word
    raise AssertionError("no alias word in the module's table")


def test_ck2b_d01_counts_of_an_invented_export(monkeypatch, tmp_path, capsys):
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
    variants = [["ck2b-d01-v1", products[0][0], 50], ["ck2b-d01-v2", products[1][0], 100],
                ["ck2b-d01-v3", products[4][0], None], ["ck2b-d01-v4", products[2][0], 50],
                ["ck2b-d01-v5", products[3][0], 30], ["ck2b-d01-v6", "fragrances|ghost|nothing|EDP", 50]]
    path = _write(tmp_path / "export.json", {"products": products, "variants": variants})
    rc, out, err = _run(mod, capsys, path)
    assert rc == 0 and err == "", "d01: exit %r or a message on stderr" % rc
    counts = json.loads(out)
    assert isinstance(counts, dict) and list(counts) == list(DRY_KEYS), "d01: the keys are not DRY_KEYS in order"
    assert tuple(mod.DRY_KEYS) == DRY_KEYS, "d01: the script's DRY_KEYS differ from spec 3.9"
    assert all(type(v) is int for v in counts.values()), "d01: a value that is not an int"
    want = {"products": 8, "keyed": 5, "copy_waits": 1, "refused_placeholder": 1, "refused_non_latin_title": 1,
            "join_groups": 1, "join_rows": 2, "pack_tester": 1, "aud_men": 1, "house_alias_left": 1,
            "variants": 6, "variants_keyed": 3, "variants_waits": 2, "variants_size_dash": 1, "variants_orphan": 1}
    off = {k: counts[k] for k, v in want.items() if counts[k] != v}
    assert off == {}, "d01: counts off: %s" % off


def test_ck2b_d02_no_input_text_in_any_output(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    products = [["ck2b-d02-p1", "Velquarin", "Velquarin Ember EDP", "EDP", None],
                ["ck2b-d02-p2", "Unknown", "Velquarin Nine", None, None],
                ["ck2b-d02-p3", TH, "Velquarin Nine EDP" + EN_DASH + " by Testoil Works", None, None],
                ["ck2b-d02-p4", TH, ARABIC + " Velquarin", None, None]]
    variants = [["ck2b-d02-v1", "ck2b-d02-p1", 50], ["ck2b-d02-v2", "ck2b-d02-p9", None]]
    path = _write(tmp_path / "export.json", {"products": products, "variants": variants})
    rc, out, err = _run(mod, capsys, path)
    assert rc == 0, "d02: exit %r" % rc
    ids = [row[0] for row in products] + [row[0] for row in variants] + ["ck2b-d02-p9"]
    for i, blob in enumerate((out.encode("utf-8"), err.encode("utf-8"))):
        low = blob.lower()
        assert MARKER.encode("ascii") not in low, "d02: output %d holds the marker word" % i
        hits = [n for n, rid in enumerate(ids) if rid.encode("ascii") in low]
        assert hits == [], "d02: output %d holds input ids %s" % (i, hits)


def test_ck2b_d03_writes_nothing(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    path = _write(tmp_path / "export.json",
                  {"products": [["fragrances|testhouse|ember-nine|EDP", TH, "Ember Nine EDP", "EDP", None]],
                   "variants": []})
    monkeypatch.chdir(tmp_path)
    before = sorted(os.listdir(tmp_path))
    opened = []
    real_open = builtins.open

    def spy(file, mode="r", *args, **kwargs):
        opened.append((str(file), mode))
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    rc, out, err = _run(mod, capsys, path)
    writes = [mode for _, mode in opened if set(mode) & set("wax+")]
    assert rc == 0 and writes == [], "d03: opened for writing: %s" % writes
    assert sorted(os.listdir(tmp_path)) == before, "d03: the folder changed"


def test_ck2b_d04_script_imports_and_text(monkeypatch):
    _dry()
    _clean(monkeypatch)
    raw = _repo_bytes(SCRIPT_REL)
    assert all(b < 128 for b in raw), "d04: a non-ASCII byte"
    assert b"\r" not in raw, "d04: a CR byte"
    text = raw.decode("ascii")
    low = text.lower()
    assert ("fet" + "cher") not in low, "d04: the census word"
    hits = [w for w in D04_CLIENTS if re.search(r"\b%s\b" % w, low)]
    assert hits == [], "d04: names of a network or database client: %s" % hits
    kb_names = sorted(set(re.findall(r"\bkb_[a-z0-9_]*", low)) - {"kb_parse", "kb_text_clean", "kb_parse_dry_run"})
    assert kb_names == [], "d04: kb_ names: %s" % kb_names
    imports, names = set(), set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            imports.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.update(("%s.%s" % (node.module, a.name)) if node.module == "app.services" else (node.module or "")
                           for a in node.names)
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not re.fullmatch(r"kb_[a-z0-9_]+", node.value), "d04: a kb_ literal at line %d" % node.lineno
    assert imports <= D04_IMPORTS, "d04: imports outside spec 3.9: %s" % sorted(imports - D04_IMPORTS)
    bad = sorted(names & D04_NAMES)
    assert bad == [], "d04: names of a setting read: %s" % bad


def test_ck2b_d05_mark_counts(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    rows = [(TH, "Ember\U0000200eNine"), (TH, ARABIC + "\U0000200f" + ARABIC), (TH, ARABIC + "\U0000061c" + ARABIC),
            (TH, "\U00000600 Nine"), (TH, "Quiet\U0000202aHarbour\U0000202c"), (TH, ARABIC + "\U00002066x\U00002069"),
            ("Test\U0000200ehouse", "Plain Name"), (TH, "Plain")]
    products = [["ck2b-d05-p%d" % i, brand, name, None, None] for i, (brand, name) in enumerate(rows)]
    path = _write(tmp_path / "export.json", {"products": products, "variants": []})
    rc, out, err = _run(mod, capsys, path)
    assert rc == 0, "d05: exit %r" % rc
    counts = json.loads(out)
    want = {"text_with_lrm_rlm": 3, "text_with_alm": 1, "text_with_number_sign": 1, "text_with_bidi_controls": 2,
            "marked_with_arabic": 3, "marked_without_arabic": 4}
    off = {k: counts.get(k) for k, v in want.items() if counts.get(k) != v}
    assert off == {}, "d05: mark counts off: %s" % off


def test_ck2b_d06_malformed_input_exits_two(monkeypatch, tmp_path, capsys):
    mod = _dry()
    _clean(monkeypatch)
    bad_json = tmp_path / "bad.json"
    bad_json.write_text('{"products": [["' + MARKER + '", ', encoding="utf-8")
    wrong = _write(tmp_path / "wrong.json", {"products": [["ck2b-d06-p1", MARKER, MARKER + " Nine"]], "variants": []})
    for path, word in ((tmp_path / "absent.json", "missing"), (bad_json, "json"), (wrong, "shape")):
        rc, out, err = _run(mod, capsys, path)
        lines = err.strip().splitlines()
        assert rc == 2, "d06: %s: exit %r" % (word, rc)
        assert out == "", "d06: %s: something on stdout" % word
        assert len(lines) == 1 and word in lines[0].lower(), "d06: %s: not one line naming the kind" % word
        assert "traceback" not in err.lower() and MARKER not in err.lower(), "d06: %s: a traceback or input text" % word


def test_ck2b_d07_split_brand_word_q9(monkeypatch, tmp_path, capsys):
    """Ruling 108 (CK2b-F12; it replaces the Q9 answer): the short run leaves the title at its start and
    after "by" and is no maker; "Testhouse Oud" still counts its brand word."""
    mod = _dry()
    _clean(monkeypatch)
    tp, tw = "Testhouse Perfumes", "Testoil Works"
    rows = [(tp, "Testhouse Ember Nine EDP"), (tp, "Ember Nine EDP by Testhouse"), (tp, "Ember Nine EDP"),
            (tp, "Ember Nine EDP" + EN_DASH + " by Testhouse"), (tp, "Ember Nine EDP" + EN_DASH + " by Testoil Works"),
            (TH, "Testhouse Ember Nine EDP"), ("Testhouse Oud", "Harbour Oud by Testhouse Oud"),
            (tw, "Ember Nine EDP" + EN_DASH + " by Testoil Works")]
    products = [["ck2b-d07-p%d" % i, brand, name, None, None] for i, (brand, name) in enumerate(rows)]
    path = _write(tmp_path / "export.json", {"products": products, "variants": []})
    rc, out, err = _run(mod, capsys, path)
    assert rc == 0, "d07: exit %r" % rc
    counts = json.loads(out)
    want = {"products": 8, "keyed": 7, "copy_waits": 1, "copy_by_maker": 1, "split_brand_word": 1}
    off = {k: counts.get(k) for k, v in want.items() if counts.get(k) != v}
    assert off == {}, "d07: counts off: %s" % off
