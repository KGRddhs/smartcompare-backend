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
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Tuple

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
)
BRAND_HOLD = "brand_unclear"
#: what only a whole run of listings shows
GROUP_HOLDS = (
    "barcode_conflict",
    "key_conflict",
    "strength_partial",
    "identity_ambiguous",
)

DATA = Path(__file__).resolve().parents[3] / "data"

#: Arabic-Indic and extended digits, the Arabic decimal point, comma and percent sign,
#: and the lengthening mark, which leaves
_DIGITS = {0x0660 + n: str(n) for n in range(10)}
_DIGITS.update({0x06F0 + n: str(n) for n in range(10)})
_DIGITS.update({0x066B: ".", 0x060C: ",", 0x066A: "%", 0x0640: ""})
#: two Arabic letters that are written in two ways, the apostrophes, which leave, and
#: the other hyphens, the dashes and the minus sign, which are read as the hyphen
_LETTERS = {0x0649: 0x064A, 0x0629: 0x0647, 0x27: "", 0x60: ""}
_LETTERS.update({0x2018: "", 0x2019: "", 0x02BC: ""})
_LETTERS.update({mark: "-" for mark in (*range(0x2010, 0x2016), 0x2212)})

#: one Arabic letter
ARABIC = re.compile(
    "[\u0620-\u063f\u0641-\u064a\u066e-\u06d3\u06d5"
    "\u06ee\u06ef\u06fa-\u06ff\u0750-\u077f]"
)
_ARTICLE_LETTERS = "\u0627\u0644"
_ARTICLE = "(?:" + _ARTICLE_LETTERS + ")?"
#: a run of letters and digits; a decimal number is one word
_WORDS = re.compile(r"\d+(?:\.\d+)+[^\W_]*|[^\W_]+")

_WORD_LISTS = (
    "padding",
    "kit_words",
    "set_words",
    "tester_words",
    "sample_words",
    "multi_pack_words",
    "pan_words",
    "pan_words_dropped",
    "refill_words",
    "mini_words",
    "gift_starts",
    "free_from_words",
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
    "sun_words",
    "tint_words",
    "two_letter_padding",
    "not_shade_codes",
)
_WORD_TABLES = ("free_from_phrases", "sun_textures", "form_hints")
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
    """The lists of one category with the names the caller handed in. ``lists`` and
    ``patterns`` are for this package only."""

    category: str
    key_version: str
    lists_version: str
    forms: Mapping[str, Form]
    brands: Tuple[Tuple[str, Tuple[str, ...]], ...]
    lines: Tuple[Tuple[str, str, bool], ...]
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


def words_of(text: str) -> List[str]:
    return _WORDS.findall(text)


def spaced(text: str) -> str:
    """The text with a space for every hyphen, and single spaces."""
    return " ".join(text.replace("-", " ").split())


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


def _clean_lists(doc: Mapping[str, Any], brands: Any, lines: Any) -> Dict[str, Any]:
    """The lists with every word folded, and the names the caller handed in."""
    same = {fold(old): fold(new) for old, new in doc["same_words"].items()}
    spelled = re.compile(word_source(same))

    def clean(word: str) -> str:
        return spaced(spelled.sub(lambda match: same[match.group(0)], fold(word)))

    out: Dict[str, Any] = {"same_words": same}
    for name in _WORD_LISTS:
        out[name] = tuple(clean(word) for word in doc.get(name, ()))
    for name in _WORD_TABLES:
        out[name] = {clean(key): value for key, value in doc[name].items()}
    out["phrases"] = {clean(text): (code, keep) for text, code, keep in doc["phrases"]}
    units = [(clean(w), unit) for unit, words in doc["units"].items() for w in words]
    out["unit_words"] = tuple(word for word, _ in units)
    out["units"] = {word.replace(" ", ""): unit for word, unit in units}
    kept = doc["two_letter_words"]
    out["two_letter_words"] = None if kept == "all" else frozenset(kept)
    out["edition_tokens"] = frozenset(words_of(" ".join(out["edition_words"])))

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
    names = _WORD_LISTS + _WORD_TABLES + _NAME_TABLES + ("same_words",)
    out = {name: re.compile(word_source(lists[name])) for name in names}

    # every place where a form phrase starts, and the phrases one after the other
    phrase = word_source(lists["phrases"])
    out["phrases"] = re.compile("(?=(" + phrase + "))")
    out["phrase_next"] = re.compile(phrase)

    # a number and its unit; two numbers glued by a comma are no number
    unit = "(" + word_source(lists["unit_words"]).replace(r"(?<!\w)", "") + ")"
    number = r"(?<![\w.\x06])(?<!\d,)(\d+(?:\.\d+)?|\.\d+)[ -]?"
    out["measure"] = re.compile(number + unit)
    glued = r"(?<![\w.])(?<!\d,)\d+(?:,\d+)+(?:\.\d+)?[ -]?"
    out["glued_measure"] = re.compile(glued + unit)

    free = word_source(lists["free_from_words"])
    source = r"(%s)[ -]free(?!\w)|(?<!\w)free[ -]from[ -](%s)"
    out["free_from"] = re.compile(source % (free, free))
    gift = r"(?:\+ ?)?" + word_source(lists["gift_starts"])
    out["gift"] = re.compile(gift + r"|(?<!\w)(free)(?!\w)")

    spf = word_source(lists["spf_words"], closed=False)
    out["spf_seen"] = re.compile(spf + r"(?![^\W\d_])")
    number = r"[ :-]?(\d{1,3})(?!\d)(\+| plus(?!\w))?"
    source = r"(?:(?<!\w)(uv)[ -])?%s%s(?:[ -](uv)(?!\w))?"
    out["spf"] = re.compile(source % (spf, number))

    # an empty list gives a pattern that finds nothing, never one that finds all
    claims = [word_source(fold(word) for word in wear[kind]) for kind in _WEAR_KINDS]
    claims = [claim.replace(r"(?<!\w)", "") for claim in claims]
    source = r"(?<![\w.])\d{1,3}(?:[ -]?%s|[ -]%s|%s)(?!\w)"
    out["wear"] = re.compile(source % tuple(claims))

    money = word_source(lists["currency_words"], closed=False).replace(r"(?<!\w)", "")
    amount = r"\d+(?:[.,]\d+)*"
    source = r"(?<!\w)(?<!\d[.,])%s[ -]?%s(?!\w)|(?<!\w)%s[ -]?%s(?!\w)(?![.,]\d)"
    out["sum"] = re.compile(source % (amount, money, money, amount))
    return out


@lru_cache(maxsize=16)
def _rules_of(category: str, brands: Any, lines: Any) -> Rules:
    common, own = _read_lists("common"), _read_lists(category)
    doc = {**common, **own}
    rows = [dict(zip(doc["form_fields"], row)) for row in doc["forms"]]
    lists = _clean_lists(doc, brands, lines)
    return Rules(
        category=category,
        key_version=own["key_version"],
        lists_version=common["lists_version"] + "+" + own["lists_version"],
        forms=Table({row["code"]: _form(category, row) for row in rows}),
        brands=brands,
        lines=lines,
        lists=Table(lists),
        patterns=Table(_patterns(lists, doc["wear_claim_units"])),
    )


def load_rules(category: str, *, brands: Any = (), lines: Any = ()) -> Rules:
    """The rules of ``makeup`` or ``skincare``; any other category is a ValueError.
    ``brands`` is ``((axis, (spelling, ...)), ...)`` and ``lines`` is
    ``((line, axis, is_sun_line), ...)``. The same arguments give the same object while
    it is among the last 16."""
    if category not in CATEGORIES:
        raise ValueError("no such category: %r" % (category,))
    houses = tuple((axis, tuple(spellings)) for axis, spellings in brands)
    return _rules_of(category, houses, tuple(tuple(line) for line in lines))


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


def category_of(text: Any) -> Optional[str]:
    """``makeup``, ``skincare`` or None, by the product words of the text alone."""
    makeup, skincare = load_rules("makeup"), load_rules("skincare")
    words = plain(skincare, text)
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
