"""RDR-TEXT, step 1: what a shop's answer says about strength and size outside the title. Count only.

A product whose title names no strength, or whose one size is not in its title, may state it elsewhere
in the answer that the reader already holds: in its attribute list (WooCommerce) or in its description.
HostTexts reads both for every kept product and counts what it finds, RunTexts adds the hosts up. No request
is sent and no row changes. No text is kept: with samples on, a short piece around a finding goes to the log.
"""

from __future__ import annotations

import hashlib
import html
import re
from collections import Counter
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple
from urllib.parse import unquote

from scripts import feed_row_rules as rules

AXES = ("strength", "size")
#: what the title and the option titles say of a kept product; each product is in one of these. held: they are silent
#: here, but the reader took a strength for the product's id, from more words of the title or from the brand
STATES = (
    "known",
    "title_many",
    "title_odd",
    "several_options",
    "set",
    "other_kind",
    "held",
    "silent",
    "error",
)
#: the fields of a line, after the products seen (kept) and those that came a second time (again)
COUNTS = (
    STATES
    # the silent products by their attribute list, and by their description
    + (
        "field_absent",
        "field_none",
        "field_loose",
        "field_many",
        "field_doubt",
        "field_one",
    )
    + ("text_absent", "text_long", "text_none", "text_bare", "text_many", "text_one")
    # of text_one: the word parfum stands alone there as well; of text_none: a part of a word for a strength
    + ("text_one_bare", "text_hint")
    # those where both name one value; those that would get one: from the list, or from the text where the list is mute
    + ("both_same", "both_other", "fill_field", "fill_text")
    # the silent products that the shop has in stock; bare and many: the list is mute, the text not clear; one_bare: of
    # stock_fill_text, those of text_one_bare; address: of fill_text, bare and many, those whose address names a value
    + (
        "stock_silent",
        "stock_fill_field",
        "stock_fill_text",
        "stock_bare",
        "stock_many",
    )
    + ("stock_one_bare", "stock_address")
    # the held products whose list or text names another strength than their id; those of them in stock
    + ("held_other", "stock_held_other")
    # the known products: those that only an option title names; what the source names, against the title (same_title:
    # the text only repeats the title)
    + (
        "by_option",
        "same_field",
        "other_field",
        "same_text",
        "same_title",
        "other_text",
    )
    + ("same_bare", "other_bare", "many_text")
)
RAW_CAP = 40000  # characters of HTML; a longer text is counted as long and not read
HIT_CAP = 60  # strengths and sizes in one text; more: long
LIST_CAP = 40  # attributes of a product, terms read of them in all; more: many
TERM_CAP = 100  # characters of an attribute's name or term; longer: no plain value
#: sample lines for one host and axis. Silent: the list names one value; only the text does; the two name different
#: ones; a source is not clear; the text holds a part of a word for a strength, but none that is read. Known: the list
#: names another value; the text does. Held: one of them does
SAMPLES = {
    "field": 24,
    "text": 24,
    "clash": 12,
    "unclear": 12,
    "unread": 8,
    "other_field": 24,
    "other_text": 8,
    "held_other": 8,
}
#: one group is written whole, so that each of its products can be looked at: the silent ones whose list names one
#: strength. With every other group full a host stays under the 500 lines that the log takes in a second
ALL_SAMPLES = {("strength", "field"): 250}
ADDRESS_CAP = 2000  # characters read of an address, from its end
TITLE_CAP = 500  # characters read of a title, and of the title of an option
OPTIONS_CAP = 250  # option titles read of one product
RUN_SAMPLES = 4000  # sample lines in one run

_FOLD = str.maketrans(
    {
        "\u0623": "\u0627",
        "\u0625": "\u0627",
        "\u0622": "\u0627",
        "\u0629": "\u0647",
        "\u0649": "\u064a",
        "\u00e9": "e",
        "\u00e8": "e",
        "\u00ea": "e",
        "\u00ee": "i",
        "\u2019": "'",
    }
    | {chr(0x660 + k): str(k) for k in range(10)}
    | {chr(0x6F0 + k): str(k) for k in range(10)}
    | {"\u066b": ".", "\u066c": ",", "\u060c": ","}
)
_MARKS = re.compile("[\u0640\u064b-\u0652\u200b-\u200f\ufeff]")


def _norm(value: Any) -> str:
    """``value`` in lower case on one line: entities resolved, digits and letter forms made one."""
    text = html.unescape(html.unescape(value)) if isinstance(value, str) else ""
    text = _MARKS.sub("", text.lower()).translate(_FOLD)
    return " ".join(text.split())


_PARFUM = "(?:\u0628\u0627\u0631\u0641\u064a\u0648\u0645|\u0628\u0627\u0631\u0641\u064a\u0645|\u0628\u0627\u0631\u0641\u0627\u0645|\u0628\u0627\u0631\u0641\u0627\u0646|\u0628\u0627\u0631\u0641\u0648\u0645|\u0628\u0631\u0641\u064a\u0648\u0645|\u0628\u0631\u0641\u0627\u0646|\u0628\u0631\u0641\u064a\u0645|\u0628\u064a\u0631\u0641\u064a\u0648\u0645)"
_EAU_DE = r"(?:(?:\u0627\u0648\u0647|\u0627\u0648\u0621|\u0627\u0648)\s*(?:\u062f\u064a|\u062f\u0648|\u062f)|\u0645\u0627\u0621)\s*"
#: a strength in full counts also where a shop glued it to the word before
_STRENGTH = re.compile(
    r"(?P<Extrait>\bextrait(?:\s+de\s+(?:parfum|perfume))?\b|(?:\u0627\u0643\u0633\u062a\u0631\u064a\u062a|\u0627\u0643\u0633\u062a\u0631\u064a\u0647)(?:\s*(?:\u062f\u064a|\u062f\u0648|\u062f)\s*"
    + _PARFUM
    + r")?)|(?P<EDP>e(?:au|ue|ua)[\s-]+d[eu][\s-]+(?:parfum|perfum)e?s?\b|\be\.?d\.?p(?![a-z])|"
    + _EAU_DE
    + _PARFUM
    + r"|\u0645\u0627\u0621 (?:\u0627\u0644)?\u0639\u0637\u0631(?![\u0621-\u064a]))|(?P<EDT>eau[\s-]+de[\s-]+toilet+e?s?\b|\be\.?d\.?t(?![a-z])|"
    + _EAU_DE
    + r"(?:\u062a\u0648\u0627\u0644\u064a\u062a|\u062a\u0648\u0627\u0644\u062a|\u062a\u0648\u064a\u0644\u064a\u062a|\u0637\u0648\u0627\u0644\u064a\u062a)|(?<![\u0621-\u064a])(?:\u062a\u0648\u0627\u0644\u064a\u062a|\u062a\u0648\u0644\u064a\u062a)(?![\u0621-\u064a]))|(?P<EDC>eau[\s-]+de[\s-]+cologne\b|\be\.?d\.?c(?![a-z])|"
    + _EAU_DE
    + "(?:\u0643\u0648\u0644\u0648\u0646\u064a\u0627|\u0643\u0648\u0644\u0648\u0646))"
)
#: a bare "parfum" is a strength of its own, but "le parfum" is a name, "maison de parfum" and "parfum de" a house
_BARE = re.compile(
    r"(?<!\ble )(?<!\bde )(?<!\bdu )(?<!\bof )(?<!\bessential )(?<![a-z-])parfum(?![a-z]|\s+(?:d[eu]\b|d'|prive))"
)
#: the two ways to write the ingredient
_ONE_INGREDIENT = re.compile(
    r"\bparfum\s*[(/]\s*fragrance\b|\bfragrance\s*[(/]\s*parfum\b"
)
#: parts of words for a strength, for the samples of texts in which none is read
_HINT = re.compile(
    r"\beaux?\b|parf(?!ums?\b)|toil|extr\w{1,6} de\b|\u0628\u0627\u0631\u0641|\u0628\u0631\u0641|\u0628\u064a\u0631\u0641|\u062a\u0648\u0627\u0644\u064a\u062a|\u062a\u0648\u064a\u0644\u062a|\u0643\u0648\u0644\u0648\u0646|\u0627\u0643\u0633\u062a\u0631|\u0627\u0644\u062a\u0631\u0643\u064a\u0632"
)
_INGREDIENTS = re.compile(
    r"\bingredients?\b|limonene|linalool|coumarin|\u0627\u0644\u0645\u0643\u0648\u0646\u0627\u062a"
)
#: a line is a list of ingredients too when alcohol or aqua is an item of it, and parfum is one
_SOLVENTS = re.compile(
    r"(?:^|[,;:/|(\u2022\u00b7]|\. | - | and | & )\s*(?:sd )?(?:alcohol|aqua)\b"
    r"(?= ?(?:denat|40|39|$|[,;/|().\u2022\u00b7]|- |and |& ))"
)
_LISTED = re.compile(
    r"(?:^|[,;:/|\u2022\u00b7]|\. | - | and | & )\s*(?:perfume\s*[(/]\s*)?parfum\b\s*\)?\s*(?:\([^()]{0,40}\)\s*)?"
    r"(?=$|[,;/|\u2022\u00b7]|\.(?: |$)| - | and | & )"
)
#: "Eau de" at the end of a line: the word that belongs to it stands on the next one
_PARTED = re.compile(
    r"(?i)\b(eau(?:[\s-]+d[eu])?|extrait[\s-]+de|[\u0623\u0627]\u0648 \u062f[\u064a\u0648])\s*[\r\n]\s*"
)
#: right before a value: words for the strength of the page's own bottle
_LABEL = re.compile(
    r"(?:\bconcentration|\bstrength|\btype|\u062a\u0631\u0643\u064a\u0632(?: \u0627\u0644\u0639\u0637\u0631)?|\u0627\u0644\u0646\u0648\u0639)\W*(?:(?:is|of|an?)\W+)*$"
)
_ML = re.compile(
    r"(?<!\d)(?<!\d[.,])(\d{1,4}(?:[.,]\d{1,2})?)\s*-?\s*"
    r"(?:ml|m\.l\.?|mil+ilit(?:er|re)s?|\u0645\u0644\u0644\u064a\u0644\u062a\u0631|\u0645\u0644\u064a\u0644\u062a\u0631|\u0645\u0644\u0644\u064a|\u0645\u0644\u064a|\u0645\u0644\u0644|\u0645\u0644|\u0645\.\u0644)(?![a-z\u0621-\u064a])"
)
#: goods that are no bottle of perfume to spray: a strength or a size says nothing about them
_OTHER_GOODS = re.compile(
    r"\b(?:oils?|attars?(?! collection)|dehn|dahn\w*|cpo|roll[ -]?on|mukhallat|mukhamm?aria"
    r"|(?:body|hair|scented|room|linen|home|pillow) (?:mist|spray|perfume)|mist|deo\w*|lotion|cream|gel"
    r"|shampoo|soap|balm|candles?|diffusers?|burners?|incense|bukhoor|bakhoor|b[au]kh(?:u|ou|oo|o)r|muattar|moattar"
    r"|mubakhar|dukh?oon|maamoul|mamoul|agarwood|oudh? chips|charcoal|lighter|(?:air )?freshener|all over spray|body splash"
    r"|splash|powder|grams?|gms?|tolas?|samples?|decants?|vials?|empty|box only|after ?shave"
    r"|(?:body|hand|hair|beard|face) (?:wash|veil|butter|milk|sanitizer|perfume)|shower|sanitizer|car perfume"
    r"|fabric (?:softener|spray|perfume|mist)|home fragrance|solid perfume|mouthwash|talc|antiperspirant"
    r"|atomi[sz]ers?|refills?|replacement|spare|tahara|factice|conc(?:\W*d|entrated)\W+perf\w*"
    r"|discovery (?:box|collection))\b|\b\d+(?:\.\d+)?\s?(?:g|gms?|gr|grms?|grams?|kg|tolas?)\b"
    r"|\u062f\u0647\u0646|\u0632\u064a\u062a|\u0628\u062e\u0648\u0631|\u062f\u062e\u0648\u0646|\u0645\u0628\u062e\u0631|\u0645\u062e\u0645\u0631\u064a|\u0635\u0627\u0628\u0648\u0646|\u062e\u0634\u0628 (?:\u0627\u0644)?\u0639\u0648\u062f|\u0645\u0639\u0645\u0648\u0644|\u0645\u0639\u0637\u0631|\u0644\u0648\u0634\u0646|\u0644\u0644\u0634\u0639\u0631|\u0627\u0644\u0634\u0639\u0631|\u0644\u0644\u062c\u0633\u0645|\u062a\u0648\u0644\u0647|[0-9]\s?[\u062c\u063a]\u0631\u0627\u0645|\u0641\u062d\u0645|\u0639\u064a\u0646\u0647|\u062a\u0642\u0633\u064a\u0645"
    r"|(?<![\u0621-\u064a])(?:\u0627\u0644)?(?:\u0641\u0627\u0631\u063a|\u0641\u0627\u0631\u063a\u0647|\u0641\u0648\u0627\u062d\u0647|\u0641\u0648\u0627\u062d\u0627\u062a|\u0645\u0641\u0627\u0631\u0634|\u0633\u064a\u0627\u0631\u0647|\u0637\u0647\u0627\u0631\u0647|\u0627\u0633\u062a\u062d\u0645\u0627\u0645|\u062f\u064a\u0648\u062f\u0631\u0646\u062a|\u062f\u064a\u0648\u062f\u0631\u0627\u0646\u062a|\u0633\u0628\u0644\u0627\u0634|\u0645\u064a\u0633\u062a|\u0628\u0643\u062c|\u0628\u0648\u0643\u0633|\u0643\u0631\u064a\u0645)"
    r"(?![\u0621-\u064a])|\u0639\u0637\u0631 (?:\u0627\u0644)?\u0634\u0639\u0631|\u0639\u0637\u0631 (?:\u0627\u0644)?\u062c\u0633\u0645|\u0645\u0632\u064a\u0644 \u0639\u0631\u0642|\u0642\u0637\u0639 \u063a\u064a\u0627\u0631"
)
_WORD = re.compile("[a-z\u0621-\u064a]+")
#: words that may stand beside a strength or a size in an attribute's term and change nothing
_PLAIN_WORDS = frozenset(
    "eau de du parfum parfums perfume perfumes fragrance fragrances toilette cologne extrait edp edt edc natural spray "
    "sprays vaporisateur vapo bottle size volume fl oz ml milliliter milliliters millilitre millilitres x intense for "
    "men mens man women womens woman s unisex him her "
    "\u0639\u0637\u0631 \u0639\u0637\u0648\u0631 \u0645\u0646 \u0644 \u0641\u064a \u0644\u0644\u0631\u062c\u0627\u0644 \u0644\u0644\u0646\u0633\u0627\u0621 \u0644\u0644\u062c\u0646\u0633\u064a\u0646 \u0631\u062c\u0627\u0644\u064a \u0646\u0633\u0627\u0626\u064a \u0628\u062a\u0631\u0643\u064a\u0632 \u062a\u0631\u0643\u064a\u0632 \u062d\u062c\u0645 \u0628\u062d\u062c\u0645 \u0645\u0644 \u0645\u0644\u064a \u0645\u0644\u0644\u064a \u0628\u062e\u0627\u062e \u0632\u062c\u0627\u062c\u0647 \u0639\u0628\u0648\u0647".split()
)


def _names(*words: str) -> frozenset:
    return frozenset(_norm(word) for word in words)


_STRENGTH_NAMES = _names(
    *("concentration", "fragrance concentration", "perfume concentration", "strength"),
    *(
        "\u0627\u0644\u062a\u0631\u0643\u064a\u0632",
        "\u062a\u0631\u0643\u064a\u0632",
        "\u062a\u0631\u0643\u064a\u0632 \u0627\u0644\u0639\u0637\u0631",
        "\u0646\u0648\u0639 \u0627\u0644\u062a\u0631\u0643\u064a\u0632",
    ),
)
#: an attribute that may also hold a gender or a family of scents: only a strength in it says something
_TYPE_NAMES = _names(
    *(
        "type",
        "types",
        "product type",
        "fragrance type",
        "perfume type",
        "\u0627\u0644\u0646\u0648\u0639",
        "\u0646\u0648\u0639 \u0627\u0644\u0639\u0637\u0631",
    ),
)
_SIZE_NAMES = _names(
    *(
        "size",
        "sizes",
        "volume",
        "capacity",
        "bottle size",
        "\u0627\u0644\u062d\u062c\u0645",
        "\u062d\u062c\u0645",
        "\u062d\u062c\u0645 \u0627\u0644\u0639\u0628\u0648\u0629",
    ),
    *(
        "\u062d\u062c\u0645 \u0627\u0644\u0639\u0637\u0631",
        "\u0627\u0644\u0633\u0639\u0629",
        "\u0627\u0644\u0645\u0642\u0627\u0633",
    ),
)
_ML_NAMES = _names("ml", "size (ml)", "volume (ml)")
_COUNT_NAMES = _names(
    *("pieces", "number of pieces", "pcs", "quantity", "pack", "pack size", "set"),
    *(
        "\u0639\u062f\u062f \u0627\u0644\u0642\u0637\u0639",
        "\u0639\u062f\u062f",
        "\u0627\u0644\u0639\u062f\u062f",
        "\u0627\u0644\u0643\u0645\u064a\u0629",
    ),
)
_READ_NAMES = _STRENGTH_NAMES | _TYPE_NAMES | _SIZE_NAMES | _ML_NAMES | _COUNT_NAMES
_MORE_THAN_ONE = re.compile(r"(?:[2-9]|[1-9]\d|two|three|four|several)\b")

#: the reasons of one_size for more than one bottle
_SEVERAL = ("several", "added")


class Field(NamedTuple):
    """What an attribute list states for one axis."""

    word: str  # absent, none, loose, many, doubt or one
    value: Any = None  # of the word one
    shown: str = ""  # the names and the terms that say it


class Text(NamedTuple):
    """What a description names for one axis, anywhere in it."""

    word: str  # absent, long, none, bare (only the word parfum), many or one
    values: Set[Any] = set()
    own: Set[Any] = set()  # those that stand not only where the text repeats the title
    near: str = ""  # the words around the first, and around the first other one
    bare: bool = False  # the word parfum stands alone there


def _strengths(text: str) -> List[Tuple[int, str]]:
    return [(m.start(), m.lastgroup or "") for m in _STRENGTH.finditer(text)]


def title_strengths(texts: Sequence[Any]) -> Set[str]:
    """The strengths that a title and its option titles name; a bare Parfum counts where no other stands."""
    found: Set[str] = set()
    for text in map(_norm, texts):
        named = {strength for _, strength in _strengths(text)}
        found |= named or ({"Parfum"} if _BARE.search(text) else set())
    return found


def _term_strength(term: str, strict: bool) -> Optional[str]:
    """The strength that a term is. Else many for several, odd for the bare Arabic word, which often means just
    perfume, "" for any other word, None for one that says nothing (not ``strict``)."""
    named = {strength for _, strength in _strengths(term)}
    rest = [w for w in _WORD.findall(_STRENGTH.sub(" ", term)) if w not in _PLAIN_WORDS]
    if len(named) > 1:
        return "many"
    if named and not rest:
        return named.pop()
    if re.fullmatch("(?:pure )?parfum", term):
        return "Parfum"
    if re.fullmatch(_PARFUM, term):
        return "odd"
    return "" if named or strict else None


def _plain(value: Any) -> str:
    """A name or a term of the attribute list in normal form, "" for a text too long to be a plain value."""
    return _norm(value) if isinstance(value, str) and len(value) <= TERM_CAP else ""


def read_fields(attributes: Any) -> Dict[str, Field]:
    """What a WooCommerce attribute list states: a known name counts, and its term when it is nothing but the
    value. loose: no such value, but a strength or a size stands in some name's term."""
    if not isinstance(attributes, list) or not attributes:
        return dict.fromkeys(AXES, Field("absent"))
    if len(attributes) > LIST_CAP:
        return dict.fromkeys(AXES, Field("many"))
    found: Dict[str, Set[Any]] = {axis: set() for axis in AXES}
    shown: Dict[str, List[str]] = {axis: [] for axis in AXES}
    loose: Dict[str, str] = {}
    ounces: Set[Any] = set()
    goods = pack = False
    asked, spare = 0, LIST_CAP
    for attribute in attributes:
        if not isinstance(attribute, dict) or not isinstance(
            attribute.get("terms"), list
        ):
            continue
        name = _plain(attribute.get("name"))
        terms = [t.get("name") for t in attribute["terms"] if isinstance(t, dict)]
        if name in _READ_NAMES:
            asked += len(terms)
        else:  # only looked through for a loose value
            terms = terms[:spare]
            spare -= len(terms)
        if asked > LIST_CAP:
            return dict.fromkeys(AXES, Field("many"))
        for term in filter(None, map(_plain, terms)):
            words = "%s: %s" % (name, term)
            by_size = (
                name in _SIZE_NAMES
                or name in _ML_NAMES
                or (name in _COUNT_NAMES and _ML.search(term))
            )
            if _STRENGTH.search(term):
                loose.setdefault("strength", words)
            if _ML.search(term) or (by_size and term.isdecimal()):
                loose.setdefault("size", words)
            if name in _STRENGTH_NAMES or name in _TYPE_NAMES:
                other = (
                    _OTHER_GOODS.search(term) is not None
                    or rules.one_size(term)[1] in _SEVERAL
                )
                strength = _term_strength(term, name in _STRENGTH_NAMES)
                found["strength"].add(strength)
                shown["strength"] += [words] if strength or other else []
                goods = goods or other
            elif by_size:
                size, why = rules.one_size(
                    term + " ml" if name in _ML_NAMES and term.isdecimal() else term
                )
                pack = pack or why in (*_SEVERAL, "many")
                if any(w not in _PLAIN_WORDS for w in _WORD.findall(term)):
                    found["size"].add("")
                elif why == "one" and not _ML.search(term) and not term.isdecimal():
                    # an ounce alone is no size here, it only agrees with one or not
                    ounces.add(size)
                    loose.setdefault("size", words)
                else:
                    found["size"].add(size if why == "one" else why)
                    shown["size"] += [words] if why != "no_size" else []
            elif name in _COUNT_NAMES:
                pack = (
                    pack
                    or _MORE_THAN_ONE.match(term) is not None
                    or rules.one_size(term)[1] in _SEVERAL
                )
    if ounces - found["size"]:
        found["size"].add("")
    fields = {}
    for axis in AXES:
        word, value = _field(found[axis] - {None}, goods, pack and axis == "size")
        word = "loose" if word == "none" and axis in loose else word
        fields[axis] = Field(word, value, "; ".join(shown[axis]) or loose.get(axis, ""))
    return fields


#: what a term gives when it is no value
_NO_VALUES = frozenset({None, "", "no_size", "odd", "many", *_SEVERAL})


def _field(found: Set[Any], goods: bool, pack: bool) -> Tuple[str, Any]:
    """The word and the value for what the terms of one axis gave."""
    values = found - _NO_VALUES
    if pack or "many" in found or len(values) > 1:
        return "many", None
    if not values:
        return "doubt" if goods or "odd" in found else "none", None
    value = values.pop()
    if goods or len(found) > 1 or (isinstance(value, int) and not 5 <= value <= 1000):
        return "doubt", None
    return "one", value


def _cut(text: str, start: str, end: str) -> str:
    """``text`` without every part from ``start`` to the tag or sign ``end``, found by plain search; a part
    without an end takes the rest."""
    lower, kept, at = text.lower(), [], 0
    if len(lower) != len(
        text
    ):  # a letter whose lower case is longer would shift every place
        lower = text
    while True:
        begin = lower.find(start, at)
        if begin < 0:
            return "".join(kept) + text[at:]
        kept.append(text[at:begin] + " ")
        stop = lower.find(end, begin + len(start))
        close = (
            -1
            if stop < 0
            else stop + len(end) if end == "-->" else lower.find(">", stop) + 1
        )
        if close <= 0:
            return "".join(kept)
        at = close


_BREAK = re.compile(
    r"(?i)<(?:br|hr)\b[^<>]*>|</?(?:p|div|li|ul|ol|h[1-6]|tr|table|td|th|dt|dd|section|article)\b[^<>]*>"
)


def plain_text(raw: str) -> str:
    """The words of a piece of HTML as they stand there, each block on a line of its own."""
    for start, end in (("<script", "</script"), ("<style", "</style"), ("<!--", "-->")):
        raw = _cut(raw, start, end)
    return html.unescape(re.sub(r"<[^<>]*>", " ", _BREAK.sub("\n", raw)))


def _page_lines(raw: str) -> List[str]:
    text = _PARTED.sub(
        lambda found: " ".join(found.group(1).split()) + " ", plain_text(raw)
    )
    return [line for line in map(_norm, re.split(r"[\r\n]+", text)) if line]


def _sizes(line: str) -> List[Tuple[int, float]]:
    return [
        (m.start(), float(m.group(1).replace(",", "."))) for m in _ML.finditer(line)
    ]


def _bares(line: str) -> List[Tuple[int, str]]:
    listed = _SOLVENTS.search(line) and _LISTED.search(line)
    if listed or _INGREDIENTS.search(line):
        return []
    clear = _ONE_INGREDIENT.sub(lambda found: " " * len(found.group()), line)
    return [(m.start(), "Parfum") for m in _BARE.finditer(clear)]


_KINDS: Dict[str, Tuple[Any, Callable[[str], List[Tuple[int, Any]]]]] = {
    "strength": (_STRENGTH, _strengths),
    "bare": (_BARE, _bares),
    "size": (_ML, _sizes),
}


def _echoes(title: str) -> Dict[str, List[str]]:
    """The title and, for each kind of value, its beginnings that end with one: a text that repeats them says
    nothing of its own there."""
    line = _norm(title)
    whole = [line] if " " in line else []
    starts = {
        kind: [line[: m.end()] for m in pattern.finditer(line)]
        for kind, (pattern, _) in _KINDS.items()
    }
    return {
        kind: whole + [part for part in parts if part.count(" ") > 1]
        for kind, parts in starts.items()
    }


def _piece(before: str, line: str, at: int) -> str:
    """The words around a place of a line, after the end of the line before; two dots stand for what is cut off."""
    start, stop = max(0, at - 100), at + 60
    words = (
        (".." if start else "") + line[start:stop] + (".." if stop < len(line) else "")
    )
    return (
        "%s%s / %s" % (".." * (len(before) > 40), before[-40:], words)
        if before
        else words
    )


def read_text(raw: Any, title: str = "") -> Dict[str, Text]:
    """What a description names: every strength and every ml size that stands anywhere in it."""
    if isinstance(raw, str) and len(raw) > RAW_CAP:
        return dict.fromkeys(AXES, Text("long"))
    lines = _page_lines(raw) if isinstance(raw, str) else []
    if not lines:
        return dict.fromkeys(AXES, Text("absent"))
    echoes = _echoes(title)
    values: Dict[str, Set[Any]] = {kind: set() for kind in _KINDS}
    own: Dict[str, Set[Any]] = {kind: set() for kind in _KINDS}
    near: Dict[str, Dict[Any, str]] = {kind: {} for kind in _KINDS}
    labelled: Set[Tuple[str, Any]] = set()
    hint, before = "", ""
    hits = 0
    for line in lines:
        part = None if hint else _HINT.search(line)
        hint = _piece(before, line, part.start()) if part else hint
        for kind, (_, places) in _KINDS.items():
            found = places(line)
            if not found:
                continue
            hits += kind != "bare" and len(found)
            values[kind].update(value for _, value in found)
            # shown are two values: the first ones, but one with a label goes before one without; and of a value its
            # first place, or the first one with a label
            shown = near[kind]
            for at, value in found:
                if (kind, value) in labelled:
                    continue
                label = (
                    kind != "size"
                    and _LABEL.search(
                        (before[-40:] + " / " + line[max(0, at - 60) : at])[-60:]
                    )
                    is not None
                )
                weak = [old for old in shown if label and (kind, old) not in labelled]
                if (
                    value in shown
                    and not label
                    or value not in shown
                    and len(shown) > 1
                    and not weak
                ):
                    continue
                if value not in shown and len(shown) > 1:
                    del shown[weak[-1]]
                shown[value] = _piece(before, line, at)
                labelled.update([(kind, value)] if label else [])
            rest = line
            for echo in echoes[kind]:
                rest = rest.replace(echo, " ")
            own[kind].update(
                value for _, value in (found if rest == line else places(rest))
            )
        before = line
        if hits > HIT_CAP:
            return dict.fromkeys(AXES, Text("long"))
    texts = {}
    for axis in AXES:
        kind = (
            "bare"
            if axis == "strength" and not values[axis] and values["bare"]
            else axis
        )
        word = (
            kind
            if kind == "bare"
            else ("none", "one", "many")[min(len(values[kind]), 2)]
        )
        also = axis == "strength" and bool(values["bare"])
        # beside one full strength the bare word is shown too: it may be the true one
        pieces = [
            *near[kind].values(),
            *(near["bare"].values() if also and word == "one" else ()),
        ]
        words = " | ".join(dict.fromkeys(pieces)) or (
            hint if axis == "strength" else ""
        )
        texts[axis] = Text(word, values[kind], own[kind], words, also)
    return texts


def one_line(value: Any, cut: int) -> str:
    """A shop's words for a log line: on one line, and without the sign that ends the name of a field."""
    text = value if isinstance(value, str) else ""
    return (
        " ".join(
            "".join(
                ch if ch.isprintable() and ch != "=" else " " for ch in text
            ).split()
        )[:cut]
        or "-"
    )


#: a part of an address that only names a language
_LANGUAGE = re.compile(r"(?i)[a-z]{2}(?:[-_][a-z]{2})?|arabic|english")


def _slug(address: str) -> str:
    """The words of an address: of its last part that names more than a language."""
    path = re.split("[?#]", address, maxsplit=1)[0]
    path = path.partition("://")[2].partition("/")[2] if "://" in path else path
    parts = [part for part in path.split("/") if part and not _LANGUAGE.fullmatch(part)]
    return _norm(re.sub("[-_]+", " ", unquote(parts[-1]))) if parts else ""


def _say(word: str, values: Set[Any]) -> str:
    said = "/".join(
        value if isinstance(value, str) else "%g" % value for value in sorted(values)
    )
    return "%s:%s" % (word, said) if said else word


class Parts(NamedTuple):
    """What the unit reads of a product, beside its title."""

    options: List[str]  # the option titles
    single: bool  # one option only
    stock: bool  # the shop has it in stock
    attributes: Any
    raw: Any  # the description


def _shopify_parts(product: Dict[str, Any]) -> Parts:
    variants = [v for v in product.get("variants") or [] if isinstance(v, dict)]
    titles = [v["title"] for v in variants if isinstance(v.get("title"), str)]
    options = [title[:TITLE_CAP] for title in titles[:OPTIONS_CAP]]
    stock = any(v.get("available") is True for v in variants)
    return Parts(options, len(variants) == 1, stock, None, product.get("body_html"))


def _woo_parts(product: Dict[str, Any]) -> Parts:
    texts = [product.get("description"), product.get("short_description")]
    raw = "<br>".join(text for text in texts if isinstance(text, str))
    options = product.get("variations")
    single = not isinstance(options, list) or len(options) < 2
    return Parts(
        [], single, product.get("is_in_stock") is True, product.get("attributes"), raw
    )


def _silent(
    field: Field, text: Text, stock: bool, address: bool
) -> Tuple[List[str], str]:
    """The counts of a product whose title is silent, and the group of its sample ("" for none). ``address``: its
    address names a value."""
    counts = ["field_" + field.word, "text_" + text.word]
    counts += ["text_one_bare"] if text.word == "one" and text.bare else []
    counts += ["text_hint"] if text.word == "none" and text.near else []
    clash = field.word == text.word == "one" and text.values != {field.value}
    mute = field.word in ("absent", "none", "loose")
    if field.word == text.word == "one":
        counts.append("both_other" if clash else "both_same")
    fill = (
        "fill_field"
        if field.word == "one" and not clash
        else "fill_text" if mute and text.word == "one" else ""
    )
    counts += [fill] if fill else []
    if stock:
        unclear = "stock_" + text.word if mute and text.word in ("bare", "many") else ""
        counts += [
            "stock_silent",
            *(word for word in (fill and "stock_" + fill, unclear) if word),
        ]
        counts += ["stock_one_bare"] if fill == "fill_text" and text.bare else []
        counts += (
            ["stock_address"] if address and (unclear or fill == "fill_text") else []
        )
    if "one" in (field.word, text.word):
        return counts, "clash" if clash else "field" if field.word == "one" else "text"
    if field.word in ("loose", "many", "doubt") or text.word in ("bare", "many"):
        return counts, "unclear"
    return counts, "unread" if text.word == "none" and text.near else ""


def _held(value: str, field: Field, text: Text, stock: bool) -> Tuple[List[str], str]:
    """The counts of a product whose id holds ``value``, and the group of its sample, when a source names another."""
    named = (
        {field.value}
        if field.word == "one"
        else text.values if text.word in ("one", "bare") else {value}
    )
    if named == {value}:
        return [], ""
    return ["held_other", *(["stock_held_other"] if stock else [])], "held_other"


def _known(value: Any, field: Field, text: Text) -> Tuple[List[str], str]:
    """The counts of a product whose title names ``value``, and the group of its sample ("" for none)."""
    counts = []
    if field.word == "one":
        counts.append("same_field" if field.value == value else "other_field")
    if text.word in ("one", "bare"):
        name = "bare" if text.word == "bare" else "text"
        same = "same_" + name if value in text.own else "same_title"
        counts.append(same if text.values == {value} else "other_" + name)
    counts += ["many_text"] if text.word == "many" else []
    return counts, next(
        (group for group in ("other_field", "other_text") if group in counts), ""
    )


def _most(axis: str, group: str) -> int:
    """The most sample lines of one group for one host and axis."""
    return ALL_SAMPLES.get((axis, group), SAMPLES[group])


class HostTexts:
    """The counts of one host's kept products and, with ``samples`` on, its samples."""

    def __init__(self, samples: bool) -> None:
        self.samples = samples
        self.counts: Dict[str, "Counter[str]"] = {axis: Counter() for axis in AXES}
        self.found: Dict[Tuple[str, str], List[Tuple[str, str]]] = {}
        self.seen: Set[str] = set()

    def shopify(
        self, product: Dict[str, Any], title: str, held: Optional[str] = None
    ) -> None:
        self._take(product.get("handle"), title, held, product, _shopify_parts)

    def woo(
        self, product: Dict[str, Any], title: str, held: Optional[str] = None
    ) -> None:
        self._take(product.get("permalink"), title, held, product, _woo_parts)

    def _take(
        self,
        address: Any,
        title: str,
        held: Optional[str],
        product: Dict[str, Any],
        parts: Callable[[Any], Parts],
    ) -> None:
        """One product, once for its address; a fault counts as error and never reaches the walk. ``held`` is the
        strength in the id under which the reader files it."""
        address = address[-ADDRESS_CAP:] if isinstance(address, str) else ""
        again = bool(address) and address in self.seen
        self.seen.add(address)
        for axis in AXES:
            self.counts[axis]["again" if again else "kept"] += 1
        if again:
            return
        samples: List[Tuple[Tuple[str, str], Tuple[str, str]]] = []
        try:
            title = title[:TITLE_CAP]
            tally, found = self._read(title, parts(product), address, held)
            for axis, group, words in found if self.samples else ():
                digest = hashlib.sha256(
                    (address or title).encode("utf-8", "replace")
                ).hexdigest()
                shown = "title=%s at=%s %s" % (
                    one_line(title, 120),
                    one_line(address[-80:], 80),
                    words,
                )
                samples.append(((axis, group), (digest, shown)))
        except Exception:  # noqa: BLE001 - a count never ends a walk
            tally, samples = {axis: ["error"] for axis in AXES}, []
        for axis in AXES:
            self.counts[axis].update(tally[axis])
        for key, sample in samples:
            kept, most = self.found.setdefault(key, []), _most(*key)
            kept.append(sample)
            # only the lowest are written, so the others need not stay
            if len(kept) > 4 * most:
                kept.sort()
                del kept[most:]

    def _read(
        self, title: str, parts: Parts, address: str = "", held: Optional[str] = None
    ) -> Tuple[Dict[str, List[str]], List[Tuple[str, str, str]]]:
        named = title_strengths([title, *parts.options])
        # the slash with which Shopify joins an option's parts is no choice of sizes
        whole = " ".join(
            [title, *(option.replace(" / ", " | ") for option in parts.options)]
        )
        size, why = rules.one_size(whole)
        slug = _slug(address)
        goods = (
            "other_kind"
            if _OTHER_GOODS.search(_norm(title)) or _OTHER_GOODS.search(slug)
            else "silent"
        )
        kind = (
            "set"
            if any(rules.one_size(words)[1] in _SEVERAL for words in (title, slug))
            else goods
        )
        by_size = {
            "one": "known",
            "several": "set",
            "added": "set",
            "no_size": kind,
            "odd": "title_odd",
        }
        states = {
            "strength": "known" if len(named) == 1 else "title_many" if named else kind,
            "size": (
                by_size.get(why, "title_many") if parts.single else "several_options"
            ),
        }
        if held is not None and states["strength"] == "silent":
            states["strength"] = "held"
        known = {"strength": next(iter(named), None), "size": size}
        by_title = {
            "strength": bool(title_strengths([title])),
            "size": rules.one_size(title)[1] == "one",
        }
        by_address = {
            "strength": bool(title_strengths([slug])),
            "size": _ML.search(slug) is not None,
        }
        # a title that gives its size in ounces only cannot be held against millilitres
        judged = {"strength": True, "size": _ML.search(_norm(whole)) is not None}
        fields, texts = read_fields(parts.attributes), read_text(parts.raw, title)
        tally: Dict[str, List[str]] = {}
        found: List[Tuple[str, str, str]] = []
        for axis in AXES:
            state, field, text = states[axis], fields[axis], texts[axis]
            counts, group = [], ""
            if state == "silent":
                counts, group = _silent(field, text, parts.stock, by_address[axis])
            elif state == "held":
                counts, group = _held(held or "", field, text, parts.stock)
            elif state == "known" and judged[axis]:
                counts, group = _known(known[axis], field, text)
            by_option = state == "known" and not by_title[axis]
            tally[axis] = [state, *counts, *(["by_option"] if by_option else [])]
            if group:
                says = _say(field.word, set() if field.value is None else {field.value})
                title_says = _say(
                    state,
                    {"held": {held or ""}, "known": {known[axis]}}.get(state, set()),
                )
                text_says = _say(text.word, text.values) + "+parfum" * (
                    text.word == "one" and text.bare
                )
                facts = (
                    parts.stock,
                    title_says,
                    says,
                    one_line(field.shown, 160),
                    one_line(text_says, 80),
                )
                words = (
                    "stock=%d title_says=%s list_says=%s list=%s text_says=%s" % facts
                )
                found.append(
                    (axis, group, "%s near=%s" % (words, one_line(text.near, 430)))
                )
        return tally, found

    def lines(self, head: str) -> List[str]:
        """The log line of each axis."""
        fields = ("kept", "again") + COUNTS
        said = {
            axis: " ".join("%s=%d" % (key, self.counts[axis][key]) for key in fields)
            for axis in AXES
        }
        return ["text %s axis=%s %s" % (head, axis, said[axis]) for axis in AXES]

    def sample_lines(self, host: str) -> List[str]:
        """The samples of each axis and group, chosen by the hash of their address."""
        return [
            "text_sample host=%s axis=%s group=%s %s" % (host, axis, group, shown)
            for (axis, group), found in sorted(self.found.items())
            for _, shown in sorted(found)[: _most(axis, group)]
        ]


class RunTexts:
    """The hosts of a run added up, over all and for each country."""

    def __init__(self) -> None:
        self.sums: Dict[str, HostTexts] = {"all": HostTexts(False)}
        self.ends: Dict[str, "Counter[bool]"] = {
            "all": Counter()
        }  # hosts whose walk ended ok, and the others
        self.written = self.left_out = 0  # sample lines

    def take(
        self, texts: HostTexts, host: str, country: Any, end: str, pages: int
    ) -> List[str]:
        """The log lines of one host. ``end`` is the reason of its walk: the products of a host that did not end ok are
        counted too, though the walk stores none of them, or only those before the cut (its keep_cut line tells).
        """
        place = one_line(country, 8)
        lines = texts.lines(
            "host=%s country=%s end=%s pages=%d" % (host, place, end, pages)
        )
        samples = texts.sample_lines(host)
        for name in ("all", place):
            self.ends.setdefault(name, Counter())[end == "ok"] += 1
            total = self.sums.setdefault(name, HostTexts(False))
            for axis in AXES:
                total.counts[axis].update(texts.counts[axis])
        written = samples[: max(0, RUN_SAMPLES - self.written)]
        self.written += len(written)
        self.left_out += len(samples) - len(written)
        return lines + written

    def end(self) -> List[str]:
        """The last lines of the run."""
        lines = []
        for name, total in self.sums.items():
            ends = self.ends[name]
            lines += total.lines(
                "host=all country=%s shops=%d ended_ok=%d"
                % (name, sum(ends.values()), ends[True])
            )
        return [
            *lines,
            "text_samples written=%d left_out=%d" % (self.written, self.left_out),
        ]
