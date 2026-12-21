"""IMPORT-1 step 1d: the counts-only dry run (scripts/kb_import_dry_run.py), rows of spec 5.1 and of
the review's reading of it.

RED rows here: r16 (the exact output on a crafted file, plain and gzip), r44 (an unreadable stream
ends the run, reading R1), r46 (the plain bound option, reading R2), r47 (the line cap, reading R2),
r49 (env_file_above on a made-up tree, reading R3), r50 (no house import before the env check, by
ast, reading R3), r51 (the env refusal, reading R3), r57 (the refusal hosts, the stricter and the
stock counts, readings R4, R5, R7), r58 (DRY_KEYS, reading R10), r62 (R42's dry-run half: a source
over the plain bound ends the run; a long line is counted), r75 (an interrupt ends the run with one
fixed line, limit L2), r76 (the module docstring says how to run the tool and its memory, limit
L3). CONTROL rows here: k01 (no deploy file watches a path of the area; green at base), k04 (the
plain bound by default and inside the drain of a long line) and k05 (the facts file and the
options), both limit L4.
Step 2 RED row: r27 (one key held_<word> per hold word a module of the registry
declares, after DRY_KEYS; none today).

Step 2, unit U0b: RED rows r92 (two passes and the refusal memory), r93 and r94 (two fail-closed
guards of the hold words) and r95 (builder_refused); DRY_KEYS gains six keys at its end; r16 and r57
move their refusing lines to hosts of their own and count the memory's keys.

The dry run is called through its ``main(argv)``, which returns the exit code; stdout and stderr are
read with capsys. Every row that runs it replaces ``env_file_above`` by a stub, so a developer's env
file above the checkout never decides it: through ``_dry`` (r16, r44, r46, r47, r57, r62, r66, r73,
r75, k04, k05) or by a stub of its own that records the paths it is asked about (r51, r67); these
rows need nothing of the machine. Two rows call the REAL ``env_file_above`` on a made-up tree under
tmp_path: r49 and r68. They mean something only when no entry named .env stands in a parent of the
temporary folder (the function searches every parent of the tree's root); each tests that premise
first, with os.path.lexists on every parent of tmp_path, and skips with a stated reason when it does
not hold. r50 reads the script's source by ast and calls nothing.
A failed run is read by its LAST stderr line (the fixed fail line), no trace and an empty stdout.
The new modules are reached through ``_mod()`` (find_spec + an assertion), so every RED row fails at
base on an AssertionError inside its body.

Step 3: CONTROL rows k13 (import_throttles given as no list is a facts shape failure) and
k14 (the bad-line rule on a line of another shape reads the adapted object).

Every host is invented under example.test; brands and titles are invented ("Testhouse Alpha",
"Slate Meadow"). No row opens a socket; files are written under tmp_path only.
Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import ast
import copy
import fnmatch
import gzip
import importlib
import importlib.util
import io
import json
import os
import re
import sys
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pytest import skip

ROOT = Path(__file__).resolve().parents[1]
DRY = "scripts.kb_import_dry_run"
REC = "scripts.kb_import_record"
SOURCE = ROOT / "scripts" / "kb_import_dry_run.py"
NOW = datetime(2026, 11, 2, 6, 0, tzinfo=timezone.utc)
NOW_TEXT = "2026-11-02T06:00:00Z"
HEX_A = "a" * 64
TITLE = "Slate Meadow Eau de Parfum 100ml"
AREA = (
    "scripts/kb_import_record.py", "scripts/kb_import_judge.py", "scripts/kb_import_categories.py",
    "scripts/kb_import_dry_run.py", "tests/test_import1_record.py", "tests/test_import1_judge.py",
    "tests/test_import1_perfume.py", "tests/test_import1_dry_run.py",
)
LINE_REFUSALS = (
    "line_too_long", "line_not_utf8", "line_not_json", "line_not_object", "line_version",
    "line_unknown_key", "line_section_type", "line_required", "line_field_type", "line_url_host",
    "line_future",
)
DRY_KEYS = (
    ("lines", "line_blank") + LINE_REFUSALS + ("records", "dup_digest", "same_sighting")
    + tuple("refused_" + r for r in ("past_refusal", "disguised", "host_closed", "robots_disallow",
                                     "terms_forbid"))
    + tuple("held_" + r for r in ("terms_not_read", "robots_not_read", "method_unknown",
                                  "category_not_live", "size_missing", "price_unclear",
                                  "currency_mismatch", "brand_unclear", "copy_scent", "bulk",
                                  "not_retail"))
    + ("skipped_own_reader", "accepted_a", "accepted_b", "accepted_c", "accepted_stale",
       "cat_perfume", "cat_makeup", "cat_skincare", "cat_other", "cat_unknown",
       "conf_high", "conf_medium", "conf_low",
       "stock_stated", "stock_unstated", "hosts_with_refusal", "refused_stricter")
    + ("refusal_lines", "closings_new", "closings_own_reader", "throttle_marks", "builder_refused",
       "refusals_from_bad_lines")
)


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod(name):
    assert _present(name), "%s does not exist (IMPORT-1 not built)" % name
    return importlib.import_module(name)


def _attr(mod, name):
    assert hasattr(mod, name), "%s.%s is missing (IMPORT-1 not built)" % (mod.__name__, name)
    return getattr(mod, name)


def _clear_switches(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _dry(monkeypatch):
    _clear_switches(monkeypatch)
    dry = _mod(DRY)
    _attr(dry, "env_file_above")
    monkeypatch.setattr(dry, "env_file_above", lambda path: False)
    return dry


def _run(dry, argv, capsys):
    capsys.readouterr()
    try:
        code = dry.main(list(argv))
    except SystemExit as exc:  # a SystemExit is not the fixed fail line: the row fails on its text
        code = exc.code
    out, err = capsys.readouterr()
    return code, out, err


def _failed(result, kind):
    code, out, err = result
    lines = err.splitlines()
    return (code == 2 and out == "" and bool(lines) and lines[-1] == "dry run: " + kind
            and "Traceback" not in err)


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _origin(host):
    return "https://" + host


def _obj(host="alpha.example.test", listing="L1"):
    return {
        "version": 1,
        "collector": {"name": "col_one", "run_id": "run-1", "tool": "tool one", "score": None},
        "source": {"host": host, "url": _origin(host) + "/p/slate-meadow", "market": "BH",
                   "listing_id": listing, "variant_id": "V1"},
        "collection": {
            "method": "open_page", "client_name": "TestReader/1.0", "identity": "named",
            "robots": "allow", "first_status": 200, "refusals_before": 0,
            "observed_at": _iso(NOW - timedelta(hours=1)),
            "evidence": {"file": "page-1.html", "sha256": HEX_A},
        },
        "permission": {"terms": "allowed", "terms_url": None, "terms_read_at": None},
        "product": {"category_text": "Perfume", "title_text": TITLE, "brand_text": "Testhouse Alpha",
                    "manufacturer_text": None},
        "identifiers": {"gtin": None, "mpn": None, "sku": None},
        "variant": {"size_value": "100", "size_unit": "ml", "pack_kind": "retail",
                    "shade_text": None, "option_text": None},
        "attributes": {},
        "offer": {"amount": "25.500", "list_amount": None, "currency": "BHD", "price_kind": "shelf",
                  "price_seen_in": "both", "stock": "in_stock", "stock_seen_in": "visible"},
    }


def _row(host, **changes):
    out = {"host": host, "status": "live", "deny": False, "blocked_reason": None,
           "registry": [{"mechanism": "html_page", "currency": "BHD", "order": 1}],
           "robots": {"state": "allow", "origin": _origin(host), "fetched_at": _iso(NOW - timedelta(days=1)),
                      "next_reread": _iso(NOW + timedelta(days=6)), "rules": {"qarenbot": [], "star": []},
                      "rules_truncated": False},
           "challenge": None, "tos": {"verdict": "allowed"}, "currency_hint": "BHD", "country": "BH",
           "platform": None, "updated_at": None}
    out.update(changes)
    return out


def _facts(tmp_path, rows=None):
    rows = rows if rows is not None else [
        _row("alpha.example.test"),
        _row("beta.example.test", registry=[{"mechanism": "shopify", "currency": "BHD", "order": 1}]),
        _row("gamma.example.test", status="blocked", blocked_reason="challenge"),
    ]
    path = tmp_path / "facts.json"
    path.write_text(json.dumps({"merchants": rows}), encoding="utf-8")
    return path


def _set(obj, path, value):
    obj = copy.deepcopy(obj)
    node = obj
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    return obj


def _enc(obj):
    return json.dumps(obj).encode("utf-8")


def _crafted_lines():
    """The 12 lines of r16 (see the expected counts in _crafted_counts)."""
    l1 = _obj()
    lines = [
        _enc(l1),                                                                       # 1 accepted A
        json.dumps(l1, sort_keys=True, indent=1).replace("\n", " ").encode("utf-8"),    # 2 dup digest
        _enc(_set(l1, ("collector", "name"), "col_two")),                               # 3 same sighting
        b"",                                                                            # 4 blank
        b"{not json",                                                                   # 5 not json
        _enc(_set(_obj("epsilon.example.test", "L6"), ("collection", "first_status"), 403)),  # 6 past refusal
        _enc(_set(_obj("beta.example.test", "L7"), ("offer", "stock_seen_in"), None)),  # 7 own reader
        _enc(_obj("gamma.example.test", "L8")),                                         # 8 host closed
        _enc(_set(_obj(listing="L9"), ("collection", "robots"), "disallow")),           # 9 stricter
        _enc(_set(_obj(listing="L10"), ("attributes",), {"makeup": {"shade_code": "S1"}})),  # 10 makeup
        _enc(_set(_obj(listing="L11"), ("collection", "observed_at"), _iso(NOW - timedelta(days=8)))),  # 11
        _enc(_set(_obj(listing="L12"), ("description",), "x")),                          # 12 unknown key
    ]
    return b"\n".join(lines) + b"\n"


def _crafted_counts():
    want = dict.fromkeys(DRY_KEYS, 0)
    want.update({
        "lines": 12, "line_blank": 1, "line_not_json": 1, "line_unknown_key": 1,
        "records": 9, "dup_digest": 1, "same_sighting": 1,
        "refused_past_refusal": 1, "refused_host_closed": 1, "refused_robots_disallow": 1,
        "held_category_not_live": 1, "skipped_own_reader": 1,
        "accepted_a": 3, "accepted_stale": 1,
        "cat_perfume": 7, "cat_makeup": 1,
        "conf_medium": 2, "conf_low": 1,
        "stock_stated": 7, "stock_unstated": 1, "hosts_with_refusal": 1, "refused_stricter": 1,
        "closings_new": 1,
    })
    return want


def _clean_output(out, err):
    blob = out + err
    assert "example.test" not in blob, "a host on the output"
    assert TITLE not in blob and "Testhouse" not in blob and "Slate" not in blob, "product text on the output"
    assert not re.search(r"[a-f0-9]{64}", blob), "a digest on the output"


def _ints(out):
    lines = out.splitlines()
    assert len(lines) == 1, "one line on stdout"
    data = json.loads(lines[0])
    assert isinstance(data, dict)
    assert list(data) == list(DRY_KEYS), "keys in the fixed order"
    assert all(type(v) is int for v in data.values()), "ints only"
    return data


# ---------------------------------------------------------------------------
# r58: DRY_KEYS
# ---------------------------------------------------------------------------


def test_import1_r58_dry_keys():
    dry = _mod(DRY)
    assert tuple(_attr(dry, "DRY_KEYS")) == DRY_KEYS, "DRY_KEYS"


# ---------------------------------------------------------------------------
# r16: the exact output on a crafted file, plain and gzip
# ---------------------------------------------------------------------------


def test_import1_r16_dry_run_output(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    facts = _facts(tmp_path)
    plain = tmp_path / "records.jsonl"
    plain.write_bytes(_crafted_lines())
    packed = tmp_path / "records.jsonl.gz"
    packed.write_bytes(gzip.compress(_crafted_lines()))

    def run(argv):
        before = sorted(p.name for p in tmp_path.rglob("*"))
        result = _run(dry, argv, capsys)
        assert sorted(p.name for p in tmp_path.rglob("*")) == before, "the dry run writes no file"
        return result

    for path in (plain, packed):
        code, out, err = run([str(path), str(facts), "--now", NOW_TEXT])
        assert code == 0, "exit 0 for %s" % path.name
        assert _ints(out) == _crafted_counts(), "the counts of %s" % path.name
        _clean_output(out, err)
    code, out, err = run([str(plain), str(facts), "--shape", "v1", "--now", NOW_TEXT])
    assert code == 0 and _ints(out) == _crafted_counts(), "--shape v1 is the default"
    host = "alpha.example.test"
    shape = {"merchant_host": host, "url": _origin(host) + "/p/slate-meadow", "market": "BH",
             "listing_id": "L1", "observed_at": _iso(NOW - timedelta(hours=1)), "title_text": TITLE,
             "brand_text": "Testhouse Alpha", "size_ml": 100, "amount": 25.5, "currency": "BHD",
             "in_stock": True}
    for kind in ("A", "B"):
        path = tmp_path / ("shape-%s.jsonl" % kind)
        path.write_bytes(json.dumps(shape).encode("utf-8") + b"\n")
        code, out, err = run([str(path), str(facts), "--shape", kind, "--now", NOW_TEXT])
        assert code == 0, "exit 0 for shape %s" % kind
        data = _ints(out)
        assert data["records"] == 1 and data["held_method_unknown"] == 1, "shape %s is held" % kind
        assert data["stock_unstated"] == 0, "shape %s: a bare in_stock is not a stated stock" % kind
        _clean_output(out, err)


# ---------------------------------------------------------------------------
# r62: R42's dry-run half: a source over the plain bound ends the run; a long line is counted
# ---------------------------------------------------------------------------


def test_import1_r62_dry_run_too_big(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())
    result = _run(dry, [str(path), str(facts), "--now", NOW_TEXT, "--max-plain-bytes", "100"], capsys)
    assert _failed(result, "records too big"), "records too big"
    path.write_bytes(_enc(_obj()) + b"\n" + b"x" * 200000 + b"\n" + _enc(_obj(listing="L2")))
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert code == 0
    data = _ints(out)
    assert (data["lines"], data["line_too_long"], data["records"]) == (3, 1, 2), "a long line is counted"


# ---------------------------------------------------------------------------
# r44: an unreadable stream ends the run (reading R1)
# ---------------------------------------------------------------------------


class _Breaks:
    """A binary stream that gives one line, then raises the error it is given."""

    def __init__(self, first, error):
        self._first = first
        self._error = error
        self._done = False

    def readline(self, size=-1):
        if not self._done:
            self._done = True
            return self._first
        raise self._error

    def read(self, size=-1):
        raise self._error

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        raise AssertionError("the reader iterates the file object")


def test_import1_r44_unreadable_stream(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    facts = _facts(tmp_path)
    packed = gzip.compress(_crafted_lines() * 50)
    corrupt = bytearray(packed)
    for i in range(len(corrupt) // 3, len(corrupt) // 3 + 40):
        corrupt[i] ^= 0x5A
    cases = (
        ("truncated", packed[: len(packed) // 2]),
        ("truncated tail", packed[:-6]),
        ("corrupt", bytes(corrupt)),
        ("not gzip", b"this is not a gzip stream\n" * 10),
    )
    for i, (name, data) in enumerate(cases):
        path = tmp_path / ("records-%d.jsonl.gz" % i)
        path.write_bytes(data)
        result = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
        assert _failed(result, "records unreadable"), "a %s gzip" % name
    good = _enc(_obj()) + b"\n"
    path = tmp_path / "records-mid.jsonl.gz"
    path.write_bytes(gzip.compress(good))
    for error in (OSError("disk"), EOFError("end"), zlib.error("bad")):
        monkeypatch.setattr(gzip, "open", lambda *a, _e=error, **k: _Breaks(good, _e))
        result = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
        assert _failed(result, "records unreadable"), "%s in mid-stream" % type(error).__name__


# ---------------------------------------------------------------------------
# r46: the plain bound option (reading R2)
# ---------------------------------------------------------------------------


def test_import1_r46_plain_bound_option(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    rec = _mod(REC)
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())
    top = rec.MAX_PLAIN_BYTES
    for bad in ("0", "-1", "abc", "", "1.5", "1e3", str(top + 1), "0x10"):
        result = _run(dry, [str(path), str(facts), "--now", NOW_TEXT, "--max-plain-bytes", bad], capsys)
        assert _failed(result, "bad option"), "a bad bound %r" % bad
    size = len(_crafted_lines())
    for good in (str(top), "1000000", str(size)):
        code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT, "--max-plain-bytes", good], capsys)
        assert code == 0 and _ints(out) == _crafted_counts(), "a good bound"
    result = _run(dry, [str(path), str(facts), "--now", NOW_TEXT, "--max-plain-bytes", str(size - 1)], capsys)
    assert _failed(result, "records too big"), "one byte over the bound"


# ---------------------------------------------------------------------------
# r47: the line cap (reading R2)
# ---------------------------------------------------------------------------


def test_import1_r47_line_cap(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    rec = _mod(REC)
    monkeypatch.setattr(rec, "MAX_LINES", 3)
    if hasattr(dry, "MAX_LINES"):
        monkeypatch.setattr(dry, "MAX_LINES", 3)
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    rows = [_enc(_obj(listing="L%d" % i)) for i in range(4)]
    path.write_bytes(b"\n".join(rows[:3]) + b"\n")
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert code == 0 and _ints(out)["lines"] == 3, "exactly MAX_LINES lines"
    path.write_bytes(b"\n".join(rows) + b"\n")
    result = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert _failed(result, "records too many lines"), "more than MAX_LINES lines"


# ---------------------------------------------------------------------------
# r49, r50, r51: the env file (reading R3)
# ---------------------------------------------------------------------------


ENV_PREMISE = "an env file stands above the temporary folder: this row cannot test the check here"


def _env_above_tmp(tmp_path):
    """The premise of r49 and r68: True when an entry named .env stands in a parent of tmp_path."""
    return any(os.path.lexists(str(folder / ".env")) for folder in Path(tmp_path).parents)


def test_import1_r49_env_file_above_tree(monkeypatch, tmp_path):
    if _env_above_tmp(tmp_path):
        skip(ENV_PREMISE)
    _clear_switches(monkeypatch)
    dry = _mod(DRY)
    fn = _attr(dry, "env_file_above")
    top = tmp_path / "w"
    root = top / "repo"
    for sub in ("scripts", "app/services", "tests", "data"):
        (root / sub).mkdir(parents=True)
    (top / "other").mkdir()
    script = root / "scripts" / "kb_import_dry_run.py"
    script.write_text("# stand-in\n", encoding="ascii")
    assert fn(script) is False, "a tree with no env file"
    places = {
        "the root": root, "root/app": root / "app", "root/app/services": root / "app" / "services",
        "root/scripts": root / "scripts", "the root's parent": top, "a far parent": tmp_path,
    }
    for name, folder in places.items():
        marker = folder / ".env"
        marker.write_text("", encoding="ascii")
        assert fn(script) is True, "an env file in %s" % name
        marker.unlink()
    marker = root / ".env"
    marker.mkdir()
    assert fn(script) is True, "a directory entry named .env"
    marker.rmdir()
    for name, folder in (("a sibling", top / "other"),):
        marker = folder / ".env"
        marker.write_text("", encoding="ascii")
        assert fn(script) is False, "an env file in %s is not above the checkout" % name
        marker.unlink()


STDLIB_OK = ("__future__", "argparse", "collections", "contextlib", "dataclasses", "datetime", "decimal",
             "gzip", "hashlib", "io", "json", "logging", "os", "pathlib", "re", "sys", "typing", "zlib")


def _stdlib(name):
    return name.split(".")[0] in STDLIB_OK


def _import_names(node):
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if isinstance(node, ast.ImportFrom):
        mod = node.module or ""
        return [mod + "." + a.name if mod == "scripts" else mod for a in node.names]
    return []


def test_import1_r50_no_house_import_before_the_check():
    _mod(DRY)
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    inner = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            inner.update(id(n) for n in ast.walk(node) if n is not node)
    allowed = {"scripts.kb_import_record"}
    for node in ast.walk(tree):
        if id(node) in inner:
            continue
        for name in _import_names(node):
            assert _stdlib(name) or name in allowed, "a module-level import of %s" % name
    mains = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"]
    assert len(mains) == 1, "one main()"
    first = None
    for i, stmt in enumerate(mains[0].body):
        for node in ast.walk(stmt):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
                if name == "env_file_above":
                    assert "__file__" in ast.dump(node), "the check is on the script's own path"
                    first = i
                    break
        if first is not None:
            break
    assert first is not None, "main() calls env_file_above"
    for stmt in mains[0].body[:first]:
        for node in ast.walk(stmt):
            for name in _import_names(node):
                assert _stdlib(name), "an import of %s before the env check" % name
    defs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "env_file_above"]
    assert len(defs) == 1, "env_file_above is a module function"
    for node in ast.walk(defs[0]):
        for name in _import_names(node):
            assert _stdlib(name), "env_file_above imports %s" % name


def test_import1_r51_env_refusal(monkeypatch, tmp_path, capsys):
    _clear_switches(monkeypatch)
    dry = _mod(DRY)
    _attr(dry, "env_file_above")
    asked = []

    def stub(path):
        asked.append(path)
        return True

    monkeypatch.setattr(dry, "env_file_above", stub)
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())
    house = ("scripts.kb_import_judge", "scripts.kb_import_categories", "scripts.kb_seed_common")
    for name in [n for n in list(sys.modules) if n in house or n.startswith("app.")]:
        monkeypatch.delitem(sys.modules, name)
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert (code, out, err) == (2, "", "dry run: an env file stands above the checkout\n"), "env refusal"
    assert not [n for n in sys.modules if n in house or n.startswith("app.")], \
        "a house module imported before the env refusal"
    assert asked == [Path(dry.__file__).resolve()], "the check asks about the script's own path"


# ---------------------------------------------------------------------------
# r57: the refusal hosts, the stricter and the stock counts
# ---------------------------------------------------------------------------


def test_import1_r57_refusal_hosts_and_stock(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    facts = _facts(tmp_path)
    lines = [
        _set(_obj("zeta.example.test", "L1"), ("collection", "refusals_before"), 2),
        _set(_obj("zeta.example.test", "L2"), ("collection", "first_status"), 503),
        _set(_obj("gamma.example.test", "L3"), ("collection", "first_status"), "check_page"),
        _set(_obj("beta.example.test", "L4"), ("collection", "first_status"), 404),
        _set(_obj(listing="L5"), ("permission", "terms"), "forbidden"),
        _set(_obj(listing="L6"), ("offer", "stock"), "out_of_stock"),
        _set(_obj(listing="L7"), ("offer", "stock_seen_in"), None),
        _set(_set(_obj(listing="L8"), ("offer", "stock_seen_in"), None), ("offer", "stock"), None),
    ]
    refused_line = _set(_set(_obj("delta.example.test", "L9"), ("collection", "first_status"), 401),
                        ("offer", "currency"), "bhd")
    path = tmp_path / "records.jsonl"
    path.write_bytes(b"\n".join(_enc(o) for o in lines + [refused_line]) + b"\n")
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert code == 0
    data = _ints(out)
    assert data["records"] == 8 and data["line_field_type"] == 1
    assert data["hosts_with_refusal"] == 2, "two hosts with a refusal; a refused line does not count"
    assert data["refused_past_refusal"] == 3 and data["refused_terms_forbid"] == 1
    assert data["refused_stricter"] == 1, "terms forbidden by the collector only"
    assert data["stock_stated"] == 5, "in_stock with a place"
    assert data["stock_unstated"] == 1, "in_stock without a place"
    want = {"refusal_lines": 0, "closings_new": 3, "closings_own_reader": 0, "throttle_marks": 1,
            "builder_refused": 0, "refusals_from_bad_lines": 1}
    assert {k: data[k] for k in want} == want, "the memory's counts: zeta, gamma and the refused line's host"
    _clean_output(out, err)


# ---------------------------------------------------------------------------
# k01: no deploy file watches a path of the area (green at base); the import
# job's own deploy file watches the job's own script modules and is skipped by name
# ---------------------------------------------------------------------------


def test_import1_k01_no_job_watches_area():
    files = sorted(ROOT.glob("railway*.json"))
    assert files, "no railway*.json"
    hits = []
    for path in files:
        if path.name == "railway.kbimport.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for pattern in (data.get("build") or {}).get("watchPatterns") or []:
            for rel in AREA:
                if fnmatch.fnmatch(rel, pattern):
                    hits.append((path.name, pattern, rel))
    assert hits == [], hits


# ---------------------------------------------------------------------------
# r66: --now at the top of the calendar is a bad option (the future test adds five minutes)
# ---------------------------------------------------------------------------


def test_import1_r66_now_at_the_top_of_the_calendar(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())
    for bad in ("9999-12-31T23:59:59Z", "9999-01-01T00:00:00Z"):
        result = _run(dry, [str(path), str(facts), "--now", bad], capsys)
        assert _failed(result, "bad option"), "--now %s" % bad
    code, out, err = _run(dry, [str(path), str(facts), "--now", "9998-12-31T23:59:59Z"], capsys)
    assert code == 0, "the last year the option takes"
    data = _ints(out)
    assert (data["records"], data["line_field_type"], data["line_future"]) == (9, 0, 0)


# ---------------------------------------------------------------------------
# r67, r68: the env file check on both paths and in every house folder (reading R3)
# ---------------------------------------------------------------------------


def test_import1_r67_env_check_on_both_paths(monkeypatch, tmp_path, capsys):
    _clear_switches(monkeypatch)
    dry = _mod(DRY)
    _attr(dry, "env_file_above")
    asked = []

    def stub(path):
        asked.append(path)
        return len(asked) == 2

    monkeypatch.setattr(dry, "env_file_above", stub)
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert (code, out, err) == (2, "", "dry run: an env file stands above the checkout\n"), \
        "an env file above the path as typed refuses the run"
    assert asked == [Path(dry.__file__).resolve(), Path(os.path.abspath(dry.__file__))], \
        "the check asks about the resolved path, then the path as typed"


def test_import1_r68_env_file_in_any_house_folder(monkeypatch, tmp_path):
    if _env_above_tmp(tmp_path):
        skip(ENV_PREMISE)
    _clear_switches(monkeypatch)
    dry = _mod(DRY)
    fn = _attr(dry, "env_file_above")
    root = tmp_path / "w" / "repo"
    for sub in ("scripts/tools", "app/services/readers", "app/utils/deep", "tests", "data", "docs"):
        (root / sub).mkdir(parents=True)
    script = root / "scripts" / "kb_import_dry_run.py"
    script.write_text("# stand-in\n", encoding="ascii")
    assert fn(script) is False, "a tree with no env file"
    for sub in ("app/utils", "app/utils/deep", "app/services/readers", "scripts/tools"):
        marker = root / sub / ".env"
        marker.write_text("", encoding="ascii")
        assert fn(script) is True, "an env file in root/%s: a house module there would load it" % sub
        marker.unlink()
    for sub in ("tests", "data", "docs"):
        marker = root / sub / ".env"
        marker.write_text("", encoding="ascii")
        assert fn(script) is False, "root/%s holds no house module" % sub
        marker.unlink()


# ---------------------------------------------------------------------------
# r73: an error nobody foresaw is one fixed line, never a trace
# ---------------------------------------------------------------------------


def test_import1_r73_unforeseen_error_is_one_fixed_line(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    rec = _mod(REC)
    _attr(rec, "iter_lines")
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())

    def boom(*args, **kwargs):
        raise RuntimeError("alpha.example.test " + TITLE)

    monkeypatch.setattr(rec, "iter_lines", boom)
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert _failed((code, out, err), "internal error (RuntimeError)"), "one fixed line, no trace"
    assert "example.test" not in err and TITLE not in err, "the error's own text is not written"


# ---------------------------------------------------------------------------
# k04: the plain bound: the default with no option, and the bound inside the drain (CONTROL; limit L4)
# ---------------------------------------------------------------------------


def test_import1_k04_plain_bound_default_and_drain(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    rec = _mod(REC)
    orig = _attr(rec, "iter_lines")
    assert _attr(rec, "DEFAULT_PLAIN_BYTES") == 536870912
    asked = []

    def spy(fileobj, *args, **kwargs):
        asked.append((args, dict(kwargs)))
        return orig(fileobj, *args, **kwargs)

    monkeypatch.setattr(rec, "iter_lines", spy)
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert code == 0 and _ints(out) == _crafted_counts(), "no option: the file is read whole"
    assert len(asked) == 2, "two line readers per run (the two passes)"
    for args, kwargs in asked:
        bound = kwargs.get("max_plain", args[1] if len(args) > 1 else rec.DEFAULT_PLAIN_BYTES)
        assert bound == 536870912, "no option: the line reader's bound is 512 MiB"
    monkeypatch.setattr(rec, "iter_lines", orig)
    # the bound also stops a source inside the drain of an over-long line
    first = b"%09d\n" % 1
    data = first + b"x" * 200000 + b"\n" + first
    too_big = _attr(rec, "SourceTooBig")
    seen = []
    raised = False
    try:
        for item in rec.iter_lines(io.BytesIO(data), max_plain=100000):
            seen.append(item)
    except too_big:
        raised = True
    assert raised, "the bound stops the source inside the drain"
    assert seen == [(1, first)], "the lines before the long line were yielded, the long line not"
    got = list(rec.iter_lines(io.BytesIO(data), max_plain=300000))
    assert got == [(1, first), (2, None), (3, first)], "within the bound the long line is drained"


# ---------------------------------------------------------------------------
# k05: the facts file and the options (CONTROL, green before and after every unit but while
# DRY_KEYS is re-pinned ahead of the build; limit L4)
# ---------------------------------------------------------------------------


def test_import1_k05_facts_file_and_options(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    good = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())
    missing = tmp_path / "no-such-facts.json"
    assert not os.path.lexists(str(missing))
    result = _run(dry, [str(path), str(missing), "--now", NOW_TEXT], capsys)
    assert _failed(result, "facts unreadable"), "a facts file that does not exist"
    bad = tmp_path / "bad-facts.json"
    for i, data in enumerate((b"{not json", b"\xff\xfe{}", b"")):
        bad.write_bytes(data)
        result = _run(dry, [str(path), str(bad), "--now", NOW_TEXT], capsys)
        assert _failed(result, "facts not json"), "facts that are no JSON, case %d" % i
    for i, data in enumerate(({"merchants": {}}, {"merchants": "x"}, {"merchants": None}, {"rows": []}, [], 7)):
        bad.write_text(json.dumps(data), encoding="utf-8")
        result = _run(dry, [str(path), str(bad), "--now", NOW_TEXT], capsys)
        assert _failed(result, "facts shape"), "facts whose merchants is no list, case %d" % i
    options = (
        [str(path), str(good), "--shape", "C", "--now", NOW_TEXT],
        [str(path), str(good), "--shape", "a", "--now", NOW_TEXT],
        [str(path), str(good), "--now", "2026-11-02 06:00:00"],
        [str(path), str(good), "--now", "2026-11-02T06:00:00"],
        [str(path), str(good), "--now", "2026-13-02T06:00:00Z"],
        [str(path), str(good), "--now"],
        [str(path), "--now", NOW_TEXT],
        [],
        [str(path), str(good), "--now", NOW_TEXT, "--verbose"],
    )
    for i, argv in enumerate(options):
        assert _failed(_run(dry, argv, capsys), "bad option"), "bad option, case %d" % i
    code, out, err = _run(dry, [str(path), str(good), "--now", NOW_TEXT], capsys)
    assert code == 0 and _ints(out) == _crafted_counts(), "the good facts file and options"


# ---------------------------------------------------------------------------
# r75: Ctrl-C is one fixed line (limit L2)
# ---------------------------------------------------------------------------


def test_import1_r75_interrupt_is_one_fixed_line(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    rec = _mod(REC)
    _attr(rec, "iter_lines")
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_crafted_lines())

    def stop(*args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(rec, "iter_lines", stop)
    try:
        result = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    except KeyboardInterrupt:
        result = None
    assert result is not None, "Ctrl-C leaves main with a trace"
    assert _failed(result, "interrupted"), "Ctrl-C: exit 2, nothing on stdout, one fixed line"
    assert "KeyboardInterrupt" not in result[2], "no trace"


# ---------------------------------------------------------------------------
# r76: the docstring says how to run the tool and what it costs (limit L3)
# ---------------------------------------------------------------------------


def test_import1_r76_docstring_says_how_to_run_and_its_memory():
    dry = _mod(DRY)
    doc = " ".join((dry.__doc__ or "").split())
    for words in ("-m", "only as a module", "1.5 GB"):
        assert words in doc, "the docstring says %r" % words


# ---------------------------------------------------------------------------
# r27: one key held_<word> per hold word a module of the registry declares (none today)
# ---------------------------------------------------------------------------


def test_import1_r27_dry_hold_keys(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    hold_keys = _attr(dry, "hold_keys")
    assert "held_<word>" in (dry.__doc__ or ""), "the module text names the held_<word> keys"
    cats = _mod("scripts.kb_import_categories")
    judge = _mod("scripts.kb_import_judge")
    registry_of = _attr(cats, "CategoryRegistry")
    perfume = _attr(cats, "PerfumeModule")
    real = _attr(cats, "REGISTRY")
    assert tuple(hold_keys(judge, registry_of(real))) == (), "no hold word today"

    def key_hold(self, record):
        return "form_unknown"

    door = type("_Door", (perfume,), {"hold_words": ("form_unknown", "identity_empty"), "key_hold": key_hold})
    mixed = type("_Mixed", (perfume,), {"hold_words": ("identity_empty", "bulk", "Bad", "form_unknown")})
    fake = {"perfume": door(), "makeup": real["makeup"], "skincare": real["skincare"]}
    want = ("held_form_unknown", "held_identity_empty")
    assert tuple(hold_keys(judge, registry_of(fake))) == want, "the declared words, in order"
    two = {"perfume": door(), "other": mixed()}
    assert tuple(hold_keys(judge, registry_of(two))) == want, "each key once, REASONS and bad words left out"
    facts = _facts(tmp_path)
    path = tmp_path / "records.jsonl"
    path.write_bytes(_enc(_obj()) + b"\n")
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert code == 0 and _ints(out)["accepted_a"] == 1, "the real registry: the keys are DRY_KEYS exactly"
    monkeypatch.setattr(cats, "REGISTRY", fake)
    code, out, err = _run(dry, [str(path), str(facts), "--now", NOW_TEXT], capsys)
    assert code == 0, "exit 0 with the row's registry"
    lines = out.splitlines()
    assert len(lines) == 1, "one line on stdout"
    data = json.loads(lines[0])
    assert list(data) == list(DRY_KEYS) + list(want), "DRY_KEYS, then one key per declared word"
    assert all(type(v) is int for v in data.values()), "ints only"
    assert (data["records"], data["held_form_unknown"], data["held_identity_empty"]) == (1, 1, 0)
    assert (data["accepted_a"], data["cat_perfume"]) == (0, 1), "the record is counted under its hold word"
    _clean_output(out, err)


# ---------------------------------------------------------------------------------------------
# step 2, unit U0b: the dry run reads the file twice and keeps a refusal memory (RED rows r92 to
# r95; r93 and r94 are the two fail-closed guards)
# ---------------------------------------------------------------------------------------------

JUDGE = "scripts.kb_import_judge"
CATS = "scripts.kb_import_categories"
U0B_KEYS = ("refusal_lines", "closings_new", "closings_own_reader", "throttle_marks", "builder_refused",
            "refusals_from_bad_lines")
MEMORY_SENTENCE = ("The first of its two passes keeps at most 100,000 refusal keys and times (about 30 MB) "
                   "and ends the run past them.")


def _at(host, listing, moment, name="col_two", run="run-9", status=200):
    obj = _obj(host, listing)
    obj["collector"]["name"] = name
    obj["collector"]["run_id"] = run
    obj["collection"]["first_status"] = status
    obj["collection"]["observed_at"] = _iso(moment)
    return obj


def _refusal_line(host, moment, name="col_one", run="run-1", status=403):
    return {"version": 1,
            "refusal": {"collector": {"name": name, "run_id": run, "tool": "tool one"}, "host": host,
                        "url": _origin(host) + "/p/slate-meadow", "observed_at": _iso(moment),
                        "first_status": status, "method": "open_page", "client_name": "TestReader/1.0",
                        "identity": "named"}}


def _facts_with(tmp_path, rows, **extra):
    data = {"merchants": rows}
    data.update(extra)
    path = tmp_path / "facts.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _records(tmp_path, objs, name="records.jsonl"):
    path = tmp_path / name
    path.write_bytes(b"\n".join(_enc(o) for o in objs) + b"\n")
    return path


def _counted(dry, records, facts, capsys):
    code, out, err = _run(dry, [str(records), str(facts), "--now", NOW_TEXT], capsys)
    assert code == 0, "exit 0"
    _clean_output(out, err)
    return _ints(out)


def test_import1_r92_dry_two_passes(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    judge = _mod(JUDGE)
    _attr(judge, "RefusalMemory")
    assert tuple(_attr(dry, "DRY_KEYS"))[-len(U0B_KEYS):] == U0B_KEYS, "the six new keys close DRY_KEYS"
    doc = " ".join((dry.__doc__ or "").split())
    assert MEMORY_SENTENCE in doc, "the docstring says what the first pass keeps"
    hotel, kilo, lima, alpha = "hotel.example.test", "kilo.example.test", "lima.example.test", "alpha.example.test"
    mike, november, oscar = "mike.example.test", "november.example.test", "oscar.example.test"
    t = NOW - timedelta(hours=1)
    hour = timedelta(hours=1)
    day = timedelta(days=1)
    bad = _at(lima, "L8", t - hour, status=403)
    bad["offer"]["amount"] = "abc"
    ahead = _at(november, "L12", NOW + hour, status=403)   # an hour ahead; refused for its extra key
    ahead["note"] = "x"
    near = _at(oscar, "L13", NOW + timedelta(minutes=4), status=403)   # inside the five minutes allowed
    near["note"] = "x"
    lines = [
        _at(hotel, "L1", t - 2 * hour),                                  # 1 closed by line 5
        _at(kilo, "L2", t - 3 * hour, "col_one", "run-1"),               # 2 the run of line 3's throttle
        _at(kilo, "L3", t - 2 * hour, "col_one", "run-1", 429),          # 3 a throttle
        _at(kilo, "L4", t - hour),                                       # 4 another collector: accepted
        _refusal_line(hotel, t - 3 * hour),                              # 5 a refusal line
        _at(kilo, "L6", t - hour, "col_one", "run-1"),                   # 6 the run of line 3's throttle
        _at(hotel, "L7", t),                                             # 7 closed by line 5
        bad,                                                             # 8 refused; it closes lima
        _at(lima, "L9", t),                                              # 9 closed by line 8
        _at(alpha, "L10", t - hour),                                     # 10 accepted
        _refusal_line(mike, NOW + hour),                                 # 11 line_future; closes mike
        ahead,                                                           # 12 line_unknown_key; closes november
        near,                                                            # 13 line_unknown_key; closes oscar
    ]
    records = _records(tmp_path, lines)
    timed_at = []
    real_bad_line = judge.RefusalMemory.add_bad_line

    def spy(self, obj, *args, **kwargs):
        timed = kwargs.get("timed", args[0] if args else True)
        part = None
        if isinstance(obj, dict):
            part = obj.get("refusal") if "refusal" in obj else obj.get("source")
        timed_at.append((part.get("host") if isinstance(part, dict) else None, timed))
        return real_bad_line(self, obj, *args, **kwargs)

    monkeypatch.setattr(judge.RefusalMemory, "add_bad_line", spy)
    rows = [_row(alpha), _row(hotel), _row(kilo), _row(lima)]
    want = dict.fromkeys(DRY_KEYS, 0)
    want.update({
        "lines": 13, "line_unknown_key": 2, "line_field_type": 1, "line_future": 1, "records": 8,
        "refused_past_refusal": 3, "refused_host_closed": 3, "accepted_a": 2,
        "cat_perfume": 8, "conf_medium": 2, "stock_stated": 8, "hosts_with_refusal": 2,
        "refusal_lines": 1, "closings_new": 5, "closings_own_reader": 0, "throttle_marks": 1,
        "builder_refused": 0, "refusals_from_bad_lines": 4,
    })
    assert _counted(dry, records, _facts_with(tmp_path, rows), capsys) == want, "the counts of two passes"
    assert sorted(timed_at) == [(lima, True), (mike, False), (november, False), (oscar, True)], (
        "the first pass gives timed=False to every refused line that claims a time past the future bound, "
        "whatever word refused it, and to no other")
    shopify = [{"mechanism": "shopify", "currency": "BHD", "order": 1}]
    own_rows = [_row(alpha), _row(hotel, registry=shopify), _row(kilo), _row(lima)]
    want["closings_own_reader"] = 1
    assert _counted(dry, records, _facts_with(tmp_path, own_rows), capsys) == want, "a closing at our own host"
    # what is already known: cleared closings, closings with no lower end, throttle spans
    plain = [_row(alpha)]
    cleared = {"host": alpha, "opened_at": _iso(NOW - 10 * day), "cleared_at": _iso(NOW - 5 * day)}
    pair = _records(tmp_path, [_at(alpha, "L1", NOW - 7 * day), _at(alpha, "L2", NOW - day)], "cleared.jsonl")
    data = _counted(dry, pair, _facts_with(tmp_path, plain, import_closings=[cleared]), capsys)
    assert (data["refused_host_closed"], data["accepted_a"], data["closings_new"]) == (1, 1, 0), "a cleared closing"
    lower = {"host": alpha, "opened_at": None, "cleared_at": _iso(NOW - 5 * day)}
    old = _records(tmp_path, [_at(alpha, "L1", NOW - 370 * day)], "old.jsonl")
    data = _counted(dry, old, _facts_with(tmp_path, plain, import_closings=[lower]), capsys)
    assert data["refused_host_closed"] == 1, "a closing with no lower end reaches a year back"
    stop = {"host": judge.STOP_KEY, "opened_at": None, "cleared_at": None}
    data = _counted(dry, old, _facts_with(tmp_path, plain, import_closings=[stop]), capsys)
    assert (data["refused_host_closed"], data["closings_new"]) == (1, 0), (
        "a known stop closing reads and refuses every record")
    span = {"host": alpha, "collector": "col_one", "run_id": "run-7", "marked_at": _iso(NOW - 3 * day),
            "last_marked_at": _iso(NOW - 2 * day)}
    pair = _records(tmp_path, [_at(alpha, "L1", NOW - 36 * hour, "col_one", "run-1"),
                               _at(alpha, "L2", NOW - 12 * hour, "col_one", "run-1")], "span.jsonl")
    data = _counted(dry, pair, _facts_with(tmp_path, plain, import_throttles=[span]), capsys)
    assert (data["refused_past_refusal"], data["accepted_a"], data["throttle_marks"]) == (1, 1, 0), "a span"
    malformed = (
        ("import_closings", {"host": alpha, "opened_at": "not a time", "cleared_at": None}),
        ("import_closings", {"host": alpha, "opened_at": _iso(NOW - 2 * day), "cleared_at": _iso(NOW - 3 * day)}),
        ("import_closings", {"host": alpha + "/p", "opened_at": _iso(NOW - 2 * day), "cleared_at": None}),
        ("import_throttles", {"host": "kilo example.test", "collector": "col_one", "run_id": "run-7",
                              "marked_at": _iso(NOW - 2 * day)}),
        ("import_throttles", {"host": alpha, "collector": 7, "run_id": "run-7",
                              "marked_at": _iso(NOW - 2 * day)}),
        ("import_throttles", {"host": alpha, "collector": "col_one", "run_id": 7,
                              "marked_at": _iso(NOW - 2 * day)}),
        ("import_throttles", {"host": alpha, "collector": "col_one", "run_id": "run-7"}),
    )
    for i, (key, entry) in enumerate(malformed):
        facts = _facts_with(tmp_path, plain, **{key: [entry]})
        result = _run(dry, [str(old), str(facts), "--now", NOW_TEXT], capsys)
        assert _failed(result, "facts shape"), "a malformed %s entry, case %d" % (key, i)
    facts = _facts_with(tmp_path, plain, import_closings={})
    result = _run(dry, [str(old), str(facts), "--now", NOW_TEXT], capsys)
    assert _failed(result, "facts shape"), "import_closings that is no list"
    late = {"host": alpha, "collector": "col_one", "run_id": "run-7", "marked_at": _iso(NOW - 2 * day),
            "last_marked_at": _iso(NOW - 3 * day)}
    facts = _facts_with(tmp_path, plain, import_throttles=[late])
    result = _run(dry, [str(old), str(facts), "--now", NOW_TEXT], capsys)
    assert _failed(result, "facts shape"), "an import_throttles entry whose last mark lies before its first"
    single = {"host": alpha, "collector": "col_one", "run_id": "run-7", "marked_at": _iso(NOW - 36 * hour)}
    pair = _records(tmp_path, [_at(alpha, "L1", NOW - 30 * hour, "col_one", "run-1"),
                               _at(alpha, "L2", NOW - 6 * hour, "col_one", "run-1")], "single.jsonl")
    data = _counted(dry, pair, _facts_with(tmp_path, plain, import_throttles=[single]), capsys)
    assert (data["refused_past_refusal"], data["accepted_a"], data["throttle_marks"]) == (1, 1, 0), (
        "a mark with no last_marked_at refuses inside its window only")
    # the file closes a host whose known closing is open (no new closing) or cleared (a new closing)
    shut = _records(tmp_path, [_at(alpha, "L1", NOW - hour, status=403)], "shut.jsonl")
    still = {"host": alpha, "opened_at": _iso(NOW - 10 * day), "cleared_at": None}
    data = _counted(dry, shut, _facts_with(tmp_path, plain, import_closings=[still]), capsys)
    assert data["closings_new"] == 0, "a host whose known closing is open is no new closing"
    data = _counted(dry, shut, _facts_with(tmp_path, plain, import_closings=[cleared]), capsys)
    assert data["closings_new"] == 1, "a host whose known closing is cleared is closed anew"
    # past the memory's cap the run ends and prints nothing
    _attr(judge, "MAX_REFUSAL_ENTRIES")
    monkeypatch.setattr(judge, "MAX_REFUSAL_ENTRIES", 3)
    many = _records(tmp_path, [_at("c%d.example.test" % i, "L%d" % i, t, status=403) for i in range(1, 7)],
                    "many.jsonl")
    result = _run(dry, [str(many), str(_facts_with(tmp_path, plain)), "--now", NOW_TEXT], capsys)
    assert _failed(result, "records too many refusals"), "past the memory cap"
    _clean_output(result[1], result[2])


def test_import1_r93_hold_words_that_raise_declare_nothing(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    hold_keys = _attr(dry, "hold_keys")
    cats = _mod(CATS)
    judge = _mod(JUDGE)
    perfume = _attr(cats, "PerfumeModule")
    real = _attr(cats, "REGISTRY")

    def raising(self):
        raise RuntimeError("boom")

    broken = type("_Broken", (perfume,), {"hold_words": property(raising)})
    fake = {"perfume": broken(), "makeup": real["makeup"], "skincare": real["skincare"]}
    try:
        keys, raised = tuple(hold_keys(judge, _attr(cats, "CategoryRegistry")(fake))), None
    except Exception as exc:  # the row's own failure text, never a raise of the row
        keys, raised = None, type(exc).__name__
    assert raised is None, "hold_keys raised %s on a module whose hold_words raises" % raised
    assert keys == (), "a module whose hold_words raises declares nothing"
    monkeypatch.setattr(cats, "REGISTRY", fake)
    records = _records(tmp_path, [_obj()])
    data = _counted(dry, records, _facts(tmp_path), capsys)
    assert (data["records"], data["accepted_a"]) == (1, 1), "the run ends with its counts"


def test_import1_r94_held_word_outside_the_counter_fails_closed(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    _attr(dry, "hold_keys")
    cats = _mod(CATS)
    perfume = _attr(cats, "PerfumeModule")
    registry_cls = _attr(cats, "CategoryRegistry")

    def key_hold(self, record):
        return "form_unknown"

    door = type("_Door", (perfume,), {"hold_words": ("form_unknown",), "key_hold": key_hold})()

    class _Reach(registry_cls):
        """A registry whose get reaches a module that its modules do not hold."""

        def get(self, name):
            return door if name == "perfume" else registry_cls.get(self, name)

    monkeypatch.setattr(cats, "CategoryRegistry", _Reach)
    records = _records(tmp_path, [_obj()])
    data = _counted(dry, records, _facts(tmp_path), capsys)
    assert (data["records"], data["held_brand_unclear"], data["accepted_a"]) == (1, 1, 0), (
        "a held word the counter does not hold is counted under held_brand_unclear")


def test_import1_r95_builder_refused(monkeypatch, tmp_path, capsys):
    dry = _dry(monkeypatch)
    cats = _mod(CATS)
    perfume = _attr(cats, "PerfumeModule")
    _attr(perfume, "build_rows")
    stale = _set(_obj(listing="L2"), ("collection", "observed_at"), _iso(NOW - timedelta(days=8)))
    records = _records(tmp_path, [_obj(listing="L1"), stale])
    facts = _facts(tmp_path)
    product, variant, offer = {"id": "p"}, {"id": "v"}, {"id": "o"}
    table = (((None, None, []), 2), ((product, None, []), 2), ((product, variant, []), 1),
             ((product, variant, [offer]), 0))
    for i, (answer, want) in enumerate(table):
        monkeypatch.setattr(perfume, "build_rows", lambda self, record, verdict, row, _a=answer: _a)
        data = _counted(dry, records, facts, capsys)
        assert (data["accepted_a"], data["accepted_stale"]) == (2, 1), "builder case %d: two accepted" % i
        assert data["builder_refused"] == want, "builder case %d" % i

    def raising(self, record, verdict, row):
        raise RuntimeError("no rows")

    monkeypatch.setattr(perfume, "build_rows", raising)
    data = _counted(dry, records, facts, capsys)
    assert (data["accepted_a"], data["accepted_stale"], data["builder_refused"]) == (2, 1, 2), (
        "a builder that raises builds nothing: counted, and the run ends with exit 0")


# ---------------------------------------------------------------------------------------------
# Step 3: CONTROL rows k13 and k14 (green at base and after)
# ---------------------------------------------------------------------------------------------


def test_import1_k13_import_throttles_not_a_list(monkeypatch, tmp_path, capsys):
    """CONTROL: import_throttles given as an object, a text or a number fails on the facts shape."""
    dry = _dry(monkeypatch)
    alpha = "alpha.example.test"
    old = _records(tmp_path, [_at(alpha, "L1", NOW - timedelta(days=370))], "old.jsonl")
    for i, value in enumerate(({}, "spans", 7)):
        facts = _facts_with(tmp_path, [_row(alpha)], import_throttles=value)
        result = _run(dry, [str(old), str(facts), "--now", NOW_TEXT], capsys)
        assert _failed(result, "facts shape"), "import_throttles that is no list, case %d" % i


def test_import1_k14_bad_line_of_another_shape(monkeypatch):
    """CONTROL: on a refused line of shape A the bad-line rule reads the object the shape adapter
    gives (with the shape's collector name and the dry run's run id); on a version-1 line it reads
    the object as it is; a line that is no object feeds nothing."""
    dry = _dry(monkeypatch)
    judge = _mod(JUDGE)
    rec = _mod(REC)
    bad_line = _attr(dry, "_bad_line")
    lima = "lima.example.test"
    adapted = _at(lima, "L8", NOW - timedelta(hours=3), status=403)
    seen = []

    def adapt(obj, shape, collector_name, run_id):
        seen.append((shape, collector_name, run_id))
        return copy.deepcopy(adapted)

    monkeypatch.setattr(rec, "adapt_shape", adapt)
    raw = json.dumps({"item": "of shape A"}).encode("utf-8")
    memory = judge.RefusalMemory({})
    assert bad_line(raw, "A", memory, NOW) is True, "the adapted line closes its host"
    assert seen == [("A", "shape_a", "dry_run")], "the adapter is asked once, with the shape's names"
    assert set(dict(memory.closings())) == {lima}, "the adapted object's host is closed"
    del seen[:]
    memory = judge.RefusalMemory({})
    assert bad_line(raw, "v1", memory, NOW) is False, "a version-1 line is read as it is"
    assert seen == [], "a version-1 line is not adapted"
    memory = judge.RefusalMemory({})
    assert bad_line(json.dumps(["a", "list"]).encode("utf-8"), "A", memory, NOW) is False, "no object"
    assert not dict(memory.closings()), "no object: no closing"
