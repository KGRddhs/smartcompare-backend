"""The counting module scripts/gate_count.py.

It takes texts from its caller, asks the fragrance-only check's own function about
each one, and gives back counts of what rule 1 would refuse. It gives counts only.

RED rows (rNN) fail while the module does not exist, on an assertion inside their
body: each one reaches the module through _unit(). CONTROL rows (kNN) hold before the
module exists and after.

Before every row the path knob of the word list is taken out of the environment and
the word list's cache is emptied. Where a row needs an answer of its own, the check's
function is replaced by a recorder with a fixed answer.

Every house and line name in this file is invented. No row opens a store, sends a
request or reads a stored query. Hygiene: pure ASCII; LF in the repository.
"""

from __future__ import annotations

import ast
import copy
import importlib
import json
import logging
import re
import shutil
import traceback
from dataclasses import fields
from fnmatch import fnmatchcase
from pathlib import Path
from types import SimpleNamespace

from pytest import fixture

ROOT = Path(__file__).resolve().parents[1]
UNIT = "scripts.gate_count"
UNIT_REL = "scripts/gate_count.py"
TEST_REL = "tests/test_gate_count.py"
CHECK = "app.services.category_gate"
ROUTES_REL = "app/api/text_routes.py"
FORMAT_LIST_REL = ".github/black-clean-paths.txt"
WORD_LIST_REL = "data/fragrance_lexicon.json"
PATH_KNOB = "FRAGRANCE_LEXICON_PATH"
SWITCH = "ENABLE_FRAGRANCE_ONLY_GATE"

LIP = "Sevru Velvet Lipstick vs Nadira Velvet Lipstick"
SUN = "Sevru Calm Sunscreen vs Tavri Calm Sunscreen"
AR = "Sevru \u0645\u0643\u064a\u0627\u062c vs Nadira"
PERF = "Sevru Velvet Perfume vs Nadira Velvet Perfume"
BOTH = "Sevru Velvet Lipstick vs Nadira Velvet Perfume"
NOTE = "Sevru Rose Lipstick vs Nadira Velvet Lipstick"
NONE = "Sevru Velvet vs Nadira Calm"
ANSWERS = (
    (LIP, "refuse"),
    (SUN, "refuse"),
    (AR, "refuse"),
    (PERF, "proceed"),
    (BOTH, "proceed"),
    (NOTE, "proceed"),
    (NONE, "proceed"),
)
AT_BOUND = ("Sevru" * 100)[:500]
OVER_BOUND = ("Sevru" * 101)[:501]

NUMBERS = (
    "rows",
    "test_rows",
    "not_usable",
    "too_long",
    "mark_unknown",
    "each_time",
    "once",
)
TALLY_FIELDS = (
    "seen",
    "refused",
    "refused_perfume",
    "refused_other",
    "refused_no_category",
)
UNIT_IMPORTS = [
    ("__future__", "annotations", None),
    ("app.services", "category_gate", "_gate"),
    ("dataclasses", "dataclass", None),
    ("dataclasses", "field", None),
    ("pathlib", "Path", None),
]
ASKED_OF_THE_CHECK = {"evaluate", "lexicon_path", "load_lexicon", "normalize"}
FORBIDDEN_NAMES = {
    "print",
    "input",
    "open",
    "getenv",
    "environ",
    "getLogger",
    "logger",
    "text_gate",
    "read_text",
    "read_bytes",
    "write_text",
    "write_bytes",
    "stat",
    "exists",
    "is_file",
    "eval",
    "exec",
    "compile",
    "getattr",
    "globals",
    "vars",
    "__import__",
}
SOURCE_KINDS = {".py", ".js", ".sh", ".sql", ".json"}


def _check():
    return importlib.import_module(CHECK)


@fixture(autouse=True)
def _known_word_list(monkeypatch):
    monkeypatch.delenv(PATH_KNOB, raising=False)
    _check()._reset_lexicon_cache()
    yield
    _check()._reset_lexicon_cache()


def _unit():
    assert (ROOT / UNIT_REL).is_file(), "scripts/gate_count.py does not exist"
    return importlib.import_module(UNIT)


class Recorder:
    """Stands in for the check's function: keeps each call, refuses the named texts."""

    def __init__(self, *refused):
        self.refused = refused
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((copy.deepcopy(args), dict(kwargs)))
        if args[0][0] in self.refused:
            return _check().GateDecision("refuse", "makeup", False)
        return _check().GateDecision("proceed", None, False)


class ShortLength(str):
    """A text that gives a false length."""

    def __len__(self):
        return 1


class ChildWord(str):
    """A word of another class, equal to the plain word."""


class WordWithoutHash(str):
    """A word that no set can be asked about."""

    __hash__ = None


def _record(monkeypatch, *refused):
    recorder = Recorder(*refused)
    monkeypatch.setattr(_check(), "evaluate", recorder)
    return recorder


def _left_out(count):
    """The five numbers beside the tallies; the count itself must be a count."""
    assert count.status == "ok"
    return (
        count.rows,
        count.test_rows,
        count.not_usable,
        count.too_long,
        count.mark_unknown,
    )


def _tally(tally):
    return tuple(getattr(tally, name) for name in TALLY_FIELDS)


def _tallies(count):
    assert count.status == "ok"
    return _tally(count.each_time), _tally(count.once)


def _assert_no_count(count, status):
    assert count.status == status
    assert {name: getattr(count, name) for name in NUMBERS} == dict.fromkeys(NUMBERS)


def _assert_no_row_taken(unit, status):
    """There is no count, and the rows were not walked."""
    taken = []

    def rows():
        taken.append(LIP)
        yield unit.QueryRow(LIP)

    _assert_no_count(unit.count_refusals(rows()), status)
    assert taken == []


def _untouchable():
    raise AssertionError("a row was taken")
    yield


def _with_local_values(failure):
    """The error as a tool shows it that also prints the local values of each frame.
    The first frame is the caller's own and is left out."""
    shown = traceback.TracebackException(
        type(failure), failure, failure.__traceback__.tb_next, capture_locals=True
    )
    return "".join(shown.format())


def _failure(unit, rows):
    """The error that ends the count; it carries its one word and nothing else. No
    frame of it still holds the text or its words."""
    try:
        unit.count_refusals(rows)
    except unit.GateCallFailed as exc:
        assert vars(exc) == {}
        assert (exc.__cause__, exc.__context__) == (None, None)
        assert "lipstick" not in _with_local_values(exc).lower()
        return exc
    except Exception as exc:  # noqa: BLE001 - any other error is a fault of the module
        other = type(exc).__name__
        raise AssertionError(f"the count ended with {other}") from None
    raise AssertionError("the count did not end with GateCallFailed")


def _tree(rel):
    return ast.parse((ROOT / rel).read_text(encoding="utf-8"))


def _called(node):
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _asking_routes():
    """The route functions that ask the check, each with its calls."""
    found = []
    for node in ast.walk(_tree(ROUTES_REL)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = [
                sub
                for sub in ast.walk(node)
                if isinstance(sub, ast.Call) and _called(sub) == "text_gate"
            ]
            if calls:
                found.append((node, calls))
    return found


def _max_length(call):
    assert isinstance(call, ast.Call)
    values = [kw.value for kw in call.keywords if kw.arg == "max_length"]
    assert len(values) == 1
    return ast.literal_eval(values[0])


# ---------------------------------------------------------------------------
# what is handed over, and what is not
# ---------------------------------------------------------------------------
def test_r01_the_seven_texts_with_the_real_word_list():
    unit = _unit()
    count = unit.count_refusals([unit.QueryRow(text) for text, _ in ANSWERS])
    assert _left_out(count) == (7, 0, 0, 0, 7)
    assert (count.each_time.seen, count.each_time.refused) == (7, 3)
    assert (count.once.seen, count.once.refused) == (7, 3)


def test_r02_each_text_is_handed_over_alone_and_in_order(monkeypatch):
    unit = _unit()
    recorder = _record(monkeypatch)
    unit.count_refusals([unit.QueryRow(text) for text in (SUN, LIP, PERF)])
    assert recorder.calls == [(([SUN],), {}), (([LIP],), {}), (([PERF],), {})]


def test_r03_the_count_follows_the_answer_it_is_given(monkeypatch):
    unit = _unit()
    _record(monkeypatch, PERF)
    count = unit.count_refusals(
        [unit.QueryRow(PERF, "fragrances"), unit.QueryRow(LIP, "makeup")]
    )
    assert _tallies(count) == ((2, 1, 1, 0, 0), (2, 1, 1, 0, 0))


def test_r04_a_text_over_the_bound_is_not_handed_over(monkeypatch):
    unit = _unit()
    recorder = _record(monkeypatch)
    count = unit.count_refusals([unit.QueryRow(OVER_BOUND)])
    assert len(OVER_BOUND) == 501
    assert recorder.calls == []
    assert _left_out(count) == (1, 0, 0, 1, 0)
    assert count.each_time.seen == 0
    assert count.once.seen == 0


def test_r05_a_text_at_the_bound_is_handed_over(monkeypatch):
    unit = _unit()
    recorder = _record(monkeypatch)
    count = unit.count_refusals([unit.QueryRow(AT_BOUND)])
    assert len(AT_BOUND) == 500
    assert recorder.calls == [(([AT_BOUND],), {})]
    assert _left_out(count) == (1, 0, 0, 0, 1)
    assert count.each_time.seen == 1
    # The bound is one of characters, not of bytes.
    count = unit.count_refusals([unit.QueryRow("\u0645" * 500)])
    assert _left_out(count) == (1, 0, 0, 0, 1)


def test_r06_the_length_is_taken_before_any_strip(monkeypatch):
    unit = _unit()
    recorder = _record(monkeypatch)
    padded = AT_BOUND[:498] + "   "
    assert _left_out(unit.count_refusals([unit.QueryRow(padded)])) == (1, 0, 0, 1, 0)
    blank = " " * 501
    assert _left_out(unit.count_refusals([unit.QueryRow(blank)])) == (1, 0, 0, 1, 0)
    assert recorder.calls == []


def test_r07_a_row_that_is_left_out_does_not_reach_normalize(monkeypatch):
    unit = _unit()
    check = _check()
    check.load_lexicon()
    real = check.normalize
    taken = []

    def watched(text):
        taken.append(text)
        return real(text)

    recorder = _record(monkeypatch)
    monkeypatch.setattr(check, "normalize", watched)
    count = unit.count_refusals(
        [
            unit.QueryRow(LIP),
            unit.QueryRow(OVER_BOUND),
            unit.QueryRow(OVER_BOUND, None, False),
            unit.QueryRow(SUN, None, True),
            unit.QueryRow(PERF, None, "true"),
        ]
    )
    assert _left_out(count) == (5, 1, 1, 2, 1)
    assert set(taken) == {LIP}
    assert recorder.calls == [(([LIP],), {})]


def test_r08_the_bound_is_the_one_the_three_routes_declare():
    unit = _unit()
    routes = _asking_routes()
    assert len(routes) == 3
    classes = {
        node.name: node
        for node in _tree(ROUTES_REL).body
        if isinstance(node, ast.ClassDef)
    }
    bounds = []
    for function, _calls in routes:
        arguments = function.args.args
        named = {argument.arg: argument for argument in arguments}
        if "q" in named:
            first = len(arguments) - len(function.args.defaults)
            place = arguments.index(named["q"]) - first
            assert place >= 0
            bounds.append(("q", _max_length(function.args.defaults[place])))
        else:
            body = classes[ast.unparse(named["body"].annotation)]
            declared = [
                node.value
                for node in body.body
                if isinstance(node, ast.AnnAssign)
                and ast.unparse(node.target) == "query"
            ]
            assert len(declared) == 1
            bounds.append(("query", _max_length(declared[0])))
    bound = unit.MAX_QUERY_CHARS
    assert sorted(bounds) == [("q", bound), ("q", bound), ("query", bound)]


# ---------------------------------------------------------------------------
# rows that are left out
# ---------------------------------------------------------------------------
def test_r09_a_test_row_is_left_out_before_anything_else(monkeypatch):
    unit = _unit()
    recorder = _record(monkeypatch)
    for text in (LIP, OVER_BOUND, None):
        count = unit.count_refusals([unit.QueryRow(text, "makeup", True)])
        assert _left_out(count) == (1, 1, 0, 0, 0)
        assert count.each_time.seen == 0
    assert recorder.calls == []


def test_r10_a_false_mark_and_no_mark_are_both_counted():
    unit = _unit()
    count = unit.count_refusals(
        [unit.QueryRow(LIP, None, False), unit.QueryRow(SUN, None, None)]
    )
    assert _left_out(count) == (2, 0, 0, 0, 1)
    assert count.each_time.seen == 2


def test_r11_an_odd_mark_is_never_read_as_real(monkeypatch):
    unit = _unit()
    recorder = _record(monkeypatch)
    count = unit.count_refusals(
        [unit.QueryRow(LIP, None, mark) for mark in ("true", "false", 1, 0)]
    )
    assert _left_out(count) == (4, 0, 4, 0, 0)
    assert count.each_time.seen == 0
    count = unit.count_refusals([unit.QueryRow(OVER_BOUND, None, "true")])
    assert _left_out(count) == (1, 0, 1, 0, 0)
    assert recorder.calls == []


def test_r12_what_is_no_usable_row(monkeypatch):
    unit = _unit()
    recorder = _record(monkeypatch)

    class ChildRow(unit.QueryRow):
        """A row of another class; it could answer differently at each look."""

    rows = [unit.QueryRow(text) for text in (None, 7, "", "   ", "\t\n")]
    rows.append(unit.QueryRow(ShortLength(OVER_BOUND)))
    alike = SimpleNamespace(text=LIP, category=None, is_test=None)
    count = unit.count_refusals([*rows, {"text": LIP}, alike, ChildRow(LIP)])
    assert _left_out(count) == (9, 0, 9, 0, 0)
    assert count.each_time.seen == 0
    assert recorder.calls == []
    try:
        unit.count_refusals(7)
    except TypeError:
        return
    except unit.GateCallFailed:
        pass
    raise AssertionError("a value that is no iterable did not raise TypeError")


# ---------------------------------------------------------------------------
# the category word and the perfume number
# ---------------------------------------------------------------------------
def test_r13_perfume_and_other_are_counted_among_the_refused_only():
    unit = _unit()
    count = unit.count_refusals(
        [
            unit.QueryRow(LIP, "fragrances"),
            unit.QueryRow(SUN, "makeup"),
            unit.QueryRow(AR, "other"),
            unit.QueryRow(PERF, "fragrances"),
            unit.QueryRow(BOTH, "other"),
        ]
    )
    assert _tallies(count) == ((5, 3, 1, 1, 0), (5, 3, 1, 1, 0))


def test_r14_one_refused_row_without_a_word_takes_the_number_away():
    unit = _unit()
    count = unit.count_refusals([unit.QueryRow(LIP, "fragrances"), unit.QueryRow(SUN)])
    assert _tallies(count) == ((2, 2, None, 0, 1), (2, 2, None, 0, 1))
    assert unit.report(count).count("perfume not measured") == 2


def test_r15_a_row_that_is_not_refused_needs_no_word():
    unit = _unit()
    count = unit.count_refusals([unit.QueryRow(LIP, "fragrances"), unit.QueryRow(PERF)])
    assert _tallies(count) == ((2, 1, 1, 0, 0), (2, 1, 1, 0, 0))


def test_r16_nothing_refused_is_no_perfume_number():
    unit = _unit()
    count = unit.count_refusals(
        [unit.QueryRow(PERF, "fragrances"), unit.QueryRow(NONE, "makeup")]
    )
    assert _tallies(count) == ((2, 0, None, 0, 0), (2, 0, None, 0, 0))


def test_r17_a_word_that_is_not_canonical_is_no_word():
    unit = _unit()
    count = unit.count_refusals(
        [
            unit.QueryRow(LIP, "perfume"),
            unit.QueryRow(SUN, "Fragrances"),
            unit.QueryRow(AR, 5),
        ]
    )
    assert _tallies(count) == ((3, 3, None, 0, 3), (3, 3, None, 0, 3))
    for kind in (ChildWord, WordWithoutHash):
        count = unit.count_refusals([unit.QueryRow(LIP, kind("fragrances"))])
        assert _tallies(count) == ((1, 1, None, 0, 1), (1, 1, None, 0, 1))
    count = unit.count_refusals([unit.QueryRow(LIP, ["fragrances"])])
    assert _tallies(count) == ((1, 1, None, 0, 1), (1, 1, None, 0, 1))


# ---------------------------------------------------------------------------
# each query once
# ---------------------------------------------------------------------------
def test_r18_a_query_asked_three_times_is_one_query():
    unit = _unit()
    count = unit.count_refusals([unit.QueryRow(LIP, "makeup")] * 3)
    assert _tallies(count) == ((3, 3, 0, 0, 0), (1, 1, 0, 0, 0))


def test_r19_spellings_with_the_same_words_are_one_query():
    unit = _unit()
    count = unit.count_refusals(
        [unit.QueryRow(text) for text in (LIP, LIP.lower(), LIP + ".")]
    )
    assert (count.each_time.seen, count.each_time.refused) == (3, 3)
    assert (count.once.seen, count.once.refused) == (1, 1)
    count = unit.count_refusals([unit.QueryRow("!!!"), unit.QueryRow("...")])
    assert _tallies(count) == ((2, 0, None, 0, 0), (1, 0, None, 0, 0))
    # The same words in another order are another query.
    turned = "Nadira Velvet Lipstick vs Sevru Velvet Lipstick"
    count = unit.count_refusals([unit.QueryRow(LIP), unit.QueryRow(turned)])
    assert (count.once.seen, count.once.refused) == (2, 2)


def test_r20_two_different_words_for_one_query_are_no_word():
    unit = _unit()
    words = ("fragrances", "makeup")
    count = unit.count_refusals([unit.QueryRow(LIP, word) for word in words])
    assert _tallies(count) == ((2, 2, 1, 0, 0), (1, 1, None, 0, 1))
    words = ("fragrances", "makeup", "fragrances")
    count = unit.count_refusals([unit.QueryRow(LIP, word) for word in words])
    assert _tallies(count) == ((3, 3, 2, 0, 0), (1, 1, None, 0, 1))


def test_r21_a_row_without_a_word_does_not_take_the_word_away():
    unit = _unit()
    pairs = ((None, "fragrances"), ("fragrances", None), ("perfume", "fragrances"))
    for words in pairs:
        count = unit.count_refusals([unit.QueryRow(LIP, word) for word in words])
        assert _tallies(count) == ((2, 2, None, 0, 1), (1, 1, 1, 0, 0))


# ---------------------------------------------------------------------------
# no count without the known word list
# ---------------------------------------------------------------------------
def test_r22_another_word_list_gives_no_count(monkeypatch, tmp_path):
    unit = _unit()
    other = tmp_path / "words.json"
    shutil.copyfile(ROOT / WORD_LIST_REL, other)
    monkeypatch.setenv(PATH_KNOB, str(other))
    _assert_no_row_taken(unit, "word_list_not_default")
    monkeypatch.setenv(PATH_KNOB, str(tmp_path / "absent.json"))
    _assert_no_row_taken(unit, "word_list_not_default")
    monkeypatch.setenv(PATH_KNOB, "data/../" + WORD_LIST_REL)
    assert unit.count_refusals([unit.QueryRow(LIP)]).status == "ok"


def test_r23_an_empty_word_list_gives_no_count(monkeypatch):
    unit = _unit()
    check = _check()
    monkeypatch.setattr(check, "load_lexicon", lambda: check._EMPTY_LEXICON)
    _assert_no_row_taken(unit, "word_list_not_read")
    monkeypatch.setattr(check, "load_lexicon", lambda: None)
    assert _failure(unit, _untouchable()).args == ("AttributeError",)


def test_r24_a_word_list_read_again_after_the_last_row_gives_no_count():
    unit = _unit()

    def rows():
        yield unit.QueryRow(LIP)
        yield unit.QueryRow(SUN)
        _check()._reset_lexicon_cache()

    _assert_no_count(unit.count_refusals(rows()), "word_list_changed")


def test_r33_a_word_list_gone_while_a_row_is_asked_gives_no_count(monkeypatch):
    unit = _unit()
    check = _check()
    first = check.load_lexicon()
    assert first.terms
    now = {"list": first}
    taken = []
    real = check.evaluate
    monkeypatch.setattr(check, "load_lexicon", lambda: now["list"])

    def asked(texts):
        if texts == [SUN]:
            now["list"] = check._EMPTY_LEXICON
        return real(texts)

    monkeypatch.setattr(check, "evaluate", asked)

    def rows():
        for text in (LIP, SUN, AR):
            now["list"] = first
            taken.append(text)
            yield unit.QueryRow(text)
        now["list"] = first

    _assert_no_count(unit.count_refusals(rows()), "word_list_changed")
    assert taken == [LIP, SUN]


# ---------------------------------------------------------------------------
# a check that fails, or a source of rows that does
# ---------------------------------------------------------------------------
def test_r25_a_failure_shows_its_type_name_and_no_text(monkeypatch):
    unit = _unit()
    check = _check()
    first = check.load_lexicon()
    for name, kind in (("evaluate", ValueError), ("normalize", KeyError)):

        def broken(text, *_args, _kind=kind, **_kwargs):
            raise _kind(f"cannot read {text}")

        with monkeypatch.context() as patch:
            _record(patch)
            patch.setattr(check, name, broken)
            failure = _failure(unit, [unit.QueryRow(LIP)])
        assert isinstance(failure, RuntimeError)
        assert failure.args == (kind.__name__,)
        shown = "".join(traceback.format_exception(failure))
        assert LIP not in shown
        assert "cannot read" not in shown

    # The look at the word list fails: at the first look, after the second row, and
    # after the last row.
    for good_looks, texts in ((0, (LIP,)), (2, (LIP, SUN)), (2, (LIP,))):
        answers = [first] * good_looks

        def look(_answers=answers):
            if _answers:
                return _answers.pop()
            raise OSError(f"cannot read {LIP}")

        with monkeypatch.context() as patch:
            _record(patch)
            patch.setattr(check, "load_lexicon", look)
            failure = _failure(unit, [unit.QueryRow(text) for text in texts])
        assert failure.args == ("OSError",)
        assert answers == []

    def no_path():
        raise OSError(f"cannot find {LIP}")

    monkeypatch.setattr(check, "lexicon_path", no_path)
    assert _failure(unit, _untouchable()).args == ("OSError",)


def test_r26_a_third_answer_ends_the_count(monkeypatch):
    unit = _unit()
    check = _check()
    odd = check.GateDecision("perhaps", None, False)
    monkeypatch.setattr(check, "evaluate", lambda _texts: odd)
    assert _failure(unit, [unit.QueryRow(LIP)]).args == ("outcome",)


def test_r34_two_answers_for_one_query_end_the_count(monkeypatch):
    unit = _unit()
    _record(monkeypatch, LIP)
    rows = [unit.QueryRow(LIP), unit.QueryRow(LIP.lower())]
    assert _failure(unit, rows).args == ("outcome",)


def test_r35_a_source_of_rows_that_fails_shows_its_type_name_and_no_text():
    unit = _unit()
    own = unit.GateCallFailed
    for error in (OSError(f"lost at {LIP}"), TypeError(LIP), own(LIP), own()):

        def rows(_error=error):
            yield unit.QueryRow(LIP, "makeup")
            raise _error

        failure = _failure(unit, rows())
        assert failure is not error
        assert failure.args == (type(error).__name__,)


# ---------------------------------------------------------------------------
# the report, and what never comes out
# ---------------------------------------------------------------------------
def test_r27_the_report_letter_by_letter():
    unit = _unit()
    count = unit.GateCount(
        status="ok",
        rows=41,
        test_rows=2,
        not_usable=3,
        too_long=4,
        mark_unknown=5,
        each_time=unit.Tally(
            seen=32,
            refused=16,
            refused_perfume=7,
            refused_other=8,
            refused_no_category=0,
        ),
        once=unit.Tally(
            seen=21,
            refused=13,
            refused_perfume=None,
            refused_other=6,
            refused_no_category=1,
        ),
    )
    assert unit.report(count) == (
        "What rule 1 of the fragrance-only check would refuse. Counts only.\n"
        "rows handed in: 41\n"
        "left out, test rows: 2\n"
        "left out, no usable row: 3\n"
        "left out, longer than 500 characters: 4\n"
        "counted, test mark unknown: 5\n"
        "each time asked: seen 32, refused 16;"
        " of the refused: perfume 7, other 8, no category 0\n"
        "each query once: seen 21, refused 13;"
        " of the refused: perfume not measured, other 6, no category 1\n"
        "Rules 2 and 3 are not counted.\n"
    )
    known_zero = unit.count_refusals([unit.QueryRow(LIP, "makeup")])
    assert unit.report(known_zero).count("perfume 0, other 0, no category 0\n") == 2
    lines = {
        "word_list_not_default": "the word list is not the repository's own.",
        "word_list_not_read": "the word list could not be read.",
        "word_list_changed": "the word list changed during the count.",
    }
    for status, line in lines.items():
        empty = unit.GateCount(status=status, **dict.fromkeys(NUMBERS))
        assert unit.report(empty) == f"Not measured: {line}\n"


def test_r28_nothing_of_a_row_comes_out(capsys, caplog):
    unit = _unit()
    caplog.set_level(logging.DEBUG)
    text = "Sevru Markertext Lipstick vs Nadira"
    rows = [
        unit.QueryRow(text, "markerkind"),
        unit.QueryRow(text, "markerkind", True),
        unit.QueryRow(text, "markerkind", "markermark"),
        unit.QueryRow(text + " " * 500, "markerkind"),
        unit.QueryRow([text], "markerkind"),
    ]
    count = unit.count_refusals(rows)
    report = unit.report(count)
    captured = capsys.readouterr()
    assert _left_out(count) == (5, 1, 2, 1, 1)
    assert (count.each_time.seen, count.each_time.refused) == (1, 1)
    assert [item.name for item in fields(count)] == ["status", *NUMBERS]
    for tally in (count.each_time, count.once):
        assert [item.name for item in fields(tally)] == list(TALLY_FIELDS)
        assert all(type(n) is int or n is None for n in _tally(tally))
    assert all(type(n) is int for n in _left_out(count))
    kinds = (unit.QueryRow, unit.Tally, unit.GateCount)
    assert all(kind.__dataclass_params__.frozen for kind in kinds)
    shown = "\n".join([repr(rows), str(rows[0]), repr(count), str(count), report])
    for marker in ("markertext", "markerkind", "markermark"):
        assert marker not in shown.lower()
        assert marker not in caplog.text.lower()
    assert (captured.out, captured.err) == ("", "")


def test_r29_the_sums_hold_and_the_report_shows_the_count():
    unit = _unit()
    row = unit.QueryRow
    count = unit.count_refusals(
        [
            row(LIP, "fragrances", False),
            row(LIP.lower(), "fragrances", None),
            row(SUN, "other", False),
            row(AR, "skincare", False),
            row(PERF, None, None),
            row(NONE),
            row(SUN, None, True),
            row(SUN, None, "true"),
            row("  "),
            None,
            row(OVER_BOUND),
            row(OVER_BOUND, "makeup", False),
        ]
    )
    assert _left_out(count) == (12, 1, 3, 2, 3)
    assert _tallies(count) == ((6, 4, 2, 1, 0), (5, 3, 1, 1, 0))
    each, once = count.each_time, count.once
    left_out = count.test_rows + count.not_usable + count.too_long
    assert count.rows == left_out + each.seen
    assert once.seen <= each.seen
    for tally in (each, once):
        assert tally.refused_other + tally.refused_no_category <= tally.refused
    lines = unit.report(count).splitlines()
    assert [[int(n) for n in re.findall(r"\d+", line)] for line in lines[1:-1]] == [
        [count.rows],
        [count.test_rows],
        [count.not_usable],
        [unit.MAX_QUERY_CHARS, count.too_long],
        [count.mark_unknown],
        list(_tally(each)),
        list(_tally(once)),
    ]


# ---------------------------------------------------------------------------
# the module itself
# ---------------------------------------------------------------------------
def test_r30_the_category_words_are_the_apps_own():
    unit = _unit()
    extraction = importlib.import_module("app.services.extraction_service")
    assert isinstance(unit.CATEGORY_WORDS, frozenset)
    assert unit.CATEGORY_WORDS == extraction._CANONICAL_CATEGORIES
    assert (unit.PERFUME_WORD, unit.OTHER_WORD) == ("fragrances", "other")
    assert {unit.PERFUME_WORD, unit.OTHER_WORD} <= unit.CATEGORY_WORDS


def test_r31_the_module_imports_and_names_nothing_more():
    _unit()
    nodes = list(ast.walk(_tree(UNIT_REL)))
    imports = []
    names = set()
    own_name = False
    for node in nodes:
        if isinstance(node, ast.Import):
            imports.extend(("", alias.name, alias.asname) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            imports.extend((module, item.name, item.asname) for item in node.names)
        elif isinstance(node, ast.Name):
            names.add(node.id)
            own_name = own_name or node.id == "__name__"
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
    typing_names = [item for item in imports if item[0] == "typing"]
    others = [item for item in imports if item[0] != "typing"]
    assert typing_names
    assert sorted(others, key=lambda item: item[:2]) == UNIT_IMPORTS
    assert names & FORBIDDEN_NAMES == set()
    assert not own_name
    bare = [n for n in nodes if isinstance(n, ast.Name) and n.id == "_gate"]
    asked = [
        node.attr
        for node in nodes
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "_gate"
    ]
    assert set(asked) == ASKED_OF_THE_CHECK
    assert len(asked) == len(bare)


def test_r32_the_format_list_holds_both_files():
    _unit()
    listed = (ROOT / FORMAT_LIST_REL).read_text(encoding="utf-8").splitlines()
    assert [listed.count(rel) for rel in (UNIT_REL, TEST_REL)] == [1, 1]


# ---------------------------------------------------------------------------
# what holds before the module and after it
# ---------------------------------------------------------------------------
def test_k01_each_route_hands_over_one_text():
    handed = []
    for _function, calls in _asking_routes():
        for call in calls:
            assert isinstance(call.args[0], ast.List)
            handed.append(ast.unparse(call.args[0]))
    assert sorted(handed) == ["[body.query]", "[q]", "[q]"]


def test_k02_the_answers_do_not_depend_on_the_switch(monkeypatch):
    check = _check()
    monkeypatch.delenv(SWITCH, raising=False)
    assert not check.fragrance_only_gate_enabled()
    off = [(text, check.evaluate([text]).outcome) for text, _ in ANSWERS]
    monkeypatch.setenv(SWITCH, "true")
    assert check.fragrance_only_gate_enabled()
    on = [(text, check.evaluate([text]).outcome) for text, _ in ANSWERS]
    assert off == list(ANSWERS)
    assert on == list(ANSWERS)


def test_k03_two_spellings_with_the_same_words_get_one_answer():
    check = _check()
    for text, answer in ANSWERS:
        spelled = text.upper() + " !"
        assert spelled != text
        assert check.normalize(text)
        assert check.normalize(spelled) == check.normalize(text)
        assert check.evaluate([text]).outcome == answer
        assert check.evaluate([spelled]).outcome == answer


def test_k04_a_missing_word_list_refuses_nothing_in_silence(monkeypatch, tmp_path):
    check = _check()
    monkeypatch.setenv(PATH_KNOB, str(tmp_path / "absent.json"))
    assert not check.load_lexicon().terms
    assert check.evaluate([LIP]).outcome == "proceed"


def _fits(pattern, rel):
    bare = pattern.lstrip("!").lstrip("/")
    return fnmatchcase(rel, bare) or rel.startswith(bare.rstrip("/") + "/")


def test_k05_no_watch_list_fits_the_new_files():
    paths = [*ROOT.glob("railway*.json"), *ROOT.glob("*/railway*.json")]
    assert ROOT / "backend" / "railway.json" in paths
    patterns = []
    for path in sorted(paths):
        data = json.loads(path.read_text(encoding="utf-8"))
        patterns.extend((data.get("build") or {}).get("watchPatterns") or [])
    assert patterns
    fitting = [p for p in patterns if _fits(p, UNIT_REL) or _fits(p, TEST_REL)]
    assert fitting == []


def test_k06_nothing_else_names_the_module():
    paths = [
        path
        for folder in ("app", "scripts")
        for path in (ROOT / folder).rglob("*")
        if path.suffix in SOURCE_KINDS and "__pycache__" not in path.parts
    ]
    for folder in (ROOT, ROOT / "backend", ROOT / "landing"):
        for pattern in ("railway*.json", "railway*.toml", "Procfile"):
            paths.extend(folder.glob(pattern))
    paths.extend((ROOT / ".github" / "workflows").glob("*.y*ml"))
    assert ROOT / ROUTES_REL in paths
    assert ROOT / "railway.json" in paths
    named = [
        path.relative_to(ROOT).as_posix()
        for path in paths
        if path != ROOT / UNIT_REL
        and re.search(r"\bgate_count\b", path.read_text("utf-8", errors="replace"))
    ]
    assert named == []
