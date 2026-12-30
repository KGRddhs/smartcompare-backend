"""LIST-STRENGTH: a listing whose title names no strength gets the one its shop's own attribute list states.

The list is filled in by hand and is sometimes wrong, so it never decides alone. With the strength of the list the
listing would join another product row. That row has to stand in the store already, and its own title has to say the
same perfume in the same strength, and for the same gender when the listing names one. (Read blind, some of the lists
that no title confirmed were wrong, and none of those that one did.) And nothing may speak against it: the list has
exactly one strength, the store does not know the name in another one nor for both genders, and it is a plain bottle, no
set, no tester, no copy and no special version, by the title, the address and the list. The categories and tags of the
page are heard too, but only against it. The filing rule (kb_key_join) is asked as well: a listing that it would set
apart from that row is not filled. So a list never makes a product row of its own. One doubt more, and the listing stays
as silent as it is today. The description of the page is not heard.

StoreTitles decides and is pure, from the rows that stood in the store at the start of the run alone: the order of the
shops and what else is read tonight change nothing. Lists is one run of the reader: it hands ``_product`` the id to file
each listing under. In the dry mode that is always the id of today, and the log shows every listing whose list gives a
strength, up to the limits below. In the apply mode the shops of a setting are filled, those whose lists somebody has
checked, and besides their counts only what no title confirms is logged, for a later check; every other shop is treated
as in the dry mode.
"""

import html
import os
import re
import unicodedata
from typing import (
    AbstractSet,
    Any,
    Dict,
    FrozenSet,
    Iterable,
    List,
    NamedTuple,
    Optional,
    Sequence,
    Set,
    Tuple,
)

from app.services import kb_key_join, kb_store_key
from app.services.stored_price_fallback import SV0_PACK_WORDS
from scripts import feed_text_read
from scripts import kb_seed_common as common

#: words of a special version of a perfume, as whole words of a text in small letters without accents; an address glues
#: the article to them ("labsolu")
VERSION_WORDS: FrozenSet[str] = frozenset(
    article + word
    for article in ("", "l")
    for word in (
        "intense intensely intenso extreme elixir absolu absolue absolute essence extract fraiche leau legere light"
        " sport concentre concentree nectar ultra tonic fresh night limited edition"
    ).split()
)
#: such a word counts in the title, in the address, and in each term of an attribute whose name holds one of these; a
#: list of notes or of seasons says "fresh" or "night" of any perfume
KIND_NAMES: FrozenSet[str] = frozenset(
    "type types concentration strength version edition line name".split()
)
#: words for what is not the plain bottle, beside what the filing rule reads
OTHER_GOODS: FrozenSet[str] = SV0_PACK_WORDS | {
    "alternatives",
    "bundles",
    "clones",
    "dupes",
    "impressions",
    "kits",
    "packs",
    "refills",
}
#: "Men's Collection" is a shelf, not a set
SHELF_WORDS: FrozenSet[str] = OTHER_GOODS - {"collection"}
#: the two genders as a page writes them; the key leaves some of these words in a name
SPELLED: Dict[str, FrozenSet[str]] = {
    "men": frozenset(
        "men mens man mans him his male males gent gents gentleman gentlemen homme hommes boy boys".split()
    ),
    "women": frozenset(
        "women womens woman womans her hers female females lady ladys ladies femme femmes girl girls".split()
    ),
}
#: a silent title that holds one of these is in doubt too
STRENGTH_WORDS: FrozenSet[str] = frozenset({"eau", "parfum", "cologne", "extrait"})
#: why a listing is filled or not; the caller counts and logs these words
REASONS: Tuple[str, ...] = (
    "confirmed",  # filled: the title of the row it joins says the same
    "alone",  # nothing speaks against the list, but no such row stands, or its title says something else, or the
    # filing rule would set the listing apart from it
    "row_gender",  # the listing names a gender, and the title of the row does not name the same one
    "list_none",  # the list states no strength, or several, or one in doubt; or there is too much to look through
    "no_name",  # the house and the name could not be read from the listing
    "other_kind",  # a set, a tester, a refill, a hair mist: not the bottle
    "version_word",
    "both_genders",  # the name is known for men and for women
    "other_strength",  # the name is known in another strength
)
#: the hosts to fill in the apply mode, with commas between them; without a name nothing is filled
HOSTS_SETTING = "FEED_WALKER_LIST_STRENGTH_HOSTS"
#: lines that may be logged for one host and in one run, beside one with each host's counts. The platform drops what is
#: over 500 lines in a second; the reader makes a pause in front of them, and up to 101 of another unit may follow
HOST_LINES, RUN_LINES = 390, 4000
#: where a page stands in its shop: the word of the log and the word of the shop's answer
SHELVES = (("category", "categories"), ("tag", "tags"))
#: a page whose list and shelves hold more names than this is not looked through, and fills nothing
TERMS = 60
_GENDERS = frozenset(SPELLED)
#: what a title or an id gives when it names no strength, or no one gender
_NOTHING = frozenset({None, "-"})
_WORD = re.compile(r"[^\W\d_]+")
_GLUED = re.compile(r"(?<=[a-z])(?=[A-Z])")
#: the key reads nothing in a text with an Arabic letter, so the letters are taken out of "Women | ..."
_ARABIC = re.compile(
    "[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]+"
)


class Title(NamedTuple):
    """What a text says of a perfume: as the store key reads it, as the filing rule does, and its words."""

    key: Any  # kb_store_key.Parsed
    stated: Any  # kb_key_join.Stated, or None
    words: FrozenSet[str]

    @property
    def name(self) -> Optional[Tuple[str, str]]:
        """The house and the name, or None when the key's rules read none."""
        if self.key.ok and self.stated:
            return self.key.house, self.key.name
        return None

    @property
    def said(self) -> Set[str]:
        """The strength and the gender. The filing rule hears a gender letter without brackets too."""
        return {self.key.strength, self.stated and self.stated.gender} - _NOTHING

    @property
    def other_goods(self) -> bool:
        """A copy, by the key's words. A set, a tester, several bottles, an oil, by those of the filing rule."""
        stated = self.stated
        kind = stated and (stated.pack != "bottle" or stated.goods)
        return bool(self.key.copy_signal or kind)


def heard(brand: Any, text: Any, pid: str = "") -> Title:
    key = kb_store_key.parse_listing(brand, text)
    return Title(key, kb_key_join.read(brand, text, pid), title_words(text))


class StoreTitles:
    """What the titles of the store's product rows say."""

    def __init__(self) -> None:
        self._rows: Dict[str, Optional[Title]] = {}
        self._known: Dict[Any, Set[str]] = {}  # a name: its strengths and genders

    @property
    def rows(self) -> int:
        return len(self._rows)

    def read(self, rows: Iterable[Any]) -> None:
        """Rows of kb_products with id, brand and name; one that lacks a field raises, one that the key cannot read
        speaks by its id. One of another category only counts."""
        for row in rows:
            pid, brand, title = row["id"], row["brand"], row["name"]
            self._rows[pid] = None
            if not pid.startswith(kb_store_key.CATEGORY + "|"):
                continue
            self._rows[pid] = one = heard(brand, title, pid)
            stem, _, strength = pid.rpartition("|")
            # the same words in another order are another name for the key, but the same id
            for name in (stem, one.name):
                said = self._known.setdefault(name, set())
                said.update({strength} - _NOTHING, one.said)

    def reason(
        self,
        pid: str,
        brand: Any,
        title: str,
        field: Any,
        address: str,
        terms: Sequence[Tuple[str, str]],
        shelves: Sequence[Tuple[str, str]],
    ) -> str:
        """The word of REASONS for a listing whose id ``pid`` names no strength. ``field``: what the text read found in
        its attribute list for the strength; ``address``: the last part of its page address; ``terms``: all that the
        list holds, each term with the name of its attribute; ``shelves``: the categories and tags. A shelf that names
        the other gender, another strength or other goods speaks against a fill, and no more: its gender asks nothing of
        the row that is joined, for most titles name none, and a version is not looked for in it. A page on the men's
        and on the women's shelf is for all.
        """
        listed = field.value
        if not listed or len(terms) + len(shelves) > TERMS:
            return "list_none"
        one = heard(brand, title, pid)
        if one.name is None:
            return "no_name"
        texts = [address, *(term for _, term in terms)]
        # each as if it stood behind the bare name
        others = [
            heard(
                brand, "%s %s" % (one.key.name, _ARABIC.sub(" ", html.unescape(text)))
            )
            for text in texts + [name for _, name in shelves]
        ]
        if any(other.key.too_long for other in others):
            return "list_none"
        placed = title_words(" ".join(name for _, name in shelves))
        if (
            any(told.other_goods for told in [one, *others])
            or OTHER_GOODS & (one.words | title_words(" ".join(texts)))
            or SHELF_WORDS & placed
        ):
            return "other_kind"
        kinds = [term for name, term in terms if KIND_NAMES & title_words(name)]
        seen = one.words | title_words(" ".join([address, field.shown, *kinds]))
        if VERSION_WORDS & seen or STRENGTH_WORDS & one.words:
            return "version_word"

        house = title_words(brand)
        # a word of the listing's own name is no gender of the page
        spoken = [_told(x.said, x.words - one.words - house) for x in others]
        known = one.said.union(*spoken[: len(texts)])
        named = known & _GENDERS
        known |= _told(set().union(*spoken[len(texts) :]))
        known |= _told(set(), one.words - house)
        known |= self._known.get(pid.rpartition("|")[0], set())
        known |= self._known.get(one.name, set())
        if _GENDERS <= known:
            return "both_genders"
        if known - _GENDERS - {listed}:
            return "other_strength"
        row = self._rows.get(pid[:-1] + listed)
        if (
            row is None
            or row.name != one.name
            or row.key.strength != listed
            or row.words & OTHER_GOODS
            or kb_key_join.contradictions(one.stated, row.stated)
        ):
            return "alone"
        if named and row.stated.gender not in named:
            return "row_gender"
        return "confirmed"


def _told(said: Set[str], words: AbstractSet[str] = frozenset()) -> Set[str]:
    """What is said, and the gender that the words name. Both genders together are none: a perfume for all."""
    said = said | {gender for gender in SPELLED if SPELLED[gender] & words}
    return said - _GENDERS if _GENDERS <= said else said


def title_words(title: str) -> FrozenSet[str]:
    """The words of a text in small letters without accents. A capital inside a word begins the next one."""
    text = unicodedata.normalize("NFKD", html.unescape(title))
    text = "".join(sign for sign in text if not unicodedata.combining(sign))
    return frozenset(_WORD.findall(_GLUED.sub(" ", text).casefold()))


def _each(many: Any) -> List[Dict[str, Any]]:
    """The entries of a list. A shop's answer may number them instead: {"1": {...}, "3": {...}}."""
    entries = many.values() if isinstance(many, dict) else many or ()
    return [one for one in entries if isinstance(one, dict)]


def _terms(attributes: Any) -> List[Tuple[str, str]]:
    """Everything that a list of attributes holds: each term with the name of its attribute."""
    return [
        (str(one.get("name")), str(term.get("name")))
        for one in _each(attributes)
        for term in _each(one.get("terms"))
    ]


def line(
    host: str,
    title: str,
    listed: str,
    reason: str,
    stock: Any,
    terms: Iterable[Tuple[str, str]],
    shelves: Iterable[Tuple[str, str]],
) -> str:
    """One candidate for the job's private log, with the start of its whole list and of its shelves."""
    say = feed_text_read.one_line
    told, stands = ("; ".join("%s: %s" % one for one in x) for x in (terms, shelves))
    head = "list_strength host=%s list=%s reason=%s stock=%d" % (
        host,
        listed,
        reason,
        bool(stock),
    )
    texts = say(title, 120), say(told, 300), say(stands, 200)
    return head + " title=%s terms=%s shelves=%s" % texts


class Lists:
    """One run of the reader. Nothing in here raises after ``start``: a fault is counted, the listing stays silent."""

    def __init__(self, store: StoreTitles, hosts: AbstractSet[str]) -> None:
        self._store, self._hosts, self._unread = store, hosts, set(hosts)
        self._counts: Dict[str, int] = {}
        self._totals: Dict[str, int] = {}
        self._lines: List[str] = []
        self._logged = 0

    def file(self, host: str, brand: str, title: str, pid: str, product: Any) -> str:
        """The id to file the listing under: ``pid``, or for a host to fill the one with the strength of its list."""
        try:
            return self._file(host, brand, title, pid, product)
        except Exception:  # noqa: BLE001
            # a listing that cannot be decided is filed as today
            self._counts["error"] = self._counts.get("error", 0) + 1
            return pid

    def _file(self, host: str, brand: str, title: str, pid: str, product: Any) -> str:
        if not pid.endswith("|-"):
            return pid
        attributes, fill = product.get("attributes"), host in self._hosts
        field = feed_text_read.read_fields(attributes)["strength"]
        address = feed_text_read._slug(str(product.get("permalink")))
        terms = _terms(attributes)
        shelves = _terms(
            [{"name": one, "terms": product.get(of)} for one, of in SHELVES]
        )
        reason = self._store.reason(pid, brand, title, field, address, terms, shelves)
        self._counts[reason] = self._counts.get(reason, 0) + 1
        if reason == "alone" or reason != "list_none" and not fill:
            stock = product.get("is_in_stock")
            told = line(host, title, field.value, reason, stock, terms, shelves)
            self._lines.append(told)
        return pid[:-1] + field.value if reason == "confirmed" and fill else pid

    def take(self, host: str) -> List[str]:
        """The lines of the host that was just walked; its counts join the run's."""
        counts, found = self._counts, self._lines
        self._counts, self._lines = {}, []
        self._unread.discard(host)
        for word, count in counts.items():
            self._totals[word] = self._totals.get(word, 0) + count
        shown = found[: max(0, min(HOST_LINES, RUN_LINES - self._logged))]
        self._logged += len(shown)
        head = "list_strength_host host=%s logged=%d of=%d" % (
            host,
            len(shown),
            len(found),
        )
        return [head + _numbers(counts), *shown]

    def end(self) -> str:
        """The last line of the run. shops: the hosts of the setting, unread: those among them that no walk took."""
        head = "list_strength_total rows=%d shops=%d unread=%d" % (
            self._store.rows,
            len(self._hosts),
            len(self._unread),
        )
        return "%s logged=%d%s" % (head, self._logged, _numbers(self._totals))


def _numbers(counts: Dict[str, int]) -> str:
    return "".join(
        " %s=%d" % (word, counts.get(word, 0)) for word in (*REASONS, "error")
    )


def _whole_store(client: Any) -> StoreTitles:
    """Every product row of the store. Its different ids are held against the number that the table itself gives, taken
    first: a store that is known in part would let a wrong list pass, so then it raises.
    """
    store, table = StoreTitles(), common.KB_PRODUCTS_TABLE
    counted = client.table(table).select("id", count="exact").limit(1).execute().count
    for page in range(common.MAX_PAGES):
        first = page * common.PAGE_SIZE
        query = client.table(table).select("id,brand,name").order("id")
        rows = query.range(first, first + common.PAGE_SIZE - 1).execute().data
        store.read(rows)
        if len(rows) < common.PAGE_SIZE:
            break
    if type(counted) is not int or not 0 < counted <= store.rows:
        raise ValueError("count")
    return store


def start(client: Any, apply: bool) -> Lists:
    """The run's Lists. Raises when the store cannot be read whole in two tries."""
    try:
        store = _whole_store(client)
    except Exception:  # noqa: BLE001
        # once more: a run as off would file every filled listing under its silent id again
        store = _whole_store(client)
    named = (
        {host.strip().lower() for host in os.getenv(HOSTS_SETTING, "").split(",")}
        if apply
        else set()
    )
    return Lists(store, named - {""})
