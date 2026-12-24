"""CK2b-K3: the store key of a perfume listing, KEY_VERSION "k3".

    fragrances | house | name | strength or - | gender or - | kind of pack

parse_listing(brand, title) reads one listing into a Parsed and never raises.
store_product_key gives its key or None, store_key_prefix the key's first three parts.
Everything comes from the two texts; what the title does not say is written "-".

Pure: no setting, file, network, log or clock. The text tools and the copy signal are
those of kb_parse, the parser of "k2", which its other callers keep using as it is.

The rules, in their order:
  1. A text over MAX_TEXT_LEN characters is not read (it gives no key: too long). Then
     come kb_parse's own refusals: no text, a placeholder, Arabic letters, no house.
  2. The words are small letters and digits without accents; brackets, bars and plus
     signs stay as marks between them. Shop shorthand is written out (_REWRITTEN).
  3. The house is the brand's words by rule 2, written together and folded by the
     reviewed rows of _HOUSES only: an unknown spelling is a house of its own.
  4. The names of the house leave the title wherever they stand, "d'House" too, and so
     does its line of _LINES. A title that holds one and starts with a shop's
     "Exclusive" loses that word as well.
  5. Strength, gender and kind of pack are read from what is left. Two strengths are
     "mixed". "A masculine scent" in a shop's description states no gender, "for men"
     does. The kind is bottle unless the title says tester, set, sample, refill or
     several of one (multi).
  6. The name is the rest in the title's order, written together. Sizes, the words of
     strength and gender, plain shop words (_DROPPED) and a shop's description behind
     the strength or the size leave it. Numbers, single letters, other goods (hair mist,
     oil, candle) and words such as "coffret" or "miniature" stay. "Man Intense": a
     gender word in front of one other word stays too. A gift set carries the
     millilitres of its parts, a pack or set of several carries xN.
  7. No name left, or one general word ("oud") with neither strength nor gender,
     gives no key (no_core).

Two equal keys with a "-" in them do not yet prove one product: whoever joins rows by
the key decides that with the other keys of the same prefix in view.

Frozen: a stored key is compared with keys made later. Every change that moves a key,
in this file or in what it uses of kb_parse and kb_text_clean, needs a new KEY_VERSION
and a new run of scripts/kb_key_backfill.py. tests/test_ck2b_k3_key.py pins the keys.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import AbstractSet, Dict, List, Optional, Tuple

from app.services import kb_parse
from app.services.kb_text_clean import key_text

KEY_VERSION = "k3"
CATEGORY = "fragrances"
#: migration 058: a key and its prefix have 14 to 512 characters
MAX_KEY_LEN = 512
#: a longer brand or title is not read
MAX_TEXT_LEN = 512
#: the reasons of a listing without a key: migration 058's words
REASONS = kb_parse.REASONS

#: Rule 3: each house with its other spellings, letters and digits only. A row joins two
#: spellings of ONE house: never a line or a sub-brand to its group. It is not the
#: reader's list (data/feed_walker_brand_spellings.json): that one decides how a shop's
#: brand text is stored and grows on its own; a row added here moves stored keys. The
#: tests hold the two together.
_HOUSES: Dict[str, Tuple[str, ...]] = {
    "4711": ("no4711",),
    "abercrombiefitch": ("abercrombieandfitch", "af"),
    "afnan": ("afnanperfumes",),
    "aigner": ("etienneaigner",),
    "ajmal": ("ajmalbahrain", "ajmalksa", "ajmalperfumes"),
    "arabiyat": ("arabiyatprestige",),
    "armaf": ("armafperfumes",),
    "asgharali": ("asgharalibahrain",),
    "benetton": ("unitedcolorsodbenetton", "unitedcolorsofbenetton"),
    "bondno9": ("bond9newyork",),
    "calvinklein": ("ck",),
    "carolinaherrera": ("carolinahererra",),
    "dior": ("christiandior",),
    "dolcegabbana": ("dg", "dolceandgabbana", "dolcegabbanadg"),
    "dunhill": ("alfreddunhill",),
    "essentialparfums": ("essentialparfum", "essentialperfumes"),
    "esteelauder": ("estee",),
    "etatlibredorange": ("etatlibre",),
    "ferragamo": ("salvatoreferragamo",),
    "floris": ("florislondon",),
    "geoffreybeene": ("geoffreybenne",),
    "giorgioarmani": ("armani", "armanibeauty"),
    "goldfieldbanks": ("goldfieldbanksaustralia",),
    "goutal": ("goutalparis",),
    "gres": ("parfumsgres",),
    "hfc": ("hfcparis",),
    "houbigant": ("houbigantparis",),
    "hugoboss": ("boss",),
    "jacquesbogart": ("jaquesbogart",),
    "jeanpaulgaultier": ("gaultier", "johnpaulgaultier", "jpg"),
    "jesusdelpozo": ("jdelpozo",),
    "khadlaj": ("khadlajperfumes",),
    "kilian": ("bykilian",),
    "korloff": ("korloffparis",),
    "lancome": ("lancomeparis",),
    "lanvin": ("lanvinparis",),
    "laurabiagiotti": ("laurabiaggiotti",),
    "liquidesimaginaires": ("lesliquidesimaginaires",),
    "lolitalempicka": ("lolita",),
    "lorchestreparfum": ("lorchestre",),
    "maisonalhambra": ("maisonalambra",),
    "memo": ("memoparis",),
    "mercedesbenz": ("mercedesbnez", "mercedezbenz"),
    "montblanc": ("montblac",),
    "mugler": ("thierrymugler",),
    "myperfumes": ("myperfume",),
    "naseem": ("naseemperfume", "naseemperfumeindia"),
    "parfumsdemarly": ("marly",),
    "rabanne": ("pacorabanne",),
    "rogergallet": ("rogerandgallet",),
    "roja": ("rojaparfums",),
    "scherrer": ("jeanlouisscherrer",),
    "swissarabian": (
        "swissarabianglobal",
        "swissarabianksa",
        "swissarabianoman",
        "swissarabianuae",
    ),
    "thewoodscollection": ("thewoods",),
    "thomaskosmala": ("thomaskosmalaparis",),
    "ungaro": ("emanuelungaro",),
    "uniqueeluxury": ("uniqueluxury",),
    "vancleefarpels": ("vancleef", "vancleefandarpels"),
    "versace": ("gianniversace",),
    "viktorrolf": ("victorrolf", "viktorandrolf", "vr"),
    "yvessaintlaurent": ("saintlaurent", "ysl", "yslyvessaintlaurent"),
    "zadigvoltaire": ("zadig",),
}
_HOUSE_OF = {other: house for house, others in _HOUSES.items() for other in others}
#: Rule 4: a line that shops also write without its house in front. It leaves the titles
#: of that house only, and as a brand it is no spelling of the house.
_LINES = {"arabiyat": ("prestige",)}

#: Rule 2: "(" and ")" for any bracket, "|" for a dash between words, a bar, a comma or
#: a semicolon, "+" as it is. A letter without a plain form stays as it is.
_MARKS = frozenset("()|+")
_APOSTROPHE = re.compile("['`\u2018\u2019]")
_BAR = re.compile("[\u2013\u2014,;]|(?<=\\s)-+(?=\\s)")
_OTHER_SIGN = re.compile(r"(?:[^\w.()|+]|_)+")
_MARK = re.compile(r"([()|+])")
#: on the plain words: shop shorthand and phrases that must be read as one word
_REWRITTEN = (
    # "women100ml" and "v100ml": the size is a word of its own
    (re.compile(r"(?<=[a-z])(?=\d{1,4}(?:\.\d{1,2})? ?ml\b)"), " "),
    # "e.d.p.", without its dots by now
    (re.compile(r"\be d (?=[ptc]\b)"), "ed"),
    # so is the strength: "parfumfor men", "edtoud" (but not "edtion"),
    # "oudeau de parfum", "oudedp", "no5edp"
    (re.compile(r"\b(parfum(?=for\b|natural\b)|ed[pt](?!ion)(?=[a-z]{2}))"), r"\1 "),
    (re.compile(r"(?<=[a-z]{2}|.\d)(?=eau de (?:parf|toil)|ed[pt]\b)"), " "),
    # "edp v 75ml", "edt ns 50ml": a spray code between the strength and the size
    (re.compile(r"\b(ed[ptc]|extrait|parfum|toilette) (?:v|n?s|ts)(?= \d)"), r"\1"),
    # "tester without cap", "(new packaging)": the pack, not the perfume
    (re.compile(r"\b(?:with|without|w|w o) cap\b|\b(?:new )?pack(?:ag)?ing\b"), " "),
    (re.compile(r"\bp (?=(?:homme|femme)s?\b)"), "pour "),
    (re.compile(r"\bg (?:s|set)\b|\bgset\b"), "gift set"),
    (re.compile(r"\bnatural (?=spray\b|vapo)|(?<=\bspray) natural\b"), ""),
    (re.compile(r"\bl (?=hommes?\b)"), "l"),
    # a perfume called "Le Parfum" does not state its strength
    (re.compile(r"\ble parfum\b"), "leparfum"),
)

#: Rule 5, strength: the labels of kb_parse. A bare "parfum" is one too, but
#: not beside "extrait".
_STRENGTHS = tuple(
    (label, re.compile(r"\b(?:" + words + r")\b"))
    for label, words in (
        ("EDP", r"(?:l ?)?(?:e(?:au|ue) d[eiu] p[ae]rf?um[es]?|eau parfum)|l?edpv?"),
        ("EDT", r"(?:l ?)?eau de toil*et+e?|l?edtv?"),
        ("EDC", r"eau de cologne|edc"),
        ("Extrait", "extrait"),
    )
)
_PARFUM = re.compile(r"\bparfum\b")

#: Rule 5, gender: these words state it and leave the name ...
_MEN = frozenset("men man mens homme hommes him gents uomo herren".split())
_WOMEN = frozenset("women woman womens femme femmes her ladies donna damen".split())
#: ... these state it and stay: they are part of many a name. In a shop's description
#: ("a masculine scent") they state nothing.
_MEN_NAMED = frozenset("lhomme gentleman gentlemen male masculine masculin lui".split())
_WOMEN_NAMED = frozenset("lady female feminine feminin elle".split())
_LETTER = re.compile(r"\( ([mwfu]) \)")
#: Rule 6: in front of one other word these are part of the name ("Man Intense" is not
#: "Intense for Men"). In front of more words shops write them in either place. The
#: other words of _MEN and _WOMEN ("Men's", "Ladies") are a shop's word there too.
_LEADING = frozenset(
    "man homme hommes him uomo herren woman femme femmes her donna damen".split()
)

#: Rule 5, kind of pack
_TESTER = re.compile(r"\btester\b")
_SAMPLE = re.compile(r"\b(?:vials?|samples?|decants?|minis?|miniatures?)\b")
_SET = re.compile(
    r"\b(?:gift|giftset|coffret|sets?|kit|duo|trio)\b"
    r"|(?:ml|oz) \+|\+ \d+(?:\.\d+)? ?(?:ml|(?:fl )?oz)\b"
    r"|[a-z)] \+ "  # "perfume + oil", not "spf 50 + ..."
)
_REFILL = re.compile(r"\b(?:refill|refil)\b")
_COUNT = re.compile(
    r"\b(?:pack|set) of (\d{1,2})\b|\b(\d{1,2}) ?(?:packs?(?! of\b)|pcs?|pieces?)\b"
)
#: Rule 6: sizes, grams (they stay as a word: grams are no size of a variant), words
_ML = re.compile(r"\b(\d{1,4}(?:\.\d{1,2})?) ?(?:ml)+\b")
_OZ = re.compile(r"\b\d{1,4}(?:\.\d{1,2})? ?(?:fl )?oz\b")
_GRAMS = re.compile(r"\b(\d{1,4}(?:\.\d{1,2})?) ?(?:gr|gms?|grms?|grams?)\b")
_DROPPED = (
    _MEN
    | _WOMEN
    | frozenset(
        "unisex pour for the and by de spray sp spy vapo vaporisateur parfum parfums"
        " perfume perfumes fragrance fragrances refillable refill refil pack tester"
        " sample set sets gift giftset".split()
    )
)
#: a bar after the strength or the size with one of these words behind it starts a
#: shop's description
_ADVERT = re.compile(r"\b(?:perfume|fragrance|scent|luxury|oriental|long lasting)\b")

#: Rule 7
_GENERAL = frozenset(
    "oud oudh aoud musk amber rose vanilla saffron sandal sandalwood jasmine leather"
    " white black gold silver red blue bakhoor dehn attar cologne".split()
)


@dataclass(frozen=True)
class Parsed:
    """One listing as parse_listing reads it. ok is False with a reason of REASONS;
    too_long stands for a text that was not read. A part the title does not state is
    None."""

    ok: bool = False
    reason: Optional[str] = None
    too_long: bool = False
    house: str = ""
    name: str = ""
    strength: Optional[str] = None
    gender: Optional[str] = None
    pack_kind: str = "bottle"
    copy_signal: Optional[str] = None


def _plain(text: str) -> str:
    """Rule 2: words and marks, one space between them."""
    s = kb_parse._normal(key_text(text))
    s = kb_parse._DECIMAL_COMMA.sub(r"\1.\2", s)
    s = kb_parse._THOUSANDS_COMMA.sub(r"\1\2", s)
    s = kb_parse._DOT.sub(" ", _APOSTROPHE.sub("", s))
    s = _BAR.sub("|", s.translate(str.maketrans("[{]}", "(())")))
    s = " ".join(_MARK.sub(r" \1 ", _OTHER_SIGN.sub(" ", s)).split())
    for pattern, instead in _REWRITTEN:
        s = pattern.sub(instead, s)
    return " ".join(s.split())


def _words(text: str) -> List[str]:
    return [word for word in text.split() if word not in _MARKS]


def _without_names(text: str, names: AbstractSet[str]) -> str:
    """Rule 4. A name may be several words, with marks between them: "test - house"."""
    longest = max(map(len, names))
    tokens = text.split()
    kept = []
    start = 0
    while start < len(tokens):
        run, end = "", start
        for at in range(start, len(tokens)):
            if run and tokens[at] in _MARKS:
                continue
            run += tokens[at].replace(".", "")
            if len(run) > longest:
                break
            if run in names:
                end = at + 1
        if end == start:
            kept.append(tokens[start])
            end += 1
        start = end
    if len(kept) < len(tokens) and kept[:1] == tokens[:1] == ["exclusive"]:
        kept = kept[1:]
    return " ".join(kept)


def _strength(text: str) -> Optional[str]:
    found = []
    for label, pattern in _STRENGTHS:
        text, count = pattern.subn(" ", text)
        if count:
            found.append(label)
    if found != ["Extrait"] and _PARFUM.search(text):
        found.append("Parfum")
    return "mixed" if len(found) > 1 else (found[0] if found else None)


def _gender(text: str) -> Tuple[Optional[str], str]:
    """The gender the text states, and the text without the letter that states it."""
    words, named = set(text.split()), set(_without_advert(text).split())
    letters = set(_LETTER.findall(text))
    text = " ".join(_LETTER.sub(" ", text).split())
    men = bool(words & _MEN or named & _MEN_NAMED or "m" in letters)
    women = bool(words & _WOMEN or named & _WOMEN_NAMED or letters & {"w", "f"})
    if "unisex" in words or "u" in letters or (men and women):
        return "unisex", text
    return ("men" if men else "women" if women else None), text


def _pack_kind(text: str, count: int) -> str:
    if _TESTER.search(text):
        return "tester"
    if _SET.search(text):
        return "set"
    if _SAMPLE.search(text):
        return "sample"
    if _REFILL.search(text):
        return "refill"
    return "multi" if count > 1 else "bottle"


def _without_advert(text: str) -> str:
    """The title without a shop's description. Only the name is cut: a gift set or a
    second strength named behind the bar still counts."""
    for bar in re.finditer(r"\|", text):
        head, tail = text[: bar.start()], text[bar.end() :]
        if (_strength(head) or _ML.search(head)) and _ADVERT.search(tail):
            return head
    return text


def _name_words(text: str) -> List[str]:
    """Rule 6 on the title without the house, the gender letter and the count."""
    text = _without_advert(text)
    for _label, pattern in _STRENGTHS:
        text = pattern.sub(" ", text)
    text = _GRAMS.sub(r" \1g ", _OZ.sub(" ", _ML.sub(" ", text)))
    words = _words(text)
    named = ["1" if word == "one" else word for word in words if word not in _DROPPED]
    if len(named) == 1 and words[0] in _LEADING:
        return [words[0]] + named
    # "Pour Homme", "Her": the gender word is the whole name
    return named or [word for word in words if word in _MEN | _WOMEN][:1]


def _parse(brand, title) -> Parsed:
    if not isinstance(brand, str) or not isinstance(title, str):
        return Parsed(reason="not_text")
    if max(len(brand), len(title)) > MAX_TEXT_LEN:
        return Parsed(ok=True, too_long=True)
    by_k2 = kb_parse.parse_listing(brand, title)
    if not by_k2.ok and by_k2.reason != "no_core":
        return Parsed(reason=by_k2.reason)
    written = "".join(_words(_plain(brand))).replace(".", "")
    if not written:
        return Parsed(reason="no_house")
    house = _HOUSE_OF.get(written, written)
    names = {house, *_HOUSES.get(house, ()), *_LINES.get(house, ())}
    # "d'Ember" names the house Ember
    text = _without_names(_plain(title), names | {"d" + name for name in names})

    strength = _strength(text)
    gender, text = _gender(text)
    counted = _COUNT.search(text)
    count = int(counted.group(1) or counted.group(2)) if counted else 1
    kind = _pack_kind(text, count)
    if counted:
        text = text[: counted.start()] + text[counted.end() :]

    name = _name_words(text)
    if not name or (
        len(name) == 1 and name[0] in _GENERAL and not (strength or gender)
    ):
        return Parsed(reason="no_core")
    if kind == "set":
        parts = sorted((float(ml) for ml in _ML.findall(text)), reverse=True)
        name += ["s" + "+".join("%g" % ml for ml in parts)] if parts else []
    if count > 1:
        name.append("x%d" % count)
    return Parsed(
        ok=True,
        house=house,
        name="".join(name),
        strength=strength,
        gender=gender,
        pack_kind=kind,
        copy_signal=by_k2.copy_signal,
    )


def parse_listing(brand, title) -> Parsed:
    """One listing by the rules above. Never raises: a fault gives the reason fault."""
    try:
        return _parse(brand, title)
    except Exception:  # noqa: BLE001 -- one bad listing must not stop a run
        return Parsed(reason="fault")


def _key_parts(parsed: Parsed) -> Optional[Tuple[str, ...]]:
    """The six parts, or None: a refusal, a copy, or a text or key that is too long."""
    if not parsed.ok or parsed.too_long or parsed.copy_signal is not None:
        return None
    parts = (
        CATEGORY,
        parsed.house,
        parsed.name,
        parsed.strength or "-",
        parsed.gender or "-",
        parsed.pack_kind,
    )
    return parts if len("|".join(parts)) <= MAX_KEY_LEN else None


def store_product_key(parsed: Parsed) -> Optional[str]:
    """The key, or None."""
    parts = _key_parts(parsed)
    return "|".join(parts) if parts else None


def store_key_prefix(parsed: Parsed) -> Optional[str]:
    """fragrances|house|name; None when there is no key."""
    parts = _key_parts(parsed)
    return "|".join(parts[:3]) if parts else None
