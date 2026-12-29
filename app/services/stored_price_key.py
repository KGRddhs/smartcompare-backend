"""CK2b-P2-6: does a stored listing answer the question, read by the store key.

The stored price step reads the products that hold the words of a question. KeyReading
reads the question and those products by the rules of the store key (kb_store_key, "k3")
and says of each product, and of the page address of each of its offers, whether it is the
asked perfume. The rest of the step stays where it is: the house, the offer, the bounds.

A listing answers when all of this holds:
  - It has the asked name, and it is a normal bottle. "Refillable" stands in the question,
    the title and the page address, or in none of them. The same for "without cap".
  - Every strength that its title, its strength column or its page address states is the
    asked one. The same for its gender.
  - Where its title or its gender column states a gender, the question and the page
    address state it too. "Unisex" is no such gender where the question names none and
    nothing that may be this perfume, in the asked strength or without one, states men or
    women.
  - It states its strength, and its gender where the question names one. Or it is silent
    there and has a twin: a product of its house and name that states both as asked and is
    sold in the asked size. A gender that was not asked for makes it another bottle, also
    where every page address of it states one. A set or a sample is no twin.

A silent listing does not answer when anything that may be this perfume states another
value: a set, a copy, a title with Arabic letters or with a shop's description, the house
under another brand, any page address, also one of a product that may not answer itself. A
broken row may state one too. Nor does it answer beside another bottle on a page of its own
shop that states what it leaves unsaid. A listing without a gender does not answer when two
are known, also where the question names none; there it does if "unisex" is stated beside
the asked strength, or beside none, and neither men nor women is.

Silent listings are the weaker answer. One that says "unisex" to a question without a
gender is not silent: it states all that was asked, and one word more. rank() tells them
apart: the caller judges the offers that say what was asked, no more and no less, first and
alone, then those with that word, and may leave the silent ones out altogether.

unsaid_pack() reads the prices: a listing may be a pack although no word of it says so.

A question that the key has no words for keeps the step's own reading (applies is False):
one for a tester, a set or a refill, for "Parfum Intense", with Arabic letters, or a
sentence in which the key and the step read different things.

Pure: no switch, file, network, log or clock.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import (
    AbstractSet,
    Any,
    Dict,
    FrozenSet,
    Iterable,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Set,
    Tuple,
)

from app.services import kb_parse
from app.services import kb_store_key as store_key

#: the strengths of the key: a question for another one is not read by it
STRENGTHS = frozenset({"EDP", "EDT", "EDC", "Extrait", "Parfum"})
#: why a listing or its page address does not answer. "" stands for another perfume.
REASONS = (
    "pack_word",
    "counterfeit",
    "conc_mismatch",
    "strength_unknown",  # silent without a twin, or a row was broken
    "strength_by_gender",  # the same, and only a bottle with a gender nobody asked for
    # states it: a count of its own, never an answer
    "audience_doubt",
    "gender_unknown",  # the same: it states the strength, not the gender
    "gender_not_asked",  # the listing states men or women, the question names neither;
    # or it says "unisex" where another listing states one of them
    "slug_unverified",
    "address_silent",  # the title or its column states a gender, the address does not
)
#: why unsaid_pack refuses an offer that answers: its price says that it is a pack (a word
#: does under "pack_word"), or the price of a smaller size could not be read
PACK_PRICE = "pack_price"
PACK_UNREAD = "pack_unread"
#: how an offer answers, the best first (rank): it says what was asked, no more and no less;
#: it says "unisex" besides, and the question names no gender; it leaves out the gender that
#: the question names; it leaves out the strength
AS_ASKED, UNISEX_TOO, NO_GENDER, NO_STRENGTH = 0, 1, 2, 3

#: A gender letter without brackets, as page addresses write it: "ember-m-edp-100ml". It
#: stands behind another word and in front of the strength, a size, "tester", "set",
#: "gift", "refill", "spray" or "spy", or at the end. The same form as in kb_key_join.
_BARE_LETTER = re.compile(
    r"(?<=[a-z0-9] )([mwfu])(?= (?:ed[ptc]|eau|extrait|(?:le ?)?parfum|perfume|cologne"
    r"|spray|spy|tester|set|gift|refill|\d{1,4}(?:\.\d{1,2})? ?(?:ml|(?:fl )?oz))\b|$)"
)
#: a shop system's number behind an address: "ember-edp-1"
_TAIL = re.compile(r"-\d+$")
#: the letters of an address that are no ASCII: "%d8%b9"
_CODED = re.compile(r"(?:%[0-9a-f]{2})+", re.IGNORECASE)
#: kinds of pack that add no word to the name: these tell what a silent bottle is
_SAME_NAME = ("bottle", "tester", "refill")
_UNISEX = frozenset({"unisex"})
#: words that the key leaves out of a name and that tell another bottle: without its cap it
#: is a tester
_SIGNS = ("refillable", "without cap", "w o cap")


def _signs(text: str) -> FrozenSet[str]:
    words = " ".join(re.findall("[a-z]+", text.lower()))
    return frozenset(sign for sign in _SIGNS if sign in words)


def _loosely(text: str) -> str:
    """The text without its Arabic letters, and with a bare gender letter in brackets, as
    the key reads one. The text itself where it has neither."""
    lower = " ".join(text.lower().split())
    loose = lower
    if kb_parse.has_arabic_letter(text):
        loose = "".join(" " if kb_parse.has_arabic_letter(c) else c for c in lower)
    loose = _BARE_LETTER.sub(r"( \1 )", " ".join(loose.split()))
    return text if loose == lower else loose


def _head(text: str) -> str:
    """The title up to the first bar, comma or dash behind its strength or its size: the
    rest may be a shop's description."""
    words = store_key._plain(text)
    for bar in re.finditer(r"\|", words):
        head = words[: bar.start()]
        if store_key._strength(head) or store_key._ML.search(head):
            return head
    return text


@dataclass(frozen=True)
class _Listing:
    """A stored product: the question and its title, both read by the key under its brand,
    and what its title and its columns state."""

    product_id: str
    brand: str
    # as the key writes it, and as the brand of any of its listings stands in a name:
    # "Parfums de Velmora". "" where no word is left of the brand, or where the key cannot
    # read the title
    houses: AbstractSet[str]
    asked: store_key.Parsed
    title: store_key.Parsed
    signs: FrozenSet[str]
    strengths: FrozenSet[str]
    genders: FrozenSet[str]


class _Known(NamedTuple):
    """What all that may be one perfume states, by any reading of the titles."""

    strengths: Set[str]
    genders: Set[str]
    here: Set[str]  # the genders stated beside the asked strength, or beside none


class KeyReading:
    """One question against the products that the step read for it.

    name is the asked perfume in words, typed all that the user typed (often the same).
    strength and gender are the step's reading of the question; gender is None when it
    names none. rows are rows of kb_products (id, brand, name, concentration, audience).
    doubt says that one of the rows was broken.
    """

    def __init__(
        self,
        name: str,
        typed: str,
        strength: str,
        gender: Optional[str],
        rows: Iterable[Mapping[str, Any]],
        *,
        doubt: bool = False,
    ) -> None:
        self._strength, self._gender, self._doubt = strength, gender, doubt
        self._signs = _signs(name)
        self._texts: Dict[Tuple[str, str], store_key.Parsed] = {}
        self._answers: Dict[str, Optional[str]] = {}
        self._listings: Dict[str, _Listing] = {}
        # the same listings, and once more the ones that _loosely or _head reads otherwise
        self._heard: List[_Listing] = []
        # one set for all listings of a house: what one of them hears of men or women in
        # the title of another brand, each of them hears
        spelled: Dict[str, Set[str]] = {}
        self.applies = (
            strength in STRENGTHS
            and not kb_parse.has_arabic_letter(name + typed)
            and self._signs == _signs(typed)
        )
        for row in rows:
            brand, stored = row["brand"], row["name"]
            self.applies &= self._has_words_for(brand, name, typed)
            in_names = "".join(store_key._name_words(store_key._plain(brand)))
            for text in dict.fromkeys((stored, _loosely(stored), _head(stored))):
                title = self._read(brand, text)
                houses = spelled.setdefault(title.house, {title.house})
                houses.add(in_names)
                listing = _Listing(
                    product_id=row["id"],
                    brand=brand,
                    houses=houses,
                    asked=self._read(brand, name),
                    title=title,
                    signs=_signs(text),
                    strengths=frozenset(
                        {title.strength, row["concentration"]} - {None}
                    ),
                    genders=frozenset({title.gender, row["audience"]} - {None}),
                )
                self._listings.setdefault(row["id"], listing)
                self._heard.append(listing)

    def _read(self, brand: str, text: str) -> store_key.Parsed:
        """The text by the key. Each text is read once."""
        if (brand, text) not in self._texts:
            self._texts[brand, text] = store_key.parse_listing(brand, text)
        return self._texts[brand, text]

    def _has_words_for(self, brand: str, name: str, typed: str) -> bool:
        """The key can say what is asked, a normal bottle of one of its strengths, and
        name and typed text state one gender, or none that the step did not read."""
        for text in (name, typed):
            question = self._read(brand, text)
            if (
                question.too_long
                or question.copy_signal is not None
                or question.pack_kind != "bottle"
                or question.strength not in (None, self._strength)
            ):
                return False
        named, said = (self._read(brand, _loosely(t)).gender for t in (name, typed))
        return named == said or {named, said} <= {None, self._gender}

    def house(self, product_id: str) -> str:
        """The house by the key: the same for two spellings of one house, "" for a title
        that the key cannot read."""
        return self._listings[product_id].title.house

    def key(self, product_id: str) -> str:
        """The store key of the product, the same for two rows of one bottle; its own id
        where the key cannot read the title."""
        title = self._listings[product_id].title
        return store_key.store_product_key(title) or product_id

    def product(self, product_id: str) -> Optional[str]:
        """None: the product may answer. Else why not: "" or a word of REASONS."""
        if product_id not in self._answers:
            self._answers[product_id] = self._answer(self._listings[product_id])
        return self._answers[product_id]

    def _answer(self, listing: _Listing) -> Optional[str]:
        title = listing.title
        # no house: the key cannot read the title, or the brand is a word like "Parfum",
        # and a strength of that name is taken out of the title with it
        if "" in listing.houses or title.name != listing.asked.name:
            return ""
        if title.copy_signal is not None:
            return "counterfeit"
        if title.pack_kind != "bottle" or listing.signs != self._signs:
            return "pack_word"
        if listing.strengths - {self._strength}:
            return "conc_mismatch"
        wanted, known = self._wanted(listing), self._known(listing)
        if wanted is None:
            if listing.genders - self._moot(listing, known):
                return "gender_not_asked"
        elif (listing.genders | {listing.asked.gender}) - {None, wanted}:
            return "audience_doubt"
        return self._silence(listing, listing.strengths, listing.genders, known)

    def twins(self, product_id: str) -> Set[str]:
        """The products that can tell what this one leaves unsaid: the caller reads the
        sizes that they are sold in."""
        listing = self._listings[product_id]
        if not self._unsaid(listing, listing.strengths, listing.genders):
            return set()
        return self._twins(listing, self._known(listing))

    def _unsaid(
        self, listing: _Listing, strengths: AbstractSet[str], genders: AbstractSet[str]
    ) -> int:
        """What is left out: NO_STRENGTH, NO_GENDER, or AS_ASKED for nothing."""
        if not strengths:
            return NO_STRENGTH
        return NO_GENDER if self._wanted(listing) and not genders else AS_ASKED

    def _known(self, listing: _Listing) -> _Known:
        """By the titles and the columns alone."""
        known = _Known(set(), set(), set())
        for other in self._heard:
            if _may_be(other.title, listing):
                self._hear(known, other.strengths, other.genders)
        return known

    def _hear(
        self, known: _Known, strengths: AbstractSet[str], genders: AbstractSet[str]
    ) -> None:
        known.strengths.update(strengths)
        known.genders.update(genders)
        if not strengths or self._strength in strengths:
            known.here.update(genders)

    def _moot(self, listing: _Listing, known: _Known) -> FrozenSet[str]:
        """The word "unisex" where it tells no other bottle: the question names no
        gender, and nothing states men or women in the asked strength."""
        alone = known.here <= _UNISEX and not self._doubt
        return _UNISEX if alone and self._wanted(listing) is None else frozenset()

    def _silence(
        self,
        listing: _Listing,
        strengths: AbstractSet[str],
        genders: AbstractSet[str],
        known: _Known,
        sold: Optional[AbstractSet[str]] = None,
    ) -> Optional[str]:
        """Why a listing that states no more than these strengths and genders does not
        answer, None where it may. sold: the products that are sold in the asked size,
        None while that is not known."""
        if not strengths and known.strengths - {self._strength}:
            return "conc_mismatch"
        two = len(known.genders | ({self._wanted(listing)} - {None})) > 1
        if known.here & self._moot(listing, known):
            two = False  # "unisex" here, and men or women in another strength alone
        if not genders and (two or self._doubt):
            return "audience_doubt"
        unsaid = self._unsaid(listing, strengths, genders)
        if not unsaid or self._told(self._twins(listing, known), sold):
            return None
        if unsaid == NO_GENDER:
            return "gender_unknown"
        loose = self._twins(listing, known, any_gender=True)
        if self._wanted(listing) is None and self._told(loose, sold):
            return "strength_by_gender"
        return "strength_unknown"

    def _told(self, twins: Set[str], sold: Optional[AbstractSet[str]]) -> bool:
        """Whether one of them is sold in the asked size, and no row was broken."""
        return not self._doubt and bool(twins if sold is None else twins & sold)

    def _twins(
        self, listing: _Listing, known: _Known, any_gender: bool = False
    ) -> Set[str]:
        """The products of its house and name, no copies, sets or samples, that state the
        asked strength and the asked gender, or no gender where none was asked for. It may
        be missing too where the title states it itself and no other one is known.
        any_gender: whatever they say of the gender."""
        wanted, title = self._wanted(listing), listing.title
        moot = self._moot(listing, known)
        free = any_gender or (listing.genders and not known.genders - {wanted})
        return {
            product_id
            for product_id, other in self._listings.items()
            if (other.title.house, other.title.name) == (title.house, title.name)
            and other.title.copy_signal is None
            and other.title.pack_kind in _SAME_NAME
            and other.strengths == {self._strength}
            and (free or other.genders - moot == {wanted} - {None})
        }

    def _wanted(self, listing: _Listing) -> Optional[str]:
        """The asked gender: the user's word, else the perfume's name ("Gentleman")."""
        return self._gender or listing.asked.gender

    def _page(
        self, listing: _Listing, segment: Optional[str]
    ) -> Tuple[bool, store_key.Parsed]:
        """The last part of a page address by the key, and whether it has the title's
        name and no other letters. A letter that may be a gender is first read as a part
        of the name."""
        if not segment:
            return False, store_key.Parsed()
        words = _CODED.sub(" ", segment)
        plain = words == segment and not kb_parse.has_arabic_letter(segment)
        if not any(sign.isdigit() for sign in listing.title.name):
            words = _TAIL.sub("", words)
        words = words.replace("-", " ").replace("_", " ")
        for text in (words, _loosely(words)):
            page = self._read(listing.brand, text)
            if page.name and page.name == listing.title.name:
                return plain, page
        return False, page

    def address(self, product_id: str, segment: Optional[str]) -> Optional[str]:
        """The same answer for the last part of the page address of one of its offers."""
        listing = self._listings[product_id]
        fits, page = self._page(listing, segment)
        if not fits:
            return "slug_unverified"
        sizes = store_key._ML.findall(re.sub("[-_]", " ", segment.lower()))
        if (
            page.pack_kind != "bottle"
            or _signs(segment) != self._signs
            or len(set(sizes)) > 1  # "...-100ml-10ml": an address has no plus sign
        ):
            return "pack_word"
        if page.strength not in (None, self._strength):
            return "slug_unverified"
        wanted = self._wanted(listing)
        if wanted is None and (page.gender or listing.genders):
            known = self._known(listing)
            known.here.update({page.gender} - {None})
            return None if self._moot(listing, known) else "gender_not_asked"
        if page.gender is None:
            return "address_silent" if listing.genders else None
        return None if page.gender == wanted else "slug_unverified"

    def beside(self, product_id: str) -> Set[str]:
        """The other products that may be the same perfume and may not answer. The caller
        reads their offers too, for rank."""
        listing = self._listings[product_id]
        near = {o.product_id for o in self._heard if _may_be(o.title, listing)}
        return {other for other in near if self.product(other) is not None}

    def _says(
        self, product_id: str, segment: Optional[str]
    ) -> Tuple[FrozenSet[str], FrozenSet[str]]:
        """The strengths and the genders that an offer states by title, column and address."""
        listing = self._listings[product_id]
        page = self._page(listing, segment)[1]
        return (
            listing.strengths | ({page.strength} - {None}),
            listing.genders | ({page.gender} - {None}),
        )

    def rank(
        self,
        offers: Mapping[Any, Tuple[str, str, Optional[str]]],
        sold: AbstractSet[str],
        smaller: Iterable[Tuple[str, Optional[str]]] = (),
    ) -> Dict[Any, int]:
        """offers: all that the step read, also of the products of beside(): (product,
        shop, last part of the page address) each. sold: the products that are sold in the
        asked size. smaller: the pages of smaller sizes that it read as well, as (product,
        last part) each: they tell what a product is, and do not answer.
        Returned are the offers that may still answer and how they answer, title and
        address together: AS_ASKED, UNISEX_TOO, NO_GENDER or NO_STRENGTH.
        """
        said = {
            offer: self._says(product_id, segment)
            for offer, (product_id, _shop, segment) in offers.items()
        }
        others = [(i, self._says(i, segment)) for i, segment in smaller]
        products = {
            *(offer[0] for offer in offers.values()),
            *(i for i, _said in others),
        }
        answering = {i for i in products if self.product(i) is None}
        ranks = {}
        for product_id in answering:
            listing = self._listings[product_id]
            wanted = {self._wanted(listing)}
            near = answering | self.beside(product_id)
            heard = [offer for offer in offers if offers[offer][0] in near]
            known = self._known(listing)
            for other, stated in others:
                if other in near:
                    self._hear(known, *stated)
            shops: Dict[str, Tuple[Set[str], Set[str]]] = {}
            for offer in heard:
                other, shop, _segment = offers[offer]
                self._hear(known, *said[offer])
                in_shop = shops.setdefault(shop, (set(), set()))
                if self._listings[other].title.pack_kind == "bottle":
                    for which in (0, 1):
                        in_shop[which].update(said[offer][which])
            # a shop with a page that states what a page of this product leaves unsaid sells
            # two bottles: then no such page of the product answers, in any shop
            apart = [
                any(
                    shops[offers[o][1]][which]
                    for o in heard
                    if offers[o][0] == product_id and not said[o][which]
                )
                for which in (0, 1)
            ]
            moot = self._moot(listing, known)
            # where every page of it states a gender that was not asked for, it is no twin
            fits = {offers[o][0] for o in heard if not said[o][1] - wanted - moot}
            telling = sold - ({offers[offer][0] for offer in heard} - fits)
            for offer in heard:
                strengths, genders = said[offer]
                if wanted == {None} and genders == _UNISEX:
                    if not moot:  # beside a listing for men or for women
                        continue
                    genders = listing.genders  # in an address alone it says no gender
                if (
                    offers[offer][0] != product_id
                    or (not strengths and apart[0])
                    or (not genders and apart[1] and wanted != {None})
                ):
                    continue
                if self._silence(listing, strengths, genders, known, telling) is None:
                    besides = UNISEX_TOO if genders & moot else AS_ASKED
                    ranks[offer] = self._unsaid(listing, strengths, genders) or besides
        return ranks


def _may_be(other: store_key.Parsed, listing: _Listing) -> bool:
    """Whether another title may be a listing of the same perfume. A set, a sample or a
    copy has more words in its name; so has a title that names the house itself, under a
    shop's own brand."""
    name = listing.title.name
    exact = other.copy_signal is None and other.pack_kind in _SAME_NAME
    if exact and other.house == listing.title.house:
        return other.name == name
    if not any(house in other.house + other.name for house in listing.houses):
        return False
    if exact:
        return other.name.endswith((name, *(name + house for house in listing.houses)))
    return name in other.name


class Stored(NamedTuple):
    """What unsaid_pack reads of a stored offer."""

    key: str  # of its product, by KeyReading.key
    size: Optional[int]  # in ml; None: nobody knows it
    shop: str
    currency: str
    amount: Optional[float]  # None: it could not be read
    kind: str  # "list", "sale" or "unknown"


def multiple(large: Optional[int], small: Optional[int]) -> int:
    """How many bottles of the smaller size make the larger one: 2 and more. 0 where no
    whole number does, or where nobody knows one of the sizes."""
    if not large or not small or large % small:
        return 0
    return large // small if large > small else 0


def _is_pack_of(large: Stored, small: Stored) -> bool:
    """For a size that fits: the price is the same whole multiple of the other's. A list
    price is not compared with a sale price."""
    if large.amount is None or small.amount is None:
        return False
    if {large.kind, small.kind} == {"list", "sale"}:
        return False
    return large.amount == round(multiple(large.size, small.size) * small.amount, 3)


def unsaid_pack(shown: Stored, others: Iterable[Stored]) -> Optional[str]:
    """Why the offer that would be shown may be a pack that does not say so: "Ember 24 ML"
    at exactly twice the price of the shop's 12 ml bottle. None where nothing speaks for
    it.

    others: the stored offers of the products that may answer the question, of any size and
    date. Those of another shop or currency say nothing. A smaller size may leave more
    unsaid than the shown bottle. Those of its own key and size are further prices of it: a
    pack that is reduced today still has its list price.
    """
    shelf = [
        offer
        for offer in others
        if (offer.shop, offer.currency) == (shown.shop, shown.currency)
    ]
    same = [shown, *(o for o in shelf if (o.key, o.size) == (shown.key, shown.size))]
    smaller = [offer for offer in shelf if multiple(shown.size, offer.size)]
    if any(_is_pack_of(large, small) for large in same for small in smaller):
        return PACK_PRICE
    if any(offer.amount is None for offer in smaller):
        return PACK_UNREAD
    return None
