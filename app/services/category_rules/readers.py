"""The readers: what one shop title says of form, shade, size, SPF, strength and pack.

The readers run in one fixed order, and each takes out what it read, so a later one
never reads it again. What was taken leaves a mark in the text: two words that stood
apart never become neighbours. What cannot be read safely is a hold word, never a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from .lists import (
    ARABIC,
    BRAND_HOLD,
    KIND_HOLDS,
    LISTING_HOLDS,
    Form,
    Rules,
    fold,
    listed,
    longest_phrase,
    plain,
    spaced,
    word_source,
    words_of,
)

HOLD_ORDER = KIND_HOLDS + LISTING_HOLDS + (BRAND_HOLD,)

# The marks. The fold takes every control character out of a text, one written as a
# character reference too, and the marks are set behind it: none can come from a shop.
GAP = "\x01"  # something was read here
SEP = "\x02"  # a separator
OPTION = "\x03"  # the option text starts here
SIZE = "\x04"  # a measure stood here
FORM = "\x05"  # a form phrase stood here
CODE = "\x06"  # the word right behind is a shade code
HIDDEN = "\x07"  # a character the form reader must not see

ML_PER_FLOZ = 29.5735
G_PER_OZ = 28.3495
#: how far two units of one amount may lie apart
SAME_AMOUNT = 0.03
#: no title prints one amount in more ways than this
MOST_AMOUNTS = 8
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
_SINGLE = re.compile(r"(?<!\w)pack[ -]of[ -]1(?!\d)")
_MULTI = re.compile(
    r"(?<![\w.,])\d{1,2} ?[x\u00d7](?= ?\d|\W|$)"
    r"|(?<!\w)[x\u00d7] ?\d{1,2}(?![\w.,])"
    r"|(?<![\w+.])\d ?\+ ?\d(?![\w.])"
    r"|(?<!\w)pack[ -]of[ -]\d+"
    r"|(?<![\w.])\d{1,2}[ -]?packs?(?!\w)"
)
_LONE_X = re.compile(r"(?<!\w)[x\u00d7](?!\w)")
_UVA = re.compile(r"(?<!\w)pa ?(\+{1,4})(?!\+)")
_SPF_FIELD = re.compile(r"(\d{1,3})(?!\d)(\+| plus(?!\w))?")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_PERCENT_COMMA = re.compile(r"(?<=\d),(?=\d{1,2} ?%)")
_PERCENT_WORD = re.compile(r"[\d.]+pct")
#: a comma that is left is no sure point: before three digits, or with none before it
_UNSURE_PERCENT = r"(?:\d+|(?<!\S)),\d+ ?%"
_PERCENT_PARTS = re.compile(
    _UNSURE_PERCENT + r"|(?:\d+(?:\.\d+)?|(?<!\w)\.\d+) ?%|[^\W_]+|[\x01-\x05]"
)

_GLUED = r"\d{1,3}[a-z]\d{0,2}|[a-z]\d{1,3}"
_CODE = re.compile(r"(?<![\w\x06])(?<!\d[.,])(?:" + _GLUED + r")(?![\w%])(?!\.\d)")
_CLOSING_CODE = re.compile(r"\d{1,4}|" + _GLUED)
#: "3 in 1" names no shade
_BEFORE = r"(?<!\w)(?<!\d[.,])(?<!\d[ -]in[ -])(?:(?:no\.?|shade|#) ?)?"
_SHADE_CODE = re.compile(
    _BEFORE + r"(\d{1,4}(?:\.\d)?|" + _GLUED + r")(?![\w%])(?!\.\d)"
)
#: the end of the title, or right before the measure
_PLACE = r"(?=[^\w\x01-\x07]*(?:\x04|$))"
_NAME = r"[^\W\d_]+(?:[ -][^\W\d_]+)*(?!\w)"
_BARE = re.compile(_BEFORE + r"(\d{1,4}(?:\.\d)?)(?![\w%])" + _PLACE)
_NAMED = re.compile(_BEFORE + r"(\d{2,4}(?:\.\d)?) +(" + _NAME + ")" + _PLACE)
_CLAIMED = re.compile(r"\x06(\w+)(?: +(" + _NAME + "))?")
_SHADE_START = re.compile(r"\x02|(?<!\w)(?:shade|(?<!\d[ -])in)(?![\w-])")
_MARKS = re.compile("[\x01-\x07]")
#: words of these lists alone are no shade
_NO_SHADE_LISTS = (
    "formula_words",
    "non_form_phrases",
    "edition_words",
    "lines",
    "no_shade_words",
)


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


class _Work:
    """The text of one listing while it is read, and what was found in it so far."""

    def __init__(self, rules: Rules, text: str, brand: str = "") -> None:
        self.rules = rules
        self.text = text
        self.brand = spaced(brand)
        self.houses = [rules.patterns["spellings"]]
        if words_of(brand) and self.brand not in rules.lists["spellings"]:
            self.houses.append(re.compile(word_source([self.brand])))
        self.holds: Set[str] = set()
        self.facts: List[Tuple[str, str]] = []
        self.counts: List[str] = []
        #: a shade number and what stands beside it, when the two are not told apart
        self.unclear: List[str] = []

    def houses_in(self, text: str) -> List[Tuple[int, int]]:
        """Where a house stands in the text, one of the names handed in or the one of
        the field; of two at one place the longer."""
        found = [match.span() for one in self.houses for match in one.finditer(text)]
        out: List[Tuple[int, int]] = []
        for start, end in sorted(found, key=lambda span: (span[0], -span[1])):
            if not out or start >= out[-1][1]:
                out.append((start, end))
        return out

    def find(self, name: str) -> Any:
        return self.rules.patterns[name].search(self.text)

    def take(self, pattern: Any, mark: str = GAP) -> List[str]:
        """Every text the pattern finds; each leaves the mark in its place."""
        found = [match.group(0) for match in pattern.finditer(self.text)]
        if found:
            self.text = pattern.sub(" " + mark + " ", self.text)
        return found

    def take_list(self, name: str, mark: str = GAP) -> List[str]:
        return self.take(self.rules.patterns[name], mark)

    def note(self, name: str, *values: str) -> None:
        self.facts.extend((name, value.replace("-", " ")) for value in values)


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
    """Whether a pan word stands in the title, and the pack."""
    _read_free_from(work)
    for kind in KIND_HOLDS:
        if work.take_list(kind + "_words"):
            work.holds.add(kind)
    _read_gifts(work)
    work.take(_SINGLE)
    if work.take(_MULTI) + work.take_list("multi_pack_words"):
        work.holds.add("multi_pack")
    pan = bool(work.find("pan_words"))
    if pan:
        rest = work.rules.patterns["spf"].sub(" ", _UVA.sub(" ", work.text))
        several = "+" in rest or _LONE_X.search(rest)
        if several or len(_measures(work.rules, work.text)) > 1:
            work.holds.add("multi_pack")
        if work.rules.category == "skincare":
            work.holds.add("multi_pack")
            work.take_list("pan_words")
    pack = "refill" if work.take_list("refill_words") else "retail"
    if work.take_list("mini_words"):
        work.note("mini", "yes")
    return pan, pack


def _read_free_from(work: _Work) -> None:
    """A claim such as "fragrance free" is no gift and no word of the name."""
    table = work.rules.lists["free_from_phrases"]
    for match in work.rules.patterns["free_from"].finditer(work.text):
        work.note("free_from", match.group(1) or match.group(2))
    work.take_list("free_from")
    for found in work.take_list("free_from_phrases"):
        work.note("free_from", table[listed(found, table)])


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
        work.facts.append(("gift_text", text[start:done].strip()))
        spans.append((start, done, GAP))
    work.text = _cut(text, spans)


# ---------------------------------------------------------------------------
# the form
# ---------------------------------------------------------------------------


def _read_form(work: _Work, pan: bool) -> Tuple[str, str]:
    """The form code, empty when none, and the phrase of a plain form."""
    patterns = work.rules.patterns
    hidden = patterns["non_form_phrases"]
    work.note("non_form_phrase", *hidden.findall(work.text))
    view = hidden.sub(lambda match: HIDDEN * len(match.group(0)), work.text)
    suns = [(m.start(), m.end()) for m in patterns["sun_words"].finditer(view)]
    phrase = ""
    # a category without sun words has no sunscreen form
    sun_line = work.rules.lists["sun_words"] and work.find("sun_lines")
    if suns or (sun_line and work.find("spf_seen")):
        form = _sun_form(work, view, suns)
    elif pan and work.rules.category == "makeup":
        form = _pan_form(work, view)
    else:
        form, phrase = _phrase_form(work, view)
    if not form:
        work.holds.add("form_unknown")
    work.note("formula_word", *patterns["formula_words"].findall(work.text))
    return form, phrase


def _sun_form(work: _Work, view: str, suns: List[Tuple[int, int]]) -> str:
    """A sunscreen by its texture: the end of the sun phrase, else the longest texture
    word elsewhere. A tinted one is its own form and keeps the texture in its name."""
    patterns = work.rules.patterns
    textures = work.rules.lists["sun_textures"]
    texture = ""
    for start, end in suns:
        words = view[start:end].replace("-", " ")
        tails = [key for key in textures if words.endswith(" " + key)]
        texture = max(tails, key=len, default=texture)
    spans = [(start, end, FORM) for start, end in suns]
    if not texture:
        rest = patterns["sun_words"].sub(lambda m: HIDDEN * len(m.group(0)), view)
        places = [m.span() for m in patterns["sun_textures"].finditer(rest)]
        if places:
            start, end = max(places, key=lambda place: (place[1] - place[0], place))
            texture = listed(view[start:end], textures)
            spans.append((start, end, FORM))
    tints = [(m.start(), m.end(), FORM) for m in patterns["tint_words"].finditer(view)]
    if not tints:
        work.text = _cut(work.text, spans)
        return "sunscreen_" + textures[texture] if texture else "sunscreen"
    if texture:
        work.note("texture_word", texture)
        start, end, _ = spans[-1]
        spans[-1] = (start, end, FORM + " " + texture)
    work.text = _cut(work.text, spans + tints)
    return "sunscreen_tinted"


def _pan_form(work: _Work, view: str) -> str:
    """Several pans of one form; two different forms beside a pan word are a pack."""
    phrases = work.rules.lists["phrases"]
    found = work.rules.patterns["phrase_next"].findall(view)
    if len({phrases[listed(words, phrases)][0] for words in found}) > 1:
        work.holds.add("multi_pack")
    work.take_list("pan_words_dropped", FORM)
    return "multi_pan"


def _phrase_form(work: _Work, view: str) -> Tuple[str, str]:
    """The form of the longest phrase; only the words the form itself says leave."""
    found = longest_phrase(work.rules, view)
    if found is None:
        return "", ""
    start, end, phrase = found
    form, keep = work.rules.lists["phrases"][phrase]
    work.text = _cut(work.text, [(start, end, " ".join([*keep, FORM]))])
    return form, phrase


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


def _read_codes(work: _Work, form: Form, field: Any, given: str) -> None:
    """Marks the shade codes that look like a word with digits, so that none of them is
    read as a measure. A glued "5g" is a weight, a code, or held when it may be both."""
    rules = work.rules
    work.note("wear_claim", *work.take_list("wear"))
    low, high = form.size_range.get("g", (1, 0))
    measures = {(amount, unit) for _, amount, unit in _measures(rules, work.text)}
    if field:
        measures.add(field)
    option = work.text.partition(OPTION)[2]
    option = _MARKS.sub(" ", rules.patterns["measure"].sub(" ", option))
    has_shade = bool(given or words_of(option))
    grams: Dict[str, str] = {}
    spans = []
    for match in _CODE.finditer(work.text):
        token, new = match.group(0), CODE + match.group(0)
        if token in rules.lists["not_shade_codes"]:
            continue
        if token[-1] == "g" and token[:-1].isdigit() and low <= int(token[:-1]) <= high:
            if token not in grams:
                grams[token] = _glued_grams(token, measures, has_shade)
            if grams[token] == "size":
                continue
            if grams[token] == "unclear":
                work.holds.add("shade_or_size_unclear")
                new = GAP
        spans.append((match.start(), match.end(), new))
    work.text = _cut(work.text, spans)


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


def _read_size(
    work: _Work, form: Optional[Form], field: Any, glued: bool
) -> Tuple[str, str]:
    """The one amount as its number and its unit, both empty when it is not read.
    ``glued``: a measure of two numbers glued by a comma stood in the title."""
    nothing = ("", "")
    found = [(amount, unit) for _, amount, unit in _measures(work.rules, work.text)]
    work.take_list("measure", SIZE)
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
        work.holds.add("multi_size")
        return nothing
    if not amounts:
        if form and ("mini", "yes") in work.facts:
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
    """The SPF with its plus sign. Two different texts are two products or a mistake:
    nothing is read. The UVA marks are facts beside it."""
    texts = []
    for match in work.rules.patterns["spf"].finditer(work.text):
        texts.append("spf" + match.group(2) + ("+" if match.group(3) else ""))
        if match.group(1) or match.group(4):
            work.note("edition_mark", "uv")
    work.take_list("spf")
    given = _SPF_FIELD.search(field_text)
    if given:
        text = "spf" + given.group(1) + ("+" if given.group(2) else "")
        if text + "+" not in texts:
            texts.append(text)
    work.note("uva_mark", *("pa" + signs for signs in _UVA.findall(work.text)))
    work.take(_UVA)
    work.note("uva_mark", *work.take_list("uva_phrases"))
    texts = list(dict.fromkeys(texts))
    spf = texts[0] if len(texts) == 1 else "unread"
    if len(texts) > 1:
        work.counts.append("spf_two_values")
    elif texts:
        work.note("spf_printed", spf)
    if form is None:
        return spf
    if form.spf == "N":
        if texts:
            work.holds.add("spf_unexpected")
        return "none"
    if spf == "unread" and (texts or form.spf == "R"):
        work.holds.add("spf_not_read")
    if spf != "unread" and form.type == "moisturiser":
        work.counts.append("spf_on_moisturiser")
    return spf


def _find_actives(rules: Rules, words: List[str]) -> List[Tuple[int, int, str]]:
    """The first and the last word of each active; one word of four letters or more is
    also found as the first letters of a longer word."""
    out = []
    for active in rules.lists["actives"]:
        parts = active.split()
        for place, word in enumerate(words):
            if len(parts) > 1:
                if word == parts[0] and words[place : place + len(parts)] == parts:
                    out.append((place, place + len(parts) - 1, active))
            elif word == active or (len(active) >= 4 and word.startswith(active)):
                out.append((place, place, active))
    return out


def _read_strength(work: _Work) -> str:
    """Pairs each percent with the nearest active. Only the percent leaves the name; one
    that pairs with nothing stays in it, as "5pct", unless it is a discount. "0,025%" is
    paired with nothing, and its digits stay apart."""
    lists = work.rules.lists
    text = _PERCENT_COMMA.sub(".", work.text)
    parts = list(_PERCENT_PARTS.finditer(text))
    words = [part.group(0) for part in parts]
    percents = [n for n, word in enumerate(words) if word[-1] == "%"]
    if not percents:
        return "unread"
    starts: Dict[int, List[str]] = {}
    ends: Dict[int, List[str]] = {}
    for first, last, active in _find_actives(work.rules, words):
        starts.setdefault(first, []).append(active)
        ends.setdefault(last, []).append(active)
    pairs, dropped = [], set()
    for n in percents:
        beside = [k for k in (n - 1, n + 1) if 0 <= k < len(words)]
        discounts = [k for k in beside if words[k] in lists["discount_words"]]
        stray = any(words[k] in lists["stray_percent_words"] for k in beside)
        if discounts:
            dropped.update([n, *discounts])
            continue
        if stray or "," in words[n]:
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
    for _, n, _, active, percent in sorted(pairs):
        if n not in paired and active not in strengths:
            paired.add(n)
            strengths[active] = percent
    spans = [(parts[n].start(), parts[n].end(), GAP) for n in paired | dropped]
    for n in percents:
        if n not in paired:
            work.counts.append("stray_percent")
            if n not in dropped:
                digits = words[n][:-1].strip().replace(",", " 0 ")
                shown = digits if " " in digits else _number(float(digits))
                spans.append((parts[n].start(), parts[n].end(), shown + "pct"))
    work.text = _cut(text, spans)
    stated = [
        "%s_%spct" % (active.replace(" ", "_"), _number(strengths[active]))
        for active in sorted(strengths)
    ]
    work.note("strength_stated", *stated)
    return "+".join(stated) or "unread"


# ---------------------------------------------------------------------------
# the shade
# ---------------------------------------------------------------------------


def _shade_parts(rules: Rules, text: str) -> Tuple[List[str], List[str]]:
    """The codes of a shade text, and the words left beside them."""
    codes: List[str] = []

    def claim(match: Any) -> str:
        if match.group(1) in rules.lists["not_shade_codes"]:
            return match.group(0)
        codes.append(match.group(1))
        return " "

    names = words_of(_SHADE_CODE.sub(claim, _MARKS.sub(" ", text)))
    return list(dict.fromkeys(codes)), names


def _no_shade_from(work: _Work, text: str) -> Optional[int]:
    """Where the first word starts that names no shade: a formula word, a claim, an
    edition, a line, a place, a word of sale or a house. None when there is none."""
    kinds = [work.rules.patterns[name] for name in _NO_SHADE_LISTS]
    starts = [match.start() for kind in kinds for match in kind.finditer(text)]
    starts += [start for start, _ in work.houses_in(text)]
    return min(starts, default=None)


def _title_codes(work: _Work, title: str) -> Tuple[List[Any], List[Any]]:
    """The marked codes and the bare numbers of the title: code, name words, span."""
    codes, numbers = [], []
    for match in _CLAIMED.finditer(title):
        name = match.group(2) or ""
        name = name[: _no_shade_from(work, name)].strip(" -")
        end = match.start(2) + len(name) if name else match.end(1)
        codes.append((match.group(1), words_of(name), (match.start(), end, GAP)))
    for pattern in (_BARE, _NAMED):
        for match in pattern.finditer(title):
            name = match.group(2) if pattern is _NAMED else ""
            if match.group(1) in work.rules.lists["edition_words"]:
                continue
            if _no_shade_from(work, name) is None:
                span = (match.start(), match.end(), GAP)
                numbers.append((match.group(1), words_of(name), span))
    return codes, numbers


def _closing_name(work: _Work, title: str, shades: Any) -> Tuple[str, List[str]]:
    """The title without its shade name, and the words of the name: behind the last
    separator, "in" or "shade", else closing words equal to a known shade."""
    rules = work.rules
    starts = list(_SHADE_START.finditer(title))
    behind = title[starts[-1].end() :] if starts else FORM
    pieces = [piece for piece in _MARKS.split(behind) if words_of(piece)]
    if FORM not in behind and len(pieces) == 1:
        piece, houses = pieces[0], work.houses_in(pieces[0])
        name = left = _cut(piece, [(start, end, "") for start, end in houses])
        for kind in _NO_SHADE_LISTS:
            left = rules.patterns[kind].sub(" ", left)
        if set(words_of(left)) - set(rules.lists["padding"]):
            kept = " ".join(piece[start:end] for start, end in houses)
            return title[: starts[-1].start()] + GAP + " " + kept, words_of(name)
    if not isinstance(shades, (tuple, list, set, frozenset)):
        shades = ()
    known = {spaced(plain(rules, shade)) for shade in shades} - {""}
    found = re.search(word_source(known) + _PLACE, title) if known else None
    if found is None:
        return title, []
    rest = title[: found.start()] + GAP + title[found.end() :]
    return rest, words_of(found.group(0))


def _has_letters(rules: Rules, words: Iterable[str]) -> bool:
    """True when a word is one or two letters, as in "12 W": they may be a part of the
    code. Small words of a name, such as "of", are none."""
    small = rules.lists["padding"] + rules.lists["two_letter_padding"]
    return any(len(w) <= 2 and w.isalpha() and w not in small for w in words)


def _read_shade(work: _Work, form: Optional[Form], given: str, shades: Any) -> str:
    """The field, else the option text, else the title; a code before a name."""
    if form is None:
        return "unread"
    if form.shade == "N":
        if given:
            work.holds.add("shade_unexpected")
        return "none"
    title, _, option = work.text.partition(OPTION)
    codes, name = _shade_parts(work.rules, given)
    more_codes, more_name = _shade_parts(work.rules, option)
    codes = list(dict.fromkeys(codes + more_codes))
    said = set(name)
    left = [word for word in more_name if word not in said] if name else []
    name = name or more_name
    claimed, numbers = _title_codes(work, title)
    title = _cut(title, [span for _, _, span in claimed + numbers])
    every = list(dict.fromkeys(codes + [code for code, _, _ in claimed]))
    every = every or [number for number, _, _ in numbers][:1]
    if len(every) > 1 or any(number not in every for number, _, _ in numbers):
        work.holds.add("shade_or_size_unclear")
    if name and every and not codes:
        # the shop chose one shade by name and the title prints a number: which is it?
        work.holds.add("shade_or_size_unclear")
        every = []
    if every and not name:
        name = next((words for _, words, _ in claimed + numbers if words), [])
    if not every and not name:
        title, name = _closing_name(work, title, shades)
        found, rest = _shade_parts(work.rules, " ".join(name))
        if len(found) == 1:
            every, name = found, rest
    work.text = " ".join([title, OPTION, *left])
    if every:
        beside = [word for _, words, _ in claimed + numbers for word in words]
        if _has_letters(work.rules, [*name, *beside]):
            # "12 W" and "12 C" are two shades: the letters are never passed over
            work.holds.add("shade_or_size_unclear")
            work.unclear = [every[0], *name, *beside]
            return "unread"
        if name:
            work.note("shade_name", " ".join(name))
        return "c:" + every[0]
    if name:
        return "n:" + "-".join(name)
    if form.shade == "R":
        work.holds.add("shade_not_read")
    return "unread"


# ---------------------------------------------------------------------------
# the house and the words of the name
# ---------------------------------------------------------------------------


def _read_brand(work: _Work) -> str:
    """The house of the field, else the longest spelling in the text, else the house of
    a line. A spelling leaves the name; the words of a line stay in it."""
    lists, patterns = work.rules.lists, work.rules.patterns
    spellings, lines = lists["spellings"], lists["lines"]
    found = []
    for match in patterns["spellings"].finditer(work.text):
        word = listed(match.group(0), spellings)
        found.append((-len(word), match.start(), match.end(), spellings[word]))
    spans = []
    if words_of(work.brand):
        axis = spellings.get(work.brand)
        axis = axis or "+".join(sorted(set(words_of(work.brand))))
        for match in re.finditer(word_source([work.brand]), work.text):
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
    work.text = _cut(work.text, spans)
    return axis


def _read_words(work: _Work, drop_arabic: bool) -> List[str]:
    """The words of the name, in the order of the text."""
    lists, short = work.rules.lists, work.rules.lists["two_letter_words"]
    work.note("edition_word", *work.rules.patterns["edition_words"].findall(work.text))
    out = []
    for word in words_of(work.text):
        if word in lists["padding"]:
            continue
        if drop_arabic and ARABIC.search(word):
            work.counts.append("arabic_word_dropped")
            continue
        if len(word) == 2 and word.isalpha():
            if word in lists["two_letter_padding"]:
                continue
            if short is not None and word not in short:
                work.counts.append("short_word_dropped")
                continue
        out.append(word)
    return out


# ---------------------------------------------------------------------------
# a listing, and a shopper's words
# ---------------------------------------------------------------------------


def _field(rules: Rules, value: Any) -> str:
    text = plain(rules, value)
    return "" if text in _NO_TEXT else text


def _read(
    work: _Work, given: Mapping[str, Any], loose: bool = False
) -> Tuple[Reading, List[str], str]:
    """The reading, the words of the name in their order, and the form phrase. With
    ``loose`` the sizes, SPF and strengths are read without the form table."""
    rules = work.rules
    latin = bool(_LATIN.search(work.text))
    if not latin and ARABIC.search(work.text):
        work.holds.add("arabic_unmapped")
    pan, pack = _read_kinds(work)
    code, phrase = _read_form(work, pan)
    form = rules.forms.get(code)
    checked = None if loose else form
    field = _field_amount(rules, given.get("size_value"), given.get("size_unit"))
    glued = bool(work.take_list("glued_measure", SIZE))
    shade_text = given.get("shade_text", "")
    if form and form.shade != "N":
        _read_codes(work, form, field if field and field[1] else None, shade_text)
    size_value, size_unit = _read_size(work, checked, field, glued)
    spf = _read_spf(work, checked, given.get("spf_text", ""))
    strength = _read_strength(work)
    shade = _read_shade(work, form, shade_text, given.get("shades"))
    brand = _read_brand(work)
    words = _read_words(work, latin or loose)
    # a bare number or percent beside dropped Arabic words does not name the product
    named = [w for w in words if _LATIN.search(w) and not _PERCENT_WORD.fullmatch(w)]
    if latin and not named and "arabic_word_dropped" in work.counts:
        work.holds.add("arabic_unmapped")
    if form and form.shade == "R" and not words:
        work.holds.add("identity_empty")
    reading = Reading(
        category=rules.category,
        key_version=rules.key_version,
        brand_axis=brand,
        form=code,
        tokens=tuple(sorted(set(words))),
        shade=shade,
        size=size_value + size_unit or "unread",
        spf=spf,
        strength="none" if checked and checked.strength == "N" else strength,
        pack=pack,
        size_value=size_value,
        size_unit=size_unit,
        holds=tuple(hold for hold in HOLD_ORDER if hold in work.holds),
        facts=tuple(work.facts),
        counts=tuple(work.counts),
    )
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
) -> Reading:
    """One listing read from its title, its option text and the fields a shop gives."""
    text = " ".join([plain(rules, title), OPTION, _field(rules, option_text)])
    text = _SEPARATOR.sub(" " + SEP + " ", text)
    given = {
        "shade_text": _field(rules, shade_text),
        "size_value": size_value,
        "size_unit": size_unit,
        "spf_text": fold(spf_text),
        "shades": shades,
    }
    return _read(_Work(rules, text, _field(rules, brand_text)), given)[0]


def clean_reference(rules: Rules, text: Any) -> Reference:
    """A shopper's own words, read by the same readers; nothing is held. Request words
    and sums of money leave first."""
    words = plain(rules, text)
    work = _Work(rules, _SEPARATOR.sub(" " + SEP + " ", words))
    work.take_list("sum")
    work.take_list("request_words")
    reading, left, phrase = _read(work, {}, loose=True)
    hints = rules.lists["form_hints"]
    forms = (reading.form,) if reading.form else ()
    if phrase in hints:
        forms = tuple(hints[phrase])
    elif not forms:
        found = rules.patterns["form_hints"].findall(words)
        named = [listed(word, hints) for word in found]
        if named:
            forms = tuple(hints[named[-1]])
            hinted = set(named)
            left = [word for word in left if word not in hinted]
    shade = "unread" if reading.shade == "none" else reading.shade
    last = left[-1] if left else ""
    if shade == "unread" and _CLOSING_CODE.fullmatch(last):
        if last not in rules.lists["not_shade_codes"]:
            shade = "c:" + last
            left = [word for word in left if word != last]
    return Reference(
        text=words,
        brand_axis=reading.brand_axis,
        # an unclear shade stays in the words: it fits no product, and none is picked
        tokens=tuple(sorted({*left, *work.unclear})),
        forms=forms,
        shade=shade,
        size=reading.size,
        spf=reading.spf,
        strength=reading.strength,
    )
