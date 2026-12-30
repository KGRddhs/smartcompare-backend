"""RDR-PLAIN: the product id of a perfume whose name today's id cannot hold.

A product id is house | name | strength. The name is what a title keeps without the
house, the strength, the size, words of one or two letters and the words every shop adds.
So "<House> Pour Homme", "<House> Y", "My <House>" and "<House> Man Eau Fraiche" keep
nothing, get no id and are not stored (the reader's no_identity). For such a title, and
only for such a one, this module makes the id from what the store key reads:

  house     the store key's, and the title itself must write it: beside such a name the
            house alone tells two perfumes apart. (Today's house part is a group of all
            houses that share one word; a house field may hold a shop or "Perfume".)
  name      the store key's: "homme", "y", "my", "eaufraiche"; none where the title says
            "for Men" only, as in the store key. A title that states men or women beside
            the name gets the id that the filing step gives a product set apart
            ("...|y~men~bottle~y|EDP"), so it never shares one with a silent title
            ("unisex" is silent too, as in that step).
  strength  as in every id today.

There is none for a title that names its house, shop words and a shop's signs only, or
its house in short ("Veyra Pour Homme" of Maison Veyra), for other goods, a set, a tester,
a copy, and for two sizes or two strengths in one title. Nor where two perfumes could get
one id: behind a bar, where today's id stops and the store key reads on; when the name
lacks the gender word that opens the title, or a "Homme", "Man" or the like behind it
("Pour Homme Be It" and "Man Be It", "Men Pour Homme" and "Men Man"); behind an initial of
the house ("S. Veyra Uomo"); beside a number that is no size. Nor for a page with an
option that says more than a size ("Gold / 100ml"): its title does not tell the perfumes
apart, and today's result stays.

ENABLE_FEED_WALKER_PLAIN_NAMES: unset is off; "true" counts and keeps today's result;
"apply" gives the id. Pure: no setting, file, network, log or clock.
"""

from __future__ import annotations

import re
from typing import Any, List, Optional, Set, Tuple
from unicodedata import category
from urllib.parse import unquote

#: words of the shop: they name nothing, neither alone nor beside a gender word
_SHOP = frozenset(
    "mens womens gents ladies unisex l g official genuine new gift sealed boxed brand"
    " full size stock in item imported edition warranty with year years yr yrs month"
    " months atomiser atomizer vaporizer sprays natural travel scented"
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
#: other goods, some in a shop's two letters: shower gel, body lotion, body spray and
#: deodorant. "Body" is one beside another word only: "Veyra Body EDP" is a perfume
_OTHER_GOODS = frozenset("hair shower sg bl bs ds".split())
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
#: "Y \u2642" and "Y \u2640" are two perfumes, and the store key reads neither sign
_SEXES = re.compile("[\u2640\u2642]")
#: put behind a title, today's id must find it there
_LAST = "lastword"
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


def _options(sold_as: Any) -> Set[str]:
    """What a page's options say beside a size: Shopify's variants by their title,
    WooCommerce's variations by the values of their attributes. "?" is an option that
    does not say clearly what it is: no text ("Any scent"), a picture, two sizes."""
    from app.services import kb_store_key as key

    said = set()
    for option in sold_as if isinstance(sold_as, list) else ():
        option = option if isinstance(option, dict) else {}
        values, pairs = [option.get("title")], option.get("attributes")
        if isinstance(pairs, list):
            values = [p.get("value") if isinstance(p, dict) else None for p in pairs]
        texts = [text for text in values if isinstance(text, str) and text.strip()]
        text = unquote(" ".join(texts))
        clear = texts and len(texts) == len(values) and len(text) <= _LONGEST
        clear = clear and "+" not in text and not any(category(s) == "So" for s in text)
        if clear:
            text = key._plain(text)
            for size in (_ARABIC_SIZE, key._ML, key._OZ):
                text, sizes = size.subn(" ", text)
                clear = clear and sizes < 2
        said.add(" ".join(key._words(text)) if clear else "?")
    return said - {"", "default title"}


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
    if _SEXES.search(title):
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

    body = "body" in words and (len(words) > 1 or genders & set(left.split()))
    if said.goods or body or _OTHER_GOODS & set(words):
        return None, "goods"
    sizes = [set(pattern.findall(text)) for pattern in (key._ML, key._OZ)]
    if max(map(len, sizes)) > 1 or "+" in (read.strength or ""):
        return None, "refused"  # two sizes, two strengths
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
    if any(_today(brand, word)[2] for word in words if word not in _IN_PHRASES):
        return None, "refused"
    front, by, behind = text.partition(" by ")
    twice = by and key._without_names(behind, names) != behind
    if twice and not key._without_names(front, names):
        return None, "refused"  # "Veyra by Veyra Y" may be another one than "Veyra Y"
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

    product = "|".join((parts[0], house, read.name, parts[3]))
    if said.gender and read.name not in genders:
        # what the filing step writes, without the house: it stands in the id already
        mark = filing.Stated(gender=said.gender, letter=said.letter, short=said.short)
        product = filing.own_id(product, mark)
    return product, "named"
