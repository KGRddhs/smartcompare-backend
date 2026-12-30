"""The readers: what one shop title says of form, shade, size, SPF, strength and pack.

The readers run in one fixed order, and each takes out what it read, so a later one
never reads it again. What was taken leaves a mark in the text: two words that stood
apart never become neighbours. What cannot be read safely is a hold word, never a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import (
    Any,
    Dict,
    Iterable,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Set,
    Tuple,
)

from .lists import (
    ARABIC,
    BRAND_HOLD,
    CLOSE,
    CLOSED,
    DOTS,
    GLUED,
    KIND_HOLDS,
    KNOWN_GLUE,
    LISTING_HOLDS,
    OPEN,
    SHUT,
    SOFT_HOLDS,
    Form,
    Rules,
    arabic_phrases,
    field_text,
    fold,
    listed,
    longest_phrase,
    plain,
    refines,
    spaced,
    strange_numbers,
    word_source,
    words_of,
)

HOLD_ORDER = KIND_HOLDS + LISTING_HOLDS + (BRAND_HOLD,)

#: the longest text that is read, counted as it comes in and once more as the fold
#: writes it: a title, an option text, a field, a value of a list of shades and a
#: shopper's words
MOST_SIGNS = 1000
#: the most values of a list of shades that is read
MOST_SHADES = 100

# The marks. The fold takes every control character out of a text, one written as a
# character reference too, and the marks are set behind it: none can come from a shop.
GAP = "\x01"  # something was read here
SEP = "\x02"  # a separator
OPTION = "\x03"  # the option text starts here
SIZE = "\x04"  # a measure stood here
FORM = "\x05"  # a form phrase stood here
CODE = "\x06"  # the word right behind is a shade code
HIDDEN = "\x07"  # a character the form reader must not see
#: joins the words of a form phrase that is one word of the name, "eyeXpencil", until
#: the name is read. The fold leaves no capital letter, so none comes from a shop
JOINT = "X"

ML_PER_FLOZ = 29.5735
G_PER_OZ = 28.3495
#: how far two units of one amount may lie apart
SAME_AMOUNT = 0.03
#: no title prints one amount in more ways than this
MOST_AMOUNTS = 8
#: a key holds no more phrases of protection than this, in the order of their text
MOST_UVA_PHRASES = 3
#: what a number of hundreds of digits is read as; it is no size
ENDLESS = float("inf")
#: a higher percent is never the strength of an active
STRONGEST = 50

_LATIN = re.compile("[a-z\u00df-\u024f]")
_NO_TEXT = ("default title", "default", "-")
_SEPARATOR = re.compile(r" - |\||, ")
_GIFT_END = re.compile("[)\x02\x03]")
#: the plus of "SPF50+" or "PA++++" is no part of the gift behind it
_OWN_PLUS = re.compile(r"(?<=[\d+])\+ ?")
_SINGLE = re.compile(r"(?<!\w)pack[ -]of[ -]1(?!\.?\d)")
_MULTI = re.compile(
    r"(?<![\w.,])\d{1,2} ?[x\u00d7](?= ?\d|\W|$)"
    r"|(?<!\w)[x\u00d7] ?\d{1,2}(?![\w.,])"
    r"|(?<![\w+.])\d ?\+ ?\d(?![\w.])"
    r"|(?<!\w)pack[ -]of[ -]\d+"
    r"|(?<![\w.])\d{1,2}[ -]?packs?(?!\w)"
)
_LONE_X = re.compile(r"(?<!\w)[x\u00d7](?!\w)")
#: "v2", "v1.2", "gen 2", "2nd generation"
_VERSION = re.compile(
    r"(?<![\w.,/+-])(?:v(\d{1,2}(?:\.\d{1,2})?)|gen(?:eration)?[ -]?(\d{1,2})"
    r"|(\d)(?:st|nd|rd|th)[ -]gen(?:eration)?)(?![\w%]|[.,/-]\d)"
)
#: a plus that is glued to no word, and one with nothing of the name behind it
_FREE_PLUS = re.compile(r"(?<![\w+])\+")
_LAST_PLUS = re.compile(r"(?<![\w+])\+(?=[ \x01]*(?:[\x02-\x05)\]]|$))")
#: a plus glued to the front of a word, "+c" and "(+c)", and one that stands behind
#: blanks
_FRONT_PLUS = re.compile(r"(?<![\w+)\]%])\+(?=[^\W\d_])")
_PLUS_APART = re.compile(r" +\+")
_UVA = re.compile(r"(?<!\w)pa ?(\+{1,4})(?!\+)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_PERCENT_COMMA = re.compile(r"(?<=\d),(?=\d{1,2} ?%)")
_PERCENT_WORD = re.compile(r"[\d.+:_]+pct")
#: a percent that was read and stays in the name; it is no part of a shade's name
_PERCENT_LEFT = re.compile(r"(?<![\w.])\d+(?:\.\d+)?pct(?!\w)")
#: a comma that is left is no sure point: before three digits, or with none before it
_UNSURE_PERCENT = r"(?:\d+|(?<![\w)\]%+])|(?<=\s\+)),\d+ ?%"
_PERCENT_PARTS = re.compile(
    CLOSED
    + " ?%|"
    + _UNSURE_PERCENT
    + r"|(?:\d+(?:\.\d+)?|(?<!\w)\.\d+) ?%|[^\W_]+|[\x01-\x05]"
)

_GLUED = r"\d{1,3}[a-z]\d{0,2}|[a-z]\d{1,3}"
_CODE = re.compile(
    r"(?<![\w\x06])(?<!\d[.,])(?!(?<=(?<!\w)\.)\d)"
    r"(?:" + _GLUED + r")(?![\w%])(?!\.\d)"
)
_CLOSING_CODE = re.compile(r"\d{1,4}|" + _GLUED)
#: "3 in 1" names no shade
_BEFORE = r"(?<!\w)(?<!\d[.,])(?<!\d[ -]in[ -])(?:(?:no\.?|shade|#) ?)?"
_SHADE_CODE = re.compile(
    _BEFORE + r"(\d{1,4}(?:\.\d)?|" + _GLUED + r")(?![\w%])(?!\.\d)"
)
#: the end of the title, or right before the measure
_PLACE = r"(?=[^\w\x01-\x07]*(?:\x04|$))"
_NAME = r"[^\W\d_]+(?:[ -][^\W\d_]+)*(?!\w)"
#: a word of the name beside one that says what is absent: "talc free", "no talc",
#: "free from talc", "free of talc", "no added talc". It holds a letter, no closed
#: number, and is no such word itself
_BINDS = "(?:free|from|no|not|non|without)"
#: nor a percent: "10%free"
_ABSENT = r"(?!%s(?![^\W_])|[\d.]+pct(?!\w))" % _BINDS
_ABSENT += r"(?=\d*[^\W\d_])[^\W_A-Z%s]+\+*(?![\w+])" % SHUT[1:-1]
_BOUND = re.compile(
    r"(?<![\w+])(?:(free[ -](?:from|of)|no(?:[ -]added)?|not|non|without)[ -](%s)"
    r"|(%s)[ -](free)(?![\w+]|[ -](?:from|of)(?!\w)))" % (_ABSENT, _ABSENT)
)
#: the two of them that hold a small word
_WIDE_BOUND = re.compile(r"(?:free[ -]of|no[ -]added)(?!\w)")
#: words with a digit, and the signs that join them to one number
_ATOM = r"(?=[^\W\d_]*\d)[^\W_]+"
_RUN = re.compile(r"(?<!\w)" + _ATOM + r"(?:\+?[.,/-]+" + _ATOM + ")*")
_ATOMS = re.compile("[^\\W_]+")
_OWN_WORD = re.compile(r"[^\W\d_]{3}")
#: "1.5", "1.5n", "0.55mm": a decimal that is read, or is one word of the name
_DECIMAL = re.compile(r"\d+\.(?:\d|\d+[^\W\d_]+)")
_ONE_PERCENT = re.compile(r"\d*[.,]?\d+")
_ONE_COMMA = re.compile(r"\d+[.,]\d+")
_IS_CLOSED = re.compile(CLOSED)
_SHUT = re.compile(SHUT)
_ANY_DIGIT = "[" + "0123456789".translate(CLOSE) + "]"
_DIGIT = re.compile(r"\d|" + _ANY_DIGIT)
#: a closed number where a title has its shade; "0,5mm" is a width
_CLOSED_IN_PLACE = re.compile(
    CLOSED + r"(?!\w)(?<!(?!" + SHUT + r")[^\W\d_](?!" + SHUT + r")[^\W\d_])" + _PLACE
)
#: the same with a name behind it, where the last part looks like a shade number
_CLOSED_NAMED = re.compile(
    r"(?<!\w)(\w*(?!"
    + _ANY_DIGIT
    + ")"
    + SHUT
    + _ANY_DIGIT
    + r"{2,4})(?!\w) +("
    + _NAME
    + ")"
    + _PLACE
)
#: what makes the glued code behind it a shade: "no. 3d", "#3d", "shade 3d"
_LABEL = re.compile(r"(?:(?<!\w)(?:no\.?|shade:?)|#) ?$")
_CODE_WITH_LETTER = re.compile(r"\d+[a-z]")
#: a word without a letter; a joined number is one too
_DIGITS_ONLY = re.compile(r"(?:\d|" + SHUT + ")+")
_BARE = re.compile(_BEFORE + r"(\d{1,4}(?:\.\d)?)(?![\w%])" + _PLACE)
_NAMED = re.compile(_BEFORE + r"(\d{2,4}(?:\.\d)?) +(" + _NAME + ")" + _PLACE)
_CLAIMED = re.compile(
    r"(?:(?:(?<!\w)(?:no\.?|shade:?)|#) *)?\x06(\w+)(?: +(" + _NAME + "))?"
)
_SHADE_START = re.compile(r"\x02|(?<!\w)(?:shade|(?<!\d[ -])in)(?![\w-])")
#: the place says that a shade follows
_PLACED = re.compile(r"(?:\x02|(?<!\w)(?:shade:?|(?<!\d[ -])in)) *$")
#: numbers that name no shade: "2 in 1", and the width of a line, "0.5 mm"
_NO_SHADE_NUMBER = re.compile(r"(?<![\w.,])(?:\d+[ -]in[ -]\d+|\d+\.\d+ ?mm)(?!\w)")
#: what stands before a shade and is no word of it
_SHADE_LABELS = ("no", "shade", "in")
#: what may stand behind the shade that closes a title: any sign but a plus, a percent
#: and the mark of a hidden name; and the sign before it
_TITLE_END = "(?=[^\\w+%\x07]*$)"
_END_SIGN = re.compile(r"(?:\x02|(?<!\w)(?:shade:?|(?<!\d[ -])in)(?!\w)) *$")
#: what ends the goods behind a pan word: such a sign, a bracket, a colon, a stroke, a
#: dot in the middle, a bullet, or a dash that is glued on one side
_PAN_SIGN = re.compile(_SHADE_START.pattern + "|[(\\[{:/\u00b7\u2022]| -|- ")
#: what no plain name of a shade holds
_VALUE_KINDS = ("value_words", "lines", "measure", "wear")
_MARKS = re.compile("[\x01-\x07]")
#: signs between two digits, and an underscore before one
_BETWEEN = re.compile(r"(?<=\d)(?:[^\w\s]|_)+(?=\d)|_[^\w\s]*(?=\d)")
#: signs glued between a letter and a digit: "retinol.5%" is 0.5 or 5 percent. The point
#: of "no.5" and the sign of "n\u00b05" are a part of the label
_GLUED_SIGN = re.compile(r"(?<!\w)(?:no\.|n\u00b0)(?=\d)|(" + GLUED + ")")
_BRACKET = re.compile(r"[()\[\]{}]")
_PARTNERS = {"(": ")", "[": "]", "{": "}"}
#: an SPF with a zero before its number: "spf050" is not 50
_ZERO_FIRST = re.compile(r"spf0\d")
#: what may stand between a percent and its word: "(-20%) off"
_PAST_BRACKET = re.compile(r"[ )\]]*")
#: the signs that the readers know there
_KNOWN_SIGNS = frozenset(".,/-+%()[]")
#: what may leave a text though its digits are in no key: "pack of 1", a discount, a
#: shopper's sum of money, and a house, which the key names. Of a gift the size may
_SAYS_NOTHING = ("one_pack", "discount", "sum", "house")
#: what a reader takes out and then holds as not read
_NOT_READ = {
    "shade": "shade_not_read",
    "spf": "spf_not_read",
    "spf_unread": "spf_not_read",
}
_FIELD_HOLDS = {"shade_text": "shade_not_read", "spf_text": "spf_not_read"}
#: the places of which a word beside a form word is a second sign. Beside a word for a
#: hand, a lip, a foot, hair or a scalp only the shop's word for the kind is one, and so
#: it is beside a cheek, a nail and a brow, which no list of areas has
_SIGN_AREAS = ("face", "eye", "body")
#: but beside these the SPF of a form that must print one is a sign too
_SPF_AREAS = ("hand", "lip", "foot", "scalp")
_OTHER_PLACES = re.compile(r"(?<!\w)(?:cheeks?|nails?|brows?)(?!\w)")
#: the lists of the words from which the form of a sunscreen is read
_SUN_FORM_LISTS = ("sun_words", "tint_words", "sun_textures")
_ONE_NUMBER = re.compile(r"\d*\.?\d+")
#: what may stand between the sizes, the packs and the SPFs of an option text; a plus is
#: none of it
_BESIDE_SIZES = re.compile(r"[\s\x01-\x07.,:;/()\[\]{}-]*")
#: words of these lists alone are no shade, and beside a shade code they are words of
#: the name
_NO_SHADE_LISTS = (
    "formula_words",
    "non_form_phrases",
    "edition_words",
    "lines",
    "no_shade_words",
    "name_marks",
    "currency_words",
)
#: Arabic words that belong to the number beside them
_NUMBER_WORDS = ("spf", "hours")
#: a form phrase that is one word of the name and as wide as two between a percent and
#: an active: in "urea makeup remover 5%" nobody says whose percent it is
_WIDE_PHRASES = ("makeup remover",)


@dataclass(frozen=True)
class Reading:
    """What one listing says. An axis is a value, ``none`` or ``unread``."""

    category: str
    key_version: str
    brand_axis: str
    form: str
    tokens: Tuple[str, ...]
    shade: str
    size: str
    spf: str
    strength: str
    pack: str
    size_value: str
    size_unit: str
    holds: Tuple[str, ...]
    facts: Tuple[Tuple[str, str], ...]
    counts: Tuple[str, ...]
    #: the area that the title or the form names; ``unread`` when nothing names one
    area: str = "unread"
    #: the UVA marks as the key writes them, "pa+++:broad_spectrum"; ``none`` on a form
    #: that never has an SPF, ``unread`` when no mark, or no one mark, is read
    uva: str = "unread"

    @property
    def hold(self) -> str:
        """The first hold word, empty when nothing is held."""
        return self.holds[0] if self.holds else ""

    def fact(self, name: str) -> Tuple[str, ...]:
        """Every value of one fact, in the order of the text."""
        return tuple(value for key, value in self.facts if key == name)


@dataclass(frozen=True)
class Reference:
    """What a shopper's own words say; an axis they do not name is ``unread``."""

    text: str
    brand_axis: str
    tokens: Tuple[str, ...]
    forms: Tuple[str, ...]
    shade: str
    size: str
    spf: str
    strength: str


#: what a text says of the product: ``((axis, value), ...)``
_Claims = Tuple[Tuple[str, Any], ...]


class _Told(NamedTuple):
    """What one step took out of the text, what it wrote in its place, and what the old
    text says. An empty ``says`` claims nothing."""

    kind: str
    old: str
    new: str
    says: _Claims = ()


class _Work:
    """The text of one listing while it is read, and what was found in it so far."""

    def __init__(self, rules: Rules, text: str, brand: str = "") -> None:
        self.rules = rules
        #: the text as it came, and the same with its Arabic phrases in English words
        self.heard = self.source = self.text = text
        self.brand = spaced(brand)
        #: the field of the house says that there is none: "generic", "n/a"
        self.no_house = False
        self.houses = [rules.patterns["spellings"]]
        if words_of(brand) and self.brand not in rules.lists["spellings"]:
            self.houses.append(re.compile(word_source([self.brand])))
        self.holds: Set[str] = set()
        self.facts: List[Tuple[str, str]] = []
        self.counts: List[str] = []
        #: where the names handed in stand, by the text
        self.names_in: Dict[str, List[Tuple[int, int]]] = {}
        #: what the readers took out
        self.taken: List[_Told] = []
        #: what holds a digit that is neither in the key nor known to say nothing, and
        #: the words of which the same is true
        self.lost: List[str] = []
        self.lost_words: List[str] = []
        self.lost_form: List[str] = []
        #: the English words of the Arabic phrases that say more than the Latin text
        self.arabic: List[str] = []
        #: the words of a second form
        self.two_forms: List[str] = []
        #: whether a phrase of the title has two form words, "gel cream"
        self.has_two_words = False
        #: whether a form phrase of the title names a place, "hand cream", and whether a
        #: word for a place stands in the title
        self.has_place_form = False
        self.has_place_word = False
        #: a form phrase that stays in the name whole, as one word: "eye_pencil"
        self.whole_phrases: List[str] = []
        #: a word such as "deluxe" asks for a size
        self.asks_size = False
        #: the title names a version: "v2"
        self.has_version = False
        #: what stands before the last version of the title, which says all that
        #: stands before the others
        self.before_version = ""
        #: the words of the title that stood beside its shade and are none of it
        self.beside_shade: List[str] = []
        #: the area that the title names
        self.area = ""
        #: what the title denies: "refill not"
        self.denied = ""
        #: the words of the SPF field that are no part of an SPF
        self.spf_left = ""
        #: the UVA marks as one value
        self.uva = "unread"
        #: signs with a number value that are not read as a number
        self.strange: List[str] = []
        #: words of the name that a reader took out of the text: "24h", "2pct"
        self.kept: List[str] = []
        #: words of a shade number and what stands beside it when the two are not told
        #: apart
        self.unclear: List[str] = []
        #: the values handed in that are plain names of a shade
        self.shades: Set[str] = set()
        #: the same, and each without its number, with the values that have that name
        self.names: Dict[str, Set[str]] = {}
        #: whether the list has what the option text or the field says, by its text
        self.known: Dict[str, bool] = {}

    def houses_in(self, text: str) -> List[Tuple[int, int]]:
        """Where a house stands in the text, one of the names handed in or the one of
        the field; of two at one place the longer."""
        found = [
            match.span()
            for one in self.houses
            for match in one.finditer(text)
            if _stands_alone(text, *match.span())
        ]
        out: List[Tuple[int, int]] = []
        for start, end in sorted(found, key=lambda span: (span[0], -span[1])):
            if not out or start >= out[-1][1]:
                out.append((start, end))
        return out

    def find(self, name: str) -> Any:
        return self.rules.patterns[name].search(self.text)

    def take(
        self, kind: str, pattern: Any, mark: str = GAP, says: _Claims = ()
    ) -> List[str]:
        """Every text the pattern finds; each leaves the mark in its place. ``says``:
        what each of them says."""
        found = [match.group(0) for match in pattern.finditer(self.text)]
        if found:
            self.taken += [_Told(kind, old, "", says) for old in found]
            self.text = pattern.sub(" " + mark + " ", self.text)
        return found

    def take_outside(self, name: str, says: _Claims) -> List[str]:
        """Every word of a list that stands in no house and in no line, each taken
        out."""
        spans = [
            (*match.span(), GAP)
            for match in self.rules.patterns[name].finditer(self.text)
            if not _is_inside(match, _names_in(self, self.text))
        ]
        found = [self.text[start:stop] for start, stop, _ in spans]
        self.swap(name, spans, dict.fromkeys(found, says))
        return found

    def take_list(self, name: str, mark: str = GAP, says: _Claims = ()) -> List[str]:
        return self.take(name, self.rules.patterns[name], mark, says)

    def swap(
        self,
        kind: str,
        spans: Iterable[Tuple[int, int, str]],
        says: Optional[Mapping[str, _Claims]] = None,
    ) -> None:
        """Each span leaves, and its new text stands in its place. ``says``: what each
        old text says."""
        spans, text, says = _apart(spans), self.text, says or {}
        for start, stop, new in spans:
            old = text[start:stop]
            self.taken.append(_Told(kind, old, new, says.get(old, ())))
        self.text = _cut(text, spans)

    def note(self, name: str, *values: str) -> None:
        for value in values:
            value = value.translate(OPEN).replace("-", " ")
            self.facts.append((name, value.replace(JOINT, " ")))


def _stands_alone(text: str, start: int, end: int) -> bool:
    """False when a sign joins the number of a house to another digit: the house "7"
    does not stand in "7.5" or "7/5". Behind a name with letters only a point or a
    comma does so: "cel77-30ml"."""
    sign = r"[^\w\s]{1,3}" if text[start:end].isdigit() else "[.,]"
    before, behind = text[max(start - 4, 0) : start], text[end : end + 4]
    if text[start].isdigit() and re.search(r"\d" + sign + "$", before):
        return False
    return not (text[end - 1].isdigit() and re.match(sign + r"\d", behind))


def _apart(spans: Iterable[Tuple[int, int, str]]) -> List[Tuple[int, int, str]]:
    """The spans in their order; of two that overlap the first counts."""
    out, end = [], 0
    for span in sorted(spans):
        if span[0] >= end:
            out.append(span)
            end = span[1]
    return out


def _cut(text: str, spans: Iterable[Tuple[int, int, str]]) -> str:
    """The text with each span replaced; of two spans that overlap the first counts."""
    out, end = [], 0
    for start, stop, new in sorted(spans):
        if start < end:
            continue
        out += [text[end:start], " ", new, " "]
        end = stop
    return "".join(out) + text[end:]


def _number(value: float) -> str:
    return ("%f" % value).rstrip("0").rstrip(".")


def _plus_end(text: str, end: int) -> int:
    """Where the pluses end that are glued behind a place."""
    while text[end : end + 1] == "+":
        end += 1
    return end


# ---------------------------------------------------------------------------
# Arabic phrases
# ---------------------------------------------------------------------------


def _names_in(work: _Work, text: str) -> List[Tuple[int, int]]:
    """Where a house or a line stands in the text. It is worked out once for a text."""
    if text not in work.names_in:
        lines = work.rules.patterns["lines"].finditer(text)
        spans = work.houses_in(text) + [line.span() for line in lines]
        work.names_in[text] = spans
    return work.names_in[text]


def _is_inside(match: Any, names: List[Tuple[int, int]]) -> bool:
    """True when the whole of what a pattern found stands in one of the names. The
    "travel size" of "dune travel size cream" is a pack, also of a line "dune travel".
    """
    first, last = match.span()
    return any(start <= first and last <= stop for start, stop in names)


def _own_words(work: _Work, text: str) -> List[str]:
    """The words of the text without those of a house or a line."""
    return words_of(_cut(text, [(*span, "") for span in _names_in(work, text)]))


def _name_end(work: _Work, text: str) -> int:
    """Where the words of the name end: where the form may have a shade, the words
    behind the last sign behind the form are its words, with no sign those behind the
    last "in" or "shade", and so are those of the option text."""
    rules, title = work.rules, text.partition(OPTION)[0]
    found = longest_phrase(rules, title)
    places = [(found[0], rules.lists["phrases"][found[2]][0])] if found else []
    for start, _, _, english, _ in arabic_phrases(rules, title):
        places += [(start, code) for code in [_form_named(rules, english)] if code]
    if rules.patterns["tint_words"].search(title):
        suns = rules.patterns["sun_words"].finditer(title)
        places += [(match.start(), "sunscreen_tinted") for match in suns]
    if rules.category == "makeup" and not places:
        # "palette" is no phrase of the table. Beside a form a word such as "duo" may be
        # one of the shade
        pan = rules.patterns["pan_words"].search(title)
        places += [(pan.start(), "multi_pan")] if pan else []
    if all(rules.forms[code].shade == "N" for _, code in places):
        return len(text)
    last, form = title.rfind(SEP), max(places)[0]
    if last > form:
        return last
    starts = [match.start() for match in _SHADE_START.finditer(title, form)]
    return starts[-1] if starts else len(title)


def _is_whole(rules: Rules, english: str) -> bool:
    """True for a claim and for a pack: their words say so only side by side."""
    if rules.patterns["free_from"].fullmatch(english):
        return True
    return any(
        english in rules.lists[name] for name in ("multi_pack_words", "travel_words")
    )


def _read_arabic(work: _Work) -> None:
    """Writes the English words of each phrase of the Arabic table in its place, before
    anything is read. Words that the Latin text says already are not written again. An
    Arabic word that is on no list stays as it is, and holds the listing at the end."""
    found = arabic_phrases(work.rules, work.text)
    if not found:
        return
    text, names = work.text, _names_in(work, work.text)
    # a word of the house or of a line says nothing of the product, "face oat" is no
    # face cream, nor does the "liquid" of the shade "liquid gold"
    name_end = _name_end(work, text)
    whole, before = (
        {word for word in _own_words(work, part) if not ARABIC.search(word)}
        for part in (text, text[:name_end])
    )
    spans, says = [], {}
    for start, end, joined, english, enough in found:
        if any(start < stop and first < end for first, stop in names):
            continue
        latin = before if start < name_end else whole
        same = next((one for one in enough if {*one.split()} <= latin), "")
        new = [] if same else [w for w in english.split() if w not in latin]
        if _is_whole(work.rules, english):
            # "oil free" and "fragrance" do not say "fragrance free"
            same, new = "", english.split()
        says[text[start:end]] = (("english", same or english),)
        work.counts.append("arabic_word_read")
        if english in _NUMBER_WORDS:
            spans.append((start, end, english))
            continue
        if new:
            work.arabic.append(english)
            new = ["and"] * joined + new
        spans.append((start, end, " ".join([GAP, *new, GAP])))
    work.swap("arabic", spans, says)
    work.source = work.text = re.sub(" {2,}", " ", work.text)


# ---------------------------------------------------------------------------
# a number is read whole or not at all
# ---------------------------------------------------------------------------


def _leads(text: str, start: int) -> bool:
    """True when the point or comma before the place belongs to the number behind it:
    ".5" and ",5", but not "no.5", "rosal,5" or "50+,5"."""
    if start < 1 or text[start - 1] not in ".,":
        return False
    before = text[max(start - 9, 0) : start - 1].rstrip("+%)]")[-1:]
    return not (before.isalnum() or before == HIDDEN)


class _Run:
    """One run: digits, with all that a point, a comma, a slash or a hyphen joins to
    them. It comes apart only beside what is whole in itself: a word with a number of
    its own, a size with its unit, an SPF, and a word such as "b5"."""

    def __init__(self, rules: Rules, text: str, match: Any, field: str) -> None:
        self.rules, self.text, self.field = rules, text, field
        self.end = match.end()
        self.atoms = [m.span() for m in _ATOMS.finditer(text, *match.span())]

    def start(self, place: int) -> int:
        """Where the number of a word starts: at the word, or at its own point."""
        start = self.atoms[place][0]
        if not self.text[start].isdigit():
            return start
        if place:
            sign = self.text[self.atoms[place - 1][1] : start]
            return start - (len(sign.lstrip("+")) > 1 and sign[-1] in ".,")
        spf = self.rules.patterns["spf_end"]
        own = spf.search(self.text[max(start - 20, 0) : max(start - 1, 0)] + "0")
        point = start > 0 and self.text[start - 1] in ".,"
        return start - (point and (bool(own) or _leads(self.text, start)))

    def word(self, place: int) -> str:
        start, end = self.atoms[place]
        return self.text[start:end]

    def is_spf(self, place: int) -> bool:
        """True for the number of an SPF, glued to its word or behind it."""
        word, (start, end) = self.word(place), self.atoms[place]
        if word.isdigit() and (place or self.field == "spf"):
            return not place and len(word) <= 3
        before = max(start - 20, 0)
        return bool(self.rules.patterns["spf_end"].search(self.text, before, end))

    def is_measure(self, place: int) -> bool:
        own = self.rules.patterns["own_measure"]
        return bool(own.match(self.text, self.start(place)))

    def is_percent(self, start: int) -> bool:
        """True when one number reaches from the place to a percent sign."""
        if self.text[self.end : self.end + 2].strip()[:1] != "%":
            return False
        return bool(_ONE_PERCENT.fullmatch(self.text, start, self.end))

    def parted(self, place: int) -> bool:
        """True when the sign before the word at the place joins nothing."""
        one, other = self.word(place - 1), self.word(place)
        start = self.atoms[place][0]
        sign = self.text[self.atoms[place - 1][1] : start]
        percent = place >= len(self.atoms) - 2 and self.is_percent(start)
        if self.is_spf(place - 1):
            if sign == "." and not other.strip("0"):
                return True
            if sign == ".":
                return other[0].isalpha()
            alone = not other.isdigit() or (len(other) > 2 and other != "100")
            return alone or percent or self.is_measure(place)
        if _OWN_WORD.match(other):
            return True
        if one.isdigit():
            return False
        if self.rules.patterns["unit_end"].search(one):
            decimal = place > 1 and self.word(place - 2).isdigit()
            if decimal or not _CLOSING_CODE.fullmatch(one):
                return True
        if self.is_measure(place):
            return True
        # "b5" is a word of the name, not a code
        named = one in self.rules.lists["not_shade_codes"]
        if percent and named and sign != ".":
            return True
        named = named or other in self.rules.lists["not_shade_codes"]
        return named and other[0].isalpha()

    def known(self, first: int, start: int, end: int) -> bool:
        """True when a part of several words, or one that begins with a sign, has one
        of the forms a reader takes."""
        if self.is_spf(first):
            return False
        if self.field != "shade":
            if end == self.end and self.is_percent(start):
                return True
            point = "measure" if self.text[start] == "." else "own_measure"
            amount = self.rules.patterns[point].match(self.text, start)
            if amount and amount.end() >= end:
                return True
        return bool(_DECIMAL.fullmatch(self.text, start, end))

    def parts(self) -> List[Tuple[int, int, int, int]]:
        """The run where it comes apart: of each part the words, and its place."""
        count = len(self.atoms)
        cuts = [0, *(n for n in range(1, count) if self.parted(n)), count]
        return [
            (first, last, self.start(first), self.atoms[last - 1][1])
            for first, last in zip(cuts, cuts[1:])
        ]

    def closed(self) -> List[Tuple[int, int]]:
        """Where a part of the run stands that no reader takes."""
        out = []
        for first, last, start, end in self.parts():
            if last - first > 1 or start < self.atoms[first][0]:
                if not self.known(first, start, end):
                    out.append((start, end))
        return out


def _close_numbers(
    rules: Rules, text: str, names: Iterable[Tuple[int, int]] = (), field: str = ""
) -> str:
    """The text with every number closed that has none of the forms a reader takes, so
    that no reader takes a part of it. ``names``: where a house or a line stands; its
    digits are no number. ``field``: ``shade`` or ``spf`` for the text of that field."""
    letters = list(text)
    for start, end in names:
        letters[start:end] = HIDDEN * (end - start)
    view = "".join(letters)
    out, done = [], 0
    for match in _RUN.finditer(view):
        if match.group(0).isalnum() and view[match.start() - 1] not in ".,":
            continue  # one word, and no point before it
        run = _Run(rules, view, match, field)
        for start, end in run.closed():
            out += [text[done:start], text[start:end].translate(CLOSE)]
            done = end
    return "".join(out) + text[done:]


def _written(word: str) -> str:
    """How a closed number stands in a name: a comma as a point, and the other signs as
    two that no key is split at, so "1/2", "1-2" and "2-1" stay three words."""
    if not _IS_CLOSED.search(word):
        return word
    out = word.translate(OPEN).replace(",", ".").replace("/", ":").replace("-", "_")
    return "0" + out if out[0] == "." else out


def _names_of(text: str) -> List[str]:
    """The words of a text, each closed number as one word."""
    words = words_of(text)
    return [_written(word) for word in words] if _SHUT.search(text) else words


def _measures(rules: Rules, text: str) -> List[Tuple[int, float, str]]:
    """Where each measure starts, its amount and its unit."""
    units = rules.lists["units"]
    out = []
    for match in rules.patterns["measure"].finditer(text):
        word = re.sub("[ -]", "", match.group(2))
        unit = units.get(word) or units[word[2:]]
        out.append((match.start(), float(match.group(1)), unit))
    return out


def _one_amount(ounces: float, unit: str, amount: float, metric: str) -> bool:
    """True when the ounces are the same amount as the millilitres or grams."""
    if unit in ("oz", "floz") and metric == "ml":
        return abs(ounces * ML_PER_FLOZ - amount) <= SAME_AMOUNT * amount
    if unit in ("oz", "oz_wt") and metric == "g":
        return abs(ounces * G_PER_OZ - amount) <= SAME_AMOUNT * amount
    return False


# ---------------------------------------------------------------------------
# what kind of listing it is
# ---------------------------------------------------------------------------


def _read_kinds(work: _Work) -> Tuple[bool, str]:
    """Whether a pan word stands in the title, and the pack. Two packs in one title are
    not read. "Deluxe" and a bare "travel" are words of the name that ask for a size."""
    _read_free_from(work)
    work.denied = _denied(work)
    if work.denied:
        work.holds.add("form_unknown")
    for kind in KIND_HOLDS:
        if work.take_list(kind + "_words", says=(("held", kind),)):
            work.holds.add(kind)
    _read_gifts(work)
    work.take("one_pack", _SINGLE, says=(("nothing", "pack of 1"),))
    says = (("held", "multi_pack"),)
    found = work.take("multi_pack", _MULTI, says=says)
    if found + work.take_list("multi_pack_words", says=says):
        work.holds.add("multi_pack")
    pan = bool(work.find("pan_words"))
    if pan:
        rest = work.rules.patterns["spf"].sub(" ", _UVA.sub(" ", work.text))
        several = "+" in rest or _LONE_X.search(rest)
        if several or len(_measures(work.rules, work.text)) > 1:
            work.holds.add("multi_pack")
        if work.rules.category == "skincare":
            work.holds.add("multi_pack")
            work.take_list("pan_words", says=says)
    packs = [
        pack
        for pack in ("refill", "travel", "mini")
        # what the title denies is not read as a fact: the word stays a word
        if not work.rules.patterns[pack + "_words"].search(work.denied)
        and work.take_outside(pack + "_words", (("pack", pack),))
    ]
    if {"travel", "mini"} & {*packs}:
        work.note("mini", "yes")
        work.asks_size = True
    work.asks_size = work.asks_size or bool(work.find("size_asking_words"))
    # the key has one pack: of two the second is lost, and that holds
    return pan, packs[0] if packs else "retail"


def _read_free_from(work: _Work) -> None:
    """A claim such as "fragrance free" is no gift, and is one closed word of the name:
    "oil, fragrance free" and "oil free, fragrance free" are two names."""
    table, spans, says = work.rules.lists["free_from_words"], [], {}
    for match in work.rules.patterns["free_from"].finditer(work.text):
        word = table[listed(match.group(1) or match.group(2), table)]
        work.note("free_from", word)
        work.kept.append(word + "_free")
        spans.append((match.start(), match.end(), GAP))
        says[match.group(0)] = (("name", word + "_free"),)
    work.swap("free_from", spans, says)
    work.note("free_from", *work.rules.patterns["unscented_words"].findall(work.text))


def _version_word(text: str) -> str:
    """A version as one word of the name: "v1.2", "gen2"."""
    match = _VERSION.fullmatch(text)
    return "v" + match.group(1) if match.group(1) else "gen" + (match[2] or match[3])


def _read_version(work: _Work) -> None:
    """A version of the title is a word of the name and never a shade, but behind "no.",
    "#" or "shade", or in the option text."""
    title, names = work.text.partition(OPTION)[0], None
    spans, says = [], {}
    for match in _VERSION.finditer(title):
        start, end = match.span()
        names = _names_in(work, title) if names is None else names
        if any(start < stop and first < end for first, stop in names):
            continue
        if _LABEL.search(title[max(start - 9, 0) : start]):
            continue
        number = match.start(2)
        if number > 0 and not title[number - 1].isalnum():
            if work.rules.patterns["own_measure"].match(title, number):
                # "next gen 50 ml": the number is that of the size
                continue
        word = _version_word(match.group(0))
        work.kept.append(word)
        work.has_version = True
        work.before_version = title[:start]
        spans.append((start, end, GAP))
        says[match.group(0)] = (("name", word),)
    work.swap("version", spans, says)


def _read_gifts(work: _Work) -> None:
    """A gift runs to the next separator, its own measure with it. A bare "free" opens
    one only at a start, and only before a measure or a form phrase. A plus that stands
    right behind a digit or another plus belongs to the text before the gift."""
    text, patterns = work.text, work.rules.patterns
    ends = {match.end() for match in patterns["measure"].finditer(text)}
    spans, done = [], 0
    for match in patterns["gift"].finditer(text):
        start = match.start()
        if start < done:
            continue
        if match.group(1):
            place = start
            while place and text[place - 1] == " ":
                place -= 1
            at_start = place == 0 or place in ends or text[place - 1] in "+(\x02\x03"
            after = match.end() + 1
            named = patterns["measure"].match(text, after)
            named = named or patterns["phrase_next"].match(text, after)
            if not (at_start and named):
                continue
        own = _OWN_PLUS.match(text, start)
        start = own.end() if own else start
        found = _GIFT_END.search(text, match.end())
        done = found.start() if found else len(text)
        work.facts.append(("gift_text", text[start:done].strip().translate(OPEN)))
        spans.append((start, done, GAP))
    if spans:
        # its words say nothing about this product, and no key holds them
        work.holds.add("set")
    work.swap("gift", spans)


# ---------------------------------------------------------------------------
# the form
# ---------------------------------------------------------------------------


def _denied(work: _Work) -> str:
    """The texts in which the title denies a thing, one behind the other: "not tinted",
    "not suitable for face", "refill not included"."""
    kinds = ["denial"] + ["denial_far"] * ("not" in work.text)
    patterns = [work.rules.patterns[kind] for kind in kinds]
    found = [match for kind in patterns for match in kind.finditer(work.text)]
    return " | ".join(match.group(0) for match in found)


def _sun_texture(rules: Rules, text: str) -> str:
    """The words that say the texture of a sunscreen, as ``_sun_form`` takes them: the
    end of its phrase, "sun milk", else the longest word for one elsewhere."""
    suns = [spaced(sun) for sun in rules.patterns["sun_words"].findall(text)]
    ends = [
        key
        for key in rules.lists["sun_textures"]
        if any(sun.endswith(" " + key) for sun in suns)
    ]
    rest = rules.patterns["sun_words"].sub(" ", text)
    found = [
        (len(match.group(0)), match.start(), match.group(0))
        for match in rules.patterns["sun_textures"].finditer(rest)
    ]
    return max(ends, key=len) if ends else max(found)[2] if found else ""


def _without_houses(work: _Work, view: str, pan: bool, sun_line: bool) -> str:
    """The text with every house hidden: "cream dune soap" names no cream, and "tinted
    dune sunscreen" is not tinted. A title that was read by such a word is held.
    ``sun_line``: a line and an SPF make it a sunscreen."""
    patterns, houses = work.rules.patterns, work.houses_in(work.text)
    kinds = [patterns[name] for name in ("phrase_next", "sun_words")]
    if sun_line or patterns["sun_words"].search(view):
        kinds += [patterns["sun_textures"], patterns["tint_words"]]
    if not any(kind.search(view[slice(*span)]) for span in houses for kind in kinds):
        return view
    letters = list(view)
    for start, stop in houses:
        letters[start:stop] = HIDDEN * (stop - start)
    bare, found = "".join(letters), []
    for text in (view, bare):
        suns = [match.span() for match in patterns["sun_words"].finditer(text)]
        forms = {*patterns["phrase_next"].findall(text)} if pan else set()
        # a sunscreen is read by its sun words, a texture and a tint, a palette by its
        # forms, all else by its phrase
        phrase: Any = None
        if not (pan and work.rules.category == "makeup"):
            phrase = longest_phrase(work.rules, text)
        if suns or sun_line:
            is_tinted = bool(patterns["tint_words"].search(text))
            phrase = _sun_texture(work.rules, text), is_tinted
        found.append((suns, forms, phrase))
    # "tinted dune sunscreen": when no field names the house, it may be a tinted one of
    # another house
    is_open = (sun_line or found[0][0]) and not words_of(work.brand)
    is_open = is_open and any(
        patterns["tint_words"].search(view[slice(*span)]) for span in houses
    )
    if is_open or found[0] != found[1]:
        work.holds.add("form_unknown")
    return bare


def _read_form(work: _Work, pan: bool) -> Tuple[str, str]:
    """The form code, empty when none, and the phrase of a plain form."""
    patterns = work.rules.patterns
    hidden = patterns["non_form_phrases"]
    work.note("non_form_phrase", *hidden.findall(work.text))
    view = hidden.sub(lambda match: HIDDEN * len(match.group(0)), work.text)
    # a category without sun words has no sunscreen form
    sun_line = work.rules.lists["sun_words"] and work.find("sun_lines")
    sun_line = bool(sun_line and work.find("spf_seen"))
    view = _without_houses(work, view, pan, sun_line)
    suns = [(m.start(), m.end()) for m in patterns["sun_words"].finditer(view)]
    phrase = ""
    if suns or sun_line:
        form = _sun_form(work, view, suns)
    elif pan and work.rules.category == "makeup":
        form = _pan_form(work, view)
    else:
        form, phrase = _phrase_form(work, view)
    if not form:
        work.holds.add("form_unknown")
    _compare_forms(work)
    work.note("formula_word", *patterns["formula_words"].findall(work.text))
    return form, phrase


def _form_named(rules: Rules, text: str) -> str:
    """The form that a text names by its words alone, empty when none."""
    hidden = rules.patterns["non_form_phrases"]
    view = hidden.sub(lambda match: HIDDEN * len(match.group(0)), text)
    if rules.patterns["sun_words"].search(view):
        table = rules.lists["sun_textures"]
        words = rules.patterns["sun_textures"].findall(view)
        textures = [table[listed(word, table)] for word in words]
        return "sunscreen_" + max(textures, key=len) if textures else "sunscreen"
    found = longest_phrase(rules, view)
    return rules.lists["phrases"][found[2]][0] if found else ""


def _compare_forms(work: _Work) -> None:
    """An Arabic phrase that names another form than the Latin text, or than another
    Arabic phrase, is not passed over. A form and a texture of it are one."""
    if not work.arabic:
        return
    rules = work.rules
    latin = "".join(" " if ARABIC.match(char) else char for char in work.heard)
    forms = {_form_named(rules, text) for text in (latin, *work.arabic)} - {""}
    for one in forms:
        for other in forms:
            if not (refines(rules, one, other) or refines(rules, other, one)):
                work.holds.add("form_unknown")


def _hold_forms(work: _Work, words: List[str]) -> None:
    work.holds.add("form_unknown")
    work.two_forms += words


def _compare_phrases(
    work: _Work, view: str, taken: List[Tuple[int, int]], code: str
) -> None:
    """Two words that each name a form, with no entry for the two together, are not
    read: "eye cream serum" is an eye cream or a serum. A word of the phrase itself said
    again names no second form, nor does one of a house or a line. Where the form may
    have a shade, the words behind the last sign and those of the option text are its
    words. ``taken``: where the form ``code`` was read."""
    patterns, end = work.rules.patterns, len(view)
    if work.rules.forms[code].shade != "N":
        title = view.partition(OPTION)[0]
        last = title.rfind(SEP)
        # a tinted sun line prints no word of its form: nothing was taken
        form = max((start for start, _ in taken), default=-1)
        end = last if last > form else len(title)
    said = {word for a, b in taken for word in spaced(view[a:b]).split()}
    letters = list(view)
    # "fluid ounces" is a unit
    units = [match.span() for match in patterns["measure"].finditer(work.text)]
    for start, stop in taken + units + _names_in(work, work.text):
        letters[start:stop] = HIDDEN * (stop - start)
    rest = "".join(letters)[:end]
    # a word such as "milk" names a texture beside a sun word alone
    names = (
        ("phrase_next", "sun_textures") if code[:9] == "sunscreen" else ("phrase_next",)
    )
    for name in names:
        found = [spaced(word) for word in patterns[name].findall(rest)]
        more = [word for word in found if not said.issuperset(word.split())]
        if more:
            _hold_forms(work, more)


def _sun_form(work: _Work, view: str, suns: List[Tuple[int, int]]) -> str:
    """A sunscreen by its texture: the end of the sun phrase, else the longest texture
    word elsewhere. A tinted one is its own form and keeps the texture in its name."""
    patterns = work.rules.patterns
    textures = work.rules.lists["sun_textures"]
    texture, found = "", set()
    for start, end in suns:
        words = view[start:end].replace("-", " ")
        tails = [key for key in textures if words.endswith(" " + key)]
        texture = max(tails, key=len, default=texture)
        found.add(texture)
    if len(found - {""}) > 1:
        # "sun milk sun gel": the form has one texture, and the other would be lost
        _hold_forms(work, sorted(found - {""}))
    spans, kept = [], set()
    for start, end in suns:
        word = listed(view[start:end], work.rules.lists["sun_words"])
        keep = work.rules.lists["sun_words"][word]
        kept.add(tuple(keep))
        spans.append(_form_span(work, start, end, keep))
    if len(kept) > 1:
        # "sunscreen sunblock" is not "sunblock"
        _hold_forms(work, [spaced(view[start:end]) for start, end in suns])
    taken = list(suns)
    if not texture:
        rest = patterns["sun_words"].sub(lambda m: HIDDEN * len(m.group(0)), view)
        places = [m.span() for m in patterns["sun_textures"].finditer(rest)]
        if places:
            start, end = max(places, key=lambda place: (place[1] - place[0], place))
            texture = listed(view[start:end], textures)
            spans.append(_form_span(work, start, end))
            taken.append((start, end))
    tints = [_form_span(work, *m.span()) for m in patterns["tint_words"].finditer(view)]
    form = "sunscreen_" + textures[texture] if texture else "sunscreen"
    if tints:
        form = "sunscreen_tinted"
    _compare_phrases(work, view, taken, form)
    says = {work.text[start:end]: (("form", form),) for start, end, _ in spans + tints}
    if tints and texture:
        work.note("texture_word", texture)
        start, end, new = spans[-1]
        spans[-1] = (start, end, texture + " " + new)
        # the form does not say the texture: its words stay in the name
        says[work.text[start:end]] += tuple(("name", word) for word in texture.split())
    work.swap("form", spans + tints, says)
    return form


def _form_span(
    work: _Work, start: int, end: int, keep: Iterable[str] = ()
) -> Tuple[int, int, str]:
    """The place of a form phrase with the words that stay in the name. A plus glued
    behind it stays there with the last word: "cream+" is not "cream"."""
    stop = _plus_end(work.text, end)
    last = [spaced(work.text[start:stop]).split()[-1]] if stop > end else []
    return start, stop, " ".join([*keep, *last, FORM])


def _pan_form(work: _Work, view: str) -> str:
    """Several pans of one form; two different forms beside a pan word are a pack."""
    phrases = work.rules.lists["phrases"]
    found = work.rules.patterns["phrase_next"].findall(view)
    forms = {phrases[listed(words, phrases)][0] for words in found}
    if len(forms) > 1 or forms - work.rules.lists["pan_forms"]:
        # "mascara duo" is two of them
        work.holds.add("multi_pack")
    lists = work.rules.lists
    if {*work.rules.patterns["pan_words"].findall(view)} <= {
        *lists["pan_words_dropped"]
    }:
        # "duo palette" is not "duo": beside another pan word it stays in the name
        work.take_list("pan_words_dropped", FORM, (("form", "multi_pan"),))
    return "multi_pan"


def _has_two_words(rules: Rules, text: str) -> bool:
    """True when a form phrase of the text has two form words in it."""
    phrases = rules.lists["phrases"]
    found = [listed(one, phrases) for one in rules.patterns["phrases"].findall(text)]
    return any(sum(word in phrases for word in one.split()) > 1 for one in found)


def _has_place_form(rules: Rules, text: str) -> bool:
    """True when a form phrase of the text has a place in it, or is one of a form of one
    place: "mascara"."""
    phrases = rules.lists["phrases"]
    found = [listed(one, phrases) for one in rules.patterns["phrases"].findall(text)]
    return any(phrases[one][2] or rules.forms[phrases[one][0]].area for one in found)


def _phrase_form(work: _Work, view: str) -> Tuple[str, str]:
    """The form of the longest phrase; only the words the form itself says leave."""
    found = longest_phrase(work.rules, view)
    if found is None:
        return "", ""
    start, end, phrase = found
    form, keep, area = work.rules.lists["phrases"][phrase]
    # the option text says nothing about what the title sells
    title = view.partition(OPTION)[0]
    if _has_two_words(work.rules, phrase):
        work.has_two_words = _has_two_words(work.rules, title)
    if _has_place_form(work.rules, phrase):
        work.has_place_form = _has_place_form(work.rules, title)
    _compare_phrases(work, view, [(start, end)], form)
    # "eye_pencil" is one word, so that "eyeliner pencil" is another name. It stays at
    # its place: a code or a percent beside it has a word of the name beside it
    whole = [word for word in keep if "_" in word]
    work.whole_phrases += whole
    keep = [word.replace("_", JOINT) for word in keep]
    keep += [GAP] if phrase in _WIDE_PHRASES else []
    span = _form_span(work, start, end, keep)
    work.area = area
    claims = (("form", form),) + ((("area", area),) if area else ())
    claims += tuple(("name", word) for word in whole)
    work.swap("form", [span], {work.text[start : span[1]]: claims})
    return form, phrase


def _read_area(work: _Work, form: Optional[Form], phrase: str) -> str:
    """The area that the title names, in its form phrase or beside it; empty when it
    names none. Two areas are not read. An area that the form itself does not say is a
    word of the name, "area:face". A word that says the area of the form phrase or of
    the form once more stays in the name as it is: "eye repair mascara". Behind the last
    sign that parts the shade from the title a word is one of the shade; where the form
    has none, an area of the option text is that of the title. What the title denies is
    no area."""
    lists, own = work.rules.lists, form.area if form else ""
    title, _, option = work.text.partition(OPTION)
    if form and form.shade != "N":
        last = title.rfind(SEP)
        title = title[:last] if last > title.find(FORM) >= 0 else title
    kinds = ["non_form_phrases"] + ["denial", "denial_far"] * bool(work.denied)
    patterns = [work.rules.patterns[kind] for kind in kinds]
    hidden = [match.span() for kind in patterns for match in kind.finditer(title)]
    names, spans, says = None, [], {}
    said = {work.area or own} - {""}
    for match in work.rules.patterns["area_words"].finditer(title):
        start, end = match.span()
        names = _names_in(work, title) + hidden if names is None else names
        if any(start < stop and first < end for first, stop in names):
            continue
        work.has_place_word = True
        area = lists["area_words"][listed(match.group(0), lists["area_words"])]
        if area == (work.area or own):
            continue
        said.add(area)
        more = lists["phrases"].get(area + " " + phrase) if phrase else None
        if more and form and more[0] != form.code:
            # "body calm cream" is a body cream or a cream
            work.holds.add("form_unknown")
        spans.append((start, end, GAP))
        says[match.group(0)] = (("area", area),)
    work.swap("area", spans, says)
    if len(said) > 1:
        work.holds.add("form_unknown")
        return ""
    area = next(iter(said), "")
    if area and form and form.shade == "N":
        found = work.rules.patterns["area_words"].findall(option)
        more = {
            lists["area_words"][listed(word, lists["area_words"])] for word in found
        }
        if more - {area}:
            # a face cream with the option "body"
            work.holds.add("form_unknown")
    if area and area != own:
        work.kept.append("area:" + area)
    return area


# ---------------------------------------------------------------------------
# shade codes and measures
# ---------------------------------------------------------------------------


def _glued_grams(token: str, measures: Set[Tuple[float, str]], has_shade: bool) -> str:
    """What a glued "5g" in the form's range is: ``size``, ``unclear`` or ``code``."""
    own = (float(token[:-1]), "g")
    others = measures - {own}
    second_unit = any(_one_amount(*other, *own) for other in others)
    if second_unit or (has_shade and not others):
        return "size"
    # an ounce text close by may be the rounded weight, so no code is claimed
    if not others or any("oz" in unit for _, unit in others):
        return "unclear"
    return "code"


def _claim_word(claim: str) -> str:
    """Hours, or a number with D, as one word of the name: "24 hours" is "24h"."""
    return re.sub(r"^(\d+)[ -]?(\w).*", r"\1\2", claim)


def _read_claims(work: _Work) -> None:
    """A wear claim leaves the text, so that it is no shade, and is a word of the name.
    Behind "no.", "#" or "shade" a glued one is a shade code and stays."""
    spans, says = [], {}
    for match in work.rules.patterns["wear"].finditer(work.text):
        if _is_inside(match, _names_in(work, work.text)):
            continue
        claim, start = match.group(0), match.start()
        labelled = _LABEL.search(work.text[max(start - 9, 0) : start])
        if not (labelled and _CODE_WITH_LETTER.fullmatch(claim)):
            work.note("wear_claim", claim)
            work.kept.append(_claim_word(claim))
            spans.append((start, match.end(), GAP))
            says[claim] = (("name", _claim_word(claim)),)
    work.swap("wear", spans, says)


def _read_codes(work: _Work, form: Form, field: Any, given: str) -> None:
    """Marks the shade codes that look like a word with digits, so that none of them is
    read as a measure. A glued "5g" is a weight, a code, or held when it may be both."""
    rules = work.rules
    _read_claims(work)
    low, high = form.size_range.get("g", (1, 0))
    measures = {(amount, unit) for _, amount, unit in _measures(rules, work.text)}
    if field:
        measures.add(field)
    option = work.text.partition(OPTION)[2]
    chosen = {*words_of(given), *words_of(option)}
    option = _MARKS.sub(" ", rules.patterns["measure"].sub(" ", option))
    has_shade = bool(given or words_of(option))
    grams: Dict[str, str] = {}
    spans, names = [], _names_in(work, work.text)
    for match in _CODE.finditer(work.text):
        token, new = match.group(0), CODE + match.group(0)
        if token in rules.lists["not_shade_codes"] or _is_inside(match, names):
            continue
        is_grams = token[-1] == "g" and token[:-1].isdigit()
        if is_grams and form.size != "R" and not low <= int(token[:-1]) <= high:
            # "lipstick 35g" is a wrong weight or a shade, but behind a label, beside
            # another amount or with the same text as the option it is the shade
            others = measures - {(float(token[:-1]), "g")}
            before = work.text[max(match.start() - 9, 0) : match.start()]
            if not (others or token in chosen or _LABEL.search(before)):
                work.holds.add("shade_or_size_unclear")
        elif is_grams and low <= int(token[:-1]) <= high:
            if token not in grams:
                grams[token] = _glued_grams(token, measures, has_shade)
            if grams[token] == "size":
                continue
            if grams[token] == "unclear":
                work.holds.add("shade_or_size_unclear")
                new = GAP
        spans.append((match.start(), match.end(), new))
    work.swap("code", spans)


def _field_amount(rules: Rules, value: Any, unit: Any) -> Any:
    """The size field as (amount, unit), or None when it is empty. The unit is empty
    when the number or its unit is not understood."""
    if value is None or isinstance(value, bool):
        return None
    try:
        text, name = fold(value if isinstance(value, str) else str(value)), fold(unit)
    except ValueError:  # a whole number of more digits than Python will print
        return None, ""
    if not text:
        return None
    known = rules.lists["units"].get(re.sub("[ -]", "", name), "")
    if name in ("floz", "oz_wt"):
        known = name
    if _NUMBER.fullmatch(text):
        return float(text), known
    found = _measures(rules, text)
    if not found or not rules.patterns["measure"].fullmatch(text):
        return None, ""
    _, amount, own = found[0]
    return amount, own if known == own or not name else ""


def _plausible(form: Form, amount: float, unit: str) -> bool:
    """True when the amount lies in the form's range; ounces are changed for this test
    only, never in a key."""
    if unit == "floz":
        amount, unit = amount * ML_PER_FLOZ, "ml"
    elif unit == "oz_wt":
        amount, unit = amount * G_PER_OZ, "g"
    low, high = form.size_range.get(unit, (1, 0))
    return low <= amount <= high


def _sum_of_sizes(work: _Work, found: List[Tuple[float, str]]) -> str:
    """The hold of two sizes and no other with a plus and nothing else between them: a
    "set" for "50ml + 30ml", a "multi_pack" for "50ml + 50ml", empty for all else. "50ml
    / 30ml" is a choice, and "50ml + 1.7 fl oz" one amount."""
    if len(found) != 2:
        return ""
    if _one_amount(*found[0], *found[1]) or _one_amount(*found[1], *found[0]):
        return ""
    one, other = work.rules.patterns["measure"].finditer(work.text)
    if work.text[one.end() : other.start()].strip() != "+":
        return ""
    return "multi_pack" if found[0] == found[1] else "set"


def _read_size(
    work: _Work, form: Optional[Form], field: Any, glued: bool
) -> Tuple[str, str]:
    """The one amount as its number and its unit, both empty when it is not read.
    ``glued``: a closed number stood before a unit in the title."""
    nothing = ("", "")
    found = [(amount, unit) for _, amount, unit in _measures(work.rules, work.text)]
    is_sum = _sum_of_sizes(work, found)
    if is_sum == "multi_pack":
        work.holds.add("multi_pack")
    spans, says = [], {}
    for match in work.rules.patterns["measure"].finditer(work.text):
        old = match.group(0)
        spans.append((*match.span(), SIZE))
        unit = _measures(work.rules, old)[0][2]
        says[old] = (("size", (_ONE_NUMBER.search(old).group(0), unit)),)
    work.swap("measure", spans, says)
    if field and field[1]:
        found.append(field)
    elif field and field[0] not in [amount for amount, _ in found]:
        work.holds.add("unit_unclear")
        return nothing
    amounts = list(dict.fromkeys(found))
    if len(amounts) <= MOST_AMOUNTS:
        metric = [pair for pair in amounts if pair[1] in ("ml", "g")]
        amounts = [
            pair
            for pair in amounts
            if not any(_one_amount(*pair, *other) for other in metric)
        ]
    if glued or len(amounts) > 1:
        is_set = is_sum and not glued and "multi_pack" not in work.holds
        work.holds.add("set" if is_set else "multi_size")
        return nothing
    if not amounts:
        if form and work.asks_size:
            work.holds.add("mini_no_size")
        elif form and form.size == "R":
            work.holds.add("size_not_read")
        return nothing
    amount, unit = amounts[0]
    if unit == "oz":
        if form is None:
            return nothing
        if form.bare_oz == "unclear":
            work.holds.add("unit_unclear")
            return nothing
        unit = "oz_wt"
    if amount == ENDLESS or (form and not _plausible(form, amount, unit)):
        work.holds.add("size_implausible")
        return nothing
    return _number(amount), unit


# ---------------------------------------------------------------------------
# SPF and strength
# ---------------------------------------------------------------------------


def _read_spf(work: _Work, form: Optional[Form], field_text: str) -> str:
    """The SPF with its plus sign and the UVA marks behind it: "spf50+:pa++++". Two
    different texts are two products or a mistake: nothing is read, as when the number
    is closed or has a zero before it, when a plus stands apart behind it or behind a
    grade, when two grades or too many phrases are printed, or a mark with no SPF."""
    texts, spans, says = [], [], {}
    unread = work.take_list("spf_unread", says=(("held", "spf_not_read"),))
    # "spf 50 + aqua" may be 50+, and "pa + + +" is no "pa+"
    kinds = (work.rules.patterns["spf"], _UVA) if " +" in work.text else ()
    apart = [
        match.group(0) + " +"
        for pattern in kinds
        for match in pattern.finditer(work.text)
        if _PLUS_APART.match(work.text, match.end())
        and not (pattern is not _UVA and match.group(2))
    ]
    for match in work.rules.patterns["spf"].finditer(work.text):
        texts.append("spf" + match.group(1) + ("+" if match.group(2) else ""))
        spans.append((*match.span(), GAP))
        says[match.group(0)] = (("spf", texts[-1]),)
    work.swap("spf", spans, says)
    given = work.rules.patterns["spf_field"].search(field_text)
    kinds = (work.rules.patterns["spf_field"], _UVA) if " +" in field_text else ()
    apart += [
        field_text
        for pattern in kinds
        for match in pattern.finditer(field_text)
        if _PLUS_APART.match(field_text, match.end())
        and not (pattern is not _UVA and match.group(2))
    ]
    if given:
        text = "spf" + given.group(1) + ("+" if given.group(2) else "")
        if text + "+" not in texts:
            texts.append(text)
        field_text = field_text[: given.start()] + " " + field_text[given.end() :]
    if _DIGIT.search(field_text):
        # one number and no other: "30 50" is no SPF
        unread.append(field_text)
    unread += [text for text in texts if _ZERO_FIRST.match(text)] + apart
    grades, field_text = _uva_marks(work, _UVA, field_text)
    phrases, field_text = _uva_marks(
        work, work.rules.patterns["uva_phrases"], field_text
    )
    work.spf_left = field_text
    marks = [*grades, *sorted(phrases)]
    texts = list(dict.fromkeys(texts + unread))
    is_one = len(grades) < 2 and len(phrases) <= MOST_UVA_PHRASES
    is_clear = len(texts) == 1 and not unread and is_one
    spf = ":".join([texts[0], *marks]) if is_clear else "unread"
    if unread or len(texts) > 1:
        work.counts.append("spf_two_values")
    elif texts:
        work.note("spf_printed", texts[0])
    work.uva = ":".join(marks) if marks and is_one and not apart else "unread"
    if form is None:
        return spf
    if form.spf == "N":
        work.uva = "unread" if marks else "none"
        if texts or marks:
            work.holds.add("spf_unexpected")
        return "none"
    if spf == "unread" and (texts or marks or form.spf == "R"):
        work.holds.add("spf_not_read")
    if spf != "unread" and form.type == "moisturiser":
        work.counts.append("spf_on_moisturiser")
    return spf


def _uva_marks(work: _Work, pattern: Any, field: str) -> Tuple[List[str], str]:
    """The marks of one kind in the text and in the SPF field, each once, and what is
    left of the field."""
    spans, says, marks = [], {}, []
    for match in pattern.finditer(work.text):
        spans.append((*match.span(), GAP))
        marks.append(match.group(0))
        says[match.group(0)] = (("mark", _uva_mark(match.group(0))),)
    work.swap("uva_mark", spans, says)
    marks += [match.group(0) for match in pattern.finditer(field)]
    for mark in marks:
        shown = mark.replace(" ", "") if mark.endswith("+") else mark
        work.note("uva_mark", shown)
    return list(dict.fromkeys(map(_uva_mark, marks))), pattern.sub(" ", field)


def _uva_mark(text: str) -> str:
    """A mark as it stands in a key: "pa+++", "broad_spectrum"."""
    sign = "" if text.endswith("+") else "_"
    return text.replace(" ", sign).replace("-", sign)


def _find_actives(rules: Rules, words: List[str]) -> List[Tuple[int, int, str]]:
    """The first and the last word of each active; one word of four letters or more is
    also found as the first letters of a longer word."""
    out, there = [], set(words)
    for active in rules.lists["actives"]:
        parts = active.split()
        if not any(word.startswith(parts[0]) for word in there):
            continue
        for place, word in enumerate(words):
            if len(parts) > 1:
                if word == parts[0] and words[place : place + len(parts)] == parts:
                    out.append((place, place + len(parts) - 1, active))
            elif word == active or (len(active) >= 4 and word.startswith(active)):
                out.append((place, place, active))
    return out


def _word_before(words: List[str], place: int, passed: Tuple[str, ...]) -> int:
    """The place of the nearest word before a percent: "urea 1 -5% off", a number may
    stand between, and so may the texts of ``passed``."""
    before = place - 1
    while before > 0:
        if words[before] not in passed and not _DIGITS_ONLY.fullmatch(words[before]):
            break
        before -= 1
    return before


def _in_brackets(text: str, parts: List[Any], passed: Any) -> Set[int]:
    """The percents that stand in brackets with nothing but percents and signs, "(20%)",
    "{20%}", "(20%, 5%)", or behind a bracket that nothing closes, "(20% rich".
    ``passed``: the parting sign and the words of discount. The text is walked twice, so
    the time stays in step with its length."""
    marks = [(match.start(), match.group(0), -1) for match in _BRACKET.finditer(text)]
    if not marks:
        return set()
    marks += [(part.start(), part.group(0), n) for n, part in enumerate(parts)]
    marks.sort()
    # from the end: the percents with a closing bracket next to them, and the opening
    # brackets that one closes
    left_open = dict.fromkeys(_PARTNERS.values(), 0)
    closing, before_one, closed = False, set(), set()
    for place, word, n in reversed(marks):
        if word in left_open:
            left_open[word] += 1
            closing = True
        elif word in _PARTNERS:
            closed.update([place] if left_open[_PARTNERS[word]] > 0 else [])
            left_open[_PARTNERS[word]] -= 1
            closing = False
        elif word == OPTION:
            left_open, closing = dict.fromkeys(left_open, 0), False
        elif word[-1] != "%":
            closing = closing and word in passed
        elif closing:
            before_one.add(n)
    found, opened = set(), -1
    for place, word, n in marks:
        if word in _PARTNERS:
            opened = place
        elif word in left_open or word[-1] != "%" and word not in passed:
            opened = -1
        elif opened >= 0 and word[-1] == "%":
            found.update([n] if n in before_one or opened not in closed else [])
    return found


def _in_sale_form(text: str, parts: List[Any], n: int, bracketed: Set[int]) -> bool:
    """True when a percent stands where a discount stands: behind a minus, "-20%", in
    brackets with no word of the name, "(20%)", or alone at the end of a text behind a
    parting sign, "- 20%". The hyphen of "urea-5%" joins the number to the word."""
    if n in bracketed:
        return True
    before = parts[n - 1].group(0) if n else ""
    signs = text[parts[n - 1].end() if n else 0 : parts[n].start()]
    free = signs[1:] if before[-1:].isalnum() else signs
    if "-" in free.split(" ")[-1]:
        return True
    if n + 1 < len(parts) and parts[n + 1].group(0) != OPTION:
        return False
    if before == SEP or "-" in free or any(dot in signs for dot in DOTS):
        return True
    # the comma of ",20%" may be a part of the number or part it from the title
    first = parts[n].group(0).translate(OPEN)[0]
    return ("," in signs or first == ",") and before[-1:] != "%"


def _read_strength(work: _Work, in_name: bool) -> str:
    """Pairs each percent with the nearest active. Only the percent leaves the name; one
    that pairs with nothing stays in it, as "5pct", unless it is a discount. "0,025%" is
    paired with nothing and stays as one closed word; nor is a closed number.
    ``in_name``: the key has no strength, so the percent is a word of the name.

    A percent beside a word of discount is one in three forms only: with a glued minus,
    alone in brackets, or alone behind a parting sign at the end. In any other form it
    may be a strength, and so it may when the nearest word before the form is an active
    with no percent of its own before it, or when an active stands right behind a minus:
    its digits are in no key, and the check at the end holds the listing. So it is when
    a percent has no such word of its own and stands behind a minus, alone in brackets,
    or alone behind a parting sign at the end: it is a discount or a strength, and the
    title does not say which. One word speaks for one percent alone: "-20% off -5%" is
    held."""
    lists, patterns, whole = work.rules.lists, work.rules.patterns, work.text
    work.text = _PERCENT_COMMA.sub(".", whole)
    parts = list(_PERCENT_PARTS.finditer(work.text))
    words = [part.group(0) for part in parts]
    percents = [n for n, word in enumerate(words) if word[-1] == "%"]
    if not percents:
        return "unread"
    starts: Dict[int, List[str]] = {}
    ends: Dict[int, List[str]] = {}
    for first, last, active in _find_actives(work.rules, words):
        starts.setdefault(first, []).append(active)
        ends.setdefault(last, []).append(active)
    # a minus is looked for in the source too: that of "30ml-20%" is glued to a size
    known: Dict[str, int] = {}
    for number in patterns["minus_percent"].findall(work.source):
        known[number] = known.get(number, 0) + 1
    found = list(patterns["minus_percent"].finditer(whole)) if known else []
    for match in found:
        known[match.group(1)] = known.get(match.group(1), 0) - 1
    less = {match.start(1) for match in found if known[match.group(1)] >= 0}
    inside: Set[int] = set()
    for match in patterns["discount"].finditer(whole):
        inside.update(range(*match.span(match.lastindex)))
    # the percents that stand apart with their words, and these words
    apart = {n for n, part in enumerate(parts) if part.end() - 1 in inside}
    pairs, dropped, doubtful = [], set(apart), set()
    # the word before each discount, past its own words and the sign that parts it
    leading: Dict[int, int] = {}
    passed = (*lists["discount_words"], SEP, OPTION)
    spoken: Set[int] = set()
    bracketed = _in_brackets(whole, parts, passed[:-1])
    for n in percents:
        if n in apart:
            leading[n] = _word_before(words, n, passed)
            doubtful.update([n] if leading[n] in ends else [])
            continue
        beside = [k for k in (n - 1, n + 1) if 0 <= k < len(words)]
        said = {k for k in beside if words[k] in lists["discount_words"]} - apart
        if said:
            before = _word_before(words, n, passed)
            unsure = parts[n].start() not in less or n + 1 in starts or said <= spoken
            spoken |= said
            dropped.update([n, *said])
            doubtful.update([n] if unsure or before in ends else [])
            leading.update({} if unsure else {n: before})
            continue
        if _in_sale_form(whole, parts, n, bracketed):
            dropped.add(n)
            doubtful.add(n)
            continue
        if any(words[k] in lists["stray_percent_words"] for k in beside):
            continue
        if "," in words[n] or _SHUT.search(words[n]):
            continue
        percent = float(words[n][:-1])
        if 0 < percent <= STRONGEST:
            for away in (1, 2, 3):
                for active in ends.get(n - away, ()):
                    pairs.append((away, n, False, active, percent))
                for active in starts.get(n + away, ()):
                    pairs.append((away, n, True, active, percent))
    paired: Set[int] = set()
    strengths: Dict[str, float] = {}
    settled: Set[int] = set()
    for away, n, is_behind, active, percent in sorted(pairs):
        if n not in paired and active not in strengths:
            paired.add(n)
            strengths[active] = percent
            if is_behind:
                settled.add(n + away + active.count(" "))
    # "5% urea (20% off)": the active has its percent, so the other one is a discount
    doubtful -= {n for n, before in leading.items() if before in settled}
    spans = [(parts[n].start(), parts[n].end(), GAP) for n in paired | dropped]
    for n in sorted(paired | dropped):
        kind = "strength" if n in paired else "doubt" if n in doubtful else "discount"
        says = (("nothing", words[n]),) if kind == "discount" else ()
        work.taken.append(_Told(kind, words[n], "", says))
        if in_name and n in paired:
            work.kept.append(_number(float(words[n][:-1])) + "pct")
    for n in percents:
        if n not in paired:
            work.counts.append("stray_percent")
            if n in dropped and n not in doubtful:
                work.counts.append("discount_percent")
            if n not in dropped:
                digits = words[n][:-1].strip()
                if "," in digits:
                    digits = digits.translate(CLOSE)  # "1,025%" is one word
                closed = _IS_CLOSED.search(digits)
                shown = digits if closed else _number(float(digits))
                spans.append((parts[n].start(), parts[n].end(), shown + "pct"))
                says = (("name", _written(shown + "pct")),)
                work.taken.append(_Told("percent", digits + "%", shown + "pct", says))
    work.text = _cut(work.text, spans)
    stated = [
        "%s_%spct" % (active.replace(" ", "_"), _number(strengths[active]))
        for active in sorted(strengths)
    ]
    work.note("strength_stated", *stated)
    return "+".join(stated) or "unread"


# ---------------------------------------------------------------------------
# the shade
# ---------------------------------------------------------------------------


def _shade_parts(rules: Rules, text: str) -> Tuple[List[str], str]:
    """The codes of a shade text, and the text left beside them."""
    codes: List[str] = []

    def claim(match: Any) -> str:
        if match.group(1) in rules.lists["not_shade_codes"]:
            return match.group(0)
        codes.append(match.group(1))
        return " "

    # single blanks, so that the "no." before a marked code is seen
    rest = _SHADE_CODE.sub(claim, " ".join(_MARKS.sub(" ", text).split()))
    return list(dict.fromkeys(codes)), rest


def _no_shade_spans(work: _Work, text: str) -> List[Tuple[int, int]]:
    """Where a word stands that names no shade: a formula word, a claim, an edition, a
    line, a place, a word of sale, of money or of a kind, or a house."""
    kinds = [work.rules.patterns[name] for name in _NO_SHADE_LISTS]
    spans = [match.span() for kind in kinds for match in kind.finditer(text)]
    return spans + work.houses_in(text)


def _no_shade_from(work: _Work, text: str) -> Optional[int]:
    """Where the first such word starts, None when there is none."""
    return min((start for start, _ in _no_shade_spans(work, text)), default=None)


def _parted(work: _Work, text: str) -> Tuple[List[str], List[str]]:
    """The words of the shade and the words of the name in a text beside a shade code:
    in "265 matte" the finish belongs to the name."""
    inside: Set[int] = set()
    for start, end in _no_shade_spans(work, text):
        inside.update(range(start, end))
    shade, name = [], []
    for match in re.finditer(r"[^\W_][^\s,;|/-]*", text):
        words = words_of(match.group(0))
        is_name = match.start() in inside or _PERCENT_LEFT.fullmatch(match.group(0))
        (name if is_name else shade).extend(words)
    return shade, name


class _Place:
    """A shade number of the title: its code, the words behind it, where it stands,
    whether the place says that it is a shade, and whether a label does."""

    def __init__(self, title: str, match: Any, name: str, end: int) -> None:
        self.code, self.words = match.group(1), _names_of(name)
        self.span = (match.start(), end, GAP)
        shown = match.group(0)
        self.is_labelled = not shown[0].isdigit() and shown[0] != CODE
        end = match.start()
        while end and title[end - 1] == " ":
            end -= 1
        # the longest sign has six letters
        self.is_placed = shown.startswith("shade") or bool(
            _PLACED.search(title[max(end - 16, 0) : end])
        )


def _title_codes(work: _Work, title: str) -> Tuple[List[_Place], List[_Place]]:
    """The marked codes and the bare numbers of the title, but for those of a house or a
    line."""
    codes, numbers, money = [], [], work.rules.patterns["currency_words"]
    letters = list(title)
    for start, stop in _names_in(work, title):
        letters[start:stop] = HIDDEN * (stop - start)
    title = "".join(letters)
    for match in _CLAIMED.finditer(title):
        name = match.group(2) or ""
        name = name[: _no_shade_from(work, name)].strip(" -")
        end = match.start(2) + len(name) if name else match.end(1)
        codes.append(_Place(title, match, name, end))
    for pattern in (_BARE, _NAMED):
        for match in pattern.finditer(title):
            name = match.group(2) if pattern is _NAMED else ""
            if match.group(1) in work.rules.lists["edition_words"]:
                continue
            # "- 15 bd" and "- bd 15" are prices, and "265 plus" may be a name
            # and a house or a line between the two is a blank: "bd nadira 15"
            piece = title[max(match.start() - 40, 0) : match.start()]
            piece = _MARKS.split(piece.replace(HIDDEN, " "))[-1]
            is_price = money.match(name) or money.search(piece)
            if is_price or work.rules.patterns["name_marks"].match(name):
                work.holds.add("shade_not_read")
                work.note("shade_name", match.group(0).strip())
            elif _no_shade_from(work, name) is None:
                numbers.append(_Place(title, match, name, match.end()))
    return codes, numbers


def _is_value(work: _Work, words: List[str], code: str = "") -> bool:
    """True when the words are one whole value of the list of shades, or with the number
    ``code``, in either order, are one."""
    for shade in work.shades if words else ():
        codes, rest = _shade_parts(work.rules, shade)
        if words_of(rest) == words and codes in ([], [code]):
            return True
    return False


def _strangers(work: _Work, places: List[_Place]) -> List[str]:
    """The words behind the numbers of a title that may be no name of a shade: behind
    "265" in the middle of a title only known words name one, or a whole value of the
    list of shades."""
    lists, out = work.rules.lists, []
    known = {*lists["shade_words"], *lists["small_words"]}
    for place in places:
        if not (place.is_placed or _is_value(work, place.words, place.code)):
            out += [word for word in place.words if word not in known]
    return out


def _is_unsure(work: _Work, form: Form, places: List[_Place], codes: List[str]) -> bool:
    """True when a number of the title may be no shade. "2" may be a version, and so may
    "12" on a form that has no shade at times. ``codes``: those of the field and of the
    option text."""
    if work.has_version and places:
        return True
    most = 2 if form.shade == "M" else 1
    for place in places:
        is_bare = not (place.is_labelled or place.words or place.code in codes)
        if is_bare and place.code.isdigit() and len(place.code) <= most:
            return True
    return False


def _names_no_shade(rules: Rules, text: str) -> bool:
    """True for what a shop writes where there is no shade: "none", "n/a"."""
    return field_text(text) in rules.lists["brand_stand_ins"]


def _pieces(title: str, end: int) -> List[str]:
    """The pieces of text behind a place, none when a form stands there."""
    behind = title[end:]
    if FORM in behind:
        return []
    return [piece for piece in _MARKS.split(behind) if words_of(piece)]


def _shade_name(work: _Work, piece: str) -> Tuple[str, List[Tuple[int, int]]]:
    """The name of a shade in a piece of a title, empty when each word of it is a small
    word or names no shade, or it says "none"; and where a house or a percent stands in
    the piece."""
    rules = work.rules
    stay = work.houses_in(piece) + [m.span() for m in _PERCENT_LEFT.finditer(piece)]
    name = left = _cut(piece, [(*span, "") for span in stay])
    for kind in (*_NO_SHADE_LISTS, "genuine_words"):
        left = rules.patterns[kind].sub(" ", left)
    is_name = set(words_of(left)) - set(rules.lists["small_words"])
    is_name = is_name and not _names_no_shade(rules, name)
    return name if is_name else "", stay


def _name_start(work: _Work, title: str) -> Tuple[int, str, List[str]]:
    """Where the name of a shade starts, the sign that says so, and the pieces of text
    behind it. The sign is the last separator, "in" or "shade". Behind a separator that
    stands behind the form the place is said already: there "in" is a word of the shade,
    "- in love", and so is "shade", but right behind the separator. So it is not where a
    size or the like parts the two: "- waterproof 1ml in black" is black. Nor is it
    where no name stands behind the last "in": "- rosal made in italy" is not read."""
    starts = list(_SHADE_START.finditer(title))
    if not starts:
        return 0, "", []
    start, seps = starts[-1], [one for one in starts if one.group(0) == SEP]
    pieces = _pieces(title, start.end())
    is_name = len(pieces) == 1 and _shade_name(work, pieces[0])[0]
    if is_name and seps and seps[-1].start() > title.rfind(FORM):
        between = title[seps[-1].end() : start.start()]
        whole = _pieces(title, seps[-1].end())
        if len(whole) == 1 and (start.group(0) != "shade" or between.strip()):
            start, pieces = seps[-1], whole
    return start.start(), start.group(0), pieces


class _End(NamedTuple):
    """A value of the list of shades that closes the title behind the form word: where
    it starts, with the sign before it, and ends, that sign, whether nothing but it and
    the sign, or no other word, stands behind the form word, whether it may be a part
    of a longer shade, "- love in velvet", and what stands between it and the first sign
    behind the form word."""

    value: str
    start: int
    stop: int
    sign: str
    is_all: bool
    is_part: bool
    between: str


def _has_form(work: _Work, title: str) -> bool:
    """True when the title has its form word or a pan word."""
    return FORM in title or bool(work.rules.patterns["pan_words"].search(title))


def _form_end(work: _Work, title: str) -> int:
    """Where the form word of the title ends, or its last pan word; the end of the title
    when it has none."""
    form = title.rfind(FORM) + 1
    if form:
        return form
    pans = [match.end() for match in work.rules.patterns["pan_words"].finditer(title)]
    return pans[-1] if pans else len(title)


def _doubtful_from(work: _Work, title: str) -> int:
    """Where the words start that may be the name's or the shade's: behind the form
    word, and in a title that has none at its start."""
    return _form_end(work, title) if _has_form(work, title) else 0


def _value_at_end(work: _Work, title: str) -> Optional[_End]:
    """The longest value of the list with which the title ends, a size, an SPF and a
    pack aside, behind the form word."""
    form = _form_end(work, title)
    behind = title[form:]
    for value in sorted(work.shades, key=lambda one: (-len(one), one)):
        words = "[ -]".join(map(re.escape, value.split()))
        found = re.search(r"(?<![^\W_])" + words + _TITLE_END, behind)
        if found:
            before = behind[: found.start()]
            sign = _END_SIGN.search(before)
            start = sign.start() if sign else found.start()
            is_all = bool(sign) or not words_of(before)
            words = sign.group(0).strip() if sign else ""
            words = SEP if words[:1] == SEP else words.rstrip(":")
            # behind a separator "in" is a word of the shade, but where a size or the
            # like parts the two
            between = before[:start].rpartition(SEP)
            pieces = _pieces(between[2], 0)
            is_part = words == "in" and between[1] == SEP and len(pieces) == 1
            is_part = is_part and between[2].endswith(pieces[0])
            stop, first = form + found.end(), _SHADE_START.search(before[:start])
            more = before[first.end() : start] if first else ""
            return _End(value, form + start, stop, words, is_all, is_part, more)
    return None


def _names_of_values(work: _Work, title: str) -> List[Tuple[int, int, str]]:
    """Where the title has a value of the list, with its number or without it."""
    out, plain_title = [], title.replace("-", " ")
    for name in work.names:
        if name in plain_title:
            words = "[ -]".join(map(re.escape, name.split()))
            # "5" is no part of "0.5", nor is "1" one of "1.5"
            source = r"(?<![^\W_])(?<!\d[.,])" + words + r"(?!\w|[.,]\d)"
            found = re.finditer(source, title)
            out += [(*match.span(), name) for match in found]
    return out


def _is_in_a_value(work: _Work, title: str, place: int) -> bool:
    """True when the place stands inside a value of the list, wherever the title has
    it."""
    found = _names_of_values(work, title)
    return any(start <= place < stop for start, stop, _ in found)


def _has_a_sign_in_a_value(work: _Work, title: str) -> bool:
    """True when an "in" or a "shade" behind the form word stands inside a value of the
    list, whichever sign of the title it is."""
    starts = _SHADE_START.finditer(title, _doubtful_from(work, title))
    signs = {one.start() for one in starts if one.group(0) != SEP}
    found = _names_of_values(work, title) if signs else []
    return any(signs.intersection(range(start, stop)) for start, stop, _ in found)


def _says_no_other(work: _Work, one: str, value: str) -> bool:
    """True when what the option text or the field says may be this value. A number
    alone beside a value without one is no other shade, for the title may join the two,
    but where the list knows the number: "265" is its "265 fen" and not "rosal"."""
    rules = work.rules
    if _is_one_shade(rules, one, value):
        return True
    if words_of(_shade_parts(rules, one)[1]) or _shade_parts(rules, value)[0]:
        return False
    if one not in work.known:
        work.known[one] = any(_is_one_shade(rules, one, other) for other in work.shades)
    return not work.known[one]


def _has_another_value(work: _Work, title: str, own: List[str]) -> bool:
    """True when a value of the list stands behind the form word and the option text or
    the field, ``own``, names another shade. A word of a house or a line is none, nor is
    a part of a longer value, the "rose" of "dune rose", nor one with a plus, nor a
    number of "2 in 1"."""
    found = [(*span, "") for span in _names_in(work, title)]
    found += [(*m.span(), "") for m in _NO_SHADE_NUMBER.finditer(title)]
    found += _names_of_values(work, title)
    reach, asked = _form_end(work, title), {""}
    # of two that start at one place the longer stands first
    for _, stop, name in sorted(found, key=lambda one: (one[0], -one[1], one[2])):
        is_inside, reach = stop <= reach, max(reach, stop)
        if is_inside or name in asked or title[stop : stop + 1] == "+":
            continue
        asked.add(name)
        values = work.names[name]
        for one in own:
            if not any(_says_no_other(work, one, value) for value in values):
                return True
    return False


def _has_name(work: _Work, text: str) -> bool:
    """True when a word of the name stands in the text: a line, or a word that is on
    none of the lists of finishes, editions, sales and the like, and is no word of a
    form: the "pencil" of "brow pencil" names no product."""
    if work.rules.patterns["lines"].search(text):
        return True
    text = _cut(text, [(*span, "") for span in work.houses_in(text)])
    for kind in _NO_SHADE_LISTS:
        text = work.rules.patterns[kind].sub(" ", text)
    lists = work.rules.lists
    words = {word.rstrip("+") for word in words_of(text) if JOINT not in word}
    return bool(words - {*lists["small_words"]} - lists["form_words"])


def _without_said_shade(work: _Work, title: str, own: List[str]) -> str:
    """The title without the shade that it says again at its end, when the option text
    or the field, ``own``, says the same value whole. With no sign before the value a
    word of the name must stand before the form word, and no word of the value there:
    "dune lipstick dune rose" keeps its words. A title that has another value than they
    say behind the form word is held, and so is one with words of a shade between the
    first sign behind the form word and the value."""
    if own and _has_another_value(work, title, own):
        work.holds.add("shade_or_size_unclear")
        return title
    end = _value_at_end(work, title) if own else None
    if end is None or not end.is_all:
        return title
    if end.is_part:
        # "- love in velvet": the option says one of the two readings, the title both
        work.holds.add("shade_not_read")
        return title
    if end.value not in own:
        return title
    if _shade_name(work, end.between)[0]:
        # nor of "- love, velvet"
        work.holds.add("shade_not_read")
        return title
    if not end.sign:
        before = title[: title.find(FORM) + 1] or title[: end.start]
        if {*end.value.split()} & {*words_of(before)} or not _has_name(work, before):
            return title
    return title[: end.start] + " " + GAP + " " + title[end.stop :]


def _shade_text(rules: Rules, text: str) -> str:
    """A text for a shade without what other readers take of it: sizes, SPFs and
    packs."""
    for name in ("measure", "spf", "refill_words", "mini_words", "travel_words"):
        text = rules.patterns[name].sub(" ", text)
    return text


def _is_one_shade(rules: Rules, one: str, other: str) -> bool:
    """True when two texts name one shade: by the number where both have one, else by
    the whole name."""
    said = []
    for text in (one, other):
        found = [_shade_parts(rules, some) for some in (text, _shade_text(rules, text))]
        said.append([(codes, words_of(rest)) for codes, rest in found])
    return any(
        codes == more if codes and more else name == other_name != []
        for codes, name in said[0]
        for more, other_name in said[1]
    )


def _own_shades(work: _Work, *texts: str) -> List[str]:
    """What the option text and the field say of a shade; a finish and the like is
    none."""
    out = []
    for text in texts:
        words = " ".join(words_of(spaced(_MARKS.sub(" ", text))))
        if words and not _is_idle(work, words):
            out.append(words)
    return out


def _are_two_shades(work: _Work, given: str, option: str) -> bool:
    """True when the field and the option text each name a shade and not the same one. A
    number in one and a name in the other are one shade, but where the list has the
    number with another name. A finish beside the name is none of it."""
    texts = [" ".join(_parted(work, text)[0]) for text in (given, option)]
    said = _own_shades(work, *texts)
    if len(said) < 2:
        return False
    return not any(
        _says_no_other(work, one, value)
        for one, other in (said, said[::-1])
        for value in work.names.get(other, {other})
    )


def _is_other_list(
    work: _Work, own: List[str], values: Set[str], places: List[_Place]
) -> bool:
    """True when the option text or the field names a shade that is no value of the list
    as it was handed in: the list is that of another product. A number alone is a value
    when the title prints one behind it."""
    for one in own:
        if any(_is_one_shade(work.rules, one, value) for value in values):
            continue
        codes, rest = _shade_parts(work.rules, one)
        said = [[place.code] for place in places if _is_value(work, place.words)]
        if words_of(rest) or codes not in said:
            return True
    return False


def _is_other_shade(work: _Work, own: List[str], places: List[_Place]) -> bool:
    """True when the title prints a value of the list with a number before it, and the
    option text or the field names another shade: each of the two is asked."""
    for place in places:
        if _is_value(work, place.words, place.code):
            printed = " ".join([place.code, *place.words])
            if not all(_is_one_shade(work.rules, one, printed) for one in own):
                return True
    return False


def _closing_name(work: _Work, title: str) -> Tuple[str, str, str]:
    """The title without its shade name, the text of the name, and the sign that it
    stands behind. A value of the list that closes the title behind a sign is asked
    before that sign. The list alone, with no sign before the value, proves nothing:
    "dusk lipstick velvet" may be the product "dusk velvet". Nor does it say which shade
    "- love in velvet" is, when it has "velvet": held. A sign that stands inside a
    value, the "in" of "fall in love", is none, and behind the form word the listing is
    held: the words are the shade's or the name's. A price is asked for first."""
    rules, end = work.rules, _value_at_end(work, title)
    if end and end.is_part:
        work.holds.add("shade_not_read")
        return title, "", ""
    if end and end.sign:
        return title[: end.start] + GAP + title[end.stop :], end.value, end.sign
    start, sign, pieces = _name_start(work, title)
    piece = pieces[0] if len(pieces) == 1 else ""
    if rules.patterns["currency_words"].search(piece):
        # "- ivory bd", and "fall in love 5 bd"
        work.holds.add("shade_not_read")
        work.note("shade_name", piece.strip())
        return title, "", sign
    if sign not in ("", SEP) and _is_in_a_value(work, title, start):
        # "halo mascara fall in love": the words are the shade's, or the name's. Those
        # of "fall in love mascara" are the name's
        if start >= _doubtful_from(work, title) or _IS_CLOSED.search(piece):
            work.holds.add("shade_not_read")
        return title, "", ""
    if piece:
        name, stay = _shade_name(work, piece)
        if name:
            kept = " ".join(piece[slice(*span)] for span in stay)
            return title[:start] + GAP + " " + kept, name, sign
    if _has_a_sign_in_a_value(work, title):
        # "fall in love 8ml - waterproof": the last sign names no shade
        work.holds.add("shade_not_read")
        return title, "", ""
    return title, "", sign


def _part_of_code(rules: Rules, title: str) -> bool:
    """True when a closed number of the title holds a shade code that looks like a word
    with digits: "n1,5" and "n12-13" are not the code n1, nor n12."""
    for number in _IS_CLOSED.findall(title):
        for part in _ATOMS.findall(number.translate(OPEN)):
            wear = rules.patterns["wear"].fullmatch(part)
            if not (part.isdigit() or wear) and _CLOSING_CODE.fullmatch(part):
                return True
    return False


def _closed_shade(work: _Work, title: str) -> bool:
    """True when a closed number stands where the title has its shade number."""
    for named in _CLOSED_NAMED.finditer(title):
        # "10,000 lashes" is a name
        if not _ONE_COMMA.fullmatch(named.group(1).translate(OPEN)):
            if _no_shade_from(work, named.group(2)) is None:
                return True
    return bool(_CLOSED_IN_PLACE.search(title))


def _has_letters(rules: Rules, words: Iterable[str]) -> bool:
    """True when a word is one or two letters, as in "12 W": they may be a part of the
    code. Small words of a name, such as "of", are none."""
    small = rules.lists["small_words"]
    return any(len(w) <= 2 and w.isalpha() and w not in small for w in words)


def _handed_shades(rules: Rules, shades: Any) -> Set[str]:
    """The values of the shade option as the caller hands them in."""
    if not isinstance(shades, (tuple, list, set, frozenset)):
        return set()
    return {spaced(plain(rules, shade)) for shade in shades} - {""}


def _is_plain_shade(work: _Work, value: str) -> bool:
    """True for a value that can be nothing but the name of a shade. A finish, an
    edition, "default title", a size, a value in Arabic letters, a house, and one with a
    word of a form, an area, an active, a claim or a pack in it are passed over."""
    if value in _NO_TEXT or not words_of(value) or ARABIC.search(value):
        return False
    if "%" in value or "+" in value or _is_idle(work, value):
        return False
    kinds = [work.rules.patterns[name] for name in _VALUE_KINDS]
    return not (any(kind.search(value) for kind in kinds) or work.houses_in(value))


def _ins_of_a_place(rules: Rules, words: List[str]) -> int:
    """How many "in" of the words stand behind "made" or before a place or a word of
    sale: "made in italy", "in stock". The "in" of "in love" is a word of a shade."""
    places = rules.lists["no_shade_words"]
    return sum(
        word == "in" and (before == "made" or after in places)
        for before, word, after in zip(["", *words], words, words[1:])
    )


def _is_idle(work: _Work, text: str) -> bool:
    """True for a field or an option text that has words and names no shade: each word
    is a finish, an edition, a word of sale or the like, or the text says "none"."""
    if all(map(_PERCENT_LEFT.fullmatch, words_of(text))):
        return False
    return _names_no_shade(work.rules, text) or not _parted(work, text)[0]


def _read_shade(work: _Work, form: Optional[Form], given: str, shades: Any) -> str:
    """The field, else the option text, else the title; a code before a name. The words
    beside a code stand behind it, "c:265:warm-beige", and a finish, an edition or the
    like among them goes to the name."""
    if form is None:
        return "unread"
    if form.shade == "N":
        if given:
            work.holds.add("shade_unexpected")
        return "none"
    title, _, option = work.text.partition(OPTION)
    if _part_of_code(work.rules, title):
        work.holds.add("shade_or_size_unclear")
        return "unread"
    if _new_pluses(work) or any(map(_LAST_PLUS.search, (given, option))):
        # "k5+" in the option text is not "k5"
        work.strange.append("+")
    values = _handed_shades(work.rules, shades)
    work.shades = {value for value in values if _is_plain_shade(work, value)}
    for value in work.shades:
        bare = " ".join(words_of(_shade_parts(work.rules, value)[1]))
        for name in {value, bare} if _is_plain_shade(work, bare) else {value}:
            work.names.setdefault(name, set()).add(value)
    if _are_two_shades(work, given, option):
        work.holds.add("shade_or_size_unclear")
    own = _own_shades(work, given, option) if work.shades else []
    title = _without_said_shade(work, title, own)
    codes, given_rest = _shade_parts(work.rules, given)
    more_codes, option_rest = _shade_parts(work.rules, option)
    idle: List[str] = []
    if not codes + more_codes:
        # "matte" and "n/a" are no shade: the words go to the name
        idle = [text for text in (given, option) if _is_idle(work, text)]
        given_rest = "" if given in idle else given_rest
        option_rest = "" if option in idle else option_rest
        idle = [word for text in idle for word in words_of(text)]
    name, more_name = words_of(given_rest), words_of(option_rest)
    percents = [word for word in more_name if _PERCENT_LEFT.fullmatch(word)]
    more_name = [word for word in more_name if word not in percents]
    codes = list(dict.fromkeys(codes + more_codes))
    said = set(name)
    left = [word for word in more_name if word not in said] if name else []
    left += percents
    name = name or more_name
    claimed, numbers = _title_codes(work, title)
    places = claimed + numbers
    is_other = _is_other_list(work, own, values, places)
    if is_other or _is_other_shade(work, own, places):
        work.holds.add("shade_or_size_unclear")
    title = _cut(title, [place.span for place in places])
    cut = any(_IS_CLOSED.search(text) for text in (given, option))
    cut = cut or _closed_shade(work, title)
    every = list(dict.fromkeys(codes + [place.code for place in claimed]))
    every = every or [place.code for place in numbers][:1]
    if len(every) > 1 or any(place.code not in every for place in numbers):
        work.holds.add("shade_or_size_unclear")
    strangers = _strangers(work, places)
    if strangers or _is_unsure(work, form, places, codes):
        work.holds.add("shade_or_size_unclear")
    # a shopper is not answered with a product whose name lacks such a word
    work.unclear += [word.replace(JOINT, "_") for word in strangers]
    if codes:
        name, left = [], []
        for text, rest in ((given, given_rest), (option, option_rest)):
            beside, others = _parted(work, rest)
            if beside and _names_no_shade(work.rules, text):
                # "none" beside the code of the other text is no word of its shade
                if _has_letters(work.rules, beside):
                    work.holds.add("shade_or_size_unclear")
                beside, others = [], beside + others
            name, left = name + beside, left + others
    elif (
        name
        and every
        and not ([name] == [place.words for place in places] and _is_value(work, name))
    ):
        # the shop chose one shade by name and the title prints a number: which is it?
        # With the name of the list behind the number the title says so
        work.holds.add("shade_or_size_unclear")
        every = []
    if every:
        name = name + [word for place in places for word in place.words]
        if idle:
            # is the number of the title the shade that the shop did not name?
            work.holds.add("shade_or_size_unclear")
        if _names_no_shade(work.rules, " ".join(name)):
            if _has_letters(work.rules, name):
                work.holds.add("shade_or_size_unclear")
            name, left = [], left + name
    if not every and not name:
        before, said, sign = _closing_name(work, title)
        cut = cut or bool(_IS_CLOSED.search(said))
        if not cut:
            # the "free" of a house says nothing of what is absent
            bare = _cut(title, [(*span, "") for span in work.houses_in(title)])
            there = words_of(bare + " " + option * bool(given))
            twice = [w for w in work.rules.lists["binding_words"] if there.count(w) > 1]
            if idle and said and twice:
                # "talc free blush - stress free" beside the option "matte"
                work.holds.add("shade_or_size_unclear")
            title, name = before, words_of(said)
            found, rest = _shade_parts(work.rules, " ".join(name))
            if len(found) == 1:
                work.beside_shade = _parted(work, rest)[1]
                first = name[0]
                near = [*name, ""]
                every, (name, left) = found, _parted(work, rest)
                ins = _ins_of_a_place(work.rules, near)
                if sign == SEP and ins and "in" in name:
                    if near.count("in") > ins:
                        # "- in love in stock 265": the first may be one of the shade
                        work.holds.add("shade_or_size_unclear")
                    name = [word for word in name if word != "in"]
                    left.insert(0, "in")
                elif first in left and sign == "in":
                    # "made in italy 128": "in" stands before no shade
                    left.insert(0, "in")
    if cut:
        # "1,5" is not the shade 1, nor 5, nor 1.5; a title keeps it as a word
        work.holds.add("shade_not_read")
        printed = [text.strip() for text in (given, option) if _IS_CLOSED.search(text)]
        work.note("shade_name", *printed)
        # the words beside it are words of the name
        left = [*name, *left] if every or given or option else left
        left = [w for w in left if w.endswith("pct") or not _DIGIT.search(w)]
        every, name = [], []
    whole, work.text = work.text, " ".join([title, OPTION, *left, *idle])
    work.taken.append(_Told("shade", whole, work.text))
    if every:
        name = list(dict.fromkeys(name))
        if _has_letters(work.rules, name) or any(map(_DIGIT.search, name)):
            # "12 W" and "12 C" are two shades: the letters are never passed over, nor
            # is the second number of "265 abc5"
            work.holds.add("shade_or_size_unclear")
            work.unclear += [every[0], *(word.replace(JOINT, "_") for word in name)]
            return "unread"
        if name:
            work.note("shade_name", " ".join(name))
        return ":".join(["c", every[0]] + ["-".join(name)] * bool(name))
    if name:
        return "n:" + "-".join(name)
    # a sign, or a text that names no shade: no code gives one to such a listing
    signs = [_MARKS.sub(" ", text).strip(" -") for text in (given, option)]
    signs = [text for text in signs if text and (idle or not words_of(text))]
    work.note("shade_name", *signs)
    if form.shade == "R":
        work.holds.add("shade_not_read")
    return "unread"


# ---------------------------------------------------------------------------
# the house and the words of the name
# ---------------------------------------------------------------------------


def _read_brand(work: _Work) -> str:
    """The house of the field, else the longest spelling in the text, else the house of
    a line. A spelling leaves the name; the words of a line stay in it. A field that
    says "generic" or "n/a" names no house, whatever the title says: held."""
    if work.no_house:
        work.holds.add(BRAND_HOLD)
        return ""
    lists, patterns = work.rules.lists, work.rules.patterns
    spellings, lines = lists["spellings"], lists["lines"]
    found = []
    for match in patterns["spellings"].finditer(work.text):
        if not _stands_alone(work.text, *match.span()):
            continue
        word = listed(match.group(0), spellings)
        found.append((-len(word), match.start(), match.end(), spellings[word]))
    spans: List[Tuple[int, int, str]] = []
    if words_of(work.brand):
        axis = spellings.get(work.brand)
        axis = axis or "+".join(sorted(set(words_of(work.brand))))
        for match in re.finditer(word_source([work.brand]), work.text):
            if _stands_alone(work.text, *match.span()):
                spans.append((match.start(), match.end(), GAP))
    elif found:
        axis = min(found)[3]
    else:
        named = [listed(line, lines) for line in patterns["lines"].findall(work.text)]
        if named:
            return lines[max(named, key=len)]
        work.holds.add(BRAND_HOLD)
        return ""
    spans += [(start, end, GAP) for _, start, end, own in found if own == axis]
    says = {}
    for n, (start, end, _) in enumerate(spans):
        stop = _plus_end(work.text, end)
        if stop > end:
            # "nadira+" is not "nadira"
            work.kept.append(words_of(work.text[start:stop])[-1])
        spans[n] = (start, stop, GAP)
        says[work.text[start:stop]] = (("house", axis),)
    work.swap("house", spans, says)
    return axis


def _bind_words(work: _Work) -> None:
    """A word that says what is absent and the word it stands with are one word of the
    name, each wording its own: "talc_free", "no_talc", "free_from_talc". So "talc free
    mica" is not "mica free talc". What a mark parts is not bound, and the words of a
    shade are none of the name. The "free" of "free delivery" binds nothing."""
    spans, says = [], {}
    if not any(word in work.text for word in ("free", "no", "without")):
        return
    for match in _BOUND.finditer(work.text):
        if match.group(4) and work.rules.patterns["wish_words"].match(
            work.text, match.end() + 1
        ):
            continue
        word = re.sub("[ -]", JOINT, match.group(0))
        spans.append((*match.span(), word))
        says[match.group(0)] = (("name", word.replace(JOINT, "_")),)
    work.swap("bound", spans, says)


def _read_words(work: _Work) -> List[str]:
    """The words of the name, in the order of the text: every word that is left, but
    those that say nothing about which product it is. An Arabic word is none."""
    work.note("edition_word", *work.rules.patterns["edition_words"].findall(work.text))
    spans, says = [], {}
    for match in work.rules.patterns["genuine_words"].finditer(work.text):
        if _is_inside(match, _names_in(work, work.text)):
            continue
        spans.append((*match.span(), GAP))
        says[match.group(0)] = (("nothing", match.group(0)),)
    work.swap("genuine", spans, says)
    _bind_words(work)
    words = [word.replace(JOINT, "_") for word in _names_of(work.text)]
    return [word for word in words if not ARABIC.search(word)]


# ---------------------------------------------------------------------------
# no digit of a listing is lost
# ---------------------------------------------------------------------------


def _digit_words(text: str) -> List[str]:
    return [word for word in _names_of(text) if _DIGIT.search(word)]


def _tally(*texts: str) -> List[int]:
    """How often each digit stands in the texts."""
    whole = "".join(texts).translate(OPEN)
    return [whole.count(digit) for digit in "0123456789"]


def _exact(number: str) -> str:
    """A number without the zeros that say nothing. No digit is rounded away."""
    whole, _, rest = number.partition(".")
    rest = rest.rstrip("0")
    return (whole.lstrip("0") or "0") + ("." + rest if rest else "")


def _is_size(reading: Reading, number: str, unit: str) -> bool:
    """True when the amount is the size of the key, or the same in a second unit."""
    value, own = reading.size_value, reading.size_unit
    if _exact(number) == value and unit in ("", own, own.replace("oz_wt", "oz")):
        return True
    return bool(value and unit) and _one_amount(float(number), unit, float(value), own)


def _swapped(words: List[str]) -> List[str]:
    """A key holds a word once. When a name has "1" twice and "5" beside it, the key
    does not say which of the two stood twice."""
    alike: Dict[str, List[str]] = {}
    for word in words:
        # a joined number is one number: "1" and "1.5" are of one shape
        shape = re.sub(r"\d+(?:[.:_]\d+)*", "#", word)
        alike.setdefault(shape, []).append(word)
    return [
        w for same in alike.values() if 1 < len(set(same)) < len(same) for w in same
    ]


def _shade_words(reading: Reading) -> Set[str]:
    """The code and the words of the shade."""
    if reading.shade in ("none", "unread"):
        return set()
    return {*re.split("[:-]", reading.shade[2:])}


def _not_said(
    rules: Rules, reading: Reading, told: _Told, words: Set[str]
) -> List[str]:
    """The words with a digit that a reader took out of a text, without those that
    stand in the new text or in the key. ``words``: the name."""
    kind, old, new = told.kind, told.old, told.new
    if kind == "gift":
        # its size says nothing about the product, another number may
        old = rules.patterns["measure"].sub(" ", old)
    there: Dict[str, int] = {}
    for word in _digit_words(new):
        there[word] = there.get(word, 0) + 1
    left = []
    for word in _digit_words(old):
        there[word] = there.get(word, 0) - 1
        if there[word] < 0:
            left.append(word)
    number = _ONE_NUMBER.search(old.translate(OPEN)) if left else None
    if number is None:
        return []
    amount = number.group(0)
    if kind == "measure":
        said = _is_size(reading, amount, _measures(rules, old)[0][2])
    elif kind == "spf":
        said = amount.partition(".")[0] == re.sub(r"\D", "", reading.spf)
    elif kind == "wear":
        said = _claim_word(old) in words
    elif kind == "version":
        said = _version_word(old) in words
    elif kind == "bound":
        said = new.replace(JOINT, "_") in words
    elif kind == "strength":
        # a form that never has a strength keeps it in the name
        stated = re.findall(r"_([\d.]+)pct", reading.strength)
        said = _exact(amount) in stated or _exact(amount) + "pct" in words
    elif kind == "percent":
        # "5.0%" stays as "5pct", "0,025%" as "0.025pct"
        plain_one = amount == old[:-1].strip()
        parts = [_exact(amount)] if plain_one else _digit_words(old[:-1])
        said = all({part, part + "pct"} & set(_digit_words(new)) for part in parts)
    else:
        shade = _shade_words(reading) if kind == "shade" else ()
        return [word for word in left if word not in shade]
    return [] if said else left


def _lost_in_fields(
    work: _Work, reading: Reading, given: Mapping[str, Any], texts: Mapping[str, str]
) -> List[str]:
    """The same for the fields: each holds one number at most, and the key has it.
    ``texts``: the shade and the SPF, without the one that is held as not read."""
    out: List[str] = []
    shade = _digit_words(texts.get("shade_text", ""))
    if len(shade) > 1 or not {*shade} <= _shade_words(reading):
        out += shade
    numbers = re.findall(r"\d+", re.sub(r"\.0+(?!\d)", "", texts.get("spf_text", "")))
    if numbers and numbers != re.findall(r"\d+", reading.spf):
        out += numbers
    value, unit = given.get("size_value"), given.get("size_unit")
    field = _field_amount(work.rules, value, unit)
    if field:
        amount = _ONE_NUMBER.search(fold(str(value)))
        if amount and not _is_size(reading, amount.group(0), field[1]):
            out.append(amount.group(0))
    out += re.findall(r"\d+", fold(unit))
    if work.brand not in work.rules.lists["spellings"]:
        brand = [word for word in words_of(work.brand) if _DIGIT.search(word)]
        said = "+".join(sorted({*words_of(work.brand)})) == reading.brand_axis
        out += ([] if said else brand) + _swapped(brand)
    return out


def _unknown_glue(text: str) -> List[Any]:
    """Where a letter and a digit are joined by signs that are not all known there."""
    found = [match for match in _GLUED_SIGN.finditer(text) if match.group(1)]
    return [match for match in found if not KNOWN_GLUE.issuperset(match.group(1))]


def _unsure_numbers(
    work: _Work, houses: List[Tuple[int, int]], fields: Iterable[str]
) -> List[str]:
    """The numbers that can be read in two ways: one glued to a word by a sign that has
    no meaning there, a sum of money with a number on both sides, and one percent that
    two actives of a form without a strength have. ``houses``: where the text has a name
    handed in, whose own signs are none."""
    out, patterns, source = [], work.rules.patterns, work.source
    glued = _unknown_glue(source)
    passed: Set[int] = set()
    if glued:
        for start, end in houses:
            passed.update(range(start, end - 1))
        # the comma of "50ml,20% off" parts a discount from the title
        passed.update(match.start() for match in patterns["discount"].finditer(source))
    if glued and {"spf_not_read", "spf_unexpected"} & work.holds:
        # "spf.5" is held as an spf
        passed.update(match.end() for match in patterns["spf_words"].finditer(source))
    for match in glued:
        if not passed.issuperset(range(*match.span())):
            out.append(source[match.start() : match.end() + 1])
    for text in fields:
        out += [text[match.start() : match.end() + 1] for match in _unknown_glue(text)]
    sums = list(patterns["sum_between"].finditer(source))
    sales: Set[int] = set()
    if sums:
        # the number of a discount with its word is no sum: "9 bd -20% off"
        for match in patterns["discount"].finditer(source):
            sales.update(range(*match.span()))
        for match in patterns["minus_percent"].finditer(source):
            behind = _PAST_BRACKET.match(source, match.end()).end()
            if patterns["discount_words"].match(source, behind):
                sales.add(match.start(1))
    for match in sums:
        # a size may stand behind the sum: "9 bd 50 ml"
        size = patterns["measure"].match(source, match.end())
        if not size and match.end() not in sales:
            out.append(match.group(0) + match.group(1))
    percents = [word for word in work.kept if word.endswith("pct")]
    return out + [word for word in percents if percents.count(word) > 1]


def _lost_digits(
    work: _Work, given: Mapping[str, Any], reading: Reading, words: List[str]
) -> List[str]:
    """What holds a digit of the listing that is not in the key and is not known to say
    nothing about the product. It does not trust the patterns: it asks what each reader
    took out of the text, what went into the key, and what is left. ``words``: the name.
    An axis that is held as not read says so by its own hold."""
    held, name = reading.holds, set(words)
    fields = {
        name: given.get(name, "")
        for name, hold in _FIELD_HOLDS.items()
        if hold not in held
    }
    out = list(work.strange)
    # a sign that no reader knows stands between two digits
    lines = work.rules.patterns["lines"].finditer(work.source)
    named = work.houses_in(work.source) + [line.span() for line in lines]
    source = _cut(work.source, [(start, end, "") for start, end in named])
    for text in (source, work.brand, *fields.values()):
        for sign in _BETWEEN.finditer(text):
            if not _KNOWN_SIGNS.issuperset(sign.group(0)):
                out.append(text[max(sign.start() - 1, 0) : sign.end() + 1])
    brand = "" if work.brand in work.rules.lists["spellings"] else work.brand
    out += _unsure_numbers(work, named, (brand, *fields.values()))
    # what a reader took out is in the key, or on a list of what says nothing
    for told in dict.fromkeys(work.taken):
        if told.kind in _SAYS_NOTHING or _NOT_READ.get(told.kind) in held:
            continue
        out += _not_said(work.rules, reading, told, name)
    # what is left is a word of the name
    left = _digit_words(work.text)
    out += [word for word in left if word.replace(JOINT, "_") not in name]
    if JOINT in work.text:
        left = _digit_words(work.text.replace(JOINT, " "))
    out += _swapped(left + work.kept)
    out += _lost_in_fields(work, reading, given, fields)
    # and no digit left the text in another way
    olds, news = [one.old for one in work.taken], [one.new for one in work.taken]
    if _tally(work.source, *news) != _tally(work.text, *olds):
        out.append(work.source)
    return out


# ---------------------------------------------------------------------------
# no word of a listing is lost
# ---------------------------------------------------------------------------


def _letters(*texts: str) -> Dict[str, int]:
    """How often each letter stands in the texts."""
    whole = "".join(texts).translate(OPEN)
    return {char: whole.count(char) for char in set(whole) if char.isalpha()}


def _letter_words(text: str) -> List[str]:
    """The words of a text that hold a letter or a plus. The check that no digit is lost
    asks for the others."""
    return [w for w in _names_of(text) if w[-1] == "+" or any(map(str.isalpha, w))]


def _new_pluses(work: _Work) -> bool:
    """True when a plus stands alone in the text that was glued to a word before."""
    now, before = (len(_FREE_PLUS.findall(text)) for text in (work.text, work.source))
    return now > before


def _is_true(work: _Work, reading: Reading, axis: str, value: Any) -> bool:
    """True when the finished reading holds what a text was taken to say."""
    lists = work.rules.lists
    if axis == "held":
        return value in reading.holds
    if axis == "nothing":
        silent = ("genuine_words", "wish_words", "request_words", "discount_words")
        found = any(spaced(value) in lists[name] for name in silent)
        return found or value in ("pack of 1", "sum") or not _letter_words(value)
    if axis == "english":
        return {*value.split()} <= {*_own_words(work, work.source)}
    if axis == "name":
        return value in reading.tokens
    if axis == "area":
        form = work.rules.forms.get(reading.form)
        return "area:" + value in reading.tokens or bool(form and form.area == value)
    if axis == "size":
        return _is_size(reading, *value)
    if axis == "house":
        return value == reading.brand_axis
    if axis in ("spf", "mark"):
        head, *marks = reading.spf.split(":")
        said = value == head if axis == "spf" else value in marks
        return said or "spf_not_read" in reading.holds
    return value == getattr(reading, axis)


def _words_without(words: List[str], others: Iterable[str]) -> List[str]:
    """The words without as many of each as the others hold."""
    there: Dict[str, int] = {}
    for word in others:
        there[word] = there.get(word, 0) + 1
    left = []
    for word in words:
        there[word] = there.get(word, 0) - 1
        if there[word] < 0:
            left.append(word)
    return left


def _lost_words(work: _Work, given: Mapping[str, Any], reading: Reading) -> List[str]:
    """The words of the listing that nothing explains. A word is explained when it
    stands in the key, when the text it stood in says something that is true of the
    finished key, or when it is on the closed list of words that say nothing about which
    product it is. Nothing is read here, and no reader is trusted: what one took to say
    another thing than the key does is lost. An axis that is held as not read explains
    its own labels and the words with a digit."""
    known = {*reading.tokens, *_shade_words(reading)}
    out = [word.replace(JOINT, "_") for word in _letter_words(work.text)]
    out = [word for word in out if word not in reading.tokens]
    for told in dict.fromkeys(work.taken):
        if told.says:
            if not all(_is_true(work, reading, *claim) for claim in told.says):
                out += _letter_words(told.old) or [told.old]
            continue
        left = _words_without(_letter_words(told.old), _letter_words(told.new))
        left = [word.replace(JOINT, "_") for word in left]
        if told.kind == "shade":
            left = [word for word in left if word not in _SHADE_LABELS]
        if _NOT_READ.get(told.kind) in reading.holds:
            left = [word for word in left if not _DIGIT.search(word)]
        out += [word for word in left if word not in known]
    # and no letter left the text in another way
    olds, news = [one.old for one in work.taken], [one.new for one in work.taken]
    if _letters(work.heard, *news) != _letters(work.text, *olds):
        out.append(work.heard)
    # a key holds a word once: "talc free mica free" is not "talc free mica"
    there = words_of(work.text.replace(JOINT, " "))
    bound = work.rules.lists["binding_words"]
    out += [word for word in bound if there.count(word) > 1]
    # a plus joins two words, or it is a part of one: here it is neither, and in "+c"
    # it is a part of a word that does not hold it
    unbound = _LAST_PLUS.search(work.text)
    if "+" in work.source:
        unbound = unbound or _FRONT_PLUS.search(work.source)
    if _new_pluses(work) or unbound:
        out.append("+")
    # a shade in Arabic letters is not the one that another shop writes in Latin ones
    out += [word for word in _shade_words(reading) if ARABIC.search(word)]
    return out + _lost_field_words(work, given, reading, known)


def _without_bound(work: _Work, text: str) -> str:
    """A text of a field without the claims that the name has in the same words: "talc
    free cream" beside "calm talc free cream". Of "free of talc" and "no added talc" a
    part is no claim."""
    for told in work.taken:
        if told.kind == "bound":
            words = [re.escape(word) for word in re.split("[ -]", told.old)]
            source = "[ -]".join(words)
            if _WIDE_BOUND.match(told.old):
                source += "|" + "|".join(words)
            text = re.sub(r"(?<![\w+])(?:" + source + r")(?![\w+])", " ", text)
    return text


def _lost_field_words(
    work: _Work, given: Mapping[str, Any], reading: Reading, known: Set[str]
) -> List[str]:
    """The same for the fields. ``known``: the words of the name and of the shade."""
    out, holds = [], reading.holds
    for word in _letter_words(_without_bound(work, given.get("shade_text", ""))):
        excused = "shade_not_read" in holds and _DIGIT.search(word)
        if word not in known and word not in _SHADE_LABELS and not excused:
            out.append(word)
    left = work.rules.patterns["spf_words"].sub(" ", work.spf_left)
    for word in _letter_words(left):
        if not ("spf_not_read" in holds and _DIGIT.search(word)):
            out.append(word)
    signs = work.spf_left.strip(" -")
    if signs and reading.spf == "unread" and not _DIGIT.search(signs):
        # "spf" and "?" are no number, and no code says what it is
        out.append(signs)
    if work.brand in work.rules.lists["spellings"]:
        is_said = reading.brand_axis == work.rules.lists["spellings"][work.brand]
    else:
        words = sorted({*words_of(work.brand)})
        is_said = not words or reading.brand_axis == "+".join(words)
    out += [] if is_said else _letter_words(work.brand)
    unit = fold(given.get("size_unit"))
    if unit and not _is_unit(work.rules, given, reading, unit):
        out.append(unit)
    return out


def _lost_form_words(work: _Work, reading: Reading, text: str) -> List[str]:
    """The words of the form field that the key does not say: "loose" beside a powder,
    another form, or a finer one than the title names. It never gives a form."""
    rules, words = work.rules, words_of(text)
    own = _form_named(rules, text) if words else ""
    said: Set[str] = set()
    if own and refines(rules, reading.form, own):
        found = longest_phrase(rules, text)
        if found:
            kept = " ".join(rules.lists["phrases"][found[2]][1]).replace("_", " ")
            said.update({*found[2].split()} - {*kept.split()})
        for word in rules.patterns["sun_words"].findall(text):
            kept = rules.lists["sun_words"][listed(word, rules.lists["sun_words"])]
            said.update(() if kept else words_of(spaced(word)))
        said.update(own.split("_"))
    elif reading.form in words:
        said = {reading.form}
    said.update(*(phrase.split("_") for phrase in work.whole_phrases))
    said.update([reading.area] if reading.area != "unread" else [])
    words = words_of(_without_bound(work, text))
    return [word for word in words if word not in said | {*reading.tokens}]


def _is_unit(
    rules: Rules, given: Mapping[str, Any], reading: Reading, text: str
) -> bool:
    """True when the text of the unit field is a unit that a key knows, and, with no
    number beside it, that of the size: a unit alone says nothing that the key holds."""
    unit = rules.lists["units"].get(re.sub("[ -]", "", text), "")
    unit = text if text in ("floz", "oz_wt") else unit
    if not unit or fold(str(given.get("size_value") or "")):
        return bool(unit)
    return bool(reading.size_unit) and reading.size_unit in (unit, unit + "_wt")


# ---------------------------------------------------------------------------
# one form word is not enough
# ---------------------------------------------------------------------------


def _names_a_form(work: _Work, text: str) -> bool:
    """True when a form phrase, a sun word or a pan word stands in the text, outside a
    house and a line."""
    text = _cut(text, [(*span, GAP) for span in _names_in(work, text)])
    kinds = [
        work.rules.patterns[name] for name in ("phrases", "sun_words", "pan_words")
    ]
    return any(kind.search(text) for kind in kinds)


def _is_clear_behind(work: _Work, known: Any = None) -> bool:
    """True when nothing stands behind the form word of the title that no reader and no
    list explains: a brush, a jug and a holder are other goods. A version is such a
    word. ``known``: a pattern of what is passed over too."""
    title = work.text.partition(OPTION)[0]
    behind = title.rpartition(FORM)[2]
    if FORM not in title:
        # "duo" stays in the name
        pans = [
            match.end() for match in work.rules.patterns["pan_words"].finditer(title)
        ]
        behind = title[pans[-1] :] if pans else title
    # sizes, shades, SPFs and packs have left the text; hours, a claim and an active may
    # stand there
    behind = " ".join([behind, GAP, *work.beside_shade])
    behind = known.sub(" ", behind) if known else behind
    for name in ("wear", "following_words"):
        behind = work.rules.patterns[name].sub(" ", behind)
    if words_of(behind) or _SHUT.search(behind):
        return False
    return not _names_a_form(work, work.before_version)


def _has_open_word(work: _Work) -> bool:
    """True when a word stands behind the form word of the title that nothing explains.
    Beside a list of shades it is the name's or the shade's, and no text says which. "2
    in 1" and the width of a line are no shade: they are words of the name. So it is
    with a value of the list between two form words, "sunscreen velvet tinted", and with
    a title of which the form word stayed in the name, since the option text says it
    again."""
    rules, title = work.rules, work.text.partition(OPTION)[0]
    if not _has_form(work, title):
        names = [(*span, GAP) for span in _names_in(work, title)]
        return bool(_form_named(rules, _cut(title, names)))
    between = title[title.find(FORM) + 1 : title.rfind(FORM) + 1]
    if _names_of_values(work, between):
        return True
    return not _is_clear_behind(work, _NO_SHADE_NUMBER)


def _is_handed_in(work: _Work, given: Mapping[str, Any]) -> bool:
    """True when something that is no size was handed in: a list of shades or a shade
    field that is not empty, or an option text that is not wholly a size, a pack or an
    SPF. What it says, what was read from it, the form and the title are not asked.

    The option text is asked twice. As it came in, with each Arabic phrase in English,
    the lists of the three explain it whole; and their readers, which stand before this,
    left nothing of it: "35g" may be the code of a shade."""
    if given.get("shades") or given.get("shade_text"):
        return True
    rules, came = work.rules, work.heard.partition(OPTION)[2]
    phrases = arabic_phrases(rules, came)
    came = _cut(came, [(start, end, english) for start, end, _, english, _ in phrases])
    came = _shade_text(rules, _SINGLE.sub(" ", _UVA.sub(" ", came)))
    came = rules.patterns["uva_phrases"].sub(" ", came)
    left = work.text.partition(OPTION)[2]
    return not _BESIDE_SIZES.fullmatch(came + left)


def _names_a_pan_form(work: _Work) -> bool:
    """True when a form phrase stands beside the pan word of the title, outside a house
    and a line. One behind the sign that follows the pan word is a word of the shade,
    "palette - powder blue" and "duo (blush pink)", and so is one of the option text: a
    paint box has such a colour too. A pan word of the option text alone has the whole
    title before it."""
    title = work.source.partition(OPTION)[0]
    title = _cut(title, [(*span, GAP) for span in _names_in(work, title)])
    pan = work.rules.patterns["pan_words"].search(title)
    sign = _PAN_SIGN.search(title, pan.end() if pan else 0)
    end = sign.start() if sign else len(title)
    return bool(work.rules.patterns["phrases"].search(title[:end]))


def _is_place_before_form(work: _Work) -> bool:
    """True when every word for a place in the title stands before the first word from
    which the sunscreen was read, outside a house and a line. Behind that word it may be
    one of the shade, whatever stands between: "sunscreen tinted lip rose 265". The
    title is asked as it was printed, with each Arabic phrase in English where it
    stands. A form that the option text alone names has nothing before it."""
    patterns, title = work.rules.patterns, work.heard.partition(OPTION)[0]
    title = _cut(title, [(*span, GAP) for span in _names_in(work, title)])
    found = arabic_phrases(work.rules, title)
    title = _cut(title, [(first, end, english) for first, end, _, english, _ in found])
    form = [
        match.start()
        for name in _SUN_FORM_LISTS
        for match in patterns[name].finditer(title)
    ]
    places = [match.start() for match in patterns["area_words"].finditer(title)]
    return max(places, default=0) < min(form, default=0)


def _has_second_sign(
    work: _Work, reading: Reading, form: Form, phrase: str, kind: str
) -> bool:
    """True when more than one bare form word says that the listing is of the category.
    A sign is a form phrase of the title that names a place, one with two form words, a
    form word beside a pan word, a word for the face, the eyes or the body, and an SPF;
    and, with nothing unexplained behind the form word, a phrase that needs no other,
    the shop's own word for the kind, ``kind``, and a house that the caller marks. A
    claim, a finish, a colour and an active stand on other goods too. Beside a word for
    another place neither an SPF nor a house is one, but for the SPF of a sunscreen for
    the hands, the lips, the feet or the scalp: that one place is a word of its key.
    Where the form may have a shade, it must stand before the form."""
    rules, phrases = work.rules, work.rules.lists["phrases"]
    if work.has_place_form or work.has_two_words:
        return True
    # "eye cream" of the option text alone names the eyes too
    if work.has_place_word and reading.area in _SIGN_AREAS:
        return True
    own = _cut(work.source, [(*s, GAP) for s in _names_in(work, work.source)])
    if form.code == "multi_pan" and _names_a_pan_form(work):
        return True
    is_clear = _is_clear_behind(work)
    if is_clear and (phrase in rules.lists["sure_phrases"] or _is_kind(rules, kind)):
        return True
    # a place that is a sign itself takes none away, also in a shade: "- eye candy"
    table = rules.lists["area_words"]
    areas = {
        table[listed(one, table)] for one in rules.patterns["area_words"].findall(own)
    }
    has_spf = reading.spf not in ("none", "unread")
    # the form table says of a sunscreen, and of no other form, that it prints an SPF
    is_sun = has_spf and form.spf == "R" and reading.area in _SPF_AREAS
    if is_sun and form.shade != "N":
        is_sun = _is_place_before_form(work)
    title = own.partition(OPTION)[0]
    if is_sun and any(
        phrases[listed(one, phrases)][2]
        for one in rules.patterns["phrases"].findall(title)
    ):
        # a "hand cream" is one, also beside a sun word
        is_sun = False
    if _OTHER_PLACES.search(own):
        return False
    if areas - {*_SIGN_AREAS} and not (is_sun and areas == {reading.area}):
        return False
    return has_spf or is_clear and reading.brand_axis in rules.beauty_houses


def _is_kind(rules: Rules, kind: str) -> bool:
    """True when the shop's word for the kind is, as a whole, an entry of the list."""
    return spaced(kind) in rules.lists["kind_names"]


def _hold_for(word: str) -> str:
    return "arabic_unmapped" if ARABIC.search(word) else "shade_or_size_unclear"


# ---------------------------------------------------------------------------
# a listing, and a shopper's words
# ---------------------------------------------------------------------------


def _in_order(holds: Set[str]) -> Tuple[str, ...]:
    return tuple(hold for hold in HOLD_ORDER if hold in holds)


def _is_text(value: Any) -> bool:
    """True for a text that is read, and for an empty field: no longer text is, nor any
    other value, and nothing else is asked of one. The fold writes some signs as
    several, so its text is measured too, before a pattern of the readers sees it."""
    if value is None or not isinstance(value, str):
        return value is None
    return len(value) <= MOST_SIGNS and len(fold(value)) <= MOST_SIGNS


def _is_shade_list(shades: Any) -> bool:
    """True for a list of shades that is read, and for none. A type that the caller made
    from one of the four is not read: its length and its truth may be a program."""
    if type(shades) not in (tuple, list, set, frozenset):
        return shades is None
    if len(shades) > MOST_SHADES:
        return False
    return all(shade is not None and _is_text(shade) for shade in shades)


def _field(rules: Rules, value: Any) -> str:
    text = plain(rules, value)
    return "" if text in _NO_TEXT else text


def _read(
    work: _Work, given: Mapping[str, Any], loose: bool = False
) -> Tuple[Reading, List[str], str]:
    """The reading, the words of the name in their order, and the form phrase. With
    ``loose`` the sizes, SPF and strengths are read without the form table, and nothing
    is held."""
    rules = work.rules
    # Latin letters of the option text do not make an Arabic title a mixed one
    title = work.heard.partition(OPTION)[0]
    latin = bool(_LATIN.search(title))
    if not latin and ARABIC.search(work.heard):
        work.holds.add("arabic_unmapped")
    _read_version(work)
    work.text = _close_numbers(rules, work.text, _names_in(work, work.text))
    if work.find("count_unread"):
        work.holds.add("multi_pack")
    pan, pack = _read_kinds(work)
    code, phrase = _read_form(work, pan)
    form = rules.forms.get(code)
    area = _read_area(work, form, phrase)
    checked = None if loose else form
    field = _field_amount(rules, given.get("size_value"), given.get("size_unit"))
    glued = work.take_list("glued_measure", SIZE, (("held", "multi_size"),))
    shade_text = _close_numbers(rules, given.get("shade_text", ""), field="shade")
    spf_text = _close_numbers(rules, given.get("spf_text", ""), field="spf")
    if form and form.shade != "N":
        _read_codes(work, form, field if field and field[1] else None, shade_text)
    behind = work.take_list("comma_measure", SIZE, (("held", "multi_size"),))
    unread = bool(glued or behind)
    size_value, size_unit = _read_size(work, checked, field, unread)
    spf = _read_spf(work, checked, spf_text)
    # no form of makeup has a strength in its key
    no_axis = form.strength == "N" if form else rules.category == "makeup"
    strength = _read_strength(work, no_axis)
    if _is_handed_in(work, given):
        # a word of the name may be one of what was handed in: no pair is proven by it
        work.note("shade_handed_in", "yes")
    shade = _read_shade(work, form, shade_text, given.get("shades"))
    brand = _read_brand(work)
    words = _read_words(work)
    if work.shades and _has_open_word(work):
        work.holds.add("shade_or_size_unclear")
    # what a name and a shade that is not read say of the list of shades
    for value in sorted(work.shades):
        if {*words_of(value)} <= {*words}:
            work.note("shade_in_name", value)
    if form and form.shade == "M" and shade == "unread" and len(work.shades) > 1:
        work.note("shade_not_said", "yes")
    # a title whose words of the name are Arabic alone is not read, whatever its option
    # text says, nor is one with a bare number or percent beside them
    named = [w for w in words if _LATIN.search(w) and not _PERCENT_WORD.fullmatch(w)]
    if latin and ARABIC.search(title):
        own = {*words_of(title)}
        own.update(w for w in words if own.issuperset(w.split("_")))
        more = [word for word in words_of(work.text) if ARABIC.search(word)]
        if area and own.isdisjoint(rules.lists["area_words"]):
            more.append(area)
        if (named or more) and not own.intersection(named):
            work.holds.add("arabic_unmapped")
    if form and form.shade == "R" and all(_PERCENT_LEFT.fullmatch(w) for w in words):
        work.holds.add("identity_empty")
    reading = Reading(
        category=rules.category,
        key_version=rules.key_version,
        brand_axis=brand,
        form=code,
        tokens=tuple(sorted({*words, *work.kept})),
        shade=shade.replace(JOINT, "_"),
        size=size_value + size_unit or "unread",
        spf=spf,
        strength="none" if checked and checked.strength == "N" else strength,
        pack=pack,
        size_value=size_value,
        size_unit=size_unit,
        holds=() if loose else _in_order(work.holds),
        facts=tuple(work.facts),
        counts=tuple(work.counts),
        area=area or "unread",
        uva=work.uva,
    )
    if {*reading.holds} <= {*SOFT_HOLDS}:
        work.lost = _lost_digits(work, given, reading, words + work.kept)
        work.lost_words = _lost_words(work, given, reading)
        work.lost_form = _lost_form_words(work, reading, given.get("form_text", ""))
    if not loose and (work.lost or work.lost_words or work.lost_form):
        more = {_hold_for(word) for word in work.lost_words}
        more |= {"shade_or_size_unclear"} if work.lost else set()
        more |= {"form_unknown"} if work.lost_form else set()
        for hold in map(_hold_for, work.lost_words + work.lost_form):
            is_arabic = hold == "arabic_unmapped"
            work.counts.append("arabic_word_held" if is_arabic else "word_held")
        holds, counts = _in_order({*reading.holds, *more}), tuple(work.counts)
        reading = replace(reading, holds=holds, counts=counts)
    if form and not loose and {*reading.holds} <= {*SOFT_HOLDS}:
        if not _has_second_sign(
            work, reading, form, phrase, given.get("kind_text", "")
        ):
            work.holds.add("one_form_word")
            holds = _in_order({*reading.holds, *work.holds})
            reading = replace(reading, holds=holds)
    return reading, words, phrase


def read_listing(
    rules: Rules,
    *,
    title: Any,
    option_text: Any = "",
    brand_text: Any = "",
    shade_text: Any = "",
    size_value: Any = None,
    size_unit: Any = "",
    spf_text: Any = "",
    shades: Any = (),
    form_text: Any = "",
    kind_text: Any = "",
) -> Reading:
    """One listing read from its title, its option text and the fields a shop gives.
    ``form_text`` gives no form: a word of it that the key does not say holds.
    ``kind_text``, the shop's own word for the kind of its goods, lifts the hold of one
    bare form word and no other; no word of it is asked for. A value that is not read, a
    text of more than ``MOST_SIGNS`` signs among them, holds the listing."""
    texts = [title, option_text, brand_text, shade_text, size_unit, spf_text, form_text]
    every = (*texts, kind_text)
    # the one place where a value of the caller comes in. One that is not read is passed
    # on as an empty one, and its kind holds the listing at the end
    strange = [type(value).__name__ for value in every if not _is_text(value)]
    texts = [value if _is_text(value) else None for value in texts]
    title, option_text, brand_text, shade_text, *others = texts
    size_unit, spf_text, form_text = others
    kind_text = kind_text if _is_text(kind_text) else None
    # the size may be a number
    if not (_is_text(size_value) or isinstance(size_value, (int, float, Decimal))):
        strange.append(type(size_value).__name__)
        size_value = None
    if not _is_shade_list(shades):
        strange.append(type(shades).__name__)
        shades = None
    text = " ".join([plain(rules, title), OPTION, _field(rules, option_text)])
    text = _SEPARATOR.sub(" " + SEP + " ", text)
    given = {
        "shade_text": _field(rules, shade_text),
        "size_value": size_value,
        "size_unit": size_unit,
        "spf_text": fold(spf_text),
        "shades": shades,
        "form_text": _field(rules, form_text),
        "kind_text": _field(rules, kind_text),
    }
    work = _Work(rules, text, _field(rules, brand_text))
    _read_arabic(work)
    house = field_text(plain(rules, brand_text))
    work.no_house = house in rules.lists["brand_stand_ins"]
    for value in (*texts, size_value):
        work.strange += strange_numbers(value)
    work.strange += strange
    return _read(work, given)[0]


def _take_sums(work: _Work) -> None:
    """A sum of money leaves when its number stands alone: the "10 bd" of "5n-10 bd" is
    the end of a longer number."""
    inside: Set[int] = set()
    for match in _RUN.finditer(work.text):
        for _, _, start, end in _Run(work.rules, work.text, match, "").parts():
            inside.update(range(start + 1, end))
    sums = [match.span() for match in work.rules.patterns["sum"].finditer(work.text)]
    says = {work.text[slice(*span)]: (("nothing", "sum"),) for span in sums}
    work.swap("sum", [(*span, GAP) for span in sums if not inside & {*span}], says)


#: what a shopper asks for and no key of a plain product holds
_ASKED_PACKS = ("refill_words", "mini_words", "travel_words", "gift", "multi_pack")
_ASKED_PACKS += ("multi_pack_words", *(kind + "_words" for kind in KIND_HOLDS))


def clean_reference(rules: Rules, text: Any) -> Reference:
    """A shopper's own words, read by the same readers; nothing is held. Request words
    and sums of money leave first. A digit or a word that would be lost stays as a word
    with "#", which no key holds: then no product fits. So does a word of a pack or of a
    gift: a plain product is no refill, no tester and no set. A text of more than
    ``MOST_SIGNS`` signs is answered as an empty one."""
    text = text if _is_text(text) else None
    words = plain(rules, text)
    work = _Work(rules, _SEPARATOR.sub(" " + SEP + " ", words))
    _read_arabic(work)
    work.strange = strange_numbers(text)
    _take_sums(work)
    for name in ("request_words", "wish_words"):
        said = work.rules.patterns[name]
        spans = [(*match.span(), GAP) for match in said.finditer(work.text)]
        says = {work.text[a:b]: (("nothing", work.text[a:b]),) for a, b, _ in spans}
        work.swap(name, spans, says)
    reading, left, phrase = _read(work, {}, loose=True)
    hints = rules.lists["form_hints"]
    forms = (reading.form,) if reading.form else ()
    if phrase in hints:
        forms = tuple(hints[phrase])
    elif not forms:
        found = rules.patterns["form_hints"].findall(work.source)
        named = [listed(word, hints) for word in found]
        if named:
            forms = tuple(hints[named[-1]])
            hinted = set(named)
            left = [word for word in left if word not in hinted]
    shade = "unread" if reading.shade == "none" else reading.shade
    last = left[-1] if left else ""
    if shade == "unread" and _CLOSING_CODE.fullmatch(last) and not work.lost:
        # "24h" and "3d" are words of a name, also when no form is named
        claim = rules.patterns["wear"].fullmatch(last)
        if last not in rules.lists["not_shade_codes"] and not claim:
            shade = "c:" + last
            left = [word for word in left if word != last]
    # what is not clear stays in the words: it fits no product, and none is picked
    lost = work.lost + work.lost_words + work.two_forms
    lost += [told.old.strip() for told in work.taken if told.kind in _ASKED_PACKS]
    tokens = {*left, *work.kept, *work.unclear, *("#" + one for one in lost)}
    return Reference(
        text=words,
        brand_axis=reading.brand_axis,
        tokens=tuple(sorted(tokens)),
        forms=forms,
        shade=shade,
        size=reading.size,
        spf=reading.spf,
        strength=reading.strength,
    )
