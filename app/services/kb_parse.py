"""CK2b part one: the pure store parser and its store key, KEY_VERSION "k2".

parse_listing(brand, title, variant_text=None, *, variant_count=1, copy_text=None) reads one listing into a
Parsed and never raises. store_product_key(parsed) gives the five-part key
fragrances|house|name core|concentration|audience, or None. store_variant_key(product_key, parsed) adds "|"
and the size. store_key_prefix(parsed) gives fragrances|house|core. key_mode(raw) maps a raw value of the
one switch to "off", "dry" or "apply" and reads nothing itself.

Pure: the standard library and the CK2a cleaner only. No setting is read, no file, no log, no clock, and no
function raises. No module of the live price path is imported: every list below is this module's own frozen
copy, its source named beside it (at the revision of record), so a later edit of the live path moves no key;
once a key is stored, a change of any list or rule is a new KEY_VERSION, applied only with a re-key (the
CK2b-FIX1 and CK2b-F12 rules belong to "k2": no key was stored before them).

The keys the store keeps are version "k3". The store key module beside this one makes them, with the
text tools, the refusals and the copy signal of this one: a change of those moves "k3" keys too. The
dry-run script and the import tool read listings with this module as it is.

The rules, in their order (SPEC_CK2b 3.4 to 3.7):
  K1 the cleaner's key_text; K2 a brand or a title holding an Arabic letter gets no key; K3 Latin accents
  folded; K5 every format character removed; K4 the tokens.
  The house: an alias row by a whole spelling, else the brand's own words. N2 the copy signal, read before
  anything is removed; N1 the house phrases removed; N3 sizes; N4 concentration; N5 audience; N6 pack kind;
  separators dropped; N7 padding words; N8 short words; the core keeps the written order (N9).
  CK2b-FIX1 (still "k2"): K4 reads a comma inside a number before ml, oz or fl as part of the number; N5
  removes an audience word or run only as a suffix; N6 joins the plural tester and sample words to their
  singular; N8 drops only the words of its frozen filler list.
  CK2b-F12 (still "k2"): the house's short run (padding, city and trade words trimmed from the brand's
  ends) leaves the title only at its start or after "by"; N2's own-line and doubt tests read it as a house
  phrase; "replica" or "homage" directly after the house at the title's start, and a maker that is the
  short run (its tail cut) or the house by initials, give no copy signal.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import FrozenSet, Optional, Tuple

from app.services.kb_text_clean import display_text, key_text

KEY_VERSION = "k2"
CATEGORY = "fragrances"
#: a product key's longest form (migration 045, kb core tables, line 136: 14 to 512 characters)
MAX_KEY_LEN = 512
#: the largest size a variant key writes (as today's variant id: None, 0 or above 5000 give "-")
MAX_SIZE_ML = 5000

#: Parsed.reason when a listing gets no key; "fault" is a fault caught by parse_listing's outer guard
REASONS = ("not_text", "placeholder", "non_latin_title", "no_house", "no_core", "fault")
#: the flags of Parsed.review
REVIEW_FLAGS = ("audience_unknown", "concentration_unknown", "concentration_conflict", "size_many", "size_decimal",
                "copy_doubt", "pack_waits", "copy_waits")
PACK_KINDS = ("bottle", "tester", "decant_sample", "set", "refill", "oil", "body")
#: the store's concentration labels (migration 045, line 142); "Parfum Intense" is never made (RULED)
CONCENTRATION_LABELS = ("Extrait", "Parfum Intense", "EDP", "EDT", "EDC", "Eau Fraiche", "Parfum")
#: the placeholder texts (app/services/result_gate.py:61), each as its norm reads it ("n/a" reads "n a")
PLACEHOLDER_TEXTS = frozenset({"", "unknown", "unknown product", "n a", "product", "this product"})

#: the alias houses: the 13 groups of app/services/price_service.py:5292-5314 in their order; the canonical
#: part is the group's words sorted and joined by "+" (today's form, app/services/spec_spine_service.py:206);
#: the spellings are the word runs that name the house, matched only as a whole contiguous run (3.5, HA)
ALIAS_TABLE: Tuple[Tuple[str, Tuple[Tuple[str, ...], ...]], ...] = (
    ("laurent+saint+ysl+yves", (("yves", "saint", "laurent"), ("saint", "laurent"), ("ysl",))),
    ("d&g+dg+dolce+gabbana", (("dolce", "gabbana"), ("dg",))),
    ("gaultier+jean+jpg+paul", (("jean", "paul", "gaultier"), ("gaultier",), ("jpg",))),
    ("calvin+ck+klein", (("calvin", "klein"), ("ck",))),
    ("carolina+ch+herrera", (("carolina", "herrera"), ("ch",))),
    ("jacobs+marc+mj", (("marc", "jacobs"), ("mj",))),
    ("ford+tf+tom", (("tom", "ford"), ("tf",))),
    ("rolf+v&r+viktor+vr", (("viktor", "rolf"), ("vr",))),
    ("christian+dior", (("christian", "dior"), ("dior",))),
    ("gianni+versace", (("gianni", "versace"), ("versace",))),
    ("armani+emporio+giorgio", (("giorgio", "armani"), ("emporio", "armani"), ("armani",))),
    ("lancome+paris", (("lancome", "paris"), ("lancome",))),
    ("blanc+mont+montblanc", (("montblanc",), ("mont", "blanc"))),
)
ALIAS_CANONICALS = frozenset(canonical for canonical, _ in ALIAS_TABLE)

#: N2 (a): the copy words (app/services/price_service.py:540-546 without its condition words, and :568) and
#: the copy phrases of 3.7, each as whole words
COPY_WORDS = frozenset({"replica", "fake", "dupe", "inspired", "knockoff", "imitation", "copy", "lookalike",
                        "homage", "copycat"})
COPY_PHRASES = (("knock", "off"), ("look", "alike"), ("designer", "inspired"), ("impression", "of"),
                ("our", "version", "of"))
#: a copy word that is no copy signal when one of these words stands in the same title (:567)
COPY_WORD_EXCEPTIONS = (("replica", ("margiela",)),)

#: N7: the padding words that leave the core
PADDING_WORDS = frozenset({"for", "the", "and", "with", "natural", "spray", "sprays", "vaporisateur", "vapo",
                           "vaporizer", "atomiser", "atomizer", "new", "perfume", "perfumes", "fragrance",
                           "fragrances", "genuine", "original", "authentic", "brand", "size", "full",
                           "packaging"})
#: CK2b-F12 F2: the city and trade words a stored brand may carry before or after its house name; with the
#: padding words they are trimmed from the brand's two ends to give the house's short run (this module's
#: own frozen list, from no live path)
_HOUSE_TAIL_WORDS = frozenset({"paris", "london", "milano", "milan", "roma", "firenze", "italia", "france",
                               "dubai", "parfum", "parfums", "parfumerie", "perfumery", "profumi", "profumo",
                               "cosmetics", "beauty", "maison", "house", "co", "company", "ltd", "inc",
                               "group"})
_TRIM_WORDS = PADDING_WORDS | _HOUSE_TAIL_WORDS
#: CK2b-F12 F2: one connector word next to a trimmed end of the brand leaves with it
_HOUSE_CONNECTORS = frozenset({"de", "du", "des", "di", "da", "del", "of"})
#: CK2b-F12 F1: the copy words that name a house's own line when the house stands before them at the start
_OWN_LINE_WORDS = frozenset({"replica", "homage"})

_BR = "\x01"   # a bracket edge in a token list
_SEP = "\x02"  # a strong separator in a token list
_MARKS = (_BR, _SEP)

#: K4 (a): "&" between two single letters is deleted; (b) an apostrophe between two word characters is
#: deleted; (c) "." stays only between two digits; (d) to (f) the separators
_AMP_JOIN = re.compile(r"(?<!\w)([^\W\d_])&([^\W\d_])(?!\w)")
_APOSTROPHES = "'\U00002018\U00002019`"
_APOS_INNER = re.compile("(?<=\\w)[" + _APOSTROPHES + "](?=\\w)")
_APOS_ANY = re.compile("[" + _APOSTROPHES + "]")
_DOT = re.compile(r"(?<![0-9])\.|\.(?![0-9])")
#: K4 (g), CK2b-FIX1 F4: a comma between two digits whose number stands directly before ml, oz or fl (glued
#: or after one space) belongs to the number: a decimal comma with one or two digits after it, a thousands
#: comma after one leading digit 1 to 9 with exactly three digits after it; any other comma is a separator
_UNIT_AHEAD = r"(?=\s?(?:ml|oz|fl)(?![a-z0-9]))"
_DECIMAL_COMMA = re.compile(r"(?<![0-9.,])([0-9]{1,6}),([0-9]{1,2})" + _UNIT_AHEAD)
_THOUSANDS_COMMA = re.compile(r"(?<![0-9.,])([1-9]),([0-9]{3})" + _UNIT_AHEAD)
_BRACKETS = "()[]{}"
_STRONG = "\U00002013\U00002014,;|"
_WEAK = ':/+*!?"<>=#'
#: K2: the Arabic blocks (a letter there gives no key; the format characters there are no letters)
_ARABIC_BLOCKS = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
#: the placeholder comparison: every run outside [0-9a-z] and the Arabic block becomes one space
_NORM = re.compile("[^0-9a-z\U00000600-\U000006ff]+")

#: N3: "<number>ml" or "<number>oz" (up to two letters glued before the number are dropped), or the number
#: and the unit as two tokens, or "<number> fl oz"; ounces snapped as today (price_service.py:4164-4184)
_SIZE_GLUED = re.compile(r"^(?:[a-z]{1,2})?([0-9]{1,6}(?:\.[0-9]{1,3})?)(ml|oz)$")
_NUMBER = re.compile(r"^[0-9]{1,6}(?:\.[0-9]{1,3})?$")
_ML_PER_FL_OZ = 29.5735
_STANDARD_SIZES_ML = (5, 10, 15, 30, 50, 75, 100, 125, 150, 200, 250)

#: N4: longest first; each run gives its label and leaves the words of its third part in the core
_CONCENTRATION_RUNS = (
    (("eau", "de", "parfum", "intense"), "EDP", ("intense",)),
    (("extrait", "de", "parfum"), "Extrait", ()),
    (("eau", "de", "parfum"), "EDP", ()),
    (("eau", "de", "perfume"), "EDP", ()),
    (("eau", "de", "toilette"), "EDT", ()),
    (("eau", "de", "cologne"), "EDC", ()),
    (("eau", "fraiche"), "Eau Fraiche", ()),
    (("parfum", "intense"), "Parfum", ("intense",)),
    (("extrait",), "Extrait", ()),
    (("edp",), "EDP", ()),
    (("edt",), "EDT", ()),
    (("edc",), "EDC", ()),
    (("parfum",), "Parfum", ()),
)

#: N5: the audience runs and words (each leaves the core only as a suffix: CK2b-FIX1 F3b, _NOT_NAME below)
_AUDIENCE_RUNS = ((("for", "men"), "men"), (("for", "him"), "men"), (("pour", "homme"), "men"),
                  (("for", "women"), "women"), (("for", "her"), "women"), (("pour", "femme"), "women"),
                  ((_BR, "m", _BR), "men"), ((_BR, "f", _BR), "women"))
_AUDIENCE_WORDS = {"men": "men", "man": "men", "homme": "men", "him": "men", "mens": "men",
                   "women": "women", "woman": "women", "femme": "women", "her": "women", "womens": "women",
                   "ladies": "women", "lady": "women", "unisex": "unisex"}

#: N6: the first rule that applies gives the pack kind, else bottle; the plurals testers, decants, vials,
#: miniatures and minis join their singular (CK2b-FIX1 F5)
_TESTER_WORDS = frozenset({"tester", "testers"})
_SAMPLE_WORDS = frozenset({"sample", "samples", "decant", "decants", "vial", "vials", "miniature",
                           "miniatures", "mini", "minis"})
_PACK_RULES = (
    ("tester", _TESTER_WORDS, ()),
    ("decant_sample", _SAMPLE_WORDS, ()),
    ("set", frozenset({"set", "kit", "coffret", "box"}), (("gift", "set"), ("gift", "box"))),
    ("refill", frozenset({"refill"}), ()),
    ("oil", frozenset({"oil", "attar", "rollon"}), ()),
    ("body", frozenset({"body", "deodorant"}), (("hair", "mist"), ("shower", "gel"))),
)
#: the pack words that leave the core: tester and sample words, plurals included (CK2b-FIX1 F5)
#: (set, gift, box, oil, rollon, refill, body stay)
_PACK_DROP = _TESTER_WORDS | _SAMPLE_WORDS

#: N8: a one- or two-digit token joined with a following "am" or "pm"; today's nine roman numerals stay, kept
#: by membership (app/services/price_service.py:5558-5560, the same nine tokens); these short words stay
#: (and every other short word stays unless it is a filler word: _SHORT_FILLER below, CK2b-FIX1 F3a)
_ONE_OR_TWO_DIGITS = re.compile(r"^[0-9]{1,2}$")
_ROMAN_NUMERALS = frozenset({"ii", "iii", "iv", "vi", "vii", "viii", "ix", "xi", "xii"})
_KEEP_SHORT = frozenset({"de", "du", "la", "le", "di", "no", "of", "al", "el"})
#: N8 (v), CK2b-FIX1 F3a: the filler words, the only one- or two-letter words that leave the core (unless
#: dropping would empty it); this module's own frozen list, from no live path; none is a roman numeral, a
#: kept short word, a padding word, an audience word or a pack word
_SHORT_FILLER = frozenset({"a", "an", "as", "at", "by", "in", "on", "or", "to", "au", "en", "et", "un",
                           "d", "l", "fl", "ml", "oz", "pc", "f", "m", "w", "x", "n", "s"})
#: N5 (CK2b-FIX1 F3b): the tokens that are no name word: the padding words, the filler words, the audience
#: words, "for", "pour" and every word of the pack rules (their word sets and the words of their runs)
_NOT_NAME = (PADDING_WORDS | _SHORT_FILLER | frozenset(_AUDIENCE_WORDS) | frozenset({"for", "pour"})
             | frozenset(word for _kind, words, _runs in _PACK_RULES for word in words)
             | frozenset(word for _kind, _words, runs in _PACK_RULES for run in runs for word in run))
#: CK2b-F12 F1: the words cut from the end of a maker run before the initials test (with a number or a size
#: token): the trim words, every word of the concentration runs and the unit words
_MAKER_TAIL_WORDS = (_TRIM_WORDS
                     | frozenset(word for run, _label, _kept in _CONCENTRATION_RUNS for word in run)
                     | frozenset({"ml", "oz", "fl"}))

#: key_mode: the values that give "dry"
_DRY_WORDS = ("true", "1", "yes", "on")


class Parsed:
    """One listing as parse_listing reads it (a frozen dataclass).

    ok and reason (one of REASONS when ok is false); house_key, the house part of the key; house_display,
    the cleaner's display text of the brand (for part two); line, always None until CK3a (RULED); name_core,
    the core words in their written order; concentration, a label or None, and concentration_source (title,
    variant, none or conflict); audience (men, women, unisex or None); pack_kind (one of PACK_KINDS);
    size_ml and sizes_seen; copy_signal ("words", "maker" or None) and copy_maker; review, a frozenset of
    REVIEW_FLAGS.
    """

    ok: bool = False
    reason: Optional[str] = None
    house_key: Optional[str] = None
    house_display: str = ""
    line: Optional[str] = None
    name_core: Tuple[str, ...] = ()
    concentration: Optional[str] = None
    concentration_source: str = "none"
    audience: Optional[str] = None
    pack_kind: Optional[str] = None
    size_ml: Optional[int] = None
    sizes_seen: Tuple[float, ...] = ()
    copy_signal: Optional[str] = None
    copy_maker: Optional[str] = None
    review: FrozenSet[str] = frozenset()


Parsed = dataclass(frozen=True)(Parsed)


def _not_keyed(reason: str, house_display: str = "") -> Parsed:
    return Parsed(ok=False, reason=reason, house_display=house_display)


def has_arabic_letter(text) -> bool:
    """K2: True when the text holds a letter of an Arabic block (its format characters are no letters)."""
    if not isinstance(text, str):
        return False
    for ch in text:
        cp = ord(ch)
        if cp >= 0x0600 and unicodedata.category(ch)[0] == "L":
            for low, high in _ARABIC_BLOCKS:
                if low <= cp <= high:
                    return True
    return False


def _fold_latin(text: str) -> str:
    """K3: NFD; a combining mark after a Latin base letter dropped; NFC."""
    out = []
    latin = False
    for ch in unicodedata.normalize("NFD", text):
        if unicodedata.category(ch)[0] == "M":
            if not latin:
                out.append(ch)
            continue
        latin = "LATIN" in unicodedata.name(ch, "")
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out))


def _normal(keyed: str) -> str:
    """K3 and K5 on a key text: Latin accents folded, then every format character removed."""
    folded = _fold_latin(keyed)
    return "".join(ch for ch in folded if unicodedata.category(ch) != "Cf")


def _norm(text: str) -> str:
    return _NORM.sub(" ", text.casefold()).strip()


def _is_placeholder(brand_text: str, title_text: str) -> bool:
    """The placeholder rule: the brand, the brand without the word "brand", or the title is a placeholder."""
    words = [w for w in _norm(brand_text).split() if w != "brand"]
    return (_norm(brand_text) in PLACEHOLDER_TEXTS or " ".join(words) in PLACEHOLDER_TEXTS
            or _norm(title_text) in PLACEHOLDER_TEXTS)


def _tokens(text: str) -> list:
    """K4: the words of a normal text, with _BR for a bracket edge and _SEP for a strong separator; a token
    made only of "-" is a strong separator, "-" inside a token splits it, and "roll on" is one word."""
    s = text.replace(_BR, " ").replace(_SEP, " ")
    s = _DECIMAL_COMMA.sub(r"\1.\2", s)
    s = _THOUSANDS_COMMA.sub(r"\1\2", s)
    s = _AMP_JOIN.sub(r"\1\2", s).replace("&", " ")
    s = _APOS_INNER.sub("", s)
    s = _APOS_ANY.sub(" ", s)
    s = _DOT.sub(" ", s)
    for ch in _BRACKETS:
        s = s.replace(ch, " " + _BR + " ")
    for ch in _STRONG:
        s = s.replace(ch, " " + _SEP + " ")
    for ch in _WEAK:
        s = s.replace(ch, " ")
    words = []
    for raw in s.split():
        if raw in _MARKS:
            words.append(raw)
        elif set(raw) == {"-"}:
            words.append(_SEP)
        else:
            words.extend(part for part in raw.split("-") if part)
    out = []
    i = 0
    while i < len(words):
        if words[i] == "roll" and i + 1 < len(words) and words[i + 1] == "on":
            out.append("rollon")
            i += 2
            continue
        out.append(words[i])
        i += 1
    return out


def _find(tokens, run) -> int:
    """The first index where the run stands in the tokens as a contiguous run, or -1."""
    n = len(run)
    for i in range(0, len(tokens) - n + 1):
        if tuple(tokens[i:i + n]) == run:
            return i
    return -1


def _holds_any(tokens, runs) -> bool:
    return any(run and _find(tokens, run) >= 0 for run in runs)


def brand_words(brand) -> Tuple[str, ...]:
    """The brand's house words (K1 to K5 and K4, separators left out); () for a value that is not a str."""
    if not isinstance(brand, str):
        return ()
    return tuple(w for w in _tokens(_normal(key_text(brand))) if w not in _MARKS)


def _house(words):
    """3.5: (house part, phrases) of the house words; the phrases are longest first."""
    own = tuple(words)
    for canonical, spellings in ALIAS_TABLE:
        if _holds_any(words, spellings):
            phrases = sorted(set(spellings) | {own}, key=lambda run: (-len(run), run))
            return canonical, tuple(phrases)
    return "+".join(sorted(set(words))), (own,)


def _short_run(words):
    """CK2b-F12 F2: the brand's words with padding, city and trade words trimmed from both ends, and one
    connector word next to a trimmed end, or None when that leaves nothing, the whole run, or fewer than
    three letters."""
    start, end = 0, len(words)
    while start < end and words[start] in _TRIM_WORDS:
        start += 1
    if 0 < start < end and words[start] in _HOUSE_CONNECTORS:
        start += 1
    while end > start and words[end - 1] in _TRIM_WORDS:
        end -= 1
    if start < end < len(words) and words[end - 1] in _HOUSE_CONNECTORS:
        end -= 1
    run = tuple(words[start:end])
    if not run or len(run) == len(words) or len("".join(run)) < 3:
        return None
    return run


def _after_house(tokens, index, phrases) -> bool:
    """CK2b-F12 F1: the tokens before index, marks aside, are exactly one house phrase (the house names its
    own line at the title's start)."""
    before = tuple(t for t in tokens[:index] if t not in _MARKS)
    return any(run and before == run for run in phrases)


def _maker_name(maker):
    """CK2b-F12 F1: the maker words without the trim, concentration, unit, number and size words at its
    end."""
    end = len(maker)
    while end and (maker[end - 1] in _MAKER_TAIL_WORDS or _NUMBER.match(maker[end - 1])
                   or _SIZE_GLUED.match(maker[end - 1])):
        end -= 1
    return maker[:end]


def _same_house(maker, house_words) -> bool:
    """CK2b-F12 F1: the maker's name and the house name each other by initials: with the trim words left
    out on both sides, one side is one word of two to four letters, the other two or more words whose first
    letters spell it."""
    name = _maker_name(maker)
    for one, many in ((house_words, name), (name, house_words)):
        one = [w for w in one if w not in _TRIM_WORDS]
        many = [w for w in many if w not in _TRIM_WORDS]
        if len(one) == 1 and 2 <= len(one[0]) <= 4 and len(many) >= 2:
            if "".join(w[0] for w in many) == one[0]:
                return True
    return False


def _copy_signal(tokens, phrases, house_words, short=None):
    """N2 (3.7): (signal, maker, doubt). "words" for a copy word or phrase, unless the word is an own-line
    word and every place of it follows the house at the title's start (CK2b-F12); "maker" for a "by" directly
    after a strong separator whose maker words (up to the next bracket, strong separator, "by" or the end)
    hold no house phrase (the whole run or an alias spelling), are not the house's short run once the maker's
    tail is cut, and are not the house by initials (CK2b-F12); doubt for such a "by" elsewhere in a title that
    names the house. The own-line and doubt tests read the short run as a house phrase."""
    named = phrases + ((short,) if short else ())
    present = set(tokens)
    exceptions = dict(COPY_WORD_EXCEPTIONS)
    for word in COPY_WORDS:
        if word in present and not any(other in present for other in exceptions.get(word, ())):
            if word in _OWN_LINE_WORDS and all(_after_house(tokens, i, named)
                                               for i, token in enumerate(tokens) if token == word):
                continue
            return "words", None, False
    if _holds_any(tokens, COPY_PHRASES):
        return "words", None, False
    doubt = False
    held = None
    for i, token in enumerate(tokens):
        if token != "by":
            continue
        maker = []
        j = i + 1
        while j < len(tokens) and tokens[j] not in _MARKS and tokens[j] != "by":
            maker.append(tokens[j])
            j += 1
        if (not maker or _holds_any(maker, phrases) or (short and tuple(_maker_name(maker)) == short)
                or _same_house(maker, house_words)):
            continue
        if i > 0 and tokens[i - 1] == _SEP:
            return "maker", " ".join(maker), False
        if held is None:
            held = _holds_any(tokens, named)
        doubt = doubt or held
    return None, None, doubt


def _drop_house(tokens, phrases, short=None):
    """N1: every contiguous run equal to a house phrase removed, with a "by" directly before it. CK2b-F12 F2:
    the house's short run is removed only where a house name stands: at the title's start (marks aside) or
    directly after "by"."""
    out = []
    solid = 0   # the kept tokens that are no marks
    i = 0
    while i < len(tokens):
        hit = None
        for run in phrases:
            if run and tuple(tokens[i:i + len(run)]) == run:
                hit = run
                break
        if hit is None and short and tuple(tokens[i:i + len(short)]) == short:
            if not solid or out[-1] == "by":
                hit = short
        if hit is not None:
            if out and out[-1] == "by":
                out.pop()
                solid -= 1
            i += len(hit)
            continue
        out.append(tokens[i])
        if tokens[i] not in _MARKS:
            solid += 1
        i += 1
    return out


def _snap(ml: float) -> int:
    nearest = min(_STANDARD_SIZES_ML, key=lambda s: abs(s - ml))
    if abs(nearest - ml) <= 0.12 * ml:
        return nearest
    return int(round(ml))


def _sizes(tokens):
    """N3: (the tokens without their size tokens, the sizes found in ml)."""
    out, found = [], []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        glued = _SIZE_GLUED.match(token)
        if glued:
            value = float(glued.group(1))
            found.append(value if glued.group(2) == "ml" else float(_snap(value * _ML_PER_FL_OZ)))
            i += 1
            continue
        if _NUMBER.match(token) and i + 1 < len(tokens) and tokens[i + 1] in ("ml", "oz"):
            value = float(token)
            found.append(value if tokens[i + 1] == "ml" else float(_snap(value * _ML_PER_FL_OZ)))
            i += 2
            continue
        if _NUMBER.match(token) and i + 2 < len(tokens) and tokens[i + 1] == "fl" and tokens[i + 2] == "oz":
            found.append(float(_snap(float(token) * _ML_PER_FL_OZ)))
            i += 3
            continue
        out.append(token)
        i += 1
    return out, found


def _pick_size(found):
    """N3: (size_ml, sizes_seen, review flag): one size gives it; a decimal or two sizes give None."""
    distinct = sorted(set(found))
    if not distinct:
        return None, (), None
    seen = tuple(int(v) if v == int(v) else v for v in distinct)
    if len(distinct) > 1:
        return None, seen, "size_many"
    value = distinct[0]
    if value != int(value):
        return None, seen, "size_decimal"
    return int(value), seen, None


def _concentration(tokens):
    """N4: (the tokens with the concentration runs cut, the labels found); "le parfum" stays as name words."""
    out, labels = [], []
    i = 0
    while i < len(tokens):
        if tokens[i:i + 2] == ["le", "parfum"]:
            out += ["le", "parfum"]
            i += 2
            continue
        hit = None
        for run, label, left in _CONCENTRATION_RUNS:
            if tuple(tokens[i:i + len(run)]) == run:
                hit = (run, label, left)
                break
        if hit is not None:
            labels.append(hit[1])
            out.extend(hit[2])
            i += len(hit[0])
            continue
        out.append(tokens[i])
        i += 1
    return out, labels


def _name_word_follows(tokens, j) -> bool:
    """N5 (CK2b-FIX1 F3b): True when a name word (a token outside _NOT_NAME) stands at j or after it before
    the next mark; False at a mark or at the end."""
    while j < len(tokens):
        if tokens[j] in _MARKS:
            return False
        if tokens[j] not in _NOT_NAME:
            return True
        j += 1
    return False


def _audience(tokens):
    """N5: (the tokens, the audience or None); its words leave the core unless the core 3.6 ends with would
    be empty. CK2b-FIX1 F3b: an audience word or run leaves only as a suffix; when a name word follows it
    before the next mark, it stays in place, a run cut to its words other than the bracket mark, "for" and
    "pour". The emptiness test leaves out the marks, the padding words (N7) and the tester and sample words
    (N6); when it finds nothing, every token stays in place with each audience run cut to its words other
    than the bracket mark, "for" and "pour", so that N6 still sees a tester or sample word."""
    out, seen, fallback = [], set(), []
    i = 0
    while i < len(tokens):
        hit = None
        for run, who in _AUDIENCE_RUNS:
            if tuple(tokens[i:i + len(run)]) == run:
                hit = (run, who)
                break
        if hit is not None:
            seen.add(hit[1])
            words = [t for t in hit[0] if t not in (_BR, "for", "pour")]
            fallback.extend(words)
            if _name_word_follows(tokens, i + len(hit[0])):
                out.extend(words)
            i += len(hit[0])
            continue
        if tokens[i] in _AUDIENCE_WORDS:
            seen.add(_AUDIENCE_WORDS[tokens[i]])
            fallback.append(tokens[i])
            if _name_word_follows(tokens, i + 1):
                out.append(tokens[i])
            i += 1
            continue
        out.append(tokens[i])
        fallback.append(tokens[i])
        i += 1
    if not seen:
        return tokens, None
    audience = "unisex" if ("unisex" in seen or {"men", "women"} <= seen) else next(iter(seen))
    if not [t for t in out if t not in _MARKS and t not in PADDING_WORDS and t not in _PACK_DROP]:
        return fallback, audience
    return out, audience


def _pack(tokens):
    """N6: (the tokens without tester and sample words, the pack kind)."""
    present = set(tokens)
    kind = "bottle"
    for name, words, runs in _PACK_RULES:
        if present & words or _holds_any(tokens, runs):
            kind = name
            break
    return [t for t in tokens if t not in _PACK_DROP], kind


def _short_words(tokens):
    """N8: joins, then every token of the frozen filler list (CK2b-FIX1 F3a) dropped unless it is one of
    today's roman numerals or a kept short word, and unless dropping would empty the core; every other
    token stays."""
    joined = []
    i = 0
    while i < len(tokens):
        if _ONE_OR_TWO_DIGITS.match(tokens[i]) and i + 1 < len(tokens) and tokens[i + 1] in ("am", "pm"):
            joined.append(tokens[i] + tokens[i + 1])
            i += 2
            continue
        joined.append(tokens[i])
        i += 1
    kept = [t for t in joined
            if t not in _SHORT_FILLER or t in _ROMAN_NUMERALS or t in _KEEP_SHORT]
    return kept if kept else joined


def _parse(brand, title, variant_text, variant_count, copy_text) -> Parsed:
    if not isinstance(brand, str) or not isinstance(title, str):
        return _not_keyed("not_text")
    shown = display_text(brand)
    # K1, then K3 and K5
    brand_key, title_key = key_text(brand), key_text(title)
    brand_text, title_text = _normal(brand_key), _normal(title_key)
    if _is_placeholder(brand_text, title_text):
        return _not_keyed("placeholder", shown)
    # K2
    if has_arabic_letter(brand_key) or has_arabic_letter(title_key):
        return _not_keyed("non_latin_title", shown)
    # K4 and the house (3.5)
    brand_toks = _tokens(brand_text)
    words = [w for w in brand_toks if w not in _MARKS]
    if not words:
        return _not_keyed("no_house", shown)
    house_key, phrases = _house(words)
    short = _short_run(words)
    title_toks = _tokens(title_text)
    variant_toks = _tokens(_normal(key_text(variant_text))) if isinstance(variant_text, str) else None
    copy_toks = _tokens(_normal(key_text(copy_text))) if isinstance(copy_text, str) else None
    # N2 on the title and on copy_text, before anything is removed
    signal, maker, doubt = _copy_signal(title_toks, phrases, words, short)
    if copy_toks is not None:
        signal2, maker2, doubt2 = _copy_signal(copy_toks, phrases, words, short)
        if signal is None and signal2 is not None:
            signal, maker = signal2, maker2
        doubt = doubt or doubt2
    # N1
    title_toks = _drop_house(title_toks, phrases, short)
    # N3: the variant text when it gives a size, else the title only for a one-variant listing
    title_toks, title_sizes = _sizes(title_toks)
    variant_sizes = _sizes(variant_toks)[1] if variant_toks is not None else []
    one_variant = variant_count == 1 and not isinstance(variant_count, bool)
    size_ml, sizes_seen, size_note = _pick_size(variant_sizes or (title_sizes if one_variant else []))
    # N4 on the title (house removed) and the variant text, never on the brand
    title_toks, title_labels = _concentration(title_toks)
    variant_labels = _concentration(variant_toks)[1] if variant_toks is not None else []
    labels = set(title_labels) | set(variant_labels)
    if not labels:
        concentration, source = None, "none"
    elif len(labels) > 1:
        concentration, source = None, "conflict"
    else:
        concentration, source = next(iter(labels)), ("title" if title_labels else "variant")
    # N5, N6, the separators dropped, N7, N8
    title_toks, audience = _audience(title_toks)
    title_toks, pack_kind = _pack(title_toks)
    tokens = [t for t in title_toks if t not in _MARKS]
    tokens = [t for t in tokens if t not in PADDING_WORDS]
    tokens = _short_words(tokens)
    if not tokens:
        return _not_keyed("no_core", shown)
    # N9: the written order
    core = tuple(tokens)
    review = set()
    if audience is None:
        review.add("audience_unknown")
    if source == "none":
        review.add("concentration_unknown")
    elif source == "conflict":
        review.add("concentration_conflict")
    if size_note is not None:
        review.add(size_note)
    if doubt and signal is None:
        review.add("copy_doubt")
    if pack_kind in ("tester", "decant_sample"):
        review.add("pack_waits")
    if signal is not None:
        review.add("copy_waits")
    return Parsed(ok=True, reason=None, house_key=house_key, house_display=shown, line=None, name_core=core,
                  concentration=concentration, concentration_source=source, audience=audience,
                  pack_kind=pack_kind, size_ml=size_ml, sizes_seen=sizes_seen, copy_signal=signal,
                  copy_maker=maker, review=frozenset(review))


def parse_listing(brand, title, variant_text=None, *, variant_count=1, copy_text=None) -> Parsed:
    """One listing read by the rules of 3.4 to 3.7 into a Parsed. Never raises: a brand or title that is not
    a str gives reason not_text, and a fault inside gives ok false with reason fault."""
    try:
        return _parse(brand, title, variant_text, variant_count, copy_text)
    except Exception:  # noqa: BLE001 -- parse_listing never raises (r20)
        return _not_keyed("fault")


def store_product_key(parsed: Parsed) -> Optional[str]:
    """The five-part store key fragrances|house|name core|concentration|audience, or None: not a Parsed, not
    ok, a copy (V4), or more than 512 characters. Pure: it reads no switch and no setting, only the Parsed
    it is given (J2); an unstated concentration or audience is "-"."""
    if not isinstance(parsed, Parsed) or not parsed.ok or parsed.copy_signal is not None:
        return None
    concentration = parsed.concentration or "-"
    audience = parsed.audience or "-"
    try:
        key = "|".join((CATEGORY, parsed.house_key, "-".join(parsed.name_core), concentration, audience))
    except TypeError:
        return None
    return key if len(key) <= MAX_KEY_LEN else None


def store_variant_key(product_key: Optional[str], parsed: Parsed) -> Optional[str]:
    """product_key + "|" + the size as today's variant id writes it (None, 0 or above 5000 give "-"), or None:
    no product key, not a Parsed, not ok, a copy (V4), a tester or a sample (V3), or a size that is a bool,
    not an int or negative."""
    if not isinstance(product_key, str) or not isinstance(parsed, Parsed) or not parsed.ok:
        return None
    if parsed.copy_signal is not None or parsed.pack_kind in ("tester", "decant_sample"):
        return None
    value = parsed.size_ml
    if value is None:
        size = "-"
    elif isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    elif value == 0 or value > MAX_SIZE_ML:
        size = "-"
    else:
        size = str(value)
    return product_key + "|" + size


def store_key_prefix(parsed: Parsed) -> Optional[str]:
    """fragrances|house|core, for the serve lookup of SV1 (no line part until CK3a), or None."""
    if not isinstance(parsed, Parsed) or not parsed.ok or parsed.copy_signal is not None:
        return None
    try:
        return "|".join((CATEGORY, parsed.house_key, "-".join(parsed.name_core)))
    except TypeError:
        return None


def key_mode(raw: Optional[str]) -> str:
    """The ruled table of the one switch on a raw value, character for character the jobs' mode helper:
    None gives "off"; the value is stripped and lower-cased; the exact word apply gives "apply"; true, 1,
    yes and on give "dry"; anything else gives "off". It reads nothing itself."""
    if not isinstance(raw, str):
        return "off"
    value = raw.strip().lower()
    if value == "apply":
        return "apply"
    if value in _DRY_WORDS:
        return "dry"
    return "off"
