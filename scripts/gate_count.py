"""Counts of what rule 1 of the fragrance-only check would refuse.

The caller hands in rows: a text, and if known a category word and a test mark. Each
text that is counted is given to the check's own function
(app/services/category_gate.py); the word list and the rules of the check are not
copied here. What comes back is counts only: seen, refused, and of the refused how many
are filed as perfume, once for every time a text was asked and once for all texts that
the check reads as the same words. A number that cannot be known is None, never 0.

No text, no category word and no id of a row comes out, in an answer, in an error of
this module or in a printed row. An error that the caller's rows raise while they are
taken ends the count under its type name only. Two things pass through as they are: an
error raised when the walk over the rows is opened, before the first row, and an
interrupt of the program. This module prints and logs nothing; the check itself may log
one warning, without a text, when its word list cannot be read. Rules 2 and 3 need the
resolved products and are not counted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Set, Tuple

from app.services import category_gate as _gate

#: The longest query the text routes accept. A longer text is not a query they could
#: have taken, so it is never handed over.
MAX_QUERY_CHARS = 500
PERFUME_WORD = "fragrances"
OTHER_WORD = "other"
#: The app's canonical categories. Any other word counts as no category.
CATEGORY_WORDS = frozenset(
    {
        "electronics",
        "grocery",
        "supplements",
        "other",
        "makeup",
        "skincare",
        "haircare",
        "fragrances",
        "fashion",
    }
)
#: The one word list a count is made with.
WORD_LIST = Path(__file__).resolve().parents[1] / "data" / "fragrance_lexicon.json"

#: The states of a count. Only OK carries numbers.
OK = "ok"
NOT_DEFAULT = "word_list_not_default"
NOT_READ = "word_list_not_read"
CHANGED = "word_list_changed"

_REFUSE = "refuse"
_PROCEED = "proceed"
#: Stands for "no more rows".
_END = object()
_NO_COUNT_LINES = {
    NOT_DEFAULT: "Not measured: the word list is not the repository's own.\n",
    NOT_READ: "Not measured: the word list could not be read.\n",
    CHANGED: "Not measured: the word list changed during the count.\n",
}


@dataclass(frozen=True)
class QueryRow:
    """One text with what is known about it. ``is_test`` is True for test traffic,
    False for real traffic and None when nobody classified it. None of the three is
    part of a printed row."""

    text: Any = field(repr=False)
    category: Any = field(default=None, repr=False)
    is_test: Any = field(default=None, repr=False)


@dataclass(frozen=True)
class Tally:
    """Counts over one set of queries. ``refused_perfume`` is None when it is not
    known: nothing was refused, or a refused query has no category word."""

    seen: int
    refused: int
    refused_perfume: Optional[int]
    refused_other: int
    refused_no_category: int


@dataclass(frozen=True)
class GateCount:
    """The whole answer. With any status but OK every other field is None."""

    status: str
    rows: Optional[int]
    test_rows: Optional[int]
    not_usable: Optional[int]
    too_long: Optional[int]
    mark_unknown: Optional[int]
    each_time: Optional[Tally]
    once: Optional[Tally]


class GateCallFailed(RuntimeError):
    """The check or the caller's rows raised, or the check gave an answer that is
    neither of its two words, or two answers for the same words. The message is a type
    name or "outcome", never a text.
    """


def _ask(function: Callable[..., Any], *args: Any) -> Any:
    """What ``function`` answers. A failure ends the count under its type name only.

    The new error is raised after the except block has ended: inside it, the first
    error, whose message may hold the text, would hang on the new one."""
    try:
        return function(*args)
    except Exception as exc:  # noqa: BLE001 - any failure ends the count
        failed = type(exc).__name__
    raise GateCallFailed(failed)


def _word_list_path() -> Path:
    return _gate.lexicon_path().resolve()


def _word_list() -> Any:
    return _gate.load_lexicon()


def _terms(word_list: Any) -> Any:
    return word_list.terms


def _outcome(text: str) -> Any:
    """The check's answer for one text, handed over alone as the text routes do."""
    return _gate.evaluate([text]).outcome


def _key(text: str) -> Tuple[str, ...]:
    """The words of a text as the check reads them: the same words, the same query."""
    return tuple(_gate.normalize(text))


def _category_word(category: Any) -> Optional[str]:
    """The canonical word exactly as written, else None. No word is guessed."""
    if type(category) is str and category in CATEGORY_WORDS:
        return category
    return None


def _tally(answers: List[Tuple[bool, Optional[str]]]) -> Tally:
    """The counts over (refused, category word) pairs. One refused query without a
    word takes the perfume number away: a part count would read as a low one."""
    words = [word for refused, word in answers if refused]
    no_category = words.count(None)
    known = len(words) > 0 and no_category == 0
    return Tally(
        seen=len(answers),
        refused=len(words),
        refused_perfume=words.count(PERFUME_WORD) if known else None,
        refused_other=words.count(OTHER_WORD),
        refused_no_category=no_category,
    )


def _no_count(status: str) -> GateCount:
    return GateCount(
        status=status,
        rows=None,
        test_rows=None,
        not_usable=None,
        too_long=None,
        mark_unknown=None,
        each_time=None,
        once=None,
    )


def _count(rows: Iterator[QueryRow]) -> GateCount:
    """The count itself. Its frame holds texts and words while it runs.

    Row, text and category word are taken by their exact type: a child class could
    give a false length, or another text at the next look."""
    if _ask(_word_list_path) != WORD_LIST.resolve():
        return _no_count(NOT_DEFAULT)
    first_list = _ask(_word_list)
    if not _ask(_terms, first_list):
        return _no_count(NOT_READ)

    seen_rows = test_rows = not_usable = too_long = mark_unknown = 0
    each_time: List[Tuple[bool, Optional[str]]] = []
    refused_by_key: Dict[Tuple[str, ...], bool] = {}
    words_by_key: Dict[Tuple[str, ...], Set[str]] = {}

    while (row := _ask(next, rows, _END)) is not _END:
        seen_rows += 1
        if type(row) is not QueryRow:
            not_usable += 1
            continue
        if row.is_test is True:
            test_rows += 1
            continue
        if row.is_test is not False and row.is_test is not None:
            not_usable += 1
            continue
        if type(row.text) is not str:
            not_usable += 1
            continue
        if len(row.text) > MAX_QUERY_CHARS:
            too_long += 1
            continue
        if not row.text.strip():
            not_usable += 1
            continue
        if row.is_test is None:
            mark_unknown += 1

        outcome = _ask(_outcome, row.text)
        if outcome not in (_REFUSE, _PROCEED):
            raise GateCallFailed("outcome")
        # By identity: a list that was read again is equal, but it is another object.
        if _ask(_word_list) is not first_list:
            return _no_count(CHANGED)
        refused = outcome == _REFUSE
        word = _category_word(row.category)
        each_time.append((refused, word))

        key = _ask(_key, row.text)
        if refused_by_key.setdefault(key, refused) != refused:
            raise GateCallFailed("outcome")
        words = words_by_key.setdefault(key, set())
        if word is not None:
            words.add(word)

    # A change after the last counted row is seen here.
    if _ask(_word_list) is not first_list:
        return _no_count(CHANGED)

    once: List[Tuple[bool, Optional[str]]] = []
    for key, refused in refused_by_key.items():
        words = words_by_key[key]
        once.append((refused, next(iter(words)) if len(words) == 1 else None))
    return GateCount(
        status=OK,
        rows=seen_rows,
        test_rows=test_rows,
        not_usable=not_usable,
        too_long=too_long,
        mark_unknown=mark_unknown,
        each_time=_tally(each_time),
        once=_tally(once),
    )


def count_refusals(rows: Iterable[QueryRow]) -> GateCount:
    """Count what rule 1 would refuse among ``rows``, which is walked once.

    There is no count at all when the word list is not the repository's own, holds no
    word, or is read again during the count: the check takes a missing list as an empty
    one and then refuses nothing, which would read as a true zero."""
    # Outside the try: a value that is not iterable raises TypeError as it is.
    rows = iter(rows)
    try:
        return _count(rows)
    except GateCallFailed as exc:
        failed = exc.args[0]
    # Raised anew: the frames of the first error hold the text and its words.
    raise GateCallFailed(failed)


def _tally_line(name: str, tally: Tally) -> str:
    perfume = tally.refused_perfume
    shown = "not measured" if perfume is None else perfume
    return (
        f"{name}: seen {tally.seen}, refused {tally.refused}; of the refused: "
        f"perfume {shown}, other {tally.refused_other}, "
        f"no category {tally.refused_no_category}\n"
    )


def report(count: GateCount) -> str:
    """The counts as a fixed text, returned and not printed. No rate and no advice."""
    if count.status != OK:
        return _NO_COUNT_LINES[count.status]
    return (
        "What rule 1 of the fragrance-only check would refuse. Counts only.\n"
        f"rows handed in: {count.rows}\n"
        f"left out, test rows: {count.test_rows}\n"
        f"left out, no usable row: {count.not_usable}\n"
        f"left out, longer than {MAX_QUERY_CHARS} characters: {count.too_long}\n"
        f"counted, test mark unknown: {count.mark_unknown}\n"
        + _tally_line("each time asked", count.each_time)
        + _tally_line("each query once", count.once)
        + "Rules 2 and 3 are not counted.\n"
    )
