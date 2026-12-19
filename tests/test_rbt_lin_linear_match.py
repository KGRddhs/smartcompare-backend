"""Rows for robots_linear._match_len_linear: equal answers to robots_eval._match_len and a bounded step count.

Step 3: the shared rules loop of jsonld_widen takes a match_len keyword whose default is
today's function (r10); only the import judge passes it, with the linear function (r11, k03); the
module's docstrings say its answer and what its step count is for (r09); k01 allows the judge.
"""
from __future__ import annotations

import ast
import fnmatch
import importlib
import importlib.util
import inspect
import json
import random
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
LIN_MOD = "app.services.robots_linear"
LIN_REL = "app/services/robots_linear.py"
TEST_REL = "tests/test_rbt_lin_linear_match.py"
NEW_FILES = (LIN_REL, TEST_REL)
LIN_CALLERS = ("scripts/kb_import_judge.py",)  # the import judge's robots test
JW_MOD = "app.services.jsonld_widen"
JUDGE_REL = "scripts/kb_import_judge.py"
FUNCTIONS = ("_piece_table", "_find_piece", "_match_len_linear_counted", "_match_len_linear")
MARKS = (b"llow:", b'"disallow"')
HOUSE_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])(app|scripts)\.[A-Za-z_]")

# (case, rule, path, expected): both functions.
BUILT_ROWS = (
    ("empty-on-root", "", "/", -1),
    ("plain-prefix", "/p", "/p/x", 2),
    ("longer-than-path", "/longer-than-path", "/l", -1),
    ("end-exact", "/p$", "/p", 3),
    ("end-refuses-more", "/p$", "/p/", -1),
    ("end-before-final-break", "/p$", "/p\n", 3),
    ("end-only", "$", "/", -1),
    ("star-only", "*", "/x", 1),
    ("star-run", "**", "/x", 2),
    ("star-run-inner", "/**x", "/ax", 4),
    ("star-end", "*$", "/a", 2),
    ("star-end-break-inside", "*$", "/a\nb", -1),
    ("star-json-end", "/*.json$", "/products.json", 8),
    ("star-json-query", "/*.json$", "/a.json?x=1", -1),
    ("star-end-before-final-break", "/*.json$", "/a.json\n", 8),
    ("star-mid", "/p/*/buy", "/p/x/buy", 8),
    ("middle-earliest", "/*a*a", "/aa", 5),
    ("inner-dollar", "/a$b", "/a$b", 4),
    ("inner-dollar-short", "/a$b", "/a", -1),
    ("double-dollar", "/a$$", "/a$", 4),
    ("percent-raw", "/%2F", "/%2F", 4),
    ("percent-not-decoded", "/%2F", "//", -1),
    ("percent-case", "/%2f", "/%2F", -1),
    ("dot-literal", "/a.b", "/aXb", -1),
    ("plus-literal", "/a+b", "/a+b", 4),
    ("bracket-literal", "/[x]", "/[x]", 4),
    ("bar-literal", "/(a|b)", "/a", -1),
    ("backslash-literal", "/a\\d", "/a\\d", 4),
    ("query-literal", "/a?b=", "/a?b=1", 5),
    ("star-no-break", "/*x", "/a\nx", -1),
    ("param-kept", "/*;a", "/x;a", 4),
    ("non-ascii", "/\u00e9*", "/\u00e9t\u00e9", 3),
)

# (case, rule, path, expected): the new function only.
LONG_ROWS = (
    ("longest-lawful", "/*a*a*a*b", "/" + "a" * 2047, -1),
    ("longest-lawful-match", "/*a*a*a*a", "/" + "a" * 2047, 9),
    ("many-stars", "/" + "*a" * 1000, "/" + "a" * 2047, 2001),
    ("rule-at-cap", "/" + "*a" * 1023 + "b", "/" + "a" * 2047, -1),
)

# (case, pattern, path): the new function raises TypeError.
TYPE_ROWS = (
    ("path-none", "/a", None),
    ("pattern-list", ["x"], "/"),
    ("tuple-pattern", ("/", "a"), "/a"),
    ("pattern-none", None, "/"),
    ("pattern-empty-list", [], "/"),
    ("pattern-zero", 0, "/"),
    ("pattern-empty-bytes", b"", "/"),
    ("pattern-bytes", b"/a", "/a"),
    ("path-bytes", "/a", b"/a"),
    ("path-none-empty-rule", "", None),
)

SEED = 20261219
DRAWS = 20000
RULE_ALPHABET = "ab/*$%.?\n"
PATH_ALPHABET = "ab/%.?$*\n"

COST_RULES = (
    "/*a*a*a*b",
    "/*" + "a" * 100 + "b",
    "/" + "*a" * 1000 + "b",
    "/*" + "ab" * 50 + "c$",
)
COST_ANSWERS = (-1, -1, -1, -1)  # the answer of each COST_RULES shape on "/" + "a" * size
STEP_SIZES = (1000, 10000, 100000)
TRACE_SIZES = (2000, 20000)


def _lin(name):
    """A function of the new module; an AssertionError when the module or the name is absent."""
    assert importlib.util.find_spec(LIN_MOD) is not None, "the module app.services.robots_linear is absent"
    fn = getattr(importlib.import_module(LIN_MOD), name, None)
    assert callable(fn), "app.services.robots_linear lacks %s" % name
    return fn


def _current():
    """The current match-length function, read-only."""
    return importlib.import_module("app.services.robots_eval")._match_len


# ---------------------------------------------------------------------------
# The fixture collector (r01): by shape, never by name; counts only leave it.
# ---------------------------------------------------------------------------


def _body_rules(text, rules):
    text = text.replace("%s", "").replace("{host}", "")
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        if key.strip().lower() in ("allow", "disallow"):
            rules.add(value.strip())


def _from_str(value, rules, paths):
    if "llow:" in value:
        _body_rules(value, rules)
    if value.startswith(("http://", "https://")):
        try:
            parts = urlsplit(value)
        except ValueError:
            return
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        paths.add(path)
    elif value.startswith("/") and len(value) < 300 and not any(ch.isspace() for ch in value):
        paths.add(value)
        rules.add(value)


def _from_pair(items, rules):
    if len(items) == 2 and items[0] in ("allow", "disallow") and isinstance(items[1], str):
        rules.add(items[1])


def _collect():
    """(rules, paths, robots files, json files that yield a rule or a path)."""
    rules, paths = set(), set()
    robots_files = 0
    for path in sorted(TESTS.rglob("*.txt")):
        if "robots" in path.name:
            robots_files += 1
            _body_rules(path.read_text(encoding="utf-8", errors="replace"), rules)
    for path in sorted(TESTS.glob("*.py")):
        if path.name == Path(__file__).name:  # this file's own tables are no fixture
            continue
        data = path.read_bytes()
        if not any(mark in data for mark in MARKS):
            continue
        tree = ast.parse(data.decode("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                _from_str(node.value, rules, paths)
            elif isinstance(node, (ast.List, ast.Tuple)):
                _from_pair([e.value if isinstance(e, ast.Constant) else None for e in node.elts], rules)
    json_files = 0
    for path in sorted(TESTS.rglob("*.json")):
        data = path.read_bytes()
        if not any(mark in data for mark in MARKS):
            continue
        own_rules, own_paths = set(), set()
        stack = [json.loads(data.decode("utf-8"))]
        while stack:
            value = stack.pop()
            if isinstance(value, str):
                _from_str(value, own_rules, own_paths)
            elif isinstance(value, list):
                _from_pair(value, own_rules)
                stack.extend(value)
            elif isinstance(value, dict):
                stack.extend(value.values())
        if own_rules or own_paths:
            json_files += 1
        rules |= own_rules
        paths |= own_paths
    return sorted(rules), sorted(paths), robots_files, json_files


def _compare_fixtures(lin, current, rules, paths):
    """(pairs, differing pairs, pairs run on the new function only, pairs that raised, first differing (i, j) or None)."""
    total = diff = lin_only = raised = 0
    first = None
    for i, rule in enumerate(rules):
        stars = rule.count("*")
        for j, path in enumerate(paths):
            total += 1
            try:
                got = lin(rule, path)
            except Exception:
                raised += 1
                continue
            if (stars <= 4 and len(path) <= 300) or (stars == 5 and len(path) <= 150):
                try:
                    want = current(rule, path)
                except Exception:
                    raised += 1
                    continue
                if got != want:
                    diff += 1
                    if first is None:
                        first = (i, j)
            else:
                lin_only += 1
    return total, diff, lin_only, raised, first


def _differential(lin, current):
    """(pairs compared, differing pairs, pairs that raised, index of the first differing draw or -1)."""
    rng = random.Random(SEED)
    compared = diff = raised = 0
    first = -1
    for k in range(DRAWS):
        rule = "".join(rng.choice(RULE_ALPHABET) for _ in range(rng.randint(0, 8)))
        path = "".join(rng.choice(PATH_ALPHABET) for _ in range(rng.randint(0, 24)))
        if rule.count("*") > 4:
            continue
        compared += 1
        try:
            got = lin(rule, path)
            want = current(rule, path)
        except Exception:
            raised += 1
            continue
        if got != want:
            diff += 1
            if first < 0:
                first = k
    return compared, diff, raised, first


def _traced_lines(fn, pattern, path):
    """(the ``line`` events of one call of ``fn``, nested calls included; its answer); the old tracer is restored."""
    count = [0]

    def tracer(frame, event, arg):
        if event == "line":
            count[0] += 1
        return tracer

    old = sys.gettrace()
    sys.settrace(tracer)
    try:
        answer = fn(pattern, path)
    finally:
        sys.settrace(old)
    return count[0], answer


def _watch_hits(pattern, target):
    pattern = pattern.lstrip("/")
    if fnmatch.fnmatchcase(target, pattern) or fnmatch.fnmatchcase(target, pattern.replace("**/", "")):
        return True
    if pattern.endswith("/**") and target.startswith(pattern[:-2]):
        return True
    return pattern.endswith("/") and target.startswith(pattern)


def _house_sources():
    """[(relative path, text)] of every app/**/*.py and scripts/**/*.py, CRLF read as LF."""
    out = []
    for top in ("app", "scripts"):
        for path in sorted((ROOT / top).rglob("*.py")):
            text = path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8", "replace")
            out.append((path.relative_to(ROOT).as_posix(), text))
    return out


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------


def test_rbt_lin_r01_fixtures():
    """Equal answers on every rule and path the tests' fixtures hold, collected by shape."""
    lin = _lin("_match_len_linear")
    current = _current()
    rules, paths, robots_files, json_files = _collect()
    assert robots_files >= 7, "robots files found: %d" % robots_files
    assert json_files >= 2, "json files yielding a rule or a path: %d" % json_files
    assert len(rules) >= 150, "rules collected: %d" % len(rules)
    assert len(paths) >= 150, "paths collected: %d" % len(paths)
    total, n_diff, lin_only, raised, first = _compare_fixtures(lin, current, rules, paths)
    assert raised == 0, "pairs that raised: %d of %d" % (raised, total)
    msg = "pairs %d, differing %d, first at rule %d path %d" % (
        total, n_diff, first[0] if first else -1, first[1] if first else -1)
    assert n_diff == 0, msg
    assert lin_only * 100 <= total, "pairs run on the new function only: %d of %d" % (lin_only, total)


def test_rbt_lin_r02_built():
    """The built table: both functions give the expected value on every case."""
    lin = _lin("_match_len_linear")
    current = _current()
    bad_new = [case for case, rule, path, want in BUILT_ROWS if lin(rule, path) != want]
    bad_current = [case for case, rule, path, want in BUILT_ROWS if current(rule, path) != want]
    n_bad_new = len(bad_new)
    n_bad_current = len(bad_current)
    assert n_bad_new == 0, "new function differs on: %s" % ", ".join(bad_new)
    assert n_bad_current == 0, "current function differs on: %s" % ", ".join(bad_current)


def test_rbt_lin_r03_long():
    """Long rules and addresses: the new function gives the expected value."""
    lin = _lin("_match_len_linear")
    bad = [case for case, rule, path, want in LONG_ROWS if lin(rule, path) != want]
    n_bad = len(bad)
    assert n_bad == 0, "new function differs on: %s" % ", ".join(bad)


def test_rbt_lin_r04_type():
    """A pattern or a path that is not text raises TypeError, an empty or falsy one included."""
    lin = _lin("_match_len_linear")
    missing = []
    for case, pattern, path in TYPE_ROWS:
        try:
            lin(pattern, path)
        except TypeError:
            continue
        missing.append(case)
    n_missing = len(missing)
    assert n_missing == 0, "no TypeError on: %s" % ", ".join(missing)


def test_rbt_lin_r05_differential():
    """Seeded random rules and paths: equal answers."""
    lin = _lin("_match_len_linear")
    compared, n_diff, raised, first = _differential(lin, _current())
    assert compared >= 15000, "pairs compared: %d" % compared
    assert raised == 0, "pairs that raised: %d of %d" % (raised, compared)
    assert n_diff == 0, "pairs %d, differing %d, first at draw %d" % (compared, n_diff, first)


def test_rbt_lin_r06_cost_steps():
    """Counted steps stay under a bound in the input lengths and grow at most twelvefold per tenfold address;
    each answer is the shape's fixed one. The row trusts the module's own step count (r07 counts outside it)."""
    counted = _lin("_match_len_linear_counted")
    _lin("_match_len_linear")
    over = []
    for shape, rule in enumerate(COST_RULES):
        steps = {}
        for size in STEP_SIZES:
            path = "/" + "a" * size
            answer, steps[size] = counted(rule, path)
            if answer != COST_ANSWERS[shape]:
                over.append("shape %d size %d: answer %d" % (shape, size, answer))
            if steps[size] > 4 * len(path) + 8 * len(rule) + 16:
                over.append("shape %d size %d: %d steps" % (shape, size, steps[size]))
        if steps[100000] > 12 * steps[10000]:
            over.append("shape %d: %d steps then %d" % (shape, steps[10000], steps[100000]))
    n_over = len(over)
    assert n_over == 0, "; ".join(over)


def test_rbt_lin_r07_cost_traced():
    """Line events traced outside the function stay under a bound and grow at most twelvefold per tenfold address,
    and each traced call answers the shape's fixed answer. Python line events only: work inside str.find,
    startswith, slicing and == is not counted."""
    lin = _lin("_match_len_linear")
    over = []
    for shape, rule in enumerate(COST_RULES):
        events = {}
        for size in TRACE_SIZES:
            path = "/" + "a" * size
            events[size], answer = _traced_lines(lin, rule, path)
            if answer != COST_ANSWERS[shape]:
                over.append("shape %d size %d: answer %d" % (shape, size, answer))
            if events[size] > 40 * (len(path) + len(rule)):
                over.append("shape %d size %d: %d events" % (shape, size, events[size]))
        if events[20000] > 12 * events[2000]:
            over.append("shape %d: %d events then %d" % (shape, events[2000], events[20000]))
    n_over = len(over)
    assert n_over == 0, "; ".join(over)


def test_rbt_lin_r08_module_shape():
    """The new module: ASCII, a docstring, imports only typing and __future__, exactly the four functions, no dotted house path."""
    _lin("_match_len_linear")
    data = (ROOT / LIN_REL).read_bytes()
    data = data.replace(b"\r\n", b"\n")
    is_ascii = all(b < 128 for b in data)
    assert is_ascii, "not ASCII"
    no_cr = b"\r" not in data
    assert no_cr, "CR found"
    one_final_newline = data.endswith(b"\n") and not data.endswith(b"\n\n")
    assert one_final_newline, "want one final newline"
    text = data.decode("ascii")
    tree = ast.parse(text)
    has_doc = bool(ast.get_docstring(tree))
    assert has_doc, "no module docstring"
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.append(("import", tuple(a.name for a in node.names)))
        elif isinstance(node, ast.ImportFrom):
            imports.append((node.module, tuple(sorted(a.name for a in node.names))))
    ok_imports = sorted(imports) == [("__future__", ("annotations",)), ("typing", ("List", "Tuple"))]
    assert ok_imports, "imports differ from __future__ annotations and typing List, Tuple"
    functions = []
    n_other = 0
    for node in tree.body[1:]:
        if isinstance(node, ast.FunctionDef):
            functions.append(node.name)
            if node.name not in FUNCTIONS:
                n_other += 1
        elif not isinstance(node, ast.ImportFrom):
            n_other += 1
    assert n_other == 0, "top-level nodes that are not one of the four functions: %d" % n_other
    banned = ("__import__", "eval", "exec", "compile", "globals", "vars", "getattr", "__builtins__")
    n_dynamic = sum(1 for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id in banned)
    assert n_dynamic == 0, "names that could reach another module at run time: %d" % n_dynamic
    ok_functions = sorted(functions) == sorted(FUNCTIONS)
    assert ok_functions, "the top-level functions are not exactly the four"
    no_house_path = HOUSE_PATH_RE.search(text) is None
    assert no_house_path, "a dotted app or scripts path stands in the module"


# ---------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------


def test_rbt_lin_k01_no_live_caller():
    """No module under app/ or scripts/ but those of LIN_CALLERS imports or names the new module, as text or by ast."""
    named, imported = [], []
    probe = ast.parse("from app.services import robots_linear\n")
    seeing = any(isinstance(n, ast.ImportFrom) and "robots_linear" in [a.name for a in n.names] for n in ast.walk(probe))
    assert seeing, "the import scanner is blind"
    for rel, text in _house_sources():
        if rel == LIN_REL or rel in LIN_CALLERS:
            continue
        if "robots_linear" in text:
            named.append(rel)
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""] + [a.name for a in node.names]
            else:
                continue
            if any(m == "robots_linear" or m.endswith(".robots_linear") for m in mods):
                imported.append(rel)
    n_named = len(named)
    n_imported = len(imported)
    assert n_named == 0, "files naming the new module: %s" % ", ".join(named)
    assert n_imported == 0, "files importing the new module: %s" % ", ".join(imported)


def test_rbt_lin_k02_no_watch_pattern_names_the_new_files():
    """No watch pattern of any railway*.json matches the new module or this test file."""
    files = sorted(ROOT.glob("railway*.json"))
    seeing = _watch_hits("app/services/*.py", LIN_REL) and _watch_hits("tests/", TEST_REL)
    assert seeing, "the watch matcher is blind"
    n_files = len(files)
    assert n_files > 0, "no railway*.json"
    hits = []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        build = data.get("build") if isinstance(data, dict) else None
        patterns = (build or {}).get("watchPatterns") or []
        is_list = isinstance(patterns, list)
        assert is_list, "watch list is not a list in %s" % path.name
        for pattern in patterns:
            for target in NEW_FILES:
                if _watch_hits(pattern, target):
                    hits.append("%s names %s" % (path.name, target))
    n_hits = len(hits)
    assert n_hits == 0, "watch patterns naming a new file: %s" % "; ".join(hits)


# ---------------------------------------------------------------------------
# Step 3: the docstrings, and the keyword of the shared rules loop
# ---------------------------------------------------------------------------

# (case, rules, url, expected): the rows the shared rules loop's own test holds, hosts invented.
LOOP_ROWS = (
    ("empty", [], "https://shop.example.test/p/x", True),
    ("disallow-prefix", [["disallow", "/p/"]], "https://shop.example.test/p/x", False),
    ("longest-allow", [["allow", "/p/x"], ["disallow", "/p/"]], "https://shop.example.test/p/x", True),
    ("allow-wins-tie", [["disallow", "/p/"], ["allow", "/p/"]], "https://shop.example.test/p/x", True),
    ("dollar-anchor", [["disallow", "/*.json$"]], "https://shop.example.test/products.json", False),
    ("dollar-with-query", [["disallow", "/*.json$"]], "https://shop.example.test/products.json?page=2", True),
    ("star-wildcard", [["disallow", "/p/*/buy"]], "https://shop.example.test/p/x/buy", False),
    ("query-counts", [["disallow", "/search?q="]], "https://shop.example.test/search?q=x1", False),
    ("malformed-action", [["allow", "/"], ["maybe", "/p/"]], "https://shop.example.test/p/x", False),
    ("malformed-arity", [["disallow"]], "https://shop.example.test/p/x", False),
    ("malformed-type", ["disallow /p/"], "https://shop.example.test/p/x", False),
)

# (case, rule, path): invented rule texts and paths for the judge's call, both functions.
JUDGE_CALL_ROWS = (
    ("plain", "/p/", "/p/x"),
    ("plain-miss", "/q/", "/p/x"),
    ("star", "/p/*/buy", "/p/x/buy"),
    ("end-mark", "/p$", "/p"),
    ("end-mark-refuses-more", "/p$", "/p/x"),
    ("star-before-end", "/*.json$", "/a.json"),
    ("star-before-end-query", "/*.json$", "/a.json?x=1"),
    ("long-run", "/*a*a*a*b", "/" + "a" * 40),
    ("long-run-match", "/*a*a*a*a", "/" + "a" * 40),
    ("long-run-three", "/*a*a*b", "/" + "a" * 120),
)


def _loop_calls(text):
    """[(line, passes match_len, the keyword's value node)] for every call of rules_allow in a text;
    a third argument by position or a mapping of keywords counts as passing it."""
    out = []
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name != "rules_allow":
            continue
        value = next((k.value for k in node.keywords if k.arg == "match_len"), None)
        has = value is not None or len(node.args) > 2 or any(k.arg is None for k in node.keywords)
        out.append((node.lineno, has, value))
    return out


def _paired(action, rule):
    """The rule under the action, beside the other action on the root."""
    other = "disallow" if action == "allow" else "allow"
    return [[action, rule], [other, "/"]]


def test_rbt_lin_r09_docstrings_say_the_answer_and_the_steps():
    """The function's docstring ends with its answer on a match, else -1; the counted function's
    docstring says that the step count is for tests."""
    doc = " ".join((_lin("_match_len_linear").__doc__ or "").split())
    ends = doc.rstrip(".").endswith("on a match, else -1")
    assert ends, "the function's docstring does not end with its answer"
    counted = " ".join((_lin("_match_len_linear_counted").__doc__ or "").split())
    says = "(the step count is for tests)" in counted and "cost row" not in counted
    assert says, "the counted function's docstring does not say what its step count is for"


def test_rbt_lin_r10_loop_keyword_default_is_todays_function(monkeypatch):
    """The shared rules loop takes one keyword match_len whose default (None) is today's match-length
    function, resolved at call time: a recorder put in place of today's function is called by a call
    without the keyword; on every row of the loop's own table, and on the built table's rules under both
    actions, the answer without the keyword equals the answer with today's function passed by name."""
    jw = importlib.import_module(JW_MOD)
    params = inspect.signature(jw.rules_allow).parameters
    has_keyword = "match_len" in params
    assert has_keyword, "the shared rules loop takes no match_len keyword"
    default_none = params["match_len"].default is None
    assert default_none, "the keyword's default is not None"
    ev = importlib.import_module("app.services.robots_eval")
    original = ev._match_len
    seen = []

    def recorder(*args):
        seen.append(args)
        return original(*args)

    monkeypatch.setattr(ev, "_match_len", recorder)
    answer = jw.rules_allow([["disallow", "/p/"]], "https://shop.example.test/p/x")
    monkeypatch.undo()
    called = len(seen) > 0
    assert called, "a call without the keyword does not reach today's function at call time"
    assert answer is False, "the recorded call does not answer as today's"
    current = _current()
    bad = []
    for case, rules, url, want in LOOP_ROWS:
        if jw.rules_allow(rules, url) is not want or jw.rules_allow(rules, url, match_len=current) is not want:
            bad.append(case)
    for case, rule, path, _want in BUILT_ROWS:
        for action in ("allow", "disallow"):
            rules, url = _paired(action, rule), "https://shop.example.test" + path
            if jw.rules_allow(rules, url) is not jw.rules_allow(rules, url, match_len=current):
                bad.append("%s %s" % (case, action))
    n_bad = len(bad)
    assert n_bad == 0, "answers that differ: %s" % ", ".join(bad)


def test_rbt_lin_r12_loop_calls_the_function_it_is_given(monkeypatch):
    """The shared rules loop calls the match function it is given, not today's: a function that records its
    calls and answers no match is called for the rule, today's function is not called at all, and the
    loop's answer follows the given function (no rule matches, so the address is allowed)."""
    jw = importlib.import_module(JW_MOD)
    has_keyword = "match_len" in inspect.signature(jw.rules_allow).parameters
    assert has_keyword, "the shared rules loop takes no match_len keyword"
    ev = importlib.import_module("app.services.robots_eval")
    todays, given = [], []

    def recorder(*args):
        todays.append(args)
        return -1

    def no_match(pattern, path):
        given.append((pattern, path))
        return -1

    monkeypatch.setattr(ev, "_match_len", recorder)
    rules, url = [["disallow", "/p/"]], "https://shop.example.test/p/x"
    answer = jw.rules_allow(rules, url, match_len=no_match)
    monkeypatch.undo()
    called = len(given) == 1 and given[0][0] == "/p/"
    assert called, "the loop did not call the function it was given"
    assert todays == [], "the loop called today's function beside the given one"
    assert answer is True, "the loop's answer does not follow the given function"
    assert jw.rules_allow(rules, url) is False, "without the keyword the rule no longer matches"


def test_rbt_lin_r11_judge_passes_the_linear_function():
    """Every rules_allow call of the import judge passes match_len naming _match_len_linear; on invented
    rule texts and paths (plain, a star, an end mark, a star before an end mark, a long run kept short)
    the loop with the linear function answers as today's call."""
    text = (ROOT / JUDGE_REL).read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    calls = _loop_calls(text)
    n_calls = len(calls)
    assert n_calls > 0, "the import judge calls no rules loop"
    plain = [line for line, _has, value in calls
             if (getattr(value, "attr", None) or getattr(value, "id", None)) != "_match_len_linear"]
    assert not plain, "judge calls without the linear function at lines %s" % ", ".join(map(str, plain))
    jw = importlib.import_module(JW_MOD)
    lin = _lin("_match_len_linear")
    bad = []
    for case, rule, path in JUDGE_CALL_ROWS:
        for action in ("allow", "disallow"):
            rules, url = _paired(action, rule), "https://shop.example.test" + path
            if jw.rules_allow(rules, url, match_len=lin) is not jw.rules_allow(rules, url):
                bad.append("%s %s" % (case, action))
    n_bad = len(bad)
    assert n_bad == 0, "answers that differ: %s" % ", ".join(bad)


def test_rbt_lin_k03_only_the_judge_passes_the_keyword():
    """CONTROL: every call of the shared rules loop under app/ and scripts/ that passes match_len stands
    in a file of LIN_CALLERS (the import judge); a new caller is added there on purpose."""
    probe = _loop_calls(
        "jw.rules_allow(rules, url, match_len=fn)\nrules_allow(rules, url)\n"
        "rules_allow(r, u, fn)\nrules_allow(r, u, **kw)\n"
    )
    seeing = [has for _line, has, _value in probe] == [True, False, True, True]
    assert seeing, "the call scanner is blind"
    found = []
    for rel, text in _house_sources():
        if "rules_allow" not in text:
            continue
        for line, has, _value in _loop_calls(text):
            if has and rel not in LIN_CALLERS:
                found.append("%s:%d" % (rel, line))
    n_found = len(found)
    why = "calls passing match_len outside LIN_CALLERS: %s (a new caller is added to LIN_CALLERS on purpose)"
    assert n_found == 0, why % ", ".join(found)
