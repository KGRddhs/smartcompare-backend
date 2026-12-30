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
     "Exclusive" loses that word as well. "Eau de House" and "Eau d'House" are a
     name: no strength is made of them and the word behind the house.
  5. Strength, gender and kind of pack are read from what is left. Of two strengths
     both are written: "EDP+Parfum". The kind is bottle unless the title says tester,
     set, sample, refill or several of one (multi, "24 ml pack" too). "Gift for her"
     is no set. A gender letter in brackets leaves the text; a name that ends in front
     of it with "Eau", "L'Eau" or "L" stays whole: "L'Eau (M) Parfum". A gender in
     brackets or a size inside a strength counts as standing behind it: "Eau (M) de
     Parfum". The strength's last word is taken whole for that, up to the next blank:
     "Eau (M) de Colognes" reads as "Eau de Colognes (M)". Where it holds a digit
     nothing says where its size ends, and the title gives no key (no_core): "Eau (M)
     de Parfum3.4 oz". With nothing inside such a word is read as it stands.
     A bracket that opens inside a strength and does not close there is dropped where
     a plus stands right behind the strength: "Eau (de Parfum + Oil)" is a set.
     The "L'Eau" of "L'Eau de Parfum" and "L'Eau de Toilette" is part of the
     strength, with something inside or not. Beside "de Cologne" and a short word
     ("L'Eau EDP") it stays in the name.
     Two readings are written as both strengths, and the name keeps the word:
     "L'Eau Parfum", "Eau Pour Homme de Parfum". In front of any last word
     but "Parfum" a gender word (not "Unisex") or its bare letter inside is not read
     as standing behind: "Eau Pour Homme de Toilette" states no strength, and its
     halves stay.
  6. The name is the rest in the title's order, written together. Sizes, the words of
     strength, of _MEN and _WOMEN (but see 7) and plain shop words (_DROPPED) leave it.
     Everything else stays: numbers ("one" is 1), single letters, other goods (hair
     mist, oil, candle), "coffret" or "miniature", and a shop's description, where goods
     or another name may stand. A gift set carries the millilitres and the ounces of its
     parts, a pack or set of several carries xN.
     Only sales text leaves the name: "Ember EDP | Luxury Woody Perfume for Men". It is
     what stands behind the last bar, in words of _SALES_TEXT alone, and says perfume,
     fragrance or scent; one kind of scent without a word that sells may be a variety
     and stays ("Citrus Perfume"). A strength stands between that bar and the one before
     it, and in front of the title's first strength or size, behind a line's name if
     there is one ("Ember Collection"), a word that can name a perfume: none of
     _DROPPED, _PACK, _GOODS and _NO_NAME ("Oud").
  7. A gender word that opens the title can belong to the name; it is written first.
     Words for the pack and goods in front of it are passed over, in brackets too:
     "Tester", "Shower Gel Pour Homme", "(Limited Edition) Uomo", not "Shower Gel for
     Him". What stands up to the first strength or size decides, whatever follows.
     Alone there the gender word stays ("Men EDT - Ash").
     Beside goods and at most one other word it stays if it is one of _LEADING: "Uomo
     Shower Gel", "Man Intense", not "Men's Intense". Where no gender word stands there,
     all of the title decides: "EDT Man Intense", not "EDT for Him - Intense".
     A title with nothing else in it is named by the gender word that opens it ("Pour
     Homme EDT", "Men EDT"), behind a word for the pack only by one of _LEADING ("Tester
     Pour Homme"). "For Her EDP" and "EDT Pour Homme" name nothing.
     No name, or one general word ("oud") with neither strength nor gender, gives no key
     (no_core).

Two equal keys with a "-" in them do not yet prove one product: whoever joins rows by
the key decides that with the other keys of the same prefix in view.

Frozen from the first stored key on: it is compared with keys made later. From then on
every change of the reading, in this file or in what it uses of kb_parse and
kb_text_clean, is a new KEY_VERSION and a new run of scripts/kb_key_backfill.py.
tests/test_ck2b_k3_key.py pins the keys and, under each KEY_VERSION, one digest of
how a fixed set of titles is read.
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
#: ... these state it and stay: they are part of many a name
_MEN_NAMED = frozenset("lhomme gentleman gentlemen male masculine masculin lui".split())
_WOMEN_NAMED = frozenset("lady female feminine feminin elle".split())
_LETTER = re.compile(r"\( ([mwfu]) \)")
#: "L'Eau (M) Parfum", "L (W) Eau de Parfum": the end of a name in front of the letter,
#: where a strength behind it would take that word too
_PARTED = re.compile(
    r"\b(?:(?:l ?)?eau(?=(?: \( [mwfu] \))+ parfum\b)|l(?=(?: \( [mwfu] \))+ (?:"
    + "|".join(pattern.pattern for _label, pattern in _STRENGTHS)
    + ")))"
)
_GENDERS = _MEN | _WOMEN | frozenset("mwfu")
#: Rule 5: "Eau", and what can stand between it and its "Parfum": "Eau (M) de Parfum",
#: "Eau de - Parfum", "Eau 100ml de Toilette", "Eau Pour Homme de Parfum"
_EAU = (
    r"e(?:au|ue|ua) ((?:(?:d[eiu]|[()|]|for|pour|and|unisex|"
    + "|".join(sorted(_GENDERS))
    + r"|\d{1,4}(?:\.\d{1,2})? ?(?:ml|(?:fl )?oz)) )+)"
)
#: the last word is taken whole, however it goes on: "Colognes", "Parfum3.4oz"
_INSIDE = re.compile(r"\b(l ?)?" + _EAU + r"((?:p[ae]rf?um|toi(?:l|et)|cologne)\S*)")
_IN_BRACKETS = re.compile(r"\([^()]*\)")
#: "L'Eau Parfum": the L'Eau as a Parfum, or the Eau de Parfum
_LEAU_PARFUM = re.compile(r"\bl ?eau (?=parfum\b)")
#: "Eau de Testhouse"
_OF_THE_HOUSE = re.compile(_EAU + "$")
_DE = frozenset(("de", "di", "du"))
#: Rule 7: in front of one other word these are part of the name ("Man Intense" is not
#: "Intense for Men"). In front of more words shops write them in either place. The
#: other words of _MEN and _WOMEN ("Men's", "Ladies") are a shop's word there too.
_LEADING = frozenset(
    "man homme hommes him uomo herren woman femme femmes her donna damen".split()
)

#: Rule 5, kind of pack
_TESTER = re.compile(r"\btester\b")
_SAMPLE = re.compile(r"\b(?:vials?|samples?|decants?|minis?|miniatures?)\b")
_SET_WORDS = r"\b(?:gift(?! for\b)|giftset|coffret|sets?|kit|duo|trio)\b"
_SET = re.compile(
    _SET_WORDS + r"|(?:ml|oz) \+|\+ \d+(?:\.\d+)? ?(?:ml|(?:fl )?oz)\b"
    r"|[a-z)] \+ "  # "perfume + oil", not "spf 50 + ..."
)
_REFILL = re.compile(r"\b(?:refill|refil)\b")
#: Rules 6 and 7: words for the pack do not count in what opens the title ...
_PACK = re.compile(
    "|".join((_SET_WORDS, _TESTER.pattern, _SAMPLE.pattern, _REFILL.pattern))
)
#: ... nor do goods, formats and editions
_GOODS = re.compile(
    r"\b(?:hair|body|hand|mist|milk|lotion|cream|oil|shower|bath|gel|wash|soap|foam"
    r"|balm|(?:after ?)?shave|shaving|deodorant|deo|stick|roll(?: ?on)?|bottle|box"
    r"|discovery|travel|size|limited|special|edition|collection)\b"
)
#: Rule 7: the word that opens the title, with "pour" or "for" (group 1) before it.
#: "Body Mist for Her" and "(For Him) Ember" do not open with the gender word.
_OVER = r"(?:\||" + _GOODS.pattern + r") "
_FRONT = re.compile(
    r"(?:\( \) |\| )*(?:(for )|(?:\( (?:" + _OVER + r")*\) |" + _OVER + r")*(?:pour )?)"
    r"([a-z]+)\b"
)
_COUNT = re.compile(
    r"\b(?:pack|set) of (\d{1,2})\b|\b(\d{1,2}) ?(?:packs?(?! of\b)|pcs?|pieces?)\b"
)
#: "24 ml pack" is a pack of smaller bottles, 24 ml in all
_ML_PACK = re.compile(r"\d ?ml pack\b")
#: Rule 6: sizes, grams (they stay as a word: grams are no size of a variant), words
_ML = re.compile(r"\b(\d{1,4}(?:\.\d{1,2})?) ?(?:ml)+\b")
_OZ = re.compile(r"\b(\d{1,4}(?:\.\d{1,2})?) ?(?:fl )?oz\b")
_GRAMS = re.compile(r"\b(\d{1,4}(?:\.\d{1,2})?) ?(?:gr?|gms?|grms?|grams?)\b")
#: Rules 6 and 7: the first of these ends what opens the title
_STATED = re.compile(
    "|".join(
        p.pattern for p in (*(p for _, p in _STRENGTHS), _PARFUM, _ML, _OZ, _GRAMS)
    )
)
_DROPPED = (
    _MEN
    | _WOMEN
    | frozenset(
        "unisex pour for the and by de spray sp spy vapo vaporisateur parfum parfums"
        " perfume perfumes fragrance fragrances refillable refill refil pack tester"
        " sample set sets gift giftset".split()
    )
)

#: Rule 6, sales text: words that sell, and kinds of scent. A word stands here only
#: while it alone tells no two perfumes of one house apart. Floral, oriental, fresh and
#: premium do that: they stay in the name.
_SALES = frozenset("luxury niche long lasting elegant refreshing".split())
_KINDS = frozenset(
    "woody aromatic fruity spicy citrus gourmand chypre musky aquatic fougere"
    " sweet".split()
)
_SCENT = frozenset("perfume fragrance scent".split())
_SALES_TEXT = (
    _SALES | _KINDS | _SCENT | _MEN | _WOMEN | frozenset("unisex for and".split())
)

#: Rule 7: alone, with neither strength nor gender, these are no name
_GENERAL = frozenset(
    "oud oudh aoud musk amber rose vanilla saffron sandal sandalwood jasmine leather"
    " white black gold silver red blue bakhoor dehn attar cologne".split()
)
#: Rule 6: sales text stays where only a line's name or these words stand in front of it
_LINE = re.compile(r".*\b(?:collection|line|series)\b")
_NO_NAME = (
    _GENERAL
    | _SALES
    | _KINDS
    | frozenset("exclusive private premium new kids pocket paris london dubai".split())
)


@dataclass(frozen=True)
class Parsed:
    """One listing as parse_listing reads it. ok is False with a reason of REASONS;
    too_long stands for a text that was not read. A part the title does not state is
    None. Several strengths stand in one text, with a plus between them."""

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
                # "d'Ember" is "de Ember"
                behind = " de " if run[:1] == "d" and run[1:] in names else " "
        if end == start:
            kept.append(tokens[start])
            end += 1
        elif _DE & set("".join(_OF_THE_HOUSE.findall(" ".join(kept) + behind)).split()):
            # a word in its place: "Eau de Testhouse Perfume" is no Eau de Parfum
            kept[-1] += " by"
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
    return "+".join(found) or None


def _in_one_piece(found: "re.Match[str]") -> str:
    """Rule 5: the strength in one piece, and behind it what stood inside."""
    leau, inside, kind = found.groups()
    if _GENDERS & set(_IN_BRACKETS.sub(" ", inside).split()):
        # without brackets it can be a word of the name: "Eau de Femme"
        return re.sub(r"\bd[eiu] parfum$", "edp parfum", found.group(0))
    if found.string.startswith(" +", found.end()):
        # "Eau (de Parfum + Oil)": a bracket left alone there would hide the set
        inside = re.sub(r"\((?![^()]*\))", "", inside)
    words = inside.split()
    if not _DE & set(words):  # "L'Eau (M) Parfum"
        return found.group(0)
    others = [word for word in words if word not in _DE and word != "|"]
    return " ".join([(leau or "") + "eau de", kind] + others)


def _gender(text: str) -> Tuple[Optional[str], str]:
    """The gender the text states, and the text without the letter that states it. A bar
    takes the letter's place where it parts a name from its strength."""
    words, letters = set(text.split()), set(_LETTER.findall(text))
    text = " ".join(_LETTER.sub(" ", _PARTED.sub(r"\g<0> |", text)).split())
    men = bool(words & (_MEN | _MEN_NAMED) or "m" in letters)
    women = bool(words & (_WOMEN | _WOMEN_NAMED) or letters & {"w", "f"})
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
    return "multi" if count > 1 or _ML_PACK.search(text) else "bottle"


def _named(text: str) -> List[str]:
    """The words that can be part of a name."""
    return [word for word in _words(text) if word not in _DROPPED]


def _others(text: str) -> AbstractSet[str]:
    """The words that can name a perfume: none for the pack, no goods."""
    return set(_named(_GOODS.sub(" ", _PACK.sub(" ", text))))


def _opening(text: str) -> str:
    """The text up to its first strength or size."""
    stated = _STATED.search(text)
    return text[: stated.start()] if stated else text


def _without_sales_text(text: str) -> str:
    """Rule 6: the text without its sales text."""
    head, _bar, tail = text.rpartition("|")
    words = set(tail.split())
    if (
        words <= _SALES_TEXT
        and words & _SCENT
        and (words & _SALES or len(words & _KINDS) != 1)
        and _strength(head.rpartition("|")[2])
        and _others(_LINE.sub("", _opening(head))) - _NO_NAME
    ):
        return head
    return text


def _first(text: str) -> AbstractSet[str]:
    """The word that opens the text, "pour" passed over."""
    return set([word for word in _words(text) if word != "pour"][:1])


def _name_words(text: str) -> List[str]:
    """Rules 6 and 7 on the title without the house, the gender letter and the count."""
    text = _GRAMS.sub(r" \1g ", _without_sales_text(text))
    # "Tester - Pour Homme", but "Tester Men's" names nothing
    alone = _first(text) & (_MEN | _WOMEN) or _first(_PACK.sub(" ", text)) & _LEADING
    front = _opening(text)
    for _label, pattern in _STRENGTHS:
        text = pattern.sub(" ", text)
    text = _OZ.sub(" ", _ML.sub(" ", text))
    named = ["1" if word == "one" else word for word in _named(text)]
    # no gender word in front: "EDT Man Intense", "EDT for Him - Intense"
    whole = not set(front.split()) & (_MEN | _WOMEN)
    front = " ".join(_PACK.sub(" ", text if whole else front).split())
    lead = _FRONT.match(front)
    stays = _LEADING if _named(front) else _MEN | _WOMEN
    if (
        named
        and len(_others(front)) < 2
        and lead
        and lead.group(2) in stays
        and not (whole and lead.group(1))
    ):
        return [lead.group(2)] + named
    # "Pour Homme", "Her": the gender word is the whole name
    return named or list(alone)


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

    for _leau, inside, kind in _INSIDE.findall(text):
        # "Eau (M) de Parfum3.4 oz": the size may go on behind the blank
        if set(inside.split()) - _DE and re.search(r"\d", kind):
            return Parsed(reason="no_core")
    text = _INSIDE.sub(_in_one_piece, text)
    text = _LEAU_PARFUM.sub("leau edp ", text)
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
        for unit, size in (("s", _ML), ("oz", _OZ)):
            parts = sorted(map(float, size.findall(text)), reverse=True)
            name += [unit + "+".join("%g" % part for part in parts)] if parts else []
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
