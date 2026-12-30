"""CK2b-P2-5: which stored product a shop's listing is filed under.

The reader gives a listing the product id that kb_service makes of its brand and title.
KeyJoin looks at the stored product on that id:

  split  There is one, and it contradicts the listing's brand or title (PARTS). The
         listing goes to the one stored product with an equal store key, else to a product
         of its own: the id with a mark behind the name,
         "...|ember-nine~testhouse~men~set|EDP". Where the page address states the stored
         product's side on every such part, it stays; an address never states a house or
         a name.
  join   There is none. The listing goes to the one stored product with an equal store
         key, else the id stays as it is and becomes a new product, as today.

A part that one of the two texts does not state never contradicts. The house is always
stated, and so are three parts of a text: one that names no kind of pack is a bottle, or
a gift set where it names two different sizes in ml ("100ml & 10ml"), one that names no
other goods (a mist, an oil, a lotion ...) is the perfume itself, and one without a short
word such as "X" is another perfume than one with it. "Unisex" states no gender: shops
say it of a perfume that others sell for men or for women. The goods of a gift set are
not read. The name is a part only where the id holds no word of it. It ends at the first
strength or size: what stands behind them is taken for words of the shop, but for
_FLANKERS. Two names that may be one (_one_name) do not contradict.

An equal store key counts only when the listing states one strength and a gender ("unisex"
is one here, for it is one in the key) and is no gift set, exactly one product has the
key, the two ids name the same strength, and the product's name does not contradict the
title either. A text with two such sizes has no key: kb_store_key may read a bottle in it.

The mark is made of the listing's brand and title alone and always names the house and the
kind of pack. So a listing that gets an id of its own gets the same one every night, and
two listings with one mark never contradict each other. (At the shops of the house rule
below the brand itself can change with what other shops sell. And a mark holds words as
the store key writes them: a new version of the key can make a new mark.)

The house comes first (KeyJoin.house), for the shops of a list: a title of theirs ends
"... EDP 100ml by <house>", and that house takes the place of the shop's brand field. Only
when a shop outside the list sells products of that house. Nothing happens when brand and
house are alike (_alike), to a copy, or where the shop writes a maker's name ("...
Perfumes"). A listing with a word that can mark a copy (_COPY) and a title that leaves a
doubt (_unsure_house) stay and are counted. The house goes with setting apart, in the same
mode.

Each half has a mode: "apply" files by the rule, "dry" files as today and only counts,
anything else is off. Joining relies on setting apart and never goes further than it. A
fault files the listing as today. Pure: no setting, file, network, log or clock; the
caller reads the products, sends the rows and logs what this returns.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Set, Tuple
from urllib.parse import unquote

from app.services import kb_store_key as store_key

#: the modes, as the jobs' shared run_mode returns them (a switch says "true" for dry)
APPLY = "apply"
DRY = "dry"
_REACH = {APPLY: 2, DRY: 1}
#: migration 045: a product id has at most 512 characters
MAX_ID_LEN = 512
#: listings of one shop and one word that shop_ended hands to a judge once both halves file
SAMPLE = 10
#: of these words all
SAMPLE_ALL = ("own_house", "own_brand", "split_by_key", "join_by_key")
#: brand, title and address: the listing as it came, so that it can be asked again. from_name
#: and to_name: the stored products, "brand: name"; of own_house the two brands
SAMPLE_FIELDS = "word brand title address from_id from_name to_id to_name".split()

#: what can contradict, in the order that gives the word: the house, by the brand, and the
#: parts of a text
PARTS = tuple("brand gender pack count sizes goods letter short name".split())
_OWN = tuple("own_" + part for part in PARTS)
#: what the rule says of a listing, one word each
WORDS = (
    "stays",
    "address_stays",
    *_OWN,
    "split_by_key",
    "join_by_key",
    "new",  # no product has the key, the one that has it contradicts the title, or
    # joining is off
    "new_silent",  # no strength or two, no gender, a gift set, or a title without a key
    "new_many",  # several products have the key
    "new_strength",  # the one that has it names another strength in its id
    "not_readable",
    "too_long",
    "fault",
)
#: what the house rule says of a listing, before the words above
HOUSE_WORDS = ("own_house", "own_house_unsure")
SAMPLED = (
    "own_house",
    "address_stays",
    *_OWN,
    "split_by_key",
    "join_by_key",
    "fault",
)
#: products: in the index at the start; shops and listings: of the walks that ended ok;
#: own_products: the ids with a mark that they gave (in a count: would give), new ones and
#: those of other nights
COUNTS = ("products", "shops", "listings", *HOUSE_WORDS, *WORDS, "own_products")

#: A gender letter without brackets: "ember m edp 100ml". It stands behind another word and
#: in front of the strength, a size, "tester", "set", "gift", "refill", "spray" or "spy",
#: or at the end. (The store key reads a letter in brackets only and keeps this one in the
#: name.)
_BARE_LETTER = re.compile(
    r"(?<=[a-z0-9] )([mwfu])(?= (?:ed[ptc]|eau|extrait|(?:le ?)?parfum|perfume|cologne"
    r"|spray|spy|tester|set|gift|refill|\d{1,4}(?:\.\d{1,2})? ?(?:ml|(?:fl )?oz))\b|$)"
)
#: A short word that makes another perfume: "Ember X", "My Ember", "Ember 9 PM".
_SHORT = re.compile(r"(?<=\d )[ap]m\b|\b(?:bo|mr|my|si|xs?|y)\b")
#: an hour in its other spellings: "9pm", "9 p.m."
_HOUR = re.compile(r"(?<=\d) ?([ap]) ?m\b")
#: The same words as none. An x is a times sign behind a number, its unit or a strength:
#: "4 x 30ml", "30ml x 4", "3 pcs x 20ml", "edp x 100ml". "My" may belong to a house.
_NO_SHORT = re.compile(
    r"(\d(?: ?(?:ml|(?:fl )?oz|gr|gms?|grms?|grams?|packs?|pcs?|pieces?))?"
    r"|\b(?:ed[ptc]|extrait|parfum|toilette|cologne|perfume)) x\b|\bmy(?= perfumes\b)"
)
#: An x in front of another word of the name may be a sign too: "Testhouse x Velmora"
_BETWEEN = re.compile(r"\bx (?=(?:.* )?[a-z])")
#: a name with one of these is another perfume than the same name without it, wherever
#: the text says it
_FLANKERS = ("leparfum", "eaufraiche")
#: goods that carry a perfume's name and are another thing. "cpo" is a perfume oil, so are
#: an attar and a dehn (dahn, dhan) al oud; "Ember Body Natural Spray EDP" is a perfume
#: called Ember Body. The first that fits counts.
_GOODS = (
    ("oil", re.compile(r"\b(?:oils?|cpo)\b")),
    (
        "mist",
        re.compile(
            r"\b(?:(?:hair)?mists?"
            r"|hair (?:(?:and )?body )?(?:perfume|parfum|fragrance|spray)"
            r"|body spray(?! (?:ed[ptc]|eau)))\b"
        ),
    ),
    *(
        (word, re.compile(r"\b%ss?\b" % word))
        for word in ("deodorant", "candle", "lotion", "cream", "balm", "gel")
    ),
    ("oil", re.compile(r"\b(?:attars?|d(?:[ae]hn|a?han)(?:al)?)\b")),
)
#: a name with such a word may be a maker of copies: it is not taken for a house
_MAKER = re.compile(
    r"\b(?:perfume(?:s|ry)?|parfum(?:s|erie)?|fragrances?|scents?|oils?|attars?)\b"
)
#: in a title the words for one thing name the goods of any house: "parfum", "attar oil"
_MAKERS = re.compile(
    r"\b(?:perfumes|perfumery|parfums|parfumerie|fragrances|scents|oils|attars)\b"
)
#: A word that can mark a copy, or an Arabic letter, whose words this list does not know.
#: A listing with one in its title, its brand field or its address keeps the shop's own
#: brand, so a guard against copies that comes after the house rule meets it as it came.
_COPY = re.compile(
    r"\b(?:alternatives?|clones?|cop(?:y|ies|ycats?)|dupes?|fakes?|homages?|imitations?"
    r"|impressions?|inspirations?|inspired|knock ?offs?|look ?alikes?|matching"
    r"|replicas?|type|versions?)\b|[\u0600-\u06ff]"
)
_BRACKET = re.compile(r"\([^)]*\)?")


@dataclass(frozen=True)
class Stated:
    """What a brand and one text state. The defaults are silence."""

    brand: str = ""  # the house, folded by the table of the store key
    gender: Optional[str] = None  # men or women
    pack: str = "bottle"
    count: Optional[int] = None  # "pack of 2", "3 pcs"
    sizes: Tuple[float, ...] = ()  # the parts of a gift set, from two sizes on
    goods: Optional[str] = None  # not of a gift set
    letter: Optional[str] = None  # the one word of one letter: "Ember K"
    short: Optional[str] = None  # the words of _SHORT: "x", "my-x"
    name: Optional[str] = None  # of _own_name


_SILENCE = Stated()


def _said(text: Any) -> str:
    """The words of a text as the store key reads them, one space between them."""
    return " ".join(store_key._words(store_key._plain(text)))


def _house(brand: Any) -> str:
    """The house that a brand names, folded by the table of the store key."""
    written = _said(brand).replace(" ", "").replace(".", "")
    return store_key._HOUSE_OF.get(written, written)


def _alike(one: str, other: str) -> bool:
    """Whether two names, of houses or of perfumes, may be one: one holds the other
    ("velmora" and "velmoraparis"), or three of four letters are the same, as after a
    slip."""
    return (
        one in other
        or other in one
        or SequenceMatcher(None, one, other).ratio() >= 0.75
    )


def _one_name(one: str, other: str) -> bool:
    """Whether two names of perfumes may be one: each of _FLANKERS stands in both or in none,
    and without them they are alike."""
    for word in _FLANKERS:
        if (word in one) != (word in other):
            return False
        one, other = one.replace(word, ""), other.replace(word, "")
    return _alike(one, other)


def _two_houses(one: str, other: str) -> bool:
    """Whether two brands count as two houses. They do not where they may be two forms of
    one: they are alike, one has the other's letters in another order, one is two letters
    ("TH"), or one holds a name that the table of the store key gives the other, or stands
    in such a name."""
    return not (
        min(len(one), len(other)) < 3
        or sorted(one) == sorted(other)
        or _alike(one, other)
        or any(n in other or other in n for n in store_key._HOUSES.get(one, ()))
        or any(n in one or one in n for n in store_key._HOUSES.get(other, ()))
    )


def _names(text: Any, house: str) -> bool:
    """Whether a text names the house, in any spelling of the store key's table."""
    words = store_key._plain(text)
    spellings = {house, *store_key._HOUSES.get(house, ())}
    return store_key._without_names(words, spellings) != words


def _goes_on(before: str) -> bool:
    """Whether the text up to "by" may name another perfume: neither a strength nor a size
    stands in it, or an unknown word stands behind the first one or in a bracket."""
    before = store_key._LETTER.sub(" ", before)
    stated = [store_key._ML, store_key._OZ]
    stated += [pattern for _label, pattern in store_key._STRENGTHS]
    for pattern in (*stated, store_key._PARFUM):
        before = pattern.sub("\n", before)
    _name, *behind = before.split("\n")
    words = store_key._words(" ".join(behind + _BRACKET.findall(before)))
    return not behind or not store_key._DROPPED.issuperset(words)


def _two_sizes(words: str) -> bool:
    """Whether a text names two different sizes in ml, as that of a gift set does."""
    return len(set(map(float, store_key._ML.findall(words)))) > 1


def _own_name(product_id: str, pack: str, name: str, front: str) -> Optional[str]:
    """The perfume's name as the store key writes it, only where the id holds no word of it:
    front, up to the first strength or size, and _FLANKERS behind it, else all of it. None
    for a set and for several pieces: there the key's name holds more than that."""
    if not product_id or pack in ("set", "multi"):
        return None
    words = product_id.split("|")[2].split("-")
    if any(word in name for word in words):
        return None
    behind = "".join(w for w in _FLANKERS if w in name and w not in front)
    return front + behind if front else name or None


def read(brand: Any, text: Any, product_id: str = "") -> Optional[Stated]:
    """What a title, a stored name or the words of an address state, by the rules of the
    store key and those above. None when the key cannot read the text; one without a name
    ("Oud") is read. The name is stated only with an id that does not hold it (_own_name).
    """
    parsed = store_key.parse_listing(brand, text)
    if parsed.too_long or (not parsed.ok and parsed.reason != "no_core"):
        return None
    house = _house(brand)
    names = {
        house,
        *store_key._HOUSES.get(house, ()),
        *store_key._LINES.get(house, ()),
    }
    # "d'Testhouse", and "T. House" for a house that is written "House" too
    initials = {
        house[0] + name for name in names if name != house and house.endswith(name)
    }
    words = _HOUR.sub(r" \1m", store_key._plain(text))
    words = store_key._without_names(
        _NO_SHORT.sub(r"\1", words), names | initials | {"d" + name for name in names}
    )
    gender, words = store_key._gender(words)
    lettered, without = store_key._gender(_BARE_LETTER.sub(r"( \1 )", words))
    if gender in (None, lettered):  # else the letter is a word of the name
        gender, words = lettered, without
    counted = store_key._COUNT.search(words)
    count = int(counted.group(1) or counted.group(2)) if counted else 1
    pack = store_key._pack_kind(words, count)
    if pack == "bottle" and _two_sizes(words):
        pack = "set"
    sizes: List[float] = []
    goods = None
    if pack == "set":
        sizes = sorted(map(float, store_key._ML.findall(words)), reverse=True)
    else:
        goods = next((name for name, said in _GOODS if said.search(words)), None)
    if counted:
        words = words[: counted.start()] + words[counted.end() :]
    front = " ".join(store_key._name_words(store_key._opening(words)))
    named = _BETWEEN.sub("", " ".join(store_key._name_words(words)))
    # an x that ends the words in front of the first strength or size is no sign
    short = sorted({*_SHORT.findall(_BETWEEN.sub("", front)), *_SHORT.findall(named)})
    letters = [
        word
        for word in named.split()
        if len(word) == 1 and word.isalpha() and word not in short
    ]
    return Stated(
        brand=house,
        gender=None if gender == "unisex" else gender,
        pack=pack,
        count=count if count > 1 else None,
        sizes=tuple(sizes) if len(sizes) > 1 else (),
        goods=goods,
        letter=letters[0] if len(letters) == 1 else None,
        short="-".join(short) or None,
        name=_own_name(product_id, pack, parsed.name, front.replace(" ", "")),
    )


def contradictions(one: Stated, other: Stated) -> List[str]:
    """The parts on which two listings contradict each other, in the order of PARTS."""
    found = ["brand"] if _two_houses(one.brand, other.brand) else []
    for part in PARTS[1:]:
        a, b = getattr(one, part), getattr(other, part)
        if part in ("count", "goods") and one.pack != other.pack:
            continue
        if part == "name" and a and b and _one_name(a, b):
            continue
        # one side is enough to state other goods or a short word
        if a != b and (part in ("goods", "short") or (a and b)):
            found.append(part)
    return found


def own_id(product_id: str, said: Stated) -> str:
    """The id of a product of its own: the mark stands at the end of the name's part."""
    parts = [said.brand, said.gender, said.goods, said.pack]
    parts.append("x%d" % said.count if said.count else None)
    parts.append("+".join("%g" % ml for ml in said.sizes))
    # the name has a sign of its own: "K" is not the letter k, nor "Men" the gender
    parts += [said.letter, said.short, said.name and "~" + said.name]
    head, strength = product_id.rsplit("|", 1)
    mark = "".join("~" + part for part in parts if part)
    return "%s%s|%s" % (head, mark, strength)


def _keyed(brand: Any, text: Any) -> Tuple[store_key.Parsed, Optional[str]]:
    """A listing as the store key reads it, and the key that it is found by: none where
    _two_sizes."""
    listing = store_key.parse_listing(brand, text)
    key = store_key.store_product_key(listing)
    if key and _two_sizes(store_key._plain(text)):
        key = None
    return listing, key


def _agrees(page: Optional[Stated], stored: Stated, parts: List[str]) -> bool:
    """True when an address states the stored product's side on every one of parts."""
    return page is not None and all(
        getattr(page, part) == getattr(stored, part) != getattr(_SILENCE, part)
        for part in parts
    )


def _page_words(address: Any) -> str:
    """The last part of a page address, as a person reads it: "ember-m-edp" of
    ".../products/ember%2Dm-edp?x=1"."""
    if not isinstance(address, str):
        return ""
    return unquote(re.split(r"[?#]", address)[0].rstrip("/").rsplit("/", 1)[-1])


class KeyJoin:
    """The stored products of one run, by id and by store key.

    rows are all rows of kb_products (id, brand, name); expected is the number the table
    itself gave before the read, never the length of rows. Fewer products than that are a
    failed read: ValueError. So is every other error that this raises. Rows of another
    category are counted and not used. by_hosts are the shops of the house rule. With them
    each row has hosts, a set of the shops that have an offer of the product, and a read in
    which no other shop sells anything is a failed read too.

    For each listing of a perfume that nothing else refuses, and once: house, then today's
    id made of that brand and the title, then place, with the same two texts. The id that
    place gives goes to every row of the listing. After each shop, or file, shop_ended. To
    try out what filing would do: mode "apply", and write nothing.
    """

    def __init__(
        self,
        rows: Iterable[Mapping[str, Any]],
        expected: int,
        *,
        split: str = "",
        join: str = "",
        by_hosts: Iterable[str] = (),
    ) -> None:
        self._split = split
        self._join = min(split, join, key=lambda mode: _REACH.get(mode, 0))
        self._by_hosts = frozenset(by_hosts)
        self._names: Dict[str, Tuple[Any, Any]] = {}
        self._by_key: Dict[str, Set[str]] = defaultdict(set)
        # by house: the brand and the name of each product that a shop outside the list
        # sells, the name also as the store key writes it, with its brackets and without
        self._outside: Dict[str, List[Tuple[Any, Any, Set[str]]]] = defaultdict(list)
        self._own: Set[str] = set()
        self.counts = dict.fromkeys(COUNTS, 0)
        read_ids = set()
        for row in rows:
            read_ids.add(row["id"])
            if row["id"].startswith(store_key.CATEGORY + "|"):
                brand, name = row["brand"], row["name"]
                listing = self._add(row["id"], brand, name)
                if self._by_hosts and frozenset(row["hosts"]) - self._by_hosts:
                    bare = _BRACKET.sub(" ", store_key._plain(name))
                    names = {listing.name, store_key.parse_listing(brand, bare).name}
                    self._outside[_house(brand)].append((brand, name, names))
        self._outside.pop("", None)  # a brand of signs alone names no house
        if len(read_ids) < expected:
            raise ValueError("a short read of the products")
        if self._by_hosts and not self._outside:
            raise ValueError("a read of the products without their shops")
        self.counts["products"] = len(self._names)
        self._start()

    def _start(self) -> None:
        self._new: List[str] = []
        self._words: Counter = Counter()
        self._shop_own: Set[str] = set()
        self._moves: Dict[Tuple[str, str], Dict[str, Any]] = {}

    @property
    def known(self) -> int:
        """The number of products without those of the walk that goes on: the oldest perfumes
        of the table (unless a write broke off: some of its products may not be there). On
        them a move can be asked again, but not one from a product of its own walk."""
        return len(self._names) - len(self._new)

    def _add(self, product_id: str, brand: Any, name: Any) -> store_key.Parsed:
        listing, key = _keyed(brand, name)
        self._names[product_id] = (brand, name)
        if key is not None:
            self._by_key[key].add(product_id)
        return listing

    def _forget(self, product_id: str) -> None:
        _listing, key = _keyed(*self._names.pop(product_id))
        self._by_key[key].discard(product_id)

    def house(
        self,
        host: Any,
        brand: Any,
        title: Any,
        address: Any = None,
        fits: Callable[[Any], bool] = lambda _house: True,
    ) -> Any:
        """The brand to make a listing's id with: the shop's own, or the house that the
        title names. fits is the caller's own question about that house: does the listing
        get an id with it, does a guard against copies let it pass? A no, or a fault in it,
        leaves the shop's own brand and is counted like a title in doubt. All moves are
        samples, with the two brands in from_name and to_name."""
        if host not in self._by_hosts or self._split not in (APPLY, DRY):
            return brand
        try:
            word, right = self._named_house(brand, title, address)
            if word == "own_house" and not fits(right):
                word, right = "own_house_unsure", brand
        except Exception:  # noqa: BLE001 -- as in place
            word, right = "own_house_unsure", brand
        if word is not None:
            self._words[word] += 1
        if word == "own_house":
            self._sample(word, brand, title, address, None, brand, None, right)
        return right if self._split == APPLY else brand

    def _named_house(
        self, brand: Any, title: Any, address: Any
    ) -> Tuple[Optional[str], Any]:
        """(a word of HOUSE_WORDS or None, the brand)."""
        text = store_key._plain(title)
        *front, last = re.split(r"\bby\b", text)
        house, own = _house(_BRACKET.sub(" ", last)), _house(brand)
        if not front or _alike(house, own):
            return None, brand
        spelt = Counter(
            its_brand
            for its_brand, _name, _key_names in self._outside.get(house, ())
            if not _MAKER.search(_said(its_brand))
        )
        if not spelt or _MAKER.search(_said(brand)) or _MAKERS.search(text):
            return None, brand
        # "VELMORA" and "Velmora" count together: the same words
        written = Counter(map(_said, spelt.elements()))
        right = max(spelt, key=lambda text: (written[_said(text)], spelt[text], text))
        listing = store_key.parse_listing(right, title)
        if store_key.store_product_key(listing) is None:  # a copy, or not readable
            return None, brand
        page = _page_words(address)
        came = " ".join(map(_said, (title, brand, page)))
        doubt = self._unsure_house(own, house, text, page, listing.name)
        if doubt or _COPY.search(came):
            return "own_house_unsure", brand
        return "own_house", right

    def _unsure_house(
        self, own: str, house: str, text: str, page: str, name: str
    ) -> bool:
        """The title leaves a doubt: it has two "by", another perfume may stand in front of
        "by" (_goes_on), or it names the brand's own house too, or the address does. Or the
        products of that house do: one has the other house in its name, or is this very
        perfume. The brand's own house is also each one alike that a shop outside the list
        sells."""
        before, *behind = re.split(r"\bby\b", text)
        theirs = [its_house for its_house in self._outside if _alike(its_house, own)]
        return (
            len(behind) > 1
            or _goes_on(before)
            or any(
                _names(words, its_house)
                for words in (text, page)
                for its_house in (own, *theirs)
            )
            or any(
                name in its_key_names or _names(its_name, house)
                for its_house in theirs
                for _brand, its_name, its_key_names in self._outside[its_house]
            )
        )

    def place(
        self, product_id: str, brand: Any, title: Any, address: Any = None
    ) -> Tuple[str, str]:
        """(the id to file the listing under, the word of WORDS that says why). Only for a
        listing that the store takes: a new product stands in the index from here on. The
        strength is not compared, for the id holds it. Only these texts are read, no other
        field of the listing. An id of another category, or none, comes back as it is and
        leaves no trace."""
        if not str(product_id).startswith(store_key.CATEGORY + "|"):
            return product_id, "not_readable"
        try:
            word, target = self._rule(product_id, brand, title, address)
            was, now = (
                "%s: %s" % self._names[i] if i in self._names else None
                for i in (product_id, target)
            )
            mode = self._join if word == "join_by_key" else self._split
            filed = target if mode == APPLY else product_id
            if filed not in self._names:
                self._add(filed, brand, title)
                self._new.append(filed)
        except Exception:  # noqa: BLE001 -- one listing never ends a shop's walk
            word, target, filed = "fault", product_id, product_id
            was = now = None
        self._words.update((word, "listings"))
        if word in _OWN:
            self._shop_own.add(target)
        if word in SAMPLED:
            self._sample(word, brand, title, address, product_id, was, target, now)
        return filed, word

    def _sample(self, *values: Any) -> None:
        move = dict(zip(SAMPLE_FIELDS, values, strict=True))
        self._moves[move["word"], _drawn(move)] = move

    def _rule(
        self, product_id: str, brand: Any, title: Any, address: Any
    ) -> Tuple[str, str]:
        stored = self._names.get(product_id)
        if stored is None:
            if self._join not in (APPLY, DRY):
                return "new", product_id
            word, other = self._equal_key(product_id, brand, title)
            return word, other or product_id
        if self._split not in (APPLY, DRY):
            return "stays", product_id
        said, there = read(brand, title, product_id), read(*stored, product_id)
        if said is None or there is None:
            return "not_readable", product_id
        parts = contradictions(said, there)
        if not parts:
            return "stays", product_id
        if _agrees(read(brand, _page_words(address)), there, parts):
            return "address_stays", product_id
        own = own_id(product_id, said)
        other = self._equal_key(product_id, brand, title)[1]
        if other not in (None, own):
            return "split_by_key", other
        if len(own) > MAX_ID_LEN:
            return "too_long", product_id
        return "own_" + parts[0], own

    def _equal_key(
        self, product_id: str, brand: Any, title: Any
    ) -> Tuple[str, Optional[str]]:
        """The one stored product with the listing's key, else the word why there is none."""
        listing, key = _keyed(brand, title)
        if (
            key is None
            or listing.strength is None
            or "+" in listing.strength
            or listing.gender is None
            or listing.pack_kind == "set"
        ):
            return "new_silent", None
        found = sorted(self._by_key.get(key, ()))
        if len(found) != 1:
            return ("new_many" if found else "new"), None
        if found[0].rsplit("|", 1)[-1] != product_id.rsplit("|", 1)[-1]:
            return "new_strength", None
        if contradictions(read(brand, title), read(*self._names[found[0]])):
            return "new", None
        return "join_by_key", found[0]

    def shop_ended(self, ok: Optional[bool]) -> List[Dict[str, Any]]:
        """The walk of one shop is over. ok: it ended well and its rows are stored (in a run
        that stores nothing: would be). Then its new products and its counts are kept and
        its samples returned: all while a half only counts, else SAMPLE of each word (of
        SAMPLE_ALL all). They come in no order of the feed, one of every word and then the
        next of every word, so a caller can take the first ones only. Not ok: it leaves
        nothing here, no product, count or sample. None: its write broke off, and nobody
        knows which of its products are stored. They stay in the index, for a listing that
        goes to one brings the product's row along; there is no count and no sample. (One
        that is set apart from such a product may be filed as today again the next night.)
        """
        drawn: List[Tuple[int, int, Dict[str, Any]]] = []
        if ok:
            self.counts["shops"] += 1
            for word, number in self._words.items():
                self.counts[word] += number
            self._own |= self._shop_own
            self.counts["own_products"] = len(self._own)
            for number, word in enumerate(SAMPLED):
                moves = [key for key in sorted(self._moves) if key[0] == word]
                if DRY not in (self._split, self._join) and word not in SAMPLE_ALL:
                    moves = moves[:SAMPLE]
                drawn += ((n, number, self._moves[key]) for n, key in enumerate(moves))
        elif ok is not None:
            for product_id in self._new:
                self._forget(product_id)
        self._start()
        return [move for _n, _number, move in sorted(drawn, key=lambda one: one[:2])]


def _drawn(move: Mapping[str, Any]) -> str:
    """An order that has nothing to do with the feed's and is the same every night."""
    text = "%s %s" % (move["title"], move["address"])
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
