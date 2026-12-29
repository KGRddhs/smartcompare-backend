"""The word lists and the form table of makeup and skincare.

``load_rules`` reads the file that both categories share and the file of the category;
the last 16 sets of rules are kept. Every list word is folded the way a title is
folded, so words are compared in one spelling. House and line names are never shipped:
the caller hands them in.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import (
    Any,
    Dict,
    FrozenSet,
    Iterable,
    Iterator,
    List,
    Mapping,
    Optional,
    Tuple,
)

from app.services.kb_text_clean import key_text

CATEGORIES = ("makeup", "skincare")

#: a title that names more or less than the one product
KIND_HOLDS = ("kit", "set", "tester", "sample")
#: what one title does not say clearly enough, in the order the first is named
LISTING_HOLDS = (
    "multi_pack",
    "arabic_unmapped",
    "form_unknown",
    "shade_or_size_unclear",
    "unit_unclear",
    "multi_size",
    "size_implausible",
    "mini_no_size",
    "size_not_read",
    "spf_unexpected",
    "spf_not_read",
    "shade_unexpected",
    "shade_not_read",
    "identity_empty",
    "one_form_word",
)
BRAND_HOLD = "brand_unclear"
#: what a listing leaves out, and a code may say
SOFT_HOLDS = ("size_not_read", "shade_not_read", "spf_not_read")
#: a listing held for these alone still names its product
NAMED_HOLDS = SOFT_HOLDS + ("one_form_word",)
#: what only a whole run of listings shows
GROUP_HOLDS = (
    "barcode_conflict",
    "key_conflict",
    "strength_partial",
    "identity_ambiguous",
    "key_outdated",
)

DATA = Path(__file__).resolve().parents[3] / "data"

#: Arabic-Indic and extended digits, the Arabic decimal point, comma and percent sign,
#: and the lengthening mark, which leaves
_DIGITS = {0x0660 + n: str(n) for n in range(10)}
_DIGITS.update({0x06F0 + n: str(n) for n in range(10)})
_DIGITS.update({0x066B: ".", 0x060C: ",", 0x066A: "%", 0x0640: ""})
#: the Arabic letters that are written in several ways, those of a Persian keyboard
#: among them, the apostrophes, which leave, and the other hyphens, the dashes and the
#: minus sign, which are read as the hyphen
_LETTERS = {0x0649: 0x064A, 0x0629: 0x0647, 0x27: "", 0x60: ""}
_LETTERS.update({0x06CC: 0x064A, 0x06A9: 0x0643, 0x0671: 0x0627})
_LETTERS.update({letter: 0x0647 for letter in (0x06C1, 0x06D5, 0x06BE)})
_LETTERS.update({0x2018: "", 0x2019: "", 0x02BC: ""})
_LETTERS.update({mark: "-" for mark in (*range(0x2010, 0x2016), 0x2212)})
# two signs that look like the minus sign
_LETTERS.update({0x02D7: "-", 0x2796: "-"})

#: a character by its number, or the sign that such a reference begins with
_REFERENCE = re.compile(r"&(?:#[xX][0-9a-fA-F]+|#\d+|amp);", re.ASCII)
_NAMED_REFERENCE = re.compile(r"&[a-zA-Z]+;")
#: the names of the blanks. Any other name that the fold writes as nothing, such as that
#: of an accent without its letter, is the name of a sign
_BLANK_NAMES = re.compile(
    "&(?:nbsp|NonBreakingSpace|ensp|emsp|numsp|puncsp|MediumSpace|thinsp|ThinSpace"
    "|hairsp|VeryThinSpace|ThickSpace|Tab|NewLine);"
)
#: the names of signs that the fold writes in letters
_LETTER_NAMES = re.compile("&(?:numero|incare|oS|circledS);")
#: what stands between two digits
_BETWEEN_DIGITS = re.compile(r"(?<=\d)\D+(?=\d)")
#: signs glued between a letter and a digit, with no blank
GLUED = r"(?<=[^\W\d_])(?:[^\w\s]|_)+(?=\d)"
_GLUED_SIGNS = re.compile(GLUED)
#: the signs that have a meaning there, whole: "spf-50", "shade:5", "pa+++50ml",
#: "50ml/1.7 fl oz", "cream(50ml)", "cream[50ml]", "(new)50ml", "[new]50ml", "#5" and
#: "cream|50ml"
KNOWN_GLUE = frozenset("-:+/([)]#|")
#: a sign that the fold takes out: it stands for a reference to no character
_GONE = "'"
#: a reference may stand inside another one, but no text of a shop nests more
_MOST_REFERENCES = 8
#: a number reference that is still there then: one put together from other references,
#: such as "&AMP;#10106;" or "&#85&shy;51;", or one that was written in other signs.
#: One in hexadecimal digits may lack its end: "&#xbd" shows no plain digit. The bounds
#: keep the time of a long text in step with its length. One that passes a bound, with
#: nine names in a row or 201 signs behind its first digit, is found as well
_NAME = "(?:&?[a-z]{2,24};)"
_NAMED, _TOO_MANY = _NAME + "{0,8}", _NAME + "{9}"
_NUMBER_SIGN = "(?:[0-9]|(?:&|(?<=;))[a-z]{2,24};)"
_JOINED_REFERENCE = re.compile(
    "(?:&" + _NAMED + "|" + _TOO_MANY + ")(?:#|(?<=num;))"
    "(?:" + _TOO_MANY + "|" + _NAMED + "(?:"
    "x(?:" + _TOO_MANY + "|" + _NAMED + "[0-9a-f])|"
    "[0-9](?:" + _NUMBER_SIGN + "{201}|" + _NUMBER_SIGN + "{0,200}(?:;|(?<=semi;)))))",
    re.ASCII | re.IGNORECASE,
)
#: a reference that the fold leaves as it stands
_LEFT_REFERENCE = re.compile(r"&(?:#x[0-9a-f]|(?:#[0-9a-f]+|[a-z][a-z0-9]*);)")

#: the middle dot and the other dots that part a discount from a text. The fold writes
#: the Greek one as the middle dot
DOTS = "\u2022\u2023\u2219\u25aa\u25cf\u25e6\u00b7"

#: one Arabic letter
ARABIC = re.compile(
    "[\u0620-\u063f\u0641-\u064a\u066e-\u06d3\u06d5"
    "\u06ee\u06ef\u06fa-\u06ff\u0750-\u077f]"
)
_ARTICLE_LETTERS = "\u0627\u0644"
_ARTICLE = "(?:" + _ARTICLE_LETTERS + ")?"

#: a closed number: one that no reader may take apart. Each digit and each sign of it is
#: written as one of these letters, which no folded text holds, so it is one word
_OPEN = "0123456789.,+/-"
_SHUT = "".join(chr(0xFF71 + n) for n in range(len(_OPEN)))
CLOSE = str.maketrans(_OPEN, _SHUT)
OPEN = str.maketrans(_SHUT, _OPEN)
SHUT = "[" + _SHUT + "]"
#: a word that is or holds a closed number
CLOSED = r"(?<!\w)(?=\w*" + SHUT + r")\w+"
#: a run of letters and digits with each plus that is glued to its end: "calm+" is not
#: "calm"; a decimal number is one word
_WORDS = re.compile(r"\d+(?:\.\d+)+[^\W_]*\+*|[^\W_]+\+*")

_WORD_LISTS = (
    "small_words",
    "kit_words",
    "set_words",
    "tester_words",
    "sample_words",
    "multi_pack_words",
    "pan_words",
    "pan_words_dropped",
    "refill_words",
    "mini_words",
    "travel_words",
    "size_asking_words",
    "gift_starts",
    "unscented_words",
    "denial_words",
    "binding_words",
    "name_marks",
    "shade_words",
    "non_form_phrases",
    "edition_words",
    "spf_words",
    "uva_phrases",
    "actives",
    "stray_percent_words",
    "discount_words",
    "no_shade_words",
    "currency_words",
    "request_words",
    "other_product_words",
    "formula_words",
    "tint_words",
    "not_shade_codes",
    "sure_phrases",
    "kind_names",
)
_WORD_TABLES = ("free_from_words", "sun_words", "sun_textures", "form_hints")
#: a phrase of protection as a key can hold it: two to four words of plain letters
_UVA_PHRASE = re.compile("[a-z]{1,20}(?: [a-z]{1,20}){1,3}")
#: the lists that are made of others: the words that say nothing about the product by
#: the place where they do so, each word of an area with the area, the words that no
#: plain name of a shade holds, and the claims and actives that may stand behind a form
#: word
_MADE_LISTS = (
    "genuine_words",
    "wish_words",
    "area_words",
    "value_words",
    "following_words",
)
_NAME_TABLES = ("spellings", "lines", "sun_lines")
_WEAR_KINDS = ("spaced_or_glued", "spaced", "glued")


class Table(Mapping[str, Any]):
    """A mapping that cannot be changed."""

    def __init__(self, items: Mapping[str, Any]) -> None:
        self._items = dict(items)

    def __getitem__(self, key: str) -> Any:
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


@dataclass(frozen=True)
class Form:
    """One row of the form table. ``shade``, ``size``, ``spf`` and ``strength`` say
    whether the form requires (R), may have (M) or never has (N) that axis."""

    code: str
    category: str
    type: str
    texture: str
    area: str
    use_type: str
    shade: str
    size: str
    spf: str
    strength: str
    size_range: Mapping[str, Tuple[float, float]]
    refines: str
    bare_oz: str


@dataclass(frozen=True, eq=False)
class Rules:
    """The lists of one category with the names the caller handed in. ``beauty_houses``:
    the axes of the houses that sell goods of this category and nothing that could be
    taken for them. ``lists`` and ``patterns`` are for this package only."""

    category: str
    key_version: str
    lists_version: str
    forms: Mapping[str, Form]
    brands: Tuple[Tuple[str, Tuple[str, ...]], ...]
    lines: Tuple[Tuple[str, str, bool], ...]
    beauty_houses: FrozenSet[str]
    lists: Mapping[str, Any] = field(repr=False)
    patterns: Mapping[str, Any] = field(repr=False)


def fold(text: Any) -> str:
    """The text in one spelling: lower case, ASCII digits, no accent, no lengthening
    mark, no apostrophe, single spaces. A value that is no text is an empty text."""
    out = key_text(text).translate(_DIGITS)
    if not out.isascii():
        out = unicodedata.normalize("NFD", out)
        out = "".join(c for c in out if unicodedata.category(c) != "Mn")
        # the digits of every other script
        out = "".join(str(unicodedata.decimal(c, c)) for c in out)
        out = unicodedata.normalize("NFC", out)
    return " ".join(out.translate(_LETTERS).split())


@lru_cache(maxsize=4096)
def _alone(sign: str) -> str:
    """How the fold writes one sign that stands alone."""
    return fold(sign)


def _in_digits(sign: str) -> bool:
    """True when the fold writes the number of a sign in plain digits."""
    return any(char in "0123456789" for char in _alone(sign))


def _is_hidden(sign: str) -> bool:
    """True when the fold shows no sign in its place: it takes it out, or writes a blank
    or a letter."""
    return not _alone(sign) or any(c.isalnum() or c.isspace() for c in _alone(sign))


def _leaves(text: str) -> bool:
    """True when the fold takes the whole text out, so that what stands on either side
    of it comes together."""
    return fold("1" + text + "1") == "11"


def _written_out(reference: str) -> str:
    """The sign behind a character reference."""
    if _leaves(reference):
        return _GONE
    if reference[1] != "#":
        return "&"
    digits, base = reference[2:-1].lower(), 10
    if digits[0] == "x":
        digits, base = digits[1:], 16
    # the fold takes a number past the last character out, so none comes here
    return chr(int(digits.lstrip("0") or "0", base))


def _named_sign(name: str) -> str:
    """How the sign behind a reference by name stands in the text as written."""
    if _BLANK_NAMES.fullmatch(name):
        return " "
    return _GONE if _LETTER_NAMES.fullmatch(name) else fold(name) or _GONE


def _brought_together(text: str) -> List[str]:
    """What stands between two digits of a text and leaves in the fold: "1'5" is no 15.
    No list of signs is asked but the fold itself."""
    shapes = {ord(c): "1" for c in set(text) if not c.isascii() and _in_digits(c)}
    between = dict.fromkeys(_BETWEEN_DIGITS.findall(text.translate(shapes)))
    return [signs for signs in between if _leaves(signs)]


def _hidden_glue(text: str) -> List[str]:
    """The signs glued between a letter and a digit of a text as a shop wrote it, where
    the fold hides one of them, or where a known sign stands beside one that is not: the
    known one may part the text. The readers ask for the others in the folded text."""
    for _ in range(_MOST_REFERENCES):
        names = set(_NAMED_REFERENCE.findall(text))
        if not names:
            break
        signs = {one: _named_sign(one) for one in names}
        text = _NAMED_REFERENCE.sub(lambda match: signs[match.group(0)], text)
    others = [c for c in set(text) if not c.isascii()]
    # an apostrophe that Unicode calls a letter, and the lengthening mark, are signs
    shapes = {ord(c): _GONE for c in others if c.isalpha() and not _alone(c)}
    # a sign such as the one for square metres holds a digit and is none
    shapes.update({ord(c): "1" for c in others if c.isalnum() and _in_digits(c)})
    glued = dict.fromkeys(_GLUED_SIGNS.findall(text.translate(shapes)))
    found = []
    for signs in glued:
        known = {_alone(sign) in KNOWN_GLUE for sign in signs}
        if len(known) > 1 or any(_is_hidden(sign) for sign in signs):
            found.append(signs)
    return found


def strange_numbers(text: Any) -> List[str]:
    """What a text, as a shop wrote it, holds beside plain numbers: the signs that have
    a number value in Unicode and are not read as one (a digit in a dark ring, a Roman
    number, a letter that counts), and the signs between two digits, or glued between a
    letter and a digit, that the fold takes out. A character reference that is left
    stands for a sign nobody has seen, so it counts as one of them."""
    if not isinstance(text, str):
        return []
    lost = _brought_together(text)
    if text.isascii() and "&" not in text:
        return lost + _hidden_glue(text)
    folded = fold(text)
    for _ in range(_MOST_REFERENCES):
        signs = {one: _written_out(one) for one in set(_REFERENCE.findall(text))}
        if not signs:
            break
        text = _REFERENCE.sub(lambda match: signs[match.group(0)], text)
        lost += _brought_together(text)
    lost += _hidden_glue(text)
    # what leaves does so out of the middle of a reference too, and so does a character
    # that is not seen and is read as a blank
    hidden = {c for c in set(text) if unicodedata.category(c) in ("Cc", "Cf")}
    gone = hidden | {c for c in set(text) if _leaves(c)}
    shown = unicodedata.normalize("NFKC", "".join(c for c in text if c not in gone))
    left = lost + _JOINED_REFERENCE.findall(re.sub("&+", "&", shown))
    left += _LEFT_REFERENCE.findall(folded)
    signs = dict.fromkeys(text + folded)
    signs = [c for c in signs if unicodedata.numeric(c, None) is not None]
    return left + [sign for sign in signs if not _in_digits(sign)]


def words_of(text: str) -> List[str]:
    return _WORDS.findall(text)


def spaced(text: str) -> str:
    """The text with a space for every hyphen, and single spaces."""
    return " ".join(text.replace("-", " ").split())


def field_text(text: str) -> str:
    """The words of a folded field, or its signs when it holds no word: "n/a" and "N.A."
    are one text, and so are two dashes with a blank between them and without one."""
    return " ".join(words_of(text)) or "".join(text.split())


def word_source(words: Iterable[str], closed: bool = True) -> str:
    """A pattern for any one of ``words`` as a whole word, the longest first. A hyphen
    inside a phrase reads as a space, and an Arabic word is also found behind the
    article. With ``closed`` false, letters or digits may stand right behind it."""
    lettered: List[str] = []
    signs: List[str] = []
    for word in sorted(set(words), key=lambda w: (-len(w), w)):
        body, last = "", ""
        for part in word.split():
            if body:
                body += "[ -]" if last.isalnum() else "[ -]?"
            body += re.escape(part)
            last = part[-1]
        if closed and last.isalnum():
            body += r"(?!\w)"
        if ARABIC.match(word):
            body = _ARTICLE + body
        if word[:1].isalnum():
            lettered.append(body)
        elif body:
            signs.append(body)
    groups = []
    if lettered:
        groups.append(r"(?<!\w)(?:" + "|".join(lettered) + ")")
    if signs:
        groups.append("(?:" + "|".join(signs) + ")")
    return "(?:" + "|".join(groups) + ")" if groups else "(?!)"


def listed(found: str, table: Any) -> str:
    """The list word behind a text that ``word_source`` found: as it stands, behind the
    article, or with a blank beside a sign left out."""
    word = spaced(found)
    bare = word[2:] if word.startswith(_ARTICLE_LETTERS) else word
    for text in (word, bare):
        if text in table:
            return text
    tight = {key.replace(" ", ""): key for key in table}
    return tight.get(word.replace(" ", "")) or tight[bare.replace(" ", "")]


#: what may stand before a word of an Arabic phrase: "the", "for the", "and the", "and
#: for the", and a bare "for" before three letters or more
_LEAD = "(?:\u0627\u0644|\u0644\u0644|\u0644(?=\\w{3}))?"
_AND = "(\u0648(?=\u0627\u0644|\u0644\u0644))?"


def _arabic_source(phrases: Iterable[str]) -> str:
    """A pattern for each phrase as a group of its own, behind one for "and"; the
    longest phrase first, and of equals the first. No phrase runs over an "and": "the
    wash and the scrub" are two things."""
    inner = "[ -]" + _LEAD
    found = ["(" + inner.join(phrase.split()) + ")" for phrase in phrases]
    return r"(?<!\w)" + _AND + _LEAD + "(?:" + "|".join(found) + r")(?!\w)"


def arabic_phrases(rules: Rules, text: str) -> List[Tuple[int, int, bool, str, Any]]:
    """Each phrase of the Arabic table in a text: its place, whether "and" is glued to
    it, its words in English, and the English phrases that say as much."""
    if not (rules.lists["arabic"] and ARABIC.search(text)):
        return []
    out = []
    for match in rules.patterns["arabic"].finditer(text):
        _, english, enough = rules.lists["arabic"][match.lastindex - 2]
        out.append((match.start(), match.end(), bool(match.group(1)), english, enough))
    return out


def plain(rules: Rules, text: Any) -> str:
    """The folded text with the spellings of the list made one."""
    same, pattern = rules.lists["same_words"], rules.patterns["same_words"]
    return pattern.sub(lambda match: same[match.group(0)], fold(text))


def _read_lists(name: str) -> Dict[str, Any]:
    path = DATA / ("category_lexicon_%s.json" % name)
    return json.loads(path.read_text(encoding="utf-8"))


def _form(category: str, row: Mapping[str, Any]) -> Form:
    values = dict(row)
    ranges = {unit: (low, high) for unit, (low, high) in row["size_range"].items()}
    values["size_range"] = Table(ranges)
    return Form(category=category, **values)


def _area_of(areas: Mapping[str, str], text: str) -> str:
    """The area that a form phrase names, empty when none."""
    return next((areas[word] for word in text.split() if word in areas), "")


#: the lists of which no word tells two products apart: claims and finishes, praise and
#: skin types, sizes and packs, small words, words of sale, place and money, and the
#: units
_NEVER_NAMES = (
    "unscented_words",
    "formula_words",
    "non_form_phrases",
    "uva_phrases",
    "spf_words",
    "refill_words",
    "mini_words",
    "travel_words",
    "size_asking_words",
    "pan_words",
    "multi_pack_words",
    "gift_starts",
    "kit_words",
    "set_words",
    "tester_words",
    "sample_words",
    "sun_textures",
    "tint_words",
    "form_hints",
    "area_words",
    "small_words",
    "binding_words",
    "denial_words",
    "no_shade_words",
    "discount_words",
    "currency_words",
    "request_words",
    "genuine_words",
    "wish_words",
    "unit_words",
    "name_marks",
    "claims_of_both",
)


#: the lists of claims that each category has for itself
_CLAIMS = ("formula_words", "sun_textures")
#: the lists of which no word stands in a value that is a plain name of a shade; the
#: form words of both categories stand beside them
_NO_VALUES = (
    "claims_of_both",
    "tint_words",
    "non_form_phrases",
    "free_from_words",
    "unscented_words",
    "area_words",
    "actives",
    "refill_words",
    "mini_words",
    "travel_words",
    "size_asking_words",
    "multi_pack_words",
    "pan_words",
    "gift_starts",
    "kit_words",
    "set_words",
    "tester_words",
    "sample_words",
    "spf_words",
    "uva_phrases",
    "unit_words",
)


def _never_names(
    doc: Mapping[str, Any], out: Mapping[str, Any], clean: Any
) -> Tuple[FrozenSet[str], Tuple[FrozenSet[str], ...]]:
    """The single words that never tell two products apart, and the phrases of several
    words, of which each counts whole: the "day" of "all day" is a claim, that of "day
    cream" is a name."""
    entries = [entry for name in _NEVER_NAMES for entry in out[name]]
    # the words of a form: "serum", and what a phrase leaves in the name, "face_wash"
    forms = [(text, keep) for text, _, keep in doc["phrases"]]
    for text, keep in (*forms, *doc["sun_words"].items()):
        entries += [clean(word.replace("_", " ")) for word in keep]
        entries += [] if " " in text else [clean(text)]
    # a word that the lists know in two spellings
    twins = [text for texts, _, _ in doc["same_thing"] for text in texts]
    entries += [word for text in twins for word in words_of(clean(text))]
    found = {frozenset(word.strip("+") for word in words_of(one)) for one in entries}
    singles = frozenset(word for words in found if len(words) == 1 for word in words)
    return singles, tuple(words for words in found if len(words) > 1)


def _clean_lists(
    doc: Mapping[str, Any], other: Mapping[str, Any], brands: Any, lines: Any
) -> Dict[str, Any]:
    """The lists with every word folded, and the names the caller handed in. ``other``:
    the file of the other category."""
    same = {fold(old): fold(new) for old, new in doc["same_words"].items()}
    spelled = re.compile(word_source(same))

    def clean(word: str) -> str:
        return spaced(spelled.sub(lambda match: same[match.group(0)], fold(word)))

    out: Dict[str, Any] = {"same_words": same}
    for name in _WORD_LISTS:
        out[name] = tuple(clean(word) for word in doc.get(name, ()))
    for name in _WORD_TABLES:
        out[name] = {clean(key): value for key, value in doc[name].items()}
    for name, scope in (("genuine_words", "anywhere"), ("wish_words", "shopper")):
        found = [entry for entry, where, _, _ in doc["says_nothing"] if where == scope]
        out[name] = tuple(clean(entry) for entry in found)
    areas = doc["area_words"].items()
    out["area_words"] = {clean(word): area for area, words in areas for word in words}
    out["phrases"] = {
        clean(text): (code, keep, _area_of(out["area_words"], clean(text)))
        for text, code, keep in doc["phrases"]
    }
    arabic = [(clean(one[0]), clean(one[1]), one[2:]) for one in doc["arabic"]]
    arabic.sort(key=lambda one: -len(one[0]))
    out["arabic"] = tuple(
        (text, english, tuple(clean(more) for found in enough for more in found))
        for text, english, enough in arabic
    )
    out["pan_forms"] = frozenset(doc.get("pan_forms", ()))
    # every word of a phrase that names a form, and the pan words
    named = (*out["phrases"], *out["sun_words"], *out["pan_words"])
    out["form_words"] = frozenset(word for text in named for word in text.split())
    units = [(clean(w), unit) for unit, words in doc["units"].items() for w in words]
    out["unit_words"] = tuple(word for word, _ in units)
    out["units"] = {word.replace(" ", ""): unit for word, unit in units}
    stand_ins = doc["brand_stand_ins"]
    out["brand_stand_ins"] = frozenset(field_text(fold(text)) for text in stand_ins)
    out["edition_tokens"] = frozenset(words_of(" ".join(out["edition_words"])))
    # the words by which a title of either category is read as a claim
    claims = (word for one in (doc, other) for name in _CLAIMS for word in one[name])
    out["claims_of_both"] = tuple(clean(word) for word in claims)
    out["never_names"] = _never_names(doc, out, clean)
    follow = ("formula_words", "non_form_phrases", "unscented_words", "actives")
    out["following_words"] = tuple(word for name in follow for word in out[name])
    more = [clean(row[0]) for one in (doc, other) for row in one["phrases"]]
    more += [clean(word) for one in (doc, other) for word in one["sun_words"]]
    more += [clean(word) for word in other.get("tint_words", ())]
    out["value_words"] = (*(w for name in _NO_VALUES for w in out[name]), *more)

    # sorted, so that no answer depends on the order of the names
    spellings: Dict[str, str] = {}
    for axis, spelling in sorted((axis, s) for axis, found in brands for s in found):
        spellings.setdefault(clean(spelling), fold(axis))
    named: Dict[str, str] = {}
    for line, axis, _ in sorted(lines):
        named.setdefault(clean(line), fold(axis))
    out["spellings"], out["lines"] = spellings, named
    out["sun_lines"] = tuple(clean(line) for line, _, is_sun in lines if is_sun)
    return out


def _patterns(lists: Mapping[str, Any], wear: Mapping[str, Any]) -> Dict[str, Any]:
    names = _WORD_LISTS + _WORD_TABLES + _NAME_TABLES + _MADE_LISTS + ("same_words",)
    out = {name: re.compile(word_source(lists[name])) for name in names}
    out["arabic"] = re.compile(_arabic_source(text for text, _, _ in lists["arabic"]))

    # every place where a form phrase starts, and the phrases one after the other
    phrase = word_source(lists["phrases"])
    out["phrases"] = re.compile("(?=(" + phrase + "))")
    out["phrase_next"] = re.compile(phrase)

    # a number and its unit; a closed number before a unit is no amount
    unit = "(" + word_source(lists["unit_words"]).replace(r"(?<!\w)", "") + ")"
    number = r"(?<![\w.\x06])(?<!\d,)(\d+(?:\.\d+)?|\.\d+)[ -]?"
    out["measure"] = re.compile(number + unit)
    glued = r"(?<!\w)\w*" + SHUT + "[ -]?"
    out["glued_measure"] = re.compile(glued + unit)
    out["comma_measure"] = re.compile(r"(?<=\d,)\d+(?:\.\d+)?[ -]?" + unit)
    out["own_measure"] = re.compile(r"(?:\d+(?:\.\d+)?|\.\d+)[ -]?" + unit)
    out["unit_end"] = re.compile(r"\d" + unit + "$")

    # "x 1-2", "1-2 x" and "pack of 1,5" are counts, but no count that can be read
    several = "(?:" + CLOSED + r"|(?<![\w.])\d+\.\d+)"
    counted = r"(?<!\w)(?:[x\u00d7] ?|pack[ -]of[ -])%s(?!\w| ?%%|[ -]?%s)"
    counted += r"|(?<!\w)[x\u00d7]%s"
    counted += r"|%s(?: ?[x\u00d7](?=\d|\W|$|%s)|[ -]?packs?(?!\w|[ -]of))"
    out["count_unread"] = re.compile(counted % (several, unit, SHUT, several, SHUT))

    # "oil free", "free from oil", "without oil"
    free = word_source(lists["free_from_words"])
    source = r"(%s)[ -]free(?!\w)|(?<!\w)(?:free[ -]from|without)[ -](%s)"
    out["free_from"] = re.compile(source % (free, free))
    # "not tinted", "non-tinted", "without a set": what is denied is not said
    denied = ("tint_words", "area_words", "phrases", "sun_words", "set_words")
    denied += ("kit_words", "mini_words", "travel_words", "refill_words", "pan_words")
    source = "%s[ -](?:for[ -])?(?:the[ -]|a[ -])?%s"
    words = [word for name in denied for word in lists[name]]
    denial = source % (word_source(lists["denial_words"]), word_source(words))
    # "not suitable for face", "refill not included": the word "not" reaches over one
    # word and "for" to an area, and back to a word of a pack right before it
    far = r"(?<!\w)not[ -][^\W\d_]+[ -]for[ -](?:(?:the|your)[ -])?"
    far += word_source(lists["area_words"])
    packs = ("refill_words", "mini_words", "travel_words")
    back = word_source(word for name in packs for word in lists[name])
    # and "does not include a refill"
    lacks = r"(?<!\w)not[ -]includ(?:e|es|ed|ing)[ -](?:(?:a|the)[ -])?" + back
    out["denial"] = re.compile(denial)
    out["denial_far"] = re.compile(far + "|" + back + r"[ -]not(?!\w)|" + lacks)
    gift = r"(?:\+ ?)?" + word_source(lists["gift_starts"])
    out["gift"] = re.compile(gift + r"|(?<!\w)(free)(?!\w)")

    spf = word_source(lists["spf_words"], closed=False)
    out["spf_seen"] = re.compile(spf + r"(?:(?![^\W\d_])|(?=" + SHUT + "))")
    out["spf_end"] = re.compile(spf + r"[ :-]?\d{1,3}$")
    out["spf_unread"] = re.compile(spf + r"[ :-]?(?=\w*" + SHUT + r")\w+")
    # "spf30 plus" ends there, or stands before a size: "spf30 plus urea" is spf30
    # and so before a form or a claim that was read, where a mark stands
    plus = r"(\+| plus(?= *(?:[\x02\x03\x04]|[^\w\s\x01-\x07]|$)))?"
    source = r"(?:(?<!\w)|%s[ :-]?)(\d{1,3})(?=\W|$|pa ?\+)(?:\.0+(?!\d))?"
    out["spf_field"] = re.compile(source % spf + plus)
    number = r"[ :-]?(\d{1,3})(?!\d)(?:\.0+(?!\d))?"
    out["spf"] = re.compile(spf + number + plus)

    # an empty list gives a pattern that finds nothing, never one that finds all
    claims = [word_source(fold(word) for word in wear[kind]) for kind in _WEAR_KINDS]
    claims = [claim.replace(r"(?<!\w)", "") for claim in claims]
    source = r"(?<![\w.])\d{1,3}(?:[ -]?%s|[ -]%s|%s)(?!\w)"
    out["wear"] = re.compile(source % tuple(claims))

    # a discount that cannot be a strength: at most a hundred percent, with a minus
    # glued before it and joined to no other number, or with nothing but its own words
    # inside one pair of brackets, or behind a parting sign at the end of a text
    number = r"(?:100|\d{1,2}(?:\.\d+)?)"
    source = r"(?<![^\s(\[\x02\x03])-(%s) ?%%(?![^\w\s()\[\]]*(?:\d|%s))"
    out["minus_percent"] = re.compile(source % (number, SHUT))
    word = word_source(lists["discount_words"])
    said = "((?:%s *)+%s ?%%(?: *%s)*|%s ?%%(?: *%s)+)"
    said = said % (word, number, word, number, word)
    # the comma of "50ml,20% off" parts, that of "5,20%" may be a part of the number
    comma = r"(?:(?<=[^\W\d_])|(?<=[\x01\x04\x05] )),"
    parting = "(?:[\x02" + DOTS + "]|" + comma + ")"
    source = r"\( *%s *\)|\[ *%s *\]|%s *%s *(?=\x03|$)"
    out["discount"] = re.compile(source % (said, said, parting, said))

    money = word_source(lists["currency_words"], closed=False).replace(r"(?<!\w)", "")
    amount = r"\d+(?:[.,]\d+)*"
    source = r"(?<!\w)%s[ -]?%s(?!\w)|(?<!\w)%s[ -]?%s(?!\w)"
    out["sum"] = re.compile(source % (amount, money, money, amount))
    # "15 bd 10", "15 bd + 10": the sum may be either number. Blanks and signs may stand
    # behind the word, but the option text is a text of its own. The search starts at
    # the start of a number alone, so that a long joined one is walked once
    source = r"(?<![\w.,])[.,]?%s[ -]?%s(?:[^\w\x03]|_)*?(?=([.,]?\d+))"
    out["sum_between"] = re.compile(source % (amount, money))
    return out


@lru_cache(maxsize=16)
def _rules_of(category: str, brands: Any, lines: Any, marked: Any) -> Rules:
    common, own = _read_lists("common"), _read_lists(category)
    doc, other = {**common, **own}, _read_lists(CATEGORIES[category == CATEGORIES[0]])
    for phrase in doc["uva_phrases"]:
        if not (isinstance(phrase, str) and _UVA_PHRASE.fullmatch(phrase)):
            raise ValueError("no phrase that a key can hold: %r" % (phrase,))
    rows = [dict(zip(doc["form_fields"], row)) for row in doc["forms"]]
    lists = _clean_lists(doc, other, brands, lines)
    return Rules(
        category=category,
        key_version=own["key_version"],
        lists_version=common["lists_version"] + "+" + own["lists_version"],
        forms=Table({row["code"]: _form(category, row) for row in rows}),
        brands=brands,
        lines=lines,
        beauty_houses=marked,
        lists=Table(lists),
        patterns=Table(_patterns(lists, doc["wear_claim_units"])),
    )


def load_rules(
    category: str, *, brands: Any = (), lines: Any = (), beauty_houses: Any = ()
) -> Rules:
    """The rules of ``makeup`` or ``skincare``; any other category is a ValueError.
    ``brands`` is ``((axis, (spelling, ...)), ...)`` and ``lines`` is
    ``((line, axis, is_sun_line), ...)``. ``beauty_houses``: the axes of ``brands`` of
    which one form word is enough in this category; one that is not among them is a
    ValueError, and so is a spelling or a line with no letter and no digit. The same
    arguments give the same object while it is among the last 16."""
    if category not in CATEGORIES:
        raise ValueError("no such category: %r" % (category,))
    houses = tuple((axis, tuple(spellings)) for axis, spellings in brands)
    marked = frozenset(fold(axis) for axis in beauty_houses)
    if not marked <= {fold(axis) for axis, _ in houses}:
        raise ValueError("a marked house is not among the brands")
    named = tuple(tuple(line) for line in lines)
    names = [spelling for _, spellings in houses for spelling in spellings]
    if not all(words_of(fold(name)) for name in (*names, *(line[0] for line in named))):
        raise ValueError("a house or a line has a name of signs alone")
    return _rules_of(category, houses, named, marked)


def rules_for(rules: Rules, category: str) -> Rules:
    """``rules`` when they are of ``category``, else the shipped rules of it."""
    return rules if rules.category == category else load_rules(category)


def refines(rules: Rules, special: str, general: str) -> bool:
    """True when the two forms are equal, or ``special`` is a texture of ``general``."""
    if special == general:
        return True
    form = rules.forms.get(special)
    return form is not None and form.refines != "" and form.refines == general


def longest_phrase(rules: Rules, text: str) -> Optional[Tuple[int, int, str]]:
    """The longest form phrase, the last one of equals, as its start, end and words."""
    found = None
    for match in rules.patterns["phrases"].finditer(text):
        phrase = listed(match.group(1), rules.lists["phrases"])
        if found is None or len(phrase) >= len(found[2]):
            found = (match.start(1), match.end(1), phrase)
    return found


def _in_english(rules: Rules, text: str) -> str:
    """The text with each phrase of the Arabic table in its English words."""
    out, end = [], 0
    for start, stop, _, english, _ in arabic_phrases(rules, text):
        out += [text[end:start], " | ", english, " | "]
        end = stop
    return "".join(out) + text[end:]


def category_of(text: Any) -> Optional[str]:
    """``makeup``, ``skincare`` or None, by the product words of the text alone: one
    word is enough. The category of a listing is never taken from it alone, since a jug
    of cream has such a word too: ``read_listing`` holds such a title."""
    makeup, skincare = load_rules("makeup"), load_rules("skincare")
    words = _in_english(skincare, plain(skincare, text))
    if skincare.patterns["other_product_words"].search(words):
        return None
    words = skincare.patterns["non_form_phrases"].sub(" | ", words)
    if skincare.patterns["sun_words"].search(words):
        return "skincare"
    one, other = longest_phrase(makeup, words), longest_phrase(skincare, words)
    if one is None and other is None:
        return None
    if one is None or other is None:
        return "makeup" if other is None else "skincare"
    in_makeup = (len(one[2]), one[0]) >= (len(other[2]), other[0])
    return "makeup" if in_makeup else "skincare"
