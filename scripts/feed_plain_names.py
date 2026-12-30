"""RDR-PLAIN: the product id of a perfume whose name today's id cannot hold.

A product id is house | name | strength. The name is what a title keeps without the
house, the strength, the size, words of one or two letters and the words every shop adds.
So "<House> Pour Homme", "<House> Y", "My <House>" and "<House> Man Eau Fraiche" keep
nothing, get no id and are not stored (the reader's no_identity). For such a title, and
only for such a one, this module makes the id from what the store key reads:

  house     the store key's, and the title itself must write it: beside such a name the
            house alone tells two perfumes apart. (Today's house part is a group of all
            houses that share one word; a house field may hold a shop or "Perfume".)
  name      the store key's: "homme", "y", "my"; none where the title says "for Men"
            only, as in the store key. That key writes several words as one ("elan"), and
            this is today's id of another title ("Elan"). So here they stand as the title
            has them, with "-" between them: "el-an". Each of them is a word that today's
            id drops, however a shop writes the house (_kept_today), but for the words of
            _IN_PHRASES: a name of these alone is one perfume in both ids. And today's id
            drops it with one sign inside ("e-l"), or with that sign between all its
            letters, too. A title that states men or women beside the name gets the id that
            the filing step gives a product set apart ("...|y~men~bottle~y|EDP"), so it
            never shares one with a silent title ("unisex" is silent too, as in that step).
  strength  as in every id today.

There is none for a title that names its house, shop words and a shop's signs only, or
its house in short ("Veyra Pour Homme" of Maison Veyra), for other goods, a set, a tester,
a copy, and for two sizes or two strengths in one title. Nor where two perfumes could get
one id: behind a bar, where today's id stops and the store key reads on; when the name
lacks the gender word that opens the title, or a "Homme", "Man" or the like behind it
("Pour Homme Be It" and "Man Be It", "Men Pour Homme" and "Men Man"); behind an initial of
the house ("S. Veyra Uomo"); with the house directly in front of "by" and again behind it,
or in front with nothing else that names a perfume; beside a number that is no size, a
picture, or a strength that today's id does not read ("E D T"); with a word of two letters
behind the strength or size, where it is a shop's code; with a name that is a word of its
house, for a shop that writes "MaisonVeyra" has it today. Nor for a page with an option that
says more than a size ("Gold / 100ml"), or shop words only ("Spray / 100ml"): its title does
not tell the perfumes apart, and today's result stays.

ours() asks it of an id: is it one that this module gives and today's rule does not?

ENABLE_FEED_WALKER_PLAIN_NAMES: unset is off; "true" counts and keeps today's result;
"apply" gives the id. Pure: no setting, file, network, log or clock.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Iterator, List, Optional, Set, Tuple
from unicodedata import category
from urllib.parse import unquote

#: words of the shop: they name nothing, neither alone nor beside a gender word
_SHOP = frozenset(
    "mens womens gents ladies unisex l g official genuine new gift sealed boxed brand"
    " full size stock in item imported edition warranty with year years yr yrs month"
    " months atomiser atomizer vaporiser vaporizer sprays natural travel scented"
    # signs behind the size (tester, spray, a country, a large bottle), "Al", a line
    " t ts ns nb sa vp xl uk us eu al emporio".split()
)
#: praise: it names nothing beside such a word ("100% original") nor behind a size
_PRAISE = frozenset(("original", "authentic"))
#: by themselves these name a perfume of the houses behind them, and of no other
_OF_ONE_HOUSE = {
    "a": ("mugler",),
    "authentic": ("abercrombiefitch",),
    "scent": ("costumenational", "hugoboss"),
}
#: these too are no house, as the words above and those that the store key drops
_FORMS = frozenset(
    "scent balm body candle cream deodorant gel hair lotion miniature mist oil shower"
    " spray travel testers gifts attars oils samples miniatures eau de edp edt edc male"
    " arabic french designer luxury generic other".split()
)
#: a gender's letter without its brackets, and the word of a copy: no id beside them
_UNSURE = frozenset("m w f u version".split())
#: "(T)", "(L)": a shop's sign, not the name of a perfume
_SIGN = re.compile(r"\( [a-z0-9] \)")
#: "K L Eau de Parfum", "K L\u2019EDP": the strength takes the L along, though it may be a
#: name's
_LONE_L = re.compile(r"\bl ?(?:eau|ed[pt]v?)\b")
#: other goods, some in a shop's two letters, as shower gel, body lotion, body spray and
#: deodorant. "Body" is one beside another word or without a strength: "Veyra Body EDP" is
#: a perfume
_OTHER_GOODS = frozenset("hair shower sg bl bs ds as bm bw hm".split())
#: a weight or a dose; today's id drops it, the store key takes it for a name
_WEIGHT = re.compile(r"\b[\d.]+ ?(?:[km]?g|gr|gms?|grms?|grams?|lbs?|l|iu)\b")
#: a size in Arabic letters, which the store key does not take for one
_ARABIC_SIZE = re.compile("\\d+ ?\u0645\u0644[\u0644\u064a]*\\b")
#: words of a strength, and two words that the store key makes one: names all the same
_IN_PHRASES = frozenset("leparfum lhomme eau fraiche intense".split())
#: with "Man" or without it, one perfume
_ONE_PERFUME = frozenset(("eaufraiche", "authentic"))
#: an option with a longer text is not read
_LONGEST = 300
#: "Y \u2642" and "Y \u2640" are two perfumes, and the store key reads no picture. These
#: signs are none. (The service mark is not among them: it is read as two letters)
_NO_PICTURES = frozenset("\u00a9\u00ae\u2122")
#: put behind a title, today's id must find it there
_LAST = "lastword"
#: signs that today's id takes out of a word without parting it: the hyphen, three
#: apostrophes, a wide plus (a plain one parts the word), the three signs above, and an
#: accent for all that are written over a letter
_INSIDE = "-'\u2018\u2019\uff0b\u2122\u00ae\u00a9\u0301"
#: what the count line says, one word for each title that has no id today
KINDS = (
    "named",
    "no_house",
    "tail",
    "gender_lost",
    "nameless",
    "goods",
    "not_bottle",
    "two_genders",
    "option",
    "refused",
)


def _today(brand: str, title: str) -> List[str]:
    """What today's id reads: the category, the house, the name, the strength, the size."""
    from app.services import spec_spine_service

    return spec_spine_service.spine_key(brand, title).split("|")


def _kept_today(brand: str, words: List[str]) -> bool:
    """Whether today's id can hold one of these words of a name, for a shop that writes the
    house like this. Asked behind another word: with "1907" directly in front, "count"
    would be an amount. A word with a digit, or one that the store key does not take for a
    name as it stands, may be a size or a strength: today's rule drops it when it stands
    alone, but keeps the one that a hyphen hides ("100-ml", "E-D-P"). A word with a digit,
    or one of more than 24 letters, is not asked. Any other word is asked as it stands and
    with each sign of _INSIDE put into it, for today's rule can keep in one spelling what it
    drops in another. Nor does the question tell anything of the other word itself."""
    return any(_keeps(brand, word) for word in words)


@lru_cache(maxsize=4096)
def _keeps(brand: str, word: str) -> bool:
    """_kept_today of one word. The answer is kept for the house and the word, for each
    word is asked in many spellings. A word of more than 24 letters counts as one that
    today's id can hold, without a question."""
    from app.services import kb_store_key as key

    if word == _LAST or len(word) > 24 or any(sign.isdigit() for sign in word):
        return True
    if key._name_words(key._plain(word)) != [word]:
        return True
    return any(
        _today(brand, "%s %s" % (_LAST, written))[2] != _LAST
        for written in _spellings(word)
    )


def _spellings(word: str) -> Iterator[str]:
    """The word, and the word with a sign at each place between two of its letters, and at
    all of them at once."""
    yield word
    for sign in _INSIDE:
        for at in range(1, len(word)):
            yield word[:at] + sign + word[at:]
        if len(word) > 2:
            yield sign.join(word)


def ours(brand: Any, product_id: Any) -> bool:
    """Whether an id, a product's or a size's, is one that this rule gives and today's does
    not. brand is the product's, or the house as the id writes it. In doubt, and for an odd
    row, the answer is no. A fault inside is no answer: it goes up to the caller."""
    from app.services import kb_store_key as key

    parts = product_id.split("|") if isinstance(product_id, str) else []
    if len(parts) not in (4, 5) or not all(parts) or parts[0] != key.CATEGORY:
        return False
    # today's id writes a house of several words with a plus, this rule never does
    if (
        "+" in parts[1]
        or not isinstance(brand, str)
        or not key._words(key._plain(brand))
    ):
        return False
    name, *mark = parts[2].split("~")
    words = name.split("-")
    # the mark of this rule: the gender, the bottle, then short words of the name
    if mark and (mark[0] not in ("men", "women") or mark[1:2] != ["bottle"]):
        return False
    if any(word not in words for part in mark[2:] for word in part.split("-")):
        return False
    own = [word for word in words if word not in _IN_PHRASES]
    # another shop may write the house as one word, as the id does
    return 0 < len(own) <= 8 and not (
        _kept_today(brand, own) or _kept_today(parts[1], own)
    )


def _says(word: str) -> bool:
    """Whether a word of an option says something. The words of a shop and of goods do
    not, nor do those that the store key drops, unless they state a strength or a gender
    ("unisex" too)."""
    from app.services import kb_store_key as key

    if word not in _SHOP | _FORMS | key._DROPPED:
        return True
    return key._strength(word) is not None or key._gender(word)[0] is not None


def _options(sold_as: Any) -> Set[str]:
    """What a page's options say beside a size: Shopify's variants by their title,
    WooCommerce's variations by the values of their attributes. None is a page without
    options. "?" is an option that does not say clearly what it is: no text ("Any
    scent"), a picture, two sizes, signs alone, words that say nothing ("Spray / 100ml").
    So are options that are no list."""
    from app.services import kb_store_key as key

    if sold_as is not None and not isinstance(sold_as, list):
        return {"?"}
    said = set()
    for option in sold_as or ():
        option = option if isinstance(option, dict) else {}
        values, pairs = [option.get("title")], option.get("attributes")
        if isinstance(pairs, list):
            values = [p.get("value") if isinstance(p, dict) else None for p in pairs]
        texts = [text for text in values if isinstance(text, str) and text.strip()]
        text = unquote(" ".join(texts))
        clear = texts and len(texts) == len(values) and len(text) <= _LONGEST
        clear = clear and "+" not in text and not any(category(s) == "So" for s in text)
        if clear:
            text, sized = key._plain(text), False
            for size in (_ARABIC_SIZE, key._ML, key._OZ):
                text, sizes = size.subn(" ", text)
                clear = clear and sizes < 2
                sized = sized or sizes > 0
            words = key._words(text)
            clear = clear and (any(map(_says, words)) if words else sized)
        said.add(" ".join(key._words(text)) if clear else "?")
    return said - {"", "default title"}


def _house_on_both_sides(text: str, names: Set[str]) -> bool:
    """ "Veyra by Veyra Y" may be another perfume than "Veyra Y": the house directly in
    front of a "by" and directly behind it, or in front of the first one with nothing
    that names a perfume, and anywhere behind it. Signs count as nothing."""
    from app.services import kb_store_key as key

    words = [word.replace(".", "") for word in key._words(text)]
    for at in [at for at, word in enumerate(words) if word == "by"]:
        ends = {"".join(words[start:at]) for start in range(at)}
        begins = {"".join(words[at + 1 : end]) for end in range(at + 2, len(words) + 1)}
        if ends & names and begins & names:
            return True
    front, _by, behind = text.partition(" by ")
    left = key._without_names(front, names)
    if left == front or key._without_names(behind, names) == behind:
        return False
    return not key._name_words(left)


def page_id(
    brand: Any, title: Any, sold_as: Any = None
) -> Tuple[Optional[str], str, str]:
    """plain_id of a page with its options, and the option that stopped it, if one did.
    An option may state no gender and no strength that the title does not state, and
    behind the title it must give the same id again."""
    from app.services import kb_store_key as key

    product, kind = plain_id(brand, title)
    if product is not None:
        text = key._plain(title)
        genders = (None, "unisex", key._gender(text)[0])
        strengths = (None, key._strength(text))
        for option in sorted(_options(sold_as)):
            again = "%s %s" % (title, option)
            if (
                option == "?"
                or key._gender(option)[0] not in genders
                or key._strength(option) not in strengths
                or plain_id(brand, again)[0] != product
            ):
                return None, "option", " + " + option
    return product, kind, ""


def plain_id(brand: Any, title: Any) -> Tuple[Optional[str], str]:
    """(the id, "named") or (None, why there is none), for a title that has none today."""
    from app.services import kb_key_join as filing
    from app.services import kb_store_key as key

    # only a title that today's rule refuses for its empty name, and for nothing else
    if not isinstance(brand, str) or not isinstance(title, str) or not brand.strip():
        return None, "refused"
    if any(category(sign) == "So" and sign not in _NO_PICTURES for sign in title):
        return None, "refused"
    parts = _today(brand, title)
    if len(parts) != 5 or not parts[0] or not parts[1] or parts[2] or not parts[3]:
        return None, "refused"
    # today's id stops at a page's tail ("| The Shop") and after 512 characters
    if _today(brand, "%s %s" % (title, _LAST))[2] != _LAST:
        return None, "tail"

    # what the store key and the filing step read; the key refuses "Unknown" as a house
    read, said = key.parse_listing(brand, title), filing.read(brand, title)
    if not read.ok:
        return None, "nameless" if read.reason == "no_core" else "refused"
    if read.copy_signal is not None:
        return None, "refused"
    if read.pack_kind != "bottle" or "pack" in key._plain(title).split():
        return None, "not_bottle"

    # the title without its house, then without the bracket that states the gender
    text = key._plain(title)
    house = read.house
    names = {house, *key._HOUSES.get(house, ()), *key._LINES.get(house, ())}
    names |= {"d" + name for name in names}
    left = key._without_names(text, names)
    initials = {
        long[0] + short
        for long in names
        for short in names
        if long.endswith(short) and long[0] != short[0]
    }
    if not key._HOUSES.get(house):
        initials |= {a + house for a in "abcdefghijklmnopqrstuvwxyz" if a != house[0]}
    if key._without_names(text, names | initials) != left:
        return None, "refused"  # "S. Veyra": the letter is the house's, not a name
    unsigned = key._gender(left)[1]
    words = key._name_words(unsigned)
    men_or_women = key._MEN | key._WOMEN
    genders = men_or_women - _SHOP
    beside = [word for word in words if word not in genders]

    alone = words == ["body"] and parts[3] != "-" and not genders & set(left.split())
    body = "body" in words and not alone
    if said.goods or body or _OTHER_GOODS & set(words):
        return None, "goods"
    sizes = [set(pattern.findall(text)) for pattern in (key._ML, key._OZ)]
    if max(map(len, sizes)) > 1 or "+" in (read.strength or ""):
        return None, "refused"  # two sizes, two strengths
    # "Y E D T" and "Y E D P" would be one: today's id reads no strength there, or another
    # one. "Parfum Intense" is the key's "Parfum"
    if read.strength and read.strength != parts[3].split()[0]:
        return None, "refused"
    if _UNSURE & set(words) or _SIGN.search(unsigned) or _LONE_L.search(unsigned):
        return None, "refused"
    if _WEIGHT.search(text):
        return None, "refused"
    if len(beside) == 1 and house not in _OF_ONE_HOUSE.get(beside[0], (house,)):
        return None, "nameless"
    if len(beside) == 1 and beside[0] in _PRAISE:
        # "Homme Original" is a perfume; "Original", "for Men Original" and "Pour Homme
        # EDT 100ml Original" are not. "Authentic" may stand alone
        tokens = ["", "", *unsigned.split()]
        at = tokens.index(beside[0])
        known = tokens[at - 1] in key._LEADING and tokens[at - 2] != "for"
        if not known and (tokens[at - 1] or beside[0] == "original"):
            return None, "nameless"
    # "MV Maison Veyra": the house's own letters. "CH" is a perfume of its house
    letters = "".join(word[0] for word in key._words(key._plain(brand)))
    shop = _SHOP | ({letters} if len(letters) > 1 and letters != "ch" else set())
    if len(beside) > 1:
        shop |= _PRAISE | set(_OF_ONE_HOUSE)
    if beside and all(word in shop or word.isdigit() for word in beside):
        return None, "nameless"
    # a word that today's id drops beside a number only ("30 capsules"), not by itself
    own = [word for word in words if word not in _IN_PHRASES]
    # (more than eight words of its own are no name of a perfume: none of them is asked)
    if len(own) > 8 or _kept_today(brand, own):
        return None, "refused"
    if _house_on_both_sides(text, names):
        return None, "refused"
    if read.gender == "unisex" and read.name in genders:
        return None, "two_genders"
    # beside such a name the house alone tells two perfumes apart: the title must say it
    common = _SHOP | _PRAISE | _FORMS | key._GENERAL | key._DROPPED
    if left == text or common.issuperset(key._words(key._plain(brand))):
        return None, "no_house"
    # a gender word that opens the title may be all that tells two perfumes apart: it
    # must be in the name. So must "Homme", "Man", "Uomo" and the like wherever they
    # stand ("Veyra Uomo"), unless they only say "for Him". Both ways to write "Man Eau
    # Fraiche" are one perfume, and "Authentic Man" is one
    opening = unsigned
    for pattern in (key._ML, key._OZ, *(pattern for _, pattern in key._STRENGTHS)):
        opening = pattern.sub(" ", opening)
    silent = shop | (key._DROPPED - men_or_women)
    last, opens = "", True
    for word in key._words(opening):
        if word in men_or_women:
            names_it = opens or (word in key._LEADING and last != "for")
            if names_it and word not in words and read.name not in _ONE_PERFUME:
                return None, "gender_lost"
            opens = False
        elif word not in silent:
            opens = False
        last = word
    # a lone letter names a perfume in front only: behind the size it is a sign ("T")
    first = next((word for word in key._words(unsigned) if word not in silent), "")
    if any(len(word) == 1 and word.isalpha() and word != first for word in words):
        return None, "refused"
    # so does a word of two letters in front of the first strength or size ("Be It EDP"):
    # behind it, or there once more, it is a shop's code ("EDP BH")
    front = key._words(key._opening(unsigned))
    if any(len(w) == 2 and words.count(w) > front.count(w) for w in words):
        return None, "refused"

    # a word of the house: today's id keeps it where a shop writes the house as one word
    if _kept_today(house, own):
        return None, "refused"
    # joined, "El An" would have today's id of "Elan"
    name = "-".join(words)
    if name.replace("-", "") != read.name:
        return None, "refused"
    product = "|".join((parts[0], house, name, parts[3]))
    if said.gender and read.name not in genders:
        # what the filing step writes, without the house: it stands in the id already
        mark = filing.Stated(gender=said.gender, letter=said.letter, short=said.short)
        product = filing.own_id(product, mark)
    return product, "named"
