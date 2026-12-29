"""LOG-RED and LOG-RED-2: what a log line shows in place of a typed text.

typed_text_tag(text) gives "query_hash=<12 hex digits, or none> length=<n>": a keyed code and the
length, never the text itself. One text has one code, so the tagged lines of one request can be
found together. The key is the pepper that the device keys use; it is read per call, never logged.

The box (LOG-RED-2) holds the typed texts of ONE request and the names made from them.
RequestIDMiddleware opens it, the routes and the comparison fill it, and the log formatter asks
hide() for every line: a noted text in it, however it is written, becomes typed_a:<code> or
typed_b:<code> (the two products), typed_ab:<code of a> (a name that both have) or typed_q:<code>
(the whole request text). The box is one object per request, never stored and never reset: a
stream, a task or a thread that carries the request's context sees it. A line of a request whose
box holds a text also gets the box's own short id.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import os
import re
import secrets
import unicodedata
from bisect import bisect_right
from contextvars import ContextVar
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

from app.utils import request_context as _request_context

#: stands in front of the text, so that no other code made with the same key can be equal
_LABEL = "typed-text:v1:"
#: a text with fewer letters and digits than this is left alone
MIN_LETTERS = 3
#: a text that a line cuts off counts from this many characters on
CUT_FROM = 40
#: a longer text is not read, so that no text can cost much: the lines of its request are withheld
MOST_CHARACTERS = 2_000


def _key() -> Optional[bytes]:
    """The key, or None when it is not set, blank, or no text that UTF-8 can encode."""
    pepper = (os.getenv(_request_context.PEPPER_ENV) or "").strip()
    try:
        return pepper.encode("utf-8") or None
    except UnicodeError:
        return None


def typed_text_keyed() -> bool:
    """True when the tags carry a code. app.main logs it once at startup."""
    return _key() is not None


def typed_text_code(text: Any) -> Optional[str]:
    """The whole keyed code of ``text``, 64 hex digits, for a stored row; a tag shows the first
    twelve. None without a key, for an empty text and for one that UTF-8 cannot encode. Never
    raises."""
    key = _key()
    if isinstance(text, str) and text and key:
        try:
            message = (_LABEL + text).encode("utf-8")
            return hmac.new(key, message, hashlib.sha256).hexdigest()
        except UnicodeError:
            pass
    return None


def _code(typed: str) -> str:
    """The code of a text in a log line: its first twelve digits, or none."""
    return (typed_text_code(typed) or "none")[:12]


def typed_text_tag(text: Any) -> str:
    """The tag of ``text``. Never raises."""
    typed = text if isinstance(text, str) else ""
    return "query_hash=%s length=%d" % (_code(typed), len(typed))


# ------------------------------------------------------------------ a text as its letters and digits
_WORD = re.compile(r"[^\W_]+")
#: the same, with the ways a line may write a character: \u0639, \U0001f600, \xa0, \n and %D8%B9
_PIECE = re.compile(
    r"((?:(?<!\\)\\++u[0-9a-fA-F]{4})+)|\\U(00(?:0[0-9a-fA-F]|10)[0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})"
    r"|\\[bfnrt]|((?:%[0-9a-fA-F]{2})+)|([^\W_]+)"
)
#: one unit of it; a text that was written twice has more than one backslash in front
_UNIT = re.compile(r"\\+u([0-9a-fA-F]{4})")
_Piece = Tuple[str, int, int]


#: Arabic letters that the app's own name readers treat alike, the line that stretches a word, and
#: the Turkish i without a dot, whose capital is I
_ALIKE = {
    0x0629: 0x0647,  # teh marbuta, as heh
    0x0649: 0x064A,  # alef maksura, as yeh
    0x06CC: 0x064A,  # Persian yeh
    0x06A9: 0x0643,  # Persian kaf
    0x0671: 0x0627,  # alef wasla
    0x0621: None,  # a hamza of its own
    0x0640: None,  # tatweel
    0x0131: "i",
}


@functools.lru_cache(maxsize=4096)
def _fold(char: str) -> str:
    """One character as it is compared: no case, no accent, digits of every script alike; nothing
    for a character that is no letter and no digit."""
    if not char.isalnum():
        return ""
    plain = unicodedata.normalize("NFKD", char).casefold().translate(_ALIKE)
    return "".join(str(unicodedata.decimal(c, c)) for c in plain if c.isalnum())


def _escaped(match: "re.Match[str]") -> Iterable[Tuple[str, int]]:
    """The characters behind an escape and the length of each one in the line."""
    if match.group(1):
        units = list(_UNIT.finditer(match.group(1)))
        raw = b"".join(int(u.group(1), 16).to_bytes(2, "little") for u in units)
        sizes = (len(u.group()) for u in units)
        for char in raw.decode("utf-16-le", "surrogatepass"):
            yield char, next(sizes) + (next(sizes) if ord(char) > 0xFFFF else 0)
    elif match.group(2) or match.group(3):
        code = match.group(2) or match.group(3)
        yield chr(int(code, 16)), len(code) + 2
    elif match.group(4):
        raw = bytes.fromhex(match.group(4).replace("%", ""))
        for char in raw.decode("utf-8", "surrogateescape"):
            yield char, 3 * len(char.encode("utf-8", "surrogateescape"))


def _pieces(text: str) -> List[_Piece]:
    """(folded letters, start, end) in the order of the text: one piece per run of plain letters
    and digits, one per character for every other script and for an escape."""
    out: List[_Piece] = []
    for match in _PIECE.finditer(text):
        at, run = match.start(), match.group(5)
        if run and run.isascii():
            out.append((run.lower(), at, match.end()))
            continue
        for char, size in ((c, 1) for c in run) if run else _escaped(match):
            folded = _fold(char)
            if folded:
                out.append((folded, at, at + size))
            at += size
    return out


def _flat(text: str, escapes: bool = True) -> str:
    """All letters and digits of a text in one run, folded; an escape counts as its character."""
    if escapes and ("%" in text or "\\" in text):
        return "".join(piece[0] for piece in _pieces(text))
    joined = "".join(_WORD.findall(text))
    return joined.lower() if joined.isascii() else "".join(map(_fold, joined))


class _Places:
    """The way back from a place in the flat run to the line."""

    def __init__(self, text: str) -> None:
        self.pieces = _pieces(text)
        self.flat = "".join(piece[0] for piece in self.pieces)
        self.starts: List[int] = []
        at = 0
        for piece in self.pieces:
            self.starts.append(at)
            at += len(piece[0])

    def _find(self, at: int) -> Tuple[int, int]:
        index = bisect_right(self.starts, at) - 1
        return index, at - self.starts[index]

    def border(self, at: int) -> bool:
        """True when a word begins or ends at this place: an end of the line, a character between
        two words ("_" is one), or a change between letters and digits."""
        if at <= 0 or at >= len(self.flat):
            return True
        if self.flat[at - 1].isdigit() != self.flat[at].isdigit():
            return True
        index, inside = self._find(at)
        return not inside and self.pieces[index - 1][2] != self.pieces[index][1]

    def start(self, at: int) -> int:
        index, inside = self._find(at)
        folded, start, end = self.pieces[index]
        return start + inside if len(folded) == end - start else start

    def end(self, at: int) -> int:
        index, inside = self._find(at - 1)
        folded, start, end = self.pieces[index]
        return start + inside + 1 if len(folded) == end - start else end


# ------------------------------------------------------------------ the box of one request
#: these count on their own, also when a line shows only a part of the text: a mail address, and a
#: number of seven or more digits, in one run or with other characters between them (a phone number)
_MAIL = re.compile(r"[\w.+-]{1,64}@[\w.-]+")
_NUMBER = re.compile(r"\d(?:[\W_]{0,5}\d){6,}")
_LEAST_DIGITS = 7
#: "+973 0011 2233 100" is the number, with the country and with the size that follows it: every run
#: of its groups counts, up to this many groups
_MOST_GROUPS = 12
#: a long text counts from the letters of its first CUT_FROM characters on, but from this many
_LEAST_HEAD = 12


class _Entry(NamedTuple):
    slot: str  # "a", "b", "q"; "ab" for a text of both products
    head: str  # what is looked for: the whole text, of a long text its beginning
    flat: str
    private: bool


def _private(text: str) -> Iterable[str]:
    """The parts of a text that count on their own."""
    for word in text.split():
        if "@" in word[1:-1]:
            yield word
            yield from _MAIL.findall(word)
    for number in _NUMBER.findall(text):
        yield number
        groups = re.findall(r"\d+", number)
        for first in range(len(groups) if len(groups) <= _MOST_GROUPS else 0):
            for last in range(first, len(groups)):
                part = "".join(groups[first : last + 1])
                if len(part) >= _LEAST_DIGITS:
                    yield part


def _entries(slot: str, text: str) -> Iterable[_Entry]:
    """What is looked for in a line: the text; of a long one also what is left of it from each later
    word on, since a line can leave out its beginning; and the parts that count on their own.
    """
    long = len(text) > CUT_FROM

    def entry(flat: str, start: int = 0, escapes: bool = True) -> _Entry:
        first = len(_flat(text[start : start + CUT_FROM], escapes))
        head = flat[: max(first, _LEAST_HEAD)] if long else flat
        return _Entry(slot, head, flat, False)

    places = _Places(text)
    entries = [entry(places.flat)]
    for at in places.starts[1:] if long else ():
        if len(text) - places.start(at) < CUT_FROM:
            break
        if places.border(at):
            entries.append(entry(places.flat[at:], places.start(at)))
    # one entry per beginning: a text that repeats itself costs no more than another
    yield from {e.head: e for e in reversed(entries)}.values()
    if "%" in text or "\\" in text:  # "%41" can be just these characters
        yield entry(_flat(text, False), escapes=False)
    for part in map(_flat, _private(text)):
        yield _Entry(slot, part, part, True)


class BoxFault(Exception):
    """A box could not take a text. It says why, in this module's own words or as the type of the
    error, and never holds a text."""


class _Box:
    __slots__ = ("rid", "slots", "entries", "broken")

    def __init__(self) -> None:
        self.rid = ""
        #: slot letter -> the code and the length of its first text
        self.slots: Dict[str, Tuple[str, int]] = {}
        self.entries: Tuple[_Entry, ...] = ()
        self.broken = ""  # why the lines of this request are withheld

    def add(self, slot: str, text: Any) -> None:
        if not isinstance(text, str) or not text.strip():
            return
        self.rid = self.rid or secrets.token_hex(4)
        if len(text) > MOST_CHARACTERS:
            self.broken = "text too long"
            return
        for letter in slot:
            if letter not in self.slots:
                self.slots[letter] = (_code(text), len(text))
        known = {(entry.flat, entry.private): entry for entry in self.entries}
        for entry in _entries(slot, text):
            if len(entry.flat) >= MIN_LETTERS:
                key = entry.flat, entry.private
                known[key] = _shared(known.get(key, entry), entry)
        self.entries = tuple(known.values())

    def token(self, slot: str) -> str:
        return "typed_%s:%s" % (slot, self.slots[slot[0]][0])


def _shared(one: _Entry, other: _Entry) -> _Entry:
    """Two entries with the same letters as one: "ab" when both products have the text. A
    product's own letter says more than the "q" of the whole request text. The shorter beginning
    counts: a line cuts a text with wider gaps after fewer letters."""
    letters = "".join(sorted(set(one.slot + other.slot) - {"q"}))
    return one._replace(slot=letters or "q", head=min(one.head, other.head, key=len))


_BOX: ContextVar[Optional[_Box]] = ContextVar("typed_text_box", default=None)


def open_box() -> None:
    """One new box for this request. RequestIDMiddleware, the outermost, calls it."""
    _BOX.set(_Box())


def note(slot: str, *texts: Any) -> None:
    """Notes texts for one slot: "q" the whole request text, "a" and "b" the products. Nothing
    happens outside a request. Never raises: after a fault the lines of this request are withheld.
    """
    box = _BOX.get()
    if box is None:
        return
    try:
        for text in texts:
            box.add(slot, text)
    except Exception as exc:  # noqa: BLE001 -- a log helper never breaks a request
        box.broken = type(exc).__name__


def note_names(products: Any) -> None:
    """Notes the names of a product list (as parsed, corrected or read from a photo)."""
    box = _BOX.get()
    if box is None:
        return
    try:
        for index, product in enumerate(products or ()):
            if not isinstance(product, dict):
                continue
            slot = "abcdefgh"[min(index, 7)]
            brand, name = product.get("brand") or "", product.get("name") or ""
            size = product.get("variant") or product.get("size_or_count") or ""
            named = "%s %s" % (brand, name)
            texts = (product.get("search_query"), named, name, "%s %s" % (named, size))
            for text in texts if name else texts[:1]:
                box.add(slot, text)
    except Exception as exc:  # noqa: BLE001 -- a log helper never breaks a request
        box.broken = type(exc).__name__


def note_typed_houses(products: Any, resolution: Any) -> None:
    """Notes the name that the resolver wrote for a side whose house only the typed name gave. All
    its other names come from the catalogue and stay readable."""
    box = _BOX.get()
    if box is None:
        return
    try:
        for slot, product, side in zip("ab", products, resolution.sides):
            if side.typed_brand:
                box.add(slot, product.get("search_query"))
                box.add(slot, "%s %s" % (product.get("brand"), product.get("name")))
    except Exception as exc:  # noqa: BLE001 -- a log helper never breaks a request
        box.broken = type(exc).__name__


def note_shortened(source: Any, shortened: Any) -> None:
    """Notes a text that was made shorter, in the slot of the noted text it was made from."""
    box = _BOX.get()
    if box is None or source == shortened:
        return
    try:
        before, after = _flat(source), _flat(shortened)
        made_from = [
            entry
            for entry in box.entries
            if not entry.private and entry.flat in before and entry.flat not in after
        ]
        if made_from:
            box.add(max(made_from, key=lambda e: len(e.flat)).slot, shortened)
    except Exception as exc:  # noqa: BLE001 -- a log helper never breaks a request
        box.broken = type(exc).__name__


def compare_key() -> str:
    """The fields of the one early line of a comparison: the codes and lengths of the noted texts
    and the id that the phone gave this comparison (checked by request_context), or none.
    """
    box = _BOX.get()
    slots = box.slots if box is not None else {}
    fields = [
        "%s=typed_%s:%s %s_len=%d" % (slot, slot, code, slot, length)
        for slot, (code, length) in sorted(slots.items())
    ]
    fields.append("request=%s" % (_request_context.compare_request_id() or "none"))
    return " ".join(fields)


def request_mark() -> Optional[str]:
    """The short id of this request's box, or None while the box holds no text. Raises when the box
    is broken: the formatter then withholds the line."""
    box = _BOX.get()
    if box is None:
        return None
    if box.broken:
        raise BoxFault(box.broken)
    return box.rid or None


def hide(text: str, private_only: bool = False) -> str:
    """``text`` with the noted texts of this request replaced by their tokens."""
    box = _BOX.get()
    if box is None:
        return text
    entries = [e for e in box.entries if e.private or not private_only]
    return _hide(text, entries, box) if entries else text


def _hide(text: str, entries: List[_Entry], box: _Box) -> str:
    flat = _flat(text)
    hits: List[Tuple[int, _Entry]] = []
    for entry in entries:
        at = flat.find(entry.head)
        while at >= 0:
            hits.append((at, entry))
            at = flat.find(entry.head, at + 1)
    if not hits:
        return text
    places = _Places(text)
    spans: List[Tuple[int, int, str]] = []
    for at, entry in hits:
        end = _end(places, at, entry) if places.border(at) else at
        if end > at:
            spans.append((at, end, box.token(entry.slot)))
    out: List[str] = []
    done = 0
    for at, end, token in _merged(spans):
        out += [text[done : places.start(at)], token]
        done = places.end(end)
    return "".join(out) + text[done:]


def _end(places: _Places, at: int, entry: _Entry) -> int:
    """Where the text ends whose beginning stands at ``at``; ``at`` itself when it is another text."""
    end = at + _same(places.flat[at : at + len(entry.flat)], entry.flat)
    whole = end - at == len(entry.flat)
    if whole and places.border(end):
        return end
    if entry.head == entry.flat:
        return at
    if not whole:
        # cut off: the next word of the line may only begin like the next word of the text
        last = end
        while not places.border(last):
            last -= 1
        if last - at >= len(entry.head):
            return last
    while not places.border(end):  # the rest of the word goes with it
        end += 1
    return end


def _same(one: str, other: str) -> int:
    """How many characters two texts share from their beginning."""
    low, high = 0, min(len(one), len(other))
    while low < high:
        middle = (low + high + 1) // 2
        if one[:middle] == other[:middle]:
            low = middle
        else:
            high = middle - 1
    return low


def _merged(spans: List[Tuple[int, int, str]]) -> List[Tuple[int, int, str]]:
    """The spans from left to right, the longer one first and a product before the whole request
    text; what overlaps becomes one span."""
    out: List[Tuple[int, int, str]] = []
    for at, end, token in sorted(spans, key=lambda s: (s[0], -s[1], s[2])):
        if out and at < out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]), out[-1][2])
        else:
            out.append((at, end, token))
    return out
