"""RDR-COPY: the words with which a shop marks a product as a copy of another brand's perfume.

One shared, versioned list, read by the nightly reader (scripts/cron_feed_walker.py imports this module inside its
functions only). Each form is matched as a run of whole words of category_gate.normalize after `prefold` (a word ends
at a digit or at a letter of another script too, and an Arabic form is read with one glued particle before it), in the
places its entry names: the title, each kind (type, tag or category, each read on its own) and the last part of the
address; the brand field and each option text are read with the forms of a title and of a kind. A stop list holds
ordinary uses, genuine lines named with such a word are held, and "<house> type", a maker of perfumes named by the
title beside another brand and another house in a bracket of the title are families of their own. `verdict` is pure
given its rules: it reads no clock, no setting and no file; `rules()` reads the fragrance lexicon through the category
module's own loader and the price service's brand list and alias groups, once per call.

Outcomes: copy (a mark in the title, the brand field, an option text or the address, "<house> type", or a host of the
operator's own-brand setting whose product stands under another brand), noted (a mark that stands only in a kind:
counted, never dropped), stopped (an ordinary use), genuine (a genuine line), None (no mark).
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from html.entities import html5
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple
from urllib.parse import unquote, urlsplit

#: The version of the list: a changed form, place, need or family changes it and TABLE_SHA256; a changed stop
#: entry changes it, and so does a changed rule of a family that has no form in the table.
COPY_MARKS_VERSION = 3

_ALL = ("title", "kind", "address")
_KA = ("kind", "address")
_TK = ("title", "kind")
#: the brand field and an option text are read with every form that a title or a kind is read with
_READ_AS = {"brand": _TK, "option": _TK}

#: The families of the list in order: (family, ((form, places, needs an object), ...)). A form that needs an
#: object counts only when the next token holds a letter and is no size. "<house> type" is the family brand_type,
#: a maker at the title's end is the family maker and a house in a bracket the family bracket: they have no form
#: here. The form copy is never read in an address (shop platforms write it when a listing is duplicated); the bare
#: alternative is not read in a title.
MARK_FAMILIES: Tuple[Tuple[str, Tuple[Tuple[str, Tuple[str, ...], bool], ...]], ...] = (
    ("inspired", (("inspired", _ALL, False),)),
    ("inspiration", (("inspiration of", _ALL, False), ("inspiration from", _ALL, False),
                     ("inspirations of", _ALL, False), ("our inspiration", _ALL, False),
                     ("inspiration", _ALL, False))),
    ("impression", (("impression of", _ALL, False), ("impressions of", _ALL, False), ("our impression", _ALL, False),
                    ("impression", _ALL, False))),
    ("matching", (("matching", _ALL, False),)),
    ("dupe", (("dupe", _ALL, False), ("dupes", _ALL, False))),
    ("clone", (("clone", _ALL, False), ("clones", _ALL, False))),
    ("replica", (("replica", _ALL, False),)),
    ("copy_words", (("imitation", _ALL, False), ("imitations", _ALL, False), ("copy", _TK, False),
                    ("copycat", _ALL, False), ("copycats", _ALL, False), ("knockoff", _ALL, False),
                    ("knockoffs", _ALL, False), ("knock off", _ALL, False), ("knock offs", _ALL, False),
                    ("lookalike", _ALL, False), ("lookalikes", _ALL, False), ("look alike", _ALL, False),
                    ("look alikes", _ALL, False), ("fake", _ALL, False), ("fakes", _ALL, False),
                    ("replicas", _ALL, False), ("homage", _ALL, False))),
    ("alternative", (("alternative to", _ALL, True), ("alternative", _KA, False), ("alternatives", _KA, False))),
    ("version_of", (("version of", _ALL, True), ("our version", _ALL, False), ("our versions", _ALL, False))),
    ("ar_inspired", (("\u0645\u0633\u062a\u0648\u062d\u0649", _ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627\u0629", _ALL, False),
                     ("\u0645\u0633\u062a\u0648\u062d\u0627", _ALL, False))),
    ("ar_substitute", (("\u0628\u062f\u064a\u0644", _ALL, False), ("\u0628\u062f\u064a\u0644\u0629", _ALL, False),
                       ("\u0643\u0628\u062f\u064a\u0644", _ALL, False),
                       ("\u0628\u062f\u0627\u0626\u0644", _ALL, False),
                       ("\u0628\u062f\u0627\u064a\u0644", _ALL, False),
                       ("\u0628\u062f\u064a\u0644\u0627\u062a", _ALL, False))),
    ("ar_lookalike", (("\u0634\u0628\u064a\u0647", _ALL, False), ("\u0634\u0628\u064a\u0647\u0629", _ALL, False),
                      ("\u0634\u0628\u064a\u0647\u0627\u062a", _ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647", _ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647\u0629", _ALL, False),
                      ("\u0645\u0634\u0627\u0628\u0647\u0627\u062a", _ALL, False))),
    ("ar_imitation", (("\u062a\u0642\u0644\u064a\u062f", _ALL, False), ("\u0645\u0642\u0644\u062f", _ALL, False),
                      ("\u0645\u0642\u0644\u062f\u0629", _ALL, False),
                      ("\u0645\u0642\u0644\u062f\u0627\u062a", _ALL, False),
                      ("\u0645\u0642\u0644\u062f\u064a\u0646", _ALL, False))),
    ("ar_copy", (("\u0637\u0628\u0642 \u0627\u0644\u0623\u0635\u0644", _ALL, False),
                 ("\u0646\u0633\u062e\u0629 \u0645\u0646", _ALL, True), ("\u0646\u0633\u062e \u0645\u0646", _ALL, True),
                 ("\u0643\u0648\u0628\u064a", _ALL, False))),
    ("ar_replica", (("\u0631\u064a\u0628\u0644\u064a\u0643\u0627", _ALL, False),)),
    ("ar_matching", (("\u0645\u0637\u0627\u0628\u0642", _ALL, False),
                     ("\u0645\u0637\u0627\u0628\u0642\u0629", _ALL, False),
                     ("\u0645\u0637\u0627\u0628\u0642\u0627\u062a", _ALL, False))),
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
#: the families that state a copy outright, and the words that deny one of them right before it (one English article
#: may stand between): "original, not a clone" is an ordinary use. A denial counts only behind a word that says
#: original (and is not denied itself), a size, a concentration word or a mark that ends a sentence, so a line whose
#: own name ends in such a word denies nothing. Any other mark of the place still counts.
DENIED_FAMILIES = ("dupe", "clone", "replica", "copy_words", "ar_imitation", "ar_copy", "ar_replica")
DENIAL_WORDS = ("not", "non", "no", "without", "\u063a\u064a\u0631", "\u0644\u064a\u0633", "\u0644\u064a\u0633\u062a",
                "\u0644\u0627", "\u0628\u062f\u0648\u0646", "\u0628\u0644\u0627")
ORIGINAL_WORDS = ("original", "authentic", "genuine", "\u0623\u0635\u0644\u064a", "\u0623\u0635\u0644\u064a\u0629")
CONCENTRATION_WORDS = ("edp", "edt", "edc", "parfum", "extrait", "cologne")
_ARTICLES = ("a", "an")
#: "<house> type" is not met after one of these, before one of these, or before a number that no unit follows. A
#: decimal size after type (3.4 oz) is read only where the title writes it with a full stop or a comma between
#: its two numbers; the address gets no decimals.
TYPE_STOP_BEFORE = ("skin", "hair", "bottle", "blood", "body")
TYPE_STOP_NEXT = ("edp", "edt", "edc", "eau", "skin", "hair", "bottle")
#: type as an attribute label ("Type: Parfum", "Fragrance Type: Woody"): a title writes a colon right behind it, a
#: concentration word of the first list follows, or one of the second list stands before it and a scent word follows;
#: the label stands right behind no house, the title names no other house, and no word for an oil, a roll-on or a mist
#: stands in the title, the brand field, an option text, the address or a kind
TYPE_LABEL_NEXT = ("parfum", "extrait", "cologne")
TYPE_LABEL_BEFORE = ("fragrance", "perfume", "scent")
TYPE_LABEL_SCENTS = ("woody", "floral", "oriental", "fresh", "citrus", "spicy", "fruity", "aromatic", "aquatic",
                     "gourmand")
TYPE_LABEL_OIL = ("oil", "oils", "attar", "attars", "roll", "rollon", "roller", "rollerball", "rollerballs", "mist",
                  "mists", "\u0632\u064a\u062a", "\u0632\u064a\u0648\u062a", "\u0632\u064a\u062a\u064a",
                  "\u062f\u0647\u0646", "\u0631\u0648\u0644", "\u0631\u0648\u0644\u0631",
                  "\u0631\u0648\u0644\u0648\u0646", "\u0645\u064a\u0633\u062a", "\u0645\u0633\u062a")
#: the size units: a number with one of them glued to it, or with one of two characters or more as the next
#: token, is a size (a free-standing letter after a number may be an article or an initial)
SIZE_UNITS = ("ml", "cl", "l", "ltr", "g", "gm", "gr", "kg", "mg", "oz", "fl", "\u0645\u0644", "\u0645\u0644\u064a",
              "\u062c\u0645", "\u063a", "\u063a\u0631\u0627\u0645", "\u0644\u062a\u0631")
#: the operator's ordinary words (a material, a colour, a mood): a one-token house run that is one of them is no
#: other house for the bare inspiration and impression, for "<house> type" and in a bracket
ORDINARY_HOUSE_WORDS = ("oud", "rose", "musk", "amber", "blue", "black", "love", "mind", "classic")
#: the word before a maker's name, the words that stand around that name and are no part of it (sizes and numbers are
#: stepped over too), and the words that say a maker of perfumes: a perfume's own name may hold "by" and more words, so
#: a name behind "by" is a maker's only when it holds a listed house or one of these. No word that is stepped over and
#: none that a perfume's own name would hold behind "by" stands here.
MAKER_WORD = "by"
MAKER_STEP_WORDS = ("edp", "edt", "edc", "eau", "parfum", "extrait", "cologne", "elixir", "perfume", "fragrance", "oil",
                    "attar", "spray", "mist", "roll", "tester", "for", "men", "women", "man", "woman", "unisex", "him",
                    "her")
MAKER_NAME_WORDS = ("perfumes", "parfums", "fragrances", "perfumery", "parfumerie", "attars")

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
TABLE_SHA256 = "7405c1309d9ac23b9c807a0cdb5c3df0b40ae38bd311045bd25b306476d06016"

#: The bound of a place: `_tokens` normalises only the first PLACE_CHARS characters of a text (after `prefold`)
#: and keeps only the first PLACE_TOKENS tokens. The seen text of a verdict stays the whole text.
PLACE_CHARS = 4000
PLACE_TOKENS = 200

#: format characters are dropped before normalising; Persian yeh and keheh are folded to the Arabic letters; the trade
#: mark, service mark and registered signs are a space (normalising would turn the first two into letters)
_PREFOLD = {0x06CC: 0x064A, 0x06A9: 0x0643, 0x2122: 0x20, 0x2120: 0x20, 0x00AE: 0x20}
#: an HTML entity as a feed writes it; the copyright sign's entity is left as it is written
_ENTITY = re.compile(r"&(#[0-9]{1,7}|#[xX][0-9A-Fa-f]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_COPYRIGHT = "copy"
#: the signs without a width that are no format characters (a joiner, fillers, variation selectors)
_NO_WIDTH = re.compile(r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0f\uffa0]")
#: a mark that ends a sentence or opens a bracket, in the text between two tokens: with a space behind it (a dash with
#: a space on both sides), so that no sign inside a name is one
_SENTENCE = re.compile(r"[(\[]|[.,;:!?|\u060c\u061b\u061f](?=\s)|\s[-\u2010-\u2015](?=\s)")
_WAW = "\u0648"
#: the particles that may be glued before a one-token Arabic form: waw, kaf, lam, ba
_PARTICLES = (_WAW, "\u0643", "\u0644", "\u0628")
_DIGITS = re.compile(r"[0-9]+")
#: a decimal number as a text writes it: two digit runs with a full stop or a comma between them
_DECIMAL = re.compile(r"([0-9]+)[.,]([0-9]+)")
#: Arabic-Indic and extended Arabic-Indic digits read as 0 to 9, as the category module's normalising folds them
_DIGIT_FOLD = {**{0x0660 + i: 0x30 + i for i in range(10)}, **{0x06F0 + i: 0x30 + i for i in range(10)}}
_SALLA_KEY = re.compile(r"p[0-9]+")
#: the consonants of a house's name in one alphabet, so that a listed Arabic spelling finds its listed Latin one
_SOUND_PAIRS = (("sh", "$"), ("ch", "$"), ("ph", "f"), ("kh", "k"), ("gh", "j"), ("th", "t"))
_SOUNDS = str.maketrans({
    **{c: None for c in "aeiouyw"}, **dict(zip("pgvqcx", "bjfkkk")),
    **{chr(c): None for c in (0x0627, 0x0648, 0x064A, 0x0647, 0x0639, 0x0621, 0x0626, 0x0624)},
    **{chr(c): s for c, s in ((0x062D, "h"), (0x0628, "b"), (0x062A, "t"), (0x0637, "t"), (0x062B, "s"), (0x062C, "j"),
                              (0x063A, "j"), (0x062E, "k"), (0x0643, "k"), (0x0642, "k"), (0x062F, "d"), (0x0630, "d"),
                              (0x0636, "d"), (0x0631, "r"), (0x0632, "z"), (0x0638, "z"), (0x0633, "s"), (0x0635, "s"),
                              (0x0634, "$"), (0x0641, "f"), (0x0644, "l"), (0x0645, "m"), (0x0646, "n"))}})


@dataclass(frozen=True)
class CopyRules:
    """The normalised rules of one run: families as ((family, ((tokens, places, needs an object), ...)), ...), the
    stop tables by name, the genuine entries as ((family, (phrase tokens, ...)), ...), the houses (token runs of one
    to four tokens), the ordinary words, the own-line forms (token runs) and the words of one house's spellings (one
    set a house: its alias group, or its listed Arabic and Latin names)."""
    families: Tuple[Tuple[str, Tuple[Tuple[Tuple[str, ...], Tuple[str, ...], bool], ...]], ...]
    stops: Dict[str, FrozenSet[str]]
    genuine: Tuple[Tuple[str, Tuple[Tuple[str, ...], ...]], ...]
    houses: FrozenSet[Tuple[str, ...]]
    ordinary: FrozenSet[str]
    own_line: FrozenSet[Tuple[str, ...]]
    same_house: Tuple[FrozenSet[str], ...] = ()


@dataclass(frozen=True)
class CopyVerdict:
    """outcome (copy, noted, stopped, genuine or None), family (or listed, brand_type, maker, bracket), place (title,
    brand, option, kind, address, listed) and seen (the text of the place); all None when nothing is met."""
    outcome: Optional[str]
    family: Optional[str]
    place: Optional[str]
    seen: Optional[str]


def _entity(match: "re.Match[str]") -> str:
    """The text of an HTML entity; one that holds nothing but signs without a width is a space, so that it parts the
    two words beside it."""
    name = match.group(1)
    if name.lower() == _COPYRIGHT:
        return match.group(0)
    text = html.unescape(match.group(0)) if name.startswith("#") else html5.get(name + ";", match.group(0))
    seen = [ch for ch in text if unicodedata.category(ch) not in ("Cf", "Cc") and not _NO_WIDTH.match(ch)]
    return text if seen else " "


def prefold(text: Any) -> str:
    """Before normalising: HTML entities decoded (one written twice over too; one of a sign without a width is a
    space), every format character that the text itself holds (soft hyphen, zero-width characters, the byte-order mark)
    dropped, the trade mark, service mark and registered signs a space, Persian yeh and keheh folded to the Arabic
    letters. A non-text is the empty text."""
    if not isinstance(text, str):
        return ""
    if "&" in text:
        text = _ENTITY.sub(_entity, _ENTITY.sub(_entity, text))
    return "".join(chr(_PREFOLD.get(ord(ch), ord(ch))) for ch in text if unicodedata.category(ch) != "Cf")


def _tokens(text: Any) -> Tuple[str, ...]:
    from app.services import category_gate as cg

    if not isinstance(text, str) or not text:
        return ()
    return tuple(cg.normalize(prefold(text)[:PLACE_CHARS])[:PLACE_TOKENS])


def _gaps(text: Any) -> Tuple[Tuple[str, str], ...]:
    """The tokens of a text as `_tokens` reads them, each with the text that stands between it and the token before
    it (the brackets, the colons and the marks of a sentence that normalising drops)."""
    from app.services import category_gate as cg

    out: List[Tuple[str, str]] = []
    gap, word = "", ""
    for ch in unicodedata.normalize("NFKC", prefold(text)[:PLACE_CHARS]) + " ":
        if unicodedata.category(ch)[0] in "LNM":
            word += ch
            continue
        if word:
            for token in cg.normalize(word):
                out.append((token, gap))
                gap = ""
            word = ""
            if len(out) >= PLACE_TOKENS:
                break
        gap += ch
    return tuple(out[:PLACE_TOKENS])


def _decimals(text: Any) -> FrozenSet[Tuple[str, str]]:
    """The decimal numbers a text writes in the part that `_tokens` reads, from left to right: (whole digits,
    fraction digits) for a full stop or a comma that stands between two digit runs, the digits folded first as
    normalising folds them. A non-text writes none."""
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
    from app.services import category_gate as cg

    return tuple(w for w in cg.normalize(html.unescape(text).replace("&", " and ")) if w != "and")


def _is_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def _sounds(house: Tuple[str, ...]) -> str:
    """The consonants of a house's name, the article al left out and a doubled letter read once."""
    text = "".join(t for t in house if t != "al")
    for pair, sound in _SOUND_PAIRS:
        text = text.replace(pair, sound)
    return re.sub(r"(.)\1", r"\1", text).translate(_SOUNDS)


def _same_house_words(houses: FrozenSet[Tuple[str, ...]], groups: Sequence[Any]) -> Tuple[FrozenSet[str], ...]:
    """One set of words a house: each alias group of the price service, and each listed Arabic house with the one
    listed Latin house whose name has its consonants (none or more than one: no set)."""
    out = [frozenset(t for member in group for t in _house_tokens(member)) for group in groups]
    latin = [h for h in houses if not _is_arabic("".join(h))]
    for house in sorted(houses):
        if _is_arabic("".join(house)):
            same = [h for h in latin if _sounds(h) == _sounds(house)]
            if len(same) == 1:
                out.append(frozenset(house) | frozenset(same[0]))
    return tuple(out)


def rules() -> CopyRules:
    """The normalised rules: the forms, stops and entries of this module, the houses of the fragrance lexicon
    (through the category module's loader) and of the price service's fragrance brand list, as the reader's broad
    houses are built, and the price service's alias groups. The lexicon's loader fails safe to an empty lexicon; the
    price service must import; without its alias groups each spelling is a house of its own."""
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
             "denials": fold(DENIAL_WORDS), "originals": fold(ORIGINAL_WORDS),
             "concentrations": fold(CONCENTRATION_WORDS), "label_oil": fold(TYPE_LABEL_OIL),
             "maker_steps": fold(MAKER_STEP_WORDS), "maker_names": fold(MAKER_NAME_WORDS),
             "type_before": fold(TYPE_STOP_BEFORE), "type_next": fold(TYPE_STOP_NEXT), "units": fold(SIZE_UNITS)}
    genuine = tuple((fam, tuple(_tokens(p) for p in phrases)) for fam, phrases in GENUINE_LINES)
    lexicon = cg.load_lexicon()
    forms = {tuple(t for t in (getattr(term, "tokens", ()) or ()) if t != "and")
             for term in getattr(lexicon, "terms", ()) or ()
             if getattr(term, "section", None) == "fragrance" and getattr(term, "group", None) == "houses"}
    forms.update(_house_tokens(k) for k in ps.FRAGRANCE_BRAND_KEYWORDS if isinstance(k, str))
    houses = frozenset(f for f in forms if 1 <= len(f) <= 4)
    groups = tuple(getattr(ps, "_BRAND_ALIAS_GROUPS", ())) + tuple(getattr(ps, "_M1B_EXTRA_ALIAS_GROUPS", ()))
    return CopyRules(families=families, stops=stops, genuine=genuine, houses=houses,
                     ordinary=frozenset(ORDINARY_HOUSE_WORDS), own_line=frozenset(_tokens(f) for f in OWN_LINE_FORMS),
                     same_house=_same_house_words(houses, groups))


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


def _house_runs(rules: CopyRules, toks: Sequence[str]) -> List[Tuple[int, Tuple[str, ...]]]:
    """Every house run of the tokens that is no ordinary word, each with its start."""
    return [(a, tuple(toks[a:a + k])) for a in range(len(toks)) for k in range(1, 5)
            if a + k <= len(toks) and _is_house(rules, tuple(toks[a:a + k]))]


def _same_house(rules: CopyRules, name: Sequence[str], brand: Sequence[str]) -> bool:
    """The name is the stored brand, holds it or is held by it (the word and left out on both sides), is it written
    in one word or in several, or is another listed spelling of the same house."""
    a, b = (tuple(t for t in words if t != "and") for words in (name, brand))
    if not a or not b:
        return False
    if _has_run(b, a) or _has_run(a, b) or "".join(a) == "".join(b):
        return True

    def named(toks: Tuple[str, ...], words: FrozenSet[str]) -> bool:
        return words.issuperset(toks) or any(words.issuperset(run) for _at, run in _house_runs(rules, toks))

    return any(named(a, words) and named(b, words) for words in rules.same_house)


def _one_name(rules: CopyRules, name: Sequence[str], brand: Sequence[str]) -> bool:
    """Two names are the same one (the word and left out on both sides), written in one word or in several, or two
    listed spellings of one house: each holds nothing but words of that house's spellings, and is a listed house or
    two words or more. A name that only holds the other is another one."""
    a, b = (tuple(t for t in words if t != "and") for words in (name, brand))
    if not a or not b:
        return False
    if "".join(a) == "".join(b):
        return True
    return any(all(words.issuperset(toks) and (len(toks) > 1 or _is_house(rules, toks)) for toks in (a, b))
               for words in rules.same_house)


def _other_house(rules: CopyRules, toks: Sequence[str], brand: Tuple[str, ...]) -> bool:
    """A house run in the place that is neither an ordinary word nor the stored brand's (nor holds it, nor another
    listed spelling of it)."""
    return any(not _same_house(rules, run, brand) for _at, run in _house_runs(rules, toks))


def _parts(token: str) -> List[str]:
    """A token split where a digit meets a letter or a letter meets one of another script."""
    def kind(ch: str) -> str:
        if unicodedata.category(ch)[0] == "N":
            return "number"
        if ch < "\u0250":
            return "latin"
        return "arabic" if "\u0600" <= ch <= "\u06ff" else unicodedata.name(ch, "?").split(" ")[0]

    out: List[str] = []
    last = ""
    for ch in token:
        this = kind(ch)
        if out and this == last:
            out[-1] += ch
        else:
            out.append(ch)
        last = this
    return out


def _word_is(word: str, form: str, particles: Sequence[str]) -> bool:
    """One word equals a word of a form, or is that Arabic word of three letters or more with one glued particle."""
    if word == form:
        return True
    return word[:1] in particles and word[1:] == form and len(form) >= 3 and _is_arabic(form[0])


def _met(toks: Sequence[str], i: int, form: Tuple[str, ...]) -> Optional[Tuple[str, str]]:
    """None, or the form stands at i: what is glued before its first word and behind its last one (each empty for
    whole tokens). An Arabic form of one token is read with one glued particle, a longer one with a glued waw."""
    last = i + len(form) - 1
    if last >= len(toks) or form[0] not in toks[i] or form[-1] not in toks[last]:
        return None
    if len(form) == 1:
        if _word_is(toks[i], form[0], _PARTICLES):
            return "", ""
        parts = _parts(toks[i])
        for n, part in enumerate(parts if len(parts) > 1 else ()):
            if _word_is(part, form[0], _PARTICLES):
                return "".join(parts[:n]), "".join(parts[n + 1:])
        return None
    if tuple(toks[i + 1:last]) != form[1:-1]:
        return None
    first, end = _parts(toks[i]), _parts(toks[last])
    if not _word_is(first[-1], form[0], (_WAW,)) or end[0] != form[-1]:
        return None
    return "".join(first[:-1]), "".join(end[1:])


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


def _joined(gap: str) -> bool:
    """Two tokens stand in one phrase: spaces, a quote mark or one hyphen between them, no mark of a sentence."""
    return gap == "-" or not gap.strip(" \"'\u2019")


def _denial_before(rules: CopyRules, toks: Sequence[str], i: int) -> int:
    """The place of a denial word right before i, or before one English article right before i; -1 for none."""
    j = i - 2 if i > 1 and toks[i - 1] in _ARTICLES else i - 1
    return j if j >= 0 and any(_word_is(toks[j], word, (_WAW,)) for word in rules.stops["denials"]) else -1


def _denied(rules: CopyRules, toks: Sequence[str], i: int, gaps: Sequence[Tuple[str, str]]) -> bool:
    """A denial word stands before the form at i in the same phrase (``gaps`` are the text's own; an address has none),
    and right behind a word that says original and is not denied itself, a size, a concentration word or a mark that
    ends a sentence (a full stop behind three letters or fewer may end a title such as Dr. and is none)."""
    j = _denial_before(rules, toks, i)
    if j < 1 or not all(_joined(gap) for _token, gap in gaps[j + 1:i + 1]):
        return False
    before = toks[j - 1]
    if any(_word_is(before, word, (_WAW,)) for word in rules.stops["originals"]):
        return _denial_before(rules, toks, j - 1) < 0
    if before in rules.stops["concentrations"] or _is_size(rules, toks, j - 1):
        return True
    if j > 1 and before in rules.stops["units"] and _DIGITS.fullmatch(toks[j - 2]) and _is_size(rules, toks, j - 2):
        return True
    gap = gaps[j][1] if j < len(gaps) else ""
    return bool(_SENTENCE.search(gap)) and not (gap.strip() == "." and len(before) <= 3)


def _held(rules: CopyRules, fam: str, form: Tuple[str, ...], needs: bool, toks: Sequence[str], i: int,
          brand: Tuple[str, ...], title: Tuple[str, ...], glued: Tuple[str, str],
          gaps: Sequence[Tuple[str, str]]) -> Optional[str]:
    """For a met form: stopped, genuine, copy, or None when the bare word lacks another house."""
    end = i + len(form)
    stops = rules.stops
    nxt = toks[end] if end < len(toks) else None
    head, tail = glued
    if fam in ("inspiration", "impression") and len(form) == 1 and not _other_house(rules, toks, brand):
        return None
    if needs and (not _has_letter(tail[0]) if tail
                  else nxt is None or not _has_letter(nxt) or _is_size(rules, toks, end)):
        return "stopped"
    if fam in DENIED_FAMILIES and not head and _denied(rules, toks, i, gaps):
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
    before = tuple(toks[:i]) + ((head,) if head else ())
    if form in rules.own_line:
        if not before or (brand and before == brand):
            return "genuine"
        return "copy"
    entry = dict(rules.genuine).get(fam)
    if entry and any(_has_run(brand, p) or _has_run(title, p) for p in entry):
        if not before or before in set(entry) | ({brand} if brand else set()):
            return "genuine"
    return "copy"


def _scan(rules: CopyRules, place: str, toks: Sequence[str], brand: Tuple[str, ...], title: Tuple[str, ...],
          text: Any = None) -> Tuple[Optional[str], Optional[str]]:
    """The families in order, the forms in order, every start: (copy, family) at the first counting form, else the
    first held word (stopped or genuine, family), else (None, None). ``text`` is the place's own text (None for an
    address, whose words stand in one phrase)."""
    held: Tuple[Optional[str], Optional[str]] = (None, None)
    read_as = _READ_AS.get(place, (place,))
    gaps: Optional[Tuple[Tuple[str, str], ...]] = None if text is not None else ()
    for fam, forms in rules.families:
        for form, places, needs in forms:
            if not form or not any(p in places for p in read_as):
                continue
            for i in range(len(toks) - len(form) + 1):
                glued = _met(toks, i, form)
                if glued is None:
                    continue
                if gaps is None:
                    gaps = _gaps(text)
                state = _held(rules, fam, form, needs, toks, i, brand, title, glued, gaps)
                if state == "copy":
                    return "copy", fam
                if state is not None and held[0] is None:
                    held = (state, fam)
    return held


def _names_oil(rules: CopyRules, toks: Sequence[str]) -> bool:
    """A word for an oil, a roll-on or a mist stands among the tokens, also glued to a size or behind one particle."""
    return any(_word_is(part, word, _PARTICLES) for token in toks for part in _parts(token)
               for word in rules.stops["label_oil"])


def _type_labels(rules: CopyRules, toks: Sequence[str], brand: Tuple[str, ...],
                 gaps: Sequence[Tuple[str, str]]) -> FrozenSet[Tuple[str, str]]:
    """The labels a title writes ("... 100ml - Type: Parfum"): for each, the token before type and the token after
    it. See TYPE_LABEL_NEXT (the oil words are asked of every place and kind by `verdict`)."""
    if "type" not in toks or _other_house(rules, toks, brand):
        return frozenset()
    # the places where a label may not start: the title's start and right behind a house
    ends = {0} | {a + len(run) for a, run in _house_runs(rules, toks)}
    ends |= {a + len(brand) for a in range(len(toks)) if brand and tuple(toks[a:a + len(brand)]) == brand}
    out = set()
    for i in range(1, len(gaps) - 1):
        if toks[i] != "type" or gaps[i + 1][1].strip() != ":":
            continue
        named = toks[i - 1] in TYPE_LABEL_BEFORE
        if toks[i + 1] in TYPE_LABEL_NEXT or (named and toks[i + 1] in TYPE_LABEL_SCENTS):
            if i - named not in ends:
                out.add((toks[i - 1], toks[i + 1]))
    return frozenset(out)


def _brand_type(rules: CopyRules, toks: Sequence[str], brand: Tuple[str, ...], decimals: FrozenSet[Tuple[str, str]],
                labels: FrozenSet[Tuple[str, str]] = frozenset()) -> bool:
    """A token type with a house before it (a stored brand that is a listed house, or a run of the stored brand's
    tokens or of a house that is no ordinary word anywhere before it), no stop word right before it, no stop word and
    no number that no unit follows right after it, and no label of the title (``labels``). ``decimals`` are the
    decimal numbers the place's text writes (none for an address); only such a number is a decimal size."""
    stops = rules.stops
    if "type" not in toks:
        return False
    listed = bool(_house_runs(rules, brand))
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
        if i > 0 and (toks[i - 1], nxt) in labels:
            continue
        if listed or (brand and _has_run(toks[:i], brand)) or _house_runs(rules, toks[:i]):
            return True
    return False


def _maker(rules: CopyRules, toks: Sequence[str], brand: Tuple[str, ...]) -> bool:
    """The title names a maker behind its last "by" and the stored brand is another name: the words behind it up to
    a size, a number or a step word are the name (the ones before the name are stepped over). A name that is no
    spelling of the stored brand is another maker's when it holds a listed house that is no spelling of that brand, or
    one of MAKER_NAME_WORDS (each also with a size glued to it); any other name is read as the perfume's own. Two
    names that differ in such words alone are one house: what is left of each must be the same name (`_one_name`)."""
    if not brand or MAKER_WORD not in toks:
        return False
    name: List[str] = []
    for token in toks[len(toks) - list(reversed(toks)).index(MAKER_WORD):]:
        step = token in rules.stops["maker_steps"] or token[0].isdigit() or (
            len(token) >= 2 and token in rules.stops["units"])
        if step and name:
            break
        if not step:
            name.append(token)
    if not name or _same_house(rules, name, brand):
        return False
    makers = rules.stops["maker_names"]
    own, stored = ([t for t in side if makers.isdisjoint(_parts(t))] for side in (name, brand))
    if _one_name(rules, own, stored):
        return False
    cut = [part for token in name for part in _parts(token)]
    return (any(_other_house(rules, words, brand) for words in (name, cut))
            or not makers.isdisjoint(cut))


def _bracket(rules: CopyRules, toks: Sequence[str], brand: Tuple[str, ...], gaps: Sequence[Tuple[str, str]]) -> bool:
    """A round or square bracket that the title writes names another house than the stored brand."""
    inside: List[List[str]] = []
    depth = 0
    for token, gap in gaps:
        for ch in gap:
            if ch in "([":
                depth += 1
                inside.append([])
            elif ch in ")]" and depth > 0:
                depth -= 1
                inside.append([])
        if depth > 0:
            inside[-1].append(token)
    return any(_other_house(rules, words, brand) for words in inside if words)


def verdict(rules: CopyRules, title: Any, kinds: Optional[List[Any]], address: Optional[str], brand: Any,
            own_brands: Optional[Sequence[str]] = None, options: Optional[Sequence[Any]] = None) -> CopyVerdict:
    """The verdict of one product, in order: a host of the own-brand setting (``own_brands`` not None) whose product
    stands under none of its brands (an empty list: every product) is (copy, listed, listed); then a mark in the
    title, in the brand field, in an option text (each read on its own; one marked option marks the product), then in
    the address (copy); then "<house> type" in the same places (copy; the stored brand is a house before the word in
    the title and the address only); then a maker at the title's end and a bracket of the title that name another
    house than the stored brand (copy, the place title); then a mark in a kind, each kind read on its own (noted);
    else the first held word (stopped or genuine) with its place; else nothing."""
    brand_toks = _tokens(brand)
    title_text = title if isinstance(title, str) else ""
    title_toks = _tokens(title_text)
    if own_brands is not None:
        owns = {_tokens(b) for b in own_brands if isinstance(b, str)}
        if brand_toks not in owns:
            return CopyVerdict("copy", "listed", "listed", title_text)
    slug = address_slug(address)
    slug_toks = _tokens(slug)
    # (place, its tokens, its text as seen, the brand beside it, the tokens an entry's house phrase may stand in, its
    # text for what normalising drops). The brand field has no brand beside it: its own text and the title are read.
    places: List[Tuple[str, Tuple[str, ...], str, Tuple[str, ...], Tuple[str, ...], Any]] = [
        ("title", title_toks, title_text, brand_toks, title_toks, title_text)]
    if brand_toks:
        places.append(("brand", brand_toks, brand, (), brand_toks + ("|",) + title_toks, brand))
    texts = dict.fromkeys(o for o in (options if isinstance(options, (list, tuple)) else ()) if isinstance(o, str))
    places.extend(("option", _tokens(text), text, brand_toks, title_toks, text) for text in texts)
    places.append(("address", slug_toks, slug, brand_toks, title_toks, None))
    held: Optional[CopyVerdict] = None
    for place, toks, seen, beside, line, text in places:
        outcome, fam = _scan(rules, place, toks, beside, line, text)
        if outcome == "copy":
            return CopyVerdict("copy", fam, place, seen)
        if outcome is not None and held is None:
            held = CopyVerdict(outcome, fam, place, seen)
    gaps = _gaps(title_text)
    labels = _type_labels(rules, title_toks, brand_toks, gaps)
    if labels:
        read = [row[1] for row in places] + [_tokens(k) for k in (kinds if isinstance(kinds, (list, tuple)) else ())]
        if _other_house(rules, slug_toks, brand_toks) or any(_names_oil(rules, toks) for toks in read):
            labels = frozenset()
    for place, toks, seen, _beside, _line, text in places:
        # a decimal size after type is read where the place's own text writes it; the address gets no decimals
        house = brand_toks if place in ("title", "address") else ()
        if _brand_type(rules, toks, house, _decimals(text), labels if place in ("title", "address") else frozenset()):
            return CopyVerdict("copy", "brand_type", place, seen)
    if _maker(rules, title_toks, brand_toks):
        return CopyVerdict("copy", "maker", "title", title_text)
    if _bracket(rules, title_toks, brand_toks, gaps):
        return CopyVerdict("copy", "bracket", "title", title_text)
    for kind in (kinds if isinstance(kinds, (list, tuple)) else ()):
        outcome, fam = _scan(rules, "kind", _tokens(kind), brand_toks, title_toks, kind)
        if outcome == "copy":
            return CopyVerdict("noted", fam, "kind", kind)
        if outcome is not None and held is None:
            held = CopyVerdict(outcome, fam, "kind", kind)
    return held if held is not None else CopyVerdict(None, None, None, None)
