"""RDR-COPY: the words with which a shop marks a product as a copy of another brand's perfume.

One shared, versioned list, read by the nightly reader (scripts/cron_feed_walker.py imports this module inside its
functions only). Each form is matched as a run of whole tokens of category_gate.normalize after `prefold`, in the
places its entry names: the title, each kind (type, tag or category, each read on its own) and the last part of the
address. A stop list holds ordinary uses, genuine lines named with such a word are held, and "<house> type" is a
family of its own. `verdict` is pure given its rules: it reads no clock, no setting and no file; `rules()` reads the
fragrance lexicon through the category module's own loader and the price service's brand list, once per call.

Outcomes: copy (a mark in the title or the address, "<house> type", or a host of the operator's own-brand setting
whose product stands under another brand), noted (a mark that stands only in a kind: counted, never dropped),
stopped (an ordinary use), genuine (a genuine line), None (no mark).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple
from urllib.parse import unquote, urlsplit

#: The version of the list: a changed form, place, need or family changes it and TABLE_SHA256; a changed stop
#: entry changes it.
COPY_MARKS_VERSION = 1

_ALL = ("title", "kind", "address")
_KA = ("kind", "address")
_TK = ("title", "kind")

#: The families of version 1 in order: (family, ((form, places, needs an object), ...)). A form that needs an
#: object counts only when the next token holds a letter and is no size. "<house> type" is the family brand_type
#: and has no form here. The form copy is never read in an address (shop platforms write it when a listing is
#: duplicated); the bare alternative is read in kinds and the address only.
MARK_FAMILIES: Tuple[Tuple[str, Tuple[Tuple[str, Tuple[str, ...], bool], ...]], ...] = (
    ("inspired", (("inspired", _ALL, False),)),
    ("inspiration", (("inspiration of", _ALL, False), ("inspiration from", _ALL, False),
                     ("our inspiration", _ALL, False), ("inspiration", _ALL, False))),
    ("impression", (("impression of", _ALL, False), ("our impression", _ALL, False), ("impression", _ALL, False))),
    ("matching", (("matching", _ALL, False),)),
    ("dupe", (("dupe", _ALL, False), ("dupes", _ALL, False))),
    ("clone", (("clone", _ALL, False), ("clones", _ALL, False))),
    ("replica", (("replica", _ALL, False),)),
    ("copy_words", (("imitation", _ALL, False), ("imitations", _ALL, False), ("copy", _TK, False),
                    ("copycat", _ALL, False), ("knockoff", _ALL, False), ("knock off", _ALL, False),
                    ("lookalike", _ALL, False), ("look alike", _ALL, False), ("fake", _ALL, False),
                    ("homage", _ALL, False))),
    ("alternative", (("alternative to", _ALL, True), ("alternative", _KA, False), ("alternatives", _KA, False))),
    ("version_of", (("version of", _ALL, True), ("our version", _ALL, False))),
    ("ar_inspired", (("\u0645\u0633\u062a\u0648\u062d\u0649", _ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627\u0629", _ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627", _ALL, False))),
    ("ar_substitute", (("\u0628\u062f\u064a\u0644", _ALL, False), ("\u0628\u062f\u064a\u0644\u0629", _ALL, False),
                       ("\u0643\u0628\u062f\u064a\u0644", _ALL, False),
                       ("\u0628\u062f\u0627\u0626\u0644", _ALL, False))),
    ("ar_lookalike", (("\u0634\u0628\u064a\u0647", _ALL, False), ("\u0634\u0628\u064a\u0647\u0629", _ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647", _ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647\u0629", _ALL, False))),
    ("ar_imitation", (("\u062a\u0642\u0644\u064a\u062f", _ALL, False), ("\u0645\u0642\u0644\u062f", _ALL, False))),
    ("ar_copy", (("\u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644", _ALL, False),
                 ("\u0646\u0633\u062e\u0629 \u0645\u0646", _ALL, True), ("\u0643\u0648\u0628\u064a", _ALL, False))),
    ("ar_replica", (("\u0631\u064a\u0628\u0644\u064a\u0643\u0627", _ALL, False),)),
    ("ar_matching", (("\u0645\u0637\u0627\u0628\u0642", _ALL, False),
                     ("\u0645\u0637\u0627\u0628\u0642\u0629", _ALL, False))),
)

#: matching is stopped by one of these within the next four tokens (unless a perfume item word stands between) or
#: as the token right before it.
MATCHING_STOP_ITEMS = ("pair", "pairs", "set", "sets", "lotion", "lotions", "gel", "cream", "deodorant", "deo", "balm",
                       "soap", "candle", "bag", "pouch", "outfit", "accessories")
#: a perfume item word between matching and a stop item lifts the stop
MATCHING_PERFUME_ITEMS = ("oil", "mist", "spray", "edp", "edt", "edc", "parfum", "perfume", "cologne", "attar")
#: "version of" is stopped by one of these (or a token of digits only) right before it; "our version" always counts
VERSION_STOP_BEFORE = ("new", "latest", "updated", "travel", "mini", "limited", "special", "anniversary", "refill",
                       "pocket", "intense", "feminine", "masculine", "men", "women", "original")
#: the alternative forms are stopped by one of these as the next token; the bare word (singular or plural) is
#: stopped by "to" and one of these after it too
ALT_STOP_NEXT = ("alcohol", "plastic", "aerosol")
#: the Arabic substitute forms are stopped by the bottle word right before or after them
AR_SUBSTITUTE_STOP = ("\u0639\u0628\u0648\u0629",)
#: the Arabic matching forms are stopped by one of these within the next two tokens
AR_MATCHING_STOP = ("\u0645\u0648\u0627\u0635\u0641\u0627\u062a", "\u0645\u0639\u0627\u064a\u064a\u0631")
#: "<house> type" is not met after one of these, before one of these, or before a number that no unit follows. A
#: decimal size after type (3.4 oz) is read only where the title writes it with a full stop or a comma between
#: its two numbers. The address gets no decimals, so a decimal size after type in the address alone is not met
#: (a stated limit).
TYPE_STOP_BEFORE = ("skin", "hair", "bottle", "blood", "body")
TYPE_STOP_NEXT = ("edp", "edt", "edc", "eau", "skin", "hair", "bottle")
#: the size units: a number with one of them glued to it, or with one of two characters or more as the next
#: token, is a size (a free-standing letter after a number may be an article or an initial)
SIZE_UNITS = ("ml", "cl", "l", "ltr", "g", "gm", "gr", "kg", "mg", "oz", "fl", "\u0645\u0644", "\u0645\u0644\u064a",
              "\u062c\u0645", "\u063a", "\u063a\u0631\u0627\u0645", "\u0644\u062a\u0631")
#: the operator's ordinary words (a material, a colour, a mood): a one-token house run that is one of them is no
#: other house for the bare inspiration and impression and for "<house> type"
ORDINARY_HOUSE_WORDS = ("oud", "rose", "musk", "amber", "blue", "black", "love", "mind", "classic")

#: Genuine lines whose own name holds a mark word: (family, house phrases). A form of the family is genuine when a
#: phrase stands in the brand or the title and the word stands at its place's start or right after exactly one house
#: phrase (a phrase of the entry or the stored brand's own tokens).
_LINE_HOUSE = ("margiela", "martin margiela", "maison margiela", "maison martin margiela")
_LINE_PHRASES = _LINE_HOUSE + tuple(p + " paris" for p in _LINE_HOUSE)
GENUINE_LINES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (("replica", _LINE_PHRASES), ("ar_replica", _LINE_PHRASES))
#: Own-line forms: genuine at the place's start or right after the stored brand's own tokens, no entry needed.
OWN_LINE_FORMS = ("homage",)

#: sha256 of the normalised table: json of [[family, [[tokens, places, needs an object], ...]], ...] (ASCII, no
#: spaces); changes with the table.
TABLE_SHA256 = "455c8d2adbbc846af7d30bba48c438d95d28f731fb75161657972a16c24ae50a"

#: The bound of a place: `_tokens` normalises only the first PLACE_CHARS characters of a text (after `prefold`)
#: and keeps only the first PLACE_TOKENS tokens, so a mark behind either bound is not read. The seen text of a
#: verdict stays the whole text.
PLACE_CHARS = 4000
PLACE_TOKENS = 200

#: format characters are dropped before normalising; Persian yeh and keheh are folded to the Arabic letters
_PREFOLD = {0x06CC: 0x064A, 0x06A9: 0x0643}
_WAW = "\u0648"
_DIGITS = re.compile(r"[0-9]+")
#: a decimal number as a text writes it: two digit runs with a full stop or a comma between them
_DECIMAL = re.compile(r"([0-9]+)[.,]([0-9]+)")
#: Arabic-Indic and extended Arabic-Indic digits read as 0 to 9, as the category module's normalising folds them
_DIGIT_FOLD = {**{0x0660 + i: 0x30 + i for i in range(10)}, **{0x06F0 + i: 0x30 + i for i in range(10)}}
_SALLA_KEY = re.compile(r"p[0-9]+")


@dataclass(frozen=True)
class CopyRules:
    """The normalised rules of one run: families as ((family, ((tokens, places, needs an object), ...)), ...), the
    stop tables by name, the genuine entries as ((family, (phrase tokens, ...)), ...), the houses (token runs of one
    to four tokens), the ordinary words and the own-line forms (token runs)."""
    families: Tuple[Tuple[str, Tuple[Tuple[Tuple[str, ...], Tuple[str, ...], bool], ...]], ...]
    stops: Dict[str, FrozenSet[str]]
    genuine: Tuple[Tuple[str, Tuple[Tuple[str, ...], ...]], ...]
    houses: FrozenSet[Tuple[str, ...]]
    ordinary: FrozenSet[str]
    own_line: FrozenSet[Tuple[str, ...]]


@dataclass(frozen=True)
class CopyVerdict:
    """outcome (copy, noted, stopped, genuine or None), family (or listed, brand_type), place (title, kind, address,
    listed) and seen (the text of the place); all None when nothing is met."""
    outcome: Optional[str]
    family: Optional[str]
    place: Optional[str]
    seen: Optional[str]


def prefold(text: Any) -> str:
    """Before normalising: every format character (soft hyphen, zero-width characters, the byte-order mark) dropped,
    Persian yeh and keheh folded to the Arabic letters. A non-text is the empty text."""
    if not isinstance(text, str):
        return ""
    return "".join(chr(_PREFOLD.get(ord(ch), ord(ch))) for ch in text if unicodedata.category(ch) != "Cf")


def _tokens(text: Any) -> Tuple[str, ...]:
    from app.services import category_gate as cg

    if not isinstance(text, str) or not text:
        return ()
    return tuple(cg.normalize(prefold(text)[:PLACE_CHARS])[:PLACE_TOKENS])


def _decimals(text: Any) -> FrozenSet[Tuple[str, str]]:
    """The decimal numbers a text writes in the part that `_tokens` reads: (whole digits, fraction digits) for
    every full stop or comma that stands between two digit runs, the digits folded first as normalising folds
    them. A non-text writes none."""
    part = unicodedata.normalize("NFKC", prefold(text)[:PLACE_CHARS])
    return frozenset(_DECIMAL.findall(part.translate(_DIGIT_FOLD)))


def address_slug(url: Any) -> str:
    """The last part of an address: its path split on "/" with empty parts dropped; a last part p<digits> with a
    part before it gives that part; percent escapes decoded. "" for a non-text or an empty address."""
    if not isinstance(url, str) or not url:
        return ""
    try:
        path = urlsplit(url).path
    except ValueError:
        path = url
    parts = [p for p in path.split("/") if p]
    if not parts:
        return ""
    slug = parts[-1]
    if len(parts) > 1 and _SALLA_KEY.fullmatch(slug):
        slug = parts[-2]
    return unquote(slug, errors="replace")


def _house_tokens(text: str) -> Tuple[str, ...]:
    import html

    from app.services import category_gate as cg

    return tuple(w for w in cg.normalize(html.unescape(text).replace("&", " and ")) if w != "and")


def rules() -> CopyRules:
    """The normalised rules: the forms, stops and entries of this module, and the houses of the fragrance lexicon
    (through the category module's loader) and of the price service's fragrance brand list, as the reader's broad
    houses are built. The lexicon's loader fails safe to an empty lexicon; the price service's list must import."""
    from app.services import category_gate as cg
    from app.services import price_service as ps

    families = tuple((fam, tuple((_tokens(form), tuple(places), bool(needs)) for form, places, needs in forms))
                     for fam, forms in MARK_FAMILIES)
    for _fam, forms in families:
        for toks, _places, _needs in forms:
            if not 1 <= len(toks) <= 3:
                raise ValueError("form_shape")

    def fold(words: Sequence[str]) -> FrozenSet[str]:
        return frozenset(t for w in words for t in _tokens(w))

    stops = {"matching": fold(MATCHING_STOP_ITEMS), "matching_perfume": fold(MATCHING_PERFUME_ITEMS),
             "version_before": fold(VERSION_STOP_BEFORE), "alt_next": fold(ALT_STOP_NEXT),
             "ar_substitute": fold(AR_SUBSTITUTE_STOP), "ar_matching": fold(AR_MATCHING_STOP),
             "type_before": fold(TYPE_STOP_BEFORE), "type_next": fold(TYPE_STOP_NEXT), "units": fold(SIZE_UNITS)}
    genuine = tuple((fam, tuple(_tokens(p) for p in phrases)) for fam, phrases in GENUINE_LINES)
    lexicon = cg.load_lexicon()
    forms = {tuple(t for t in (getattr(term, "tokens", ()) or ()) if t != "and")
             for term in getattr(lexicon, "terms", ()) or ()
             if getattr(term, "section", None) == "fragrance" and getattr(term, "group", None) == "houses"}
    forms.update(_house_tokens(k) for k in ps.FRAGRANCE_BRAND_KEYWORDS if isinstance(k, str))
    houses = frozenset(f for f in forms if 1 <= len(f) <= 4)
    return CopyRules(families=families, stops=stops, genuine=genuine, houses=houses,
                     ordinary=frozenset(ORDINARY_HOUSE_WORDS), own_line=frozenset(_tokens(f) for f in OWN_LINE_FORMS))


def _has_run(words: Sequence[str], run: Sequence[str]) -> bool:
    n = len(run)
    return n > 0 and any(tuple(words[i:i + n]) == tuple(run) for i in range(len(words) - n + 1))


def _has_letter(token: str) -> bool:
    return any(ch.isalpha() for ch in token)


def _is_size(rules: CopyRules, toks: Sequence[str], j: int) -> bool:
    """A number with a unit glued to it, or a number whose next token is a unit of two characters or more (a
    free-standing letter after a number may be an article or an initial, so it is no unit)."""
    token = toks[j]
    units = rules.stops["units"]
    digits = len(token) - len(token.lstrip("0123456789"))
    if 0 < digits < len(token) and token[digits:] in units:
        return True
    return digits == len(token) > 0 and j + 1 < len(toks) and len(toks[j + 1]) >= 2 and toks[j + 1] in units


def _size_after(rules: CopyRules, toks: Sequence[str], j: int, decimals: FrozenSet[Tuple[str, str]]) -> bool:
    """A size at j: a number with its unit, or a decimal number (3.4 oz), which normalising splits in two tokens.
    A decimal is read from the text, never guessed from two number tokens: the number and the leading digits of
    the next token must be one of ``decimals``, the pairs the place's text writes, and that token a size."""
    if _is_size(rules, toks, j):
        return True
    if j + 1 >= len(toks):
        return False
    nxt = toks[j + 1]
    lead = nxt[:len(nxt) - len(nxt.lstrip("0123456789"))]
    return (toks[j], lead) in decimals and _is_size(rules, toks, j + 1)


def _is_house(rules: CopyRules, run: Tuple[str, ...]) -> bool:
    return run in rules.houses and not (len(run) == 1 and run[0] in rules.ordinary)


def _other_house(rules: CopyRules, toks: Sequence[str], brand: Tuple[str, ...]) -> bool:
    """A house run in the place that is neither an ordinary word nor the stored brand's (nor holds it)."""
    for a in range(len(toks)):
        for k in range(1, 5):
            if a + k > len(toks):
                break
            run = tuple(toks[a:a + k])
            if not _is_house(rules, run):
                continue
            if brand and (_has_run(brand, run) or _has_run(run, brand)):
                continue
            return True
    return False


def _token_is(token: str, form: str) -> bool:
    """One token equals a one-token form, or is that Arabic form with a glued waw before it."""
    if token == form:
        return True
    rest = token[1:]
    return (token.startswith(_WAW) and rest == form and sum(1 for ch in rest if ch.isalpha()) >= 3
            and "\u0600" <= form[0] <= "\u06ff")


def _met(toks: Sequence[str], i: int, form: Tuple[str, ...]) -> bool:
    if len(form) == 1:
        return _token_is(toks[i], form[0])
    return tuple(toks[i:i + len(form)]) == form


def _matching_stopped(rules: CopyRules, toks: Sequence[str], i: int, end: int) -> bool:
    items = rules.stops["matching"]
    if i > 0 and toks[i - 1] in items:
        return True
    for j in range(end, min(len(toks), end + 4)):
        if toks[j] in rules.stops["matching_perfume"]:
            return False
        if toks[j] in items:
            return True
    return False


def _held(rules: CopyRules, fam: str, form: Tuple[str, ...], needs: bool, toks: Sequence[str], i: int,
          brand: Tuple[str, ...], title: Tuple[str, ...]) -> Optional[str]:
    """For a met form: stopped, genuine, copy, or None when the bare word lacks another house."""
    end = i + len(form)
    stops = rules.stops
    nxt = toks[end] if end < len(toks) else None
    if fam in ("inspiration", "impression") and len(form) == 1 and not _other_house(rules, toks, brand):
        return None
    if needs and (nxt is None or not _has_letter(nxt) or _is_size(rules, toks, end)):
        return "stopped"
    if fam == "matching" and _matching_stopped(rules, toks, i, end):
        return "stopped"
    if fam == "version_of" and form[0] != "our" and i > 0 and (
            toks[i - 1] in stops["version_before"] or _DIGITS.fullmatch(toks[i - 1])):
        return "stopped"
    if fam == "alternative" and nxt is not None and nxt in stops["alt_next"]:
        return "stopped"
    # the bare word (singular or plural) before the word to and a stop word is an ordinary use too
    if (fam == "alternative" and len(form) == 1 and nxt == "to" and end + 1 < len(toks)
            and toks[end + 1] in stops["alt_next"]):
        return "stopped"
    if fam == "ar_substitute" and ((i > 0 and toks[i - 1] in stops["ar_substitute"])
                                   or (nxt is not None and nxt in stops["ar_substitute"])):
        return "stopped"
    if fam == "ar_matching" and any(t in stops["ar_matching"] for t in toks[end:end + 2]):
        return "stopped"
    before = tuple(toks[:i])
    if form in rules.own_line:
        if i == 0 or (brand and before == brand):
            return "genuine"
        return "copy"
    entry = dict(rules.genuine).get(fam)
    if entry and any(_has_run(brand, p) or _has_run(title, p) for p in entry):
        if i == 0 or before in set(entry) | ({brand} if brand else set()):
            return "genuine"
    return "copy"


def _scan(rules: CopyRules, place: str, toks: Sequence[str], brand: Tuple[str, ...],
          title: Tuple[str, ...]) -> Tuple[Optional[str], Optional[str]]:
    """The families in order, the forms in order, every start: (copy, family) at the first counting form, else the
    first held word (stopped or genuine, family), else (None, None)."""
    held: Tuple[Optional[str], Optional[str]] = (None, None)
    for fam, forms in rules.families:
        for form, places, needs in forms:
            if place not in places or not form:
                continue
            for i in range(len(toks) - len(form) + 1):
                if not _met(toks, i, form):
                    continue
                state = _held(rules, fam, form, needs, toks, i, brand, title)
                if state == "copy":
                    return "copy", fam
                if state is not None and held[0] is None:
                    held = (state, fam)
    return held


def _brand_type(rules: CopyRules, toks: Sequence[str], brand: Tuple[str, ...],
                decimals: FrozenSet[Tuple[str, str]]) -> bool:
    """A token type with a house run (the stored brand's tokens or a house that is no ordinary word) anywhere before
    it, no stop word right before it, no stop word and no number that no unit follows right after it. ``decimals``
    are the decimal numbers the place's text writes (none for an address); only such a number is a decimal size."""
    stops = rules.stops
    for i, token in enumerate(toks):
        if token != "type":
            continue
        if i > 0 and toks[i - 1] in stops["type_before"]:
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if nxt is not None and nxt in stops["type_next"]:
            continue
        if nxt is not None and _DIGITS.fullmatch(nxt) and not _size_after(rules, toks, i + 1, decimals):
            continue
        before = toks[:i]
        if brand and _has_run(before, brand):
            return True
        if any(_is_house(rules, tuple(before[a:a + k])) for a in range(i) for k in range(1, 5) if a + k <= i):
            return True
    return False


def verdict(rules: CopyRules, title: Any, kinds: Optional[List[Any]], address: Optional[str], brand: Any,
            own_brands: Optional[Sequence[str]] = None) -> CopyVerdict:
    """The verdict of one product, in order: a host of the own-brand setting (``own_brands`` not None) whose product
    stands under none of its brands (an empty list: every product) is (copy, listed, listed); then a mark in the
    title, then in the address (copy); then "<house> type" in the title, then in the address (copy); then a mark in
    a kind, each kind read on its own (noted); else the first held word (stopped or genuine) with its place; else
    nothing."""
    brand_toks = _tokens(brand)
    title_text = title if isinstance(title, str) else ""
    title_toks = _tokens(title_text)
    if own_brands is not None:
        owns = {_tokens(b) for b in own_brands if isinstance(b, str)}
        if brand_toks not in owns:
            return CopyVerdict("copy", "listed", "listed", title_text)
    slug = address_slug(address)
    places = (("title", title_toks, title_text), ("address", _tokens(slug), slug))
    held: Optional[CopyVerdict] = None
    for place, toks, seen in places:
        outcome, fam = _scan(rules, place, toks, brand_toks, title_toks)
        if outcome == "copy":
            return CopyVerdict("copy", fam, place, seen)
        if outcome is not None and held is None:
            held = CopyVerdict(outcome, fam, place, seen)
    for place, toks, seen in places:
        # a decimal size after type is read where the title's own text writes it; the address gets no decimals
        if _brand_type(rules, toks, brand_toks, _decimals(seen) if place == "title" else frozenset()):
            return CopyVerdict("copy", "brand_type", place, seen)
    for kind in (kinds if isinstance(kinds, (list, tuple)) else ()):
        outcome, fam = _scan(rules, "kind", _tokens(kind), brand_toks, title_toks)
        if outcome == "copy":
            return CopyVerdict("noted", fam, "kind", kind)
        if outcome is not None and held is None:
            held = CopyVerdict(outcome, fam, "kind", kind)
    return held if held is not None else CopyVerdict(None, None, None, None)
